"""Simulation of SysML v2 behaviour: a kernel with pluggable behaviour engines.

See docs/SIMULATION_PLAN.md. Quick use::

    from sysml_sim import Simulation, run_scenario

    sim = Simulation(vehicle_definition)
    sim.start()
    sim.post("Vehicle", "start")
    sim.run(until=10)
    print("\\n".join(sim.recorder.lines()))

    result = run_scenario(repo, {"root": "Vehicle", "until": 60, "steps": [...]})
    result.passed, result.to_dict()

Importing the package registers the built-in engines (state machines).
"""
from __future__ import annotations

from . import state_engine as _state_engine  # noqa: F401  (registers the engine)
from .engines import BehaviorEngine, engine_kinds, register_engine
from .expressions import SimExpressionError
from .instances import Instance, InstanceError, build_instances
from .kernel import Event, Simulation, SimulationError
from .recorder import Recorder
from .scenario import Scenario, ScenarioError, SimulationResult, find_root, run_scenario
from .state_engine import StateMachineEngine, parse_trigger

__all__ = [
    "BehaviorEngine", "Event", "Instance", "InstanceError", "Recorder", "Scenario",
    "ScenarioError", "SimExpressionError", "Simulation", "SimulationError",
    "SimulationResult", "StateMachineEngine", "build_instances", "engine_kinds",
    "find_root", "parse_trigger", "register_engine", "run_scenario",
]
