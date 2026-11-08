# Project State and Dependency Operations

## Purpose

The local state layer turns project-management rules into persistent, inspectable files. It is separate from the worker scheduler and the immutable scientific data registry.

## Install

Run in the Python environment used by OpenCode:

    python -m pip install -e ".[dev,validation]"

The added commands are smaf-change, smaf-dependency and smaf-impact.

## 1. Change Request lifecycle

Create one scoped request for each user instruction:

    smaf-change create --project-root "E:\Research\Paper1" --request "Revise only Discussion paragraph 2 using claim CLM-014." --task-type revise_section --manuscript-version v0.3 --manuscript-file "manuscript\main.docx" --claim-id CLM-014 --location "Discussion / paragraph 2" --expect "Revised paragraph and updated claim-to-text trace" --constraint "Preserve every other section."

The command creates a metadata snapshot and an immutable request record. The manuscript-file argument is repeatable and must resolve inside the project directory. Only explicitly supplied manuscript files are hashed. The manifest hash is captured when a root project.yaml, project.yml or project_manifest.yaml exists. The snapshot also records registered data artifact IDs, a fingerprint of artifact/decision/event records in the data registry, and a fingerprint of dependency graph records.

Inspect current and prior requests:

    smaf-change list --project-root "E:\Research\Paper1"
    smaf-change show --project-root "E:\Research\Paper1" --request-id CR-...

Append status changes and result information:

    smaf-change transition --project-root "E:\Research\Paper1" --request-id CR-... --to in_progress --reason "The bounded task has been assigned to Worker A."

    smaf-change transition --project-root "E:\Research\Paper1" --request-id CR-... --to completed_with_open_items --reason "The requested revision is complete." --result-summary "Discussion paragraph 2 updated." --changed-id TXT-DISC-02 --open-item "Author to confirm the final wording."

Lifecycle transitions are constrained:
- pending -> in_progress, blocked or cancelled;
- in_progress -> blocked, completed, completed_with_open_items or cancelled;
- blocked -> in_progress or cancelled.

Terminal requests are not reopened; follow-up work receives a new request ID. Result events may record changed IDs, stale IDs, impact notes, outputs and author-open items. The request's original wording and base scope remain immutable.

Capture a follow-up metadata snapshot after integration:

    smaf-change snapshot --project-root "E:\Research\Paper1" --manuscript-version v0.4 --manuscript-file "manuscript\main.docx" --note "After CR-... integration"

## 2. Dependency graph

Create stable nodes for entities in the manuscript's evidence chain:

    smaf-dependency add-node --project-root "E:\Research\Paper1" --id ART-XRD-01 --type source_artifact
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id ANA-014 --type analysis
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id EVD-031 --type evidence
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id CLM-008 --type claim
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id FIG-004 --type figure_table
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id TXT-DISC-03 --type manuscript_passage
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id REF-SMITH-2020 --type bibliographic_reference

Register directed edges from upstream to downstream:

    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream ART-XRD-01 --downstream ANA-014 --type derived_from
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream ANA-014 --downstream EVD-031 --type supports
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream EVD-031 --downstream CLM-008 --type supports
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream ANA-014 --downstream FIG-004 --type derived_from
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream CLM-008 --downstream FIG-004 --type illustrates
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream FIG-004 --downstream TXT-DISC-03 --type described_by
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream REF-SMITH-2020 --downstream TXT-DISC-03 --type cited_by

An edge is a scientific dependency assertion, not just a file relationship. Register it only when the downstream object actually uses, derives from, supports, illustrates or describes the upstream object. The CLI requires both nodes to exist and rejects cycles. Repeated insertion of the same active edge is idempotent.

### Claim-evidence-figure provenance checks

At the final `register_outputs_and_dependencies` control gate, SMAF validates the declared provenance chain for claim, figure/table and manuscript-passage nodes affected by the current Change Request. The check is scoped to changed nodes and their active downstream impact; it does not reject unrelated legacy nodes elsewhere in the project.

The required relationship pattern follows the graph semantics above:

- An `EVD-...` evidence node must have an incoming `supports` edge from an `analysis` node or a registered artifact node. If an analysis node is used, its active `derived_from`/`depends_on` ancestry must reach a registered `ART-...` node.
- Each claim node must have an incoming `supports` edge from at least one evidence node.
- Each figure/table node must have an incoming `derived_from`/`depends_on` edge from a registered ART or analysis node (whose ancestry reaches registered ART files), as well as an incoming `illustrates` edge from at least one evidence-backed claim.
- Each manuscript-passage node must have an incoming `described_by` edge from a figure/table or a `described_by`/`supports` edge from a claim.
- Each bibliography Reference used by a passage must be a `bibliographic_reference` node with an outgoing `cited_by` edge to that passage. The set of incoming Reference links must equal the Passage record's `citation_ids`.

