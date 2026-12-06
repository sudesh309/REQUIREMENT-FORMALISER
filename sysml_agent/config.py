"""Assistant settings: provider, server URL, model, tool set.

Defaults come from environment variables, so a server can be started ready
to use::

    SYSML_LLM_PROVIDER=ollama          # or "openai" (any OpenAI-compatible server)
    SYSML_LLM_BASE_URL=http://localhost:11434
    SYSML_LLM_MODEL=qwen2.5:7b
    SYSML_LLM_TOOLSET=core             # or "extended"
    SYSML_LLM_API_KEY=...              # only sent to OpenAI-compatible servers; never shown
    SYSML_LLM_ALLOW_REMOTE=1           # allow a non-local server URL

The model server must be on this machine (a loopback address) unless
``SYSML_LLM_ALLOW_REMOTE`` is set. The studio's settings form cannot widen
this: a web page must not be able to point the server at another host.
"""
from __future__ import annotations

import os
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any

from .providers import PROVIDERS, LLMError, is_loopback, make_provider
from .toolset import TOOLSETS


def remote_allowed() -> bool:
    return os.environ.get("SYSML_LLM_ALLOW_REMOTE", "").lower() in ("1", "true", "yes")


@dataclass
class AssistantConfig:
    provider: str = field(default_factory=lambda: os.environ.get("SYSML_LLM_PROVIDER", "ollama"))
    base_url: str = field(default_factory=lambda: os.environ.get("SYSML_LLM_BASE_URL", ""))
    model: str = field(default_factory=lambda: os.environ.get("SYSML_LLM_MODEL", ""))
    toolset: str = field(default_factory=lambda: os.environ.get("SYSML_LLM_TOOLSET", "core"))
    temperature: float = 0.2

    def validate(self) -> None:
        if self.provider not in PROVIDERS:
            raise LLMError(f"provider must be one of {sorted(PROVIDERS)}")
        if self.toolset not in TOOLSETS:
            raise LLMError(f"tool set must be one of {sorted(TOOLSETS)}")
        url = self.effective_url()
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise LLMError(f"server URL must be http(s)://host[:port], not {url!r}")
        if not is_loopback(url) and not remote_allowed():
            raise LLMError("the model server must run on this machine (localhost); "
                           "set SYSML_LLM_ALLOW_REMOTE=1 when starting the studio to allow others")
        if not 0 <= float(self.temperature) <= 2:
            raise LLMError("temperature must be between 0 and 2")

    def effective_url(self) -> str:
        cls = PROVIDERS.get(self.provider)
        return (self.base_url or (cls.default_base_url if cls else "")).rstrip("/")

    def update(self, values: dict) -> "AssistantConfig":
        allowed = {"provider", "base_url", "model", "toolset", "temperature"}
        unknown = set(values) - allowed
        if unknown:
            raise LLMError(f"unknown settings: {sorted(unknown)}")
        new = AssistantConfig(**{**asdict(self), **values})
        new.temperature = float(new.temperature)
        new.validate()
        return new

    def provider_instance(self):
        return make_provider(self.provider, base_url=self.effective_url(), model=self.model,
                             temperature=float(self.temperature),
                             api_key=os.environ.get("SYSML_LLM_API_KEY", "")
                             if self.provider == "openai" else "")

    def public(self) -> dict[str, Any]:
        return {**asdict(self), "base_url": self.effective_url(),
                "providers": sorted(PROVIDERS), "toolsets": sorted(TOOLSETS),
                "remote_allowed": remote_allowed()}
