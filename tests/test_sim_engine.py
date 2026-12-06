"""Simulation kernel and state machine engine (docs/SIMULATION_PLAN.md, step S0)."""
import unittest

import sysml_sim as S
from sysml_sim.engines import _ENGINES, BehaviorEngine, register_engine
from sysml_sim.expressions import SimExpressionError, parse_action, Opaque, Assign, Send
from sysml_sim.instances import initial_value
from sysml_sim.state_engine import parse_time, parse_trigger
from sysmlv2.definitions import PartDefinition, PartUsage

from tests import sim_models as M


def kinds(sim, kind):
    return [e for e in sim.recorder.entries if e.kind == kind]


def state(sim, path, machine=None):
    for b in sim.resolve(path).engines:
        st = b.status()
        if machine is None or st["name"] == machine:
            return st["state"]
    return None


class TrafficLightTest(unittest.TestCase):

    def run_traffic(self):
        return S.run_scenario(M.traffic(), {"root": "TrafficSystem", "until": 200, "steps": [
            {"at": 1, "send": "powerOn", "to": "controller"},
            {"at": 40, "set": {"controller.carWaiting": True}},
            {"at": 100, "expect": {"state": {"controller": "Green", "lamp": "Lit"},
                                   "attr": {"lamp.on": True, "controller.cycles": {"min": 1}}}}]})

    def test_timers_guards_assignments_and_sends(self):
        r = self.run_traffic()
        self.assertTrue(r.passed, r.sim.recorder.lines())
        moves = [(e.time, e.text) for e in kinds(r.sim, "transition")
                 if e.instance.endswith("controller")]
        self.assertEqual(moves[:4], [
            (1.0, "Lights: Off -> Red [powerOn]"),
            (31.0, "Lights: Red -> Green [after 30 [s]]"),
            (51.0, "Lights: Green -> Red [after 20 s]"),      # guard carWaiting set at t=40
            (81.0, "Lights: Red -> Green [after 30 [s]]")])
        # The change trigger fires once, when cycles reaches 3 (t=131), not again at 4.
        self.assertEqual([t for t, x in moves if "when" in x], [131.0])
        self.assertEqual(r.sim.resolve("lamp").attributes["on"], True)
        self.assertEqual(r.sim.now, 200)

    def test_runs_are_deterministic(self):
        a, b = self.run_traffic(), self.run_traffic()
        self.assertEqual(a.sim.recorder.trace_dicts(), b.sim.recorder.trace_dicts())

    def test_coverage(self):
        cov = {c["machine"]: c for c in self.run_traffic().sim.coverage()}
        self.assertEqual((cov["Lights"]["states_visited"], cov["Lights"]["states_total"]), (3, 3))
        self.assertEqual(cov["Lights"]["unfired_transitions"], [])
        self.assertEqual(cov["LampSM"]["transitions_fired"], 1)

    def test_unhandled_event_is_discarded(self):
        r = self.run_traffic()
        self.assertTrue(any(e.instance.endswith("lamp") and "Switch" in e.text
                            for e in kinds(r.sim, "discard")))


