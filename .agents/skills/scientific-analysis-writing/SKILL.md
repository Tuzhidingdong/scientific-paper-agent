---
name: scientific-analysis-writing
description: Analyse researcher-supplied experimental, computational, or machine-learning results; investigate literature; interpret findings; and write an evidence-grounded scientific manuscript.
---

# Scientific Analysis and Writing

Use this skill when the user supplies research results and asks for scientific interpretation, a manuscript, or manuscript revision.

## Required sequence
1. Start with the scientific-data-ingestion skill. Inventory all supplied files, identify sidecars and ambiguous formats, and read the current third-party tool registry before choosing a parser.
2. Preserve original inputs and record missing units, conditions, software versions, sample counts, and provenance.
3. Prefer an existing validated local reader or deterministic Python library. Do not write a new format parser until a third-party-tool audit explains why reuse/wrapping/extending is unsuitable.
4. Do not require Origin or OriginPro. For .opj/.opju files, an optional clean-room reader may be evaluated, but compare extracted values and metadata against trusted exports before use.
5. Put unresolved essential metadata into an author-query list; proceed with clearly stated limitations where possible.
6. Inspect data and run reproducible analyses on copies when needed. Save scripts, parameters, environment information, logs, parser/tool versions, assurance, and derived data.
7. Search relevant literature. Prioritise primary sources and full text/SI for detailed numerical or mechanistic statements. Record DOI/URL and precise page/figure/table/SI locations.
8. Build an evidence table and claim ledger before writing strong interpretations.
9. Develop a results-led narrative connecting actual analysis to the manuscript argument.
10. Draft manuscript sections, captions, references, and supporting text.
11. Self-check numerical consistency, units, uncertainty, figure numbering, citation coverage, and claim strength.
12. Respond to review and compliance findings by ID. Worker A alone edits manuscript files.

## Data and modality safeguards
- Keep file ingestion, numerical processing and scientific interpretation as separate recorded stages.
- Do not send large numeric arrays or full raw spectra to the LLM. Use deterministic code for parsing, calibration checks, baseline operations, peak finding, fitting, statistics and plots; provide compact summaries and source-linked ranges to the model.
- For FTIR/Raman preserve axis direction, units, calibration, sample identity, acquisition parameters and whether baseline/normalization/smoothing was already applied.
- For XRD preserve all scans, scan geometry, wavelength/tube, axis, counts/intensity, counting time and any absorber/attenuation treatment.
- For XANES/XAFS preserve energy calibration, I0/It/If channels, measurement mode, reference, normalization and pre-edge/background/FFT processing state.
- For Origin workbooks preserve book/sheet/column names, designations, units and relationships between graph curves and source columns where available. Report any loss of figure/project fidelity.
- Never turn an unknown HDF5 container into an assumed XAS/Raman dataset without inspecting its internal metadata and axes.

## Epistemic categories
- Supplied observation/result.
- Derived finding with reproducible method.
- Literature-supported statement with source location.
- Mechanistic interpretation or hypothesis.
- Unknown / author input required.

Never collapse these categories. Label uncertainty and alternatives. If evidence is insufficient, use INSUFFICIENT_EVIDENCE rather than filling gaps.

## Output contract
Create durable files: data inventory; ingestion/extraction manifest; analysis scripts/results where applicable; literature source records; evidence records; claim ledger; manuscript; self-audit; and unresolved author queries.
