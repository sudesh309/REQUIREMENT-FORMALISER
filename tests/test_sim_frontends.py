"""Simulation through the web API, the MCP tools and the command line."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from engine import to_json
from webapp import core

from tests import sim_models as M
from tests.webapp_harness import WebAppTestCase

SCENARIO = {"root": "TrafficSystem", "until": 120, "steps": [
    {"at": 1, "send": "powerOn", "to": "controller"},
    {"at": 35, "expect": {"state": {"controller": "Green"}, "attr": {"controller.cycles": 1}}}]}


class SimWebApiTest(WebAppTestCase):

    def setUp(self):
        core.session().set_repo(M.traffic())

    def test_interactive_run(self):
        self.call("POST", "/api/sim/start", {"root": "TrafficSystem"})
        undo_before = self.call("GET", "/api/undo/state")
        self.call("POST", "/api/sim/send", {"event": "powerOn", "to": "controller"})
        out = self.call("POST", "/api/sim/run", {"until": 40})
        ctl = next(i for i in out["instances"] if i["path"].endswith("controller"))
        self.assertEqual(ctl["behaviours"][0]["state"], "Green")
        self.assertEqual(ctl["attributes"]["cycles"], 1)
        self.assertEqual(out["time"], 40)
        self.call("POST", "/api/sim/set", {"values": {"controller.carWaiting": True}})
        trace = self.call("GET", "/api/sim/trace?since=0&limit=3")
        self.assertEqual(len(trace["entries"]), 3)
        self.assertGreater(trace["total"], 3)
        # Simulating does not change the model, so it creates no undo steps.
        self.assertEqual(self.call("GET", "/api/undo/state"), undo_before)

    def test_scenario_and_errors(self):
        out = self.call("POST", "/api/sim/scenario", SCENARIO)
        self.assertTrue(out["passed"], out["expectations"])
        self.assertEqual(self.call("GET", "/api/sim/status")["time"], 120)
        self.call("POST", "/api/sim/send", {"event": "x", "to": "nobody"}, expect=400)
        self.call("POST", "/api/sim/scenario", {"steps": "no"}, expect=400)
        self.call("POST", "/api/sim/stop")
        self.assertFalse(self.call("GET", "/api/sim/status")["running"])

    def test_switching_project_drops_the_simulation(self):
        self.call("POST", "/api/sim/start", {"root": "TrafficSystem"})
        self.call("POST", "/api/new", {"name": "Other"})
        self.assertFalse(self.call("GET", "/api/sim/status")["running"])
        self.call("POST", "/api/sim/run", {"steps": 1}, expect=400)


class SimMcpTest(unittest.TestCase):

    def setUp(self):
        from mcp_server import server as m
        m.SESSION.set_repo(M.traffic())
        self.call = lambda tool, /, **kw: m.TOOL_BY_NAME[tool]["handler"](**kw)

    def ok(self, tool, /, **kw):
        out = self.call(tool, **kw)
        self.assertTrue(out["ok"], out)
        return out["result"]

    def test_tools(self):
        self.ok("sysml_sim_start")
        self.ok("sysml_sim_send", event="powerOn", to="controller")
        status = self.ok("sysml_sim_run", duration=31)
        lamp = next(i for i in status["instances"] if i["path"].endswith("lamp"))
        self.assertEqual(lamp["behaviours"][0]["state"], "Lit")
        self.ok("sysml_sim_set", values={"controller.cycles": 5})
        self.assertEqual(self.ok("sysml_sim_trace", since=0, limit=2)["next"], 2)
        result = self.ok("sysml_sim_run_scenario", scenario=SCENARIO)
        self.assertTrue(result["passed"])
        self.assertFalse(self.call("sysml_sim_send", event="")["ok"])


class SimCliTest(unittest.TestCase):

    def run_cli(self, scenario):
        from sysml_sim.__main__ import main
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp, "traffic.json")
            project.write_text(to_json(M.traffic()))
            sc = Path(tmp, "sc.json")
            sc.write_text(json.dumps(scenario) if isinstance(scenario, dict) else scenario)
            out = Path(tmp, "out.json")
            csv = Path(tmp, "trace.csv")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                code = main([str(project), str(sc), "--json", str(out), "--csv", str(csv)])
            data = json.loads(out.read_text()) if out.exists() else None
            rows = csv.read_text().splitlines() if csv.exists() else []
            return code, buf.getvalue(), data, rows

    def test_pass_fail_and_bad_input(self):
        code, text, data, rows = self.run_cli(SCENARIO)
        self.assertEqual(code, 0, text)
        self.assertIn("PASSED", text)
        self.assertTrue(data["passed"])
        self.assertEqual(rows[0], "time,instance,kind,text,data")
        failing = dict(SCENARIO, steps=SCENARIO["steps"][:1] + [
            {"at": 35, "expect": {"state": {"controller": "Off"}}}])
        self.assertEqual(self.run_cli(failing)[0], 1)
        self.assertEqual(self.run_cli("{not json")[0], 2)


if __name__ == "__main__":
    unittest.main()


class SimExampleTest(unittest.TestCase):
    """The example in examples/simulation stays runnable and passing."""

    def test_example_scenario_passes(self):
        from sysml_sim.__main__ import main
        root = Path(__file__).resolve().parent.parent / "examples" / "simulation"
        with contextlib.redirect_stdout(io.StringIO()):
            code = main([str(root / "traffic_project.json"), str(root / "traffic_scenario.json"),
                         "--quiet"])
        self.assertEqual(code, 0)
