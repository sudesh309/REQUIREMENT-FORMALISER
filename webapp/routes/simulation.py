"""Simulation API (docs/SIMULATION_PLAN.md): start, stimulate, run and inspect.

The simulation runs on the session's model without changing it, so these
requests do not create undo steps (see ``webapp/routes/undo.py``).
"""
from __future__ import annotations

from typing import Any

from sysml_sim.service import SimService, SimServiceError
from webapp.core import Session, err, ok, route, session

_SERVICES: dict[int, SimService] = {}


def _service(s: Session) -> SimService:
    return _SERVICES.setdefault(id(s), SimService())


def _body(req: dict) -> dict:
    body = req.get("body")
    return body if isinstance(body, dict) else {}


def _call(fn, *args: Any, **kwargs: Any):
    try:
        return ok(fn(*args, **kwargs))
    except SimServiceError as ex:
        return err(str(ex))


@route("POST", r"^/api/sim/start$")
def api_sim_start(req: dict):
    b, s = _body(req), session()
    return _call(_service(s).start, s.repo, b.get("root"), max_steps=b.get("max_steps"))


@route("POST", r"^/api/sim/send$")
def api_sim_send(req: dict):
    b, s = _body(req), session()
    return _call(_service(s).send, s.repo, b.get("event"), b.get("to"), b.get("payload"),
                 b.get("delay"))


@route("POST", r"^/api/sim/set$")
def api_sim_set(req: dict):
    b, s = _body(req), session()
    return _call(_service(s).set, s.repo, b.get("values"))


@route("POST", r"^/api/sim/run$")
def api_sim_run(req: dict):
    b, s = _body(req), session()
    return _call(_service(s).run, s.repo, b.get("until"), b.get("steps"), b.get("duration"))


@route("GET", r"^/api/sim/status$")
def api_sim_status(_req: dict):
    """The running simulation, or ``{"running": false}`` (not an error: nothing started yet)."""
    s = session()
    try:
        return ok(_service(s).status(s.repo))
    except SimServiceError as ex:
        return ok({"running": False, "message": str(ex)})


@route("GET", r"^/api/sim/trace$")
def api_sim_trace(req: dict):
    q, s = req.get("query") or {}, session()
    return _call(_service(s).trace, s.repo, q.get("since", 0), q.get("limit", 1000))


@route("POST", r"^/api/sim/scenario$")
def api_sim_scenario(req: dict):
    s = session()
    return _call(_service(s).scenario, s.repo, req.get("body"))


@route("POST", r"^/api/sim/stop$")
def api_sim_stop(_req: dict):
    return _call(_service(session()).stop)


@route("GET", r"^/api/sim/roots$")
def api_sim_roots(_req: dict):
    return ok(SimService.roots(session().repo))


@route("GET", r"^/api/sim/structure$")
def api_sim_structure(_req: dict):
    s = session()
    return _call(_service(s).structure, s.repo)
