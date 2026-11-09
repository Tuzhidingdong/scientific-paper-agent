# Antigravity ↔ OpenCode Runtime Bridge

## 1. Design objective

The bridge reduces communication overhead without removing information needed to execute and verify work. It is a project-filesystem task/result protocol, not a message bus, agent scheduler or replacement for the existing Worker Manager.

Both runtimes operate on the same project workspace. Antigravity writes one immutable task contract; OpenCode or a model Worker reads it and writes one immutable result. The result contains a compact summary and references to output files, not copies of large data.

## 2. Three execution lanes

Choose the least expensive lane that can safely complete the task:

| Lane | Target | Model call | Worker Manager | Use |
|---|---|---:|---:|---|
| deterministic_local | opencode | No | No | Hashing, copying, inventory, parsers already implemented, batch conversion, plotting scripts, schema checks, graph updates |
| direct_agent | opencode | Yes | No | A bounded code-reasoning or tool-selection task where OpenCode's agent capability is useful |
| model_worker | worker_a / worker_b / worker_c | Yes | Yes | Scientific reasoning/writing, independent review or journal compliance |

For every task, route deterministic subtasks first. Use the direct OpenCode agent lane only when local deterministic tools cannot reasonably complete the task. Use Worker A when scientific interpretation or manuscript-content edits are required. Worker B/C remain opt-in.

The direct OpenCode agent lane is deliberately separate from the deterministic lane: it may incur model usage, but it does not create a Worker Manager job. Actual token use is recorded only when the runtime reports it.

## 3. Communication-cost policy

The protocol enforces or records these defaults:

- One task packet per bounded task; related files and operations are batched.
- One result packet per handoff; no intermediate "received / starting / still working" messages.
- No chat-history transfer.
- No inline file contents. Inputs are referenced by project-relative path, size and SHA-256.
- Brief limit: 10,000 characters, with a recommended working brief of 2,000 characters or less. This is a payload limit, not a precise token estimate. The original wording stays in the Change Request record and is referenced by path rather than duplicated into each handoff.
- Up to 50 input files and 10 GiB of referenced input per handoff. These are references to files in the shared workspace, not duplicated file transfers.
- Result summaries are limited to 4,000 characters. Detailed output belongs in files.
- No bridge-level status polling. Use the existing Worker Manager's start/wait-result path for model Workers; do not build another poll loop or scheduler.
- Actual model input/output and cache-read/cache-write token counts may be returned in a result. Preserve provider counters separately; do not add cached tokens to input tokens unless the provider defines that accounting. Estimated or invented usage is forbidden.

The bridge itself is deterministic Python code and does not call an LLM. The deterministic_local lane must report no model-token usage. The direct_agent and model_worker lanes may report actual token usage if it is available.

## 4. Workflow Gateway and state machine

Every new Bridge handoff uses protocol 1.2 and is bound to the current stage of one immutable Workflow Run. Protocol 1.1 and 1.0 handoffs remain readable for compatibility. The canonical route is loaded from `architecture/task_workflow_registry.yaml`; the run stores its stages and both workflow/evaluator registry versions and hashes so a task cannot silently change route or gate meaning halfway through execution. Every gate is mapped exactly once in `architecture/gate_evaluator_registry.yaml`.

The gateway enforces:

- A Change Request is mapped to the registered workflow for its `task_type`.
- Only the current pending stage may be dispatched. Its registered actor and mode must match the Bridge target and execution lane.
- Only one handoff may reserve a stage at a time. Concurrent or duplicate dispatch is rejected.
- A worker stage advances only after `smaf-bridge collect` verifies result correlation, role, output paths, sizes, hashes, applicable output QC and the gate-specific evidence contract.
- Every completed 1.2 handoff supplies `--gate-evidence-file` matching `schemas/gate_evidence.schema.json`; the `gate_id` must match the current stage and each evidence reference must point to a submitted output with the matching SHA-256.
- Worker evaluation can record `EVIDENCE_RECORDED`, `NEEDS_AUTHOR`, `UNVERIFIABLE` or `FAIL`. Only `EVIDENCE_RECORDED` advances a worker stage; it confirms a structured evidence record, not scientific correctness. `NEEDS_AUTHOR`, `UNVERIFIABLE` and `FAIL` block/fail the stage.
- Only registered Python/Bridge evaluators may emit machine `PASS`; they validate only their declared deterministic inputs. These passes do not establish scientific validity.
- The current code-evaluated project/data gates are: project manifest plus required workspace directories; append-only Data Registry records/events plus registered-copy/source hashes; JSONL inventory coverage of every handoff-supplied or registered input, including explicit notes for unknown/ambiguous formats; and computational provenance records that re-hash registered input, script, generated source output and immutable derived copies, then verify run events and dependency edges. These checks execute locally at collection and do not rely on a Worker declaring them passed.
- Antigravity/control and author stages require structured manual evidence via `smaf-workflow complete-stage --evidence-file`. An author stage may be recorded only after the author has actually made the stated decision; the runtime does not authenticate chat-user identity.
- A conditional stage may be skipped only when it is registered with `required: false` and a `when` condition, and Antigravity submits a structured condition-evidence JSON file matching `schemas/workflow_condition_evidence.schema.json`. It must identify the exact registered condition, record a false result and a non-empty basis; optional source references are re-hashed. A reason string or `--condition-false` flag alone is insufficient. Required stages cannot be skipped.
- Manuscript writing has an optional `optional_rendered_page_preflight` stage. It is scheduled only when the author requests PDF/page inspection or the scoped change has a concrete layout risk (for example, figure/table insertion, page geometry/template changes, major restructuring or unresolved pagination defects). Routine wording changes normally skip it with the registered condition evidence. The stage does not change L1 DOCX QC requirements and never runs automatically for every manuscript task.
- When scheduled, run `smaf-manuscript-render-review` only while this stage is current. It uses LibreOffice and Poppler if installed, requires one or more controlled trigger codes plus a task-specific trigger basis, creates a separate hash-bound PDF/page-image bundle and completes the machine gate only after the exact DOCX, PDF and every page image are re-hashed. Tool absence or conversion failure is an explicit error, not a pass. The report remains `RENDERED_VISUAL_REVIEW_PENDING`; the machine evaluator verifies capture integrity, not visual quality.
- If the render stage completes, the following author-review gate requires the structured `rendered_page_review` object defined in `schemas/gate_evidence.schema.json`: exact report references, `reviewed=true`, an overall disposition, page-specific findings and a reviewer note. Blocker/major findings cannot be accepted; unresolved findings block approval. The gate re-hashes the full PDF/page-image bundle again at author-review time. If the stage was skipped, ordinary author content review remains unchanged. Full policy and examples: `docs/rendered_page_review.md`.
- Blocked/failed stages require an explicit resume event. An in-flight handoff can be abandoned only with `--abandon-inflight`; this does not terminate a Worker Manager job, so confirm the job is no longer active first.

### Workflow commands

    smaf-workflow start --project-root "E:\Research\Paper1" --request-id CR-...
    smaf-workflow status --project-root "E:\Research\Paper1" --request-id CR-...
    smaf-workflow complete-stage --project-root "E:\Research\Paper1" --request-id CR-... --stage-id resume_and_scope --actor antigravity --reason "Project state and request scope have been recorded." --evidence-file decisions\project_scope_gate.json
    smaf-workflow skip-stage --project-root "E:\\Research\\Paper1" --request-id CR-... --stage-id scientific_interpretation --condition-false --reason "The request is limited to deterministic numerical output." --evidence-file "decisions\\skip_scientific_interpretation.json"

For a control or author stage, the manual gate evidence file uses the same schema. A control attestation example:

    {
      "gate_id": "project_identity_and_request_scope_are_recorded",
      "kind": "control_attestation",
      "outcome": "RECORDED",
      "basis": "The project identity, request scope and current snapshot were inspected.",
      "evidence_refs": []
    }

For a worker handoff, include a file that is also listed in `--output`:

    {
      "gate_id": "source_ids_fields_units_and_known_conditions_are_registered",
      "kind": "worker_evidence",
      "outcome": "EVIDENCE_RECORDED",
      "basis": "The source IDs, units and supported conditions are documented in the report.",
      "evidence_refs": [
        {"relative_path": "analysis/source_conditions.json", "sha256": "<64-character SHA-256>"}
      ],
      "limitations": [],
      "author_questions": []
    }

The evidence file is separately hashed into the immutable result. Each evidence reference must appear in the result output manifest with the identical hash. A worker evidence record is not a scientific-validity PASS. The gate's exact profile and allowed outcomes are in the evaluator registry.