For every ART node reached through an evidence or figure/table source path, the evaluator reopens its record under `data/registry/artifacts/`, checks the record ID and safe project-relative file path, and recomputes the file size and SHA-256. A missing record, missing file, hash mismatch, missing typed edge or wrong upstream node type blocks reconciliation.

A node may be CURRENT only when the upstream semantic node it relies on is also CURRENT: CURRENT evidence cannot rely on a STALE analysis/artifact; CURRENT claims cannot rely on STALE evidence; CURRENT figures/tables cannot rely on STALE claims or STALE source artifacts/analyses; and CURRENT passages cannot rely on STALE claims/figures. Recompute and mark upstream evidence current before marking dependent claims, figures or passages current.

This is a deterministic structural/provenance check, not a scientific-validity judgment. It verifies the relationships that were explicitly registered; it does not infer missing relationships from manuscript prose, prove that a cited dataset actually supports the interpretation, or decide whether a claim is true. The author remains responsible for confirming the scientific meaning and completeness of the evidence map.

**Persistent record boundary:** claim/evidence payloads are stored separately from dependency-graph nodes by the append-only `ManuscriptRecordRegistry`. The `smaf-manuscript-record` command validates the canonical schemas before create-only persistence. During reconciliation, the gate reopens each affected record, checks its SHA-256 and unique registration event, verifies that the record and dependency-node registration share the same Change Request, and requires each claim's `supporting_evidence_ids` to match every and only its active incoming `supports` edges from evidence nodes. Linked evidence nodes are checked for their own persistent records even when they are upstream of the changed-node impact set. These are structural checks only; they do not establish scientific sufficiency or truth.

### Mark descendants STALE

When an existing upstream input/result is replaced or corrected, run:

    smaf-impact --project-root "E:\Research\Paper1" --changed-id ART-XRD-01 --reason "Author replaced the XRD input." --change-request-id CR-...

The command appends one stale event for each reachable downstream node, including a shortest path and triggering node ID. The changed root itself is not marked stale. An unrelated FTIR branch, for example, stays CURRENT if it has no dependency path from this XRD node.

Inspect current effective status:

    smaf-dependency status --project-root "E:\Research\Paper1"
    smaf-dependency status --project-root "E:\Research\Paper1" --id ANA-014

After re-running the analysis with current inputs and checking the resulting output, append a CURRENT event:

    smaf-dependency mark-current --project-root "E:\Research\Paper1" --id ANA-014 --reason "Analysis rerun against replacement XRD input." --verified-by "Worker A"

A status event does not itself recalculate or validate the scientific output; it records the verification decision made by the orchestrator/worker. Never mark a node CURRENT just because a task stopped.

### Correct a dependency edge

An incorrect or obsolete edge is retired, not deleted:

    smaf-dependency remove-edge --project-root "E:\Research\Paper1" --edge-id EDGE-... --reason "The analysis did not use this source."

The original edge JSON stays in graph history. A retirement event excludes it from future impact traversal. A corrected edge can then be added.

## 3. On-disk event model

| Path | Contents | Mutation policy |
|---|---|---|
| state/snapshots/SNAP-*.json | Metadata snapshot and known hashes | Create-only |
| tasks/change_requests/records/CR-*.json | Original request, scope, policy and base snapshot | Create-only |
| tasks/change_requests/events/EVT-*.json | Status/result transitions | Append-only |
| state/dependencies/nodes/<ID>.json | Typed graph node | Create-only |
| state/dependencies/edges/EDGE-*.json | Upstream/downstream relationship | Create-only |
| state/dependencies/events/EVT-*.json | Node status and edge retirement events | Append-only |

Effective status is reconstructed from the immutable base record plus ordered events. The graph and request logs are regular JSON files so researchers can inspect, version-control, back up or transfer them without a proprietary database.

## 4. Important implementation boundaries

1. **Snapshots are metadata anchors, not backups.** The utility does not copy the manuscript, data directory or all project files, and it does not provide automatic rollback. It hashes only the manifest and manuscript files explicitly supplied; data-artifact IDs and a dependency-log fingerprint are recorded as metadata.
2. **Dependency edges are explicit.** The engine does not discover use relationships by parsing analysis scripts, files or manuscript text. It cannot guarantee complete impact reporting when relationships have not been registered.
3. **No automatic recomputation.** STALE is a control signal for Antigravity/Worker A; SMAF does not rerun calculations, regenerate figures or rewrite manuscript passages.
4. **No second scheduler.** The CLI records project-level work state. The existing Worker Manager continues to start, monitor and collect worker sessions/jobs.
5. **Single project orchestrator.** The project orchestrator should serialize lifecycle and graph writes. Workers should not concurrently edit the same manuscript artifact or change the same task/graph state.
6. **Human control remains authoritative.** The graph never decides whether data should be excluded or whether a scientific claim is valid. It only records explicit relationships and propagates state.

These boundaries are deliberate. The utilities provide durable project memory and deterministic propagation without pretending to understand undocumented scientific dependencies.