class SemanticsTest(unittest.TestCase):

    def sim(self, **kw):
        repo, d, sm, st = M.single(**kw)
        sim = S.Simulation(d)
        sim.start()
        return sim

    def test_timer_is_cancelled_when_state_is_left(self):
        sim = self.sim(states=("A", "B", "C"), transitions=[
            ("A", "B", "after 10", None, None), ("A", "C", "go", None, None)])
        sim.post("Device", "go", at=5)
        sim.run(until=50)
        self.assertEqual(state(sim, "Device"), "C")
        self.assertEqual(kinds(sim, "timer"), [])

    def test_guard_reads_payload_and_attributes(self):
        sim = self.sim(attributes={"limit": 10}, transitions=[
            ("A", "B", "check", "event.speed > limit", None)])
        sim.post("Device", "check", {"speed": 5})
        sim.run()
        self.assertEqual(state(sim, "Device"), "A")
        self.assertTrue(any("guards false" in e.text for e in kinds(sim, "discard")))
        sim.post("Device", "check", {"speed": 15})
        sim.run()
        self.assertEqual(state(sim, "Device"), "B")

    def test_completion_transitions_and_final_state(self):
        sim = self.sim(states=("A", "B", "final:Done"), attributes={"n": 0}, transitions=[
            ("A", "B", None, None, "n += 1"), ("B", "Done", None, "n == 1", None)])
        self.assertEqual(state(sim, "Device"), "Done")
        self.assertEqual(len(kinds(sim, "final")), 1)
        sim.post("Device", "anything")
        sim.run()
        self.assertTrue(kinds(sim, "discard"))

    def test_livelock_is_stopped(self):
        sim = self.sim(transitions=[("A", "B", None, None, None), ("B", "A", None, None, None)])
        self.assertEqual(sim.stopped_reason, "livelock")
        self.assertTrue(any("livelock" in e.text for e in kinds(sim, "error")))

    def test_conflicting_transitions_take_the_first_and_warn(self):
        sim = self.sim(states=("A", "B", "C"), transitions=[
            ("A", "B", "go", None, None), ("A", "C", "go", None, None)])
        sim.post("Device", "go")
        sim.run()
        self.assertEqual(state(sim, "Device"), "B")
        self.assertTrue(any("2 transitions enabled" in e.text for e in kinds(sim, "warning")))

    def test_at_trigger_and_units(self):
        sim = self.sim(transitions=[("A", "B", "at 2 min", None, None)])
        sim.run(until=1000)
        self.assertEqual([e.time for e in kinds(sim, "timer")], [120.0])

    def test_errors_in_actions_are_recorded_not_raised(self):
        sim = self.sim(attributes={"x": 1}, transitions=[
            ("A", "B", "go", None, "nope = 3; x = x + 1; lock(); send Ping() to nowhere")])
        sim.post("Device", "go")
        sim.run()
        self.assertEqual(state(sim, "Device"), "B")
        self.assertEqual(sim.resolve("Device").attributes["x"], 2)
        self.assertTrue(any("nope" in e.text for e in kinds(sim, "error")))
        self.assertTrue(any("nowhere" in e.text for e in kinds(sim, "error")))
        self.assertIn("lock()", [e.text for e in kinds(sim, "action")])

    def test_multiplicity_gives_independent_instances(self):
        repo, wheel_d, sm, st = M.single(states=("Idle", "Spin"),
                                         transitions=[("Idle", "Spin", "go", None, None)],
                                         name="Wheel")
        car = PartDefinition(name="Car"); repo.root_package.own(car)
        u = PartUsage(name="wheel", typed_by=wheel_d)
        from kerml.features import MultiplicityRange
        u.multiplicity = MultiplicityRange(4, 4)
        car.own(u)
        sim = S.Simulation(car)
        sim.start()
        self.assertEqual([i.path for i in sim.root.children],
                         [f"Car.wheel[{n}]" for n in range(4)])
        sim.post("wheel[2]", "go")
        sim.run()
        self.assertEqual([state(sim, f"wheel[{n}]") for n in range(4)],
                         ["Idle", "Idle", "Spin", "Idle"])

    def test_step_limit(self):
        sim = self.sim(transitions=[("A", "A", "after 1", None, None)])
        sim.max_steps = 5
        sim.run(until=100)
        self.assertIn("step limit", sim.stopped_reason)


class PortRoutingTest(unittest.TestCase):

    def setUp(self):
        self.sim = S.Simulation(S.find_root(M.plant(), "Plant"))
        self.sim.start()

    def test_sibling_ports(self):
        self.sim.post("sensor", "sample", {"v": 42})
        self.sim.run()
        self.assertEqual(self.sim.resolve("controller").attributes["last"], 42)

    def test_out_through_boundary_and_back_in(self):
        self.sim.post("pod.inner", "fire")
        self.sim.run()
        self.assertEqual(self.sim.resolve("controller").attributes["alarms"], 1)
        # The controller's Ack goes out of 'cmd', into pod's boundary port, on to inner.rx.
        self.assertEqual(self.sim.resolve("pod.inner").attributes["acks"], 1)

    def test_accept_via_port_only_matches_that_port(self):
        self.sim.post("controller", "Reading", {"value": 7})        # not through 'input'
        self.sim.run()
        self.assertEqual(self.sim.resolve("controller").attributes["last"], 0)

    def test_unknown_port_is_a_warning(self):
        self.sim.run_action("send X() via nosuch", self.sim.resolve("sensor"))
        self.assertTrue(any("nosuch" in e.text for e in kinds(self.sim, "warning")))