The evidence file must use this shape (the condition ID must exactly match the current registry stage):

    {
      "condition_id": "user_requests_scientific_interpretation_or_a_claim_depends_on_interpretation",
      "condition_result": false,
      "evaluated_by": "antigravity",
      "basis": "The request asks only for a numerical summary and does not ask for scientific interpretation."
    }
    smaf-workflow resume --project-root "E:\Research\Paper1" --request-id CR-... --reason "The blocking metadata has been supplied."

To run the optional rendered-page stage after DOCX composition, first inspect the current stage, then invoke `smaf-manuscript-render-review --project-root ... --request-id CR-... --document manuscript/MainText.docx --output-dir manuscript/rendered_page_review --trigger author_request --trigger-basis "The author requested page-level layout inspection."`. When it is not justified, skip it with a condition-evidence file matching the exact registered `when` value.

The `smaf-bridge prepare` command starts the run if it does not yet exist, then refuses dispatch when a control/author/internal stage is current or the requested worker/lane does not match. After a successful `collect`, inspect `smaf-workflow status` and complete or conditionally skip the next stage before dispatching again. Consecutive work assigned to the same model Worker is represented as one stage to avoid redundant model starts and handoff round trips. A workflow is complete only when every stage is completed or validly skipped; this is separate from the Change Request lifecycle.

**Trust boundary:** the CLI records that Antigravity or the author stage was completed; it cannot cryptographically authenticate who typed the command. The host must invoke `--actor author` only after an explicit author decision. Likewise, host-level prevention of direct Worker Manager launches still requires platform integration; the Gateway strictly controls Bridge-routed work and does not claim to intercept unrelated host APIs.

### Computational run provenance

The `scientific_analysis.deterministic_computation` stage is machine-gated. After a computation has already been run outside SMAF, register the run metadata:

    smaf-computation register --project-root "E:\\Research\\Paper1" --manifest "decisions\\computation_run.json"

The manifest follows `schemas/computational_run_manifest.schema.json`:

    {
      "change_request_id": "CR-...",
      "change_request_id": "CR-...",
      "script_relative_path": "scripts/analyse_results.py",
      "command_argv": ["python", "scripts/analyse_results.py", "--config", "config/analysis.json"],
      "input_artifact_ids": ["ART-..."],
      "parameters": {"temperature_K": 298.15, "cutoff_A": 6.0},
      "software_versions": {"python": "3.11.9", "numpy": "2.1.3", "analysis_tool": "1.4.2"},
      "output_paths": ["analysis/results.csv", "analysis/summary.json"],
      "notes": "Optional context about the already-completed run."
    }

The registration command does not launch or repeat `command_argv`. It verifies the supplied input artifact copies, hashes the script and existing output files, copies outputs to immutable `data/derived/` storage, writes an append-only run record and registration event, registers derived artifact records, and creates input → run → output edges in the dependency graph. Include the returned `relative_path` as an ordinary Bridge output, for example:

    smaf-bridge complete --project-root "E:\\Research\\Paper1" --handoff-id HND-... --status completed --summary "Registered the completed numerical analysis." --output other=data\\registry\\computations\\runs\\RUN-....json --changed-node-id RUN-... --changed-node-id ART-... --gate-evidence-file decisions\\gate_computation.json

The collector's machine evaluator re-hashes the script, each declared registered input, each original output path and each immutable derived copy. It also checks the run-registration event and the exact graph nodes/edges. Missing files, modified bytes, unregistered declared inputs/outputs, absent software versions or missing dependency edges block the stage. It cannot infer whether the input list omits files actually consumed by the command.

**Limit of the check:** the record is an auditable declaration of a completed computation. SMAF does not execute the command and cannot prove from these files alone that the recorded command was genuinely run, that the environment was fully captured, that the input list is complete, or that the numerical/scientific result is correct. Scientific validity and interpretation remain separate review responsibilities.

## 6. Dependency reconciliation and Change Request integration

After the deterministic computation (and any requested optional interpretation), the workflow reaches the registered Antigravity control stage `register_outputs_and_dependencies`. Before completing the computation handoff, OpenCode must report the nodes it actually changed and any descendants it marked STALE:

    smaf-bridge complete --project-root "E:\\Research\\Paper1" --handoff-id HND-... --status completed --summary "Computed and registered the derived output." --output other=data\\registry\\computations\\runs\\RUN-....json --changed-node-id RUN-... --changed-node-id ART-... --stale-node-id CLM-... --stale-node-id TXT-... --gate-evidence-file decisions\\gate_computation.json

