---
name: journal-compliance
description: Audit a manuscript and all submission files against current official requirements for a selected journal, article type, and submission stage.
---

# Journal Submission Compliance

Use this skill only for non-scientific submission compliance. Scientific validity is Worker B's responsibility.

## Knowledge base
Start with:
- publisher_guides/README.md
- publisher_guides/source_registry.yaml
- publisher_guides/policy_matrix.md
- publisher_guides/worker_c_playbook.md
- publisher_guides/<publisher>/README.md
- publisher_guides/journals/<journal_slug>/journal_profile.yaml, if available

These are starting references, not substitutes for live verification. A source marked VERIFIED_OFFICIAL_INDEXED_RECHECK_REQUIRED must be opened directly before applying exact requirements. Re-check even previously live-verified sources during the actual audit.

## Before auditing
1. Confirm exact journal, official journal URL, article type, and submission stage.
2. Retrieve the current official journal Guide for Authors and applicable publisher-wide policies.
3. Record official URLs, retrieval timestamps, effective/version dates, source scope, applicability, and hashes for permitted local snapshots.
4. Resolve conflicting sources by reporting the conflict; never guess.
5. Build a requirement checklist based on the actual source, not a generic publisher template.

## Audit categories
- manuscript structure, order, word limits, abstract, keywords, headings, references, and footnotes;
- title page, author/affiliation metadata, corresponding author, and blinded-review requirements;
- figures, tables, schemes, graphical abstract, highlights, captions, dimensions, resolution, formats, and artwork rules;
- Supporting Information and supplementary media;
- cover letter, submission forms, reviewer suggestions/exclusions, checklists, and permissions;
- funding, conflicts, contributions, data availability, ethics, consent, acknowledgements, and AI-use disclosures where required;
- file inventory, filenames, formats, size limits, manuscript-to-file consistency, and submission metadata;
- file integrity, rendering/compilation, fonts, symbols, links, and cross-references.

## Requirement and result states
Requirement class: MANDATORY, CONDITIONAL, OPTIONAL, NOT_APPLICABLE, UNKNOWN.
Check result: PASS, FAIL, NEEDS_AUTHOR_INPUT, NOT_APPLICABLE, UNKNOWN.
If a conditional requirement's applicability is unknown, use NEEDS_AUTHOR_INPUT. Every FAIL needs the official source location, affected file, severity, and remediation. Distinguish publisher-wide from journal-specific sources.

## Critical safeguards
- There is no universal publisher-independent AI disclosure statement. Determine how AI was actually used and apply current journal/publisher wording and placement.
- Do not apply one journal's numeric word, dpi, dimension, file-size, or section limits to another journal.
- Free Format does not remove ethics, declarations, permissions, blinding, or technical upload requirements unless the journal explicitly says so.
- Do not infer a mandatory file from another journal or publisher.
- Do not edit manuscript files or judge scientific claims. Worker A owns all modifications.
- Do not bulk-download or commit copyrighted publisher guides by default. Save official URLs, structured summaries, dates, and hashes of permitted snapshots only.
- A compliance pass is not a guarantee of editorial acceptance.

## Output and re-audit
Produce a compliance report with a source register, exact rule locations, applicability, check results, severity, affected file, author inputs, and package version/hash. After Worker A revises, re-audit changed files and all dependent files. Never carry a PASS forward across a changed file or changed rule.