class ExpressionsTest(unittest.TestCase):

    def test_no_code_execution(self):
        repo, d, sm, st = M.single(attributes={"x": 1})
        sim = S.Simulation(d)
        for bad in ("__import__('os')", "x.__class__", "open('f')", "(lambda: 1)()", "x ** 1000"):
            with self.assertRaises(SimExpressionError, msg=bad):
                sim.evaluate(bad, sim.root)
        self.assertEqual(sim.evaluate("abs(-x) + max(2, 3) if x else 0", sim.root), 4)

    def test_statement_parsing(self):
        st = parse_action("a = 1; b += a * 2; send Go(k=1, m=a) to other; send Stop via p; beep()")
        self.assertEqual([type(s) for s in st], [Assign, Assign, Send, Send, Opaque])
        self.assertEqual(st[2].mode, "to")
        self.assertEqual(st[3].mode, "via")

    def test_triggers_and_times(self):
        self.assertEqual(parse_trigger(None).kind, "completion")
        self.assertEqual(parse_trigger("accept Go via p").port, "p")
        self.assertEqual(parse_trigger("when x > 1").kind, "when")
        self.assertEqual(parse_trigger("??").kind, "invalid")
        self.assertEqual(parse_time("200 [ms]"), 0.2)
        self.assertEqual(parse_time("1.5"), 1.5)

    def test_initial_values(self):
        self.assertEqual(initial_value("2.5 kg"), 2.5)
        self.assertIs(initial_value("true"), True)
        self.assertEqual(initial_value("Nominal"), "Nominal")


class ScenarioTest(unittest.TestCase):

    def test_validation(self):
        for bad in ([], {"steps": [{"at": -1, "send": "x"}]}, {"steps": [{"send": "x", "set": {}}]},
                    {"bogus": 1}, {"until": "soon"}):
            with self.assertRaises(S.ScenarioError, msg=bad):
                S.Scenario.from_dict(bad)

    def test_expectation_failures_and_not_reached(self):
        r = S.run_scenario(M.traffic(), {"root": "TrafficSystem", "until": 50, "steps": [
            {"at": 10, "expect": {"state": {"controller": "Green"}}},
            {"at": 60, "expect": {"attr": {"controller.cycles": 1}}}]})
        self.assertFalse(r.passed)
        self.assertEqual([x.passed for x in r.sim.recorder.expectations], [False, False])
        self.assertIn("not reached", [x.message for x in r.sim.recorder.expectations])

    def test_root_is_found_when_unique(self):
        self.assertEqual(S.find_root(M.traffic(), None).name, "TrafficSystem")


class ExtensionPointTest(unittest.TestCase):
    """Another kind of simulation plugs in without touching the kernel."""

    def test_custom_engine_receives_events_and_settles(self):
        seen = []

        class Counter(BehaviorEngine):
            kind = "counter"

            def accept(self, event):
                seen.append((self.instance.path, event.name))
                return True

        saved = list(_ENGINES)
        try:
            register_engine("counter",
                            lambda inst: [inst.definition] if inst.definition is not None
                            and inst.definition.name == "Lamp" else [],
                            Counter)
            self.assertIn("counter", S.engine_kinds())
            sim = S.Simulation(S.find_root(M.traffic(), "TrafficSystem"))
            sim.post("controller", "powerOn")
            sim.run(until=5)
            self.assertEqual(seen, [("TrafficSystem.lamp", "Switch")])
        finally:
            _ENGINES[:] = saved


if __name__ == "__main__":
    unittest.main()
