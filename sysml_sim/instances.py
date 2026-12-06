"""Run-time instances of a part hierarchy.

``build_instances(root)`` walks the architecture from a part definition or
part usage: each part usage becomes one instance per multiplicity slot
(``wheel[0]`` ... ``wheel[3]``; an unbounded multiplicity uses its lower bound,
at least one). An instance holds its own attribute values, taken from the
attribute usages of its definition and then of its usage (the usage wins), so
two instances of one definition evolve independently.

Paths name instances from the root: ``Vehicle.engine``, ``Vehicle.wheel[2]``.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Iterator, Optional

from engine.structure import components_of, definition_of
from engine.units import UnitError, parse_quantity
from kerml.elements import Element
from sysmlv2.definitions import AttributeUsage, is_part_definition

from .expressions import MISSING

MAX_PER_USAGE = 1000
MAX_INSTANCES = 100_000


class InstanceError(ValueError):
    """The part hierarchy cannot be instantiated (too large, or not a part)."""


def initial_value(raw: Any) -> Any:
    """A model default as a simulation value: numbers with a unit keep the number."""
    if isinstance(raw, str):
        text = raw.strip()
        lowered = text.lower()
        if lowered in ("true", "false"):
            return lowered == "true"
        try:
            number, _unit = parse_quantity(text)
            return number
        except (UnitError, ValueError, TypeError):
            return raw
    return raw


class Instance:
    """One part instance: attributes, children, behaviours and an event queue."""

    def __init__(self, name: str, element: Element, parent: Optional["Instance"] = None,
                 index: Optional[int] = None) -> None:
        self.name = name
        self.element = element                           # the usage, or the root definition
        self.usage = element if not is_part_definition(element) else None
        self.definition = element if is_part_definition(element) else definition_of(element)
        self.parent = parent
        self.index = index
        self.path = f"{parent.path}.{name}" if parent else name
        self.children: list[Instance] = []
        self.attributes: dict[str, Any] = {}
        self.engines: list[Any] = []                     # BehaviorEngine objects
        self.queue: deque = deque()

    # --- structure ----------------------------------------------------------
    def owners(self) -> list[Element]:
        """Model elements whose members belong to this instance (definition first)."""
        out: list[Element] = []
        if self.definition is not None:
            out.append(self.definition)
        if self.element is not self.definition:
            out.append(self.element)
        return out

    def child(self, name: str) -> Optional["Instance"]:
        return next((c for c in self.children if c.name == name), None)

    def instances_of(self, usage: Element) -> list["Instance"]:
        """Child instances created from ``usage`` (several when it has a multiplicity)."""
        return [c for c in self.children if c.usage is usage]

    def walk(self) -> Iterator["Instance"]:
        yield self
        for c in self.children:
            yield from c.walk()

    # --- values ---------------------------------------------------------------
    def lookup(self, name: str) -> Any:
        """Attribute value, child instance, ``self`` or ``parent``; MISSING when none."""
        if name in self.attributes:
            return self.attributes[name]
        c = self.child(name)
        if c is not None:
            return c
        if name == "self":
            return self
        if name == "parent":
            return self.parent if self.parent is not None else MISSING
        return MISSING

    def __repr__(self) -> str:
        return f"<Instance {self.path}>"


def _collect_attributes(inst: Instance) -> None:
    for owner in inst.owners():
        for f in owner.children:
            if isinstance(f, AttributeUsage) and f.name:
                inst.attributes[f.name] = initial_value(getattr(f, "default_value", None))


def _count(usage: Element) -> int:
    m = getattr(usage, "multiplicity", None)
    lower = getattr(m, "lower", 1) or 0
    upper = getattr(m, "upper", None)
    n = upper if upper is not None else max(lower, 1)
    return max(1, min(int(n), MAX_PER_USAGE))


def build_instances(root: Element) -> Instance:
    """The instance tree under ``root`` (a part definition or part usage)."""
    if not (is_part_definition(root) or definition_of(root) is not None
            or components_of(root) or hasattr(root, "types")):
        raise InstanceError(f"{getattr(root, 'name', root)!r} is not a part")
    top = Instance(root.name or "root", root)
    total = 1

    def expand(inst: Instance, seen: frozenset) -> None:
        nonlocal total
        _collect_attributes(inst)
        key = id(inst.definition) if inst.definition is not None else None
        if key is not None:
            if key in seen:            # a definition containing itself: stop
                return
            seen = seen | {key}
        for usage in components_of(inst.element):
            n = _count(usage)
            for i in range(n):
                name = usage.name or "part"
                child = Instance(f"{name}[{i}]" if n > 1 else name, usage, inst,
                                 i if n > 1 else None)
                inst.children.append(child)
                total += 1
                if total > MAX_INSTANCES:
                    raise InstanceError(f"more than {MAX_INSTANCES} instances")
                expand(child, seen)

    expand(top, frozenset())
    return top
