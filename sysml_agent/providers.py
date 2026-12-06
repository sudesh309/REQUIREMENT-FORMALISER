"""Chat with a local LLM that can call tools: Ollama, or any OpenAI-compatible server.

- ``OllamaProvider`` talks to Ollama's native API (``POST /api/chat``,
  ``GET /api/tags``), default ``http://localhost:11434``.
- ``OpenAICompatibleProvider`` talks to ``POST {base}/chat/completions`` and
  ``GET {base}/models``: LM Studio (``http://localhost:1234/v1``), llama.cpp
  server, vLLM, LocalAI, or Ollama's own ``http://localhost:11434/v1``.

Messages are kept in one neutral form and converted per provider::

    {"role": "system" | "user" | "assistant" | "tool", "content": str,
     "tool_calls": [ToolCall, ...],          # assistant turns that call tools
     "tool_call_id": str, "name": str}       # tool results

Small local models sometimes write a tool call as JSON text instead of using
the tool-calling channel; ``_calls_from_text`` recovers those.

Requests to loopback hosts bypass any configured HTTP proxy. Standard library
only (``urllib``).
"""
from __future__ import annotations

import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Optional


class LLMError(RuntimeError):
    """The model server could not be reached or answered something unusable."""


@dataclass
class ToolCall:
    name: str
    arguments: dict
    id: str = ""


@dataclass
class Reply:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)


def is_loopback(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").strip("[]").lower()
    if host in ("localhost", "localhost.localdomain"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _http(method: str, url: str, body: Any = None, *, timeout: float,
          headers: Optional[dict] = None) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    handlers = [urllib.request.ProxyHandler({})] if is_loopback(url) else []
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as ex:
        detail = ex.read().decode("utf-8", "replace")[:300]
        raise LLMError(f"{url} answered {ex.code}: {detail}") from ex
    except (urllib.error.URLError, OSError, TimeoutError) as ex:
        reason = getattr(ex, "reason", ex)
        raise LLMError(f"cannot reach {url}: {reason}") from ex
    try:
        return json.loads(raw.decode("utf-8")) if raw else None
    except json.JSONDecodeError as ex:
        raise LLMError(f"{url} did not answer JSON") from ex


_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _calls_from_text(text: str, known: set[str]) -> list[ToolCall]:
    """Tool calls a model wrote as JSON text (``{"name": ..., "arguments": {...}}``)."""
    candidates = [m.group(1) for m in _JSON_BLOCK.finditer(text or "")]
    stripped = (text or "").strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        candidates.append(stripped)
    calls = []
    for c in candidates:
        try:
            obj = json.loads(c)
        except json.JSONDecodeError:
            continue
        name = obj.get("name") or obj.get("tool") or obj.get("function")
        args = obj.get("arguments", obj.get("parameters", obj.get("args", {})))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                continue
        if isinstance(name, str) and name in known and isinstance(args, dict):
            calls.append(ToolCall(name, args))
    return calls


class Provider:
    kind = "provider"
    default_base_url = ""

    def __init__(self, base_url: str = "", model: str = "", *, temperature: float = 0.2,
                 timeout: float = 300.0, api_key: str = "") -> None:
        self.base_url = (base_url or self.default_base_url).rstrip("/")
        self.model = model
        self.temperature = temperature
        self.timeout = timeout
        self.api_key = api_key

    def chat(self, messages: list[dict], tools: list[dict]) -> Reply:  # pragma: no cover
        raise NotImplementedError

    def models(self) -> list[str]:  # pragma: no cover
        raise NotImplementedError

    def _need_model(self) -> None:
        if not self.model:
            raise LLMError("no model chosen: pick one of the server's models")


def _tool_spec(t: dict) -> dict:
    return {"type": "function",
            "function": {"name": t["name"], "description": t["description"],
                         "parameters": t["parameters"]}}


class OllamaProvider(Provider):
    kind = "ollama"
    default_base_url = "http://localhost:11434"

    def _messages(self, messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                out.append({"role": "assistant", "content": m.get("content") or "",
                            "tool_calls": [{"function": {"name": c.name, "arguments": c.arguments}}
                                           for c in m["tool_calls"]]})
            elif m["role"] == "tool":
                out.append({"role": "tool", "content": m["content"], "tool_name": m.get("name", "")})
            else:
                out.append({"role": m["role"], "content": m.get("content") or ""})
        return out

    def chat(self, messages: list[dict], tools: list[dict]) -> Reply:
        self._need_model()
        resp = _http("POST", f"{self.base_url}/api/chat", {
            "model": self.model, "messages": self._messages(messages),
            "tools": [_tool_spec(t) for t in tools], "stream": False,
            "options": {"temperature": self.temperature},
        }, timeout=self.timeout)
        msg = (resp or {}).get("message") or {}
        calls = []
        for i, c in enumerate(msg.get("tool_calls") or []):
            fn = c.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            calls.append(ToolCall(fn.get("name", ""), args if isinstance(args, dict) else {},
                                  c.get("id") or f"call_{i}"))
        text = msg.get("content") or ""
        if not calls:
            calls = _calls_from_text(text, {t["name"] for t in tools})
        return Reply(text, calls)

    def models(self) -> list[str]:
        resp = _http("GET", f"{self.base_url}/api/tags", timeout=15)
        return sorted(m.get("name", "") for m in (resp or {}).get("models", []) if m.get("name"))


class OpenAICompatibleProvider(Provider):
    kind = "openai"
    default_base_url = "http://localhost:11434/v1"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _messages(self, messages: list[dict]) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                out.append({"role": "assistant", "content": m.get("content") or None,
                            "tool_calls": [{"id": c.id, "type": "function",
                                            "function": {"name": c.name,
                                                         "arguments": json.dumps(c.arguments)}}
                                           for c in m["tool_calls"]]})
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m.get("tool_call_id", ""),
                            "content": m["content"]})
            else:
                out.append({"role": m["role"], "content": m.get("content") or ""})
        return out

    def chat(self, messages: list[dict], tools: list[dict]) -> Reply:
        self._need_model()
        resp = _http("POST", f"{self.base_url}/chat/completions", {
            "model": self.model, "messages": self._messages(messages),
            "tools": [_tool_spec(t) for t in tools], "tool_choice": "auto",
            "temperature": self.temperature,
        }, timeout=self.timeout, headers=self._headers())
        try:
            msg = resp["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as ex:
            raise LLMError("the server's answer has no message") from ex
        calls = []
        for i, c in enumerate(msg.get("tool_calls") or []):
            fn = c.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(fn.get("name", ""), args if isinstance(args, dict) else {},
                                  c.get("id") or f"call_{i}"))
        text = msg.get("content") or ""
        if not calls:
            calls = _calls_from_text(text, {t["name"] for t in tools})
            for i, c in enumerate(calls):
                c.id = f"text_call_{i}"
        return Reply(text, calls)

    def models(self) -> list[str]:
        resp = _http("GET", f"{self.base_url}/models", timeout=15, headers=self._headers())
        return sorted(m.get("id", "") for m in (resp or {}).get("data", []) if m.get("id"))


PROVIDERS: dict[str, type[Provider]] = {
    OllamaProvider.kind: OllamaProvider,
    OpenAICompatibleProvider.kind: OpenAICompatibleProvider,
}


def make_provider(kind: str, **kwargs: Any) -> Provider:
    cls = PROVIDERS.get(kind)
    if cls is None:
        raise LLMError(f"unknown provider {kind!r}; use one of {sorted(PROVIDERS)}")
    return cls(**kwargs)
