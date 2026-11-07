# SMAF Core Academic Baseline

## 1. Purpose and hierarchy

This is SMAF's framework-wide academic quality floor. It applies regardless of publisher or journal. It must be enforced before a manuscript is considered academically coherent, reviewed or ready for a journal-specific compliance pass.

It is separate from:
- journal-specific presentation requirements (reference style, word limits, headings, image formats, upload slots);
- field- or study-design-specific requirements (ethics, registration, reporting checklists, safety statements);
- author-owned decisions and declarations.

A journal can impose stricter requirements or a different presentation, but its style rules cannot waive research integrity, evidence traceability, bibliographic authenticity or truthful reporting.

## 2. Universal non-negotiable requirements

### 2.1 Research integrity and provenance
- No fabricated, altered, selectively invented or silently inferred measurements, methods, conditions, sample sizes, statistics, results, citations, DOIs, author contributions, funding, ethics approvals or declarations.
- Distinguish researcher-supplied values, deterministic derivations, literature facts, and interpretations/hypotheses.
- Every material numerical result must trace to a source artifact or reproducible analysis record.
- Any processed output used as evidence must record parent files, method, parameters, software/tool version and output hash.
- Missing or uncertain facts remain explicitly unknown or require author input.

### 2.2 Reference authenticity and completeness
- Every scholarly reference must correspond to a real, independently verifiable source. Never invent a citation, DOI, author list, title, journal, year, volume, pages or article number.
- Verify bibliographic metadata against an authoritative source (publisher record, DOI registry, trusted index or the source document itself). A search snippet alone is insufficient verification for a detailed claim.
- Every in-text citation must resolve to a complete bibliography entry or an explicitly identified citation type permitted by the journal (for example, personal communication where allowed).
- Every bibliography record must contain all bibliographic fields available from the authoritative source. Do not fabricate missing fields. Record unavailable fields and select the correct source type.
- Check citation-to-reference consistency, duplicate records, DOI/URL validity where applicable, retraction/correction notices where discoverable, and that each cited work actually supports the associated statement.
- A journal may change citation numbering, author truncation, punctuation, abbreviations and sorting. It may not make an invented or untraceable reference acceptable.

### 2.3 Methods and reproducibility
- Report only experiments, calculations, simulations, training procedures and analyses that were actually performed.
- Methods must include enough information to understand and, where feasible, reproduce the reported work. This includes relevant materials/samples, instruments, conditions, units, software and versions, computational settings, data processing and statistical procedures.
- If a necessary method detail is absent, ask the author or disclose the limitation; never fill it with a plausible standard procedure.
- Statistical analyses must be described consistently with the actual data and analysis records.

### 2.4 Data, statistics and uncertainty
- Identify the meaning of n, independent experimental units, technical replicates and repeated measurements when relevant.
- Report uncertainty/variation and statistical tests appropriate to the claim and study design. State the test, comparison, assumptions/checks where relevant, significance threshold and exact or appropriately reported p-values when inferential statistics are used.
- Do not imply statistical significance from visual separation alone.
- Do not treat technical repeats as independent biological/experimental replicates without justification.
- Preserve failed, excluded, suspect and unused data in the project record. Material exclusions, outlier rules and deviations must be justified and reported when they affect interpretation.
- Numerical values, units, significant figures, rounding, uncertainty and conversions must be internally consistent across text, tables, figures and SI.

### 2.5 Claims, figures and conclusions
- Every important result claim must be supported by supplied data, a reproducible derivation or a verified literature source.
- Separate observations from causal/mechanistic interpretations and hypotheses. Consider plausible alternatives and acknowledge limitations.
- Conclusions must not exceed the scope, precision or certainty of the evidence.
- Every figure/table must have a traceable source or generation record, correct labels/units, unambiguous sample/condition identity and a caption sufficient to interpret it.
- Do not distort axes, omit inconvenient results without explanation, duplicate image content deceptively, or imply an unperformed analysis.
- All figures and tables cited in the text must exist, and all manuscript assets intended for the paper must be consistently numbered and referenced.

### 2.6 Internal consistency and scientific language
- Use consistent names for samples, materials, variables, symbols, abbreviations, equations and units.
- Define non-standard abbreviations and symbols at first relevant use.
- Ensure abstract, Results, Discussion and Conclusions do not contradict each other or report different values for the same result.
- Clearly identify limitations and distinguish established findings from speculation.

## 3. Conditional requirements driven by study design

These are hard requirements when their applicability conditions are met; they are not forced on unrelated studies:
- Human participants, identifiable human data or human biological samples: applicable ethics review/consent/privacy requirements and study-specific reporting requirements.
- Animal studies: applicable animal ethics approvals, welfare and reporting requirements.
- Clinical trials or registered prospective studies: applicable registry, protocol, participant flow, adverse-event and reporting requirements.
- Field sampling, protected species, controlled organisms, hazardous substances, radiation, pathogens or regulated materials: applicable permits, biosafety, radiation/safety and handling records.
- Research involving image-based quantification, omics, crystallography, computational chemistry, machine learning or other specialised designs: applicable field-specific reporting and validation requirements.
- Data/code sharing obligations: applicable funder, institutional, repository and journal requirements.
- Human authorship, contributions, funding, conflicts of interest and acknowledgements: report accurately where relevant and provide author confirmation where records are absent.

SMAF must determine applicability from project facts and ask when it cannot. It must not fabricate approval IDs, registry IDs, consent statements or funding.

## 4. Default manuscript preparation when no journal is specified

Apply docs/cross_publisher_manuscript_baseline.md and docs/manuscript_formatting_standard.md. Together they define the default article structure, title/abstract/keywords, section logic, strict Times New Roman 12 pt black DOCX formatting, double-spaced body text, single-spaced captions and references, paragraph spacing, heading hierarchy, first-citation figure placement, page/line numbering, references, figures/tables, Supporting Information, declarations, reporting-guideline selection and portable file package. This is a conservative working standard, not a claim of universal publisher compliance. When no target journal is known, continue writing under GENERAL_BASELINE; do not stop for a publisher choice and do not claim journal-specific compliance.

## 5. Journal-dependent requirements (not part of the universal baseline)

Worker C verifies these against current official instructions for the selected journal and article type:
- article structure and heading order;
- word/character limits, abstract style and keyword limits;
- citation numbering/author-date style, punctuation, abbreviations, sorting and reference display;
- figure/table dimensions, dpi, resolution, colour, fonts, accepted file formats and upload limits;
- graphical abstract, highlights, TOC artwork and other optional/required files;
- title-page/blinding rules and metadata-entry conventions;
- cover letter, reviewer forms, supplementary-material naming and upload slots;
- declaration wording, placement and templates where the journal specifies them.

The core baseline requires that the underlying information is truthful and complete where applicable. Worker C governs how the target journal wants it formatted or submitted.

## 6. Enforcement model

Each baseline rule is classified as:
- UNIVERSAL: applies to every scientific manuscript.
- CONDITIONAL_BY_STUDY: applies only if the study facts trigger it.
- AUTHOR_CONFIRMATION: the rule is universal/conditional but a human fact or decision is missing.

Each check is reported as:
- PASS
- FAIL
- NEEDS_AUTHOR_INPUT
- NOT_APPLICABLE
- NOT_CHECKED

A paper must not receive BASELINE_PASS if a universal rule fails, or an applicable conditional rule remains unresolved. NOT_CHECKED is not a pass.

A scoped task should re-check the rules affected by its changes plus global consistency checks that can be performed cheaply. A full baseline audit is expected at initial full-draft and final pre-submission milestones, not after every one-paragraph edit.
