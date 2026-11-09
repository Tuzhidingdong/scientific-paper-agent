# Scientific Manuscript Automation Framework (SMAF)

**A long-lived, evidence-governed workspace for interactive scientific manuscript development.**

SMAF supports many rounds of data intake, analysis, writing, correction, evidence replacement, independent review and journal preparation. It is not a one-shot "give it data and submit a paper" generator, nor an autonomous research-execution system.

> **Core principle: report the research that was actually done; never invent research that was not done.**

## Template-driven manuscript output

For GENERAL_BASELINE writing, Worker A returns structured scholarly content, not a manually formatted Word file. SMAF composes the DOCX from a versioned Word template and its semantic slot registry.

- Content schema: `schemas/manuscript_content_package.schema.json`
- Word template: `templates/manuscript_templates/general_original_research_v1.docx`
- Paired slot registry: `templates/manuscript_templates/general_original_research_v1.json`
- Design and usage: `docs/structured_manuscript_generation.md`

The DOCX is the source of formatting. The registry maps content slots to bookmarks and named styles in that DOCX; it does not duplicate typography or page-layout values. The Composer inserts content using the template's paragraph prototypes. The runtime Bridge copies the template pair into a project when needed, checks Worker A's package against the Change Request, composes the DOCX and runs output QC. The project template is not overwritten automatically. Figure/table/equation insertion and journal-specific templates are later typed extensions; this increment does not change single-figure drawing or multi-panel composition rules.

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

## Architecture governance

SMAF uses a **human-designed, static architecture**. Runtime Agents do not divide work, choose their own collaborators or create workflow routes. Component ownership, task routes and rule authority are fixed in machine-readable registries and checked by CI:

- [Architecture Governance](docs/architecture_governance.md)
- [Component Registry](architecture/component_registry.yaml)
- [Task Workflow Registry](architecture/task_workflow_registry.yaml)
- [Rule Authority Registry](policies/rule_authority.yaml)

Each Change Request type maps to a predefined route. Agent autonomy is limited to scientific/semantic decisions declared in the relevant contract. The registries distinguish implemented, partially enforced, legacy and planned capabilities; a design declaration is not evidence of runtime enforcement.

## Architecture

| Role | Responsibility |
|---|---|
| **Antigravity** | Project state, Change Requests, scope, orchestration, dependency impact, snapshots and author-approval gates |
| **OpenCode** | Deterministic local data operations, parsers, batch processing, conversions, figures and bounded coding tasks |
| **Worker A — Scientific Analyst & Writer** | Continuous analysis, literature synthesis, scientific interpretation, scoped drafting and revision; sole manuscript-content writer |
| **Worker B — Critical Reviewer** | Independent full-paper or delta scientific review; reports only |
| **Worker C — Journal Compliance Editor** | Journal-specific official formatting/submission audit when requested; reports only |
| **Python tools** | Deterministic inventory, hashes, schemas, graph updates, lifecycle events and mechanical checks |

The existing Worker Manager remains the execution backend. SMAF does not create a parallel job/session database. Agent responsibilities and routing are fixed by the architecture registries, not negotiated by Agents.

## Communication and runtime routing

The local smaf-bridge creates immutable task and result packets in the shared project workspace. The default cost policy is reference-only: no chat-history transfer, no inline copies of large files, one bounded task packet and one result packet.

Three lanes balance latency and reasoning cost:
- deterministic_local: OpenCode/Python, no model and no Worker Manager.
- direct_agent: bounded OpenCode agent reasoning, one direct handoff, no Worker Manager.
- model_worker: Worker A/B/C through the existing Worker Manager.

The bridge verifies request/worker correlation, file containment, output hashes and role permissions. Actual input/output and cache-read/cache-write token usage is recorded only when available, with provider counters kept separate. See docs/runtime_bridge.md and runtime/bridge_profile.example.json.

## Three independent governance layers

### 1. Project and task governance
The local smaf-change utility creates an immutable metadata snapshot and Change Request record. Request lifecycle/result changes are append-only events. The smaf-dependency utility maintains typed nodes and directed edges; smaf-impact marks only registered downstream dependants STALE. Incorrect edges are retired through append-only tombstone events.

Snapshots record the project-manifest hash, explicitly supplied manuscript-file hashes, registered artifact IDs, a data-registry fingerprint and a dependency-log fingerprint. They are metadata anchors, not full project backups or rollback archives.

### 2. Data governance
Every user-supplied file is preserved as an immutable original_as_received artifact, whether it is an instrument raw file or a previously processed author file. Scientific source class, custody class, quality, analysis eligibility and manuscript-use status are separate.

