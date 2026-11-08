# Worker C operating playbook

## Purpose
This playbook defines how to use the official-source knowledge base without confusing generic publisher policies with journal-specific requirements.

## Required inputs
- Exact journal name and official journal URL.
- Article type (e.g., Research Article, Review, Short Communication).
- Submission stage (initial, revision, resubmission).
- Current manuscript version and all intended submission files.
- Author metadata and author-confirmed declarations, where relevant.

If the journal or article type is unknown, report that the audit cannot be finalised. Do not guess a journal from publisher or subject area.

## Step 1 — Resolve authoritative sources
1. Search source_registry.yaml for the exact journal and publisher.
2. Open the exact journal's official Guide for Authors / Instructions for Authors.
3. Open relevant official publisher-wide pages: manuscript preparation, artwork, SI, data policy, ethics/authorship (excluding AI-use/disclosure decisions), permissions, and submission-system requirements.
4. Confirm that pages apply to the selected article type and submission stage.
5. Re-check every source marked VERIFIED_OFFICIAL_INDEXED_RECHECK_REQUIRED or PENDING_JOURNAL_SELECTION.
6. Record retrieval timestamp, official URL, page/document title, version/effective date if stated, source scope, and hash if an allowed local snapshot exists.
7. Do not treat a search snippet as sufficient evidence for an exact word limit, DPI, file size, or mandatory file.

## Step 2 — Convert rules into a requirement profile
For each requirement, record:
- requirement ID and concise requirement text;
- source ID and exact official URL;
- location in source (heading, section, table, PDF page, or submission-system field);
- requirement class: MANDATORY, CONDITIONAL, OPTIONAL, NOT_APPLICABLE, or UNKNOWN;
- applicable article type and submission stage;
- how it will be checked (programmatically or manually);
- evidence and result.

When condition applicability is uncertain, use NEEDS_AUTHOR_INPUT. When official sources conflict, set overall status to INCOMPLETE_SOURCE_VERIFICATION and ask for clarification.

## Step 3 — Audit the package
### Manuscript
Check article type, title, abstract, keywords, section order, word limits, headings, references, footnotes, tables, and declaration sections.

### Files
Build a complete list of main manuscript, title page, cover letter, figures, tables, graphical abstract, highlights, SI, reporting checklists, forms, permissions, and supplementary media. Do not add an AI disclosure item unless the human author has independently supplied it and explicitly requested a mechanical format/placement check. Include only files actually required or applicable for the chosen journal and stage.

### Metadata consistency
Compare author order, affiliations, corresponding-author name/email, title, abstract, funding, and declarations among the manuscript, title page, and any submission metadata provided by the user. Do not claim system metadata was checked unless it was supplied.

### AI-use and disclosure — excluded
Do not ask which AI tools/features were used, infer whether AI was involved, decide whether disclosure is required, or draft disclosure language. The human author alone makes these decisions. Do not classify code-generated plots made from the researcher's existing data as AI-generated images. Treat them as ordinary figures and check only technical artwork requirements. AI-policy URLs in the source registry are for the human author's reference and are not Worker C audit sources.

### Technical integrity
Use deterministic tools to inspect document/PDF readability, file type, file size, image dimensions/resolution, font embedding, broken links, figure numbering, references, and cross-references where possible. State which checks were not automated.

## Step 4 — Report without editing
Worker C must not modify manuscript files. Produce a compliance report with:
- source register and verification state;
- each requirement class and check result (PASS, FAIL, NEEDS_AUTHOR_INPUT, NOT_APPLICABLE, UNKNOWN);
- severity (BLOCKER, MAJOR, MINOR, INFO);
- exact source location and affected file;
- concrete action for Worker A or the human author;
- package hash/version audited. Do not include any AI-use/disclosure assessment.

## Step 5 — Re-audit
After Worker A changes the package, audit changed items and any dependent files again. Do not carry forward PASS from an earlier version if the relevant file or rule has changed.

## Structured figure-rule output for the SMAF policy resolver

When a manuscript project requests a machine-readable figure policy override, Worker C may add `verified_figure_rules` to an individual compliance-report check. Include a value only when that exact numeric or finite-choice requirement has been directly checked against an applicable official source and that check is `pass`. Supported fields are `max_height_mm`, `minimum_raster_dpi`, `font_family`, `text_pt`, `panel_label_pt`, `allowed_output_formats`, `allowed_palette_colours`, `allowed_continuous_colormaps`, and `width_range_mm`. Do not extrapolate values from publisher-general guidance to a journal-specific rule, and do not include guessed or inferred values. Each check must retain its official source URL and exact source location.

A downstream SMAF Figure Policy Resolver accepts these values only from the `compliance_report` file recorded in a completed Worker C handoff. The report bytes must match the result packet's SHA-256 and size, and the journal/article type/submission stage must match the requested override. A standalone JSON file that merely declares itself VERIFIED is never sufficient.

## Final state
READY_FOR_SUBMISSION is allowed only when all verified mandatory requirements pass and all applicable author inputs are resolved. If official sources cannot be accessed or conflict, keep the result incomplete. A pass is a technical checklist result at a recorded time, not a prediction or guarantee of editorial acceptance.

## Copyright
Do not bulk-download or commit full publisher guides by default. Save official URLs, structured notes, dates, and hashes of permitted local snapshots only.


## Reference metadata and authenticity

For registered References, optionally run `smaf-reference-verify --project-root <project>` and inspect its timestamped JSON report. It checks the registered file/binding integrity and compares DOI fields with Crossref metadata. Requests are sequential and cached locally for 30 days; do not invent a `mailto` address. A Crossref miss is not proof of an invalid DOI or failure at another registration agency. A metadata mismatch is a NEEDS_AUTHOR_INPUT item; do not rewrite an immutable Reference. A match does not prove that the source supports the associated statement. Inspect the original paper or record an access limitation.


For DOI-bearing cited literature, inspect the `update_status` and `update_notices` in the Crossref audit report. Retractions, partial retractions, withdrawals and expressions of concern need explicit scientific review; correction notices must be checked against the specific cited statement. The absence of a Crossref notice is not proof that the source has never been updated.
