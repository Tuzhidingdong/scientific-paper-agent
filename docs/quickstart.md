# SMAF quickstart

## 1. Start a long-lived manuscript project

Copy templates/project.yaml into a separate project workspace and fill the project ID/title. You do not need all data, a target journal or a complete manuscript before starting. Keep confidential research materials outside the SMAF framework repository.

Use the canonical project directories:
- data/original_received/ — exact copies of researcher-supplied files.
- data/derived/ — files created by SMAF.
- data/registry/artifacts/ — artifact metadata.
- data/registry/decisions/ — append-only quality/use/exclusion decisions.
- data/registry/events/ — intake and lifecycle events.
- tasks/change_requests/records/ — immutable Change Request records.
- tasks/change_requests/events/ — append-only task lifecycle events.
- state/snapshots/ — immutable project snapshot metadata.
- state/dependencies/nodes/, edges/ and events/ — dependency graph records and status events.

See docs/data_governance.md, docs/project_state_and_dependencies.md and docs/runtime_bridge.md before operating a project.

## 2. Create and manage a scoped Change Request

Install SMAF in the local Python environment:

    python -m pip install -e ".[dev,validation]"

Create a request. The manuscript-file argument is optional, repeatable and must point inside the project workspace. When supplied, the snapshot records its SHA-256; SMAF does not copy or modify it.

    smaf-change create --project-root "E:\Research\Paper1" --request "Revise only Discussion paragraph 2 using claim CLM-014." --task-type revise_section --manuscript-version v0.3 --manuscript-file "manuscript\main.docx" --claim-id CLM-014 --location "Discussion / paragraph 2" --expect "A revised paragraph and updated claim-to-text trace" --constraint "Preserve all other sections."

The command creates a metadata snapshot, then an immutable request record with default pending status.

Inspect requests and history:

    smaf-change list --project-root "E:\Research\Paper1"
    smaf-change show --project-root "E:\Research\Paper1" --request-id CR-...

Transition the request as work starts or finishes. Transitions are separate append-only events; the original request record is not rewritten.

    smaf-change transition --project-root "E:\Research\Paper1" --request-id CR-... --to in_progress --reason "Assigned to Worker A."
    smaf-change transition --project-root "E:\Research\Paper1" --request-id CR-... --to completed_with_open_items --reason "The requested revision is complete." --result-summary "Discussion paragraph 2 updated." --changed-id TXT-DISC-02 --open-item "Author to confirm the final wording."

The default mode is incremental. full_requested_scope is rejected unless --explicit-full-scope is supplied. Worker B and Worker C remain opt-in. Submission preparation is accepted only for a submission_preparation task and still does not submit anything externally.

## 3. Preserve and classify data

All user-supplied files are registered as original_as_received and must remain byte-identical. This does not mean every supplied file is instrument-raw; record its scientific source class separately.

SMAF must retain failed, suspect, duplicated and unused files. Quality status, analysis eligibility and manuscript-use status are independent fields. An exclusion needs a reason and author approval or a pre-approved study rule.

Register files from a folder or individual files:

    smaf-register-data --project-root "E:\Research\Paper1" --file "E:\Incoming\Batch1" --source-class instrument_raw --received-from instrument_system --instrument "Instrument name"

For a previously processed author file, use --source-class author_processed. The command copies each file into the immutable source store and records its hash. It does not decide whether the data are good or should be used in the manuscript.

One `--source-class` value applies to every file in that invocation. For a mixed folder containing raw data, processed tables, generated figures, notebooks and method documents, use `--source-class unknown`; the manuscript blueprint later proposes a separate role for each registered artifact. Do not label an entire mixed folder as `ml_output` or `instrument_raw` based only on its dominant contents.

Inspect current records:

    smaf-data-status --project-root "E:\Research\Paper1"

Record an author decision only after the author has decided:

    smaf-data-decide --project-root "E:\Research\Paper1" --artifact-id ART-... --decision-type manuscript_use --new-value not_used --reason "Outside the scope of this manuscript" --decided-by author --author-approval

