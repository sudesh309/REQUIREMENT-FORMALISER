"""State machine capability for SysML v2 Parts.

Each PartDefinition can own one or more *state machines*. A state machine
is a `StateMachineDefinition` (a kind of StateDefinition) containing:

- *states* (`StateUsage`) with optional entry / do / exit actions,
- a designated *initial* state and (optionally) *final* states,
- *transitions* (`TransitionUsage`) carrying trigger, guard and effect,
- *events* (`EventDefinition` / `EventUsage`) that trigger transitions.

A `StateMachineRunner` provides execution: feed events with
``runner.fire(event_name, **payload)``; the runner runs guards, fires
exit/transition-effect/entry hooks, and updates the current state.

Example
-------

    part_def = PartDefinition(name="Vehicle")
    sm = attach_state_machine(part_def, "VehicleSM")
    parked   = sm.add_state("Parked",  entry="lock()",   is_initial=True)
    driving  = sm.add_state("Driving", entry="unlock()", do="monitor()")
    sm.add_transition(parked, driving, trigger="start", effect="releaseBrake()")
    sm.add_transition(driving, parked, trigger="park",
                      guard=lambda ctx: ctx.get("speed", 0) == 0)

    runner = sm.runner()
    runner.fire("start")             # → Driving
    runner.fire("park", speed=0)     # → Parked
"""
from __future__ import annotations

import ast
import operator
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from kerml.elements import Element
from kerml.features import Feature

from .definitions import (
    ActionUsage,
    Definition,
    PartDefinition,
    PartUsage,
    StateDefinition,
    StateUsage,
    TransitionUsage,
    Usage,
)


# --- new metamodel elements --------------------------------------------------

class StateMachineDefinition(StateDefinition):
    """A StateDefinition acting as a top-level state-machine container (application class,
    interchanged as a StateDefinition).

    Owns its states, events and transitions. The ``is_parallel`` flag
    (inherited from StateDefinition) enables AND-state semantics.
    """
    kind = "StateMachineDefinition"
    spec_metaclass = "StateDefinition"

    def __init__(self, name: Optional[str] = None, **kwargs):
        super().__init__(name=name, **kwargs)
        self.initial_state: Optional[StateUsage] = None
        self.final_states: list[StateUsage] = []
        self.events: list["EventDefinition"] = []

    # --- authoring helpers -----------------------------------------------
    def add_state(self, name: str, *,
                  entry: Any = None, do: Any = None, exit: Any = None,
                  is_initial: bool = False, is_final: bool = False
                  ) -> StateUsage:
        s = StateUsage(name=name)
        if entry is not None: s.entry_action = entry
        if do is not None:    s.do_action    = do
        if exit is not None:  s.exit_action  = exit
        s.is_final = is_final
        self.own(s)
        if is_initial:
            self.initial_state = s
        if is_final:
            self.final_states.append(s)
        return s

    def add_transition(self, source: StateUsage, target: StateUsage, *,
                       trigger: Optional[str] = None,
                       guard: Any = None, effect: Any = None,
                       name: Optional[str] = None) -> TransitionUsage:
        t = TransitionUsage(name=name or f"{source.name}→{target.name}")
        t.transition_source = source
        t.transition_target = target
        t.trigger_event = trigger
        t.guard = guard
        t.effect = effect
        self.own(t)
        return t

    def add_event(self, name: str) -> "EventDefinition":
        e = EventDefinition(name=name)
        self.own(e)
        self.events.append(e)
        return e

    # --- queries ---------------------------------------------------------
    @property
    def states(self) -> list[StateUsage]:
        return [s for s in self.children
                if isinstance(s, StateUsage) and not isinstance(s, TransitionUsage)]

    @property
    def transitions(self) -> list[TransitionUsage]:
        return [t for t in self.children if isinstance(t, TransitionUsage)]

    def transitions_from(self, state: StateUsage) -> list[TransitionUsage]:
        return [t for t in self.transitions if t.transition_source is state]

    # --- execution -------------------------------------------------------
    def runner(self) -> "StateMachineRunner":
        return StateMachineRunner(self)


class EventDefinition(Definition):
    """A signal / event that can trigger transitions (application class)."""
    kind = "EventDefinition"
    spec_metaclass = "OccurrenceDefinition"


