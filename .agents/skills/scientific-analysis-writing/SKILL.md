---
name: scientific-analysis-writing
description: Analyse researcher-supplied experimental, computational, or machine-learning results; investigate literature; interpret findings; and draft or revise only the requested parts of an evidence-grounded scientific manuscript.
---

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

## Figure appearance standard — mandatory

Before generating or editing any figure, read and apply docs/scientific_figure_standard.md. This is a framework-wide hard default, not optional aesthetic advice.

- Use styles/smaf_publication.mplstyle for Matplotlib figures. Do not recreate the style by memory or invent per-figure typography, palette, line widths or export settings.
- Set physical dimensions explicitly to the standard single-column (89 mm) or double-column (183 mm) width, with height no greater than 170 mm unless the target journal requires otherwise.
- Use Arial (with documented Helvetica/Liberation Sans fallback), 7 pt ordinary text, 5 pt minimum, 8 pt bold panel letters, the Wong palette, and the prescribed line/marker settings.
- Keep recurring sample/material/condition colours stable across all figures in the same manuscript.
- Export editable PDF/SVG for vector content. Retain high-resolution raster output when needed; use the content-specific resolution requirements in the standard.
- Preserve the plotting source, figure specification, source artifact IDs/hashes, software versions and QC result with each generated figure.
- Do not override the global style for convenience. Any exception must be justified in the figure specification and checked against the selected journal's official instructions.
- Do not claim a figure passed visual quality checks merely because the script ran. Mark non-automatable layout/legibility checks NEEDS_VISUAL_REVIEW.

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

## Output contract
Produce only outputs required by the Change Request. Depending on scope these may include: data audit, analysis script/result, figure/table, evidence record, claim update, one or more manuscript passages, reference corrections, revision note, author query or dependency/staleness update. Do not force every task to create a complete manuscript.
