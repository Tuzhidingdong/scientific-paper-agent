---
name: scientific-analysis-writing
description: Analyse researcher-supplied results, interpret evidence and draft or revise requested scientific manuscript content.
---

# Scientific Analysis and Writing

Use this skill for scientific interpretation, data analysis, manuscript drafting, revision or integration.

## Required sequence
1. Start with manuscript-project-management and the current scoped Change Request.
2. Register new files through scientific-data-ingestion; reuse existing parsed outputs unless source hashes/methods changed.
3. Preserve unknown units, conditions, software versions, sample counts and provenance explicitly.
4. Use deterministic tools for parsing, processing, fitting, statistics and plotting. Do not send large raw arrays to the LLM.
5. Update evidence and claim records before strengthening manuscript claims.
6. Draft/revise only the requested scholarly content and re-check affected claims, citations, figure/table references and numerical consistency.
7. For a GENERAL_BASELINE text manuscript, return a JSON content package conforming to `schemas/manuscript_content_package.schema.json`; do not create or format the final DOCX. The package's `template_id` and semantic slots determine placement. SMAF's Composer generates the DOCX from the registered template.
9. For every new or revised Figure, use the mandatory `export_figure` → `smaf-figure-qc` → bridge result gate. Direct Matplotlib `savefig`/ `plt.savefig` exports are not acceptable deliverables.
10. Insert a QC-passed Figure immediately after its first in-text citation with `smaf-manuscript-insert-figure`; keep the image and editable caption together. Do not collect figures at the end of the manuscript.

## Author and front-matter data


Before generating or revising a title page, author block, affiliation list, author footnote or declaration, read `docs/author_and_front_matter_standard.md` and use `schemas/manuscript_metadata.schema.json` with `templates/manuscript_metadata.yaml`. Keep a canonical author-confirmed metadata record; generate journal-specific layouts from it. Worker C must check current official instructions for the exact journal, article type and peer-review model. Do not apply publisher-wide assumptions as if they were universal journal rules.

- Preserve author-approved name spelling, sequence and publication form. Never add, remove or reorder authors.
- Preserve exact affiliation identity and distinguish the institution where work was performed from a present/current address.
- Link affiliation markers and author notes to stable IDs; choose superscript letters, numbers, asterisks or daggers only in the journal-specific rendering layer.
- Do not infer corresponding authors, equal contribution, co-corresponding status, ORCID, emails, degrees, CRediT roles or declarations. Unknown information remains unresolved and is sent to the author.
- Check title length/capitalisation, running-title limits, author/affiliation layout, correspondence, footnote symbols, ORCID, CRediT, declarations and anonymisation requirements against dated official journal instructions.
- Cross-check manuscript files and submission-portal metadata for author order, names and affiliations. Authorship changes require explicit author confirmation and compliance with journal policy.

## Template-driven manuscript output

For GENERAL_BASELINE text manuscripts, return one structured content package conforming to `schemas/manuscript_content_package.schema.json`. The Bridge checks its exact component scope against the Change Request and generates the DOCX from the registered Word template. Do not create, style or normalise the final DOCX. The DOCX template is the sole formatting source; the package contains academic content and semantic slots only. See `docs/structured_manuscript_generation.md`.

The Composer v1 handles text components. Figure/table insertion, panel composition and exact-journal templates are separate extensions and are not changed by this writing path.

## Mandatory figure and table appearance standard

Before generating/editing any figure or table, read docs/scientific_figure_standard.md. Never improvise styling.

