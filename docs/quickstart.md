# SMAF quickstart

## 1. Start a long-lived manuscript project

Copy templates/project.yaml into a separate project workspace and fill the project ID/title. You do not need all data, a target journal or a complete manuscript before starting. Keep confidential research materials outside the SMAF framework repository.

Use the canonical project directories:
- data/original_received/ — exact copies of researcher-supplied files.
- data/derived/ — files created by SMAF.
- data/registry/artifacts/ — artifact metadata.
- data/registry/decisions/ — append-only quality/use/exclusion decisions.
- data/registry/events/ — intake and lifecycle events.
- tasks/change_requests/ — one scoped request per work item.
- state/ — project snapshots and dependency graph.

See docs/data_governance.md before registering or classifying data.

## 2. Work incrementally

Each user request should be recorded as a Change Request using schemas/change_request.schema.json. Examples:
- analyse only one FTIR dataset;
- draft only the Methods paragraph for XRD;
- replace the data source for Figure 3 and update its dependent claims/paragraphs;
- revise only two paragraphs of Discussion;
- review the full paper;
- prepare a specific journal submission package.

The default is incremental. Unrequested sections remain untouched. Worker B and Worker C are not invoked automatically. Submission preparation requires explicit instruction and author approval.

Read docs/iterative_project_workflow.md and use .agents/skills/manuscript-project-management/SKILL.md for every project interaction.

## 3. Preserve and classify data

All user-supplied files are registered as original_as_received and must remain byte-identical. This does not mean every supplied file is instrument-raw; record its scientific source class separately.

SMAF must retain failed, suspect, duplicated and unused files. Quality status, analysis eligibility and manuscript-use status are independent fields. An exclusion needs a reason and author approval or a pre-approved study rule.

Current release provides the governance policy, record schemas and templates. The automated append-only artifact registry/decision manager is a separate implementation item; do not claim it is already an installed CLI.

## 4. Core academic baseline

Before a full draft or final handoff, apply docs/academic_baseline.md and templates/academic_baseline_checklist.yaml. This is independent of journal style.

It hard-enforces authentic and verifiable references, complete available bibliographic metadata, correct in-text citation/reference correspondence, truthful Methods, traceable results/figures, accurate statistics and units, transparent data exclusions and evidence-proportionate conclusions.

Worker C separately checks the selected journal's current formatting and submission rules.

## 5. Connect the agent runtime

- Make this repository root available to Antigravity and OpenCode.
- Ensure both runtimes can discover .agents/skills/.
- Map the role descriptions in agents/ to Antigravity/OpenCode agent configuration.
- Treat AGENTS.md as shared project-level operating guidance.
- Use the existing Worker Manager as an execution backend; do not duplicate its job/session database in SMAF.

The role Markdown files are portable instructions, not automatic platform configuration. A runtime adapter is still required to launch sessions and pass task contracts.

## 6. Core utilities and data ingestion

Use a supported Python 3.11+ environment:

    python -m pip install -e ".[dev,validation]"
    smaf-inventory --help
    python -m pytest -q

Run deterministic inventory when new material arrives. The inventory records file sizes, SHA-256 and conservative format hints; it is not a substitute for the future project artifact registry and it does not validate scientific eligibility.

OpenReadout and other specialist readers are optional; they are not installed automatically. See docs/third_party_tools_audit.md and integrations/tool_registry.json.

## 7. Journal and submission work

Select a target journal and article type when ready. Worker C should be invoked explicitly for an official-source audit. It checks journal-dependent presentation/submission rules, not scientific validity.

Never submit without an explicit human instruction and final approval. Do not copy publisher PDFs into this repository unless storage/reuse is permitted.
