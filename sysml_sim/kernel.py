"""The simulation kernel: virtual clock, scheduler, event delivery.

Time is virtual and measured in seconds. The scheduler is a heap ordered by
``(time, priority, sequence)``: items due at the same time run in the order
they were scheduled, and expectations (priority 1) run after everything else
due at that time. Runs are therefore deterministic.

Each instance has a FIFO event queue. Delivering an event offers it to every
behaviour engine of the instance; each engine runs it to completion. After
every step the kernel lets all engines *settle* (completion transitions,
change triggers, ...) until none acts; a chain longer than ``max_chain`` is
stopped with an error entry, so a livelock cannot hang the run.
"""
from __future__ import annotations

import heapq
import itertools
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from kerml.elements import Element

from .engines import BehaviorEngine, engines_for
from .expressions import (
    Assign, Opaque, Scope, Send, SimExpressionError, eval_node, evaluate, parse_action,
)
from .instances import Instance, build_instances
from .recorder import Recorder, json_value


class SimulationError(RuntimeError):
    """A request the simulation cannot honour (unknown instance, bad value, ...)."""


@dataclass
class Event:
    name: str
    payload: dict = field(default_factory=dict)
    source: Optional[str] = None        # sender path, or None for the scenario / user
    via: Optional[str] = None           # receiving port name, for port deliveries


@dataclass(order=True)
class _Item:
    time: float
    priority: int
    seq: int
    label: str = field(compare=False)
    fn: Callable[[], None] = field(compare=False)


