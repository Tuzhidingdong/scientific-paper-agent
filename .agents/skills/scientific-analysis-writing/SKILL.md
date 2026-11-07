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
6. Before creating or revising a DOCX manuscript, read `docs/manuscript_formatting_standard.md`; use the generated GENERAL_BASELINE template or the selected journal's current official template.
7. Draft/revise only requested content and re-check affected claims, citations, figure/table references and numerical consistency.
8. After every full-document generation or style-changing revision, run `smaf-manuscript-qc`. A formatting FAIL blocks a GENERAL_BASELINE-compliant deliverable; do not waive or silently relax a failed rule.
9. For every new or revised Figure, use the mandatory `export_figure` → `smaf-figure-qc` → bridge result gate. Direct Matplotlib `savefig`/ `plt.savefig` exports are not acceptable deliverables.
10. Insert a QC-passed Figure immediately after its first in-text citation with `smaf-manuscript-insert-figure`; keep the image and editable caption together. Do not collect figures at the end of the manuscript.

## Mandatory author and front-matter standard

Before generating or revising a title page, author block, affiliation list, author footnote or declaration, read `docs/author_and_front_matter_standard.md` and use `schemas/manuscript_metadata.schema.json` with `templates/manuscript_metadata.yaml`. Keep a canonical author-confirmed metadata record; generate journal-specific layouts from it. Worker C must check current official instructions for the exact journal, article type and peer-review model. Do not apply publisher-wide assumptions as if they were universal journal rules.

- Preserve author-approved name spelling, sequence and publication form. Never add, remove or reorder authors.
- Preserve exact affiliation identity and distinguish the institution where work was performed from a present/current address.
- Link affiliation markers and author notes to stable IDs; choose superscript letters, numbers, asterisks or daggers only in the journal-specific rendering layer.
- Do not infer corresponding authors, equal contribution, co-corresponding status, ORCID, emails, degrees, CRediT roles or declarations. Unknown information remains unresolved and is sent to the author.
- Check title length/capitalisation, running-title limits, author/affiliation layout, correspondence, footnote symbols, ORCID, CRediT, declarations and anonymisation requirements against dated official journal instructions.
- Cross-check manuscript files and submission-portal metadata for author order, names and affiliations. Authorship changes require explicit author confirmation and compliance with journal policy.

## Mandatory manuscript text-formatting standard

Before creating or revising any manuscript DOCX, read `docs/manuscript_formatting_standard.md` and apply its GENERAL_BASELINE profile unless a dated exact-journal profile overrides it.

- Manuscript prose, headings, author block, abstract, references, declarations, captions and editable tables: Times New Roman, 12 pt, pure black (`#000000`); manuscript title 14 pt bold black.
- Single-column A4, 1-inch margins, double line spacing throughout, paragraph spacing and first-line/hanging indents exactly as specified by the named paragraph styles.
- Use semantic Word styles only: Title, Heading 1, Heading 2 and Heading 3. Maximum three displayed heading levels; no manually typed section numbering or ad-hoc coloured headings.
- Keep headings, body paragraphs, hyperlinks, captions, references, headers and footers black. Hyperlinks may remain functional but must not render blue.
- Continuous line numbering and automatic page numbering are required in GENERAL_BASELINE.
- Generate from `smaf-manuscript-template` and run `smaf-manuscript-qc` after full-document generation or any style-changing revision. Formatting QC failure blocks delivery as GENERAL_BASELINE compliant.
- A journal's current official template overrides GENERAL_BASELINE presentation rules; record the exact source, retrieval date, article type and differences. Do not apply a generic publisher assumption to every journal.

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

When no publisher or journal is specified, automatically apply docs/cross_publisher_manuscript_baseline.md and docs/manuscript_formatting_standard.md in GENERAL_BASELINE mode. Do not stop drafting or ask the author to choose a publisher just to obtain formatting rules. Use its default article structure, abstract/keyword logic, section guidance, reference workflow, SI organisation, declarations and portable file package. Keep publisher-dependent choices provisional and easily convertible.

