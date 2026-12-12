# Aerospace validation of the tool: findings and gaps

An aerospace systems engineer's assessment of whether the tool supports a
civil aircraft development programme run to ARP4754B, ARP4761A, DO-178C /
DO-254, and whether its outputs could be used as certification data.

**Method.** A representative case, an air data and flight control function
(two air data computers, a flight control computer, a display), was taken
through the development flow using the tool's own API (the MCP tools, which
the studio shares): project from the avionics template, FHA, requirements and
derivation, architecture with ARINC 429 interfaces, function-to-item
allocation and DAL checks, verification, behaviour and simulation, change
impact, and deliverables. Each finding is marked **[run]** when it was
reproduced in that run, or **[review]** when it comes from reviewing the code.
Assessed on `main` at `581a53b` (December 2026).

---

## 1. Verdict

The tool is **credible for architecture definition, early design trades and
training**, and has some features a certification engineer will like:
classification-driven DAL assignment, DAL allocation checks, interface
compatibility rules, suspect links and ReqIF export.

It is **not yet usable to produce certification credit.** Three gaps would be
raised at the first audit: verification credit survives requirement changes;
there are no baselines, approvals or audit trail; and the DAL decomposition
logic does not model independence. The safety process also stops at the FHA:
there is no PSSA, FTA, FMEA or common cause analysis.

| Process (ARP4754B) | Rating | Main reason |
|---|---|---|
| Safety assessment (5.1, ARP4761A) | Partial | FHA with DAL and probability targets works; no PSSA, FTA, FMEA or CCA; decomposition logic is unsound |
| Development assurance level assignment (5.2) | Partial | FDAL from classification is right; IDAL decomposition and independence are not modelled correctly |
| Requirements capture (5.3) | Partial | Hierarchy, types, verification methods, derive links; IDs not unique project-wide, no quality checks |
| Requirements validation (5.4) | Missing | No validation status, method or evidence separate from verification |
| Implementation verification (5.5) | Partial | Test cases and roll-ups work; credit is not invalidated by change; no evidence records |
| Configuration management (5.6) | Missing | No baselines, change requests, approvals or audit trail |
| Process assurance (5.7) and certification coordination (5.8) | Missing | No plans, compliance matrix or tool qualification data |
| Architecture and interfaces | Good | Direction and interface rules, ARINC 429/664 library, mass and power roll-up |
| Behaviour and simulation | Good for its stage | Deterministic simulation with expectations; results cannot become verification evidence |

---

## 2. What works well (keep)

- **FHA.** Rows with failure condition, flight phase, effect and
  classification. The DAL (A to E) and the probability target (for example
  "< 1E-9" for Catastrophic) are derived from the classification. Invalid
  classifications are refused. A failure condition with no function, or whose
  function is not allocated to any item, is reported. **[run]**
- **DAL allocation check.** A Catastrophic function allocated to a DAL C item
  is an error that names the function, the FHA row and the item. **[run]**
- **Interfaces.** The ARINC 429 word (label, SDI, data, SSM, parity) and
  ARINC 664 messages are in the library. Connecting input to input is refused
  with a clear rule. A compatibility check explains its verdict. **[run]**
- **Requirements.** Hierarchy, IDs unique within a set, type, priority,
  status, verification method, rationale. Typed links (implement, verify,
  derive, refine). Editing text makes links suspect. ARP4754A, DO-178C high-
  and low-level requirement skeletons. ReqIF and CSV import and export; a
  traceability matrix. **[run]**
- **Equipment budgets.** Mass and power roll-up per architecture, broken down
  by DAL. **[run]**
- **Simulation.** State machines on components, deterministic runs, scenarios
  with expectations. An undeclared attribute in a guard is reported instead of
  silently ignored. **[run]**
- **Reports.** An HTML architecture report with traceability, and SysML v2
  text export. **[run]**

---

## 3. Gaps

Severity: **Critical** blocks certification use; **High** would be an audit
finding or a significant engineering risk; **Medium** costs effort or
confidence; **Low** is a usability issue.

### 3.1 Safety assessment and DAL

