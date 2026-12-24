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

## Mandatory editorial-integrity gate

Submission finalisation and DOCX export are blocked until `smaf-editorial-audit` has been run on every manuscript-facing Markdown and DOCX file of the exact audited version and reports PASS. The normative rules are `docs/editorial_integrity_gates.md`; the implementation is `smaf.editorial_gates` (also exported from the `smaf` package).

- Cover zero jargon/unresolved placeholders, cross-section numeric consistency, pure black `#000000` fonts (no theme colours), a single `φ` code point (U+03C6) and the absence of code-style scientific notation.
- A gate FAIL is a MANDATORY FAIL in the compliance report, never a cosmetic note. Record the gate report path and the exact failing items.
- Do not edit the manuscript or hand-edit the rendered DOCX to silence a gate; report the failure to Worker A and re-audit after the source is fixed and the DOCX rebuilt.
- A stale gate report (produced for a different manuscript version) does not carry forward.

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

## Output and re-audit
Produce a compliance report with a source register, exact rule locations, applicability, non-AI check results, severity, affected file, author inputs, and package version/hash. After Worker A revises, re-audit changed files and all dependent files. Never carry a PASS forward across a changed file or changed rule.

## Mandatory bibliography integrity gate

Reference verification is a submission-blocking requirement, separate from journal style:

- Require a canonical bibliography rendered by smaf-ref-render from DOI-locked metadata.
- Run smaf-ref-verify against the exact bibliography and archive its JSON report with the audited manuscript version.
- summary.failed == 0 and summary.retracted == 0 are mandatory. A missing, stale or non-zero report is MANDATORY FAIL.
- Do not manually repair or normalize a citation. Return the canonical correction to Worker A, then rerun verification against the revised files.


## Mandatory Wave 2 editorial zero-leak and citation gates

Run smaf-editorial-audit on the exact manuscript version before sign-off.
Default English mode requires zero CJK characters, rejects raw decimals with
more than six places (except explicitly annotated Ha/Hartree energies), empty
or case-insensitive duplicate headings, and pipeline/editorial residue. The
DOCX fallback scans body text, tables, headers and footers for raw underscores,
carets, standalone um/xi, and ASCII (A) residue.

For Supporting Information, use --si-mode: first citation appearances must be
S1…SK; any main-text citation must have a separate-numbering explanation under
## References. Use --check-methods-citations to require citations in Methods
and beside each detected methodology keyword. A configured deprecated
registry scans the main text, SI, tables and provenance/traceability artifacts;
any retired value/module hit is a mandatory FAIL. Exemptions must be exact and
narrowly scoped; methods_allow applies only inside Methods sections.


## Publication-output and cross-project contract gates (Wave 3 / 4B)

Before submission, clean every SI table with the standard-library `smaf.table_sanitizer.sanitize_table` API. Supply a display label for every field; expose no raw underscore identifiers. Enforce six-place numeric rounding, logical portrait/landscape splitting, and exact hash truncation/footnote agreement.

Normalize DOI records before counting references. Wiley `10.1002/ange.*` and `10.1002/anie.*` with matching suffixes are translated-edition aliases. Use the formal print publication year where available and retain `year_source`. Treat `PREPRINT_CONFIRMATION_REQUIRED` as a blocking confirmation finding. Supported bibliography styles include `angew` and `jacs` in addition to existing renderers.

Run `smaf-journal-profile-audit` for journal word limits, TOC artwork metadata, keyword ordering, SI pagination and single-author voice in both manuscript and cover letter. Run `smaf-contract-audit` before release. This audit is read-only: preflight, caption panels, entity colours, atom-colour legend ownership, coordinate system, displayed values and SI counts must match the contract. Inject SI ranges from counts; never hard-code endpoints.


## Wave 6 — mandatory delivery and governance hard gates

Declare exactly one project governance mode:
- `full_governance` requires the latest author-approved blueprint record in `plans/blueprints/records/`, its append-only approval event in `plans/blueprints/events/`, and at least one persistent Change Request record in `tasks/change_requests/records/`.
- `streamlined` must be explicitly recorded as `"governance_mode": "streamlined"` in the delivery receipt. It relaxes only project-governance records; all publication, bibliography, editorial, DOCX placement, completeness and contract gates remain mandatory.

Never replace `smaf-ref-select`, `smaf-ref-render` or `smaf-ref-verify` with a self-written Crossref/OpenAlex script or hand-authored reference JSON. The delivery verifier receipt must contain the standard structured `status`, `format`, `items[].canonical_fix`, and zero-failure/zero-retraction summary.

Never use bare `doc.add_picture()` to append or cluster figures at the end. Use `smaf-manuscript-insert-figure` to place each figure after its first in-text citation with an adjacent caption.

A whole-manuscript handoff is complete only when `smaf-delivery-gate` exits with code `0` and its JSON receipt is archived against the exact Markdown and DOCX SHA-256 values. Otherwise, do not claim completion or submission readiness.


## Wave 7 reference and Methods citation hard gates

Before sign-off, establish a numbered, bidirectional citation/reference
closure: every body citation must have a ## References entry, every numbered
entry must be cited, and the sequence must be unique and gap-free. Require 30
unique references for a full article (15 for a communication; 60 for a review)
and six Methods references by default (three for a communication).

Run smaf-ref-verify against the exact bibliography. Normalize DOI
case/prefix variants and Wiley ange./anie. aliases, reject repeated
normalized titles, and treat every duplicate as DUPLICATE_REFERENCE.
Distinguish a definitive HTTP 404 (suspected hallucination) from temporary
network, timeout, 429 or 5xx failures (UNVERIFIED_NEEDS_REVIEW requiring
online or human recheck). Never report an unverified item as verified.
smaf-delivery-gate requires zero summary.unverified, zero
summary.duplicates, a verifier count at least as large as the unique body
citation count, and an exact match between verifier total and numbered
bibliography-entry count.

In Methods, require a citation in the same sentence as every detected method
or parameter: force field, water model, thermostat/barostat, electrostatics,
sampling/convergence/solvation method, preparation protocol, data-processing
or spectral-fitting method. The phrases "adapted from", "modified from",
"according to", "following the procedure" and "previously reported" also need
a citation in that sentence. A sentence with three or more distinct method
keywords and one citation should raise an
under_cited_method_sentence warning.

## Wave 8B — canonical Pandoc DOCX publication build

All Word manuscript and Supporting Information deliverables MUST be compiled through
`smaf-docx-build`. The canonical path is Markdown with YAML front matter, canonical
CSL-JSON emitted by `smaf-ref-render --style csl-json`, Pandoc `--citeproc`, and the
standard three-line-table / pure-black OOXML post-processing performed by SMAF.

Example:
```bash
smaf-ref-render --registry references.json --style csl-json --output references.csl.json
smaf-docx-build manuscript.md manuscript.docx --bibliography references.csl.json --journal nature
smaf-docx-build supporting-information.md supporting-information.docx --bibliography references.csl.json --journal nature
```

Use `--csl <path>` only for a user-selected official CSL style; otherwise select the
built-in `nature`, `angew`, or `jacs` style. Keep the manuscript and bibliography
as editable source artifacts and archive the build/audit report with the output.

**Prohibited:** never write an ad-hoc `python-docx` script to assemble manuscript or
SI body text from scratch; never hand-compose, reformat, or patch bibliography entries;
never draw grid tables or hand-edit rendered DOCX XML to bypass a gate. Delegate
Markdown parsing, equation-to-OMML conversion, citation processing and DOCX generation
to Pandoc / citeproc / CSL. Fix source Markdown or build configuration, rebuild, then
rerun the editorial audit.
