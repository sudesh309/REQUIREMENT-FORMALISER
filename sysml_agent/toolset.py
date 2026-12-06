"""Which MCP tools the assistant offers the model.

Small local models choose tools far better from a short, focused list than
from all 140+ MCP tools, so tool sets are curated:

- ``core``: inspect the model, build parts, attributes, ports, connectors and
  state machines, check the model, and simulate it;
- ``extended``: ``core`` plus requirements, links, interfaces and stereotypes.

Tools that read or write files or switch projects (open, save, new project,
imports from paths, exports to paths) are never offered: the assistant works
on the model that is open.
"""
from __future__ import annotations

from typing import Any, Callable

CORE = [
    # inspect
    "sysml_tree", "sysml_list_elements", "sysml_get_element", "sysml_arch_tree",
    # build
    "sysml_new_architecture", "sysml_create_element", "sysml_add_component", "sysml_add_port",
    "sysml_connect_ports", "sysml_set_property", "sysml_rename_element", "sysml_delete_element",
    "sysml_import_sysml_text",
    # behaviour
    "sysml_attach_state_machine", "sysml_add_state", "sysml_add_transition",
    # check
    "sysml_model_check",
    # simulate
    "sysml_sim_start", "sysml_sim_send", "sysml_sim_set", "sysml_sim_run",
    "sysml_sim_status", "sysml_sim_trace", "sysml_sim_run_scenario",
]
EXTENDED = CORE + [
    "sysml_create_requirement_set", "sysml_add_requirement", "sysml_update_requirement",
    "sysml_link_requirement", "sysml_requirement_links",
    "sysml_create_interface", "sysml_add_interface_element", "sysml_assign_interface",
    "sysml_list_interfaces", "sysml_list_stereotypes", "sysml_apply_stereotype",
    "sysml_set_stereotype_property",
]
TOOLSETS: dict[str, list[str]] = {"core": CORE, "extended": EXTENDED}

# Never offered, whatever the tool set says.
BLOCKED = {"sysml_new_project", "sysml_open_project", "sysml_save_project", "sysml_undo",
           "sysml_redo", "sysml_save_as_reference", "sysml_merge_projects",
           "sysml_compare_projects", "sysml_create_avionics_project"}
MAX_DESCRIPTION = 600


def tool_specs(names: list[str]) -> list[dict]:
    """``[{"name", "description", "parameters"}]`` for the named MCP tools that exist."""
    from mcp_server.server import TOOL_BY_NAME
    out = []
    for n in names:
        t = TOOL_BY_NAME.get(n)
        if t is None or n in BLOCKED:
            continue
        schema = dict(t.get("inputSchema") or {"type": "object", "properties": {}})
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        # Path arguments are not offered (the assistant does not touch files).
        if "path" in schema["properties"]:
            schema = {**schema, "properties": {k: v for k, v in schema["properties"].items()
                                               if k != "path"}}
        out.append({"name": n, "description": (t.get("description") or n)[:MAX_DESCRIPTION],
                    "parameters": schema})
    return out


Executor = Callable[[str, dict], Any]


def mcp_executor(name: str, args: dict) -> Any:
    """Run an MCP tool on the MCP server's current session (CLI use)."""
    from mcp_server.server import TOOL_BY_NAME
    tool = TOOL_BY_NAME.get(name)
    if tool is None or name in BLOCKED:
        return {"ok": False, "error": f"unknown tool {name!r}"}
    args = {k: v for k, v in (args or {}).items() if k != "path"}
    try:
        return tool["handler"](**args)
    except TypeError as ex:
        return {"ok": False, "error": f"bad arguments for {name}: {ex}"}