| ID | Severity | Finding | Recommendation |
|---|---|---|---|
| G-01 | Critical | **DAL decomposition is not based on independence.** The rule accepts decomposition only when the redundant channels are copies of one definition, and reports an error for two dissimilar channels at DAL B carrying a Catastrophic function **[run]**. Under ARP4754B, development independence comes from dissimilarity; identical copies share development errors. There is no way to record an independence claim or its justification. **[review]** | Model **functional failure sets** and **independence claims** (functional / item development independence, rationale, evidence link). Apply the ARP4754B decomposition options (for example A = A + C, or B + B with independence) to the members of a claimed set. Make an unjustified claim visible in the safety check and the report. |
| G-02 | High | **No PSSA, SSA, FTA, FMEA / FMES or common cause analysis** (zonal, particular risks, common mode). **[run]** | A safety analysis module: fault trees built from the architecture and allocations, FMEA rows per item failure mode, and common cause records. The FHA failure conditions are the top events. |
| G-03 | High | **Probabilities are text.** Items carry `failureRate` and `mtbf`, but nothing rolls them up to a failure condition probability to compare with its target. **[review]** | Quantitative FTA evaluation (minimal cut sets, exposure time) against the FHA targets, with the result shown on the FHA row. |
| G-04 | Medium | **No traceability from failure conditions to safety requirements.** An FHA row cannot be linked to the safety requirements derived from it, and derived requirements are not sent back to the safety process (ARP4754B 5.3). **[review]** | Links from FHA row to safety requirement; a check that every Catastrophic or Hazardous row has a requirement; a "derived, pending safety review" state on derived requirements. |
| G-05 | Medium | **Outdated standard references.** The tool cites ARP4754A in 31 places and never ARP4754B or ARP4761A (both 2023). **[review]** | Update terminology and section references; keep ARP4754A as a selectable legacy baseline for older programmes. |

### 3.2 Requirements and validation

| ID | Severity | Finding | Recommendation |
|---|---|---|---|
| G-06 | Critical | **Verification credit survives requirement changes.** After a verified requirement's text was changed, its links became suspect, but verification still showed "passed, 100%". **[run]** | A changed requirement's verification becomes "re-verification required" until the verifying test case is re-run or the suspect link is dispositioned with a reason. Roll-ups exclude stale credit. |
| G-07 | High | **Requirement IDs are not unique across the project.** The same ID was accepted in two sets. **[run]** | Enforce project-wide uniqueness (with a migration report for existing duplicates). |
| G-08 | High | **Requirements cannot be referenced by their ID.** The API accepts only element ids and qualified names, and a requirement's qualified name is built from its summary text, so it changes when the summary is edited. "SYS-1" gave "not found". **[run]** | Resolve requirement IDs everywhere (API, MCP, imports, scenario files). Report ambiguous references as ambiguous, not "not found". |
| G-09 | Medium | **No requirement quality checks.** "The system should be fast and user friendly as appropriate" was accepted with no finding. **[run]** | Model Check rules following the INCOSE Guide to Writing Requirements: "shall", vague terms, missing units or tolerances, compound requirements, TBD/TBC. |
| G-10 | Medium | **DAL, derived and safety-related are not first-class requirement attributes.** They exist only through a stereotype on the library skeletons; `sysml_add_requirement` has no `dal`. **[run]** | Make them requirement fields, consistent with the ReqIF export. |
| G-11 | High | **No requirements validation (ARP4754B 5.4).** There is no validation status, method (review, analysis, simulation, similarity) or evidence separate from verification. **[review]** | A validation matrix per requirement with method, status, evidence and assumptions. Simulation results are one kind of validation evidence. |
| G-12 | Low | **Importing the requirement library into the blank template duplicates its sets** ("SystemRequirements2") without saying so. **[run]** | Detect existing library sets and offer to update or skip. |

### 3.3 Verification and simulation

| ID | Severity | Finding | Recommendation |
|---|---|---|---|
| G-13 | High | **Simulation results cannot become evidence.** A scenario's pass/fail cannot be attached to a test case or requirement. **[run]** | Link scenarios to test cases. A run records its result with model version, scenario hash and date on the test case, which drives verification status. |
| G-14 | High | **A test result is only a flag.** There is no procedure, environment, configuration under test, tester, date or evidence file. **[review]** | Verification records with those fields, pinned to a baseline (G-15). |
| G-15 | Medium | **Requirement constraints are not executable.** Requirements are text only, so a simulation cannot check them automatically. **[review]** | Plan step S4 in `docs/SIMULATION_PLAN.md`: constraint expressions on requirements, evaluated during runs. |