- Read `docs/scientific_figure_standard.md` and `docs/scientific_figure_qc.md` before writing plotting code. Load `styles/smaf_publication.mplstyle` before creating any artists, then create the figure using the selected FigureSpec.
- The only acceptable Matplotlib delivery path is `smaf.figures.quality.export_figure(...)`, which validates the live Figure before writing files. Do not call `fig.savefig()`, `plt.savefig()` or another raw export for a deliverable figure.
- Figure width must be 61 mm (one-third), 89 mm (single column) or 183 mm (double column); maximum house height 230 mm unless the journal is stricter.
- Arial only. Missing Arial is a hard failure; no silent fallback.
- Every text element is exactly 7 pt and pure black; only panel labels are 8 pt bold black.
- No in-plot overall title by default; put descriptive information in the manuscript caption.
- Use the Wong palette for data series and preserve entity colours across all manuscript figures.
- Export PDF/SVG for vector content, mandatory TIFF at 600 dpi RGB, and PNG preview. Retain source script, FigureSpec, artifact IDs/hashes and QC report. Run `smaf-figure-qc --report Figure_N.qc.json` and include all four exports, the QC report and source script in the handoff as outputs.
- The runtime bridge rejects figure outputs without a PASS_WITH_VISUAL_REVIEW report, matching PDF/SVG/TIFF/PNG files, valid provenance, physical dimensions and TIFF DPI/pixel metadata. Changing the output kind to `other` does not bypass this check.
- Do not reduce font size or distort dimensions to fit. Redesign or split the figure.
- Manuscript-embedded, editable review-draft tables use Times New Roman 12 pt black and double spacing, matching manuscript text. Figure/table captions and references are single-spaced. Publication-ready standalone tables follow `docs/scientific_figure_standard.md`: Arial 7 pt black, three horizontal rules, no vertical rules/coloured fills, units in headers, consistent precision, caption above and footnotes below. Preserve CSV/XLSX source and provenance for data-heavy tables.
- Script success does not mean QC success. Mechanical failure blocks publication-ready status; visual/scientific checks remain NEEDS_VISUAL_REVIEW until reviewed.

## Scientific safeguards
- Never modify original_as_received artifacts. Derived outputs record parent artifact IDs.
- Preserve instrument metadata and preprocessing state for all modalities.
- Do not silently exclude failed experiments, outliers, duplicates or unfavourable results. Exclusions require author approval or a pre-approved rule.
- Distinguish supplied observations, derived findings, literature-supported statements, hypotheses and unknowns.
- Never invent missing conditions, units, references or results. If evidence is insufficient, state INSUFFICIENT_EVIDENCE.

## Cross-publisher default and core academic baseline

When no publisher or journal is specified, use the portable article-structure guidance in docs/cross_publisher_manuscript_baseline.md. Word presentation is supplied by the registered DOCX template, not by this Skill. Do not stop drafting or ask the author to choose a publisher just to obtain formatting rules. Use its default article structure, abstract/keyword logic, section guidance, reference workflow, SI organisation, declarations and portable file package. Keep publisher-dependent choices provisional and easily convertible.

Apply docs/academic_baseline.md for non-negotiable integrity and evidence rules. References must be real and verifiable; Methods must report actual work; figures/results must be traceable; numerical claims must agree with records; conclusions must not exceed evidence. Worker C handles journal-specific overrides when a target journal is later selected.

## Output contract
Produce only outputs required by the Change Request. Do not force every task to create a complete manuscript.

## Structured manuscript delivery

For GENERAL_BASELINE text writing, Worker A returns one `*.manuscript.json` content package conforming to `schemas/manuscript_content_package.schema.json`, labelled as `manuscript_content`. Its component slots must exactly match the Change Request. The runtime Bridge generates the DOCX from `general_original_research_v1` and performs content, typography and layout QC. Do not create a parallel DOCX or manually set Word formatting.

The DOCX template is the only formatting source. The package describes academic content and semantic placement only. Keep evidence IDs, provenance, hashes, QC and execution metadata in project records. This first Composer supports text components only; figure/table insertion and journal-specific templates remain separate typed extensions.

For figure-only or table-only tasks, continue using the existing scoped DOCX path until the dedicated figure/table Composer handlers are implemented. Do not change figure drawing, panel assembly or visual QC rules in this phase.
