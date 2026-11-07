---
name: manuscript-project-management
description: Maintain a long-lived scientific manuscript project and translate each user request into a scoped, versioned, incremental change request without forcing a full-paper workflow.
---

# Manuscript Project Management

Use this skill at the start of every interaction that belongs to an existing manuscript project, before invoking analysis, writing, review or journal-compliance work.

## 1. Resume the project from durable state

Read the project manifest and current project-state record. Then inspect only the change requests, data artifacts, evidence, claims, manuscript sections and dependency records relevant to the user's current request. Do not rely on chat history as the authoritative project state.

If this is a new project, create its persistent workspace and initialise its registries. Do not require all research data, target journal, author metadata or manuscript sections to be available before the project can begin.

## 2. Interpret the user's request as a bounded task

Map the user's natural-language request to one or more modes in docs/iterative_project_workflow.md. Create a Change Request record using schemas/change_request.schema.json.

The request must preserve the user's original wording and identify:
- requested task type;
- target datasets/artifact IDs, analyses, claims, figures/tables or manuscript locations;
- base project snapshot and manuscript version;
- expected outputs;
- constraints and author decisions;
- whether dependent outputs need recomputation;
- whether Worker B or Worker C was explicitly requested.

When a scope can be safely inferred, proceed with the narrowest sufficient scope. Ask one concise question only when a missing detail prevents safe execution. Never convert a request to revise one paragraph into a full manuscript rewrite.

## 3. Default to incremental work

- Reuse unaffected, current artifacts.
- Do not repeat unchanged parsing, analysis, literature search, figure generation or review.
- Do not re-run the full workflow because a new file has arrived.
- Do not create a complete manuscript when the user asked for data analysis only.
- Do not invoke Worker B or C automatically for every task.
- Do not prepare a submission package or submit a manuscript unless explicitly requested.
- Do not treat task completion as project completion.

## 4. Manage project versions and dependencies

Maintain durable IDs for projects, snapshots, manuscript versions, change requests, source artifacts, analysis runs, evidence records, claims and figures/tables.

Record dependencies such as:
source artifact -> analysis run -> evidence record -> claim -> figure/table or manuscript passage.

When an input changes, mark only known descendants STALE. Do not silently present stale outputs as current. Do not automatically recompute a broad dependency tree outside the user's requested scope. Report the impact and ask/act according to the Change Request.

Worker A is the only manuscript content writer. Create a new version or traceable patch for every modification. Preserve prior snapshots and unrelated manuscript content.

## 5. Data registry and decision authority

Read docs/data_governance.md and use schemas/data_artifact.schema.json and schemas/data_decision.schema.json. Register incoming files with smaf-register-data, inspect state with smaf-data-status, and record human/approved-rule decisions with smaf-data-decide.

Distinguish:
- scientific source class (instrument raw, instrument export, author-processed, computational result, etc.);
- custody class (original as received or SMAF-generated);
- quality status;
- analysis eligibility;
- manuscript-use status.

Every user-supplied file is an immutable original_as_received artifact, even if the author says that it was processed before arrival. Never alter its bytes. Any transformation creates a new derived artifact with parent IDs, processing details and hashes.

Never delete a bad, duplicate, outlier, failed or unused dataset. The agent may flag quality issues and exact hash duplicates. Excluding data from analysis or manuscript use requires an author decision or a pre-approved, documented study rule. Keep the reason and decision history.

## 6. Enforce the core academic baseline

Read docs/academic_baseline.md and templates/academic_baseline_checklist.yaml.

The baseline is independent of journal formatting. Enforce its universal requirements and determine which conditional requirements apply to the study. A missing author fact becomes NEEDS_AUTHOR_INPUT, not an invented statement.

For a narrow task, check affected rules plus inexpensive global consistency conditions. Run a full baseline audit at initial full-draft and final pre-submission milestones. A NOT_CHECKED item is never a pass.

## 7. Close each task with a state update

Append the task result, changed artifact IDs, output versions, dependency impact, stale descendants, unresolved questions and baseline-check results to project state/change history.

Report what changed and what was deliberately left untouched. Keep the project open unless the author explicitly closes or archives it.
