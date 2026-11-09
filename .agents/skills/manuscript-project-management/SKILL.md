---
name: manuscript-project-management
description: Maintain a long-lived scientific manuscript project and translate each user request into a scoped, versioned, incremental change request without forcing a full-paper workflow.
---

# Manuscript Project Management

Use this skill at the start of every interaction that belongs to an existing manuscript project, before invoking analysis, writing, review or journal-compliance work.

## Fixed architecture and task routing
The Python Workflow Gateway enforces the route for all new protocol 1.2 handoffs. Use `smaf-workflow status` to inspect the current stage. Do not dispatch until the current actor/mode matches the requested target/lane. Read `architecture/gate_evaluator_registry.yaml` for the gate's evaluator contract. Every completed 1.2 handoff must include `--gate-evidence-file` matching `schemas/gate_evidence.schema.json`; its `gate_id` must match the packet and every evidence reference must point to a submitted output with the same SHA-256. Worker outcomes are limited to `EVIDENCE_RECORDED`, `NEEDS_AUTHOR`, `UNVERIFIABLE` or `FAIL`; only `EVIDENCE_RECORDED` advances the stage, and it is not a scientific-validity verdict. Machine `PASS` is reserved for registered Python/Bridge checks. The project workspace, Data Registry integrity, inventory-completeness and computational-provenance gates are independently checked from project files and registry records during Bridge collection; a Worker report cannot override those checks. The final `register_outputs_and_dependencies` control gate independently reconciles collected Worker changed/stale-node declarations against Change Request-bound run records and the actual dependency graph before appending the integration summary to the Change Request. Manual control/author stages also require structured evidence via `smaf-workflow complete-stage --evidence-file`. Record an author decision only after the author has actually made it. Legacy 1.0/1.1 handoffs and workflow snapshots retain their compatibility path. A blocked/failed stage must be resumed explicitly; do not launch a second handoff for an in-flight stage.


Before classifying or routing a request, read `docs/architecture_governance.md` and the canonical `architecture/task_workflow_registry.yaml`. These registries are designed and versioned by human maintainers and are authoritative.

- Select only an existing `task_type` and its registered `workflow_id`.
- Do not invent a task type, create a custom sequence, reassign a Worker, or omit a mandatory stage.
- Skip a conditional stage only when its registered condition is demonstrably false.
- `other` is a classification hold, not permission to dispatch an arbitrary Worker. Map it to a supported task type or block for author input.
- This Skill owns project state, Change Requests and dependency coordination. It does not own scientific logic design, journal policy authoring, deterministic execution or figure rendering.
- If a requested capability is absent from the registered route or current implementation, stop with an explicit unsupported/author-decision item. Do not invent a workaround.

## 1. Resume the project from durable state

Read the project manifest, latest metadata snapshot, current Change Request event history, data registry and relevant dependency status. Use local commands rather than assuming chat memory is authoritative:

- smaf-change list --project-root <project>
- smaf-change show --project-root <project> --request-id <CR-ID>
- smaf-dependency status --project-root <project>
- smaf-data-status --project-root <project>

Inspect only the requests, data artifacts, evidence, claims, manuscript sections and dependencies relevant to the user's current request.

If this is a new project, create its persistent workspace and initialise its registries. Do not require all research data, target journal, author metadata or manuscript sections to be available before the project can begin.

## 2. Interpret the user's request as a bounded task

Map the user's natural-language request to one or more modes in docs/iterative_project_workflow.md. Create a Change Request record using smaf-change create and schemas/change_request.schema.json.

The request must preserve the user's original wording and identify:
- requested task type;
- target datasets/artifact IDs, analyses, claims, figures/tables or manuscript locations;
- base project snapshot and manuscript version;
- expected outputs and constraints;
- whether dependent outputs need recomputation;
- whether Worker B or Worker C was explicitly requested.

When a scope can be safely inferred, proceed with the narrowest sufficient scope. Ask one concise question only when a missing detail prevents safe execution. Never convert a request to revise one paragraph into a full manuscript rewrite.

