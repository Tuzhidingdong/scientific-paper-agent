# SMAF Architecture Governance

**Status:** design baseline v1.0  
**Authority:** the machine-readable registries in this document are the design-time source of truth.  
**Change control:** human-maintainer change only; runtime Agents may propose, but may not alter or reinterpret the architecture.

## 1. Governing principle

SMAF is a human-designed, workflow-controlled scientific automation framework. It is not a group of Agents that are expected to negotiate their own responsibilities.

> **People design the architecture and workflows in advance. Programs enforce every rule that can be expressed deterministically. Agents make only the scientific and semantic decisions explicitly delegated to them. Authors retain scientific and approval authority.**

The five framework principles are:

1. **Deterministic first:** deterministic tasks must use deterministic code; an LLM is not a convenience substitute.
2. **Constrained intelligence:** an Agent's autonomy is limited to the decision fields and options defined by its contract.
3. **Single source of truth:** each rule, route, component responsibility and machine setting has one canonical authority.
4. **Fail explicitly:** unresolved inputs, conflicts, unsupported operations and infeasible constraints stop the affected operation. No silent fallback.
5. **Human authority:** scientific claims, evidence exclusions, material changes to the paper's argument, exceptions and final approval remain with the author.

## 2. Five architectural layers

| Layer | Name | Fixed responsibility | Runtime Agent may redesign it? |
|---|---|---|---|
| 0 | Architecture definition | Define components, ownership, permissions, task types, routes, rules and approval gates | **No** |
| 1 | Workflow control | Classify a request into a registered task type; invoke its predefined workflow; maintain project state | No |
| 2 | Constrained decision | Perform only the semantic/scientific reasoning assigned to a Worker contract | No |
| 3 | Contracts and policies | Validate schemas, permissions, source applicability, rule precedence and effective settings | No |
| 4 | Deterministic execution | Perform hashing, parsing, numerical operations, rendering, composition, validation and delivery checks | No |

Layer 0 is a design-time human-maintained definition, not a runtime Agent or a Skill. Its canonical machine-readable files are:

- `architecture/component_registry.yaml` — component ownership, scope, permissions and prohibited responsibilities.
- `architecture/task_workflow_registry.yaml` — complete Change Request type inventory and fixed workflow mapping.
- `policies/rule_authority.yaml` — rule classes, authority, precedence, conflict and stop outcomes.

The associated JSON Schemas are under `schemas/`. CI tests check the registry schemas, route coverage against the Python task-type enum, component references and source-path existence.

## 3. Component ownership

The component registry is authoritative. The summary below is explanatory, not a second source of detailed rules.

| Component | Owns | Must not do |
|---|---|---|
| Human maintainers / Layer 0 | Define and version architecture, routes, policy authority and contracts | Delegate architecture design to runtime Agents |
| Antigravity | Scope the request, map it to an existing task type, coordinate the registered route and author gates | Invent new routes, reassign workers, skip mandatory stages |
| Project-management Skill and state engine | Resume project, Change Request, snapshots and dependency-impact coordination | Scientific interpretation or figure-style definition |
| OpenCode / Python | Deterministic intake, conversion, numerical work, rendering, composition, schema and QC | Invent scientific meaning or missing data |
| Worker A | Scientific interpretation, literature synthesis, argument design, manuscript content | Own deterministic operations, bypass composers, write during blueprint planning |
| Worker B | Independent scientific review report | Edit manuscript content or conduct journal compliance |
| Worker C | Current official non-scientific journal-compliance report | Judge scientific correctness, edit scientific content or decide AI disclosure |
| Existing Worker Manager | Start/wait execution for Worker A/B/C | Become a second SMAF project or policy manager |
| Runtime Bridge | Validate handoff/result contracts, permissions, hashes and implemented hard gates | Launch workers or replace Worker Manager |
| Schemas and policy registries | Define machine contracts and rule authority | Claim scientific correctness beyond their validation scope |

The file-level and component-level details are in `architecture/component_registry.yaml`.

## 4. Fixed task types and workflow routes

Every Change Request must use one of the registered task types in `architecture/task_workflow_registry.yaml`. Current task types are kept in parity with `TASK_TYPES` in `src/smaf/project/state.py` and `schemas/change_request.schema.json`.

The routing policy is fixed:

- Antigravity may interpret the user's intent to select an existing task type.
- It may not invent a new task type or construct a bespoke workflow at runtime.
- Each task type maps to one predefined workflow.
- Mandatory stages and author gates cannot be removed because the Agent believes they are unnecessary.
- Conditional stages may be skipped only when their registered condition is demonstrably false.
- `other` is a classification hold, not a wildcard permission to dispatch any Worker. It must be mapped to a supported type or blocked for author input.
- Worker B and Worker C remain opt-in unless a route explicitly states otherwise.
- The existing Worker Manager remains the only Worker A/B/C scheduler.

The registry records current implementation status. A workflow marked `partially_enforced`, `design_defined` or `transitional_legacy_route` is not represented as a fully enforced runtime state machine. This distinction is deliberate: architecture declarations do not prove that an execution adapter or host integration exists.

## 5. Decision authority and bounded Agent autonomy

