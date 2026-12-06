"""Expressions and the small action language of the simulator.

Guards, change triggers and actions arrive as text from the studio, MCP
clients and model files, so they are never passed to ``eval``. Expressions
allow literals, names, dotted paths (``child.attr``, ``event.speed``),
arithmetic, comparisons, boolean logic, conditional expressions and a few
pure functions (``abs``, ``min``, ``max``, ``round``, ``int``, ``float``,
``bool``, ``len``).

Names resolve in this order: the current event's payload, the instance's
attributes, its child instances, then ``self``, ``parent``, ``event``, ``now``
and the constants ``true``/``false``/``null`` (and their Python spellings).

Actions are statements separated by ``;``:

- ``x = expr`` and ``x += expr`` (also ``-=``, ``*=``, ``/=``); the target may
  be a dotted path to another instance's attribute (``child.mode = 2``);
- ``send Event(k = expr, ...) to <path>`` and ``send Event(...) via <port>``.

Any other text (for example ``lock()``) is an *opaque* action: the simulator
records it without running it, as the original state-machine runner did.
"""
from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


class SimExpressionError(ValueError):
    """An expression or statement outside the allowed subset, or one that failed."""


_BIN_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_AUG_OPS = {ast.Add: operator.add, ast.Sub: operator.sub,
            ast.Mult: operator.mul, ast.Div: operator.truediv}
_CMP_OPS = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
    ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
}
_CONSTANTS = {"true": True, "false": False, "null": None,
              "True": True, "False": False, "None": None}
_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "abs": abs, "min": min, "max": max, "round": round,
    "int": int, "float": float, "bool": bool, "len": len,
}
_MAX_NODES = 500


class _Missing:
    pass


MISSING = _Missing()


@dataclass
class Scope:
    """Where names come from while evaluating for one instance.

    ``instance`` is a :class:`sysml_sim.instances.Instance` (typed loosely to keep
    this module free of kernel imports).
    """
    instance: Any
    payload: dict = field(default_factory=dict)
    now: float = 0.0

    def lookup(self, name: str) -> Any:
        if name in self.payload:
            return self.payload[name]
        value = self.instance.lookup(name) if self.instance is not None else MISSING
        if value is not MISSING:
            return value
        if name == "event":
            return dict(self.payload)
        if name == "now":
            return self.now
        if name in _CONSTANTS:
            return _CONSTANTS[name]
        raise SimExpressionError(f"unknown name {name!r}")


def _parse(text: str, mode: str) -> ast.AST:
    try:
        tree = ast.parse(text.strip(), mode=mode)
    except SyntaxError as ex:
        raise SimExpressionError(f"cannot read {text!r}: {ex.msg}") from ex
    if sum(1 for _ in ast.walk(tree)) > _MAX_NODES:
        raise SimExpressionError(f"expression too large: {text[:40]!r}...")
    return tree


def evaluate(text: str, scope: Scope) -> Any:
    """Value of the expression ``text`` in ``scope``."""
    return _eval(_parse(text, "eval").body, scope)  # type: ignore[attr-defined]


def _eval(node: ast.AST, scope: Scope) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return scope.lookup(node.id)
    if isinstance(node, ast.Attribute):
        base = _eval(node.value, scope)
        return _member(base, node.attr)
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            result: Any = True
            for v in node.values:
                result = _eval(v, scope)
                if not result:
                    return result
            return result
        result = False
        for v in node.values:
            result = _eval(v, scope)
            if result:
                return result
        return result
    if isinstance(node, ast.UnaryOp):
        operand = _eval(node.operand, scope)
        if isinstance(node.op, ast.Not):
            return not operand
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return +operand
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left, right = _eval(node.left, scope), _eval(node.right, scope)
        if isinstance(node.op, ast.Pow) and isinstance(right, (int, float)) and abs(right) > 100:
            raise SimExpressionError("exponent too large")
        try:
            return _BIN_OPS[type(node.op)](left, right)
        except (TypeError, ArithmeticError) as ex:
            raise SimExpressionError(str(ex)) from ex
    if isinstance(node, ast.Compare):
        left = _eval(node.left, scope)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval(comparator, scope)
            if type(op) not in _CMP_OPS:
                raise SimExpressionError(f"unsupported comparison {type(op).__name__}")
            try:
                if not _CMP_OPS[type(op)](left, right):
                    return False
            except TypeError as ex:
                raise SimExpressionError(str(ex)) from ex
            left = right
        return True
    if isinstance(node, ast.IfExp):
        return _eval(node.body, scope) if _eval(node.test, scope) else _eval(node.orelse, scope)
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_eval(e, scope) for e in node.elts]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
            and node.func.id in _FUNCTIONS and not node.keywords:
        args = [_eval(a, scope) for a in node.args]
        try:
            return _FUNCTIONS[node.func.id](*args)
        except (TypeError, ValueError) as ex:
            raise SimExpressionError(str(ex)) from ex
    raise SimExpressionError(f"unsupported construct {type(node).__name__}")