The command captures a metadata snapshot. Supply --manuscript-file for each relevant in-project file whose exact hash should be captured; do not imply that the snapshot is a full backup.

## 3. Create and approve the manuscript blueprint before writing

For the author-facing scientific argument and figure/panel allocation, follow the dedicated manuscript-logic-design Skill. It governs selected-asset scope, interpretation-cache reuse, readable blueprint presentation and iterative author revisions. The blueprint is the collaboration surface; do not make the author inspect JSON or source code to understand the proposal.

For a new manuscript, or when the author asks to change the scientific story or figure allocation, do not start prose drafting immediately.

1. Complete deterministic intake and content extraction using the scientific-data-ingestion Skill. Preserve every supplied file and register it.
2. Create a `manuscript_blueprint` Change Request. The planning task must map every registered artifact to a proposed role or explicitly to `unassigned`.
3. Have Worker A produce a planning-only proposal containing the research question/gap, candidate thesis, evidence-linked potential contributions, methods map, section outline, figure/table plan, open questions and limitations. It must not write manuscript paragraphs.
4. Record the proposal with `smaf-blueprint propose`. Show the proposal and its artifact/figure assignments to the author.
5. Record only the author's explicit decision with `smaf-blueprint approve` or `smaf-blueprint request-changes`. A revised proposal is a new immutable version.
6. Do not dispatch a Worker A writing task until the newest blueprint is approved. `smaf-bridge prepare` enforces this for `draft_section`, `revise_section`, `update_figure_table`, `update_claims` and `integrate_changes` tasks. The approved blueprint ID is pinned in the handoff.

A newer pending proposal suspends the prior approval. Narrow edits to an existing manuscript use the currently approved blueprint; changes to the core argument, claims or figure sequence require a revised and reapproved blueprint. If no parser or source evidence establishes an artifact's role, mark it unassigned and ask rather than guessing.

## 4. Default to incremental work

- Reuse unaffected, current artifacts.
- Do not repeat unchanged parsing, analysis, literature search, figure generation or review.
- Do not re-run the full workflow because a new file has arrived.
- Do not create a complete manuscript when the user asked for data analysis only.
- Do not invoke Worker B or C automatically for every task.
- Do not prepare a submission package or submit a manuscript unless explicitly requested.
- Do not treat task completion as project completion.

## 5. Manage versions and Change Request lifecycle

The immutable request record lives in tasks/change_requests/records/; status/result history lives in tasks/change_requests/events/. Create a task with smaf-change create, inspect it with show or list, and append lifecycle changes with smaf-change transition.

The default mode is incremental. The CLI rejects full_requested_scope unless --explicit-full-scope is present. Submission preparation is accepted only for the submission-preparation task type; external submission still requires explicit author approval.

Allowed lifecycle:
- pending -> in_progress, blocked or cancelled;
- in_progress -> blocked, completed, completed_with_open_items or cancelled;
- blocked -> in_progress or cancelled.

Terminal requests are not reopened. Start a new Change Request for follow-up work. Worker A is the only manuscript content writer. Create a new manuscript version or traceable patch for every modification and preserve old versions and unrelated content.

## 6. Maintain explicit dependencies and stale state

Register graph nodes with smaf-dependency add-node and directed upstream-to-downstream relationships with smaf-dependency add-edge. Typical node types are source_artifact, derived_artifact, analysis, evidence, claim, figure_table and manuscript_passage.

When an existing upstream input or result changes, run smaf-impact for that node. It appends STALE events only for its reachable descendants. Check the impact output and record stale IDs in the Change Request result.

After an affected output has actually been recomputed or revised and checked against current inputs, use `smaf-dependency mark-current` with a reason, verifier and `--request-id CR-...`. New nodes and edges created for a task must likewise use `--request-id CR-...`. Run `smaf-impact --change-request-id CR-...` so every resulting STALE event is bound to the same Change Request. Never mark a node current just because the task is complete.

