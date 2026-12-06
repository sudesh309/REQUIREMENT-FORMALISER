"""Delivery of ``send E via <port>`` along the connectors of the architecture.

A message leaves the sender through one of its ports and follows the
connectors of the enclosing composition:

- to a port of a sibling instance, where it is delivered (or passed further
  in, when that sibling's internals connect the port to one of its own parts);
- to a boundary port of the enclosing composition, from where it continues
  outward through the connectors one level up.

Port directions are not checked yet (docs/SIMULATION_PLAN.md, step S2).
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from engine.structure import connector_ends, connectors_of, ports_of
from kerml.elements import Element

if TYPE_CHECKING:
    from .instances import Instance
    from .kernel import Simulation

MAX_HOPS = 32


def _port(inst: "Instance", name: str) -> Optional[Element]:
    return next((p for p in ports_of(inst.element) if p.name == name), None)


def _connectors(inst: "Instance") -> list[Element]:
    out: list[Element] = []
    for owner in inst.owners():
        for c in connectors_of(owner):
            if c not in out:
                out.append(c)
    return out


def _deliver_in(inst: "Instance", port: Element, hops: int) -> list[tuple["Instance", str]]:
    """Where a message arriving at ``inst``'s ``port`` ends up."""
    inward: list[tuple["Instance", str]] = []
    if hops < MAX_HOPS:
        for conn in _connectors(inst):
            ends = connector_ends(conn, inst.element)
            if not any(ctx is None and end is port for ctx, end in ends):
                continue
            for ctx, end in ends:
                if ctx is None:
                    continue
                for child in inst.instances_of(ctx):
                    inward += _deliver_in(child, end, hops + 1)
    return inward or [(inst, port.name or "")]


def route_out(sim: "Simulation", sender: "Instance", port_name: str,
              _hops: int = 0) -> list[tuple["Instance", str]]:
    """Receivers (instance, port name) of a message sent through ``port_name``."""
    port = _port(sender, port_name)
    parent = sender.parent
    if port is None:
        sim.record(sender, "warning", f"no port {port_name!r} on {sender.path}")
        return []
    if parent is None or _hops >= MAX_HOPS:
        return []
    out: list[tuple["Instance", str]] = []
    for conn in _connectors(parent):
        ends = connector_ends(conn, parent.element)
        if not any(ctx is sender.usage and end is port for ctx, end in ends):
            continue
        for ctx, end in ends:
            if ctx is sender.usage and end is port:
                continue
            if ctx is None:                       # boundary port of the parent: go out
                out += route_out(sim, parent, end.name or "", _hops + 1)
            else:
                for other in parent.instances_of(ctx):
                    if other is not sender:
                        out += _deliver_in(other, end, _hops + 1)
    return out
