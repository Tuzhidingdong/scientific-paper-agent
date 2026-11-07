# Scientific Manuscript Automation Framework (SMAF)

**A long-lived, evidence-governed workspace for interactive scientific manuscript development.**

SMAF supports many rounds of data intake, analysis, writing, correction, evidence replacement, independent review and journal preparation. It is not a one-shot "give it data and submit a paper" generator, nor an autonomous research-execution system.

> **Core principle: report the research that was actually done; never invent research that was not done.**

## Project-first working model

A manuscript is a persistent project. Each user interaction becomes a scoped Change Request. The author selects the images, datasets and other evidence to consider. SMAF reuses saved asset interpretations, then collaborates with the author on an evidence-linked argument and figure/panel plan. Only after the author approves that logic blueprint does figure production and prose writing begin. The default is incremental work:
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

## Governance

SMAF separates project/task governance, data governance and academic quality. Its framework-wide academic baseline is in docs/academic_baseline.md.

**Figure appearance is governed separately by [the SMAF Scientific Figure Standard](docs/scientific_figure_standard.md).** It defines a common Nature-informed, cross-publisher default for typography, colours, dimensions, line work, resolution and export. Matplotlib workers must use [the shared publication style](styles/smaf_publication.mplstyle); per-figure style improvisation is not allowed. Worker C checks official journal-specific overrides before final submission.

## Executable local commands

Install with python -m pip install -e ".[dev,validation]":

- smaf-change create|show|list|transition|snapshot — project snapshots and scoped request lifecycle.
- smaf-dependency add-node|add-edge|remove-edge|mark-current|status — explicit dependency graph.
- smaf-impact — deterministic STALE propagation to reachable downstream nodes.
- smaf-register-data, smaf-data-status and smaf-data-decide — immutable data intake and decision history.
- smaf-blueprint propose|show|list|status|approve|request-changes — source-linked paper outline and author approval.
- smaf-interpretation record|show|list|status — persist and reuse model-assisted interpretations.
- smaf-inventory — file inventory, SHA-256 and conservative format hints.
- smaf-audit-submission — existing submission-package mechanical checks.
- smaf-bridge prepare|inspect|complete|collect — low-overhead task/result protocol.

The figure style is a reusable Matplotlib profile; it does not yet constitute a standalone plotting engine or an automatic visual-layout validator. See docs/scientific_figure_standard.md for the required workflow and quality-control checklist.

## Repository layout

- .agents/skills/ — project management, manuscript logic design, scientific data ingestion, analysis/writing and review skills.
- agents/ — role definitions.
- workflows/ — request-scoped manuscript project workflow.
- schemas/ — contracts for project, data, change requests, handoffs, evidence, claims, review, compliance and tool/format registries.
- integrations/ — third-party tool and file-format routing registries.
- src/smaf/project/ — append-only data registry, project snapshots, Change Requests and dependency graph.
- src/smaf/runtime/ — immutable task/result handoff protocol.
- src/smaf/ingestion/ — deterministic inventory, SHA-256 cache and optional reader wrapper.
- styles/ — shared plotting style profiles.
- publisher_guides/ — curated official publisher guidance and journal profiles.
- templates/ — project, task, data and academic-baseline templates.
- tests/ — schema and workflow tests.
- docs/ — architecture, project workflow, data governance, academic baseline and figure standard.

Research projects, private data and manuscript materials should live in separate project workspaces/repositories, not in this reusable framework repository.

## Status

SMAF v0.7 provides append-only data and interpretation registries, project Change Requests/snapshots, explicit dependency tracking, approved manuscript blueprints and a filesystem runtime handoff protocol. The Nature-informed Scientific Figure Standard v1.0 and shared Matplotlib style profile establish consistent appearance rules. A standalone plotting engine and automatic visual-layout validation remain future work; workers must follow the documented style and preserve figure provenance.

## License

No license has been selected. Until a license is added, default copyright rules apply; do not assume the contents may be reused or redistributed.