If a dependency edge was entered incorrectly or no longer applies, use smaf-dependency remove-edge; this appends a retirement event and retains the original edge record. Do not edit or delete graph records.

**Dependency coverage is explicit, not inferred.** The engine cannot discover scientific relationships from file names, manuscript text or model reasoning. Missing edges cause incomplete impact reporting. Antigravity and Worker A are responsible for establishing accurate links; OpenCode runs deterministic graph operations. For a computational workflow, OpenCode must report all actually changed node IDs and the exact stale descendants in the collected Bridge result. The final Antigravity control gate verifies each changed node exists and is CURRENT, checks the required computation/artifact edges, validates the typed claim-evidence-figure/passage chain for affected manuscript nodes, re-hashes every registered ART file reached by that evidence chain, and requires all downstream dependants to be either changed or STALE. The required data-to-prose chain is registered ART -> analysis -> EVD -> claim -> figure/table -> passage; a claim may also link directly to a passage. Bibliography is a parallel explicit link: persistent REF -> cited Passage, with the content-package citation form and bibliography paragraph checked by the manuscript reconciliation Gate. CURRENT downstream nodes cannot depend on STALE upstream nodes. Read docs/project_state_and_dependencies.md for the exact edge types and trust boundary. The gate appends verified run IDs, artifact IDs and impact lists to the Change Request event history; it does not infer missing links or assess scientific truth. No stale result may be silently presented as current.

## 7. Data registry and decision authority

Read docs/data_governance.md and use schemas/data_artifact.schema.json and schemas/data_decision.schema.json. Register incoming files with smaf-register-data, inspect state with smaf-data-status, and record human/approved-rule decisions with smaf-data-decide.

Distinguish:
- scientific source class (instrument raw, instrument export, author-processed, computational result, etc.);
- custody class (original as received or SMAF-generated);
- quality status;
- analysis eligibility;
- manuscript-use status.

Every user-supplied file is an immutable original_as_received artifact, even if the author says that it was processed before arrival. Never alter its bytes. Any transformation creates a new derived artifact with parent IDs, processing details, tool/software version, timestamp and hashes. For every already-completed script-based computation, register the active `change_request_id`, script, command arguments, registered input artifact IDs, parameters, software versions and output paths with `smaf-computation register`; include the returned run-record JSON in the Bridge output manifest. This command records and verifies a completed run but does not execute the command. It copies generated files into immutable `data/derived/` storage and creates the input → run → output dependency edges. The machine gate verifies persisted metadata, file bytes and graph links, not execution authenticity or scientific correctness.

Never delete a bad, duplicate, outlier, failed or unused dataset. The agent may flag quality issues and exact hash duplicates. Excluding data from analysis or manuscript use requires an author decision or a pre-approved, documented study rule. Keep the reason and decision history.

Initial registration of researcher-supplied files does not automatically create dependency nodes. The computation-registration command creates source/run/output nodes and edges only for the artifact IDs explicitly listed as inputs and the outputs registered for that run.

## 8. Enforce the core academic baseline

Read docs/academic_baseline.md and templates/academic_baseline_checklist.yaml.

The baseline is independent of journal formatting. Enforce its universal requirements and determine which conditional requirements apply to the study. A missing author fact becomes NEEDS_AUTHOR_INPUT, not an invented statement.

For a narrow task, check affected rules plus inexpensive global consistency conditions. Run a full baseline audit at initial full-draft and final pre-submission milestones. A NOT_CHECKED item is never a pass.

## 9. Close each task with a state update

Append the task result, changed artifact IDs, output versions, dependency impact, stale descendants, unresolved questions and baseline-check results with smaf-change transition. Capture a follow-up metadata snapshot with smaf-change snapshot after task integration.

Report what changed and what was deliberately left untouched. Keep the project open unless the author explicitly closes or archives it.


## 10. Route work through the runtime bridge

