"""A modeling assistant driven by a local LLM (Ollama or OpenAI-compatible servers).

The assistant calls the studio's own MCP tools to inspect, build and simulate
the open model. Use it from the studio's Assistant tab, from the command line
(``python -m sysml_agent``), or connect other agent frameworks such as Google
ADK to the MCP server directly (docs/LOCAL_LLM_AGENTS.md).
"""
from __future__ import annotations

from .agent import SYSTEM_PROMPT, Agent
from .config import AssistantConfig
from .providers import (
    LLMError, OllamaProvider, OpenAICompatibleProvider, Provider, Reply, ToolCall, make_provider,
)
from .toolset import TOOLSETS, mcp_executor, tool_specs

__all__ = [
    "Agent", "AssistantConfig", "LLMError", "OllamaProvider", "OpenAICompatibleProvider",
    "Provider", "Reply", "SYSTEM_PROMPT", "TOOLSETS", "ToolCall", "make_provider",
    "mcp_executor", "tool_specs",
]
