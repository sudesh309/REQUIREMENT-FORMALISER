"""``python -m sysml_sim <project.json> <scenario.json> [--json out] [--csv out] [--quiet]``

Runs a scenario against a saved project and prints the trace, coverage and
expectation results. Exit code: 0 when every expectation passed and the run had
no errors, 1 otherwise, 2 for bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sysml-sim", description="Run a simulation scenario.")
    ap.add_argument("project", type=Path, help="project file saved by the studio (.json)")
    ap.add_argument("scenario", type=Path, help="scenario file (.json)")
    ap.add_argument("--json", type=Path, help="write the full result (trace, coverage) here")
    ap.add_argument("--csv", type=Path, help="write the trace as CSV here")
    ap.add_argument("--quiet", action="store_true", help="print only the verdict")
    args = ap.parse_args(argv)

    from engine import from_json
    from . import Scenario, ScenarioError, SimulationError, run_scenario
    from .instances import InstanceError

    try:
        repo = from_json(args.project.read_text(encoding="utf-8"))
        result = run_scenario(repo, Scenario.load(args.scenario))
    except (OSError, ValueError, ScenarioError, SimulationError, InstanceError) as ex:
        print(f"sysml-sim: {ex}", file=sys.stderr)
        return 2

    rec = result.sim.recorder
    if not args.quiet:
        print("\n".join(rec.lines()))
        print("\nCoverage:")
        for c in result.sim.coverage():
            if c.get("kind") == "state_machine":
                print(f"  {c['instance']}:{c['machine']}  states {c['states_visited']}/"
                      f"{c['states_total']}  transitions {c['transitions_fired']}/"
                      f"{c['transitions_total']}")
        if rec.expectations:
            print("\nExpectations:")
            for x in rec.expectations:
                print(f"  {'PASS' if x.passed else 'FAIL'}  t={x.time:g}  {x.check} {x.target} "
                      f"= {x.expected!r}" + ("" if x.passed else f"  (was {x.actual!r}) {x.message}"))
    if args.json:
        args.json.write_text(json.dumps(result.to_dict(), indent=2) + "\n", encoding="utf-8")
    if args.csv:
        args.csv.write_text(rec.to_csv(), encoding="utf-8")
    s = rec.summary()
    print(f"\n{'PASSED' if result.passed else 'FAILED'}: {s['expectations']} expectations, "
          f"{s['failed']} failed, {len(rec.errors)} errors, end time {result.sim.now:g} s")
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
