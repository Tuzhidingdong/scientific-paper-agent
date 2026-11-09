# SMAF Manuscript Formatting Standard — GENERAL_BASELINE

Version: 1.0  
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

## Tables

- Use a neutral black Table Grid baseline; no theme-blue or decorative shading.
- Use a non-empty header row and mark it to repeat when a table spans pages.
- Cell text: Times New Roman, 10 pt, black, single-spaced, vertically centred.
- Keep units in headers where practical; use consistent significant figures and decimal alignment.
- Define abbreviations and symbols in table notes; do not rely on colour alone.
- Preserve source values and row/column order when applying formatting.
- Every table must be cited in the manuscript and have a concise caption.
- Avoid splitting a row across pages where the word processor permits; inspect long tables visually.

## Figures

See [scientific_figure_standard.md](scientific_figure_standard.md). Figure-internal typography and raster export requirements are governed separately from Word captions.

## Automated checks and review boundary

- `smaf-docx-template` creates a fresh editable baseline template and refuses overwrite unless `--force` is supplied.
- `smaf-docx-qc` checks page geometry, styles, text runs, paragraph overrides, table structure and embedded figure placement.
- `format_table(table)` applies the baseline table profile without changing cell values.
- `smaf-insert-figure` requires a matching `PASS_WITH_VISUAL_REVIEW` figure QC report and inserts after the first in-text citation.
- A mechanical pass is not proof of journal compliance, correct pagination, table readability, scientific validity or visual quality. Inspect only the pages/elements relevant to the task; full-document PDF rendering is optional and must not be a mandatory step for routine edits.

## Journal override

Worker C must retrieve the current official author instructions or template, record the source URL and retrieval date, and map deviations from this baseline. Do not silently blend journal-specific requirements into the general profile.