The run ID and all output artifact IDs from its run record must be included in `--changed-node-id`. Any additional changed node must already exist in the dependency graph and be CURRENT, and its registration or `mark-current` event must carry this Change Request ID. Use `--request-id CR-...` on `smaf-dependency add-node`, `add-edge` and `mark-current`; use `smaf-impact --change-request-id CR-...` for stale propagation. For each changed node, every downstream node must either also be listed as changed (because it was recomputed) or be marked STALE by this same Change Request; report the exact stale IDs with `--stale-node-id`. Do not invent IDs or infer missing edges from filenames.

The final control evidence file must reference every run record bound to the active Change Request, and no unrelated run record:

    {
      "gate_id": "derived_artifacts_and_real_dependency_edges_are_registered",
      "kind": "control_attestation",
      "outcome": "RECORDED",
      "basis": "The collected run records, changed/current nodes, dependency edges and stale propagation were checked.",
      "evidence_refs": [
        {
          "relative_path": "data/registry/computations/runs/RUN-....json",
          "sha256": "<64-character SHA-256>"
        }
      ]
    }

Complete the registered control stage only after this evidence file has been created:

    smaf-workflow complete-stage --project-root "E:\\Research\\Paper1" --request-id CR-... --stage-id register_outputs_and_dependencies --actor antigravity --reason "Collected node declarations match the current dependency graph." --evidence-file decisions\\dependency_reconciliation.json

The evaluator reopens the collected Bridge result files and verifies their hashes and Change Request IDs; confirms that each run record was collected and bound to this CR; checks that every run/output node is present; validates the required input → run → output edges; requires a node-registration or CURRENT event bound to this CR for every changed node; checks that all changed nodes are CURRENT; and requires every downstream STALE node to have a STALE event bound to this CR and match the collected declarations exactly.

For affected claim, figure/table and manuscript-passage nodes in the changed-node/dependency-impact set, the same gate also validates the typed evidence chain: registered ART → analysis → EVD → claim → figure/table → manuscript passage (a claim may also link directly to a passage). It also requires each figure/table to have its own registered ART/analysis source edge (`derived_from`/`depends_on`) in addition to a claim-illustration edge. It verifies the required `supports`, `illustrates` and `described_by` edge types, checks EVD/CLM node ID conventions and node types, reopens every ART record reached by both evidence and figure-source ancestry, and recomputes its source file size and SHA-256. A CURRENT evidence/claim/figure/passage node may not depend on a STALE upstream node. Missing edges, wrong node types, missing artifacts or byte/hash mismatches block reconciliation.

After all checks pass, it appends a `change_request_dependency_reconciliation_recorded` event. The effective Change Request exposes `registered_run_ids`, `changed_artifact_ids`, `changed_node_ids`, `stale_artifact_ids`, `stale_node_ids`, `dependency_impact` and `output_paths`; inspect these with `smaf-change show`.

This final gate verifies only relationships explicitly recorded in the graph and the integrity of registered ART files. It also validates persistent claim/evidence JSON records against their canonical schemas, registration-event hashes and Change Request bindings, and checks claim support-ID lists against active graph edges. It does not infer missing links from prose, decide evidence sufficiency or assess scientific truth. The author remains responsible for scientific interpretation and confirming that each registered relationship is complete and accurate.

## 7. On-disk protocol

| Path | Purpose | Mutation policy |
|---|---|---|
| tasks/handoffs/requests/HND-*.json | Immutable task packet | Create-only |
| tasks/handoffs/results/HND-*.json | Immutable result packet | Create-only |

A request packet contains:
- handoff_id and request_id for correlation, plus the path to the original Change Request record;
- only a concise objective and optional short brief; the original user request is not copied into the packet by default;
- target and execution lane;
- one objective and a concise brief;
- task scope and artifact/dependency IDs;
- input file references with size and SHA-256;
- expected outputs, acceptance criteria and constraints;
- communication and routing policy.

A result packet contains:
- matching handoff/request IDs and worker role;
- completion status and concise summary;
- output file references with size and SHA-256;
- changed/stale dependency node IDs and open items;
- actual model token usage, when reported;
- elapsed time and files processed, when reported.

