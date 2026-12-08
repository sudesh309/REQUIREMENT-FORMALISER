"""State machines on components (part usages) as well as part definitions.

Regression: attaching a state machine to a component failed with "part must be a
PartDefinition" in the studio and "is not a PartDefinition" over MCP, although
components are where users model behaviour and the simulator runs machines on usages.
"""
import unittest

from engine import Repository
from engine import architecture as A
from sysmlv2.state_machines import (
    attach_state_machine, describe_state_machines, find_state_machine,
)
from webapp import core

from tests.webapp_harness import WebAppTestCase


class CoreTest(unittest.TestCase):

    def setUp(self):
        self.repo = Repository("SmComp")
        self.arch = A.create_architecture(self.repo, "Plant")
        self.pump_d = A.create_architecture(self.repo, "PumpDef")
        self.inline = A.add_component(self.repo, self.arch, "valve")
        self.ref = A.add_component(self.repo, self.arch, "pump", definition=self.pump_d)

    def test_components_and_definitions_own_machines(self):
        for owner in (self.arch, self.inline, self.ref, self.pump_d):
            sm = attach_state_machine(owner, "Modes")
            self.assertIs(sm.owner, owner)
            self.assertIs(find_state_machine(owner), sm)
            self.assertIs(find_state_machine(sm.add_state("Idle")), sm)

    def test_rejections(self):
        port = A.add_port(self.repo, self.inline, "p")
        with self.assertRaisesRegex(ValueError, "not a part or component"):
            attach_state_machine(port, "SM")
        attach_state_machine(self.inline, "Modes")
        with self.assertRaisesRegex(ValueError, "already has a state machine named"):
            attach_state_machine(self.inline, "Modes")
        with self.assertRaisesRegex(ValueError, "needs a name"):
            attach_state_machine(self.inline, "  ")

    def test_component_shows_its_definitions_machines(self):
        attach_state_machine(self.pump_d, "Control")
        attach_state_machine(self.ref, "Local")
        d = describe_state_machines(self.ref)
        self.assertEqual([m["name"] for m in d["machines"]], ["Local"])
        self.assertEqual([(m["name"], m["from"]) for m in d["inherited"]], [("Control", "PumpDef")])

    def test_simulation_runs_machines_of_components(self):
        import sysml_sim as S
        sm = attach_state_machine(self.inline, "Modes")
        closed = sm.add_state("Closed", is_initial=True)
        sm.add_transition(closed, sm.add_state("Open"), trigger="open")
        sim = S.Simulation(self.arch)
        sim.post("valve", "open")
        sim.run()
        self.assertEqual(sim.resolve("valve").engines[0].status()["state"], "Open")


class StudioApiTest(WebAppTestCase):

    def setUp(self):
        self.call("POST", "/api/new", {"name": "SmApi"})
        repo = core.session().repo
        self.arch = A.create_architecture(repo, "Plant")
        self.comp = A.add_component(repo, self.arch, "pump")

    def test_attach_add_states_and_transitions_on_a_component(self):
        cid = self.comp.element_id
        self.call("POST", "/api/sm/attach", {"part": cid, "name": "Modes"})
        self.call("POST", "/api/sm/attach", {"part": cid, "name": "Modes"}, expect=400)
        # The component (not the machine) is enough to find the machine; the first state is initial.
        self.call("POST", "/api/sm/state", {"state_machine": cid, "name": "Idle"})
        self.call("POST", "/api/sm/state", {"state_machine": cid, "name": "Run", "entry": "  "})
        self.call("POST", "/api/sm/state", {"state_machine": cid, "name": "Idle"}, expect=400)
        self.call("POST", "/api/sm/state", {"state_machine": cid}, expect=400)
        self.call("POST", "/api/sm/transition", {"state_machine": cid, "source": "Idle",
                                                 "target": "Run", "trigger": "start", "guard": ""})
        d = self.call("GET", f"/api/sm/of/{cid}")
        m = d["machines"][0]
        self.assertEqual([(s["name"], s["initial"], s["entry"]) for s in m["states"]],
                         [("Idle", True, None), ("Run", False, None)])
        self.assertEqual(m["transitions"][0]["trigger"], "start")
        self.assertIsNone(m["transitions"][0]["guard"])
        # Deleting a state removes its transitions.
        self.call("DELETE", f"/api/element/{m['states'][1]['id']}")
        self.assertEqual(self.call("GET", f"/api/sm/of/{cid}")["machines"][0]["transitions"], [])

    def test_non_parts_are_refused_with_a_clear_message(self):
        port = A.add_port(core.session().repo, self.comp, "p")
        out = self.call("POST", "/api/sm/attach", {"part": port.element_id, "name": "SM"}, expect=400)
        self.assertIn("not a part or component", out["error"])
        self.assertFalse(self.call("GET", f"/api/sm/of/{port.element_id}")["can_own"])


class McpTest(unittest.TestCase):

    def test_attach_on_a_component(self):
        from mcp_server import server as m
        repo = Repository("SmMcp")
        arch = A.create_architecture(repo, "Plant")
        comp = A.add_component(repo, arch, "pump")
        m.SESSION.set_repo(repo)
        call = lambda tool, **kw: m.TOOL_BY_NAME[tool]["handler"](**kw)  # noqa: E731
        self.assertTrue(call("sysml_attach_state_machine", part=comp.qualified_name, name="Modes")["ok"])
        self.assertTrue(call("sysml_add_state", state_machine=comp.qualified_name, name="Idle")["ok"])
        self.assertFalse(call("sysml_add_state", state_machine=comp.qualified_name, name="Idle")["ok"])
        self.assertTrue(comp.state_machines[0].initial_state is not None)


if __name__ == "__main__":
    unittest.main()
