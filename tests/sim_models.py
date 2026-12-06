"""Small models used by the simulation tests (tests/test_sim_*.py)."""
from __future__ import annotations

from engine import Repository
from engine import architecture as A
from sysmlv2.definitions import AttributeUsage, PartDefinition, PartUsage
from sysmlv2.state_machines import attach_state_machine


def traffic() -> Repository:
    """A controller with timed lights that switches a lamp by ``send ... to``."""
    repo = Repository(name="Traffic")
    system = PartDefinition(name="TrafficSystem"); repo.root_package.own(system)
    ctl_d = PartDefinition(name="Controller"); repo.root_package.own(ctl_d)
    lamp_d = PartDefinition(name="Lamp"); repo.root_package.own(lamp_d)
    ctl_d.own(AttributeUsage(name="cycles", default_value=0))
    ctl_d.own(AttributeUsage(name="carWaiting", default_value="false"))
    lamp_d.own(AttributeUsage(name="on", default_value=False))
    system.own(PartUsage(name="controller", typed_by=ctl_d))
    system.own(PartUsage(name="lamp", typed_by=lamp_d))
    sm = attach_state_machine(ctl_d, "Lights")
    off = sm.add_state("Off", is_initial=True)
    red = sm.add_state("Red", entry="send Switch(on=true) to lamp")
    green = sm.add_state("Green", entry="cycles += 1")
    sm.add_transition(off, red, trigger="powerOn")
    sm.add_transition(red, green, trigger="after 30 [s]")
    sm.add_transition(green, red, trigger="after 20 s", guard="carWaiting")
    sm.add_transition(green, red, trigger="when cycles >= 3")
    lsm = attach_state_machine(lamp_d, "LampSM")
    dark = lsm.add_state("Dark", is_initial=True)
    lit = lsm.add_state("Lit", entry="on = event.on")
    lsm.add_transition(dark, lit, trigger="Switch")
    return repo


def single(*, states=("A", "B"), transitions=(), attributes=None, name="Device"):
    """One part definition with one state machine; the first state is initial.

    ``transitions`` are ``(source, target, trigger, guard, effect)`` tuples.
    Returns (repo, definition, machine, {state name: state}).
    """
    repo = Repository(name="Single")
    d = PartDefinition(name=name); repo.root_package.own(d)
    for k, v in (attributes or {}).items():
        d.own(AttributeUsage(name=k, default_value=v))
    sm = attach_state_machine(d, "SM")
    st = {}
    for i, s in enumerate(states):
        final = s.startswith("final:")
        n = s.split(":", 1)[1] if final else s
        st[n] = sm.add_state(n, is_initial=(i == 0), is_final=final)
    for src, dst, trig, guard, effect in transitions:
        sm.add_transition(st[src], st[dst], trigger=trig, guard=guard, effect=effect)
    return repo, d, sm, st


def plant() -> Repository:
    """Port routing: sensor -> controller between siblings, and through boundary ports.

    Plant
      sensor   (out port 'reading')         --> controller.in
      pod      boundary 'out' <- inner.tx    --> controller.alarm
      controller sends 'Ack' via 'cmd'       --> pod boundary 'cmdIn' -> inner.rx
    """
    repo = Repository(name="PlantModel")
    arch = A.create_architecture(repo, "Plant")
    sensor = A.add_component(repo, arch, "sensor")
    ctl = A.add_component(repo, arch, "controller")
    pod = A.add_component(repo, arch, "pod")
    inner = A.add_component(repo, pod, "inner")
    A.add_port(repo, sensor, "reading", direction="out")
    A.add_port(repo, ctl, "input", direction="in")
    A.add_port(repo, ctl, "alarm", direction="in")
    A.add_port(repo, ctl, "cmd", direction="out")
    A.add_port(repo, pod, "out", direction="out")
    A.add_port(repo, pod, "cmdIn", direction="in")
    A.add_port(repo, inner, "tx", direction="out")
    A.add_port(repo, inner, "rx", direction="in")
    A.connect(repo, arch, (sensor, "reading"), (ctl, "input"))
    A.connect(repo, arch, (pod, "out"), (ctl, "alarm"))
    A.connect(repo, arch, (ctl, "cmd"), (pod, "cmdIn"))
    A.connect(repo, pod, (inner, "tx"), (None, "out"))
    A.connect(repo, pod, (None, "cmdIn"), (inner, "rx"))
    ctl.own(AttributeUsage(name="last", default_value=0))
    ctl.own(AttributeUsage(name="alarms", default_value=0))
    inner.own(AttributeUsage(name="acks", default_value=0))

    s = attach_state_machine(sensor, "SensorSM")
    idle = s.add_state("Idle", is_initial=True)
    s.add_transition(idle, idle, trigger="sample", effect="send Reading(value=event.v) via reading")
    c = attach_state_machine(ctl, "CtlSM")
    run = c.add_state("Run", is_initial=True)
    c.add_transition(run, run, trigger="accept Reading via input", effect="last = value")
    c.add_transition(run, run, trigger="Alarm", effect="alarms += 1; send Ack() via cmd")
    i = attach_state_machine(inner, "InnerSM")
    on = i.add_state("On", is_initial=True)
    i.add_transition(on, on, trigger="fire", effect="send Alarm() via tx")
    i.add_transition(on, on, trigger="Ack", effect="acks += 1")
    return repo