| Decision class | Authority | Example |
|---|---|---|
| Static architecture and route | Human maintainers | Which Worker owns an operation; mandatory sequence |
| Deterministic execution | Python / registered tools | Hashing, field extraction, statistics, layout geometry |
| Scientific/semantic decision | Worker A within schema and evidence | Whether results support a claim; which supported chart type answers a question |
| Independent assessment | Worker B | Whether claims are proportionate to the evidence |
| Journal-rule audit | Worker C | Whether verified official requirements are met |
| Author-only decision | Human author | Data exclusion, scientific thesis, major logic change, approval and release |

Agent decision contracts must use declared schema fields and enumerated options wherever practical. Agent-authored arbitrary code, new parameters, new task types, layout coordinates or style values are not valid substitutes for a missing capability. An unsupported decision returns a stop state such as `UNSUPPORTED_OPERATION` or `NEEDS_AUTHOR_DECISION`; the framework may be extended only through a reviewed, versioned code change.

## 6. Rule authority and conflict resolution

Rules are classified in `policies/rule_authority.yaml`:

1. Core integrity constraints: non-overridable.
2. Verified mandatory external requirements: mandatory for the applicable journal/article type/submission stage.
3. Author-approved project decisions: project-scoped and versioned.
4. Framework defaults: used only where higher-authority constraints leave room.
5. Agent choices: accepted only from the registered decision space and only when all higher constraints are satisfied.

Precedence is not a licence to hide contradictions. The resolver must distinguish:

- A higher-authority range/value replacing a lower-priority default: `OVERRIDDEN_DEFAULT`, continue and record.
- Conflicting applicable official sources of equal specificity: `SOURCE_CONFLICT`, stop.
- Incompatible mandatory rules: `POLICY_CONFLICT`, stop.
- An empty intersection of numeric ranges or finite allowed choices: `UNSATISFIABLE_CONSTRAINTS`, stop and report the minimal conflict set.
- An unverified external source: `NEEDS_SOURCE_VERIFICATION`; do not claim compliance.
- A decision reserved to the author: `NEEDS_AUTHOR_DECISION`.
- A requested capability not present in the registered code: `UNSUPPORTED_OPERATION`.

For numerical constraints, compute the intersection of applicable ranges. For finite choices, compute the intersection of allowed sets. Apply defaults only inside the remaining feasible region. A user may request an explicitly non-compliant draft, but that never converts a mandatory journal failure into a compliance pass.

## 7. One effective policy snapshot

The implemented renderer/composer must not independently interpret rules. The Figure Policy Resolver creates one immutable `effective_figure_policy` snapshot containing:

- policy ID and registry versions;
- all applicable rule IDs and source-verification states;
- resolved values and remaining permitted ranges/options;
- resolution/conflict outcomes;
- hashes of the source configurations and project visual registry.

Renderer, Composer, QC and Bridge must all consume the same policy ID/hash. No downstream module may maintain its own competing copy of the same font, width, colour, spacing, DPI or other policy constants.

The figure-specific resolver and immutable snapshot are implemented. A general-purpose cross-domain Policy Engine is not yet implemented; other policy domains must not be described as covered by the figure resolver.

## 8. Figure-system application

The target figure route separates scientific decisions from deterministic production:

`Blueprint` → structured Agent decision → Schema validation → policy resolution → fixed Panel Renderer → Figure Composer → Panel/Figure/manuscript QC → author review.

Agent decisions are limited to scientific semantics, supported plot type, registered data fields, supported transformations, panel roles/order and an allowed layout template. Python owns axes, physical geometry, panel coordinates, gaps, labels, typography, colours, shared legends/colourbars, export and mechanical QC.

A manuscript-wide visual registry owns semantic series/entity mappings across all Figures. A journal profile supplies applicable external presentation constraints. The deterministic Figure Policy Resolver, immutable effective-policy snapshot, bounded Panel Renderer, fixed-grid Figure Composer and append-only project-wide semantic colour registry are now implemented as an initial structured route. Journal overrides are accepted only when bound to a completed Worker C handoff, a hash-verified compliance report, and an explicit passing figure-rule value for every override. Structured rendering produces a runner script, QC report, policy record and publication exports; Bridge and immutable Figure-record reconciliation verify that policy/source/export chain. The route remains transitional until the full Python 3.11–3.14 CI matrix passes and author visual review confirms the resulting figures. Do not mark the route complete before those gates pass.

## 9. Status and migration policy

This architecture increment establishes static, machine-readable definitions and CI consistency checks. It does not silently change existing runtime behavior or replace the Worker Manager, Blueprint manager, dependency graph or DOCX Composer.

The next implementation increments are:

1. Complete the end-to-end figure policy → renderer → QC → Bridge → immutable Figure-record audit, including strict application of resolved DPI and output-format constraints.
2. Run the full Python 3.11–3.14 test matrix and resolve any code failures; distinguish runner/infrastructure failures from test failures.
3. Add the planned Worker A figure-production Skill so scientific figure decisions are emitted as bounded FigureSpec objects.
4. Extend QC from file-level checks to manuscript-wide figure/table/caption placement and semantic consistency.
5. Add runtime workflow-stage tracking and gateway checks so mandatory route stages cannot be skipped.
6. Add a bounded decision-contract mechanism for remaining Agent outputs and migrate Skills/Worker roles to concise references to canonical contracts.

Each increment must preserve current compatibility or provide an explicit migration path and regression tests. The existing `workflows/manuscript_from_results.yaml` remains a detailed descriptive workflow; the canonical task routing authority is `architecture/task_workflow_registry.yaml`.