Use docs/runtime_bridge.md and runtime/bridge_profile.example.json. Create one handoff packet with smaf-bridge prepare, then let the target read it with smaf-bridge inspect. The worker returns one immutable result with smaf-bridge complete; Antigravity validates it with smaf-bridge collect before integration.

Choose the least expensive safe lane:
- target opencode, default deterministic_local, for local file/data operations and existing deterministic tools;
- target opencode with execution_lane direct_agent only when bounded code reasoning/tool selection is needed;
- target worker_a, worker_b or worker_c for the corresponding model Worker through the existing Worker Manager.

Batch related files and operations. Default to file references (project-relative path, size, SHA-256), not inline data or chat history. Use a short brief, compact summary and output files for details. Do not create one handoff per file.

Do not use bridge-level polling or intermediate acknowledgements. The bridge does not launch processes or replace the Worker Manager. Actual token usage is optional and must never be estimated or fabricated.

- Before a model Worker starts, capture the active model inventory from opencode_go_inspect, create a no-start preview with smaf-worker-manager-plan preview, and show the author the exact project, task, Worker role, selected model, session strategy and handoff. Wait for explicit author approval before writing the immutable authorization receipt with smaf-worker-manager-plan authorize; this command still does not start a job. Immediately before the host start call, run smaf-worker-manager-plan verify and proceed only when start_ready=true for the same plan, model inventory and active handoff.
- The existing Worker Manager remains the only component that starts/waits for jobs. After wait_result, record actual Job/Session/model/timestamps/token counters with smaf-worker-manager-plan record-result **before** smaf-bridge collect, while the handoff is still active. Protocol 1.2 Worker A/B/C collection is mechanically blocked unless this receipt and its author-approval/plan/result hash chain verify; do not bypass the collector gate or fall back to direct result ingestion. Failed/cancelled jobs may have a receipt with null Bridge-result references if the Worker terminated before writing a result. Read docs/worker_manager_dispatch.md for the complete contract and examples.
---
- After recording and collecting, use `smaf-worker-manager-plan usage --project-root <project>` when reporting Worker consumption. The report counts only execution records whose event references and SHA-256-verified receipt bytes agree; it separates input/output from cache-read/cache-write and never estimates missing counters.

## 10. Reuse model-assisted asset interpretations

Before any vision or semantic model call, check the saved interpretation registry for the selected artifact and matching source hash, interpretation type, provider/model, prompt version and schema version. Reuse a valid match. Do not call a model again merely because a new manuscript session or Change Request has started.

After a successful interpretation, persist the structured result with smaf-interpretation record. The registry rejects an exact duplicate. It does not invoke models or intercept arbitrary host calls; this Skill and the manuscript-logic-design Skill must enforce lookup-before-call. Never store unpublished research files in the framework repository.

Use deterministic readers and Python for numeric extraction, data validation, statistical calculations and plotting. Use a vision-capable model only for selected images whose visual description is needed. Do not install local models or configure additional providers. OpenCode Go is the only permitted model pool unless the author explicitly authorizes another route.

## 11. Template-driven manuscript output

For Worker A writing tasks, persist the requested document class, article type and exact components in the Change Request. For supported GENERAL_BASELINE text manuscripts, Worker A returns one `*.manuscript.json` package conforming to `schemas/manuscript_content_package.schema.json`, labelled `manuscript_content`; it does not create the final DOCX.

