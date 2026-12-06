"""Scenario files: stimuli and expectations over time, and running them.

A scenario is JSON (or the equivalent dict)::

    {
      "root": "TrafficSystem",          # part definition or usage: id, qualified name or name
      "until": 120,                      # optional end time in seconds
      "max_steps": 100000,               # optional
      "steps": [
        {"at": 0,  "send": "powerOn", "to": "controller", "payload": {"mode": 1}},
        {"at": 5,  "set": {"controller.carWaiting": true}},
        {"at": 30, "expect": {"state": {"controller": "NorthSouthGreen"},
                              "attr":  {"controller.cycles": 1,
                                        "controller.temp": {"min": 20, "max": 25}}}}
      ]
    }

``expect`` runs after everything else due at the same time. A ``state``
expectation passes when any state machine of the instance is in that state
(``"Machine.State"`` names the machine too). An ``attr`` expectation compares
with ``==`` (numbers within 1e-9) or checks a ``min``/``max`` range.
Expectations later than ``until`` fail as "not reached".
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from kerml.elements import Element
from sysmlv2.definitions import is_part_definition, is_part_usage

from .kernel import Simulation, SimulationError
from .recorder import Expectation


class ScenarioError(ValueError):
    """The scenario file is malformed or names something the model does not have."""


_STEP_KINDS = ("send", "set", "expect")


@dataclass
class Scenario:
    root: Optional[str] = None
    until: Optional[float] = None
    max_steps: int = 1_000_000
    steps: list[dict] = field(default_factory=list)
    name: str = ""

    @classmethod
    def from_dict(cls, data: Any, *, name: str = "") -> "Scenario":
        if not isinstance(data, dict):
            raise ScenarioError("a scenario is a JSON object")
        unknown = set(data) - {"root", "until", "max_steps", "steps", "name", "description"}
        if unknown:
            raise ScenarioError(f"unknown scenario keys: {sorted(unknown)}")
        steps = data.get("steps", [])
        if not isinstance(steps, list):
            raise ScenarioError("'steps' must be a list")
        for i, s in enumerate(steps):
            if not isinstance(s, dict):
                raise ScenarioError(f"step {i}: must be an object")
            kinds = [k for k in _STEP_KINDS if k in s]
            if len(kinds) != 1:
                raise ScenarioError(f"step {i}: needs exactly one of {list(_STEP_KINDS)}")
            at = s.get("at", 0)
            if not isinstance(at, (int, float)) or isinstance(at, bool) or not math.isfinite(at) or at < 0:
                raise ScenarioError(f"step {i}: 'at' must be a time >= 0 in seconds")
            if "send" in s and not isinstance(s["send"], str):
                raise ScenarioError(f"step {i}: 'send' must be an event name")
            if "set" in s and not isinstance(s["set"], dict):
                raise ScenarioError(f"step {i}: 'set' must map 'instance.attribute' to a value")
            if "expect" in s and not isinstance(s["expect"], dict):
                raise ScenarioError(f"step {i}: 'expect' must be an object")
        until = data.get("until")
        if until is not None and (not isinstance(until, (int, float)) or until < 0):
            raise ScenarioError("'until' must be a time >= 0")
        return cls(root=data.get("root"), until=until,
                   max_steps=int(data.get("max_steps", 1_000_000)), steps=steps,
                   name=str(data.get("name") or name))

    @classmethod
    def load(cls, path: str | Path) -> "Scenario":
        p = Path(path)
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as ex:
            raise ScenarioError(f"{p.name}: not valid JSON: {ex}") from ex
        return cls.from_dict(data, name=p.stem)


def find_root(repo: Any, ref: Optional[str]) -> Element:
    """The part to simulate: by id, qualified name or name; or the only candidate."""
    parts = [e for e in repo.root_package.walk() if is_part_definition(e) or is_part_usage(e)]
    if ref:
        for e in parts:
            if ref in (e.element_id, e.qualified_name, e.name):
                return e
        raise ScenarioError(f"no part {ref!r} in the model")
    from sysmlv2.state_machines import StateMachineDefinition
    candidates = [e for e in parts if is_part_definition(e)
                  and (any(isinstance(c, StateMachineDefinition) for c in e.children)
                       or any(is_part_usage(c) for c in e.children))]
    used = {id(t) for e in parts if is_part_usage(e) for t in getattr(e, "types", [])}
    top = [e for e in candidates if id(e) not in used]
    if len(top) == 1:
        return top[0]
    raise ScenarioError("name the part to simulate with 'root' "
                        f"(candidates: {sorted(e.name or '?' for e in top) or 'none'})")


@dataclass
class SimulationResult:
    sim: Simulation
    scenario: Scenario

    @property
    def passed(self) -> bool:
        return (all(x.passed for x in self.sim.recorder.expectations)
                and not self.sim.recorder.errors and not self.sim.stopped_reason)

    def to_dict(self) -> dict:
        rec = self.sim.recorder
        return {"scenario": self.scenario.name, "root": self.sim.root.path,
                "passed": self.passed, "end_time": self.sim.now,
                "summary": rec.summary(), "expectations": rec.expectation_dicts(),
                "coverage": self.sim.coverage(), "final": self.sim.status(),
                "trace": rec.trace_dicts()}


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) \
            and not isinstance(a, bool) and not isinstance(b, bool):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def check_expectations(sim: Simulation, spec: dict) -> None:
    """Evaluate one ``expect`` object now and record the results."""
    for path, wanted in (spec.get("state") or {}).items():
        try:
            inst = sim.resolve(path)
            states = [b for b in (e.status() for e in inst.engines) if b.get("kind") == "state_machine"]
            names = [s["state"] for s in states] + [f"{s['name']}.{s['state']}" for s in states]
            ok, actual, where = wanted in names, [s["state"] for s in states], inst.path
        except SimulationError as ex:
            ok, actual, where = False, str(ex), path
        sim.recorder.expect(Expectation(sim.now, "state", path, wanted, actual, ok), where)
    for ref, wanted in (spec.get("attr") or {}).items():
        try:
            inst, name = sim.split_attribute(ref)
            actual, where = inst.attributes[name], inst.path
            if isinstance(wanted, dict) and set(wanted) <= {"min", "max"}:
                ok = (isinstance(actual, (int, float))
                      and ("min" not in wanted or actual >= wanted["min"])
                      and ("max" not in wanted or actual <= wanted["max"]))
            else:
                ok = _close(actual, wanted)
        except SimulationError as ex:
            ok, actual, where = False, str(ex), ref
        sim.recorder.expect(Expectation(sim.now, "attr", ref, wanted, actual, ok), where)


def schedule_steps(sim: Simulation, scenario: Scenario) -> None:
    for i, step in enumerate(scenario.steps):
        at = float(step.get("at", 0))
        if "send" in step:
            try:
                target = sim.resolve(step.get("to") or "")
            except SimulationError as ex:
                raise ScenarioError(f"step {i}: {ex}") from ex
            sim.post(target, step["send"], step.get("payload") or {}, at=at)
        elif "set" in step:
            for ref in step["set"]:
                try:
                    sim.split_attribute(ref)
                except SimulationError as ex:
                    raise ScenarioError(f"step {i}: {ex}") from ex
            values = dict(step["set"])
            sim.schedule(at, lambda values=values: [sim.set_attribute(r, v, settle=False)
                                                    for r, v in values.items()],
                         f"set {sorted(values)}")
        else:
            spec = step["expect"]
            if scenario.until is not None and at > scenario.until:
                for path, wanted in (spec.get("state") or {}).items():
                    sim.recorder.expect(Expectation(at, "state", path, wanted, None, False,
                                                    "not reached"))
                for ref, wanted in (spec.get("attr") or {}).items():
                    sim.recorder.expect(Expectation(at, "attr", ref, wanted, None, False,
                                                    "not reached"))
                continue
            sim.schedule(at, lambda spec=spec: check_expectations(sim, spec),
                         f"expect at {at}", priority=1)


def run_scenario(repo: Any, scenario: Scenario | dict) -> SimulationResult:
    """Build the instances, apply the scenario, run it and return the result."""
    sc = scenario if isinstance(scenario, Scenario) else Scenario.from_dict(scenario)
    sim = Simulation(find_root(repo, sc.root), max_steps=sc.max_steps)
    sim.start()
    schedule_steps(sim, sc)
    sim.run(until=sc.until)
    return SimulationResult(sim, sc)