The collector checks correlation IDs, worker identity, execution lane, output path containment, output size and SHA-256 before the result is accepted.

## 7. PowerShell execution

Install or update SMAF in the Python environment available to both runtimes:

    python -m pip install -e ".[dev,validation]"

### A. Direct OpenCode, deterministic local task

Start by transitioning the Change Request to in_progress. Then prepare one handoff:

    smaf-bridge prepare --project-root "E:\Research\Paper1" --request-id CR-... --target opencode --objective "Inventory the selected XRD exports and produce one machine-readable summary." --input-file "data\original_received\batch1\scan1.csv" --input-file "data\original_received\batch1\scan2.csv" --expect "One JSON summary and one concise processing log." --acceptance "Original files remain byte-identical."

The command prints a short receipt with handoff_id, handoff_path, file count and packet size. It does not print the entire packet. Pass the handoff path/ID to OpenCode. OpenCode reads the contract:

    smaf-bridge inspect --project-root "E:\Research\Paper1" --handoff-id HND-...

OpenCode performs the bounded local operations in one batch and writes its output files under the project root. It returns one result:

    smaf-bridge complete --project-root "E:\Research\Paper1" --handoff-id HND-... --status completed --summary "Two XRD exports inventoried; one summary JSON was created." --output analysis=analysis\xrd_batch_summary.json --output log=logs\xrd_batch_inventory.log --files-processed 2 --gate-evidence-file decisions\gate_source_conditions.json

Antigravity collects and verifies it:

    smaf-bridge collect --project-root "E:\Research\Paper1" --handoff-id HND-...

Then Antigravity integrates the result, updates dependency state and appends the Change Request result. The bridge never transitions a Change Request automatically.

### B. Direct OpenCode agent task

If local deterministic code cannot decide the right parser strategy or needs bounded code reasoning, use:

    smaf-bridge prepare --project-root "E:\Research\Paper1" --request-id CR-... --target opencode --execution-lane direct_agent --objective "Select a reader for the unfamiliar vendor export and write a small parser plan." --brief "Inspect only the listed files. Do not analyse scientific validity or edit manuscript content." --input-file "data\original_received\vendor_export.bin"

This lane uses OpenCode's direct agent capability and does not create a Worker Manager job. It still returns one concise result packet. When actual token use is exposed by the local runtime, record it:

    smaf-bridge complete --project-root "E:\Research\Paper1" --handoff-id HND-... --status completed --summary "Reader selection and bounded parser plan are ready." --output script=scripts\vendor_parser.py --gate-evidence-file decisions\gate_reader_recommendation.json --model-name "actual-model-id" --input-tokens 2100 --output-tokens 650 --cache-read-tokens 1500 --cache-write-tokens 100

Do not fill token fields with estimates. Omit them when the runtime does not expose actual values.

### C. Worker A/B/C through the existing Worker Manager

Prepare the task contract with the appropriate target. For example:

    smaf-bridge prepare --project-root "E:\Research\Paper1" --request-id CR-... --target worker_a --objective "Analyse the current XRD interpretation and revise only Results paragraph 2." --input-file "analysis\xrd_summary.json" --input-file "manuscript\main.md"

The default lane is model_worker. Antigravity passes the project-relative handoff path and concise instruction to the existing Worker Manager using its configured start/wait mechanism. Do not duplicate its job database or repeatedly poll status.

For Worker Manager calls, use the explicit audit adapter described in [Worker Manager Dispatch and Execution Receipts](worker_manager_dispatch.md):

1. Capture the active model list from opencode_go_inspect into the schema-validated, project-local model inventory.
2. Run smaf-worker-manager-plan preview and show the project, task, Worker role, exact model, session strategy and handoff to the author. Preview never starts a job.
3. Obtain explicit author approval and write the immutable authorization receipt with smaf-worker-manager-plan authorize.
4. Immediately before the host start call, run smaf-worker-manager-plan verify; start only when start_ready=true and use its exact role/model/session/handoff values.
5. Let the existing host Worker Manager start and wait for the approved job; SMAF does not start or poll it.
6. After wait_result returns, record the host-reported terminal metadata with smaf-worker-manager-plan record-result **before** smaf-bridge collect. This ordering preserves the active handoff binding.
7. Collect the Bridge result normally. A normally completed host job must have a matching Bridge result, whose task outcome may independently be `completed`, `blocked` or `failed`. A failed/cancelled host job cannot authorize a `completed` Bridge result. Failed/cancelled host jobs may still receive an execution receipt with null Bridge-result references if the Worker terminated before writing a result. For protocol 1.2 Worker A/B/C routes, `smaf-bridge collect` itself now blocks unless the exact execution receipt is indexed in the workflow event log and the plan, author-approval, receipt and Bridge-result hashes all verify. Legacy 1.1, deterministic-local and direct-agent routes retain their compatibility behavior.

