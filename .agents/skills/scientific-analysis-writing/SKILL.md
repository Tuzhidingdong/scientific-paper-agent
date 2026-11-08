---
name: scientific-analysis-writing
description: Analyse researcher-supplied results, interpret evidence and draft or revise requested scientific manuscript content.
---

# Scientific Analysis and Writing

Use this Skill for scientific interpretation, data analysis, manuscript drafting, revision and integration.

## Workflow

1. Start with `manuscript-project-management` and the active scoped Change Request.
2. Reuse registered source files and cached interpretations. Re-interpret only when source hashes or the required interpretation have changed.
3. Preserve unknown units, conditions, software versions, sample counts and provenance. Never invent data, citations, experimental details or author facts.
4. Use deterministic tools for parsing, processing, fitting, statistics and plotting. Do not send large raw arrays to an LLM.
5. Update evidence and claim records before strengthening manuscript claims.
6. Do not draft or produce final figures before the latest manuscript blueprint is approved.
7. Work only on the requested components. Preserve unaffected manuscript content and project artifacts.

## Text manuscript output

For GENERAL_BASELINE text manuscripts, Worker A returns one `*.manuscript.json` package conforming to `schemas/manuscript_content_package.schema.json`, labelled as `manuscript_content`. Its component slots must exactly match the Change Request. The runtime Bridge generates the DOCX from the registered `general_original_research_v1` Word template and performs deterministic QC.

The package contains academic text and semantic slots only. Do not create or format the final DOCX. Do not put artifact IDs, evidence IDs, hashes, file paths, execution notes or QC information into academic prose; those remain in project records.

Read `docs/structured_manuscript_generation.md` for the package shape and template workflow. The Composer v1 supports text components only. Figure/table insertion and exact-journal template profiles are separate extensions. For a named journal profile, do not silently substitute GENERAL_BASELINE.

## Author and front matter

Before creating or revising author metadata, affiliations, correspondence or declarations, use `schemas/manuscript_metadata.schema.json` and `templates/manuscript_metadata.yaml`. Read `docs/author_and_front_matter_standard.md`. Names, author order, affiliations, ORCID, contribution roles and declarations must be author-confirmed; unknown facts remain unresolved.

## Figures and tables

Before generating or editing any figure or table, read `docs/scientific_figure_standard.md` and follow the existing exporter/QC workflow. These figure appearance and panel-composition rules are intentionally unchanged in this phase.

- Use `export_figure` and `smaf-figure-qc`; do not deliver raw Matplotlib exports.
- Include source scripts, FigureSpec, source artifact IDs and hashes in the separate project handoff/audit records.
- Place a QC-passed manuscript figure immediately after its first in-text citation using `smaf-manuscript-insert-figure`; keep the image and editable caption together.
- Keep editable review-draft tables distinct from publication-ready standalone tables.

## Final integration

Return the structured content package and other explicitly requested outputs. The Bridge creates and verifies the GENERAL_BASELINE DOCX. Scientific validity, claim support, visual figure quality and page-rendering appearance still require their appropriate evidence checks and author review.
