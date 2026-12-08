"""Simulation operations shared by the web API and the MCP tools.

Each front-end session keeps at most one running simulation in a
:class:`SimService`. Operations take and return plain JSON-able values, so the
adapters only translate requests and errors. A simulation refers to the model
it was started on; when the session switches to another project the
simulation is dropped and must be started again.
"""
from __future__ import annotations

from typing import Any, Optional

from .kernel import Simulation, SimulationError
from .recorder import json_value
from .scenario import Scenario, ScenarioError, find_root, run_scenario


class SimServiceError(ValueError):
    """A request the simulation service refuses; the message is for the user."""


def _number(value: Any, what: str) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise SimServiceError(f"{what} must be a number")
    try:
        out = float(value)
    except (TypeError, ValueError) as ex:
        raise SimServiceError(f"{what} must be a number") from ex
    if out < 0:
        raise SimServiceError(f"{what} must be >= 0")
    return out


class SimService:
    def __init__(self) -> None:
        self.sim: Optional[Simulation] = None
        self._repo: Any = None

    def _current(self, repo: Any) -> Simulation:
        if self.sim is None or self._repo is not repo:
            self.sim = None
            raise SimServiceError("no simulation running: start one first")
        return self.sim

    # --- queries that need no running simulation ---------------------------------
    @staticmethod
    def roots(repo: Any) -> dict:
        """Parts that can be simulated: those with parts below them or state machines, counting
        the machines of every component in the hierarchy (and of their definitions)."""
        from sysmlv2.definitions import is_part_definition
        from sysmlv2.state_machines import state_machines_of
        from engine.structure import component_tree, components_of, definition_of
        try:
            default = find_root(repo, None).element_id
        except ScenarioError:
            default = None
        out = []
        for e in repo.root_package.walk():
            if not is_part_definition(e):
                continue
            machines = 0
            for comp, _depth, _parent in component_tree(e):
                owners = {id(o): o for o in (comp, definition_of(comp)) if o is not None}
                machines += sum(len(state_machines_of(o)) for o in owners.values())
            parts = len(components_of(e))
            if machines or parts:
                out.append({"id": e.element_id, "name": e.name, "qualified_name": e.qualified_name,
                            "machines": machines, "parts": parts})
        return {"roots": out, "default": default}

    # --- operations ------------------------------------------------------------
    def start(self, repo: Any, root: Optional[str] = None, *, max_steps: Any = None) -> dict:
        try:
            element = find_root(repo, root)
            self.sim = Simulation(element, max_steps=int(max_steps or 1_000_000))
        except (ScenarioError, SimulationError, ValueError) as ex:
            raise SimServiceError(str(ex)) from ex
        self._repo = repo
        self.sim.start()
        return self.status(repo)

    def send(self, repo: Any, event: str, to: Optional[str] = None,
             payload: Optional[dict] = None, delay: Any = None) -> dict:
        sim = self._current(repo)
        if not isinstance(event, str) or not event.strip():
            raise SimServiceError("event name is required")
        if payload is not None and not isinstance(payload, dict):
            raise SimServiceError("payload must be an object")
        try:
            sim.post(to or "", event.strip(), payload or {}, delay=_number(delay, "delay") or 0.0)
        except SimulationError as ex:
            raise SimServiceError(str(ex)) from ex
        return self.status(repo)

    def set(self, repo: Any, values: dict) -> dict:
        sim = self._current(repo)
        if not isinstance(values, dict) or not values:
            raise SimServiceError("values must map 'instance.attribute' to a value")
        try:
            for ref, value in values.items():
                sim.set_attribute(ref, value)
        except SimulationError as ex:
            raise SimServiceError(str(ex)) from ex
        return self.status(repo)

    def run(self, repo: Any, until: Any = None, steps: Any = None, duration: Any = None) -> dict:
        sim = self._current(repo)
        end = _number(until, "until")
        span = _number(duration, "duration")
        if span is not None:
            end = sim.now + span
        limit = _number(steps, "steps")
        if end is None and limit is None:
            limit = 10_000          # an open-ended run must still return
        ran = sim.run(until=end, max_steps=int(limit) if limit is not None else None)
        return {**self.status(repo), "ran": ran}

    def status(self, repo: Any) -> dict:
        sim = self._current(repo)
        return {**sim.status(), "running": True, "coverage": sim.coverage(),
                "summary": sim.recorder.summary()}

    def trace(self, repo: Any, since: Any = 0, limit: Any = 1000) -> dict:
        sim = self._current(repo)
        start = int(_number(since, "since") or 0)
        count = int(_number(limit, "limit") or 1000)
        entries = sim.recorder.trace_dicts(start)[:count]
        return {"since": start, "next": start + len(entries),
                "total": len(sim.recorder.entries), "entries": entries}

    def structure(self, repo: Any) -> dict:
        sim = self._current(repo)
        return {"behaviours": [e.structure() for e in sim.engines]}

    def scenario(self, repo: Any, spec: Any) -> dict:
        try:
            result = run_scenario(repo, Scenario.from_dict(spec))
        except (ScenarioError, SimulationError, ValueError) as ex:
            raise SimServiceError(str(ex)) from ex
        self.sim, self._repo = result.sim, repo
        out = result.to_dict()
        out["trace"] = out["trace"][-2000:]          # the full trace stays on the server
        out["trace_total"] = len(result.sim.recorder.entries)
        return json_value(out)

    def stop(self) -> dict:
        self.sim, self._repo = None, None
        return {"stopped": True}
