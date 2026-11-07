# SMAF v0.3 architecture

## 1. Project-first, request-scoped design

A manuscript is a long-lived project, not a single generation request. The project stores durable state across sessions. Each user interaction becomes a scoped Change Request. The default is incremental work, and task completion does not close the project or imply submission readiness.

Antigravity reads the project state, interprets the user's request, defines scope and dependencies, and delegates only the necessary work. It must not turn a request to analyse one dataset or revise one paragraph into a full-paper workflow.

## 2. Roles

### Antigravity — Chief Scientific Editor
Owns project state, request classification, task routing, version/snapshot management, dependency impact and human approval gates.

### OpenCode — Local data engineering
Performs deterministic copying, inventory, hashing, parsing, batch processing, plotting, file conversion and bounded code tasks. It returns structured results and reports rather than large raw arrays. The existing Worker Manager remains the execution backend.

### Worker A — Scientific Analyst & Writer
Owns continuity from data understanding and analysis through literature synthesis, interpretation, drafting and revision. It may work on one dataset, one result, one figure or one paragraph without generating a whole paper. It is the only role that edits manuscript content.

### Worker B — Critical Reviewer
Performs independent full-paper or delta review when requested or scheduled. It writes reports only and never edits the manuscript.

### Worker C — Journal Compliance Editor
Checks the selected journal's current official format and submission rules when requested. It does not assess scientific validity, modify content or ask about/infer/decide AI use or disclosure.

## 3. Durable project state

A project includes:
- project manifest and snapshots;
- append-only data artifact registry, data decisions and intake events;
- derived analysis artifacts and processing provenance;
- evidence records, claim ledger and dependency graph;
- manuscript versions and scoped Change Requests;
- review reports, baseline reports and journal-compliance reports.

Agents resume from project files, not assumed chat continuity.

## 4. Data custody and authority

Every user-supplied file is immutable as received by SMAF, regardless of whether it is instrument-raw or previously processed by the author. Scientific source class and custody class are separate.

Quality, analysis eligibility and manuscript use are separate. The agent can report objective file/quality observations and flag potential issues. It cannot silently delete or exclude data. Exclusion requires an author decision or a pre-approved documented study rule, with the source file and reason retained.

Every SMAF-derived artifact records parent IDs, method, parameters, tool/software version, timestamp and content hash.

## 5. Incremental dependencies and versioning

The project graph links source artifacts to analyses, evidence, claims, figures/tables and manuscript passages. Changes mark affected descendants stale; unrelated outputs remain current. Stale outputs are never silently treated as current.

Every task has a base project snapshot and manuscript version. Every manuscript change creates a traceable patch or new version. Unrequested sections are preserved.

## 6. Academic baseline and journal-specific rules

SMAF has a framework-wide core academic baseline in docs/academic_baseline.md. It covers research integrity, authentic and complete references, citation/bibliography correspondence, truthful and reproducible Methods, data provenance, statistical reporting where applicable, transparent data exclusions, traceable figures/tables, consistent units and evidence-proportionate conclusions.

Conditional rules apply only when the study design triggers them. Worker C separately applies journal-dependent presentation and submission requirements. Journal style cannot waive the core academic baseline.

## 7. File ownership

- Researcher: source files and author decisions.
- OpenCode/deterministic tools: derived data processing and mechanical reports, never source mutation.
- Worker A: analysis outputs and manuscript content.
- Worker B: independent scientific review reports.
- Worker C: journal profiles and compliance reports.
- Antigravity: project state, Change Requests, snapshots, task integration and final approval gates.

No two workers modify the same artifact concurrently.
