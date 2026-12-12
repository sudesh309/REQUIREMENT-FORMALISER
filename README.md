# SysML v2 Core Engine (KerML-based)

A Python implementation of a SysML v2 modeling core engine, built on a KerML
(Kernel Modeling Language) foundation. Inspired by Dassault / No Magic Cameo
Systems Modeler (MagicDraw SysML v1.6), but aligned with the OMG SysML v2 / KerML
specifications.

## Layers

```
+-------------------------------------------------------+
|  Applications (analysis, simulation, code-gen, UI)    |
+-------------------------------------------------------+
|  SysML v2 Metamodel  (PartDef, PortDef, ActionDef...) |
+-------------------------------------------------------+
|  KerML Kernel        (Element, Type, Feature, ...)    |
+-------------------------------------------------------+
|  Repository | Parser | Validator | Serializer         |
+-------------------------------------------------------+
```

## Modules

- `kerml/` — KerML metamodel: Element, Namespace, Relationship, Type,
  Classifier, Feature, Specialization, Subsetting, Redefinition, Multiplicity.
- `sysmlv2/` — SysML v2 metamodel layered on KerML: Part, Port, Item,
  Action, State, Requirement, Constraint, Connection, View, Analysis cases.
- `engine/repository.py` — In-memory model repository with qualified-name
  resolution, indexing, containment, and traversal.
- `engine/parser.py` — Textual KerML / SysML v2 parser (subset of the OMG
  textual notation) producing metamodel instances.
- `engine/validator.py` — Well-formedness rules (multiplicity, typing,
  redefinition, conformance).
- `engine/serializer.py` — JSON serialization round-trip.
- `examples/` — Sample models that exercise the engine end-to-end.

## Documentation

- **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** — visual, hands-on tour
  of every capability (Definition/Usage, BDD/IBD/Requirements/SM
  diagrams, requirements & parameters, typed links, stereotypes,
  knowledge graph, MCP, GUI workflow, end-to-end LLM example, cheat
  sheet). Rich with Mermaid diagrams.
- **[Studio: System Composer workflow](docs/USER_GUIDE.md#4-studio-system-composer-workflow)**
  — where everything is in the web studio and a click-by-click tutorial
  that builds a small avionics model (architecture → interfaces → profile
  → requirements → allocation → report) without writing code.
- **Feature references** (studio editors, HTTP API, MCP tools, System
  Composer parity):
  [architecture canvas](docs/features/architecture.md) ·
  [interfaces](docs/features/interfaces.md) ·
  [profiles & stereotypes](docs/features/profiles.md) ·
  [requirements & traceability](docs/features/requirements.md) ·
  [allocation](docs/features/allocation.md) ·
  [interop, Model Check & reports](docs/features/interop.md) ·
  [avionics pack](docs/features/avionics.md).
- **[docs/EXTENDING.md](docs/EXTENDING.md)** — how features plug in
  (registries, cross-feature contracts, tests and the wave gate).
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — 11 Mermaid diagrams
  covering layered overview, KerML metamodel, SysML v2 taxonomy,
  link registry, engine data flow, GUI runtime, state-machine runtime,
  MCP protocol, KG export, persistence format, module dependencies.
- **[docs/LOCAL_LLM_AGENTS.md](docs/LOCAL_LLM_AGENTS.md)** — build and simulate
  models with a local LLM: the studio's Assistant tab (Ollama or any
  OpenAI-compatible server), the `sysml-agent` command, and Google ADK agents.
- **[docs/LOCAL_LLM_VSCODE.md](docs/LOCAL_LLM_VSCODE.md)** — connect
  Ollama / Continue / Cline / Copilot Chat to the MCP server.
- **[docs/SIMULATION_PLAN.md](docs/SIMULATION_PLAN.md)** — simulation of state
  machines now, and the plan for sequence, activity and port-flow simulation.
- **[docs/VALIDATION_AEROSPACE.md](docs/VALIDATION_AEROSPACE.md)** — aerospace
  (ARP4754B / ARP4761A) validation of the tool: what works, 25 gaps by severity,
  recommended order.
- **[docs/ARCHITECTURE_REVIEW.md](docs/ARCHITECTURE_REVIEW.md)** — production-readiness
  review, recommended architecture changes and work packages for
  implementing agents.
- **[docs/SPEC_GAP_ANALYSIS.md](docs/SPEC_GAP_ANALYSIS.md)** — what is
  missing against the KerML 1.0, SysML 2.0 and Systems Modeling API
  specifications, and the phased plan to close it.

## Quick start

