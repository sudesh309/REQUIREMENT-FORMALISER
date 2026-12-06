"""A scripted stand-in for a local model server (Ollama and OpenAI-compatible APIs).

Each chat request pops the next scripted reply: ``(text, [(tool, args), ...])``.
Requests are recorded so tests can check what the client sent.
"""
from __future__ import annotations

import http.server
import json
import threading


class FakeLLM:
    def __init__(self, script=None, models=("fake-model:7b",)):
        self.script = list(script or [])
        self.models = list(models)
        self.requests: list[tuple[str, dict]] = []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, data, status=200):
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/api/tags":
                    self._send({"models": [{"name": m} for m in fake.models]})
                elif self.path == "/v1/models":
                    self._send({"data": [{"id": m} for m in fake.models]})
                else:
                    self._send({"error": "not found"}, 404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append((self.path, body))
                text, calls = fake.script.pop(0) if fake.script else ("(script ended)", [])
                if self.path == "/api/chat":
                    msg = {"role": "assistant", "content": text}
                    if calls:
                        msg["tool_calls"] = [{"function": {"name": n, "arguments": a}} for n, a in calls]
                    self._send({"model": body["model"], "message": msg, "done": True})
                elif self.path == "/v1/chat/completions":
                    msg = {"role": "assistant", "content": text or None}
                    if calls:
                        msg["tool_calls"] = [{"id": f"c{i}", "type": "function",
                                              "function": {"name": n, "arguments": json.dumps(a)}}
                                             for i, (n, a) in enumerate(calls)]
                    self._send({"choices": [{"index": 0, "message": msg}]})
                else:
                    self._send({"error": "not found"}, 404)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


HEATER_SCRIPT = [
    ("I'll build the heater.", [
        ("sysml_create_element", {"kind": "PartDefinition", "name": "Heater"}),
        ("sysml_create_element", {"kind": "AttributeUsage", "name": "temp", "parent": "Heater",
                                  "properties": {"default_value": 20}}),
        ("sysml_attach_state_machine", {"part": "Heater", "name": "Control"})]),
    ("", [
        ("sysml_add_state", {"state_machine": "Heater::Control", "name": "Off", "is_initial": True}),
        ("sysml_add_state", {"state_machine": "Heater::Control", "name": "Heating",
                             "entry": "temp += 5"}),
        ("sysml_add_transition", {"state_machine": "Heater::Control", "source": "Off",
                                  "target": "Heating", "trigger": "on"})]),
    ("", [("sysml_sim_run_scenario", {"scenario": {
        "root": "Heater", "until": 5, "steps": [
            {"at": 1, "send": "on", "to": ""},
            {"at": 2, "expect": {"state": {"Heater": "Heating"}, "attr": {"Heater.temp": 25}}}]}})]),
    ("Built Heater with a Control state machine; the scenario passed (Heating, temp 25).", []),
]
