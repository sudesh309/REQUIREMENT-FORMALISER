"""The local-LLM assistant: providers, agent loop, settings, studio API and CLI.

A scripted fake model server (tests/fake_llm.py) stands in for Ollama and for
OpenAI-compatible servers, so the tests run the real tools over real HTTP.
"""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine import Repository, from_json
from sysml_agent import (
    TOOLSETS, Agent, AssistantConfig, LLMError, OllamaProvider, OpenAICompatibleProvider,
    mcp_executor, tool_specs,
)
from sysml_agent.providers import ToolCall, _calls_from_text
from webapp import core

from tests.fake_llm import HEATER_SCRIPT, FakeLLM
from tests.webapp_harness import WebAppTestCase


def _mcp_session():
    from mcp_server import core as mcp_core
    mcp_core.SESSION.set_repo(Repository("AgentTest"))
    return mcp_core.SESSION


class AgentLoopTest(unittest.TestCase):

    def setUp(self):
        self.fake = FakeLLM(list(HEATER_SCRIPT))
        self.session = _mcp_session()

    def tearDown(self):
        self.fake.close()

    def _check_heater_built(self, events):
        tools = [e for e in events if e["type"] == "tool"]
        self.assertEqual(len(tools), 7, events)
        self.assertTrue(all(e["ok"] for e in tools), [e for e in tools if not e["ok"]])
        scenario = tools[-1]["result"]["result"]
        self.assertTrue(scenario["passed"], scenario["expectations"])
        self.assertEqual(events[-1]["type"], "answer")
        heater = self.session.repo.resolve("Heater")
        self.assertIsNotNone(heater)

    def test_ollama_builds_and_simulates(self):
        provider = OllamaProvider(self.fake.url, "fake-model:7b")
        agent = Agent(provider, tool_specs(TOOLSETS["core"]), mcp_executor)
        self._check_heater_built(agent.chat("Build a heater and check it heats up."))
        path, body = self.fake.requests[1]
        self.assertEqual(path, "/api/chat")
        self.assertFalse(body["stream"])
        tool_msgs = [m for m in body["messages"] if m["role"] == "tool"]
        self.assertEqual([m["tool_name"] for m in tool_msgs],
                         ["sysml_create_element", "sysml_create_element", "sysml_attach_state_machine"])
        self.assertEqual({t["function"]["name"] for t in body["tools"]}, set(TOOLSETS["core"]))

    def test_openai_compatible_builds_and_simulates(self):
        provider = OpenAICompatibleProvider(self.fake.url + "/v1", "fake-model:7b")
        agent = Agent(provider, tool_specs(TOOLSETS["core"]), mcp_executor)
        self._check_heater_built(agent.chat("Build a heater and check it heats up."))
        _, body = self.fake.requests[1]
        asst = next(m for m in body["messages"] if m["role"] == "assistant")
        self.assertIsInstance(asst["tool_calls"][0]["function"]["arguments"], str)
        tool_ids = [m["tool_call_id"] for m in body["messages"] if m["role"] == "tool"]
        self.assertEqual(tool_ids, [c["id"] for c in asst["tool_calls"]])

    def test_errors_are_reported_to_the_model_and_the_user(self):
        self.fake.script = [
            ("", [("sysml_no_such_tool", {}), ("sysml_get_element", {"ref": "Nothing"}),
                  ("sysml_add_state", {"bogus": 1})]),
            ("Done.", [])]
        agent = Agent(OllamaProvider(self.fake.url, "m"), tool_specs(TOOLSETS["core"]), mcp_executor)
        events = agent.chat("try things")
        tools = [e for e in events if e["type"] == "tool"]
        self.assertEqual([e["ok"] for e in tools], [False, False, False])
        self.assertIn("unknown tool", tools[0]["result"]["error"])
        self.assertIn("bad arguments", tools[2]["result"]["error"])
        self.assertEqual(events[-1], {"type": "answer", "text": "Done."})

    def test_loop_stops_after_max_steps(self):
        self.fake.script = [("", [("sysml_tree", {})])] * 5
        agent = Agent(OllamaProvider(self.fake.url, "m"), tool_specs(["sysml_tree"]), mcp_executor,
                      max_steps=3)
        events = agent.chat("loop")
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("3 rounds", events[-1]["text"])

    def test_unreachable_server(self):
        agent = Agent(OllamaProvider("http://127.0.0.1:9", "m", timeout=2), [], mcp_executor)
        events = agent.chat("hello")
        self.assertEqual(events[-1]["type"], "error")
        self.assertIn("cannot reach", events[-1]["text"])

    def test_history_is_trimmed_at_user_turns(self):
        self.fake.script = [("ok", [])] * 40
        agent = Agent(OllamaProvider(self.fake.url, "m"), [], mcp_executor, max_history=9)
        for i in range(20):
            agent.chat(f"message {i}")
        self.assertLessEqual(len(agent.history), 9)
        self.assertEqual(agent.history[0]["role"], "system")
        self.assertEqual(agent.history[1]["role"], "user")

    def test_models_listing(self):
        self.assertEqual(OllamaProvider(self.fake.url).models(), ["fake-model:7b"])
        self.assertEqual(OpenAICompatibleProvider(self.fake.url + "/v1").models(), ["fake-model:7b"])


