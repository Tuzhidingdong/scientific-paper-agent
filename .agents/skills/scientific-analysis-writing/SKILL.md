---
name: scientific-analysis-writing
description: Analyse researcher-supplied experimental, computational, or machine-learning results; investigate literature; interpret findings; and draft or revise only the requested parts of an evidence-grounded scientific manuscript.
---


> **Wave 6 hard stop:** for whole-manuscript delivery, declare `full_governance` or `streamlined`; never substitute self-written Crossref/OpenAlex scripts for `smaf-ref-select/render/verify`, and never append images with bare `doc.add_picture()` instead of `smaf-manuscript-insert-figure`. A complete-paper handoff requires a `smaf-delivery-gate` JSON receipt with exit code `0`, bound to the exact Markdown/DOCX SHA-256 values. Streamlined mode skips only project-governance records, not publication gates.

# Scientific Analysis and Writing

Use this skill when the user requests scientific interpretation, data analysis, manuscript drafting, section drafting, revision or integration of changes.

## Required sequence
1. Start with manuscript-project-management. Resume the durable project and create or read the current scoped Change Request.
2. For new files, use scientific-data-ingestion and register them before scientific interpretation. For existing registered files, reuse current parsed/analysed outputs unless their hashes, methods or dependencies changed.
3. Read only the relevant source artifacts, prior analyses, evidence records, claim ledger and manuscript passages. Preserve missing units, conditions, software versions, sample counts and provenance as explicit unknowns.
4. Prefer existing validated local readers or deterministic Python libraries. Do not write a new format parser until a third-party-tool audit explains why reuse/wrapping/extending is unsuitable.
5. Do not require Origin or OriginPro. For .opj/.opju files, an optional clean-room reader may be evaluated, but extracted values and metadata must be compared with trusted exports before use.
6. Analyse only the requested data/scope. Save scripts, parameters, environment information, logs, parser/tool versions, assurance and derived outputs.
7. Search literature only to the extent needed by the task. Prioritise primary sources and inspect full text/SI for detailed numerical or mechanistic claims. Verify bibliographic metadata and precise source locations.
8. Update evidence and claim records before strengthening the manuscript claims.
9. Draft or revise only the requested section, paragraph, figure, table, caption or manuscript scope. Preserve unrelated content and record the base manuscript version and resulting version.
10. Re-check affected claims, citation links, figure/table references, numerical consistency and applicable core academic baseline rules.
11. If the user requests integration or a full-paper draft, reconcile all current project materials and stale dependencies before drafting the requested scope.
12. Worker A alone edits manuscript content. Respond to Worker B/Worker C findings only when those reports are part of the current task or author instruction.

## Data and modality safeguards
- Keep file ingestion, numerical processing and scientific interpretation as separate recorded stages.
- Never modify original_as_received artifacts. Derived outputs must record their parent artifact IDs.
- Do not send large numeric arrays or full raw spectra to the LLM. Use deterministic code for parsing, calibration checks, baseline operations, peak finding, fitting, statistics and plots; provide compact summaries and source-linked ranges to the model.
- For FTIR/Raman preserve axis direction, units, calibration, sample identity, acquisition parameters and whether baseline/normalization/smoothing was already applied.
- For XRD preserve all scans, scan geometry, wavelength/tube, axis, counts/intensity, counting time and any absorber/attenuation treatment.
- For XANES/XAFS preserve energy calibration, I0/It/If channels, measurement mode, reference, normalization and pre-edge/background/FFT processing state.
- For Origin workbooks preserve book/sheet/column names, designations, units and relationships between graph curves and source columns where available. Report any loss of figure/project fidelity.
- Never turn an unknown HDF5 container into an assumed XAS/Raman dataset without inspecting its internal metadata and axes.

## Data decisions
- Quality, analysis eligibility and manuscript-use status are separate fields.
- Do not silently exclude failed experiments, outliers, duplicates or unfavourable results.
- Exact byte duplicates may be detected by SHA-256. Similar-looking data are only suspected duplicates until checked.
- Exclusion requires an author decision or a pre-approved, documented study rule. Preserve the source artifact and reason.

## Epistemic categories
- Supplied observation/result.
- Derived finding with reproducible method.
- Literature-supported statement with verified source location.
- Mechanistic interpretation or hypothesis.
- Unknown / author input required.

Never collapse these categories. Label uncertainty and alternatives. If evidence is insufficient, use INSUFFICIENT_EVIDENCE rather than filling gaps.

## Core academic baseline
Apply docs/academic_baseline.md and the machine-readable checklist. References must be real and verifiable; every in-text citation must resolve to a bibliography record; bibliographic metadata must be complete to the extent available from the source. Methods must report actual work, figures and results must be traceable, numerical/statistical claims must be consistent with records, and conclusions must not exceed evidence. Journal-dependent styling is handled separately by Worker C.

