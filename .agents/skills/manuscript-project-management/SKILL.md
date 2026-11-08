---
name: manuscript-project-management
description: Maintain a long-lived scientific manuscript project and translate each user request into a scoped, versioned, incremental change request without forcing a full-paper workflow.
---

# Manuscript Project Management

Use this skill at the start of every interaction that belongs to an existing manuscript project, before invoking analysis, writing, review or journal-compliance work.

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

After an affected output has actually been recomputed or revised and checked against current inputs, use smaf-dependency mark-current with a reason and verifier. Never mark a node current just because the task is complete.

If a dependency edge was entered incorrectly or no longer applies, use smaf-dependency remove-edge; this appends a retirement event and retains the original edge record. Do not edit or delete graph records.

**Dependency coverage is explicit, not inferred.** The engine cannot discover scientific relationships from file names, manuscript text or model reasoning. Missing edges cause incomplete impact reporting. Antigravity and Worker A are responsible for establishing accurate links; OpenCode runs deterministic graph operations. No stale result may be silently presented as current.

## 7. Data registry and decision authority

Read docs/data_governance.md and use schemas/data_artifact.schema.json and schemas/data_decision.schema.json. Register incoming files with smaf-register-data, inspect state with smaf-data-status, and record human/approved-rule decisions with smaf-data-decide.

Distinguish:
- scientific source class (instrument raw, instrument export, author-processed, computational result, etc.);
- custody class (original as received or SMAF-generated);
- quality status;
- analysis eligibility;
- manuscript-use status.

Every user-supplied file is an immutable original_as_received artifact, even if the author says that it was processed before arrival. Never alter its bytes. Any transformation creates a new derived artifact with parent IDs, processing details, tool/software version, timestamp and hashes.

Never delete a bad, duplicate, outlier, failed or unused dataset. The agent may flag quality issues and exact hash duplicates. Excluding data from analysis or manuscript use requires an author decision or a pre-approved, documented study rule. Keep the reason and decision history.

Data registration does not automatically create dependency nodes. Link a source to an analysis only when that analysis actually uses it.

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

## 10. Reuse model-assisted asset interpretations

Before any vision or semantic model call, check the saved interpretation registry for the selected artifact and matching source hash, interpretation type, provider/model, prompt version and schema version. Reuse a valid match. Do not call a model again merely because a new manuscript session or Change Request has started.

After a successful interpretation, persist the structured result with smaf-interpretation record. The registry rejects an exact duplicate. It does not invoke models or intercept arbitrary host calls; this Skill and the manuscript-logic-design Skill must enforce lookup-before-call. Never store unpublished research files in the framework repository.

Use deterministic readers and Python for numeric extraction, data validation, statistical calculations and plotting. Use a vision-capable model only for selected images whose visual description is needed. Do not install local models or configure additional providers. OpenCode Go is the only permitted model pool unless the author explicitly authorizes another route.

## 11. Use template-driven manuscript output

For Worker A writing tasks, persist the requested document class and components in the Change Request as before. For GENERAL_BASELINE text manuscripts, Worker A returns one `*.manuscript.json` package conforming to `schemas/manuscript_content_package.schema.json`, labelled `manuscript_content`, not a manually formatted DOCX. The package uses `general_original_research_v1` and semantic slots. The runtime Bridge composes the DOCX against the registered project template and verifies it. Word formatting is owned by the template and Composer, not natural-language Skill instructions.

Read `docs/structured_manuscript_generation.md` for the package and CLI. Keep evidence IDs, artifact provenance, hashes, QC reports and workflow metadata in project records. Do not put them in academic prose. Existing Change Request scope and Blueprint Approval gates remain unchanged. The Bridge automatically composes the DOCX when Worker A returns the structured package as a `manuscript_content` output named `*.manuscript.json`.
name: manuscript-project-management
description: Maintain a long-lived scientific manuscript project and translate each user request into a scoped, versioned, incremental change request without forcing a full-paper workflow.
---

