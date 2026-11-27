# Scientific Manuscript Automation Framework (SMAF)

**A task-driven, evidence-governed agent for scientific manuscript writing and literature research.**

SMAF retrieves and verifies scholarly literature, interprets research results already completed by the author, and writes or revises a rigorous natural-science manuscript. It supports work that starts at any point—such as drafting the discussion for Figure 3, revising Figure 4, rewriting the Introduction, integrating new results, reviewing the entire argument or formatting a Word document.

> **Core rule: write only what the author's research and verified sources support. Never invent research, methods, results or references.**

## Scope

SMAF is responsible for:
- task-driven manuscript drafting, revision, integration, restructuring and review;
- autonomous discovery and verification of relevant scholarly literature;
- linking important claims to author evidence and inspected literature locations;
- checking cross-section facts, claim strength, references and argument continuity;
- generating consistent, editable DOCX documents from a named format profile.

SMAF is not an experimental/computational research platform, broad scientific data-analysis platform, figure-production tool or automatic submission system. It does not execute new experiments, DFT/MD calculations, model training or broad analysis pipelines. **All figures are supplied by the author.** SMAF only inserts supplied image files and manages figure numbering, captions and in-text references; it never creates or modifies figure image content.

## Task-driven workflow

| Task mode | Typical request |
|---|---|
| DRAFT | Write a Figure 3 discussion or a requested section |
| REVISE | Modify Figure 4 interpretation or one paragraph |
| INTEGRATE | Incorporate new author results, figures or references |
| RESTRUCTURE | Reconsider the whole-paper argument or section order |
| LITERATURE_RESEARCH | Find and verify sources for a question or claim |
| REVIEW | Audit local or full-paper logic, evidence and consistency |
| FORMAT | Produce or update a DOCX with the selected profile |

A local task does not need a whole-paper blueprint. A new full manuscript or major argument restructure requires a source-linked blueprint and explicit author approval. The scope of the user's request determines the scope of work; unaffected sections remain untouched.

## Architecture

| Component | Responsibility |
|---|---|
| Antigravity | Project state, Change Requests, scope, orchestration, dependency impact and author approvals |
| OpenCode/Python | Deterministic file operations, metadata comparison, schema checks, dependency changes and DOCX formatting |
| Worker A | Sole manuscript-content writer; literature research and interpretation of supplied completed results |
| Worker B | Optional independent second-model reviewer; report only, invoked on request or high-risk tasks |
| Worker C | Optional journal-format compliance audit; report only |
| Tavily | Scholarly web discovery and accessible page extraction; not bibliographic or claim-support authority |
| Crossref/OpenAlex | Scholarly metadata discovery and cross-checking |
| Publisher/repository source | Version, publication status and source-content inspection |

The existing Worker Manager is the only worker execution backend. SMAF does not add a parallel scheduler or job/session database. Worker B is not silently started; model identity and independence status are reported only when exposed by the host runtime. Model agreement is never treated as scientific proof.

## Literature verification

Tavily is used to discover relevant scholarly and publisher sources and to extract accessible pages. Crossref and OpenAlex provide complementary scholarly metadata. The publisher record or a legitimate repository copy is used to inspect the actual source where claims depend on detailed mechanisms, values, conditions or novelty.

A metadata match is not proof that a paper supports a claim. A search snippet or abstract is not full-text verification. Every material literature claim should map to a source location and a support classification: direct, indirect/contextual, contradictory or not assessed. A DOI not found by one registry is not automatically declared fake.

See docs/literature_research.md.

## Academic style editing

The canonical `.agents/skills/manuscript-writing/SKILL.md` includes an in-session academic style-editing pass for prose newly drafted or materially revised by Worker A. It adapts Academic Humanizer 0.3.3 (upstream commit `94b88b23703bed7df507acae7d6d5876209a0cdf`) for scientific writing while preserving the author's voice, scientific meaning, claim/evidence strength, citation coverage, and disclosure obligations. It adds no second runtime Skill, worker, or model session. See [the upstream attribution and adaptation record](docs/academic-style-editing/UPSTREAM.md).

## Evidence and project integrity

- project/state.py manages immutable Change Requests, append-only lifecycle events and project snapshots.
- project/dependencies.py stores explicit upstream/downstream relationships and propagates STALE status.
- project/registry.py preserves author-supplied source files and data decisions.
- literature/registry.py keeps append-only literature search and reference-audit records.
- Evidence and Claim records distinguish author observations, derived results, literature facts, interpretations and hypotheses.
- Local snapshots include the literature registry fingerprint; the snapshot is a metadata anchor, not a full project backup.

## Word generation

DOCX generation uses a shared formatter and JSON format profile. The default is GENERAL_BASELINE; a journal-specific profile must be based on current official author instructions and records its source URL and retrieval date. Mechanical QC reports formatting deviations but does not certify scientific validity or guarantee final pagination. Visual page inspection is optional and risk-based.

See docs/manuscript_formatting_standard.md.

## Install

Use the Python environment that runs the SMAF local commands:

    python -m pip install -e ".[dev,validation,manuscript]"

Tavily is optional for runtime calls but requires TAVILY_API_KEY. CROSSREF_MAILTO and OPENALEX_API_KEY are optional. Keep all credentials in environment variables or the host secret manager; never commit keys.

## Available commands

- smaf-change — create/show/list/transition/snapshot for scoped project requests.
- smaf-blueprint — prepare and record author-approved whole-paper plans.
- smaf-dependency / smaf-impact — explicit dependency graph and STALE propagation.
- smaf-register-data, smaf-data-status, smaf-data-decide — preserve and govern author-supplied files.
- smaf-bridge — bounded, hash-verified task/result packets through the existing worker runtime.
- smaf-literature-search — Tavily, Crossref or OpenAlex discovery; optionally persist results to a manuscript project.
- smaf-literature-extract — extract selected publisher/repository URLs with Tavily; preserve partial extraction failures.
- smaf-reference-verify — compare a supplied citation with Crossref/OpenAlex metadata; optionally persist the audit.
- smaf-claim-reference-link — append an inspected claim-to-source support assessment.
- smaf-docx-build — assemble the complete Markdown manuscript and author-supplied Figure manifest into an editable DOCX.
- smaf-docx-template — create a blank DOCX from the general or a custom JSON format profile.
- smaf-docx-qc — audit a DOCX against the selected profile.
- smaf-insert-figure — insert an author-supplied image after its first in-text citation without modifying the image or source manuscript.

Examples:

    smaf-literature-search "zinc battery electrolyte additive interface" --provider tavily --limit 10
    smaf-literature-extract "https://publisher.example/article" --project-root "E:\\Research\\Paper1" --request-id CR-001
    smaf-reference-verify --doi "10.xxxx/example" --title "Article title" --year 2024 --project-root "E:\Research\Paper1"
    smaf-docx-template "E:\Research\Paper1\manuscript.docx"
    smaf-docx-qc "E:\Research\Paper1\manuscript.docx"

## Development status

The manuscript-writing foundation is being developed on feat/manuscript-writing-agent-foundation. Existing project-state, dependency, data-custody and Worker Manager bridge foundations are retained. The older Figure Production implementation from PR #9 is not part of this product scope. Do not merge or treat the branch as release-ready until its full CI run and regression suite pass.

## Safety boundaries

- No manuscript submission without explicit author instruction and final approval.
- No automated author, funding, ethics or disclosure fabrication.
- No silent data exclusion.
- No overwrite of original supplied files or source manuscript by default.
- No unverified reference or unsupported scientific claim silently marked PASS.
