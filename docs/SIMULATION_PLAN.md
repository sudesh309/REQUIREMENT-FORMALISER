# Simulation plan

How the tool simulates SysML v2 models: state machines first, then sequence,
activity (action flow) and port-flow behaviour on the same kernel.

Status: steps S0 (`sysml_sim/`, section 7) and S3 (the studio's Simulation tab) are implemented. A local LLM can also build and simulate models (docs/LOCAL_LLM_AGENTS.md). Later steps
are planned here as work packages with contracts and acceptance criteria.

Related: `docs/SPEC_GAP_ANALYSIS.md` (conformance phases this depends on),
`docs/ARCHITECTURE_REVIEW.md` (production work packages),
`docs/adr/0002-*.md` (model structure).

---

## 1. Before this plan

Each part definition could own state machines
(`sysmlv2/state_machines.py`), and `StateMachineRunner` stepped one of them:
`fire(event, **payload)` checked guards against the event payload, moved
between flat states and recorded a trace. It had no instances, no time, no
attribute values, no executed actions and no communication between parts.
It stays as it is for the existing editors and MCP tools.

---

## 2. Goals

1. Run the behaviour of a whole system, not one machine: every part instance
   in the architecture runs its own behaviours.
2. Follow SysML v2 semantics (run-to-completion, triggers, entry/do/exit,
   nested and parallel states, ports and connectors) as the model support for
   them lands.
3. Be deterministic: the same model and scenario always give the same trace.
4. Produce engineering evidence: traces, coverage, and requirement checks
   with times, usable as verification results.
5. Be open to more behaviour kinds: sequence, activity and port-flow
   simulation plug into the same kernel without changing it.

---

## 3. Architecture

```mermaid
flowchart LR
  M["Model: parts, behaviours, connectors"] --> I["Instantiator: instance tree"]
  SC["Scenario: stimuli and expectations over time"] --> K
  I --> K["Kernel: virtual clock, scheduler, event queues, delivery"]
  K --> EN["Behaviour engines (plug-ins)"]
  EN --> SM["State machine engine (S0, S1)"]
  EN --> AC["Activity engine (A1)"]
  EN --> SQ["Sequence engine (Q1)"]
  EN --> FL["Port-flow engine (F1)"]
  K --> EX["Expression evaluator"]
  K --> R["Recorder: trace, coverage, expectations"]
  R --> OUT["CLI / MCP / web API / studio panel"]
```

Package `sysml_sim/` depends on `kerml`, `sysmlv2` and `engine`, never on a
front end. Front ends call it through `webapp/routes/simulation.py`,
`mcp_server/tools/simulation.py` and `python -m sysml_sim`.

| Module | Responsibility |
|---|---|
| `kernel.py` | `Simulation`: virtual clock in seconds, a scheduler ordered by (time, sequence number), one event queue per instance, delivery, run-to-completion loop, step limits |
| `instances.py` | Builds the instance tree from a root part (definition or usage): one instance per part usage, expanded by multiplicity; attribute values from defaults |
| `expressions.py` | Safe evaluator (no `eval`): literals, names, dotted paths, arithmetic, comparisons, boolean logic, `abs`/`min`/`max`/`round`; and the small action language (assignment, `send`) |
| `engines.py` | `BehaviorEngine` base class and the engine registry |
| `state_engine.py` | The state machine engine |
| `routing.py` | Delivery of `send ... via <port>` along connectors |
| `recorder.py` | Trace entries, coverage, expectation results, JSON/CSV export |
| `scenario.py` | Scenario files (JSON), running a scenario, results |
| `__main__.py` | Command line |

### 3.1 Extension point for other behaviour kinds

```python
class BehaviorEngine:
    kind: str                                   # "state_machine", "activity", ...
    def __init__(self, sim, instance, behavior): ...
    def start(self) -> None: ...                # called once at time 0
    def accept(self, event: Event) -> bool: ... # run one event to completion; True if consumed
    def settle(self) -> bool: ...               # after any step: change triggers, flows; True if it acted
    def status(self) -> dict: ...               # active states / tokens / position, for the UI
    def coverage(self) -> dict: ...             # visited vs total, per behaviour

register_engine(kind, discover, factory)
#   discover(instance) -> behaviour elements of that instance (e.g. its state machines)
#   factory(sim, instance, element) -> BehaviorEngine
```

The kernel knows only this interface. A new kind of simulation is a new
module that calls `register_engine`; nothing else changes. Planned engines:

| Engine | Simulates | Consumes | Needs from the model |
|---|---|---|---|
| State machine (S0–S1) | Modes and mode logic of each part | Signal, time and change triggers | States, transitions (now); nested/parallel states, `exhibit` (Phase 4b) |
| Activity (A1) | Action flows: `perform` actions with successions, fork/join, decide/merge, loops; token semantics | Start/stop from states or scenario; item flows | Action metaclasses (Phase 1 B2, Phase 4b) |
| Sequence (Q1) | Either drives a run from a sequence/interaction (messages become stimuli), or checks a run against one (expected message order) | Messages, event occurrences | Event occurrences and messages (Phase 4a/4b) |
| Port flow (F1) | Values flowing along connectors: an `out` attribute or flow end change propagates to connected `in` features each step, with optional delay; interface units checked | Attribute changes on ports | Flows and item flows (Phase 4a), interface definitions (existing) |

All engines share the clock, queues, attribute store, recorder and
scenarios, so a single run can mix them: for example a state machine whose
entry action starts an activity whose output flows through a port to another
part's state machine.

---

## 4. Semantics

| Topic | Rule |
|---|---|
| Time | Virtual seconds, discrete events. The scheduler jumps to the next due item. Units in time triggers are converted (`after 200 [ms]`). |
| Order | Items due at the same time run in the order they were scheduled. Results are deterministic. |
| Run to completion | An instance processes one event at a time: exit actions, effect, entry actions, then completion transitions and change triggers, before the next event. |
| Delivery | Every behaviour of the receiving instance is offered the event. An event no behaviour consumes is discarded and logged. |
| Triggers | `E` or `accept E` (signal), `after <t>` (relative, armed on entering the source state, cancelled on leaving it), `at <t>` (absolute), `when <expr>` (fires when the expression becomes true), none (completion transition). |
| Guards | Expressions over the instance's attributes, the event's payload (by name and as `event.<name>`) and child instances (`child.attr`). An error makes the guard false and is logged. |
| Conflicts | Several enabled transitions: the first in declaration order fires and a warning is logged. (Phase S1: the innermost state wins first.) |
| Actions | Statements separated by `;`: `x = expr`, `x += expr` (also `-=`, `*=`, `/=`), `send E(k=expr, ...) to <path>`, `send E(...) via <port>`. Text that is not a statement (for example `lock()`) is recorded as an opaque action. `do` actions are recorded when the state is entered. |
| Final states | Entering a final state stops that state machine; the instance keeps receiving events for its other behaviours. |
| Safety limits | A step limit and a per-step limit on chained zero-time transitions stop livelocks with an error entry instead of hanging. |

---

## 5. Scenarios and results

Scenario file (JSON):

```json
{
  "root": "TrafficSystem",
  "until": 120,
  "steps": [
    {"at": 0,  "send": "powerOn", "to": "controller"},
    {"at": 5,  "set": {"controller.carWaiting": true}},
    {"at": 30, "expect": {"state": {"controller": "NorthSouthGreen"},
                          "attr": {"controller.cycles": 1}}}
  ]
}
```

A run returns: the trace (time, instance, kind, text, data), coverage per
behaviour (states and transitions visited of the total), every expectation
with pass or fail, and an overall verdict. Exports: JSON and CSV. The command
line exits with 0 when every expectation passes, 1 otherwise, 2 on bad input,
so scenarios can run in CI.

---

## 6. Work packages

| ID | Package | Size | Depends on | Status |
|---|---|---|---|---|
| S0 | Kernel, instances, expressions, state machine engine on today's model, timers, change triggers, `send ... to`/`via`, scenarios, recorder, CLI, MCP and web API | S | — | Done |
| S1 | Spec state semantics: nested states, parallel regions, entry transitions, `exhibit`, entry/do/exit as real actions, reading `.sysml` text models | M | Phase 1 A4, Phase 2b, Phase 3 expressions | Planned |
| S2 | Communication at scale: typed signals (item definitions) with payload checking, port direction checks, many instances, performance budget (10,000 instances, 100,000 events in under 10 s) | M | S1 | Planned |
| S3 | Studio Simulation panel: run/step/pause/speed, event injector, active states highlighted on the state diagram and canvas, attribute watch list, timeline chart | M | S0; best after architecture-review F1 | Done (Simulation tab) |
| S4 | Verification link: requirement constraints checked during runs; results stored against verification cases and shown in the requirements views | S | S1, Phase 4c | Planned |
| A1 | Activity engine | M | Phase 4b | Planned |
| Q1 | Sequence engine (drive and check) | M | Phase 4a/4b | Planned |
| F1 | Port-flow engine | M | Phase 4a | Planned |
| X1 | Co-simulation with FMI units for plant models (optional plug-in, outside the standard-library rule) | M | F1 | Optional |

Each later package:

- registers through `register_engine` or extends `state_engine.py`, never edits
  the kernel's public interface without updating this document;
- adds reference models with expected traces under `tests/data/sim/`;
- keeps every earlier scenario's trace unchanged unless the change is a
  documented semantics fix;
- passes `python -m tools.gate`.

Acceptance criteria for S1, beyond the above: the published validation model
`sysml_spec/examples/sysml/validation/05-State-based Behavior` runs from its
`.sysml` text with an expected trace checked in.

---

## 7. What S0 delivers

- `sysml_sim/` package as in section 3, with the state machine engine
  registered as the first behaviour engine.
- Command line: `python -m sysml_sim <project.json> <scenario.json> [--json out] [--csv out]`
  (also installed as `sysml-sim`).
- MCP tools: `sysml_sim_start`, `sysml_sim_send`, `sysml_sim_set`,
  `sysml_sim_run`, `sysml_sim_status`, `sysml_sim_trace`,
  `sysml_sim_run_scenario`.
- Web API: `POST /api/sim/start`, `POST /api/sim/send`, `POST /api/sim/set`,
  `POST /api/sim/run`, `GET /api/sim/status`, `GET /api/sim/trace`,
  `POST /api/sim/scenario`. Simulation requests do not create undo steps.
- Tests: `tests/test_sim_*.py`.

Known limits of S0 (lifted by S1–S2): flat states only; `is_parallel` is not
yet honoured; states and transitions come from the studio's state-machine
editor, not from `.sysml` text; payloads are untyped.
