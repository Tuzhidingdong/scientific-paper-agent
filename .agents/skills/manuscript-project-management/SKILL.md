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

Before delivering or archiving a manuscript version, verify that the `smaf-editorial-audit` JSON report for that exact version is PASS. A missing report, a report produced for a different manuscript version, or any failing gate blocks sign-off and must be recorded as an open item.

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

## 11. Version and gate the bibliography

Treat the reference registry, rendered bibliography and verifier report as versioned manuscript dependencies.

- Before literature-backed drafting, require selection through smaf-ref-select and lock the selected DOI metadata with smaf-ref-render.
- Preserve the canonical registry JSON and its source hashes alongside the relevant manuscript version. Re-render if any DOI or bibliography metadata changes.
- Before review/compliance sign-off or submission packaging, run smaf-ref-verify against the exact bibliography version. Require summary.failed == 0 and summary.retracted == 0.
- Missing/stale reports or non-zero failures are MANDATORY FAIL. A bibliography change invalidates the previous report and requires a fresh audit.

Do not let the language model manufacture, complete from memory or manually reformat bibliographic metadata.


## Mandatory Wave 2 editorial zero-leak and citation gates

Run smaf-editorial-audit on the exact manuscript version before sign-off.
Default English mode requires zero CJK characters, rejects raw decimals with
more than six places (except explicitly annotated Ha/Hartree energies), empty
or case-insensitive duplicate headings, and pipeline/editorial residue. The
DOCX fallback scans body text, tables, headers and footers for raw underscores,
carets, standalone um/xi, and ASCII (A) residue.

For Supporting Information, use --si-mode: first citation appearances must be
S1…SK; any main-text citation must have a separate-numbering explanation under
## References. Use --check-methods-citations to require citations in Methods
and beside each detected methodology keyword. A configured deprecated
registry scans the main text, SI, tables and provenance/traceability artifacts;
any retired value/module hit is a mandatory FAIL. Exemptions must be exact and
narrowly scoped; methods_allow applies only inside Methods sections.


## Wave 6 — mandatory delivery and governance hard gates

Declare exactly one project governance mode:
- `full_governance` requires the latest author-approved blueprint record in `plans/blueprints/records/`, its append-only approval event in `plans/blueprints/events/`, and at least one persistent Change Request record in `tasks/change_requests/records/`.
- `streamlined` must be explicitly recorded as `"governance_mode": "streamlined"` in the delivery receipt. It relaxes only project-governance records; all publication, bibliography, editorial, DOCX placement, completeness and contract gates remain mandatory.

Never replace `smaf-ref-select`, `smaf-ref-render` or `smaf-ref-verify` with a self-written Crossref/OpenAlex script or hand-authored reference JSON. The delivery verifier receipt must contain the standard structured `status`, `format`, `items[].canonical_fix`, and zero-failure/zero-retraction summary.

Never use bare `doc.add_picture()` to append or cluster figures at the end. Use `smaf-manuscript-insert-figure` to place each figure after its first in-text citation with an adjacent caption.

A whole-manuscript handoff is complete only when `smaf-delivery-gate` exits with code `0` and its JSON receipt is archived against the exact Markdown and DOCX SHA-256 values. Otherwise, do not claim completion or submission readiness.

## Wave 8B — canonical Pandoc DOCX publication build

All Word manuscript and Supporting Information deliverables MUST be compiled through
`smaf-docx-build`. The canonical path is Markdown with YAML front matter, canonical
CSL-JSON emitted by `smaf-ref-render --style csl-json`, Pandoc `--citeproc`, and the
standard three-line-table / pure-black OOXML post-processing performed by SMAF.

Before compilation, `smaf-docx-build` automatically normalizes duplicate title headings, adjacent citations, and the bibliography anchor.

Example:
```bash
smaf-ref-render --registry references.json --style csl-json --output references.csl.json
smaf-docx-build manuscript.md manuscript.docx --bibliography references.csl.json --journal nature
smaf-docx-build supporting-information.md supporting-information.docx --bibliography references.csl.json --journal nature
```

Use `--csl <path>` only for a user-selected official CSL style; otherwise select the
built-in `nature`, `angew`, or `jacs` style. Keep the manuscript and bibliography
as editable source artifacts and archive the build/audit report with the output.

**Prohibited:** never write an ad-hoc `python-docx` script to assemble manuscript or
SI body text from scratch; never hand-compose, reformat, or patch bibliography entries;
never draw grid tables or hand-edit rendered DOCX XML to bypass a gate. Delegate
Markdown parsing, equation-to-OMML conversion, citation processing and DOCX generation
to Pandoc / citeproc / CSL. Fix source Markdown or build configuration, rebuild, then
rerun the editorial audit.
