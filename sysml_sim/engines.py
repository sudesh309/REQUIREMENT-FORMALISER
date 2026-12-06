"""Behaviour engines: the extension point for kinds of simulation.

The kernel knows nothing about state machines, activities, sequences or flows.
It asks the registry which behaviours an instance has and lets each engine
react to events and to the passing of time. A new kind of simulation is a
module that subclasses :class:`BehaviorEngine` and calls
:func:`register_engine`; the kernel does not change.

Engines registered so far: ``state_machine`` (``sysml_sim.state_engine``).
Planned: ``activity``, ``sequence``, ``flow`` (see docs/SIMULATION_PLAN.md).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Iterable

from kerml.elements import Element

if TYPE_CHECKING:
    from .instances import Instance
    from .kernel import Event, Simulation


class BehaviorEngine:
    """One running behaviour of one instance.

    Subclasses set ``kind`` and override the methods they need. The kernel calls:

    - :meth:`start` once, in instance order, when the simulation starts;
    - :meth:`accept` for every event delivered to the instance (run to
      completion: the engine finishes its reaction before returning);
    - :meth:`settle` after every step, until no engine acts (change triggers,
      completion transitions, flow propagation);
    - :meth:`status` and :meth:`coverage` for reports and front ends.

    Engines schedule their own timed work with ``sim.schedule`` and record what
    they do with ``sim.record``.
    """

    kind = "behavior"

    def __init__(self, sim: "Simulation", instance: "Instance", behavior: Element) -> None:
        self.sim = sim
        self.instance = instance
        self.behavior = behavior
        self.name = f"{instance.path}:{behavior.name or behavior.kind}"

    def start(self) -> None:
        pass

    def accept(self, event: "Event") -> bool:
        """React to ``event``; True when it was consumed."""
        return False

    def settle(self) -> bool:
        """Do any work enabled by the current state; True if anything happened."""
        return False

    def status(self) -> dict:
        return {"kind": self.kind, "name": self.behavior.name}

    def coverage(self) -> dict:
        return {"kind": self.kind, "name": self.name}

    def structure(self) -> dict:
        """What a front end needs to draw this behaviour (states, nodes, lifelines ...)."""
        return {"kind": self.kind, "name": self.behavior.name, "instance": self.instance.path}


Discover = Callable[["Instance"], Iterable[Element]]
Factory = Callable[["Simulation", "Instance", Element], BehaviorEngine]


@dataclass(frozen=True)
class EngineKind:
    kind: str
    discover: Discover
    factory: Factory


_ENGINES: list[EngineKind] = []


def register_engine(kind: str, discover: Discover, factory: Factory) -> None:
    """Add (or replace) a kind of behaviour engine.

    ``discover(instance)`` returns the behaviour elements of an instance that this
    engine runs; ``factory(sim, instance, element)`` builds the engine.
    """
    _ENGINES[:] = [e for e in _ENGINES if e.kind != kind]
    _ENGINES.append(EngineKind(kind, discover, factory))


def engine_kinds() -> list[str]:
    return [e.kind for e in _ENGINES]


def engines_for(sim: "Simulation", instance: "Instance") -> list[BehaviorEngine]:
    out: list[BehaviorEngine] = []
    for ek in _ENGINES:
        for element in ek.discover(instance):
            out.append(ek.factory(sim, instance, element))
    return out
