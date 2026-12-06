"""State machine engine: runs the state machines of every part instance.

Semantics (docs/SIMULATION_PLAN.md, section 4):

- Start: enter the initial state (entry action, ``do`` action recorded, timers
  of its outgoing transitions armed). A machine without an initial state is
  reported and stays idle.
- Triggers, read from a transition's trigger text:
  ``E`` or ``accept E`` (signal; ``accept E via p`` only matches events that
  arrived through port ``p``), ``after <time>`` (relative to entering the
  source state; units such as ``200 [ms]`` or ``2 min`` are converted to
  seconds), ``at <time>`` (absolute time), ``when <expr>`` (fires when the
  expression changes from false to true; it is evaluated after every step),
  and no trigger (a completion transition, taken as soon as its guard holds).
- A transition fires when its trigger matches and its guard is true: exit
  action of the source, effect, then entry into the target. Several enabled
  transitions: the first in declaration order fires and a warning is logged.
- Entering a final state stops the machine.

Flat states only in this step; nested and parallel states come with step S1.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from engine.units import UnitError, convert, parse_quantity
from kerml.elements import Element
from sysmlv2.definitions import StateUsage, TransitionUsage
from sysmlv2.state_machines import StateMachineDefinition

from .engines import BehaviorEngine, register_engine
from .expressions import SimExpressionError
from .instances import Instance
from .kernel import Event, Simulation


@dataclass(frozen=True)
class Trigger:
    kind: str                   # "signal", "after", "at", "when", "completion", "invalid"
    name: str = ""              # signal name, or the expression text for "when"
    seconds: float = 0.0        # for "after" / "at"
    port: str = ""              # for "accept E via p"
    error: str = ""


_ACCEPT = re.compile(r"^(?:accept\s+)?([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*[\w:]+)?(?:\s+via\s+([A-Za-z_]\w*))?$")


def parse_time(text: str) -> float:
    """``'5'``, ``'5 s'``, ``'5 [s]'``, ``'200 [ms]'``, ``'2 min'`` -> seconds."""
    t = text.strip().replace("[", " ").replace("]", " ").strip()
    value, unit = parse_quantity(t)
    return float(convert(value, unit, "s")) if unit else float(value)


def parse_trigger(text: Optional[str]) -> Trigger:
    if text is None or not str(text).strip():
        return Trigger("completion")
    t = str(text).strip()
    head, _, rest = t.partition(" ")
    rest = rest.strip()
    try:
        if head in ("after", "at") and rest:
            return Trigger(head, seconds=parse_time(rest))
    except (UnitError, ValueError, TypeError) as ex:
        return Trigger("invalid", t, error=f"bad time {rest!r}: {ex}")
    if head == "when" and rest:
        return Trigger("when", rest)
    m = _ACCEPT.match(t)
    if m:
        return Trigger("signal", m.group(1), port=m.group(2) or "")
    return Trigger("invalid", t, error=f"cannot read trigger {t!r}")


def _guard_text(guard: Any) -> str:
    return guard if isinstance(guard, str) else ("<callable>" if callable(guard) else repr(guard))


class StateMachineEngine(BehaviorEngine):
    kind = "state_machine"

    def __init__(self, sim: Simulation, instance: Instance, sm: StateMachineDefinition) -> None:
        super().__init__(sim, instance, sm)
        self.sm = sm
        self.current: Optional[StateUsage] = None
        self.done = False
        self.entered_at = 0.0
        self.visited: set[int] = set()
        self.fired: set[int] = set()
        self._timers: list[int] = []
        self._when_last: dict[int, bool] = {}
        self._triggers: dict[int, Trigger] = {}
        for t in sm.transitions:
            trig = parse_trigger(getattr(t, "trigger_event", None))
            self._triggers[id(t)] = trig

    # --- helpers --------------------------------------------------------------
    def _trigger(self, t: TransitionUsage) -> Trigger:
        return self._triggers[id(t)]

    def _outgoing(self) -> list[TransitionUsage]:
        return self.sm.transitions_from(self.current) if self.current is not None else []

    def _label(self, t: TransitionUsage) -> str:
        src = t.transition_source.name if t.transition_source else "?"
        dst = t.transition_target.name if t.transition_target else "?"
        trig = getattr(t, "trigger_event", None)
        return f"{src} -> {dst}" + (f" [{trig}]" if trig else "")

    def _guard_ok(self, t: TransitionUsage, payload: dict) -> bool:
        guard = getattr(t, "guard", None)
        if guard is None or guard == "":
            return True
        if callable(guard):
            try:
                return bool(guard(dict(payload)))
            except Exception as ex:  # noqa: BLE001 - a model callable must not end the run
                self.sim.record(self.instance, "error", f"guard of {self._label(t)}: {ex}")
                return False
        if isinstance(guard, str):
            try:
                return bool(self.sim.evaluate(guard, self.instance, payload))
            except SimExpressionError as ex:
                self.sim.record(self.instance, "error",
                                f"guard [{guard}] of {self._label(t)}: {ex}")
                return False
        return bool(guard)

    def _choose(self, candidates: Iterable[TransitionUsage], payload: dict,
                why: str) -> Optional[TransitionUsage]:
        enabled = [t for t in candidates if self._guard_ok(t, payload)]
        if len(enabled) > 1:
            self.sim.record(self.instance, "warning",
                            f"{self.sm.name}: {len(enabled)} transitions enabled by {why}; "
                            f"taking {self._label(enabled[0])}")
        return enabled[0] if enabled else None

    # --- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        for t in self.sm.transitions:
            trig = self._trigger(t)
            if trig.kind == "invalid":
                self.sim.record(self.instance, "warning",
                                f"{self.sm.name}: transition {self._label(t)}: {trig.error}")
        init = self.sm.initial_state
        if init is None:
            self.sim.record(self.instance, "warning", f"{self.sm.name} has no initial state")
            self.done = True
            return
        self._enter(init, {})

    def _enter(self, state: StateUsage, payload: dict) -> None:
        self.current = state
        self.entered_at = self.sim.now
        self.visited.add(id(state))
        self.sim.record(self.instance, "enter", f"{self.sm.name}.{state.name}",
                        machine=self.sm.name, state=state.name)
        self.sim.run_action(getattr(state, "entry_action", None), self.instance, payload,
                            where=f"entry of {state.name}")
        do = getattr(state, "do_action", None)
        if do:
            self.sim.run_action(do, self.instance, payload, where=f"do of {state.name}")
        if getattr(state, "is_final", False) or state in getattr(self.sm, "final_states", ()):
            self.done = True
            self.sim.record(self.instance, "final", f"{self.sm.name} finished in {state.name}",
                            machine=self.sm.name, state=state.name)
            return
        self._arm_timers()

    def _arm_timers(self) -> None:
        for t in self._outgoing():
            trig = self._trigger(t)
            if trig.kind not in ("after", "at"):
                continue
            due = self.sim.now + trig.seconds if trig.kind == "after" else trig.seconds
            if trig.kind == "at" and due < self.sim.now:
                continue
            state = self.current
            self._timers.append(self.sim.schedule(
                due, lambda t=t, state=state: self._timer_fired(t, state),
                f"{self.instance.path}:{self._label(t)}"))

    def _timer_fired(self, t: TransitionUsage, state: Optional[StateUsage]) -> None:
        if self.done or self.current is not state:
            return
        self.sim.record(self.instance, "timer", f"{self.sm.name}: {self._label(t)}")
        if self._guard_ok(t, {}):
            self._fire(t, {})

    def _exit(self, payload: dict) -> None:
        for h in self._timers:
            self.sim.cancel(h)
        self._timers.clear()
        state = self.current
        if state is None:
            return
        self.sim.run_action(getattr(state, "exit_action", None), self.instance, payload,
                            where=f"exit of {state.name}")
        self.sim.record(self.instance, "exit", f"{self.sm.name}.{state.name}",
                        machine=self.sm.name, state=state.name)

    def _fire(self, t: TransitionUsage, payload: dict) -> None:
        target = t.transition_target
        self._exit(payload)
        self.fired.add(id(t))
        self.sim.record(self.instance, "transition", f"{self.sm.name}: {self._label(t)}",
                        machine=self.sm.name, transition=t.name,
                        source=t.transition_source.name if t.transition_source else None,
                        target=target.name if target else None)
        self.sim.run_action(getattr(t, "effect", None), self.instance, payload,
                            where=f"effect of {self._label(t)}")
        if target is None:
            self.sim.record(self.instance, "error", f"{self._label(t)} has no target")
            self.current, self.done = None, True
            return
        self._enter(target, payload)

    # --- kernel interface ---------------------------------------------------------
    def accept(self, event: Event) -> bool:
        if self.done or self.current is None:
            return False
        candidates = [t for t in self._outgoing()
                      if self._trigger(t).kind == "signal" and self._trigger(t).name == event.name
                      and (not self._trigger(t).port or self._trigger(t).port == event.via)]
        if not candidates:
            return False
        t = self._choose(candidates, event.payload, f"event {event.name}")
        if t is None:
            self.sim.record(self.instance, "discard",
                            f"{event.name}: guards false in {self.sm.name}.{self.current.name}",
                            event=event.name)
            return True          # matched by trigger: consumed, even though no guard held
        self._fire(t, event.payload)
        return True

    def settle(self) -> bool:
        if self.done or self.current is None:
            return False
        out = self._outgoing()
        t = self._choose([t for t in out if self._trigger(t).kind == "completion"], {},
                         "completion")
        if t is not None:
            self._fire(t, {})
            return True
        rising: list[TransitionUsage] = []
        for t in out:
            trig = self._trigger(t)
            if trig.kind != "when":
                continue
            try:
                value = bool(self.sim.evaluate(trig.name, self.instance))
            except SimExpressionError as ex:
                self.sim.record(self.instance, "error", f"when {trig.name}: {ex}")
                value = False
            was = self._when_last.get(id(t), False)
            self._when_last[id(t)] = value
            if value and not was:
                rising.append(t)
        if rising:
            t = self._choose(rising, {}, "change trigger")
            if t is not None:
                self._fire(t, {})
                return True
        return False

    # --- reports ---------------------------------------------------------------------
    def status(self) -> dict:
        return {"kind": self.kind, "name": self.sm.name, "element_id": self.sm.element_id,
                "state": self.current.name if self.current else None,
                "state_id": self.current.element_id if self.current else None,
                "since": self.entered_at, "done": self.done}

    def structure(self) -> dict:
        """States and transitions of the machine, for drawing it."""
        finals = set(map(id, getattr(self.sm, "final_states", ())))
        return {
            "kind": self.kind, "name": self.sm.name, "element_id": self.sm.element_id,
            "instance": self.instance.path,
            "states": [{"name": s.name, "id": s.element_id,
                        "initial": s is self.sm.initial_state,
                        "final": bool(getattr(s, "is_final", False)) or id(s) in finals}
                       for s in self.sm.states],
            "transitions": [{"id": t.element_id, "label": self._label(t),
                             "source": t.transition_source.name if t.transition_source else None,
                             "target": t.transition_target.name if t.transition_target else None,
                             "trigger": getattr(t, "trigger_event", None),
                             "guard": _guard_text(t.guard) if getattr(t, "guard", None) else None}
                            for t in self.sm.transitions],
        }

    def coverage(self) -> dict:
        states = self.sm.states
        transitions = self.sm.transitions
        return {
            "kind": self.kind, "name": self.name, "machine": self.sm.name,
            "instance": self.instance.path,
            "states_visited": sum(1 for s in states if id(s) in self.visited),
            "states_total": len(states),
            "transitions_fired": sum(1 for t in transitions if id(t) in self.fired),
            "transitions_total": len(transitions),
            "unvisited_states": [s.name for s in states if id(s) not in self.visited],
            "unfired_transitions": [self._label(t) for t in transitions if id(t) not in self.fired],
        }


def _discover(instance: Instance) -> list[Element]:
    out: list[Element] = []
    for owner in instance.owners():
        out += [c for c in owner.children if isinstance(c, StateMachineDefinition)]
    return out


register_engine("state_machine", _discover, StateMachineEngine)
