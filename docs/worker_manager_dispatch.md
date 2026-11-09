# Explicit Worker Manager Dispatch and Execution Receipts

## Purpose and boundary

SMAF does not implement a second scheduler. The existing host Worker Manager remains solely responsible for starting model Workers and waiting for their results.

The SMAF adapter adds a project-bound audit layer:

1. Inspect and normalize the active OpenCode-Go model inventory.
2. Build a no-start dispatch preview for one prepared Bridge handoff.
3. Present the project, task, Worker role, selected model and session strategy to the author.
4. Record explicit author approval for that exact immutable plan.
5. Let the host invoke its existing Worker Manager.
6. After the host wait_result returns, record actual Job/Session/model/timing/token metadata and the Bridge result-file hash when one exists.
7. Collect the Bridge result through the existing smaf-bridge collect path.

The adapter never calls start, wait_result or a polling API. It does not start a model Worker, infer author consent, estimate token use, or silently select a model.

## Required handoff preview

Prepare the Bridge handoff using the normal Workflow Gateway:

~~~powershell
smaf-bridge prepare --project-root "E:/Research/Paper1" --request-id CR-... --target worker_a --objective "..."
~~~

The host must first call the existing opencode_go_inspect capability and save its active model IDs into a project-local JSON file conforming to schemas/worker_manager_model_inventory.schema.json. The normalized file must identify its source as opencode_go_inspect and retain the inspection timestamp. Do not hand-maintain or guess the active model list.

Preview one exact model/session selection:

~~~powershell
smaf-worker-manager-plan preview --project-root "E:/Research/Paper1" --handoff-id HND-... --model-id "opencode-go/..." --model-inventory-file state/worker_manager/model_inventory.json --session-strategy new
~~~

Supported session strategies:

- new: start a new session; no session IDs are supplied.
- reuse: use the exact existing session ID displayed to the author.
- fork: create a new session from the exact parent session ID displayed to the author.

Preview writes an immutable WDP plan under tasks/worker_manager/dispatch_plans/. Its state is AWAITING_EXPLICIT_AUTHOR_CONFIRMATION; both start_authorized and automatic_start_permitted are false. It does not start a Worker.

### Mandatory author-facing preview

Before asking for approval, show at least:

| Field | Value source |
|---|---|
| Project | Exact resolved project root |
| Change Request / workflow | Pinned request and workflow IDs |
| Task | Prepared Bridge objective and brief |
| Handoff | Exact HND ID and project-relative packet path |
| Worker role | Registered Worker A/B/C stage |
| Model | Exact active model ID from the inspected inventory |
| Session strategy | New, reuse or fork, including exact IDs when applicable |
| Inputs and expected outputs | Prepared handoff manifest |
| Execution | Not started; no Job ID or usage exists yet |

Do not ask for a generic “continue?” without exposing these fields. If the project, Worker role, selected model, session strategy or handoff changed, create a new preview instead of authorizing a stale plan.

## Authorize only after explicit approval

After the author explicitly approves the displayed plan, record the approval:

~~~powershell
smaf-worker-manager-plan authorize --project-root "E:/Research/Paper1" --plan-id WDP-... --basis "I reviewed the project, Worker role, selected model and session strategy." --confirmed-by-author
~~~

This creates one immutable authorization receipt under tasks/worker_manager/authorizations/, bound to the exact dispatch-plan hash. Repeated authorization for the same plan is rejected. This command still does not start the Worker Manager.

Immediately before the host start call, revalidate the authorization, active model inventory, prepared handoff hash and current workflow reservation:

~~~powershell
smaf-worker-manager-plan verify --project-root "E:/Research/Paper1" --plan-id WDP-...
~~~

Only a response with start_ready=true allows the host to invoke its existing Worker Manager. This is a just-in-time check, not a start command. Use the returned exact role/model/session/handoff values; do not substitute a different model or session strategy. Preserve the actual returned Job ID, Session ID, model ID and timestamps.

## Record the host execution result before Bridge collection

The sequence is important:

1. Existing Worker Manager start.
2. Existing Worker Manager wait_result (no SMAF polling loop).
3. Worker writes its immutable Bridge result via smaf-bridge complete, if it reached the Bridge completion step.
4. Host records the actual execution receipt with smaf-worker-manager-plan record-result.
5. Host runs smaf-bridge collect to verify outputs and advance the workflow.

Record the execution receipt **before** Bridge collection because the dispatch plan is bound to the active in-progress handoff. Once collection completes the workflow stage, the handoff is no longer the active reservation.

Example:

~~~powershell
smaf-worker-manager-plan record-result --project-root "E:/Research/Paper1" --plan-id WDP-... --job-id JOB-... --session-id ses_... --model-id "opencode-go/..." --state completed --started-at "2026-11-09T10:10:00+08:00" --finished-at "2026-11-09T10:14:20+08:00" --result-summary "Worker A returned the requested evidence-linked content package." --input-tokens 12000 --output-tokens 3500 --cache-read-tokens 8000 --cache-write-tokens 120
~~~

