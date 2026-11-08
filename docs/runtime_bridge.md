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

Every new Bridge handoff uses protocol 1.1 and is bound to the current stage of one immutable Workflow Run. The canonical route is loaded from `architecture/task_workflow_registry.yaml`; the run stores a copy of its stages and the registry version/hash so a task cannot silently change routes halfway through execution.

The gateway enforces:

- A Change Request is mapped to the registered workflow for its `task_type`.
- Only the current pending stage may be dispatched. Its registered actor and mode must match the Bridge target and execution lane.
- Only one handoff may reserve a stage at a time. Concurrent or duplicate dispatch is rejected.
- A worker stage is completed only after `smaf-bridge collect` verifies result correlation, role, output paths, sizes, hashes and the applicable output QC.
- `python` and `runtime_bridge` stages are completed only by internal code with the corresponding machine-verifiable QC evidence.
- Antigravity/control and author stages require an explicit stage-completion event. An author stage may be recorded only after the author has actually made the stated decision.
- A conditional stage may be skipped only when it is registered with `required: false` and a `when` condition, and Antigravity submits a structured condition-evidence JSON file matching `schemas/workflow_condition_evidence.schema.json`. It must identify the exact registered condition, record a false result and a non-empty basis; optional source references are re-hashed. A reason string or `--condition-false` flag alone is insufficient. Required stages cannot be skipped.
- Blocked/failed stages require an explicit resume event. An in-flight handoff can be abandoned only with `--abandon-inflight`; this does not terminate a Worker Manager job, so confirm the job is no longer active first.

### Workflow commands

    smaf-workflow start --project-root "E:\Research\Paper1" --request-id CR-...
    smaf-workflow status --project-root "E:\Research\Paper1" --request-id CR-...
    smaf-workflow complete-stage --project-root "E:\Research\Paper1" --request-id CR-... --stage-id resume_and_scope --actor antigravity --reason "Project state and request scope have been recorded."
    smaf-workflow skip-stage --project-root "E:\\Research\\Paper1" --request-id CR-... --stage-id scientific_interpretation --condition-false --reason "The request is limited to deterministic numerical output." --evidence-file "decisions\\skip_scientific_interpretation.json"

The evidence file must use this shape (the condition ID must exactly match the current registry stage):

    {
      "condition_id": "user_requests_scientific_interpretation_or_a_claim_depends_on_interpretation",
      "condition_result": false,
      "evaluated_by": "antigravity",
      "basis": "The request asks only for a numerical summary and does not ask for scientific interpretation."
    }
    smaf-workflow resume --project-root "E:\Research\Paper1" --request-id CR-... --reason "The blocking metadata has been supplied."

The `smaf-bridge prepare` command starts the run if it does not yet exist, then refuses dispatch when a control/author/internal stage is current or the requested worker/lane does not match. After a successful `collect`, inspect `smaf-workflow status` and complete or conditionally skip the next stage before dispatching again. Consecutive work assigned to the same model Worker is represented as one stage to avoid redundant model starts and handoff round trips. A workflow is complete only when every stage is completed or validly skipped; this is separate from the Change Request lifecycle.

**Trust boundary:** the CLI records that Antigravity or the author stage was completed; it cannot cryptographically authenticate who typed the command. The host must invoke `--actor author` only after an explicit author decision. Likewise, host-level prevention of direct Worker Manager launches still requires platform integration; the Gateway strictly controls Bridge-routed work and does not claim to intercept unrelated host APIs.

## 5. On-disk protocol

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

## 6. PowerShell execution

Install or update SMAF in the Python environment available to both runtimes:

    python -m pip install -e ".[dev,validation]"

### A. Direct OpenCode, deterministic local task

Start by transitioning the Change Request to in_progress. Then prepare one handoff:

    smaf-bridge prepare --project-root "E:\Research\Paper1" --request-id CR-... --target opencode --objective "Inventory the selected XRD exports and produce one machine-readable summary." --input-file "data\original_received\batch1\scan1.csv" --input-file "data\original_received\batch1\scan2.csv" --expect "One JSON summary and one concise processing log." --acceptance "Original files remain byte-identical."

The command prints a short receipt with handoff_id, handoff_path, file count and packet size. It does not print the entire packet. Pass the handoff path/ID to OpenCode. OpenCode reads the contract:

    smaf-bridge inspect --project-root "E:\Research\Paper1" --handoff-id HND-...