The data registry and its decisions are append-only. Data registration does not automatically create dependency-graph nodes; connect only artifacts and outputs that genuinely depend on one another.

### 3.1 Build and approve the manuscript blueprint before drafting

For a new paper, run the deterministic inventory and supported extraction first. Then create a planning-only Change Request; Worker A must map materials and propose the paper structure without drafting manuscript paragraphs.

```powershell
smaf-inventory --root "E:\Research\Paper1" --output "E:\Research\Paper1\data\inventory\initial.jsonl"
smaf-change create --project-root "E:\Research\Paper1" --request "Map all supplied materials and propose the manuscript blueprint only; do not draft prose." --task-type manuscript_blueprint --expect "A complete artifact map, methods map, paper outline and figure plan."
```

Worker A's proposal JSON should be saved inside the project, for example `plans/blueprints/proposals/proposal_v1.json`. Start from `templates/manuscript_blueprint.example.json`, then populate the exact registered artifact IDs. Every registered artifact must appear exactly once in `artifact_assignments`; use `proposed_role: unassigned` when its role is unclear. The proposal should map methods to their source documents/code/configuration/data, and each figure and panel to its actual source artifacts. Candidate novelty must be labelled as needing literature verification when that check has not been completed.

Record and inspect the proposal:

```powershell
smaf-blueprint propose --project-root "E:\Research\Paper1" --file "plans\blueprints\proposals\proposal_v1.json"
smaf-blueprint status --project-root "E:\Research\Paper1"
smaf-blueprint show --project-root "E:\Research\Paper1" --blueprint-id MBP-...
```

After reviewing it, the author either approves it or requests changes:

```powershell
smaf-blueprint approve --project-root "E:\Research\Paper1" --blueprint-id MBP-... --decided-by author --author-approval --reason "I approve the research story and figure allocation."
# Or:
smaf-blueprint request-changes --project-root "E:\Research\Paper1" --blueprint-id MBP-... --decided-by author --author-approval --reason "Reorder the model comparison and external validation."
```

A revised blueprint is a new version. The newest version must be approved before Worker A writing tasks can be dispatched. The runtime bridge checks this at preparation and verifies that the same approved version is still current at collection. See docs/manuscript_blueprint.md. This guard applies to bridge-routed tasks; platform-specific host integration is still needed to guarantee that every local dispatch uses the bridge.

## 4. Maintain the dependency graph and propagate STALE

Register nodes with stable IDs and semantic types:

    smaf-dependency add-node --project-root "E:\Research\Paper1" --id ART-XRD-01 --type source_artifact
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id ANA-014 --type analysis
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id EVD-031 --type evidence
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id CLM-008 --type claim
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id FIG-004 --type figure_table
    smaf-dependency add-node --project-root "E:\Research\Paper1" --id TXT-DISC-03 --type manuscript_passage

Connect upstream to downstream:

    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream ART-XRD-01 --downstream ANA-014 --type derived_from
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream ANA-014 --downstream EVD-031 --type supports
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream EVD-031 --downstream CLM-008 --type supports
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream CLM-008 --downstream FIG-004 --type illustrates
    smaf-dependency add-edge --project-root "E:\Research\Paper1" --upstream FIG-004 --downstream TXT-DISC-03 --type described_by

When a source or upstream result changes, propagate STALE only to its known descendants:

    smaf-impact --project-root "E:\Research\Paper1" --changed-id ART-XRD-01 --reason "Author replaced the XRD input with a new registered version." --change-request-id CR-...

Inspect status:

    smaf-dependency status --project-root "E:\Research\Paper1"
    smaf-dependency status --project-root "E:\Research\Paper1" --id ANA-014

After an affected output has actually been recalculated/revised and checked against current inputs, append a CURRENT event:

    smaf-dependency mark-current --project-root "E:\Research\Paper1" --id ANA-014 --reason "Analysis rerun against the replacement XRD artifact." --verified-by "Worker A"