class Simulation:
    """A run of the behaviours of every instance under ``root``."""

    def __init__(self, root: Element, *, max_steps: int = 1_000_000, max_chain: int = 1_000,
                 recorder: Optional[Recorder] = None) -> None:
        self.root_element = root
        self.root = build_instances(root)
        self.instances: dict[str, Instance] = {i.path: i for i in self.root.walk()}
        self.recorder = recorder or Recorder()
        self.now = 0.0
        self.steps = 0
        self.max_steps = max_steps
        self.max_chain = max_chain
        self.started = False
        self.stopped_reason: Optional[str] = None
        self._heap: list[_Item] = []
        self._seq = itertools.count()
        self._cancelled: set[int] = set()
        self.engines: list[BehaviorEngine] = []
        for inst in self.root.walk():
            inst.engines = engines_for(self, inst)
            self.engines.extend(inst.engines)

    # --- recording ------------------------------------------------------------
    def record(self, instance: Instance | str, kind: str, text: str, **data: Any) -> None:
        path = instance if isinstance(instance, str) else instance.path
        self.recorder.log(self.now, path, kind, text, **data)

    # --- scheduling -----------------------------------------------------------
    def schedule(self, at: float, fn: Callable[[], None], label: str = "",
                 *, priority: int = 0) -> int:
        """Run ``fn`` at absolute time ``at`` (not before now); returns a handle."""
        if not isinstance(at, (int, float)) or math.isnan(at):
            raise SimulationError(f"invalid time {at!r}")
        item = _Item(max(float(at), self.now), priority, next(self._seq), label, fn)
        heapq.heappush(self._heap, item)
        return item.seq

    def cancel(self, handle: int) -> None:
        self._cancelled.add(handle)

    @property
    def pending(self) -> int:
        return sum(1 for i in self._heap if i.seq not in self._cancelled)

    def next_time(self) -> Optional[float]:
        while self._heap and self._heap[0].seq in self._cancelled:
            self._cancelled.discard(heapq.heappop(self._heap).seq)
        return self._heap[0].time if self._heap else None

    # --- lifecycle --------------------------------------------------------------
    def start(self) -> None:
        if self.started:
            return
        self.started = True
        self.record(self.root, "start",
                    f"{len(self.instances)} instances, {len(self.engines)} behaviours")
        for engine in self.engines:
            engine.start()
        self.settle()

    def step(self) -> bool:
        """Run the next due item; False when nothing is scheduled or the run stopped."""
        self.start()
        if self.stopped_reason:
            return False
        if self.next_time() is None:
            return False
        if self.steps >= self.max_steps:
            self._stop(f"step limit {self.max_steps} reached")
            return False
        item = heapq.heappop(self._heap)
        self.now = item.time
        self.steps += 1
        item.fn()
        if item.priority == 0:
            self.settle()
        return True

    def run(self, until: Optional[float] = None, max_steps: Optional[int] = None) -> int:
        """Run until nothing is scheduled, time passes ``until``, or ``max_steps`` items ran.

        With ``until`` the clock ends at ``until`` even when the model went quiet earlier.
        Returns the number of items run.
        """
        self.start()
        done = 0
        while not self.stopped_reason:
            if max_steps is not None and done >= max_steps:
                break
            t = self.next_time()
            if t is None or (until is not None and t > until):
                break
            if not self.step():
                break
            done += 1
        if until is not None and not self.stopped_reason and self.now < until:
            self.now = float(until)
        return done

    def _stop(self, reason: str) -> None:
        self.stopped_reason = reason
        self.record(self.root, "stop", reason)

    def settle(self) -> None:
        for _ in range(self.max_chain):
            acted = [e.settle() for e in self.engines]
            if not any(acted):
                return
        self.record(self.root, "error",
                    f"more than {self.max_chain} zero-time reactions in a row (livelock?)")
        self._stop("livelock")

    # --- instances ----------------------------------------------------------------
    def resolve(self, path: str, relative_to: Optional[Instance] = None) -> Instance:
        """An instance by full path, path below the root, or (with ``relative_to``)
        by a path starting at ``self``, ``parent``, a child, or a part of any ancestor."""
        path = (path or "").strip()
        if not path or path == self.root.path:
            return self.root
        if path in self.instances:
            return self.instances[path]
        below = f"{self.root.path}.{path}"
        if below in self.instances:
            return self.instances[below]
        if relative_to is not None:
            head, *rest = path.split(".")
            start: Optional[Instance]
            if head == "self":
                start = relative_to
            elif head == "parent":
                start = relative_to.parent
            else:
                start = None
                scope: Optional[Instance] = relative_to
                while scope is not None and start is None:
                    start = scope.child(head)
                    scope = scope.parent
                if start is None and head == self.root.name:
                    start = self.root
            if start is not None:
                for part in rest:
                    nxt = start.child(part)
                    if nxt is None:
                        start = None
                        break
                    start = nxt
                if start is not None:
                    return start
        raise SimulationError(f"no instance {path!r}")

    def split_attribute(self, ref: str, relative_to: Optional[Instance] = None
                        ) -> tuple[Instance, str]:
        """``"path.to.instance.attr"`` -> (instance, "attr"); a bare name is the root's."""
        ref = (ref or "").strip()
        if "." not in ref:
            inst = relative_to or self.root
        else:
            inst_path, ref = ref.rsplit(".", 1)
            inst = self.resolve(inst_path, relative_to)
        if ref not in inst.attributes:
            raise SimulationError(f"{inst.path} has no attribute {ref!r}")
        return inst, ref

    def set_attribute(self, ref: str, value: Any, *, relative_to: Optional[Instance] = None,
                      settle: bool = True) -> None:
        inst, name = self.split_attribute(ref, relative_to)
        old = inst.attributes.get(name)
        inst.attributes[name] = value
        self.record(inst, "set", f"{name} = {value!r}", attribute=name, old=old, new=value)
        if settle and self.started:
            self.settle()

    # --- events -------------------------------------------------------------------
    def post(self, target: Instance | str, name: str, payload: Optional[dict] = None, *,
             at: Optional[float] = None, delay: float = 0.0, source: Optional[Instance] = None,
             via: Optional[str] = None) -> int:
        """Deliver event ``name`` to ``target`` at ``at`` (absolute) or after ``delay``."""
        inst = target if isinstance(target, Instance) else self.resolve(target)
        ev = Event(name, dict(payload or {}), source.path if source else None, via)
        when = at if at is not None else self.now + max(0.0, float(delay))
        return self.schedule(when, lambda: self._deliver(inst, ev), f"{name} -> {inst.path}")

    def _deliver(self, inst: Instance, ev: Event) -> None:
        inst.queue.append(ev)
        self.record(inst, "event", ev.name + (f" via {ev.via}" if ev.via else ""),
                    event=ev.name, payload=ev.payload, source=ev.source)
        while inst.queue and not self.stopped_reason:
            current = inst.queue.popleft()
            consumed = [e.accept(current) for e in inst.engines]
            if not any(consumed):
                self.record(inst, "discard", f"{current.name} (no behaviour accepted it)",
                            event=current.name)
            self.settle()

    # --- actions --------------------------------------------------------------------
    def scope(self, instance: Instance, payload: Optional[dict] = None) -> Scope:
        return Scope(instance, dict(payload or {}), self.now)

    def evaluate(self, text: str, instance: Instance, payload: Optional[dict] = None) -> Any:
        return evaluate(text, self.scope(instance, payload))

    def run_action(self, action: Any, instance: Instance, payload: Optional[dict] = None,
                   *, where: str = "") -> None:
        """Run an action: a callable (authoring API) or action text (see expressions)."""
        if action is None or action == "":
            return
        if callable(action):
            try:
                action(dict(payload or {}))
            except Exception as ex:  # noqa: BLE001 - a model callable must not end the run
                self.record(instance, "error", f"{where}: {ex}")
            return
        if not isinstance(action, str):
            self.record(instance, "action", f"{where}: {action!r}")
            return
        try:
            statements = parse_action(action)
        except SimExpressionError as ex:
            self.record(instance, "error", f"{where}: {ex}")
            return
        scope = self.scope(instance, payload)
        for st in statements:
            try:
                if isinstance(st, Assign):
                    self._assign(instance, st, scope)
                elif isinstance(st, Send):
                    self._send(instance, st, scope)
                else:
                    assert isinstance(st, Opaque)
                    self.record(instance, "action", st.text, where=where)
            except (SimExpressionError, SimulationError) as ex:
                self.record(instance, "error", f"{where}: {st.text}: {ex}")

    def _assign(self, instance: Instance, st: Assign, scope: Scope) -> None:
        value = eval_node(st.value, scope)
        inst = instance
        for part in st.target[:-1]:
            nxt = inst.parent if part == "parent" else inst if part == "self" else inst.child(part)
            if nxt is None:
                raise SimulationError(f"no part {part!r} under {inst.path}")
            inst = nxt
        name = st.target[-1]
        if name not in inst.attributes:
            raise SimulationError(f"{inst.path} has no attribute {name!r}")
        if st.op is not None:
            try:
                value = st.op(inst.attributes[name], value)
            except (TypeError, ArithmeticError) as ex:
                raise SimExpressionError(str(ex)) from ex
        old = inst.attributes[name]
        inst.attributes[name] = value
        self.record(inst, "set", f"{name} = {value!r}", attribute=name, old=old, new=value)

    def _send(self, instance: Instance, st: Send, scope: Scope) -> None:
        payload = {k: eval_node(v, scope) for k, v in st.args.items()}
        if st.mode == "to":
            target = self.resolve(st.destination, relative_to=instance)
            self.record(instance, "send", f"{st.event} to {target.path}",
                        event=st.event, target=target.path, payload=payload)
            self.post(target, st.event, payload, source=instance)
            return
        from .routing import route_out
        receivers = route_out(self, instance, st.destination)
        if not receivers:
            self.record(instance, "warning",
                        f"send {st.event} via {st.destination}: no connected receiver")
            return
        for target, port in receivers:
            self.record(instance, "send", f"{st.event} via {st.destination} to {target.path}.{port}",
                        event=st.event, target=target.path, port=port, payload=payload)
            self.post(target, st.event, payload, source=instance, via=port)

    # --- reports --------------------------------------------------------------------
    def status(self) -> dict:
        return {
            "time": self.now, "steps": self.steps, "started": self.started,
            "pending": self.pending, "next_time": self.next_time(),
            "stopped": self.stopped_reason,
            "instances": [
                {"path": i.path, "name": i.name, "element_id": i.element.element_id,
                 "parent": i.parent.path if i.parent else None,
                 "attributes": {k: json_value(v) for k, v in i.attributes.items()},
                 "behaviours": [e.status() for e in i.engines]}
                for i in self.root.walk()],
        }

    def coverage(self) -> list[dict]:
        return [e.coverage() for e in self.engines]
