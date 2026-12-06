"""Assistant API: chat with a local LLM that builds and simulates the open model.

GET  /api/assistant/config   settings (provider, server URL, model, tool set) and tool names
POST /api/assistant/config   change settings (the server URL must stay local, see sysml_agent.config)
GET  /api/assistant/models   models the server offers
POST /api/assistant/chat     {message} -> {events: [...]}: what the assistant did and answered
POST /api/assistant/reset    forget the conversation

The assistant calls the MCP tools (sysml_agent.toolset) on the studio's own
project: each call runs with the MCP session bound to this web session's
model, and its simulation tools use the Simulation tab's simulation, so what
the assistant builds or runs shows up in the studio. One chat message is one
undo step ("Assistant: ..."); settings, model lists and resets are not.
"""
from __future__ import annotations

import threading
from typing import Any

from sysml_agent import Agent, AssistantConfig, LLMError, tool_specs
from sysml_agent.toolset import BLOCKED, TOOLSETS
from webapp.core import Session, err, ok, register_undo_label, route, session

_LOCK = threading.Lock()          # one tool call at a time: the MCP session is shared
_STATE: dict[int, dict] = {}       # per web session: config, agent, MCP runtime state


def _state(s: Session) -> dict:
    st = _STATE.get(id(s))
    if st is None:
        st = _STATE[id(s)] = {"config": AssistantConfig(), "agent": None,
                              "runners": {}, "plugin_state": {}}
    return st


def _executor(s: Session):
    """Run an MCP tool against the studio's model (and the Simulation tab's simulation)."""
    from mcp_server import core as mcp_core
    from mcp_server.server import TOOL_BY_NAME
    from mcp_server.tools import simulation as mcp_sim
    from webapp.routes.simulation import _service as web_sim_service

    st = _state(s)

    def run(name: str, args: dict) -> Any:
        tool = TOOL_BY_NAME.get(name)
        if tool is None or name in BLOCKED:
            return {"ok": False, "error": f"unknown tool {name!r}"}
        args = {k: v for k, v in (args or {}).items() if k != "path"}
        with _LOCK:
            mcp = mcp_core.SESSION
            saved = (mcp.repo, mcp.runners, mcp.plugin_state, mcp_sim._SERVICE)
            mcp.repo, mcp.runners, mcp.plugin_state = s.repo, st["runners"], st["plugin_state"]
            mcp_sim._SERVICE = web_sim_service(s)
            try:
                result = tool["handler"](**args)
            except TypeError as ex:
                result = {"ok": False, "error": f"bad arguments for {name}: {ex}"}
            finally:
                switched = mcp.repo is not s.repo
                new_repo = mcp.repo
                mcp.repo, mcp.runners, mcp.plugin_state, mcp_sim._SERVICE = saved
            if switched:                       # e.g. sysml_import_sysml_text mode "new"
                s.set_repo(new_repo)
            return result
    return run


def _agent(s: Session) -> Agent:
    st = _state(s)
    if st["agent"] is None:
        cfg: AssistantConfig = st["config"]
        st["agent"] = Agent(cfg.provider_instance(), tool_specs(TOOLSETS[cfg.toolset]), _executor(s))
    return st["agent"]


def _body(req: dict) -> dict:
    b = req.get("body")
    return b if isinstance(b, dict) else {}


@route("GET", r"^/api/assistant/config$")
def api_assistant_config(_req: dict):
    cfg: AssistantConfig = _state(session())["config"]
    return ok({**cfg.public(), "tools": [t["name"] for t in tool_specs(TOOLSETS[cfg.toolset])]})


@route("POST", r"^/api/assistant/config$")
def api_assistant_set_config(req: dict):
    st = _state(session())
    try:
        st["config"] = st["config"].update(_body(req))
    except (LLMError, TypeError, ValueError) as ex:
        return err(str(ex))
    st["agent"] = None                  # new provider / tools: start a fresh conversation
    cfg = st["config"]
    return ok({**cfg.public(), "tools": [t["name"] for t in tool_specs(TOOLSETS[cfg.toolset])]})


@route("GET", r"^/api/assistant/models$")
def api_assistant_models(_req: dict):
    cfg: AssistantConfig = _state(session())["config"]
    try:
        return ok({"models": cfg.provider_instance().models(), "reachable": True})
    except LLMError as ex:            # not running yet is normal: say so, without an HTTP error
        return ok({"models": [], "reachable": False, "error": str(ex)})


@route("POST", r"^/api/assistant/chat$")
def api_assistant_chat(req: dict):
    message = _body(req).get("message")
    if not isinstance(message, str) or not message.strip():
        return err("message is required")
    if len(message) > 20_000:
        return err("message is too long (20,000 characters at most)")
    s = session()
    try:
        agent = _agent(s)
    except LLMError as ex:
        return err(str(ex))
    events = agent.chat(message.strip())
    from sysml_sim.recorder import json_value
    return ok({"events": json_value(events),
               "failed": any(e["type"] == "error" for e in events)})


@route("POST", r"^/api/assistant/reset$")
def api_assistant_reset(_req: dict):
    st = _state(session())
    if st["agent"] is not None:
        st["agent"].reset()
    return ok({"reset": True})


def _chat_label(ctx) -> str:
    text = " ".join(str(ctx.body.get("message") or "").split())
    return "Assistant: " + (text[:48] + "…" if len(text) > 48 else text)


register_undo_label("POST", r"^/api/assistant/chat$", _chat_label)
