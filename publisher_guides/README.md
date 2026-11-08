# Official Publisher & Journal Guidelines Knowledge Base

This directory is Worker C's maintained reference base for **non-scientific journal submission compliance**. It records official publisher and journal instructions, their scope, and structured summaries. The exact journal, article type, and submission stage always control an audit.

## What is in this knowledge base

- source_registry.yaml: canonical catalog of official source pages and verification state.
- policy_matrix.md: cross-publisher comparison of major policy areas. It is a navigation aid, not a universal rule set.
- worker_c_playbook.md: operational procedure for discovering, verifying, applying, and auditing requirements.
- publisher directories: publisher-level source summaries and caveats.
- journals/: journal-level profiles with requirements, official source locations, and verification limitations.

## Verification states

- VERIFIED_OFFICIAL_LIVE: official source was directly accessible and its content was inspected on 2026-11-06.
- VERIFIED_OFFICIAL_INDEXED_RECHECK_REQUIRED: official publisher page or official search-indexed content was identified, but direct access was restricted or incomplete. Re-open the source before applying any exact requirement.
- PENDING_JOURNAL_SELECTION: official journal page has not yet been selected or resolved to a specific article type.
- SUPERSEDED: retained for history but replaced by a newer official source.

A source marked VERIFIED_OFFICIAL_LIVE is not permanently current. Worker C must re-check it during each real compliance audit and record a new retrieval time.

## Source hierarchy

1. Exact journal's current official Guide for Authors / Instructions for Authors for the selected article type and submission stage.
2. Current official publisher-wide policies that apply to that journal.
3. Official submission-system instructions and forms for that journal.
4. Secondary sources are discovery aids only and cannot override an official source.

If two official sources conflict, record the conflict and request clarification. Never silently choose whichever rule is easier.

## Copyright and storage

This repository stores official URLs, metadata, structured summaries, and short operational notes. It does not redistribute complete publisher PDFs or copy entire copyrighted guides. Store a local snapshot only where license terms and access permissions allow it. For a permitted snapshot, record its SHA-256, retrieval date, and local path.

## Important limitation of the initial corpus

The initial corpus covers seven major scholarly publishers and five representative journal profiles. It is a maintained starting set, not an exhaustive index of every journal. Several publisher websites restrict automated access; affected sources are explicitly marked for live re-check. A profile never replaces the current official guide at the time of submission. AI policy links are retained for the human author's reference only; AI-use classification and disclosure decisions are expressly outside Worker C's audit.


## Optional bibliographic metadata audit

SMAF's deterministic `smaf-reference-verify` command checks DOI-bearing persistent Reference records against Crossref and writes a field-level JSON report. It uses a project-local 30-day response cache and sequential requests. It does not modify manuscript records, judge scientific claims, or replace original-source review. See [the Reference metadata verification guide](../docs/reference_verification.md) for command examples and result interpretation.