Do not mark a node current merely because a task ended. An incorrect dependency edge can be retired without deleting history:

    smaf-dependency remove-edge --project-root "E:\Research\Paper1" --edge-id EDGE-... --reason "This analysis did not use the claimed input."

The edge record remains in the audit history; the retirement event removes it from future impact propagation. Cycles and edges referencing unregistered nodes are rejected.

**Important boundary:** the impact engine follows only edges that have been registered. It does not infer scientific dependencies from filenames, parse manuscript text to build the graph or automatically connect new data-registry entries. Antigravity/Worker A must define scientifically valid links; OpenCode executes the deterministic graph operation. Missing links can cause under-reporting of impact.

## 5. Core academic baseline

Before a full draft or final handoff, apply docs/academic_baseline.md and templates/academic_baseline_checklist.yaml. This is independent of journal style.

It hard-enforces authentic and verifiable references, complete available bibliographic metadata, correct in-text citation/reference correspondence, truthful Methods, traceable results/figures, accurate statistics and units, transparent data exclusions and evidence-proportionate conclusions.

Worker C separately checks the selected journal's current formatting and submission rules.

## 6. Connect the agent runtime

- Make this repository root available to Antigravity and OpenCode.
- Ensure both runtimes can discover .agents/skills/.
- Read .agents/skills/manuscript-project-management/SKILL.md before every existing-project interaction.
- Antigravity creates and transitions Change Requests, identifies relevant dependency nodes and records task-level decisions.
- OpenCode runs the local deterministic CLI commands; it does not become a second scientific decision-maker.
- Map the role descriptions in agents/ to Antigravity/OpenCode agent configuration.
- Treat AGENTS.md as shared project-level operating guidance.
- Use the existing Worker Manager as the execution backend; do not duplicate its job/session database in SMAF.

The role Markdown files are portable instructions, not automatic platform configuration. The filesystem runtime bridge below provides the task/result contract; platform-specific process invocation remains configured by the local runtime.

## 7. Core utilities and data ingestion

Use a supported Python 3.11+ environment:

    python -m pip install -e ".[dev,validation]"
    smaf-inventory --help
    smaf-change --help
    smaf-dependency --help
    smaf-impact --help
    smaf-bridge --help
    python -m pytest -q

OpenReadout and other specialist readers are optional; they are not installed automatically. See docs/third_party_tools_audit.md and integrations/tool_registry.json.

## 8. Journal and submission work

Select a target journal and article type when ready. Worker C should be invoked explicitly for an official-source audit. It checks journal-dependent presentation/submission rules, not scientific validity.

Never submit without an explicit human instruction and final approval. Do not copy publisher PDFs into this repository unless storage/reuse is permitted.


## 9. Use the low-overhead Antigravity/OpenCode bridge

The bridge creates one compact task packet and one result packet. It does not copy large file contents, transfer chat history, launch processes or create another scheduler. See docs/runtime_bridge.md for the full contract.

Three lanes are available:
- deterministic_local: default for OpenCode; no model call and no Worker Manager.
- direct_agent: bounded OpenCode agent reasoning; model call but no Worker Manager.
- model_worker: Worker A/B/C through the existing Worker Manager.

Example deterministic handoff:

    smaf-bridge prepare --project-root "E:\Research\Paper1" --request-id CR-... --target opencode --objective "Batch inventory these results." --input-file "data\original_received\scan1.csv" --input-file "data\original_received\scan2.csv" --expect "One summary JSON."

OpenCode reads the compact contract:

    smaf-bridge inspect --project-root "E:\Research\Paper1" --handoff-id HND-...

After creating output files, OpenCode returns one result:

    smaf-bridge complete --project-root "E:\Research\Paper1" --handoff-id HND-... --status completed --summary "Two files inventoried." --output analysis=analysis\summary.json --files-processed 2

Antigravity verifies the result and its output hashes:

    smaf-bridge collect --project-root "E:\Research\Paper1" --handoff-id HND-...

Only use direct_agent when bounded reasoning is needed. Use model_worker for Worker A/B/C. Actual token counts are recorded only when the runtime exposes them; never put estimates into token-usage fields.