The project template pair is `templates/manuscript_templates/general_original_research_v1.docx` plus its JSON slot registry. The DOCX is the source of Word formatting; the registry maps semantic slots to bookmarks and named styles in that DOCX. The Composer inserts text using template paragraph prototypes and does not apply a second global formatting pass. The Bridge checks the package against the Change Request, creates the DOCX and validates the generated output. Structural DOCX QC remains the normal composition gate. PDF rendering and page-image review are optional, risk-scheduled stages: trigger them for an explicit author request, substantial figure/table/layout changes, template or page-geometry changes, unresolved pagination defects, or an explicitly requested final-layout check. Record the applicable controlled trigger code(s) and a task-specific scheduling basis in the renderer invocation. Routine wording-only edits normally skip the stage with structured evidence matching the registered condition. See `docs/rendered_page_review.md`. When rendered-page preflight is completed, author-review evidence must include the structured `rendered_page_review` object from `schemas/gate_evidence.schema.json`, reference every report by exact path/hash, and record page-specific findings/dispositions. Blocker/major findings cannot be accepted; any `needs_revision` finding blocks approval and requires a new bounded revision cycle, structural QC and render. Rendering itself never means visual approval. Read `docs/structured_manuscript_generation.md` for the package and template lifecycle.

Keep evidence IDs, artifact provenance, hashes, QC reports and workflow metadata in project records, not academic prose. Existing Change Request scope, Blueprint Approval, Artifact Registry, dependency graph and Worker Manager remain unchanged. Figure-only/table-only DOCX tasks continue on their existing path until typed Composer handlers are designed.

## Persistent claim and evidence records
Before adding CLM or EVD dependency nodes, create the full JSON record using the canonical `schemas/claim_record.schema.json` or `schemas/evidence_record.schema.json` and register it with `smaf-manuscript-record`. Do not create graph-only claim/evidence nodes. The final dependency-reconciliation gate revalidates the record Schema, append-only event, record hash, and typed dependency graph. Follow `docs/manuscript_claim_evidence_registry.md`; never edit a registered record in place.


## Persistent Figure and Table records

Before integrating a Figure/Table dependency node, register its immutable record with `smaf-manuscript-record register-figure` using `schemas/figure_record.schema.json`. The record is not a substitute for the graph: its `source_artifact_ids` must exactly match the complete ART ancestry of the Figure node, and its `claim_ids` must match every and only active incoming `illustrates` edge. Bind the plotting script and all four publication exports plus QC JSON by project-relative path, SHA-256 and byte size. The QC report must bind the same source ART IDs/hashes and plotting-script hash. Corrections require a new Figure record ID; never overwrite a registered record. See `docs/manuscript_claim_evidence_registry.md`.

## Persistent Manuscript Passage records

For every argument-bearing paragraph, add a stable entry to the content package's required `passage_bindings` for Bridge writing handoffs: `passage_id` (`TXT-...`), component `slot`, zero-based `paragraph_index`, `claim_ids`, `figure_ids`, and optional `citation_ids` containing stable `REF-...` IDs only. Every such ID must resolve to a persistent Reference record in the package. Bind only paragraphs that make a scientific claim or cite a Figure/Table; each binding must point to at least one Claim or Figure/Table. The Composer embeds the stable bookmark in the corresponding paragraph.

For the normal Worker A Bridge workflow, the provenance sidecar's `paragraph_bindings` must match the content package's `passage_bindings` by slot/index/Claim IDs. The Bridge composes the DOCX, runs content/format/template QC, and automatically registers immutable Passage records and Change Request-owned `described_by` edges before accepting the handoff. Do not manually register the same Bridge output a second time. For a standalone DOCX composed outside Bridge, use `smaf-manuscript-record ... register-passages --content-package ... --docx ...`. The reconciliation gate verifies exact text, paragraph bookmark/location, content-package hash, final DOCX hash and exact incoming graph links; it also revalidates the parent Claim/Figure records. Never edit a registered package or DOCX in place; a revised manuscript requires new passage IDs. For every declared `citation_ids` value, Worker A must also supply one top-level Reference item with a unique citation key, exact in-text form(s), bibliography text and paragraph index in the `references` component. The Composer bookmarks bibliography paragraphs; Bridge registers immutable REF records and `cited_by` edges; the Gate verifies one-to-one correspondence and byte integrity. It does not authenticate DOI metadata or judge literature support. See `docs/structured_manuscript_generation.md` and `docs/manuscript_claim_evidence_registry.md`.