def _member(base: Any, name: str) -> Any:
    if isinstance(base, dict):
        if name in base:
            return base[name]
        raise SimExpressionError(f"no field {name!r}")
    lookup = getattr(base, "lookup", None)
    if callable(lookup):            # an instance: attribute or child instance
        value = lookup(name)
        if value is not MISSING:
            return value
        raise SimExpressionError(f"{getattr(base, 'path', '?')} has no attribute or part {name!r}")
    raise SimExpressionError(f"cannot read {name!r} of {type(base).__name__}")


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

@dataclass
class Assign:
    target: list[str]               # dotted path, last item is the attribute
    op: Optional[Callable[[Any, Any], Any]]
    value: ast.AST
    text: str


@dataclass
class Send:
    event: str
    args: dict[str, ast.AST]
    mode: str                       # "to" or "via"
    destination: str
    text: str


@dataclass
class Opaque:
    text: str


Statement = Assign | Send | Opaque

_SEND = re.compile(r"^send\s+([A-Za-z_][A-Za-z0-9_]*)\s*(\((.*)\))?\s+(to|via)\s+([A-Za-z_][\w.\[\]]*)\s*$",
                   re.DOTALL)
_PARSED: dict[str, list[Statement]] = {}


def split_statements(text: str) -> list[str]:
    """Split on ``;`` outside parentheses, brackets and quotes."""
    out, depth, quote, start = [], 0, "", 0
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == ";" and depth == 0:
            out.append(text[start:i])
            start = i + 1
    out.append(text[start:])
    return [s.strip() for s in out if s.strip()]


def _dotted(node: ast.AST) -> Optional[list[str]]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return base + [node.attr] if base is not None else None
    return None


def parse_statement(text: str) -> Statement:
    m = _SEND.match(text)
    if m:
        args: dict[str, ast.AST] = {}
        if m.group(3) and m.group(3).strip():
            call = _parse(f"_({m.group(3)})", "eval").body  # type: ignore[attr-defined]
            if call.args:
                raise SimExpressionError(f"send arguments must be named (k = value): {text!r}")
            args = {kw.arg: kw.value for kw in call.keywords if kw.arg}
        return Send(m.group(1), args, m.group(4), m.group(5), text)
    try:
        tree = ast.parse(text, mode="exec")
    except SyntaxError:
        return Opaque(text)
    if len(tree.body) == 1:
        stmt = tree.body[0]
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = _dotted(stmt.targets[0])
            if target:
                return Assign(target, None, stmt.value, text)
        if isinstance(stmt, ast.AugAssign) and type(stmt.op) in _AUG_OPS:
            target = _dotted(stmt.target)
            if target:
                return Assign(target, _AUG_OPS[type(stmt.op)], stmt.value, text)
    return Opaque(text)


def parse_action(text: str) -> list[Statement]:
    """The statements of an action text (cached: actions run many times)."""
    cached = _PARSED.get(text)
    if cached is None:
        cached = [parse_statement(s) for s in split_statements(text)]
        if len(_PARSED) < 10_000:
            _PARSED[text] = cached
    return cached


def eval_node(node: ast.AST, scope: Scope) -> Any:
    """Evaluate an already parsed expression (used for statement values)."""
    return _eval(node, scope)