Never fabricate a token counter or replace the model/session approved in the immutable dispatch plan.

For writing task types (`draft_section`, `revise_section`, `update_figure_table`, `update_claims` and `integrate_changes`), the bridge requires the newest manuscript blueprint to have explicit author approval. Each Blueprint record contains a byte-level ART snapshot: source ART IDs, relative paths, sizes, SHA-256 values, custody/source classes, author-selected status, and hashes of the ART registry JSON records. Approval, worker dispatch and result collection revalidate the actual source files and ART records; unchanged ART IDs alone are insufficient. Direct manuscript package integration and direct Figure/Passage/Reference registration apply the same gate. The packet pins the approved blueprint ID/version, and collection rejects a different or stale approval. A newer proposal suspends the old approval. Planning tasks of type `manuscript_blueprint` are not gated because they must create the proposal before any prose-writing task.

Worker A reads the contract and returns:

    smaf-bridge complete --project-root "E:\Research\Paper1" --handoff-id HND-... --status completed --summary "Results paragraph 2 revised against the current XRD analysis." --output manuscript_content=manuscript\main_v0.4.md --gate-evidence-file decisions\gate_content_package.json --changed-node-id TXT-RESULTS-02 --model-name "actual-model-id" --input-tokens 12000 --output-tokens 2400

Worker B may return review_report or other outputs only. Worker C may return compliance_report or other outputs only. Neither can return manuscript_content. OpenCode cannot return manuscript content either; Worker A remains the only manuscript writer.

Antigravity then runs smaf-bridge collect, checks the result, integrates it and updates the Change Request. A completed Worker result does not itself mean the Change Request is complete.

## 8. Performance and reliability trade-offs

- **Low latency:** deterministic work stays in OpenCode/Python; no model startup or Worker Manager session is needed.
- **Low communication cost:** selected IDs, hashes and paths travel in the contract; large files stay in the shared project workspace.
- **Adequate context:** include only a short task brief and explicitly selected input references. A worker can read a referenced file locally when necessary.
- **Batch efficiency:** group related files/operations in one contract, up to the configured limits. Split only when independent batches improve memory use or parallel execution.
- **No chatter:** collect once when the result file is written; no bridge-level heartbeat or status polling.
- **Auditability:** immutable contracts and results make each handoff reproducible and inspectable.
- **No false token accounting:** actual usage is optional and recorded only when returned by the model runtime.

Do not optimise communication so aggressively that a Worker loses the evidence needed to do the task. If a file is scientifically central, include its reference and instruct the Worker to read it; do not replace necessary evidence with an overly short summary.

## 9. Security and capability boundaries

- All input/output references must resolve inside the project root.
- Symlink input/output files are rejected.
- Output files are hashed when recorded and re-hashed when collected.
- A handoff result must match its task ID, Change Request ID, worker and execution lane.
- A result cannot be overwritten; a retry creates a new handoff ID.
- The bridge verifies output kind permissions. Worker A alone can return manuscript content; Worker B/C are report-only; deterministic OpenCode cannot return manuscript content.
- The bridge does not grant filesystem isolation against a malicious process with local write access. The project workspace and runtime permissions remain the security boundary.

## 9. What this bridge does not do

It does not launch OpenCode or Worker Manager processes, infer scientific task scope, discover file dependencies, rerun analyses, edit manuscript content, transition Change Requests or automatically resolve author decisions. It provides a small, verifiable interchange format so Antigravity and OpenCode can communicate without copying large context or adding another scheduler.

The existing Worker Manager remains the sole scheduler for Worker A/B/C.

## Claim/evidence record persistence
Claim and evidence nodes participating in final dependency reconciliation must have immutable JSON records under `data/registry/manuscript_records/`. Register them with `smaf-manuscript-record`; the final gate revalidates canonical schemas and append-only event hashes. See `docs/manuscript_claim_evidence_registry.md`.
