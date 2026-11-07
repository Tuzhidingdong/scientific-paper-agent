# SMAF v0.6 architecture

## 1. Project-first, request-scoped design

A manuscript is a long-lived project, not a single generation request. The project stores durable state across sessions. Each user interaction becomes a scoped Change Request. The default is incremental work, and task completion does not close the project or imply submission readiness.

Antigravity reads the project state, interprets the user's request, defines scope and dependencies, and delegates only the necessary work. It must not turn a request to analyse one dataset or revise one paragraph into a full-paper workflow.

The local project-state utilities are implemented in smaf.project.state and smaf.project.dependencies. They use immutable JSON records and append-only lifecycle/status events. See docs/project_state_and_dependencies.md for the executable path and current boundaries.

## 2. Roles

### Antigravity — Chief Scientific Editor
Owns project state, request classification, task routing, version/snapshot management, dependency impact and human approval gates.

### OpenCode — Local data engineering
Performs deterministic copying, inventory, hashing, parsing, batch processing, plotting, file conversion and graph updates. Its direct_agent lane is reserved for bounded code reasoning or parser/tool-selection problems, not routine file operations. It returns structured results and references rather than large raw arrays. The existing Worker Manager remains the execution backend for Worker A/B/C. A project-filesystem handoff protocol passes compact contracts and result references directly between Antigravity and OpenCode; see docs/runtime_bridge.md.

### Worker A — Scientific Analyst & Writer
Owns continuity from data understanding and analysis through literature synthesis, interpretation, drafting and revision. It may work on one dataset, one result, one figure or one paragraph without generating a whole paper. It is the only role that edits manuscript content.

### Worker B — Critical Reviewer
Performs independent full-paper or delta review when requested or scheduled. It writes reports only and never edits the manuscript.

### Worker C — Journal Compliance Editor
Checks the selected journal's current official format and submission rules when requested. It does not assess scientific validity, modify content or ask about/infer/decide AI use or disclosure.

## 3. Durable project state

A project includes:
- project manifest and metadata snapshots;
- append-only data artifact registry, data decisions and intake events;
- derived analysis artifacts and processing provenance;
- evidence records, claim ledger and dependency graph;
- immutable Change Request records and append-only request lifecycle events;
- manuscript versions and selected manuscript-file hashes;
- review reports, baseline reports and journal-compliance reports.

Agents resume from project files, not assumed chat continuity.

## 4. Executable project state and Change Requests

smaf-change create captures a snapshot, then writes an immutable request record. The snapshot records the manifest hash (when present), registered artifact IDs, data-registry fingerprint, dependency-log fingerprint, base manuscript version and hashes only for manuscript files explicitly supplied to the command. It is a metadata anchor, not a complete project backup or automatic rollback point.

Request status changes are separate append-only events. The original Change Request is never rewritten. Allowed lifecycle transitions prevent accidental reopening of a terminal task. A completed request does not imply the project is complete.

## 5. Dependency graph and STALE propagation

The graph stores typed nodes (source/derived artifacts, analyses, evidence, claims, figures/tables, manuscript passages and reports) and directed upstream-to-downstream edges. Edges must reference registered nodes; cycles are rejected.

smaf-impact traverses active downstream edges and appends a STALE event to each reachable dependant. The changed root and unrelated nodes remain unchanged. A recomputed output can be marked CURRENT only through a new event with a reason and verifier. Incorrect edges are retired by tombstone events; historical edge records are retained.

The engine is deterministic and graph-based. It does not infer edges from content, filenames or scientific semantics. Impact coverage depends on the completeness and correctness of links established by the orchestrator and scientific workers. It does not automatically recompute stale analyses or rewrite affected manuscript passages.

## 6. Data custody and authority

Every user-supplied file is immutable as received by SMAF, regardless of whether it is instrument-raw or previously processed by the author. Scientific source class and custody class are separate.

Quality, analysis eligibility and manuscript use are separate. The agent can report objective file/quality observations and flag potential issues. It cannot silently delete or exclude data. Exclusion requires an author decision or a pre-approved documented study rule, with the source file and reason retained.

