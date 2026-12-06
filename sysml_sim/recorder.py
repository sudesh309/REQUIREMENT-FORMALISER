"""What a simulation run records: trace, expectation results, exports."""
from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

# Trace entry kinds, so readers can filter without parsing text.
KINDS = ("start", "enter", "exit", "transition", "event", "discard", "action", "set",
         "send", "timer", "final", "warning", "error", "expect", "stop")
MAX_ENTRIES = 1_000_000


def json_value(v: Any) -> Any:
    """``v`` as something JSON can hold (instances become their path)."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (list, tuple)):
        return [json_value(x) for x in v]
    if isinstance(v, dict):
        return {str(k): json_value(x) for k, x in v.items()}
    path = getattr(v, "path", None)
    return path if isinstance(path, str) else repr(v)


@dataclass
class TraceEntry:
    time: float
    instance: str
    kind: str
    text: str
    data: dict = field(default_factory=dict)


@dataclass
class Expectation:
    time: float
    check: str              # "state" or "attr"
    target: str
    expected: Any
    actual: Any
    passed: bool
    message: str = ""


class Recorder:
    """Collects trace entries and expectation results."""

    def __init__(self, max_entries: int = MAX_ENTRIES) -> None:
        self.entries: list[TraceEntry] = []
        self.expectations: list[Expectation] = []
        self.max_entries = max_entries
        self.dropped = 0

    def log(self, time: float, instance: str, kind: str, text: str, **data: Any) -> None:
        if len(self.entries) >= self.max_entries:
            self.dropped += 1
            return
        self.entries.append(TraceEntry(time, instance, kind, text,
                                       {k: json_value(v) for k, v in data.items()}))

    def expect(self, result: Expectation, instance: str = "") -> None:
        self.expectations.append(result)
        self.log(result.time, instance or result.target, "expect",
                 f"{'PASS' if result.passed else 'FAIL'} {result.check} {result.target} "
                 f"= {result.expected!r}" + ("" if result.passed else f" (was {result.actual!r})"))

    # --- queries --------------------------------------------------------------
    def lines(self, since: int = 0) -> list[str]:
        return [f"{e.time:10.3f}  {e.instance:<28} {e.kind:<10} {e.text}"
                for e in self.entries[since:]]

    @property
    def errors(self) -> list[TraceEntry]:
        return [e for e in self.entries if e.kind == "error"]

    # --- exports --------------------------------------------------------------
    def trace_dicts(self, since: int = 0) -> list[dict]:
        return [asdict(e) for e in self.entries[since:]]

    def to_csv(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["time", "instance", "kind", "text", "data"])
        for e in self.entries:
            w.writerow([e.time, e.instance, e.kind, e.text,
                        json.dumps(e.data, sort_keys=True) if e.data else ""])
        return buf.getvalue()

    def expectation_dicts(self) -> list[dict]:
        return [{**asdict(x), "expected": json_value(x.expected), "actual": json_value(x.actual)}
                for x in self.expectations]

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for e in self.entries:
            counts[e.kind] = counts.get(e.kind, 0) + 1
        return {"entries": len(self.entries), "dropped": self.dropped, "by_kind": counts,
                "expectations": len(self.expectations),
                "failed": sum(1 for x in self.expectations if not x.passed)}

    def last_time(self) -> Optional[float]:
        return self.entries[-1].time if self.entries else None