```bash
pip install -e .                             # no third-party dependencies
sysml-cli examples/vehicle.sysml             # or: python -m engine.cli ...
sysml-web                                    # web UI on http://127.0.0.1:8765
sysml-gui                                    # desktop UI (needs Tk)
sysml-mcp                                    # MCP server over stdio
python examples/build_vehicle.py             # Python API example
```

Saved projects (`.json`) keep elements, typed links, stereotype
applications, parameters, documentation and state machines. Guards,
effects and entry/do/exit actions persist only when given as strings;
Python callables are runtime-only. Guard strings are evaluated by a
restricted expression evaluator (names from the event payload,
literals, comparisons, `and`/`or`/`not`, arithmetic) — never `eval`.

## State machines per Part

Every part definition (`PartDefinition`) and every component (`PartUsage`) can own
one or more state machines:

```python
from sysmlv2 import PartDefinition

vehicle = PartDefinition(name="Vehicle")
sm      = vehicle.attach_state_machine("VehicleSM")

parked  = sm.add_state("Parked",  entry="lock()",   is_initial=True)
driving = sm.add_state("Driving", entry="unlock()", do="monitor()", exit="brake()")
off     = sm.add_state("Off", is_final=True)

sm.add_transition(parked,  driving, trigger="start", effect="releaseBrake()")
sm.add_transition(driving, parked,
                  trigger="park",
                  guard=lambda ctx: ctx.get("speed", 0) == 0)
sm.add_transition(parked,  off,     trigger="shutdown")

r = sm.runner()
r.fire("start")              # → Driving
r.fire("park", speed=10)     # blocked by guard, stays Driving
r.fire("park", speed=0)      # → Parked
r.fire("shutdown")           # → Off  (final)
print(r.trace())
```

Guards may be callables `(ctx) -> bool` or Python expression strings
(evaluated against the event payload). Effects and entry/do/exit
actions may be callables or descriptor strings (string-form is recorded
in the runner trace for codegen/inspection).

Web studio: select a part or component (on the canvas or in the tree) and use the
**State machines** section of the Property Inspector, or right-click a component on
the canvas → **State machines…**. Add a machine, states (the first is the initial
state) and transitions with drop-downs for source and target; delete them with ×;
**Diagram** shows the machine, **Simulate** opens the Simulation tab. A machine on a
part definition runs in every instance; one on a component runs only in that
component. The Advanced menu's state machine commands open the same section.

Desktop GUI: **StateMachine** menu (Attach…, Add state…, Add transition…,
Fire event Ctrl+E, Reset runner) and the Diagram tab gains a
**StateMachine** mode rendering states (with entry/do/exit, initial
filled, finals doubled), guards, and effects.

MCP tools: `sysml_attach_state_machine`, `sysml_add_state`,
`sysml_add_transition`, `sysml_fire_event`,
`sysml_state_machine_status`, `sysml_reset_state_machine`. The
`sysml_export_diagram` tool gains a `statemachine` kind.

## Simulation

`sysml_sim` runs the behaviour of a whole architecture on a virtual clock:
one instance per part usage (expanded by multiplicity), each running the
state machines of its definition. Transitions take signal triggers
(`start`, `accept Reading via input`), time triggers (`after 30 [s]`,
`at 2 min`), change triggers (`when cycles >= 3`) or none (completion).
Guards read attributes and the event payload; actions assign attributes
(`cycles += 1`) and send events to another part (`send Switch(on=true) to lamp`)
or through a port along the connectors (`send Reading(value=v) via out`).
Runs are deterministic and record a trace, coverage and expectation results.

Try the example:

```bash
sysml-sim examples/simulation/traffic_project.json \
          examples/simulation/traffic_scenario.json --json result.json --csv trace.csv
```

A scenario file sends events, sets attributes and checks expectations over time:

```json
{"root": "TrafficSystem", "until": 120, "steps": [
  {"at": 1,  "send": "powerOn", "to": "controller"},
  {"at": 35, "expect": {"state": {"controller": "Green"}, "attr": {"controller.cycles": 1}}}]}
```

The exit code is 0 when every expectation passes. The same operations are
available as MCP tools (`sysml_sim_start`, `sysml_sim_send`, `sysml_sim_set`,
`sysml_sim_run`, `sysml_sim_status`, `sysml_sim_trace`,
`sysml_sim_run_scenario`) and under `/api/sim/` in the web API. In the studio, the **Simulation** tab runs
the same thing interactively: start, step, play at a chosen speed, inject
events, and watch active states on the diagram, a timeline, the trace and
coverage. The **Assistant** tab lets a local LLM build and simulate the model
([docs/LOCAL_LLM_AGENTS.md](docs/LOCAL_LLM_AGENTS.md)). Other kinds of
simulation (activity, sequence, port flow) plug in as behaviour engines: see
[docs/SIMULATION_PLAN.md](docs/SIMULATION_PLAN.md).

