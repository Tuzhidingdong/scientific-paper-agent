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
10. For prose drafted or materially revised in this Change Request, apply the **integrated academic style editing rules below** within the same Worker A task. This is part of this already-loaded scientific-analysis-writing Skill; do not require a separate `skill`-tool invocation or another worker/session. The companion `.agents/skills/academic-style-editing/SKILL.md` contains the detailed reference policy and may be read directly when available, but it is not a runtime dependency. Audit before rewriting; make selective edits for clarity, natural academic flow and author-appropriate voice. Do not reprocess untouched sections. Skip this pass for data-only, figure-asset-only, formatting-only, and verbatim-preservation tasks. New or materially revised figure/table caption prose remains in scope.
11. Re-check affected claims, citation links, figure/table references, numerical consistency and applicable core academic baseline rules after the style pass.
12. If the user requests integration or a full-paper draft, reconcile all current project materials and stale dependencies before drafting the requested scope.
13. Worker A alone edits manuscript content. Respond to Worker B/Worker C findings only when those reports are part of the current task or author instruction.


## Integrated academic style editing rules

Apply these rules to prose written or materially revised in the active Change Request. The separate `academic-style-editing` companion skill is a detailed reference, not a required runtime tool call.

- Audit before rewriting. Identify the real issue: generic openers, inflated significance, promotional wording, filler, repetitive connectives, empty intensifiers, padded contribution claims, needless synonym cycling, or clause-stacked sentences.
- Prefer clear, direct, specific scientific English in the author's established voice. Use prior author writing samples when available; otherwise use restrained, venue-appropriate prose. Leave already-good passages unchanged.
- Improve wording selectively. Do not mechanically blacklist words, ban em dashes, enforce arbitrary sentence-length limits, or make technical prose artificially terse, casual, or conversational.
- Preserve legitimate scholarly conventions: evidence-tied hedging, passive voice when appropriate, first-person plural "we", technical terms, definitions, equations, symbols, and discipline-specific syntax.
- Never alter numerical values, ranges, significant figures, units, sample counts, statistics, chemical formulae, oxidation states, charges, subscripts, superscripts, variables, equations, methods, computational settings, software versions, sample IDs, figure/table/equation identifiers, or cross-references for stylistic reasons.
- Preserve every citation identity and its support relationship. Do not remove verified citations to reduce citation density or change citation keys, bibliography records, DOIs, URLs, or author names.
- Before changing claim strength, inspect its linked evidence and claim-ledger status. Never invent evidence or strengthen a claim. If a safe wording cannot be justified, leave it unchanged and flag `NEEDS_AUTHOR_INPUT` or `INSUFFICIENT_EVIDENCE`.
- Do not turn an interpretation into an observation or association into causation. Preserve limitations and uncertainty.
- For explicit funding-proposal tasks only, retain appropriate vision while checking each aim and promised outcome against real feasibility evidence. Never invent preliminary results, funding, partners, or letters.
- Return a concise style note: edits made or intentionally skipped, any claim wording affected, and confirmation that scientific and bibliographic invariants were checked.
- This pass improves academic communication; it must not be used to disguise AI authorship, evade detection, or bypass venue disclosure policies.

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
