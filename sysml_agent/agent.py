"""The assistant's loop: ask the model, run the tools it calls, repeat, answer.

One :meth:`Agent.chat` call handles one user message. The model may call
tools several times (up to ``max_steps`` rounds); each call and its result is
reported as an event so front ends can show what the assistant did. Tool
results are passed back to the model as JSON, shortened to
``max_result_chars`` so small context windows are not flooded. The history is
trimmed at user-message boundaries, so tool calls and their results always
stay together.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Optional

from .providers import LLMError, Provider, ToolCall
from .toolset import Executor

SYSTEM_PROMPT = """You are the modeling assistant of a SysML v2 studio. You build and simulate \
system models by calling tools; you never invent tool results.

How to work:
1. Look first: sysml_tree or sysml_list_elements shows what exists. Refer to elements by the id \
or qualified name the tools return.
2. Build structure: sysml_create_element (kind PartDefinition, PartUsage, AttributeUsage, ... with \
`parent`; attribute start values go in properties {"default_value": ...}), or sysml_new_architecture \
+ sysml_add_component / sysml_add_port / sysml_connect_ports for architectures.
3. Behaviour: sysml_attach_state_machine on a part definition or a component, then sysml_add_state (one with \
is_initial true) and sysml_add_transition.
   Triggers: an event name ("start"), "after 10 [s]", "at 60", "when temp >= 30", or none.
   Guards: expressions over attributes and event data, e.g. "speed == 0 and not locked".
   Actions (entry/exit/effect): "count += 1; send Switch(on=true) to lamp; send Data(v=x) via port".
4. Simulate: sysml_sim_start (root = the part to simulate), sysml_sim_send, sysml_sim_run (until \
or duration in seconds), sysml_sim_status. To verify behaviour in one call use \
sysml_sim_run_scenario with steps [{"at":1,"send":"start","to":"part"}, \
{"at":20,"expect":{"state":{"part":"Running"}}}].
5. Finish with a short summary of what you built or found: states reached, failed expectations, \
coverage gaps. Keep answers brief."""

Event = dict


class Agent:
    def __init__(self, provider: Provider, tools: list[dict], executor: Executor, *,
                 system_prompt: str = SYSTEM_PROMPT, max_steps: int = 12,
                 max_result_chars: int = 4000, max_history: int = 60) -> None:
        self.provider = provider
        self.tools = tools
        self.executor = executor
        self.max_steps = max_steps
        self.max_result_chars = max_result_chars
        self.max_history = max_history
        self.history: list[dict] = [{"role": "system", "content": system_prompt}]
        self._names = {t["name"] for t in tools}

    def reset(self) -> None:
        self.history = self.history[:1]

    def _trim(self) -> None:
        if len(self.history) <= self.max_history:
            return
        users = [i for i, m in enumerate(self.history) if m["role"] == "user"]
        # Drop whole exchanges from the oldest user message on, keeping the system prompt.
        for i in users[1:]:
            if len(self.history) - (i - 1) <= self.max_history:
                self.history = self.history[:1] + self.history[i:]
                return
        if users:
            self.history = self.history[:1] + self.history[users[-1]:]

    def _result_text(self, result: Any) -> str:
        try:
            text = json.dumps(result, default=str)
        except (TypeError, ValueError):
            text = str(result)
        if len(text) > self.max_result_chars:
            text = text[: self.max_result_chars] + f"... (truncated, {len(text)} characters)"
        return text

    def _run_tool(self, call: ToolCall) -> tuple[bool, Any]:
        if call.name not in self._names:
            return False, {"ok": False, "error": f"unknown tool {call.name!r}"}
        try:
            result = self.executor(call.name, call.arguments)
        except Exception as ex:  # noqa: BLE001 - report to the model, keep the session alive
            return False, {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
        ok = not (isinstance(result, dict) and result.get("ok") is False)
        return ok, result

    def chat(self, text: str, on_event: Optional[Callable[[Event], None]] = None) -> list[Event]:
        """Handle one user message; returns the events (also passed to ``on_event``)."""
        events: list[Event] = []

        def emit(e: Event) -> None:
            events.append(e)
            if on_event:
                on_event(e)

        self.history.append({"role": "user", "content": text})
        for step in range(self.max_steps):
            try:
                reply = self.provider.chat(self.history, self.tools)
            except LLMError as ex:
                emit({"type": "error", "text": str(ex)})
                return events
            if not reply.tool_calls:
                self.history.append({"role": "assistant", "content": reply.text})
                emit({"type": "answer", "text": reply.text})
                self._trim()
                return events
            for i, c in enumerate(reply.tool_calls):
                c.id = c.id or f"call_{step}_{i}"
            self.history.append({"role": "assistant", "content": reply.text,
                                 "tool_calls": reply.tool_calls})
            if reply.text.strip():
                emit({"type": "thought", "text": reply.text})
            for c in reply.tool_calls:
                ok, result = self._run_tool(c)
                emit({"type": "tool", "name": c.name, "arguments": c.arguments, "ok": ok,
                      "result": result})
                self.history.append({"role": "tool", "name": c.name, "tool_call_id": c.id,
                                     "content": self._result_text(result)})
        emit({"type": "error",
              "text": f"stopped after {self.max_steps} rounds of tool calls without an answer"})
        self._trim()
        return events
