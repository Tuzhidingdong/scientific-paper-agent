# SMAF Architecture

SMAF is a human-designed, workflow-controlled scientific manuscript framework. Its component responsibilities and task routes are fixed at design time; runtime Agents do not design their own operating model.

Read the canonical design and governance definition first:

- [Architecture Governance](architecture_governance.md)
- [Component Registry](../architecture/component_registry.yaml)
- [Task Workflow Registry](../architecture/task_workflow_registry.yaml)
- [Rule Authority Registry](../policies/rule_authority.yaml)

## Project-first, request-scoped model

A manuscript is a long-lived project, not a one-shot generation request. Each user interaction becomes a scoped Change Request. Execution is incremental by default. Task completion does not close the project, imply submission readiness or authorise submission.

## Five architectural layers

1. **Architecture definition (design time):** human-maintained component ownership, task routes, authority and approval gates.
2. **Workflow control:** Antigravity maps requests to registered task types and coordinates the fixed workflow; the existing Worker Manager starts/waits for model workers.
3. **Constrained decisions:** Worker A/B/C operate only within their role and task contracts.
4. **Contracts and policies:** JSON Schemas, source registries, journal profiles and project registries define allowed structures and rules.
5. **Deterministic execution:** OpenCode/Python performs file, data, numerical, rendering, composition and validation work.

## Roles

- **Antigravity:** scope and task classification, project state, workflow coordination, dependencies, integration and author gates. It cannot redefine routes or reassign responsibilities.
- **OpenCode/Python:** deterministic local data/file operations, supported parsing, numeric processing, schemas, rendering and graph operations. Direct-agent reasoning is reserved for bounded cases not reasonably handled by deterministic tools.
- **Worker A:** scientific analysis, literature synthesis, scientific interpretation and scoped manuscript-content writing; sole manuscript-content writer.
- **Worker B:** independent scientific review report only; no manuscript edits.
- **Worker C:** exact-journal non-scientific compliance report only; no scientific-content edits and no AI-use/disclosure assessment.
- **Existing Worker Manager:** the only Worker A/B/C scheduler.
- **Runtime Bridge:** immutable task/result transport and implemented contract/permission/hash gates; not a scheduler or scientific decision-maker.

## Durable project state

Project state includes the manifest, metadata snapshots, append-only data artifact registry and decisions, analyses, evidence, claim ledger, dependency graph, Change Requests, manuscript versions, review reports and compliance reports. Agents resume from project files, not assumed chat continuity.

## Implemented mechanisms and current limits

Implemented mechanisms include the source-data registry, Change Request/snapshot manager, dependency graph and STALE propagation, manuscript blueprint proposal/approval manager, Bridge handoff protocol, Worker output permissions, figure export/QC gate and template-driven manuscript DOCX Composer.

Still incomplete or external: full runtime enforcement of every stage in the workflow registry, host-level enforcement that all worker starts go through the Bridge, scientific dependency inference, automatic stale recomputation, a general Policy Resolver, structured PanelSpec/FigureSpec rendering/composition and complete figure geometry/manuscript-wide visual QC.

Do not infer that a capability is implemented solely because it appears in the architecture registry. Read the component/workflow status and the executable code/tests.
