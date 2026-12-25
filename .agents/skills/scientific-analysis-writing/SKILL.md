---
name: scientific-analysis-writing
description: Analyse supplied research data, investigate literature, interpret evidence, and draft or revise only the manuscript scope requested by the author.
---

# Scientific Analysis and Writing

## Publication and Word-delivery spine
For literature-backed publication work and every Word/SI build, follow this single sequence:
`smaf-ref-select` → `smaf-ref-render --style csl-json` → `smaf-ref-verify` → `smaf-docx-build` →
`smaf-delivery-gate`.
`smaf-docx-build` is the sole Word construction entry point. Never assemble manuscript or SI body text with ad-hoc
`python-docx`. For chemical formulas, ion charges, carbon-chain subscripts and simple exponents, use Pandoc `~sub~` / `^sup^` syntax for native Word scripts; reserve `$...---
name: scientific-analysis-writing
description: Analyse supplied research data, investigate literature, interpret evidence, and draft or revise only the manuscript scope requested by the author.
---

# Scientific Analysis and Writing

## Publication and Word-delivery spine
For literature-backed publication work and every Word/SI build, follow this single sequence:
`smaf-ref-select` → `smaf-ref-render --style csl-json` → `smaf-ref-verify` → `smaf-docx-build` →
`smaf-delivery-gate`.
 for complex formulas.

## Work sequence
   1. Start with manuscript-project-management: resume durable project state and create/read the scoped Change
   Request (CR).
   2. Register new source files through scientific-data-ingestion before interpretation; reuse current
   parsed/analysed outputs unless source hashes, methods or dependencies changed.
   3. Read only relevant source artifacts, prior analyses, evidence, claim records and manuscript passages. Keep
   missing units, conditions, versions, sample counts and provenance explicitly unknown.
   4. Analyse only the requested scope. Preserve scripts, parameters, environment, logs, tool/parser versions,
   assurance and derived outputs. Worker A alone edits manuscript content.
   5. Use primary literature where possible; inspect full text/SI for detailed numerical or mechanistic claims and
   verify metadata and exact source locations.
   6. Update evidence and claim records before strengthening prose. Draft/revise only the requested section,
   paragraph, figure, table, caption or integration scope; preserve unrelated content and record versions.
   7. Recheck affected claims, citation links, figure/table references, numerical consistency and applicable
   academic-baseline rules.

## Data custody and scientific safeguards
  - Keep ingestion, numerical processing and interpretation as separate recorded stages. Never alter
  `original_as_received`; every derived artifact records parent IDs, processing details, tool/version, timestamp and
  hashes.
  - Prefer validated readers and deterministic libraries. Do not write a new parser until a third-party-tool audit
  explains why reuse, wrapping or extension is unsuitable. Origin/OriginPro is not required; compare any optional
  clean-room `.opj/.opju` extraction with trusted exports and report fidelity loss.
  - Do not send large raw arrays or full spectra to an LLM. Use deterministic code for parsing, calibration,
  baseline, peak detection, fitting, statistics and plots; provide compact summaries and source-linked ranges.
  - Preserve FTIR/Raman axis direction, units, calibration, sample/acquisition identity and preprocessing state; XRD
  scans, geometry, wavelength/tube, axis, intensity/counting time and attenuation; XANES/XAFS energy calibration,
  I0/It/If, mode, reference and processing state; Origin book/sheet/column names, designations, units and
  curve/source-column links.
- Inspect HDF5 internal metadata and axes; never assume an unknown container is XAS/Raman.
  - Separate quality, analysis eligibility and manuscript-use status. Never silently exclude failed experiments,
  outliers, duplicates or unfavourable results. SHA-256 identifies exact byte duplicates only; similar data remain
  suspected duplicates until checked. Exclusion requires an author decision or pre-approved documented rule;
  preserve artifact and reason.

## Evidence and academic baseline
Keep these categories distinct: supplied observation; reproducibly derived finding; literature-supported statement
with verified location; mechanistic interpretation/hypothesis; unknown or author input required. Label uncertainty
and alternatives; use `INSUFFICIENT_EVIDENCE` rather than fill gaps.
Apply `docs/academic_baseline.md` and its machine-readable checklist: real/verifiable references; every citation
resolves; metadata complete as available; Methods report actual work; figures/results trace to records;
numerical/statistical claims agree with records; conclusions do not exceed evidence. Journal styling belongs to
Worker C.

## Editorial, citation and delivery requirements
  - Before submission-final text or DOCX export, run `smaf-editorial-audit` on every manuscript-facing Markdown and
  DOCX file of the exact version. FAIL blocks delivery. Enforce zero jargon/internal IDs/placeholders, cross-section
  numeric consistency, pure-black `#000000` fonts without theme colours, one `φ` code point (U+03C6), and no
  code-style scientific notation such as `1.5e-08`. Default English audit also requires zero CJK, rejects raw
  decimals over six places except annotated Ha/Hartree energies, empty/case-insensitive duplicate headings and
  pipeline residue; DOCX fallback checks body, tables, headers and footers for underscores, carets, standalone um/xi
  and ASCII (A) residue. SI mode requires first appearances S1…SK and an explanation for any main-text references.
  Deprecated-registry checks cover manuscript, SI, tables and provenance; exemptions must be exact, and
  `methods_allow` applies only in Methods.
  - For literature-backed writing, select with `smaf-ref-select`; lock selected DOI records and render only
  canonical metadata with `smaf-ref-render`. Verify the exact rendered bibliography using `smaf-ref-verify`; attach
  its version-linked JSON. Require zero failed, retracted, unverified and duplicate records. Never repair references
  from memory or hand-author CSL-JSON.
  - For full articles target 30 unique numbered references (communication 15; review 60) and six Methods references
  (communication three) unless the approved article-specific rule differs. Require bidirectional, ordered, unique,
  gap-free closure between body citations and numbered references; delivery count must be at least unique body
  citations and exactly match numbered entries. Reject DOI case/prefix duplicates, Wiley ange./anie. same-suffix
  aliases and repeated normalized titles. A definitive DOI HTTP 404 is a suspected hallucination;
  network/timeout/429/5xx is `UNVERIFIED_NEEDS_REVIEW`, never verified.
  - In Methods, cite the same sentence as each detected method/parameter choice: force field, water model,
  thermostat/barostat, electrostatics, sampling, convergence, solvation, preparation, data processing and spectral
  fitting. Also cite same-sentence phrases “adapted from”, “modified from”, “according to”, “following the
  procedure” and “previously reported”; three or more distinct method keywords with one citation require source
  review.
  - For whole-manuscript delivery declare exactly one mode: `full_governance` (latest approved blueprint,
  append-only approval event and persistent CR) or `streamlined` (explicitly recorded in receipt; relaxes governance
  records only). Publication, bibliography, editorial, placement, completeness and contract requirements remain
  mandatory.
  - Never append/cluster figures with bare `doc.add_picture()`; use `smaf-manuscript-insert-figure` to place each
  figure after its first in-text citation with adjacent caption. The delivery receipt must include structured
  status/format/canonical fixes and zero-failure/zero-retraction summary. Whole-manuscript handoff is complete only
  when `smaf-delivery-gate` exits 0 and its JSON receipt is archived against exact Markdown/DOCX SHA-256 values.
  Otherwise state open items; do not claim completion or submission readiness.

## Output contract
Produce only CR-requested outputs (for example, data audit, analysis, figure/table, evidence/claim update,
manuscript passage, reference correction, revision note, author query or staleness update). Do not force every task
to create a complete manuscript. Do not treat task completion as project completion. Worker B/C findings are acted
on only when in scope or author-requested. On any gate FAIL, fix source Markdown, rebuild through `smaf-docx-build`,
and rerun the applicable audits; never hand-edit rendered DOCX to pass.