OpenCode performs the bounded local operations in one batch and writes its output files under the project root. It returns one result:

    smaf-bridge complete --project-root "E:\Research\Paper1" --handoff-id HND-... --status completed --summary "Two XRD exports inventoried; one summary JSON was created." --output analysis=analysis\xrd_batch_summary.json --output log=logs\xrd_batch_inventory.log --files-processed 2

Antigravity collects and verifies it:

    smaf-bridge collect --project-root "E:\Research\Paper1" --handoff-id HND-...

Then Antigravity integrates the result, updates dependency state and appends the Change Request result. The bridge never transitions a Change Request automatically.

### B. Direct OpenCode agent task

If local deterministic code cannot decide the right parser strategy or needs bounded code reasoning, use:

    smaf-bridge prepare --project-root "E:\Research\Paper1" --request-id CR-... --target opencode --execution-lane direct_agent --objective "Select a reader for the unfamiliar vendor export and write a small parser plan." --brief "Inspect only the listed files. Do not analyse scientific validity or edit manuscript content." --input-file "data\original_received\vendor_export.bin"

This lane uses OpenCode's direct agent capability and does not create a Worker Manager job. It still returns one concise result packet. When actual token use is exposed by the local runtime, record it:

    smaf-bridge complete --project-root "E:\Research\Paper1" --handoff-id HND-... --status completed --summary "Reader selection and bounded parser plan are ready." --output script=scripts\vendor_parser.py --model-name "actual-model-id" --input-tokens 2100 --output-tokens 650 --cache-read-tokens 1500 --cache-write-tokens 100

Do not fill token fields with estimates. Omit them when the runtime does not expose actual values.

### C. Worker A/B/C through the existing Worker Manager

Prepare the task contract with the appropriate target. For example:

    smaf-bridge prepare --project-root "E:\Research\Paper1" --request-id CR-... --target worker_a --objective "Analyse the current XRD interpretation and revise only Results paragraph 2." --input-file "analysis\xrd_summary.json" --input-file "manuscript\main.md"

The default lane is model_worker. Antigravity passes the project-relative handoff path and concise instruction to the existing Worker Manager using its configured start/wait mechanism. Do not duplicate its job database or repeatedly poll status.

For writing task types (`draft_section`, `revise_section`, `update_figure_table`, `update_claims` and `integrate_changes`), the bridge requires the newest manuscript blueprint to have explicit author approval. The packet pins the approved blueprint ID/version. Collection rechecks that the same approved blueprint is still current; a newer proposal suspends the old approval. See docs/manuscript_blueprint.md. Planning tasks of type `manuscript_blueprint` are not gated because they must create the proposal before any prose-writing task.

Worker A reads the contract and returns:

    smaf-bridge complete --project-root "E:\Research\Paper1" --handoff-id HND-... --status completed --summary "Results paragraph 2 revised against the current XRD analysis." --output manuscript_content=manuscript\main_v0.4.md --changed-node-id TXT-RESULTS-02 --model-name "actual-model-id" --input-tokens 12000 --output-tokens 2400

Worker B may return review_report or other outputs only. Worker C may return compliance_report or other outputs only. Neither can return manuscript_content. OpenCode cannot return manuscript content either; Worker A remains the only manuscript writer.

Antigravity then runs smaf-bridge collect, checks the result, integrates it and updates the Change Request. A completed Worker result does not itself mean the Change Request is complete.

## 7. Performance and reliability trade-offs

- **Low latency:** deterministic work stays in OpenCode/Python; no model startup or Worker Manager session is needed.
- **Low communication cost:** selected IDs, hashes and paths travel in the contract; large files stay in the shared project workspace.
- **Adequate context:** include only a short task brief and explicitly selected input references. A worker can read a referenced file locally when necessary.
- **Batch efficiency:** group related files/operations in one contract, up to the configured limits. Split only when independent batches improve memory use or parallel execution.
- **No chatter:** collect once when the result file is written; no bridge-level heartbeat or status polling.
- **Auditability:** immutable contracts and results make each handoff reproducible and inspectable.
- **No false token accounting:** actual usage is optional and recorded only when returned by the model runtime.

Do not optimise communication so aggressively that a Worker loses the evidence needed to do the task. If a file is scientifically central, include its reference and instruct the Worker to read it; do not replace necessary evidence with an overly short summary.

## 8. Security and capability boundaries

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
