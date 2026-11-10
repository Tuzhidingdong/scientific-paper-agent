# SMAF Manuscript Formatting Standard — GENERAL_BASELINE

Version: 1.1  
Status: General fallback. A current official journal template or author guide takes precedence.

## Manuscript text

- Page: A4, one column, 1-inch margins unless a journal specifies otherwise.
- Main text: Times New Roman, 12 pt, black, double-spaced.
- Heading hierarchy: no more than three levels; do not skip levels.
- Continuous line numbering and automatic page numbering are enabled in the baseline DOCX template.
- Figure and table captions: Times New Roman, 12 pt, black, single-spaced.
- References: Times New Roman, 12 pt, black, single-spaced, hanging indent.
- Header/footer: Times New Roman, 10 pt, black.
- Avoid direct paragraph formatting overrides; use named styles.

These are a reusable fallback profile, not universal academic requirements. A selected journal's current official guide or template takes precedence. The formatter must identify which profile was applied.

## Tables

- Use a neutral black Table Grid baseline; no theme-blue or decorative shading.
- Use a non-empty header row and mark it to repeat when a table spans pages.
- Cell text: Times New Roman, 10 pt, black, single-spaced, vertically centred.
- Keep units in headers where practical; use consistent significant figures and decimal alignment.
- Define abbreviations and symbols in table notes; do not rely on colour alone.
- Preserve source values and row/column order when applying formatting.
- Every table must be cited in the manuscript and have a concise caption.
- Avoid splitting a row across pages where the word processor permits; inspect long tables visually.

## Author-supplied figures

SMAF does not draw, plot, compose panels, crop, retouch, recolour, upscale, regenerate or otherwise alter figures. The manuscript formatter only embeds the image file supplied by the author, preserves its source file bytes, and manages placement, numbering, captions and in-text references. Caption meaning must be grounded in author explanations and traceable evidence.

## Automated checks and review boundary

- `smaf-docx-template` creates a fresh editable baseline template and refuses overwrite unless `--force` is supplied.
- `smaf-docx-qc` checks page geometry, named styles, text runs, paragraph overrides, table structure and embedded image placement.
- `format_table(table)` applies the baseline table profile without changing cell values.
- `smaf-insert-figure` inserts an author-supplied image after its first in-text citation; it does not require a figure-generation QC report.
- A mechanical pass is not proof of journal compliance, correct pagination, table readability, scientific validity or visual quality. Inspect only affected pages/elements when requested or when layout risk justifies it. Full-document rendering is optional.

## Journal override

Use the current official author instructions or template for the selected journal and article type. Record the source URL and retrieval date, map deviations from the general profile, and do not silently blend journal-specific requirements into the fallback profile.


## JSON format profiles

The formatter accepts a JSON profile with `smaf-docx-template --profile <profile.json>` and `smaf-docx-qc <document.docx> --profile <profile.json>`. The general profile template is `templates/general_manuscript_format_profile.json`; its schema is `schemas/manuscript_format_profile.schema.json`.

Profiles can set page width/height, four margins, font family, body/title/caption/reference/table/header-footer sizes, line spacing, one/two columns, line and page numbering, and per-style formatting overrides. A journal-specific profile should also record `source_url`, `source_retrieved_at` and `article_type`. Do not fill these fields from memory: derive the profile from the current official author guide or template, and retain the source/retrieval record. SMAF does not claim a generic profile is journal-compliant.


## Full manuscript assembly

Use `smaf-docx-build manuscript.md --output manuscript.docx --figures figures.json --profile general_manuscript_format_profile.json` to assemble a complete editable manuscript. The Markdown source contains the manuscript text and section headings. Author-supplied figures are represented by standalone placeholders such as `[[FIGURE:fig1]]`. The JSON manifest maps each placeholder to an image file, figure number and author-provided caption:

```json
{
  "figures": [
    {
      "id": "fig1",
      "number": 1,
      "path": "Figure1.tif",
      "caption": "Figure 1. Author-provided caption."
    }
  ]
}
```

Paths in the figure manifest are resolved relative to the manifest file. The builder requires an earlier in-text citation for each Figure and a preceding `Table N.` caption plus in-text citation for each Markdown pipe table. It preserves the source Markdown and image files, refuses to overwrite the DOCX unless `--force` is supplied, and returns the mechanical QC report. Supported Markdown is deliberately limited to headings, paragraphs, basic bold/italic, lists, pipe tables and Figure placeholders; inspect complex equations and special layouts manually.