### 3.4 Configuration management and process assurance

| ID | Severity | Finding | Recommendation |
|---|---|---|---|
| G-16 | Critical | **No configuration management (ARP4754B 5.6).** There are no baselines, change requests, impact analysis records, review and approval states, electronic signatures or audit trail; history is undo plus a diff against a file. **[run]** | Change-set transactions and audit log (work packages T1 and U1 in `docs/ARCHITECTURE_REVIEW.md`), then named baselines, change requests, and approval workflows with roles. |
| G-17 | High | **Single user, no access control.** Any local web page can change the open model (see the architecture review). **[review]** | Work package H3 (security baseline), then user accounts and roles for team use. |
| G-18 | High | **No certification data support.** There is no compliance matrix against the ARP4754B objectives, no plan templates (certification plan, development plan, validation plan, verification plan, configuration management plan, process assurance plan), and no process assurance records. **[review]** | An objectives checklist with evidence links per objective, and document generation from the model. |
| G-19 | High | **No tool qualification data (DO-330).** Nothing supports claiming credit for the tool's own checks. **[review]** | Work package Q1 (qualification kit): tool requirements, trace to tests, coverage, known problems, configuration index. |

### 3.5 Architecture and interfaces

| ID | Severity | Finding | Recommendation |
|---|---|---|---|
| G-20 | Medium | **An untyped port counts as compatible with an ARINC 429 port.** The check said "compatible" between `A429Word` and a port without an interface. **[run]** | Warn when one end is untyped. |
| G-21 | Medium | **No bus loading or timing budgets.** There is no ARINC 429 label rate or bus load, ARINC 664 BAG or virtual-link bandwidth budget, end-to-end latency, or partition schedule. **[review]** | Budget analyses over the interface library fields; part of the analysis roll-ups planned in the conformance roadmap. |
| G-22 | Medium | **No ICD deliverable.** The interface dictionary exports as JSON, but there is no per-LRU interface control document (label tables, rates, ranges, units). **[review]** | ICD generation per equipment and per bus, as HTML/PDF and CSV. |

### 3.6 Usability and interoperability

| ID | Severity | Finding | Recommendation |
|---|---|---|---|
| G-23 | Low | **Unhelpful errors.** Allocating with the allocation set's name failed with "scenario 'L2P' not found"; component names relative to an architecture are not accepted. **[run]** | Accept the set name (meaning its default scenario) and names relative to the composition; list close matches in errors. |
| G-24 | Medium | **No live link to enterprise requirement tools.** ReqIF exchange works, but there is no synchronisation with DOORS Next, Polarion, Jama or Codebeamer (OSLC or REST). **[review]** | An OSLC Requirements Management consumer, after the Systems Modeling API (conformance Phase 5). |
| G-25 | Medium | **Simulation slows sharply with model size** (about 1,400 events/s at 100 instances, 140 at 1,000). **[run]** | Stage 1 of the simulation scaling plan (dependency-driven settling, compiled expressions). |

---

## 4. Recommended order

1. **Make verification status trustworthy:** G-06, G-07, G-08. Small changes;
   without them every status figure is questionable.
2. **Correct the safety logic:** G-01 (independence and decomposition), G-04,
   G-05.
3. **Configuration management foundation:** G-16 through change sets and the
   audit log (T1, U1), then baselines and approvals; G-14 builds on it.
4. **Safety analyses:** G-02 and G-03 (FTA with quantitative evaluation,
   FMEA, CCA).
5. **Validation and evidence:** G-11, G-13, G-15, G-09, G-10.
6. **Deliverables and certification data:** G-22, G-18, G-19.
7. **Budgets and scale:** G-21, G-25, then G-24 and the remaining items.

Steps 1 and 2 are a few days of work each and would remove the findings most
likely to undermine trust in the tool's outputs. Steps 3 to 6 are what turn
it from a design aid into a source of certification data.

## 5. Turning findings into tests

The assessment was scripted against the MCP tools, building the case from the
blank avionics template. The scripts were not committed: when a **[run]**
finding is fixed, its step should become a regression test in `tests/`, so a
closed gap stays closed.
