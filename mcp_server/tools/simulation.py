"""MCP tools for simulation (docs/SIMULATION_PLAN.md).

An agent starts a simulation of a part, sends events, sets attributes, runs
virtual time forward and reads the state, trace and coverage; or runs a whole
scenario with expectations in one call. The model itself is not changed.
"""
from __future__ import annotations

from typing import Any

from mcp_server.core import SESSION, _err, _ok
from sysml_sim.service import SimService, SimServiceError

_SERVICE = SimService()


def _call(fn, *args: Any, **kwargs: Any) -> dict:
    try:
        return _ok(fn(*args, **kwargs))
    except SimServiceError as ex:
        return _err(str(ex))


def tool_sim_start(root: str = "", max_steps: int = 0) -> dict:
    return _call(_SERVICE.start, SESSION.repo, root or None, max_steps=max_steps or None)


def tool_sim_send(event: str, to: str = "", payload: Any = None, delay: Any = None) -> dict:
    return _call(_SERVICE.send, SESSION.repo, event, to, payload, delay)


def tool_sim_set(values: Any) -> dict:
    return _call(_SERVICE.set, SESSION.repo, values)


def tool_sim_run(until: Any = None, duration: Any = None, steps: Any = None) -> dict:
    return _call(_SERVICE.run, SESSION.repo, until, steps, duration)


def tool_sim_status() -> dict:
    return _call(_SERVICE.status, SESSION.repo)


def tool_sim_trace(since: int = 0, limit: int = 200) -> dict:
    return _call(_SERVICE.trace, SESSION.repo, since, limit)


def tool_sim_run_scenario(scenario: Any) -> dict:
    return _call(_SERVICE.scenario, SESSION.repo, scenario)


def _tool(name: str, description: str, handler, properties: dict, required: list) -> dict:
    return {"name": name, "description": description, "handler": handler,
            "inputSchema": {"type": "object", "properties": properties, "required": required}}


_NUM = {"type": "number"}
TOOLS = [
    _tool("sysml_sim_start",
          "Start a simulation of a part (definition or usage: id, qualified name or name; "
          "optional when the model has one top-level part). Builds one instance per part usage "
          "and starts every state machine. Returns the status.",
          tool_sim_start, {"root": {"type": "string"}, "max_steps": {"type": "integer"}}, []),
    _tool("sysml_sim_send",
          "Send an event to an instance (path such as 'controller' or 'System.engine') now or "
          "after a delay in seconds, with an optional payload object.",
          tool_sim_send, {"event": {"type": "string"}, "to": {"type": "string"},
                          "payload": {"type": "object"}, "delay": _NUM}, ["event"]),
    _tool("sysml_sim_set",
          "Set instance attributes: {'instance.attribute': value, ...}.",
          tool_sim_set, {"values": {"type": "object"}}, ["values"]),
    _tool("sysml_sim_run",
          "Advance virtual time: to an absolute time ('until'), by a duration, or by a number of "
          "steps. Returns the status with active states, attributes and coverage.",
          tool_sim_run, {"until": _NUM, "duration": _NUM, "steps": {"type": "integer"}}, []),
    _tool("sysml_sim_status",
          "Current simulation time, active state of every state machine, attribute values, "
          "coverage and trace summary.", tool_sim_status, {}, []),
    _tool("sysml_sim_trace",
          "Trace entries (time, instance, kind, text) from index 'since', at most 'limit'.",
          tool_sim_trace, {"since": {"type": "integer"}, "limit": {"type": "integer"}}, []),
    _tool("sysml_sim_run_scenario",
          "Run a scenario in one call: {root, until, steps: [{at, send, to, payload} | "
          "{at, set: {...}} | {at, expect: {state: {...}, attr: {...}}}]}. Returns pass/fail per "
          "expectation, coverage, final status and the trace.",
          tool_sim_run_scenario, {"scenario": {"type": "object"}}, ["scenario"]),
]
