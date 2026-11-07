# Scientific Manuscript Automation Framework (SMAF)

**A long-lived, evidence-governed workspace for iterative scientific manuscript development.**

SMAF supports many rounds of data intake, analysis, writing, correction, evidence replacement, independent review and journal preparation. It is not a one-shot "give it data and submit a paper" generator, nor an autonomous research-execution system.

> **Core principle: report the research that was actually done; never invent research that was not done.**

## Project-first working model

A manuscript is a persistent project. Each user interaction becomes a scoped Change Request. The default is incremental work:
- analyse one dataset without drafting a paper;
- draft one paragraph or section;
- add newly received data without reprocessing unrelated materials;
- replace a dataset and update only dependent analyses, figures, claims and text;
- revise selected passages while preserving the rest;
- request a full draft, full review or journal audit only when explicitly needed.

Task completion does not close a manuscript project, imply that the paper is complete, or authorise submission.

See docs/iterative_project_workflow.md and .agents/skills/manuscript-project-management/SKILL.md.

## Architecture

| Role | Responsibility |
|---|---|
| **Antigravity** | Project state, Change Requests, scope, orchestration, dependency impact, snapshots and author-approval gates |
| **OpenCode** | Deterministic local data operations, parsers, batch processing, conversions, figures and bounded coding tasks |
| **Worker A — Scientific Analyst & Writer** | Continuous analysis, literature synthesis, scientific interpretation, scoped drafting and revision; sole manuscript-content writer |
| **Worker B — Critical Reviewer** | Independent full-paper or delta scientific review; reports only |
| **Worker C — Journal Compliance Editor** | Journal-specific official formatting/submission audit when requested; reports only |
| **Python tools** | Deterministic inventory, hashes, schemas, graph updates, lifecycle events and mechanical checks |

The existing Worker Manager remains the execution backend. SMAF does not create a parallel job/session database.

## Three independent governance layers

### 1. Project and task governance
The local smaf-change utility creates an immutable metadata snapshot and Change Request record. Request lifecycle/result changes are append-only events. The smaf-dependency utility maintains typed nodes and directed edges; smaf-impact marks only registered downstream dependants STALE. Incorrect edges are retired through append-only tombstone events.

Snapshots record the project-manifest hash, explicitly supplied manuscript-file hashes, registered artifact IDs, a data-registry fingerprint and a dependency-log fingerprint. They are metadata anchors, not full project backups or rollback archives.

### 2. Data governance
Every user-supplied file is preserved as an immutable original_as_received artifact, whether it is an instrument raw file or a previously processed author file. Scientific source class, custody class, quality, analysis eligibility and manuscript-use status are separate.

Failed, suspect, duplicated and unused data remain in the project record. The agent may flag concerns but cannot silently discard data. Exclusion requires an author decision or a pre-approved study rule, with reason and provenance retained.

The append-only local artifact registry is implemented through smaf-register-data, smaf-data-status and smaf-data-decide. It copies source files, verifies hashes, detects exact duplicates and preserves decision history. Data registration does not automatically infer or create scientific dependency links.

### 3. Core academic baseline and journal rules
SMAF has a framework-wide academic baseline in docs/academic_baseline.md. It requires authentic and independently verifiable references, complete available bibliographic metadata, correct in-text citation/reference correspondence, truthful and reproducible Methods, data and figure provenance, accurate statistics/units, transparent data exclusions and evidence-proportionate claims.

Study-design-specific requirements (ethics, consent, permits, clinical registration, biosafety, specialised reporting) apply conditionally. Worker C separately checks journal-dependent styles and submission rules such as word limits, citation formatting, artwork specifications, headings, file types and upload forms. Journal style cannot waive the core academic baseline.

## Executable local commands

Install with python -m pip install -e ".[dev,validation]":

- smaf-change create|show|list|transition|snapshot — project snapshots and scoped request lifecycle.
- smaf-dependency add-node|add-edge|remove-edge|mark-current|status — explicit dependency graph.
- smaf-impact — deterministic STALE propagation to reachable downstream nodes.
- smaf-register-data, smaf-data-status and smaf-data-decide — immutable data intake and decision history.
- smaf-inventory — file inventory, SHA-256 and conservative format hints.
- smaf-audit-submission — existing submission-package mechanical checks.

See docs/project_state_and_dependencies.md for the exact PowerShell execution path and boundaries.

## Scientific data ingestion

The deterministic ingestion foundation includes:
- smaf-inventory for file inventory, SHA-256 and conservative format hints;
- a content-addressed extraction cache;
- an optional, shell-free OpenReadout CLI wrapper with JSON and JSONL batch support;
- tool and format registries with tool-selection and validation policies;
- scientific-data-ingestion Skill.

External readers remain optional and are not installed automatically. The existence of a format in the registry is not a claim that it has been sample-validated. Origin is not required; Quantized is only a candidate clean-room route for .opj/.opju.

## Repository layout

- .agents/skills/ — project management, scientific data ingestion, analysis/writing and review skills.
- agents/ — role definitions.
- workflows/ — request-scoped manuscript project workflow.
- schemas/ — contracts for project, data, change requests, evidence, claims, review, compliance and tool/format registries.
- integrations/ — third-party tool and file-format routing registries.
- src/smaf/project/ — append-only data registry, project snapshots, Change Requests and dependency graph.
- src/smaf/ingestion/ — deterministic inventory, SHA-256 cache and optional OpenReadout wrapper.
- publisher_guides/ — curated official publisher guidance and journal profiles.
- templates/ — project, task, data and academic-baseline templates.
- tests/ — schema, data-registry, project-state and dependency-graph tests.
- docs/ — architecture, project workflow, data governance, academic baseline and tool audits.

Research projects, private data and manuscript materials should live in separate project workspaces/repositories, not in this reusable framework repository.

## Status

SMAF v0.4 implements the local append-only data registry, Change Request/snapshot manager, dependency graph with cycle checks, edge retirement and targeted STALE/CURRENT event history. CI tests cover deterministic project-state and graph behavior. Scientific dependency inference, automatic recomputation/manuscript reconciliation, complete citation authenticity resolution and runtime-specific Antigravity/OpenCode adapters remain future work. The framework is not yet a fully autonomous or production-validated end-to-end manuscript system.

## License

No license has been selected. Until a license is added, default copyright rules apply; do not assume the contents may be reused or redistributed.