Failed, suspect, duplicated and unused data remain in the project record. The agent may flag concerns but cannot silently discard data. Exclusion requires an author decision or a pre-approved study rule, with reason and provenance retained.

The append-only local artifact registry is implemented through smaf-register-data, smaf-data-status and smaf-data-decide. It copies source files, verifies hashes, detects exact duplicates and preserves decision history. Data registration does not automatically infer or create scientific dependency links.

### 3. Core academic baseline and journal rules
SMAF has a framework-wide academic integrity baseline in docs/academic_baseline.md and a default cross-publisher manuscript preparation standard in docs/cross_publisher_manuscript_baseline.md. When no target journal is specified, Worker A uses the latter in GENERAL_BASELINE mode rather than waiting for publisher selection. It defines portable default structure, title/abstract/keywords, section logic, references workflow, SI, declarations and file packaging; it is not presented as universal journal compliance. It requires authentic and independently verifiable references, complete available bibliographic metadata, correct in-text citation/reference correspondence, truthful and reproducible Methods, data and figure provenance, accurate statistics/units, transparent data exclusions and evidence-proportionate claims.

**Author/title-page metadata is governed by [the SMAF Author and Front-Matter Standard](docs/author_and_front_matter_standard.md) and its canonical [JSON Schema](schemas/manuscript_metadata.schema.json) and [YAML template](templates/manuscript_metadata.yaml).** It preserves author-confirmed facts and applies exact journal-specific rules. **Manuscript text appearance is governed by [the SMAF Manuscript Formatting Standard](docs/manuscript_formatting_standard.md)** (Times New Roman 12 pt black; double-spaced prose; single-spaced captions/references; A4/one-column; fixed named paragraph styles; three heading levels; line/page numbering; in-text figure/caption pairing and DOCX QC). **Figure appearance is governed separately by [the SMAF Scientific Figure Standard](docs/scientific_figure_standard.md).** It defines a common Nature-informed, cross-publisher default for typography, colours, dimensions, line work, resolution and export. Matplotlib workers must use [the shared publication style](styles/smaf_publication.mplstyle); per-figure style improvisation is not allowed. Worker C checks official journal-specific overrides before final submission.

Study-design-specific requirements (ethics, consent, permits, clinical registration, biosafety, specialised reporting) apply conditionally. Worker C separately checks journal-dependent styles and submission rules such as word limits, citation formatting, artwork specifications, headings, file types and upload forms. Journal style cannot waive the core academic baseline.

## Executable local commands

Install with python -m pip install -e ".[dev,validation,manuscript]":

- smaf-audit-submission — existing submission-package mechanical checks.
- smaf-inventory — file inventory, SHA-256 and conservative format hints.
- smaf-register-data, smaf-data-status and smaf-data-decide — immutable data intake and decision history.
- smaf-change create|show|list|transition|snapshot — project snapshots and scoped request lifecycle.
- smaf-blueprint propose|show|list|status|approve|request-changes — source-linked paper outline, artifact/method/figure mapping and append-only author approval.
- smaf-interpretation record|show|list|status — persist and reuse model-assisted image/document interpretations without repeating the model call.
- smaf-dependency add-node|add-edge|remove-edge|mark-current|status — explicit dependency graph.
- smaf-impact — deterministic STALE propagation to reachable downstream nodes.
- smaf-bridge prepare|inspect|complete|collect — low-overhead task/result protocol between Antigravity, OpenCode and Workers.
- smaf-figure-policy resolve — validate a structured FigureSpec and persist one immutable effective figure-policy snapshot from the canonical baseline and a journal override authenticated by a completed Worker C handoff/compliance report with matching passing rule values. A self-declared VERIFIED JSON is rejected. This resolves policy only; it does not yet render or compose the figure.
- smaf-figure-render — execute a validated FigureSpec and immutable policy snapshot through the deterministic Panel Renderer/Figure Composer, export through the audited QC path, and return the runner script, policy record, QC report and figure files as the reproducibility bundle.
- smaf-figure-qc — validate and export publication figures against the SMAF house standard.
- smaf-manuscript-template — generate the baseline Word style seed.
- smaf-manuscript-structured-template — generate a DOCX template with semantic slot bookmarks and a paired JSON registry.
- smaf-manuscript-compose — compose structured scholarly content using the supplied template's styles and layout.
- smaf-manuscript-normalize — optional utility for normalising an external DOCX; it is not part of the structured manuscript production path.
- smaf-manuscript-content-qc — check the declared academic document class and reject known internal production/audit material; Figure-and-caption and Table-and-caption classes enforce narrow document structure.
- smaf-manuscript-qc — mechanically audit DOCX fonts, colour, spacing, margins, line/page numbering, heading hierarchy and figure/caption placement.
- smaf-manuscript-insert-figure — insert a QC-passed figure after its first in-text citation and keep it with its caption.
- smaf-reference-verify — compare registered DOI metadata with Crossref using a 30-day local cache; writes an audit report and never edits Reference records.
- smaf-review-register — validate Worker B's report and persist an immutable REV record with Claim/EVD/REF/ART scope, report hashes and reviewed_by graph edges.
- smaf-review-validate — re-validate Worker B's per-Claim literature assessments against immutable Claim/EVD/REF/ART records, source hashes, excerpts and locators; reports structure, not scientific validity.