# Manuscript Project Management

Use this skill at the start of every interaction that belongs to an existing manuscript project, before invoking analysis, writing, review or journal-compliance work.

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

After an affected output has actually been recomputed or revised and checked against current inputs, use smaf-dependency mark-current with a reason and verifier. Never mark a node current just because the task is complete.

If a dependency edge was entered incorrectly or no longer applies, use smaf-dependency remove-edge; this appends a retirement event and retains the original edge record. Do not edit or delete graph records.

**Dependency coverage is explicit, not inferred.** The engine cannot discover scientific relationships from file names, manuscript text or model reasoning. Missing edges cause incomplete impact reporting. Antigravity and Worker A are responsible for establishing accurate links; OpenCode runs deterministic graph operations. No stale result may be silently presented as current.

## 7. Data registry and decision authority

Read docs/data_governance.md and use schemas/data_artifact.schema.json and schemas/data_decision.schema.json. Register incoming files with smaf-register-data, inspect state with smaf-data-status, and record human/approved-rule decisions with smaf-data-decide.

Distinguish:
- scientific source class (instrument raw, instrument export, author-processed, computational result, etc.);
- custody class (original as received or SMAF-generated);
- quality status;
- analysis eligibility;
- manuscript-use status.

Every user-supplied file is an immutable original_as_received artifact, even if the author says that it was processed before arrival. Never alter its bytes. Any transformation creates a new derived artifact with parent IDs, processing details, tool/software version, timestamp and hashes.

Never delete a bad, duplicate, outlier, failed or unused dataset. The agent may flag quality issues and exact hash duplicates. Excluding data from analysis or manuscript use requires an author decision or a pre-approved, documented study rule. Keep the reason and decision history.

Data registration does not automatically create dependency nodes. Link a source to an analysis only when that analysis actually uses it.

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

## 10. Reuse model-assisted asset interpretations

Before any vision or semantic model call, check the saved interpretation registry for the selected artifact and matching source hash, interpretation type, provider/model, prompt version and schema version. Reuse a valid match. Do not call a model again merely because a new manuscript session or Change Request has started.

After a successful interpretation, persist the structured result with smaf-interpretation record. The registry rejects an exact duplicate. It does not invoke models or intercept arbitrary host calls; this Skill and the manuscript-logic-design Skill must enforce lookup-before-call. Never store unpublished research files in the framework repository.

Use deterministic readers and Python for numeric extraction, data validation, statistical calculations and plotting. Use a vision-capable model only for selected images whose visual description is needed. Do not install local models or configure additional providers. OpenCode Go is the only permitted model pool unless the author explicitly authorizes another route.

## 11. Enforce the manuscript-content boundary for Word deliverables

For every Worker A task that can produce DOCX manuscript content, read docs/manuscript_content_contract.md and pin a machine-readable manuscript_output_contract to the Change Request. Declare the document class and exact requested components before dispatch. The default for an ordinary scoped writing request is manuscript_fragment; use figure_and_caption or table_and_caption for standalone figure/table documents.

The contract is strict: a full manuscript contains only academic-paper components appropriate to its article type and applicable journal rules; a partial manuscript contains only the requested academic components. Do not add explanatory prose, new sections, QC reports, provenance certificates, internal IDs/hashes/paths, file inventories, agent/model details or execution summaries to the manuscript DOCX. QC and provenance belong in separate project records. Worker A's DOCX content is checked again by the runtime bridge before integration.

To persist the contract through the CLI, use `smaf-change create` with `--document-class`, `--article-type`, one or more `--manuscript-component` arguments, and any `--exclude-manuscript-component` arguments. For example, a Figure 4 plus caption only task uses `--document-class figure_and_caption --article-type original_research --manuscript-component figure_and_caption`. The Change Request stores this contract and the bridge pins it in the Worker A handoff; do not rely on a free-text reminder alone.