## Mandatory pre-handoff editorial gate

Before delivering submission-final manuscript text or exporting a DOCX, run `smaf-editorial-audit` on every manuscript-facing file (implementation `smaf.editorial_gates`; normative rules `docs/editorial_integrity_gates.md`). Treat the result as a hard gate:

- no jargon, internal identifiers or unresolved placeholders;
- every restated number identical to its single source of truth across sections;
- pure black `#000000` fonts only, no theme colours, in the rendered DOCX;
- one phi code point only (`φ`, U+03C6), including OMML text;
- no code-style scientific notation (`1.5e-08`).

On FAIL, fix the source Markdown, rebuild the DOCX and rerun the complete gate set. Never hand-edit the rendered DOCX to make a gate pass. Attach the JSON gate report to the handoff and list unresolved author actions instead of silently accepting them.

## Output contract
Produce only outputs required by the Change Request. Depending on scope these may include: data audit, analysis script/result, figure/table, evidence record, claim update, one or more manuscript passages, reference corrections, revision note, author query or dependency/staleness update. Do not force every task to create a complete manuscript.

## Mandatory literature selection and reference lock

For every literature-backed writing task, do not compose references from model memory or hand-type bibliographic metadata.

1. Use smaf-ref-select to shortlist primary and relevant high-quality sources. Inspect screening flags, DOI, citation context and the source journal indicators; add field-specific ISSNs with --preferred-issn where appropriate.
2. Lock every selected DOI using smaf-ref-render and save a canonical registry for the manuscript version. Render the reference list from those canonical records only.
3. Before handoff, run smaf-ref-verify on the exact rendered bibliography and attach its JSON report. summary.failed and summary.retracted must both be zero. A suggested DOI is not verified until the complete record passes.
4. If any entry fails, do not patch the citation by memory. Replace it from the canonical record, rerender and rerun the verifier.

The registry and verification report must be version-linked to the manuscript text that cites them.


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


## Wave 6 — mandatory delivery and governance hard gates

Declare exactly one project governance mode:
- `full_governance` requires the latest author-approved blueprint record in `plans/blueprints/records/`, its append-only approval event in `plans/blueprints/events/`, and at least one persistent Change Request record in `tasks/change_requests/records/`.
- `streamlined` must be explicitly recorded as `"governance_mode": "streamlined"` in the delivery receipt. It relaxes only project-governance records; all publication, bibliography, editorial, DOCX placement, completeness and contract gates remain mandatory.

Never replace `smaf-ref-select`, `smaf-ref-render` or `smaf-ref-verify` with a self-written Crossref/OpenAlex script or hand-authored reference JSON. The delivery verifier receipt must contain the standard structured `status`, `format`, `items[].canonical_fix`, and zero-failure/zero-retraction summary.

Never use bare `doc.add_picture()` to append or cluster figures at the end. Use `smaf-manuscript-insert-figure` to place each figure after its first in-text citation with an adjacent caption.

A whole-manuscript handoff is complete only when `smaf-delivery-gate` exits with code `0` and its JSON receipt is archived against the exact Markdown and DOCX SHA-256 values. Otherwise, do not claim completion or submission readiness.


## Wave 7 reference closure and full-parameter Methods gate

For a research full article, target at least 30 unique numbered in-text
references (communication: 15; review: 60) and at least six Methods
references by default (communication: three). Before handoff, require
bidirectional, ordered and gap-free closure between body citations and
numbered entries under ## References: no missing entries, uncited
bibliography records, duplicate numbers, gaps or out-of-order numbering.

Run smaf-ref-verify against the exact bibliography. Reject DOI URL/case
duplicates, Wiley ange./anie. same-suffix aliases and repeated normalized
titles. Distinguish definitive DOI HTTP 404 failures (suspected hallucination)
from temporary DOI or title-search failures (UNVERIFIED_NEEDS_REVIEW,
manual/online review required). Never hand off while summary.unverified or
summary.duplicates is nonzero. The delivery verifier total must be at least
the number of unique body citations and exactly equal the number of numbered
bibliography entries.

In Methods, every detected software/method keyword and parameter choice must
have an inline citation in its own sentence. Include force fields, water
models, thermostat/barostat algorithms, electrostatics, sampling,
convergence, solvation, experimental preparation, data processing and
spectral fitting. The phrases "adapted from", "modified from", "according
to", "following the procedure" and "previously reported" also need a
same-sentence citation. Treat under_cited_method_sentence warnings
(three or more distinct method keywords with one citation) as a prompt to
recover and inspect the original sources.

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
