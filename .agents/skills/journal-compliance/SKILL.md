---
name: journal-compliance
description: Audit a manuscript and submission files against current official non-AI technical and formatting requirements for a selected journal, article type, and submission stage.
---

# Journal Submission Compliance

Use this skill only for non-scientific, non-AI submission compliance. Scientific validity is Worker B's responsibility. AI-use and AI-disclosure decisions belong exclusively to the human author and are expressly excluded from this skill.

## Knowledge base
Start with:
- publisher_guides/README.md
- publisher_guides/source_registry.yaml
- publisher_guides/policy_matrix.md
- publisher_guides/worker_c_playbook.md
- publisher_guides/<publisher>/README.md
- publisher_guides/journals/<journal_slug>/journal_profile.yaml, if available

Publisher AI-policy links may remain in the knowledge base for human reference, but Worker C must not apply them, ask questions about AI usage, or make disclosure decisions.

## Before auditing
1. Confirm exact journal, official journal URL, article type, and submission stage.
2. Retrieve the current official journal Guide for Authors and applicable publisher-wide non-AI policies.
3. Record official URLs, retrieval timestamps, effective/version dates, source scope, applicability, and hashes for permitted local snapshots.
4. Resolve conflicting sources by reporting the conflict; never guess.
5. Build a requirement checklist based on actual applicable sources, not a generic publisher template.

## Audit categories
- manuscript structure, order, word limits, abstract, keywords, headings, references, and footnotes;
- title page, author/affiliation metadata, corresponding author, and blinded-review requirements;
- figures, tables, schemes, graphical abstract, highlights, captions, dimensions, resolution, formats, and artwork rules;
- Supporting Information and supplementary media;
- cover letter, submission forms, reviewer suggestions/exclusions, checklists, and permissions;
- funding, conflicts, author contributions, data availability, research ethics, consent, acknowledgements, and other journal-required declarations, excluding AI-use/disclosure decisions;
- file inventory, filenames, formats, size limits, manuscript-to-file consistency, and submission metadata;
- file integrity, rendering, fonts, symbols, links, and cross-references.

## Explicit AI exclusion
- Do not ask which AI tools/features were used.
- Do not infer or classify whether manuscript text, data analysis, code, plots, or figures constitute AI use.
- Do not decide whether AI disclosure is required, advise whether the author should disclose, or draft disclosure wording.
- Do not include AI disclosure in the compliance checklist or status.
- Treat code-generated figures based on researcher-supplied data as ordinary figures; inspect only normal figure-format, resolution, dimensions, labels, captions, and file requirements.
- The human author decides whether and how to disclose AI. If the author supplies a declaration and explicitly requests a formatting check, check only its mechanical format/placement.
- Publisher AI-policy pages are human-reference resources only, not Worker C audit inputs.

## Requirement and result states
For applicable non-AI requirements:
Requirement class: MANDATORY, CONDITIONAL, OPTIONAL, NOT_APPLICABLE, UNKNOWN.
Check result: PASS, FAIL, NEEDS_AUTHOR_INPUT, NOT_APPLICABLE, UNKNOWN.
If a conditional requirement's applicability is unknown, use NEEDS_AUTHOR_INPUT. Every FAIL needs the official source location, affected file, severity, and remediation. Distinguish publisher-wide from journal-specific sources.

## Critical safeguards
- Never invent journal requirements or exact numeric limits.
- Do not apply one journal's numeric word, dpi, dimension, file-size, or section limits to another journal.
- Free Format does not remove non-AI ethical statements, permissions, blinding, or technical upload requirements unless the journal explicitly says so.
- Do not infer a mandatory file from another journal or publisher.
- Do not edit manuscript files or judge scientific claims. Worker A owns all modifications.
- Do not bulk-download or commit copyrighted publisher PDFs by default. Save official URLs, structured summaries, dates, and hashes of permitted snapshots only.
- A compliance pass is not a guarantee of editorial acceptance.

## Structured figure-rule output

When the author or the SMAF workflow explicitly requests machine-readable figure-policy inputs, Worker C may add a `verified_figure_rules` object to a specific compliance-report check. Populate only exact values verified directly against the applicable official source and only when that check is PASS. Supported keys are `max_height_mm`, `minimum_raster_dpi`, `font_family`, `text_pt`, `panel_label_pt`, `allowed_output_formats`, `allowed_palette_colours`, `allowed_continuous_colormaps`, and `width_range_mm`. Do not infer values from another journal or from generic publisher guidance. Preserve the exact official source URL, retrieval timestamp and source location.

The SMAF Figure Policy Resolver does not trust a standalone JSON `VERIFIED` flag. It requires the override to reference the completed Worker C handoff, the exact compliance-report output path/hash/size, matching journal/article type/submission stage, and a passing compliance check that contains the exact requested value for every overridden rule. Missing or mismatched evidence blocks the override.

## Output and re-audit
Produce a compliance report with a source register, exact rule locations, applicability, non-AI check results, severity, affected file, author inputs, and package version/hash. After Worker A revises, re-audit changed files and all dependent files. Never carry a PASS forward across a changed file or changed rule.


## Reference metadata cross-check

For registered SMAF projects, run `smaf-reference-verify --project-root <project>` when DOI metadata checking is in scope. This checks the immutable Reference/DOCX/package chain and compares supplied DOI metadata with Crossref using a 30-day local cache and sequential requests. Use `--mailto` or `SMAF_CROSSREF_MAILTO` only when the author has supplied a contact address; never invent one.

Interpret the report conservatively:
- `metadata_consistent`: supplied title and year match Crossref; inspect the source itself before treating the reference as verified.
- `metadata_partial`: DOI resolves but title/year fields are incomplete.
- `metadata_mismatch`: one or more supplied fields disagree; request author resolution, never rewrite immutable Reference records.
- `doi_not_found_in_crossref`: no Crossref work record was returned; this is not proof that the DOI is invalid or absent from another registration agency.
- `not_checked_no_doi`, `rate_limited` and `lookup_error`: original-source/manual review or a later rerun is required.

Crossref metadata matching does not prove that a source supports the manuscript claim. Worker C must still inspect an original paper or adequate source copy and record access limitations. This check does not alter records or decide scientific validity.