The author and front-matter standard covers title, author order/names, affiliations, author markers and notes, corresponding authors, ORCID and author declarations. The canonical metadata record is separate from journal-specific display rules; Worker C must check the exact journal and article type against current official instructions. The template contains placeholders only and must never be treated as real author information.\n\nThe manuscript formatter generates editable DOCX drafts and mechanically audits formatting; it does not replace visual review or the exact journal template. The figure style is a reusable Matplotlib profile; it does not yet constitute a standalone plotting engine or an automatic visual-layout validator. See docs/scientific_figure_standard.md for the required workflow and quality-control checklist.



### Manuscript DOCX content and typography contract

Every Worker A Word manuscript output must declare the article type, document class and exact requested academic-paper components in its Change Request. The contract is persisted and pinned into the handoff; writing tasks without a declared component list are blocked. Full manuscripts follow an article-type-appropriate structure (original research is normally IMRAD-based; other article types differ). Partial documents contain only their requested components. Internal QC reports, provenance certificates, artifact IDs, hashes, source paths, exported-file inventories and Worker execution summaries remain separate audit records and are never manuscript text.

For example, a new Word file containing Figure 4 and its caption only is created with:

~~~powershell
smaf-change create --project-root . --request "Create Figure 4 and its caption in a new Word file only." --task-type update_figure_table --figure-table-id "Figure 4" --document-class figure_and_caption --article-type original_research --manuscript-component figure_and_caption --exclude-manuscript-component "Results prose" --exclude-manuscript-component "Methods subsection" --exclude-manuscript-component "QC certificate"
~~~

The Composer uses the Word template as the source of styles and layout. Deterministic DOCX QC checks the composed file against the declared baseline; it does not reformat content after insertion. The optional normalizer is reserved for external documents. See [the Manuscript Content Contract](docs/manuscript_content_contract.md) and [the manuscript formatting baseline](docs/manuscript_formatting_standard.md). Mechanical checks do not determine scientific validity or replace rendered-page inspection.

## Scientific data ingestion

The deterministic ingestion foundation includes:
- smaf-inventory for file inventory, SHA-256 and conservative format hints;
- a content-addressed extraction cache;
- an optional, shell-free OpenReadout CLI wrapper with JSON and JSONL batch support;
- tool and format registries with tool-selection and validation policies;
- scientific-data-ingestion Skill.

External readers remain optional and are not installed automatically. The existence of a format in the registry is not a claim that it has been sample-validated. Origin is not required; Quantized is only a candidate clean-room route for .opj/.opju.

## Repository layout

- .agents/skills/ — project management, manuscript logic design, scientific data ingestion, analysis/writing and review skills.
- agents/ — role definitions.
- architecture/ — design-time component and task workflow registries.\n- policies/ — rule authority and conflict-resolution registry.\n- workflows/ — descriptive end-to-end manuscript lifecycle reference.
- schemas/ — contracts for project, data, change requests, handoffs, evidence, claims, review, compliance and tool/format registries.
- integrations/ — third-party tool and file-format routing registries.
- src/smaf/project/ — append-only data registry, project snapshots, Change Requests and dependency graph.
- src/smaf/runtime/ — immutable task/result handoff protocol.
- src/smaf/ingestion/ — deterministic inventory, SHA-256 cache and optional OpenReadout wrapper.
- styles/ — shared plotting style profiles.
- publisher_guides/ — curated official publisher guidance and journal profiles.
- templates/ — project, task, data and academic-baseline templates.
- tests/ — schema, data-registry, project-state, dependency-graph and runtime-bridge tests.
- docs/ — architecture, project workflow, data governance, academic baseline, strict manuscript formatting and figure standard.

Research projects, private data and manuscript materials should live in separate project workspaces/repositories, not in this reusable framework repository.

## Status

