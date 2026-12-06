"""A Google ADK agent that builds and simulates SysML v2 models with a local LLM.

The agent reaches the studio's tools through its MCP server (``python -m
mcp_server.server`` over stdio) and runs its model through LiteLLM, so any
local model works: Ollama by default, or an OpenAI-compatible server.

Setup (outside this repository's standard-library-only runtime)::

    pip install google-adk litellm mcp
    ollama pull qwen2.5:7b

Run from the repository root (or with the package installed)::

    python examples/agents/adk_sysml_agent.py "Build a Heater with Off/Heating states, simulate 60 s"
    python examples/agents/adk_sysml_agent.py --project examples/simulation/traffic_project.json \\
        "Simulate the traffic system for 2 minutes and report coverage"

Settings (environment):

    ADK_MODEL      LiteLLM model name (default ollama_chat/qwen2.5:7b; e.g. openai/<name> for
                   an OpenAI-compatible server)
    ADK_API_BASE   model server URL (default: LiteLLM's, http://localhost:11434 for Ollama)
    ADK_API_KEY    key for OpenAI-compatible servers that need one
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import InMemoryRunner
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from google.genai import types
from mcp import StdioServerParameters

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from sysml_agent.agent import SYSTEM_PROMPT  # noqa: E402  (same guidance as the studio)
from sysml_agent.toolset import TOOLSETS     # noqa: E402

# The studio's curated tools, plus opening and saving project files: this agent runs on the
# user's own machine, on files the user names.
TOOLS = TOOLSETS["core"] + ["sysml_open_project", "sysml_save_project"]


def build_agent() -> tuple[LlmAgent, McpToolset]:
    model_kwargs = {}
    if os.environ.get("ADK_API_BASE"):
        model_kwargs["api_base"] = os.environ["ADK_API_BASE"]
    if os.environ.get("ADK_API_KEY"):
        model_kwargs["api_key"] = os.environ["ADK_API_KEY"]
    toolset = McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable, args=["-m", "mcp_server.server"], cwd=str(REPO)),
            timeout=30.0),
        tool_filter=TOOLS,
    )
    agent = LlmAgent(
        name="sysml_modeler",
        model=LiteLlm(model=os.environ.get("ADK_MODEL", "ollama_chat/qwen2.5:7b"), **model_kwargs),
        instruction=SYSTEM_PROMPT + "\nUse sysml_open_project / sysml_save_project only for paths "
                                    "the user gives.",
        tools=[toolset],
    )
    return agent, toolset


async def run(prompt: str, project: str | None = None) -> int:
    agent, toolset = build_agent()
    runner = InMemoryRunner(agent=agent, app_name="sysml")
    session = await runner.session_service.create_session(app_name="sysml", user_id="user")
    if project:
        prompt = f"First open the project {project} with sysml_open_project. Then: {prompt}"
    message = types.Content(role="user", parts=[types.Part(text=prompt)])
    try:
        async for event in runner.run_async(user_id="user", session_id=session.id,
                                            new_message=message):
            for part in (event.content.parts if event.content else []) or []:
                if part.function_call:
                    args = json.dumps(dict(part.function_call.args or {}))
                    print(f"  -> {part.function_call.name} {args[:160]}")
                elif part.function_response:
                    resp = part.function_response.response or {}
                    print(f"  <- {part.function_response.name}: {str(resp)[:160]}")
                elif part.text and event.is_final_response():
                    print(f"\n{part.text.strip()}\n")
    finally:
        await toolset.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("prompt")
    ap.add_argument("--project", help="project file to open first (.json)")
    args = ap.parse_args()
    return asyncio.run(run(args.prompt, args.project))


if __name__ == "__main__":
    sys.exit(main())
