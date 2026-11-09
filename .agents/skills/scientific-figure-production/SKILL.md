---
name: scientific-figure-production
description: Produce, export and quality-check scientific figures from registered project data.
---

# Scientific Figure Production

1. Read docs/scientific_figure_standard.md and the active journal profile, if any.
2. Confirm scientific message and panel allocation against the author-approved blueprint.
   Ask the author if the scientific message or data selection is ambiguous.
3. Use registered source artifacts; preserve raw files and never fabricate or selectively
   remove observations to improve appearance.
4. Keep plotting code, derived data, parameters, software/version and source artifact IDs.
5. When the source is a Matplotlib Figure, call `smaf.figures.quality.export_figure(fig, output_stem, width_mm=89, dpi=300)` for one-column artwork or set `width_mm=183` for three-column artwork; it writes matched PNG/TIFF files and a JSON report containing their paths and SHA-256 hashes. For non-Matplotlib sources, export equivalent files with the source tool and run the standalone QC command.
6. Run `smaf-figure-qc <figure.png> <figure.tif> --json <figure_qc.json>` for standalone exports. Do not run a second manual export over the outputs created by `export_figure`.
7. If QC fails, report failed checks and correct the source/export. Never bypass the gate
   or edit the report manually.
8. A passing report is PASS_WITH_VISUAL_REVIEW, not visual or scientific approval.
9. Only use a QC report for Word insertion when it lists the exact PNG/TIFF paths inserted.

Do not claim raster QC verifies Arial, 7 pt, panel alignment or clipping. Do not upscale
low-resolution images to pass. Do not force PDF rendering for every task; use it when
requested or when layout risk makes it worthwhile.