## Requirements, parameters & typed links

Authoring requirements, behavioral parameters, and traceability links is
first-class:

```python
from engine import create_link, links_of, list_link_kinds
from sysmlv2 import (
    ActionDefinition, AttributeDefinition, ParameterUsage,
    PartDefinition, RequirementDefinition, VerificationCaseDefinition,
)

# Behavior with directional parameters
Real = AttributeDefinition(name="Real")
accel = ActionDefinition(name="Accelerate")
accel.own(ParameterUsage(name="speed",  parameter_kind="in",     typed_by=Real))
accel.own(ParameterUsage(name="result", parameter_kind="return", typed_by=Real))

# Requirement with subject / stakeholders / actors
Vehicle = PartDefinition(name="Vehicle")
Driver  = PartDefinition(name="Driver")
req = RequirementDefinition(name="MaxSpeed", req_id="REQ-001",
                            text="Speed shall not exceed 130 km/h.")
create_link("subject",     req, Vehicle)
create_link("actor",       req, Driver)
create_link("satisfy",     Vehicle, req)
create_link("verify",      VerificationCaseDefinition(name="VC1"), req)
create_link("allocate",    accel, Vehicle)
```

All available link kinds (15) — usable by name in the GUI Link dialog,
the parser, the MCP `sysml_link` tool, and the `create_link()` API:

| Kind | Class | Notes |
|------|-------|-------|
| `satisfy`            | Satisfy             | populates `target.satisfied_by` |
| `verify`             | Verify              | populates `target.verified_by`  |
| `refine`             | Refine              | |
| `trace`              | Trace               | non-committal traceability |
| `derive`             | DeriveRequirement   | aliases: `derives_from` |
| `copy`               | Copy                | textual copy |
| `allocate`           | Allocation          | function→component / logical→physical |
| `subject`            | SubjectOf           | requirement / case / view subject |
| `stakeholder`        | StakeholderOf       | |
| `actor`              | ActorOf             | requirement / use-case actor |
| `framed_concern`     | FramedConcern       | concern framed by requirement / viewpoint |
| `parameter_binding`  | ParameterBinding    | bind two parameters at invocation |
| `assume`             | AssumeConstraint    | requirement assumes a constraint |
| `require`            | RequireConstraint   | requirement requires a constraint |
| `expose`             | Exposes             | view exposes elements |

Query the graph: `links_of(element, direction='outgoing'|'incoming'|'both', kind='satisfy')`.

GUI: **Links** menu → Create link… (Ctrl+L), New requirement…, Add
parameter to selection. MCP: `sysml_link`, `sysml_list_links`,
`sysml_link_kinds`, `sysml_add_parameter`, `sysml_create_requirement`.

## Custom stereotypes & interfaces

User-defined **stereotypes** and **interfaces** extend the metamodel
without forking it:

```python
from kerml.stereotypes import Stereotype
from sysmlv2 import PartDefinition, InterfaceDefinition

safety = Stereotype(name="safetyCritical", applies_to=[PartDefinition])
safety.define_tag("asilLevel", default="QM")
project.own(safety)

drivetrain = InterfaceDefinition(name="Drivetrain")
project.own(drivetrain)

safety.apply(vehicle, {"asilLevel": "D"})   # attaches a typed tag-bag
```

The GUI exposes Stereotypes › Define / Add tag / Apply menus; the MCP
server exposes `sysml_define_stereotype`, `sysml_apply_stereotype`,
`sysml_list_stereotypes`.

## Visualization

Three diagram domains are rendered:

- **BDD** (Block Definition Diagram) — Definitions with stereotypes,
  features, specialization and composition edges.
- **IBD** (Internal Block Diagram) — internal parts and ports of a
  single PartDefinition joined by connections.
- **Requirements** — Requirement nodes with Satisfy/Verify/Refine/
  Trace/Derive edges.

Two surfaces:

- **GUI Diagram tab** — interactive Tkinter Canvas, no extra deps.
- **`engine.bdd / ibd / requirements`** — Graphviz DOT output, ready
  for `dot -Tsvg` or any DOT-aware renderer.

## Knowledge-graph export

Export the project to any of four interoperable formats:

| Format     | Function                          | Use with                      |
|------------|-----------------------------------|-------------------------------|
| Turtle/RDF | `export_knowledge_graph(r, "turtle")`  | Apache Jena, RDFLib, GraphDB, Stardog |
| JSON-LD    | `export_knowledge_graph(r, "json-ld")` | RDFLib, Neo4j, JSON graph tools       |
| GraphML    | `export_knowledge_graph(r, "graphml")` | Gephi, yEd, Cytoscape, NetworkX       |
| Cypher     | `export_knowledge_graph(r, "cypher")`  | Neo4j browser / bolt clients          |

Every Element becomes a typed node; every typed relationship
(`specializes`, `subsets`, `redefines`, `typedBy`, `owns`,
`stereotype`, `satisfies`, `verifies`, `refines`, `traces`,
`derivesFrom`, `connects`, `imports`) becomes a labeled edge.

The GUI exposes Export › Knowledge graph; the MCP server exposes
`sysml_export_graph` and `sysml_export_diagram`.

## Web frontend

The browser studio in `webapp/` is the primary UI: a System Composer-style
modelling environment with **zero dependencies** (stdlib HTTP backend,
Tailwind and Mermaid vendored, no `pip install`, no `npm`, works offline):

```bash
python -m webapp.server
# → SysML v2 web frontend ready at http://127.0.0.1:8765
```

