---
name: manuscript-project-management
description: Maintain a long-lived scientific manuscript project and translate each user request into a scoped, versioned, incremental change request without forcing a full-paper workflow.
---

# Manuscript Project Management

Use this skill at the start of every interaction that belongs to an existing manuscript project, before invoking analysis, writing, review or journal-compliance work.

## 1. Resume the project from durable state

Start with the project manifest/index and the user's current target. Retrieve only the durable state needed by that task. Do not run every registry/status command as a ritual.

- For a bounded figure/caption task: inspect the target figure references and the relevant open Change Request only. Do not run `smaf-change list`, `smaf-data-status`, or `smaf-dependency status` unless a concrete ambiguity or dependency question requires them.
- For a bounded section/claim revision: inspect the relevant Change Request, evidence/claim records and only the affected dependency status.
- For project-wide integration, restructuring or final review: inspect the broader project state required by that scope.

Use local commands rather than assuming chat memory is authoritative. A metadata snapshot is not a backup. Create a new snapshot only when the task actually changes project state that the snapshot is intended to capture; a standalone exported DOCX alone does not require a follow-up project snapshot.

If this is a new project, create its persistent workspace and initialise its registries. Do not require all research data, target journal, author metadata or manuscript sections to be available before the project can begin.

## 2. Interpret the user's request as a bounded task

Map the user's natural-language request to one or more modes in docs/iterative_project_workflow.md. Then read .agents/skills/manuscript-writing/SKILL.md as the canonical writing procedure. Create a Change Request record using smaf-change create and schemas/change_request.schema.json.

The request must preserve the user's original wording and identify:
- requested task type;
- target datasets/artifact IDs, analyses, claims, figures/tables or manuscript locations;
- base project snapshot and manuscript version;
- expected outputs and constraints;
- whether dependent outputs need recomputation;
- whether Worker B or Worker C was explicitly requested.
- the requested deliverable scope and `template_scope` (`figure_caption_only`, `selected_sections_only`, `full_manuscript`, `artifact_specific` or `task_minimum`).

Choose the narrowest template scope before loading source materials. A standalone one-figure DOCX uses `figure_caption_only`; a local passage/section uses `selected_sections_only`; `full_manuscript` is reserved for an explicitly full-manuscript request. Record it with `smaf-change create ... --template-scope <value>`. Do not load the full manuscript scaffold merely because the user supplied a file containing one.

When a scope can be safely inferred, proceed with the narrowest sufficient scope. Ask one concise question only when a missing detail prevents safe execution. Never convert a request to revise one paragraph into a full manuscript rewrite.

For a figure number with multiple candidate image files, resolve the source from the current user instruction and active manuscript context. Select one exact source path and record it in the task brief/handoff. Do not create parallel DOCX files for competing candidates. If two candidates remain scientifically plausible and the current context does not resolve them, stop and ask which one the author intends. For a selected in-project source image, pin it in the Change Request with `smaf-change create ... --source-asset <project-relative-image-path>`. The bridge verifies its hash and automatically includes it in the handoff input references. Never substitute a changed source file within the same request.

The command captures a metadata snapshot. Supply --manuscript-file for each relevant in-project file whose exact hash should be captured; do not imply that the snapshot is a full backup.

## 3. Use the canonical writing Skill and apply blueprint approval by task scope

After resuming the project and creating the Change Request, read `.agents/skills/manuscript-writing/SKILL.md` before any manuscript-writing, literature-research, review or DOCX task. This Skill owns the writing task modes, evidence and reference rules, author-figure boundary, quality checks and output contract.

A whole-manuscript blueprint is required only for:
- initial full manuscript development; or
- a substantial author-requested restructuring of the research story, central claims or figure allocation.

For those tasks:
1. Complete the necessary project intake and map supplied materials to a proposed role or explicitly `unassigned`.
2. Have Worker A prepare a planning-only proposal with research question/gap, provisional thesis, evidence-linked contributions, methods map, section sequence, figure/table allocation, uncertainties and open author questions. No manuscript prose is written in the planning stage.
3. Store the proposal as an immutable blueprint version and present it to the author.
4. Proceed with broad drafting/restructuring only after the author's explicit approval of the latest proposal.

A bounded task such as drafting the discussion for Figure 3, revising Figure 4, editing one section, adding a reference or adjusting an abstract does not require a new global blueprint. It uses the existing project argument where relevant and records a task-level plan. If a local edit reveals that the central research story must change, stop broad expansion and request a new author-approved blueprint.

The Change Request records `blueprint_policy`: `required` for full-scope/restructure tasks, `not_required` for bounded tasks. Legacy requests without the field retain the previous fail-closed bridge behaviour. The bridge pins and rechecks the approved blueprint only when the policy is `required`.
## 4. Default to incremental work

- Reuse unaffected, current artifacts.
- Do not repeat unchanged material reading, source verification or review. Search again when the requested claim/evidence is new, unverified, conflicting, freshness-sensitive or requires a novelty check. Figure generation is outside SMAF scope.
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