class ProviderDetailsTest(unittest.TestCase):

    def test_tool_calls_written_as_text_are_recovered(self):
        known = {"sysml_tree"}
        self.assertEqual(_calls_from_text('{"name": "sysml_tree", "arguments": {}}', known),
                         [ToolCall("sysml_tree", {})])
        self.assertEqual(len(_calls_from_text('Sure:\n```json\n{"tool": "sysml_tree", "parameters": {"root": "x"}}\n```', known)), 1)
        self.assertEqual(_calls_from_text('{"name": "rm_rf", "arguments": {}}', known), [])
        self.assertEqual(_calls_from_text("Just text.", known), [])

    def test_toolsets_exist_and_block_file_tools(self):
        for name, names in TOOLSETS.items():
            specs = tool_specs(names)
            self.assertEqual(len(specs), len(names), f"{name}: missing tools")
            for s in specs:
                self.assertNotIn("path", s["parameters"]["properties"], s["name"])
        self.assertEqual(tool_specs(["sysml_save_project", "sysml_open_project"]), [])


class ConfigTest(unittest.TestCase):

    def test_server_must_be_local_unless_allowed(self):
        cfg = AssistantConfig(provider="ollama", base_url="", model="m")
        self.assertEqual(cfg.update({"base_url": "http://127.0.0.1:11434"}).effective_url(),
                         "http://127.0.0.1:11434")
        with mock.patch.dict(os.environ, {"SYSML_LLM_ALLOW_REMOTE": ""}):
            for bad in ("http://example.com:11434", "http://10.0.0.5:1234/v1", "file:///etc/passwd",
                        "ftp://localhost/"):
                with self.assertRaises(LLMError, msg=bad):
                    cfg.update({"base_url": bad})
        with mock.patch.dict(os.environ, {"SYSML_LLM_ALLOW_REMOTE": "1"}):
            self.assertEqual(cfg.update({"base_url": "http://gpu-box:11434"}).base_url,
                             "http://gpu-box:11434")
        with self.assertRaises(LLMError):
            cfg.update({"provider": "cloud"})
        with self.assertRaises(LLMError):
            cfg.update({"api_key": "x"})

    def test_api_key_is_never_public(self):
        with mock.patch.dict(os.environ, {"SYSML_LLM_API_KEY": "secret-key"}):
            cfg = AssistantConfig(provider="openai")
            self.assertNotIn("secret-key", json.dumps(cfg.public()))
            self.assertEqual(cfg.provider_instance().api_key, "secret-key")


class AssistantWebApiTest(WebAppTestCase):

    def setUp(self):
        self.fake = FakeLLM(list(HEATER_SCRIPT))
        self.call("POST", "/api/new", {"name": "AssistantWeb"})
        self.call("POST", "/api/assistant/config", {"provider": "ollama", "base_url": self.fake.url,
                                                     "model": "fake-model:7b", "toolset": "core"})

    def tearDown(self):
        self.fake.close()

    def test_chat_builds_the_open_model_in_one_undo_step(self):
        undo_before = self.call("GET", "/api/undo/state")
        out = self.call("POST", "/api/assistant/chat", {"message": "Build a heater and simulate it."})
        self.assertFalse(out["failed"], out["events"])
        self.assertEqual(out["events"][-1]["type"], "answer")
        # The studio's own model has the heater ...
        self.assertIsNotNone(core.session().repo.resolve("Heater"))
        tree = self.call("GET", "/api/tree")
        self.assertIn("Heater", json.dumps(tree))
        # ... the Simulation tab sees the scenario the assistant ran ...
        status = self.call("GET", "/api/sim/status")
        self.assertTrue(status["running"])
        self.assertEqual(status["instances"][0]["behaviours"][0]["state"], "Heating")
        # ... and undo removes everything the message did, in one step.
        undo_after = self.call("GET", "/api/undo/state")
        self.assertEqual(undo_after["undo_depth"] - undo_before["undo_depth"], 1,
                         undo_after)
        self.assertEqual(undo_after["undo_label"], "Assistant: Build a heater and simulate it.")
        self.call("POST", "/api/undo")
        self.assertIsNone(core.session().repo.resolve("Heater"))

    def test_settings_models_and_errors(self):
        cfg = self.call("GET", "/api/assistant/config")
        self.assertEqual(cfg["model"], "fake-model:7b")
        self.assertIn("sysml_sim_run_scenario", cfg["tools"])
        self.assertEqual(self.call("GET", "/api/assistant/models")["models"], ["fake-model:7b"])
        with mock.patch.dict(os.environ, {"SYSML_LLM_ALLOW_REMOTE": ""}):
            self.call("POST", "/api/assistant/config", {"base_url": "http://example.com"}, expect=400)
        self.call("POST", "/api/assistant/chat", {"message": ""}, expect=400)
        self.call("POST", "/api/assistant/reset")
        self.call("POST", "/api/assistant/config", {"base_url": "http://127.0.0.1:9"})
        down = self.call("GET", "/api/assistant/models")
        self.assertEqual((down["models"], down["reachable"]), ([], False))
        self.assertIn("cannot reach", down["error"])


class AgentCliTest(unittest.TestCase):

    def test_one_shot_prompt_builds_and_saves(self):
        from sysml_agent.__main__ import main
        fake = FakeLLM(list(HEATER_SCRIPT))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp, "model.json")
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = main(["--provider", "ollama", "--base-url", fake.url, "--model", "m",
                                 "--prompt", "Build a heater", "--save", str(out)])
                self.assertEqual(code, 0, buf.getvalue())
                self.assertIn("-> sysml_sim_run_scenario", buf.getvalue())
                self.assertIsNotNone(from_json(out.read_text()).resolve("Heater"))
                with contextlib.redirect_stdout(io.StringIO()) as listed:
                    self.assertEqual(main(["--base-url", fake.url, "--list-models"]), 0)
                self.assertIn("fake-model:7b", listed.getvalue())
        finally:
            fake.close()


if __name__ == "__main__":
    unittest.main()