Then open the URL in any browser. Start with the user guide's
[Studio: System Composer workflow](docs/USER_GUIDE.md#4-studio-system-composer-workflow)
chapter.

Features (toolstrip by task: Modeling · Views · Requirements · Analysis · Interop):

- **Architecture** canvas: components, ports (data / physical / client-server),
  connectors drawn port to port, reference components, Group, Arrange, a
  Property Inspector with stereotype values and badges
  ([docs/features/architecture.md](docs/features/architecture.md))
- **Interfaces**: data / physical / service interfaces, value types, ARINC 429,
  AFDX, MIL-STD-1553, discrete and analog templates, compatibility checks, adapters
  ([docs/features/interfaces.md](docs/features/interfaces.md))
- **Profiles**: stereotypes with typed properties and units (mass, power, DAL…),
  applied in bulk and edited per element ([docs/features/profiles.md](docs/features/profiles.md))
- **Requirements**: sets, Implement / Verify / Derive links by drag and drop,
  suspect links, traceability matrix ([docs/features/requirements.md](docs/features/requirements.md))
- **Allocation**: sets and scenarios, allocation matrix, coverage
  ([docs/features/allocation.md](docs/features/allocation.md))
- **Interop**: Model Check, HTML report, Excel / CSV tables, SysML v2 text, XMI
  import, compare and merge ([docs/features/interop.md](docs/features/interop.md))
- **Avionics pack**: Avionics profile, ARINC 429 / AFDX / MIL-STD-1553B interface library, ARP4754A / DO-178C
  requirement skeletons, FHA table, safety / DAL rules and a complete IMA avionics example, from
  *New from template…* ([docs/features/avionics.md](docs/features/avionics.md))
- One undo history for every edit (Ctrl+Z / Ctrl+Y, named steps)
- **Advanced ▾**: every generic SysML v2 element kind, typed links (Ctrl+L),
  stereotype and state-machine commands, the Links and Parser tabs
- Diagrams rendered live by Mermaid: BDD, IBD, Requirements, StateMachine;
  knowledge-graph export: Turtle / JSON-LD / GraphML / Cypher
- Save / Load JSON, Import `.sysml`, Export current DOT diagram

## GUI

A Tkinter desktop GUI is bundled — three panes (containment tree,
properties editor, validation log) plus a toolbar with one-click
creation of every common SysML v2 element kind:

```bash
sysml-gui            # or: python -m gui.app
```

It needs Tkinter, which some Python installations leave out. If the app does not
start with `ModuleNotFoundError: No module named 'tkinter'`:

| System | Install |
|---|---|
| Debian / Ubuntu | `sudo apt install python3-tk` |
| Fedora | `sudo dnf install python3-tkinter` |
| macOS with Homebrew Python | `brew install python-tk` (matching your Python version) |
| Windows / python.org installers | included; re-run the installer and tick "tcl/tk and IDLE" if missing |

Check with `python -c "import tkinter; tkinter._test()"`. Over SSH or in a
container without a display, use the web studio (`sysml-web`) instead, which is
the main interface.

Features:

- File: New / Open JSON / Save JSON / Import `.sysml`
- Tree: containment view of the project package, right-click to add or delete
- StateMachine menu: attach a state machine to the selected part definition or
  component, add states and transitions, fire events
- Properties pane: edit name, short name, multiplicity, typing (by qualified
  name), `req_id` / `text` fields, documentation; "Apply changes" commits
- **Diagram tab**: BDD / IBD / Requirements rendered live on a Tk Canvas
  with stereotype labels, plus "Export DOT…" for Graphviz
- Toolbar buttons add Package, Part / Attribute / Port / Interface /
  Connection / Action / State / Requirement / Constraint / Enum Def +
  Usages and Stereotype
- Stereotypes menu: Define stereotype, Add tag, Apply to selection
- Export menu: Knowledge graph (Turtle / JSON-LD / GraphML / Cypher)
- F5 runs the validator, listing all issues in the bottom pane

Run tests:

```bash
python -m unittest discover -s tests -v
```

## MCP server

The engine ships an MCP (Model Context Protocol) server so any
MCP-compatible AI agent — Claude Desktop, Claude Code, Cursor, custom
agents — can drive it:

```bash
python -m mcp_server.server     # speaks JSON-RPC 2.0 over stdio
```

### Tools exposed

| Tool                        | Purpose                                              |
|-----------------------------|------------------------------------------------------|
| `sysml_new_project`         | start a fresh project                                |
| `sysml_open_project`        | load from JSON                                       |
| `sysml_save_project`        | save to JSON                                         |
| `sysml_parse_sysml`         | parse `.sysml` source into the model                 |
| `sysml_list_elements`       | filter by kind / parent                              |
| `sysml_get_element`         | fetch by UUID or qualified name                      |
| `sysml_create_element`      | create any SysML v2 element (PartDefinition, ...)    |
| `sysml_delete_element`      | delete and prune subtree                             |
| `sysml_set_property`        | name, multiplicity, doc, req_id, text, abstract, ... |
| `sysml_set_feature_type`    | bind/rebind a Feature's type                         |
| `sysml_connect`             | create a ConnectionUsage between two ends            |
| `sysml_validate`            | run the well-formedness validator                    |
| `sysml_tree`                | dump the containment tree as nested JSON             |
| `sysml_define_stereotype`   | declare a custom stereotype with tags + applies_to   |
| `sysml_apply_stereotype`    | apply a stereotype with tag values to a target       |
| `sysml_list_stereotypes`    | list defined stereotypes / applications on a target  |
| `sysml_export_diagram`      | export BDD / IBD / Requirements as Graphviz DOT      |
| `sysml_export_graph`        | export Turtle / JSON-LD / GraphML / Cypher           |
| `sysml_link`                | create any of 15 typed links between two elements    |
| `sysml_list_links`          | list links touching an element / project-wide        |
| `sysml_link_kinds`          | describe every registered link kind                  |
| `sysml_add_parameter`       | add a directional parameter to a behavior/constraint |
| `sysml_create_requirement`  | create a Requirement and wire its subject/actors etc |
| `sysml_attach_state_machine`| attach a state machine to a part or component        |
| `sysml_add_state`           | add a state (entry/do/exit, initial/final flags)     |
| `sysml_add_transition`      | add a transition (trigger / guard / effect)          |
| `sysml_fire_event`          | step the state machine runner with an event          |
| `sysml_state_machine_status`| introspect states, transitions, current, trace       |
| `sysml_reset_state_machine` | reset the runner to the initial state                |

### Resources exposed

- `sysml://project` — JSON snapshot of the active project
- `sysml://library/kerml` — built-in KerML library
- `sysml://library/sysml` — built-in SysML v2 library

### Wire into Claude Desktop / Claude Code

Copy `mcp_server/claude_desktop_config.example.json` into your client's
config (e.g. `~/Library/Application Support/Claude/claude_desktop_config.json`
on macOS), fix the absolute paths, and restart the client.

### Use with a local LLM in VS Code (Ollama + Continue/Cline/Copilot)

The workspace ships a `.vscode/mcp.json` so MCP-aware VS Code
extensions (GitHub Copilot Chat 1.95+, Continue, Cursor, Cline)
auto-discover the server. Run a local LLM with Ollama and point the
extension at it. See [docs/LOCAL_LLM_VSCODE.md](docs/LOCAL_LLM_VSCODE.md)
for step-by-step setup.

## Mapping to Cameo SysML 1.6 concepts

| Cameo / SysML 1.6        | This engine (SysML v2)              |
|--------------------------|-------------------------------------|
| Block                    | `PartDefinition`                    |
| Part Property            | `PartUsage`                         |
| Value Property           | `AttributeUsage`                    |
| Port / Flow Port         | `PortUsage` (with conjugation)      |
| Connector                | `ConnectionUsage`                   |
| Activity / Action        | `ActionDefinition` / `ActionUsage`  |
| State Machine            | `StateDefinition` / `StateUsage`    |
| Requirement              | `RequirementDefinition` / Usage     |
| Constraint Block         | `ConstraintDefinition`              |
| Generalization           | KerML `Specialization`              |
