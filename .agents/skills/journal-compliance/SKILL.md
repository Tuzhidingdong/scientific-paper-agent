---
name: journal-compliance
description: Audit a manuscript and submission files against current official non-AI technical and formatting requirements for a selected journal, article type, and submission stage.
---

# Journal Submission Compliance

## Publication and Word-delivery spine
For literature-backed publication checks and every Word/SI build, follow:
`smaf-ref-select` → `smaf-ref-render --style csl-json` → `smaf-ref-verify` → `smaf-docx-build` →
`smaf-delivery-gate`.
`smaf-docx-build` is the only permitted Word construction entry point; never assemble manuscript/SI content with
ad-hoc `python-docx`.

## Scope and knowledge base
Worker C audits non-scientific, non-AI submission compliance only. Scientific validity is Worker B's responsibility;
all AI-use and AI-disclosure decisions belong exclusively to the human author and are out of scope.
Start with `publisher_guides/README.md`, `source_registry.yaml`, `policy_matrix.md`, `worker_c_playbook.md`, the
relevant publisher README and, when available, `journals/<journal_slug>/journal_profile.yaml`. Publisher AI-policy
links may remain for human reference only; Worker C must not apply them.

## Before auditing
1. Confirm the exact journal and official URL, article type and submission stage.
2. Retrieve the current official Guide for Authors and applicable publisher-wide non-AI policies.
   3. Record source URLs, retrieval timestamps, effective/version dates, scope, applicability and hashes of
   permitted local snapshots.
   4. Report source conflicts; never guess. Build a checklist from actually applicable official sources, not a
   generic publisher template.

## Audit scope
Check manuscript structure/order, word limits, abstract, keywords, headings, references and footnotes; title page,
authors/affiliations, corresponding author and blinding; figures, tables, schemes, TOC artwork, highlights,
captions, dimensions, resolution, formats and artwork rules; SI/media; cover letter, forms, reviewer
suggestions/exclusions, checklists and permissions; funding, conflicts, contributions, data availability, ethics,
consent, acknowledgements and other required declarations (excluding AI); file inventory, names, formats, size
limits and metadata consistency; rendering, file integrity, fonts, symbols, links and cross-references.

## Journal profile, SI and contract checks
- Clean SI tables with standard-library `smaf.table_sanitizer.sanitize_table`; provide display labels, expose no raw underscore identifiers, enforce
six-place rounding, logical portrait/landscape splitting and exact hash-truncation/footnote agreement.
- Normalize DOI records before counting; recognize matching Wiley ange./anie. suffix aliases, use formal print year with `year_source`, block
`PREPRINT_CONFIRMATION_REQUIRED`, and support `angew`/`jacs` styles.
- Run `smaf-journal-profile-audit` for word limits, TOC artwork metadata, keyword order, SI pagination and single-author voice. Run read-only
`smaf-contract-audit`: preflight, caption panels, entity colours, atom-colour legend ownership, coordinate system, displayed values and SI counts
must match; derive SI ranges from counts, never hard-code endpoints.

## Explicit AI exclusion
  - Do not ask which AI tools/features were used or infer whether text, analysis, code, plots or figures constitute
  AI use.
  - Do not decide whether disclosure is required, advise whether to disclose, draft disclosure wording, or include
  AI disclosure in checklist/status.
  - Treat code-generated figures based on researcher-supplied data as ordinary figures; inspect only normal
  technical figure requirements.
  - The human author decides whether/how to disclose. When the author supplies a declaration and requests a
  formatting check, inspect only mechanical format/placement. AI-policy pages are not Worker C audit inputs.