SMAF v0.7 adds an append-only model-assisted interpretation registry keyed by source hash, interpretation type, model, prompt and schema version; exact duplicate interpretations are rejected. The dedicated manuscript-logic-design Skill defines author-selected asset scope, interpretation reuse, readable figure/panel reasoning and iterative blueprint revision. SMAF v0.7 retains the v0.6 append-only data registry, Change Request/snapshot manager, explicit dependency graph and a filesystem runtime handoff protocol with role-aware result validation. Three execution lanes separate deterministic local work, direct OpenCode agent work and Worker A/B/C jobs. The bridge does not launch processes or replace the existing Worker Manager. Manuscript blueprint proposals account for every registered artifact, record proposed methods/figure/story mappings and require an explicit author approval before Worker A writing handoffs. Each approved Blueprint pins a byte-level ART snapshot (source path, size, SHA-256, custody/source class, author-selected status and ART registry-record hash); approval, Worker dispatch/collection, manuscript integration and direct Figure/Passage/Reference registration revalidate that snapshot and fail closed on changed or missing inputs. The bridge pins the approved blueprint ID/version and rejects dispatch/collection against a missing, superseded or stale approval. Scientific dependency inference, automatic recomputation/manuscript reconciliation, multi-registry citation authenticity and source-to-claim support verification remain future work. SMAF includes an optional cached Crossref DOI metadata comparison for registered References; it does not replace original-source review. The framework is not yet a fully autonomous or production-validated end-to-end manuscript system.

The Manuscript Formatting Standard v1.1 adds a strict Times New Roman 12 pt black DOCX working-template profile, explicit black Title/Heading/Hyperlink styles and no theme borders, double-spaced body text, single-spaced captions/references, first-citation figure placement and mechanical formatting QC and first-citation Figure placement with image/caption pagination constraints. The Author and Front-Matter Compliance Standard v1.0 defines canonical author/title/affiliation metadata, publisher-aware profiles and strict no-invention rules. The Cross-Publisher Manuscript Preparation Baseline v1.0 defines default writing and preparation rules when no publisher/journal is named; exact journal instructions override it when later selected. Its schema and template support consistent generation and journal-specific validation. The Scientific Figure and Table Standard v1.1 defines strict Arial 7 pt black text (8 pt bold panel labels), 61/89/183 mm width profiles, 230 mm house height limit, no in-plot title by default, Wong series colours, and mandatory PDF/SVG/TIFF/PNG deliverables. The Matplotlib QC/export module enforces deterministic appearance checks and retains provenance; the runtime bridge rejects figure outputs without passing QC evidence, while human visual review remains mandatory. Install it with the optional plotting extra and follow docs/scientific_figure_qc.md for the export workflow.

Rendered-page review is deliberately **opt-in and risk-scheduled**, not a prerequisite for every DOCX task. The conditional manuscript workflow stage can render selected DOCX files through LibreOffice/Poppler into a hash-bound PDF and per-page PNG bundle, then bind author visual review to that exact report. Routine wording-only edits can skip the stage with structured condition evidence; substantial figure/table/layout changes, unresolved pagination risks or an explicit author request can trigger it. Rendering and author visual approval are recorded separately. See [Optional Rendered-Page Review](docs/rendered_page_review.md).

## License

No license has been selected. Until a license is added, default copyright rules apply; do not assume the contents may be reused or redistributed.

### Persistent manuscript claim/evidence and citation records
See [Append-only manuscript claim and evidence records](docs/manuscript_claim_evidence_registry.md) for Schema-validated immutable CLM/EVD/FIG/TXT/REF records and final-gate verification. See [Reference metadata verification](docs/reference_verification.md) for the optional Crossref DOI audit and its trust boundaries.

### Structured manuscript evidence integration
See [the evidence integration contract](docs/structured_manuscript_evidence_integration.md) for the companion provenance sidecar and automatic Bridge registration.


### Explicit Worker Manager dispatch and execution receipts
See [Worker Manager Dispatch and Execution Receipts](docs/worker_manager_dispatch.md) for the no-start preview, explicit author approval, host-only start/wait, pre-collection execution receipt, and actual token usage audit. Protocol 1.2 Worker A/B/C `model_worker` results are mechanically blocked by `smaf-bridge collect` unless the exact plan/author-approval/execution-receipt/Bridge-result hash chain verifies. The `smaf-worker-manager-plan usage --project-root <project>` command aggregates only SHA-256-verified execution receipts, reports cache counters separately, summarizes elapsed time/output throughput, and distinguishes host execution states from Bridge task outcomes. Its machine-readable output contract is defined by [the Worker usage report schema](schemas/worker_manager_usage_report.schema.json).

### Literature source-to-claim review
See [Literature source-to-claim review](docs/literature_source_review.md) for Worker B's claim-by-claim assessments, immutable Review registration and deterministic re-validation.