Every SMAF-derived artifact records parent IDs, method, parameters, tool/software version, timestamp and content hash.

## 7. Manuscript blueprint and writing gate

A new manuscript follows an explicit planning stage between intake and prose drafting. OpenCode first performs deterministic inventory, hashing and supported content extraction. Worker A then maps every registered artifact to a proposed role (or explicitly `unassigned`), links methods to source descriptions/code/configurations/data, and proposes the research story, candidate contributions, section outline and figure/table plan. The proposal must mark uncertainty and literature checks; it is not manuscript text and does not approve data exclusions.

`smaf-blueprint` stores each proposal as an immutable version and records author approval or requested changes in append-only events. Only an explicit author decision can approve. A newer pending proposal suspends the older approval.

The runtime bridge rejects Worker A writing-task dispatch unless the newest blueprint is approved. It pins the approved blueprint ID/version in the handoff and checks that the same plan remains current when collecting the result. This guard applies to bridge-routed tasks; platform-specific host integration is still required to ensure all local writing dispatches use the bridge.

See docs/manuscript_blueprint.md for required mappings, machine-learning-specific checks and CLI examples.

## 8. Academic baseline and journal-specific rules

SMAF has a framework-wide core academic baseline in docs/academic_baseline.md. It covers research integrity, authentic and complete references, citation/bibliography correspondence, truthful and reproducible Methods, data provenance, statistical reporting where applicable, transparent data exclusions, traceable figures/tables, consistent units and evidence-proportionate conclusions.

Conditional rules apply only when the study design triggers them. Worker C separately applies journal-dependent presentation and submission requirements. Journal style cannot waive the core academic baseline.

## 9. File ownership and execution path

- Researcher: source files and author decisions.
- Antigravity: Change Request, snapshot, scope, graph semantics, task integration and approval gates.
- OpenCode/Python: deterministic data operations, file operations, graph events, schema checks and reports.
- Worker A: analysis outputs and manuscript content.
- Worker B: independent scientific review reports.
- Worker C: journal profiles and compliance reports.

No two workers modify the same artifact concurrently. The existing Worker Manager is the only job/session backend; SMAF does not create another worker scheduler or job database.

## 10. Current implementation boundaries

Implemented locally: append-only source-data registry; Change Request/snapshot manager; dependency nodes, edges, cycle prevention, edge retirement and STALE/CURRENT event history; manuscript blueprint proposal/version/approval manager; fail-closed blueprint checks for Worker A writing handoffs; existing schemas, Skills and CI tests.

Still not automated: scientific inference of dependency edges; automatic node creation from data registration; manuscript snapshot copying/rollback; automatic recomputation or text/figure reconciliation; platform-specific process invocation and host-agent configuration; comprehensive DOI/reference-resolution audit. The filesystem handoff protocol exists, but it does not launch processes or configure private runtime hooks.


## 11. Runtime bridge and communication-cost policy

The runtime bridge in smaf.runtime.bridge implements immutable task and result packets under tasks/handoffs/. It is a transport contract, not a scheduler or process launcher.

It supports three lanes:
- deterministic_local: OpenCode/Python without a model call or Worker Manager.
- direct_agent: a bounded OpenCode model-assisted task without a Worker Manager job.
- model_worker: Worker A/B/C through the existing Worker Manager.

A handoff carries one bounded objective, a short brief, task scope, IDs, and file path/size/SHA-256 references. It does not carry chat history or inline file contents. Related files are batched in one request. The worker returns one compact summary, verified output references and optional actual token-use metadata. There are no bridge-level heartbeats, acknowledgement rounds or polling loops.

The bridge validates request/worker correlation, execution lane, output-file containment and hashes, and role-based output types. Worker A alone may return manuscript content; Worker B/C are report-only; OpenCode cannot return manuscript content. The existing Worker Manager remains the only Worker A/B/C scheduler.

The exact limits, PowerShell commands and integration boundaries are documented in docs/runtime_bridge.md. The bridge does not launch OpenCode/Worker Manager processes or pretend that unconfigured platform hooks are installed.