Only pass token counters actually returned by the host. Omit unavailable counters; never infer or estimate them. Input/output tokens are recorded together. Cache-read and cache-write remain separate fields and must not be added to input/output totals unless the provider's accounting contract explicitly says so.

The receipt records the immutable preview hash, author-authorization hash, Job ID, Session ID, exact model, session strategy, terminal state, timestamps, result summary and actual host-reported token counters.

### Failed or cancelled jobs

A failed/cancelled Worker may terminate before writing a Bridge result file. In that case, record the real host execution receipt with --state failed or --state cancelled. Its Bridge result path and hash are explicitly null; SMAF does not create a fake placeholder result. Actual host-reported usage is retained.

A host-reported completed state requires the Worker to have written a matching Bridge result file, but the Bridge task outcome may be `completed`, `blocked` or `failed`. These are two separate status axes: the former describes whether the host Worker Manager job terminated normally; the latter describes whether the requested task was successfully completed. A failed/cancelled host execution cannot authorize a `completed` Bridge result. A missing file or a result for another handoff/role/lane blocks receipt creation.

If a job is still running, do not record a terminal receipt and do not abandon the in-flight workflow stage. After a failed/cancelled job is confirmed terminal, reconcile or resume the workflow through its normal explicit recovery path; the receipt itself does not complete or collect the Bridge handoff.

## Integrity and trust boundary

- The model inventory is schema-validated and hash-pinned by the preview. A changed inventory blocks authorization and execution-receipt creation.
- The prepared Bridge packet is hash-pinned and rechecked against the current workflow reservation.
- Author approval is a separate append-only, create-only receipt tied to the exact plan bytes.
- The execution receipt requires that exact approval and verifies the host model ID against the approved model.
- If a Bridge result exists, its handoff ID, request ID, Worker role, lane, status and SHA-256 are recorded.
- Execution receipts are create-only. A second receipt for the same plan cannot silently overwrite the first.
- SMAF verifies structure, hashes and identity correlations. It does not cryptographically authenticate the person who typed the author confirmation or independently prove that the host-reported token counters are truthful.

The adapter is a controlled audit boundary, not a replacement for the Worker Manager. See src/smaf/runtime/worker_manager_adapter.py and the four worker_manager schema contracts for exact fields.

## Project event history and token-usage report

A terminal execution receipt is also indexed into the request's append-only workflow event log as `worker_execution_recorded`. This is an audit event only: it does not complete, fail, skip or resume the active workflow stage. The event binds the exact dispatch plan, author-authorization receipt, Worker role, model, Job/Session IDs, terminal state, token counters, receipt path and receipt SHA-256.

The receipt is written before its workflow event while holding the request's workflow lock. If the process is interrupted after the receipt is written but before the event is appended, retrying the same `record-result` command with the exact same host-reported values repairs the missing event. A retry with different values is rejected; an existing receipt is never overwritten. A repeated exact call returns `idempotent_replay=true` and does not create a duplicate usage record.

The current request status now contains a `worker_execution_summary` with execution count, terminal-state counts and per-counter totals. For a project-level report, run:

~~~powershell
smaf-worker-manager-plan usage --project-root "E:/Research/Paper1"
~~~

Optional filters:

~~~powershell
smaf-worker-manager-plan usage --project-root "E:/Research/Paper1" --request-id CR-...
smaf-worker-manager-plan usage --project-root "E:/Research/Paper1" --worker-role worker_a
smaf-worker-manager-plan usage --project-root "E:/Research/Paper1" --model-id "opencode-go/..."
~~~

For protocol 1.2 Worker A/B/C `model_worker` handoffs, this is not merely an operator convention: `smaf-bridge collect` independently requires exactly one execution receipt bound to the current handoff and exact Bridge-result bytes. It verifies the event schema, immutable dispatch plan, explicit author-authorization receipt, execution receipt, session strategy and Bridge result before it accepts the Worker output. Missing, corrupt, mismatched or ambiguous receipts block collection. A failed/cancelled attempt without a Bridge result remains in the audit history but cannot authorize collection; a later authorized attempt may produce the matching result. Legacy protocol 1.1 and non-Worker Manager execution lanes are unaffected.

The report reads workflow events under the request lock and includes a job only when the event schema, immutable receipt hash, dispatch-plan hash, author-authorization hash, and optional Bridge-result hash all verify and their request/plan/handoff/Worker/model/Job/Session/token fields correlate. Invalid or tampered records are excluded from totals and listed under `integrity_issues`. Totals are grouped by Worker role and exact model ID. `host_execution_states` counts the host Worker Manager job states (`completed`/`failed`/`cancelled`), while `bridge_result_outcomes` separately counts task-result outcomes (`completed`/`blocked`/`failed`) plus `not_written`. Each execution row carries both `host_execution_state` and nullable `bridge_result_status`; a normally completed host job may legitimately return a blocked/failed Bridge outcome. Input/output totals are computed only from host-reported input and output values; cache-read and cache-write counters remain separate. Missing counters remain null and are accompanied by per-counter reported-job counts. The report also includes elapsed seconds and weighted output tokens per second for executions with known output-token counts and non-zero duration. The report is read-only, conforms to `schemas/worker_manager_usage_report.schema.json`, and makes no cost estimate.