Apply docs/academic_baseline.md for non-negotiable integrity and evidence rules. References must be real and verifiable; Methods must report actual work; figures/results must be traceable; numerical claims must agree with records; conclusions must not exceed evidence. Worker C handles journal-specific overrides when a target journal is later selected.

## Output contract
Produce only outputs required by the Change Request. Do not force every task to create a complete manuscript.

## Mandatory academic-paper-only Word content contract

Before creating any DOCX, read docs/manuscript_content_contract.md and create a manuscript_output_contract conforming to schemas/manuscript_output_contract.schema.json. Declare document_class, article_type, requested_components and explicit_exclusions in the scoped Change Request. The document class and requested components are the hard content boundary.

- A manuscript DOCX or manuscript fragment may contain only content belonging to the requested academic-paper component(s). This applies to complete manuscripts, partial sections, one figure/caption and one table/caption.
- For a full manuscript, select the article-type structure. Original research normally follows an IMRAD-based structure, but Results/Discussion may be combined and section order/names remain journal-specific. Reviews, systematic reviews, methods papers, perspectives and computational/ML papers require structures appropriate to their article type.
- For partial work, do not add unrequested title pages, abstracts, keywords, introduction, methods, results, discussion, conclusions, references, declarations or other sections merely to make the DOCX look complete.
- For a figure-only Word deliverable, set document_class=figure_and_caption and requested_components=[figure_and_caption]. The DOCX body contains the requested figure artwork and one editable caption only. No extra figure title heading, Results/Discussion prose, Methods subsection, explanatory summary or QC certificate is permitted.
- Never place SMAF QC results, PASS_WITH_VISUAL_REVIEW, Artifact IDs, hashes, local paths, scripts, exported-file lists, DPI/font certificates, model/worker details, token usage, handoff IDs or execution notes in manuscript text. Keep them in separate project audit files and report them separately to the author.
- Do not treat the phrase "Nature Portfolio House Style" or a SMAF house-style statement as scholarly paper content or a publisher endorsement.
- Caption claims and numbers must remain evidence-linked. A caption describes what is shown; it must not become a Discussion section or make uncomputed mechanistic/kinetic claims.

For every Worker A DOCX output, use the deterministic path:
1. Create/modify the DOCX with semantic styles.
2. If and only if `journal_profile=null` or `GENERAL_BASELINE`, run `smaf-manuscript-normalize INPUT.docx --output NORMALISED.docx` to write explicit Times New Roman, pure black RGB and baseline sizes into every Word text run, including hyperlink runs. Never overwrite the source. Do not apply the GENERAL_BASELINE normalizer to an exact journal template.
3. Run `smaf-manuscript-content-qc NORMALISED.docx --document-class <declared-class> --component <component>` once per requested component.
4. For GENERAL_BASELINE, run `smaf-manuscript-qc NORMALISED.docx --document-class <declared-class> --component <component> --json formatting_qc.json` once per requested component. For a named journal profile, use its separately registered deterministic normalizer and QC profile.
5. Render the DOCX and visually inspect page breaks, figure/caption placement and readability.
6. Return only the requested manuscript DOCX as manuscript_content; keep QC/provenance records as separate audit outputs.

The runtime bridge repeats the content, typography and (for GENERAL_BASELINE) full-layout DOCX checks on completed Worker A deliverables. It rejects known internal production/audit text; every Word text run across story parts must have explicit Times New Roman, black RGB and the expected 12/14/10 pt size. A style-level declaration alone is insufficient. SMAF does not yet ship journal-specific DOCX normalizers/auditors; a named journal profile is blocked until its profile-specific rules are registered and tested.

When creating a Change Request for a bounded DOCX output, persist the document class and components directly in the Change Request. Example: `smaf-change create ... --document-class figure_and_caption --article-type original_research --manuscript-component figure_and_caption`. Do not dispatch a manuscript DOCX output without a declared component scope; the bridge enforces the selected document class and typography.