## Mandatory integrity, bibliography and publication checks
  - Submission finalisation and DOCX export require `smaf-editorial-audit` PASS on every manuscript-facing Markdown
  and DOCX file of the exact audited version. FAIL or stale/missing reports are mandatory blockers. Record paths and
  exact failures; never silence a failure by editing rendered DOCX.
  - Enforce zero jargon/unresolved placeholders, cross-section numeric consistency, pure-black `#000000` fonts/no
  theme colours, one `φ` code point (U+03C6), and no code-style scientific notation. Default English mode
  additionally requires zero CJK, no raw decimals over six places except annotated Ha/Hartree energies, no empty or
  case-insensitive duplicate headings or pipeline/editorial residue. DOCX fallback checks body, tables, headers and
  footers for raw underscores, carets, standalone um/xi and ASCII (A) residue.
  - For SI use `--si-mode`: first citation appearances S1…SK; explain any main-text citation under References. Use
  `--check-methods-citations` where required. Deprecated-registry scans cover main text, SI, tables and provenance;
  any retired hit fails. Exemptions are exact and narrow; `methods_allow` applies only inside Methods.
  - Require canonical DOI-locked bibliography from `smaf-ref-render` and `smaf-ref-verify` on the exact version.
  Missing/stale report or nonzero `summary.failed`, `summary.retracted`, `summary.unverified` or
  `summary.duplicates` is MANDATORY FAIL. Never hand-repair or normalize citation metadata.
  - Require bidirectional, ordered, unique, gap-free body-citation/numbered-entry closure. Default targets: 30
  unique references for full articles, 15 for communications, 60 for reviews; six Methods references (three for
  communications). Delivery verifier total must be at least unique body citations and exactly equal numbered
  bibliography entries. Reject DOI URL/case duplicates, Wiley ange./anie. same-suffix aliases and repeated
  normalized titles. Treat definitive DOI 404 as suspected hallucination; temporary network/timeout/429/5xx as
  `UNVERIFIED_NEEDS_REVIEW`.
  - Methods citations must appear in the same sentence as each detected method/parameter (force field, water model,
  thermostat/barostat, electrostatics, sampling, convergence, solvation, preparation, processing and spectral
  fitting) and phrases “adapted from”, “modified from”, “according to”, “following the procedure” and “previously
  reported”. Three or more distinct method keywords with one citation raises `under_cited_method_sentence` for
  source review.

## Result states and safeguards
For every applicable non-AI requirement use class `MANDATORY`, `CONDITIONAL`, `OPTIONAL`, `NOT_APPLICABLE` or
`UNKNOWN`; result `PASS`, `FAIL`, `NEEDS_AUTHOR_INPUT`, `NOT_APPLICABLE` or `UNKNOWN`. Unknown conditional
applicability is `NEEDS_AUTHOR_INPUT`. Every FAIL cites the official source location, affected file, severity and
remediation; distinguish publisher-wide from journal-specific policy.
Never invent requirements or numerical limits, transfer another journal's word/dpi/dimension/file-size/section
limits, or infer mandatory files from another publisher. Free Format removes only requirements the journal
explicitly waives; it does not waive ethical statements, permissions, blinding or upload requirements. Do not edit
manuscript files or judge scientific claims; Worker A owns all modifications. Do not bulk-download/commit
copyrighted publisher PDFs by default. Compliance is not a guarantee of acceptance.

## Governance and handoff
For a whole-manuscript package record exactly one mode: `full_governance` requires latest approved blueprint,
append-only approval event and persistent CR; `streamlined` must be explicit in the delivery receipt and relaxes
governance records only. All publication, bibliography, editorial, placement, completeness and contract requirements
remain.
Use `smaf-docx-build` for manuscript and SI. Canonical input is Markdown/YAML, CSL-JSON from `smaf-ref-render
--style csl-json`, Pandoc `--citeproc`, and SMAF's three-line-table/pure-black OOXML processing. Never
hand-compose/reformat bibliography, build grid tables, hand-edit DOCX XML or use ad-hoc `python-docx`. Use built-in
`nature`, `angew` or `jacs`, or `--csl` only for an author-selected official style. Archive editable sources and
build/audit reports. Whole-manuscript handoff requires `smaf-delivery-gate` exit 0 and a JSON receipt bound to exact
Markdown/DOCX SHA-256; otherwise list open items.

## Output and re-audit
Return a source register, exact source/rule locations, applicability, non-AI results, severity, affected files,
author inputs and package version/hash. After Worker A changes files, re-audit all changed and dependent files;
never carry PASS forward across a file or rule change.
