# SMAF v0.7 — Task-Driven Manuscript Writing Architecture

## 1. Product boundary

SMAF writes and maintains natural-science manuscripts from research already completed by the author. It must retrieve and verify the scholarly literature required by the current writing task. It may read and interpret author-supplied experimental, computational and machine-learning results.

SMAF does not execute experiments, DFT/MD simulations, model training, broad autonomous data analysis, figure generation/modification or automatic submission. All figures are author-supplied; supported operations are insertion into DOCX, numbering, captions and cross-references.

## 2. Task-driven entry

Each user request creates a scoped Change Request. Supported modes are DRAFT, REVISE, INTEGRATE, RESTRUCTURE, LITERATURE_RESEARCH, REVIEW and FORMAT. A request may start with any named figure/section/claim; it is not required to complete intake or write the paper in a fixed order.

The task scope controls context retrieval, literature search, independent review, deterministic checks and change impact. Local tasks must not rewrite unrelated content or trigger a global audit by default.

The orchestrator also records a separate `template_scope` in the Change Request execution policy: `figure_caption_only`, `selected_sections_only`, `full_manuscript`, `artifact_specific` or `task_minimum`. This is distinct from scientific context: the agent may read surrounding Results/Methods text to understand a figure without copying that text into the output. The default is `task_minimum`; the full manuscript scaffold is loaded only for an explicitly full-manuscript request. The value is propagated unchanged through the runtime handoff.

A source-linked whole-manuscript blueprint is required for a new full manuscript or major argument restructure. It is not required for a bounded Figure/section/paragraph task when the existing argument plan remains valid. This is recorded as blueprint_policy=required|not_required in the Change Request. Legacy handoffs without the field retain fail-closed behaviour.

## 3. Roles and independence

- **Antigravity:** project state, scope, dependency semantics, approvals and integration.
- **Worker A:** sole manuscript-content writer and literature researcher; reads/interprets supplied completed results, discovers/verifies literature and edits only assigned scope.
- **Worker B:** optional, independent, report-only scientific reviewer. Invoke on request or high-risk tasks. Prefer a distinct model family/provider; report independence as unconfirmed if the runtime cannot verify distinct identity. Never use majority vote as scientific authority.
- **Worker C:** optional journal-format/author-guide audit, report only; no scientific-content edits or AI-use/disclosure decision.
- **OpenCode/Python:** deterministic project, registry, DOI metadata comparison, schema, DOCX and dependency operations.
- **Existing Worker Manager:** only Worker A/B/C execution backend. SMAF creates no second scheduler.

## 4. Literature and evidence

Tavily discovers scholarly, publisher and repository pages; Tavily Extract retrieves accessible page content. Crossref and OpenAlex provide complementary metadata checks and discovery. Publisher pages or legitimate repository full text are inspected for detailed findings. Each source records metadata match status, access level, publication/version signals, limitations and source locator.

Reference identity/metadata verification is distinct from claim-support verification. Search snippets, generated answers, and abstracts do not verify detailed numeric or mechanistic claims. Evidence records and Claim-to-Reference links preserve whether a source is direct, indirect/contextual, contradictory or not assessed. Registry absence is not proof that a work or DOI is fake.

Literature search and reference audits are append-only project records. Project snapshots include a literature registry fingerprint.

## 5. Project state and change impact

Existing project state, Change Request lifecycle, immutable author-material registry and dependency graph are retained. The graph is explicit and does not infer semantic edges. After an upstream claim, result, source or manuscript passage changes, only registered dependants are marked STALE. The orchestrator must report incomplete impact where dependency links are missing; a graph cannot guarantee completeness by itself.

Important numerical/methodological facts and claims must carry source and manuscript-location traceability. Keep author observations, derived facts, literature statements, interpretations and hypotheses distinct.

## 6. Word formatting

The DOCX formatter uses named styles and a JSON format profile. The general profile is a fallback. A journal-specific profile must record the official source URL, retrieval date and article type. Profiles control page geometry, margins, font family/sizes, line spacing, columns, numbering and selected style overrides.

Mechanical DOCX QC checks structure and formatting against the same selected profile. It is not a page-rendering, scientific or journal-acceptance guarantee. Inspect rendered pages only when requested or when a layout risk warrants it. The original manuscript is not overwritten by default.

## 7. Quality policy

Every important claim must trace to author evidence or inspected literature, with uncertainty and contradictory evidence preserved. A bibliographic metadata match is not proof of claim support. Model review is independent criticism, not truth arbitration. Mechanical checks should handle deterministic tasks; semantic review should be reserved for logic, interpretation and support quality.

Final reports distinguish PASS, WARNING, BLOCKED and NOT_CHECKED. Never report an unchecked area as passed.
