---
name: manuscript-formatting
description: Create, format and mechanically audit editable scientific manuscripts, tables and figure placement using SMAF GENERAL_BASELINE or a journal-specific profile.
---

# Manuscript Formatting

1. Read `docs/manuscript_formatting_standard.md` and the applicable journal profile. A current official journal guide overrides GENERAL_BASELINE.
2. Never overwrite the author's source DOCX. Create a new output path or an explicit working copy.
3. Use `smaf-docx-template` only when a fresh template is requested; do not replace a manuscript with a blank template.
4. Use named styles rather than scattered direct formatting. Keep main text Times New Roman 12 pt, black and double-spaced; captions and references single-spaced.
5. For tables, preserve all values and ordering, then call `smaf.manuscript.formatting.format_table(table)`. Confirm units, header labels, notes, significant figures and first in-text citation.
6. For figures, follow `docs/scientific_figure_standard.md`, preserve editable plotting code and source artifact links, export PNG/TIFF, and run figure QC before insertion.
7. Insert a figure only with its matching QC report and after its first in-text citation. Keep image and caption together.
8. Run `smaf-docx-qc` on the new DOCX. Fix every FAIL; do not relabel a failure as a pass.
9. Report mechanical checks separately from visual review. Inspect affected pages/elements when layout risk warrants it. Full-document PDF rendering and page-by-page inspection are optional, not routine mandatory gates.
10. Never claim journal compliance solely from GENERAL_BASELINE checks. Record unresolved journal-specific requirements for Worker C or the author.