class EventUsage(Usage):
    """A usage of an EventDefinition (e.g. a typed slot on a port; application class)."""
    kind = "EventUsage"
    spec_metaclass = "EventOccurrenceUsage"


# --- guard expressions -------------------------------------------------------
#
# Guards arrive as text from the GUI, the web API and MCP clients, so they are
# never passed to eval(). Only literals, payload names, comparisons, boolean
# logic and arithmetic are allowed — no attribute access, calls or subscripts.

class GuardError(ValueError):
    """Raised for a guard expression outside the allowed subset."""


_BIN_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}
_CMP_OPS = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
    ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
}
_CONSTANT_NAMES = {"True": True, "False": False, "None": None,
                   "true": True, "false": False}


def evaluate_guard(expression: str, payload: dict) -> Any:
    """Evaluate a guard such as ``speed == 0 and not locked`` against `payload`."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as ex:
        raise GuardError(f"Invalid guard {expression!r}: {ex.msg}") from ex
    return _eval_node(tree.body, payload)


def _eval_node(node: ast.AST, payload: dict) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in payload:
            return payload[node.id]
        if node.id in _CONSTANT_NAMES:
            return _CONSTANT_NAMES[node.id]
        raise GuardError(f"Unknown name {node.id!r} in guard")
    if isinstance(node, ast.BoolOp):
        values = (_eval_node(v, payload) for v in node.values)
        return all(values) if isinstance(node.op, ast.And) else any(values)
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, payload)
        if isinstance(node.op, ast.Not):  return not operand
        if isinstance(node.op, ast.USub): return -operand
        if isinstance(node.op, ast.UAdd): return +operand
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_eval_node(node.left, payload),
                                       _eval_node(node.right, payload))
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, payload)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_node(comparator, payload)
            if type(op) not in _CMP_OPS or not _CMP_OPS[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_eval_node(e, payload) for e in node.elts]
    raise GuardError(f"Unsupported construct {type(node).__name__} in guard")


# --- execution engine --------------------------------------------------------

@dataclass
class StateMachineRunner:
    """Runtime that steps a StateMachineDefinition under incoming events.

    Multiple runners can coexist (one per Part *instance*). The runner is
    deliberately small: it evaluates guards, fires effects, and updates
    the current state, raising for invalid events. All callables receive
    the context dict (filled with the event payload).
    """
    sm: StateMachineDefinition
    current: Optional[StateUsage] = None
    history: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.current is None:
            self.current = self.sm.initial_state
        if self.current is not None:
            self._record(f"enter:{self.current.name}")
            self._call(getattr(self.current, "entry_action", None), {})

    # --- introspection ---------------------------------------------------
    def is_in_final(self) -> bool:
        return self.current in self.sm.final_states

    # --- step ------------------------------------------------------------
    def fire(self, event: str, **payload: Any) -> Optional[StateUsage]:
        """Process a single event; return the new state (or None if no transition)."""
        if self.current is None:
            raise RuntimeError("State machine has no current state (set is_initial=True somewhere).")
        for t in self.sm.transitions_from(self.current):
            if t.trigger_event != event:
                continue
            if not self._guard_ok(t.guard, payload):
                continue
            self._call(getattr(self.current, "exit_action", None), payload)
            self._call(getattr(t, "effect", None), payload)
            self.current = t.transition_target
            self._record(f"{event}→{self.current.name if self.current else '?'}")
            if self.current is not None:
                self._call(getattr(self.current, "entry_action", None), payload)
            return self.current
        # No matching transition.
        self._record(f"unhandled:{event}")
        return None

    def trace(self) -> list[str]:
        return list(self.history)

    # --- internals -------------------------------------------------------
    def _guard_ok(self, guard: Any, payload: dict) -> bool:
        if guard is None:
            return True
        if callable(guard):
            return bool(guard(payload))
        if isinstance(guard, str):
            try:
                return bool(evaluate_guard(guard, payload))
            except (GuardError, ArithmeticError, TypeError):
                return False
        return bool(guard)

    def _call(self, action: Any, payload: dict) -> None:
        if action is None:
            return
        if callable(action):
            action(payload); return
        # Strings are recorded as opaque "action descriptors" — useful for
        # validation, codegen, and visualization without an interpreter.
        self._record(f"action:{action}")

    def _record(self, line: str) -> None:
        self.history.append(line)


# --- attach to parts and components -------------------------------------------

def can_own_state_machine(e: Any) -> bool:
    """Part definitions (architectures, blocks) and part usages (components) own state machines.

    A machine on a definition runs in every instance of it; a machine on a component usage
    runs only in that component (in addition to its definition's).
    """
    from .definitions import is_part_definition, is_part_usage
    return is_part_definition(e) or is_part_usage(e)


def attach_state_machine(part: Element, name: str, **kwargs) -> StateMachineDefinition:
    """Create and own a fresh state machine on a part or component. Returns the SM.

    Raises ValueError for an element that cannot own one, an empty name, or a name already
    used by another state machine of the same part.
    """
    if not can_own_state_machine(part):
        raise ValueError(f"{getattr(part, 'name', part)!r} is not a part or component: "
                         "state machines belong to part definitions and part usages")
    name = (name or "").strip()
    if not name:
        raise ValueError("a state machine needs a name")
    if any(sm.name == name for sm in state_machines_of(part)):
        raise ValueError(f"{part.name} already has a state machine named {name!r}")
    sm = StateMachineDefinition(name=name, **kwargs)
    part.own(sm)
    return sm


def state_machines_of(part: Element) -> list[StateMachineDefinition]:
    """Return every state machine owned (directly) by `part`."""
    return [e for e in part.children if isinstance(e, StateMachineDefinition)]


def find_state_machine(e: Any) -> Optional[StateMachineDefinition]:
    """``e`` itself when it is a state machine, the machine owning a state or transition, or
    the first machine of a part or component."""
    node = e
    while node is not None:
        if isinstance(node, StateMachineDefinition):
            return node
        if can_own_state_machine(node):
            sms = state_machines_of(node)
            return sms[0] if sms else None
        node = getattr(node, "owner", None)
    return None


def describe_state_machines(part: Element) -> dict:
    """The machines of a part or component (and, for a component, its definition's), for editors."""
    from .definitions import is_part_usage

    def text(v: Any) -> Optional[str]:
        return v if isinstance(v, str) else None

    def one(sm: StateMachineDefinition) -> dict:
        finals = {id(s) for s in sm.final_states}
        return {
            "id": sm.element_id, "name": sm.name, "qualified_name": sm.qualified_name,
            "states": [{"id": s.element_id, "name": s.name, "initial": s is sm.initial_state,
                        "final": bool(getattr(s, "is_final", False)) or id(s) in finals,
                        "entry": text(getattr(s, "entry_action", None)),
                        "do": text(getattr(s, "do_action", None)),
                        "exit": text(getattr(s, "exit_action", None))} for s in sm.states],
            "transitions": [{"id": t.element_id,
                             "source": t.transition_source.name if t.transition_source else None,
                             "target": t.transition_target.name if t.transition_target else None,
                             "trigger": text(getattr(t, "trigger_event", None)),
                             "guard": text(t.guard), "effect": text(t.effect)}
                            for t in sm.transitions],
        }

    out = {"part": {"id": part.element_id, "name": part.name, "kind": part.kind},
           "can_own": can_own_state_machine(part),
           "machines": [one(sm) for sm in state_machines_of(part)], "inherited": []}
    if is_part_usage(part):
        from engine.structure import definition_of
        d = definition_of(part)
        if d is not None:
            out["inherited"] = [{**one(sm), "from": d.name, "from_id": d.element_id}
                                for sm in state_machines_of(d)]
    return out


# Patch PartDefinition with convenience methods so callers can write
# `vehicle.attach_state_machine("VehicleSM")`. Doing this here keeps
# the SM module optional — until imported, PartDefinition is unchanged.
for _cls in (PartDefinition, PartUsage):
    _cls.attach_state_machine = (   # type: ignore[attr-defined]
        lambda self, name, **kw: attach_state_machine(self, name, **kw)
    )
    _cls.state_machines = (         # type: ignore[attr-defined]
        property(lambda self: state_machines_of(self))
    )


# StateUsage.entry_action / do_action / exit_action and TransitionUsage.trigger_event /
# guard / effect are compatibility properties over the spec structure
# (StateSubactionMembership, TransitionFeatureMembership): see sysmlv2.definitions.
