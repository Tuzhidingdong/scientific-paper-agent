# Iterative Manuscript Project Workflow

## 1. A manuscript is a long-lived project, not a one-shot generation task

SMAF maintains a durable project workspace across many independent user requests and sessions. The project remains open until the human author closes or archives it. Finishing one request does not mean the manuscript is complete, reviewed, ready to submit, or submitted.

The project state is stored in files, not in an agent's chat memory. A new session must be able to resume from the project manifest, current manuscript snapshot, artifact registry, evidence/claim ledgers, change-request log, and dependency state.

## 2. Every user request becomes a scoped Change Request

A Change Request captures:
- the user's request in their own words;
- the kind of work requested;
- exactly which datasets, analyses, claims, figures, tables, sections, or files are in scope;
- the base project/manuscript version it starts from;
- expected outputs and constraints;
- whether dependent work should be updated;
- the resulting files, decisions, and changed dependency states.

A request may be as small as checking one dataset, calculating one value, drafting one paragraph, replacing two inputs, revising a figure caption, or responding to one reviewer comment. It may also explicitly request a full-project draft or review.

Do not infer a full-paper task from a narrow request. Do not start Worker B, Worker C, a full literature review, a full manuscript rewrite, or submission preparation unless requested or explicitly required by the scoped dependency impact and agreed with the author.

## 3. Supported work modes

The user's natural-language requests should be mapped to one or more of these modes:

| Mode | Typical task | Default scope |
|---|---|---|
| PROJECT_INITIALIZATION | Create the paper workspace and project records | Project setup only |
| REGISTER_NEW_MATERIAL | Register newly supplied files | New files only |
| DATA_TRIAGE | Inspect quality, duplicates, relevance and provenance | Selected artifacts or new arrivals |
| DATA_ANALYSIS | Analyse one or more named datasets | Requested datasets and outputs |
| DATA_COMPARISON | Compare datasets, conditions, batches or versions | Requested comparison |
| DRAFT_SECTION | Draft a named section or paragraph | Requested manuscript location |
| REVISE_SECTION | Rewrite or refine named text | Requested text only |
| REPLACE_EVIDENCE | Replace a dataset, analysis, figure or evidence source | Target and its dependants |
| UPDATE_FIGURE_TABLE | Update specified figure/table/caption | Requested assets and dependent references |
| UPDATE_CLAIMS | Reassess named claims or claim groups | Requested claims and their dependants |
| INTEGRATE_CHANGES | Reconcile accumulated project changes | Explicitly named integration scope |
| SCIENTIFIC_REVIEW | Independent scientific review | Full paper or explicitly scoped delta |
| JOURNAL_COMPLIANCE | Worker C audit | Selected journal, article type and package |
| SUBMISSION_PREPARATION | Prepare files and metadata for author approval | Only when explicitly requested |
| FULL_PROJECT_REVIEW | Broad audit of the current project | Whole project |

A request can combine modes, for example register new XRD data, compare it with an earlier scan, replace Figure 4, and revise two named paragraphs. Each subtask retains its own inputs and outputs.

## 4. Incremental execution is the default

The default execution policy is INCREMENTAL:
1. Read the current project state and the relevant prior artifacts.
2. Identify the smallest sufficient task boundary.
3. Reuse unaffected valid outputs.
4. Execute only the requested work.
5. Recompute or mark stale only downstream artifacts that depend on changed inputs.
6. Preserve unrelated manuscript sections, figures, and decisions.
7. Record the result and updated project state.

Use RECOMPUTE_DEPENDENTS when a changed input affects downstream analyses, figures, claims or text. Use FULL_REQUESTED_SCOPE only when the user explicitly requests a full-project operation.

A new file does not automatically invalidate the entire manuscript. It affects only work that actually depends on it, unless the author asks for a full reassessment.

## 5. Dependency and staleness management

SMAF must maintain explicit links between:
- source artifacts;
- derived datasets and analysis runs;
- evidence records;
- claims;
- figures/tables;
- manuscript passages;
- review findings;
- journal-compliance checks.

When an upstream artifact changes, do not silently preserve old results as if they were current. Mark affected descendants STALE and explain why. Unrelated artifacts remain CURRENT.

A stale artifact is not automatically deleted or overwritten. Worker A decides, within the author's request, whether to recompute, replace, retain with a limitation, or ask the author.

Example:
ART-XRD-02 -> ANA-014 -> EVD-031 -> CLM-008 -> Figure 4 -> Results paragraph 3.
Replacing ART-XRD-02 makes those descendants stale; it does not invalidate unrelated FTIR results or the Introduction.

## 6. Versioning and safe manuscript edits

- Every task records the project snapshot and manuscript version it used.
- Every revision creates a new version or a traceable patch; never silently replace the only copy of a prior draft.
- Worker A is the only role that edits manuscript content.
- A local paragraph revision must preserve unrelated text and verify transitions around the changed passage.
- A data replacement must preserve the old artifact and record superseded_by or the relevant relationship.
- Review and compliance results refer to exact artifact/version hashes. A PASS on an older file does not transfer automatically to a modified file.
- Use change logs and snapshot records to support rollback.

## 7. Completion is task-specific, not paper-specific

At the end of a request report:
- what was changed;
- what was left untouched;
- which outputs are current;
- which dependants became stale;
- what assumptions or author decisions remain;
- whether any hard academic baseline checks were affected.

Do not state that the paper is complete or ready to submit unless a full-project review and the requested journal-specific checks support that status. Never submit without explicit human instruction and final approval.

## 8. Orchestration and model-cost discipline

- Antigravity classifies the request and owns project state.
- OpenCode handles deterministic inventory, copying, hashing, parsing, batch processing, transformations and tests.
- Worker A handles scientific reasoning and writing continuously within the requested scope.
- Worker B is invoked for requested or scheduled independent scientific review; it never rewrites.
- Worker C is invoked only when a journal/compliance task is requested or explicitly included in a project milestone; its AI-use/disclosure exclusion remains unchanged.
- Pass artifact IDs, file paths, concise summaries and exact task contracts rather than large arrays or entire chat histories.
- Do not open new model sessions for deterministic per-file operations.
