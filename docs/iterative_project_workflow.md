# Iterative Manuscript Writing Workflow

## Principle

A manuscript is a long-lived project. A user may start or resume work at any point: one figure-linked discussion, one paragraph, a section, a new literature question, an integration of results, a whole-paper restructure, review or DOCX formatting. There is no mandatory one-shot sequence.

## Task modes

| Mode | Scope |
|---|---|
| DRAFT | Write a specified new passage, figure-linked discussion, section or full manuscript |
| REVISE | Change an existing passage, claim, caption or section |
| INTEGRATE | Incorporate new author-supplied results, figures, methods or verified literature |
| RESTRUCTURE | Change the argument, research story, section sequence or claim hierarchy |
| LITERATURE_RESEARCH | Find and verify sources for the current research question or claim |
| REVIEW | Check scientific logic, evidence, citations and contradictions |
| FORMAT | Generate/audit DOCX using the selected format profile |

## Per-task execution

1. Resume the project manifest, latest snapshot, manuscript version, Change Request history and relevant dependency graph.
2. Convert the user's request into a bounded Change Request. Preserve the user's exact target and no-touch constraints.
3. Read only the manuscript passages and author materials relevant to this task. Reuse existing verified source records.
4. Search literature when the task requires new background, comparison, mechanisms, novelty, freshness or support for a new/unverified claim. Routine edits do not repeat unchanged searches.
5. Verify reference metadata and inspect original source content for material claims. Keep metadata verification separate from claim-support verification.
6. Prepare a task-level argument plan. Require a whole-manuscript blueprint and explicit author approval only for a new full manuscript or a major author-requested argument restructure. A bounded Figure 3 or Figure 4 task can start without a global blueprint.
7. Worker A writes or revises only the requested scope. Worker B may be invoked only when requested or when the risk policy identifies a high-risk task. Worker B is report-only and model independence is stated only when the host exposes it.
8. Run deterministic checks and semantic checks affected by the change. Mark genuine dependants STALE and update only affected downstream passages after checking them.
9. Generate or update DOCX through the common formatter and selected profile. Do not overwrite source manuscripts or author image files.
10. Record outputs, source/claim IDs, checks, stale dependencies, unresolved questions and author decisions.

## Literature workflow

- Use Tavily Search for discovery and Tavily Extract for selected accessible source URLs.
- Cross-check DOI and bibliographic metadata with Crossref and OpenAlex; inspect the publisher record or a legitimate repository copy.
- Distinguish DISCOVERED, METADATA_VERIFIED, FULLTEXT_ACCESSED, CLAIM_VERIFIED, PARTIALLY_VERIFIED, NOT_ACCESSIBLE, CONFLICTED, CORRECTED and RETRACTED.
- Do not assume Crossref absence means a DOI is fake, and do not assume an index's presence or citation count proves quality.
- Record what was accessed (full text, abstract, metadata or snippet) and the exact source locator inspected.
- For direct mechanism, numerical, methods or novelty claims, an abstract or search snippet is insufficient.

## Blueprint policy

blueprint_policy=required for initial full-paper development or substantial argument restructuring. Worker A prepares a planning-only, source-linked blueprint; the author explicitly approves it before broad prose drafting.

blueprint_policy=not_required for bounded local writing and revision when the current argument remains valid. Do not force the author through a new global planning cycle for every figure or paragraph.

## Non-goals

Do not execute new experiments/calculations/model training or autonomous broad data analysis. Do not generate, plot, compose, crop, retouch, recolour or otherwise modify figures. Do not automatically submit. Do not make page-by-page PDF rendering mandatory.
