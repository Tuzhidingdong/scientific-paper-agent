# SMAF Scientific Figure Standard — GENERAL_BASELINE

Version: 1.0  
Status: General fallback; current official journal instructions override this profile.

## Typography and appearance
- Typeface: Arial for all figure text.
- Non-panel-label text: 7 pt at final publication size.
- Text and axes: black unless colour encodes data.
- Panel labels must be consistent and restrained; do not shrink other labels to accommodate them.
- Avoid decorative titles inside figures unless required by the journal.
- Use consistent line weights, marker sizes, axis formatting and panel spacing.
- Axis labels must include units where applicable; legends must identify series unambiguously.
- Do not crop uncertainty intervals, data points, scale bars or meaningful content.

## Layout and export
- Prepare one-column (default 89 mm) and three-column (default 183 mm) layouts where feasible.
- Keep aspect ratio and legibility at final placement size.
- Deliver a lossless PNG preview and TIFF publication export. For Matplotlib sources, `smaf.figures.quality.export_figure(fig, output_stem, width_mm=89, dpi=300)` or `width_mm=183` exports the requested physical width while preserving aspect ratio, records the requested/render DPI, and writes a JSON QC report bound to both file hashes. The helper does not apply `bbox_inches="tight"` or silently upscale source data.
- Default raster resolution: at least 300 dpi at intended final width; follow stricter journal rules.
- Preserve editable plotting code and exact input data for every panel.
- Record software/version, plotting parameters, source artifact IDs and SHA-256 hashes.
- Do not upscale a low-resolution image and claim additional detail.

## Scientific integrity
- Every series and panel maps to registered source artifacts or documented derived results.
- Record transformations, exclusions, normalization, smoothing, fitting and uncertainty calculations.
- Preserve raw observations and record exclusions or failed runs.
- Values, units, sample identities and group labels must agree with source data.
- Do not distort axes or encodings to exaggerate effects or combine incompatible conditions without rationale.

## Automated quality gates
Raster QC checks PNG/TIFF existence, readability, actual formats, DPI metadata, pixel width
for one- and three-column placement, matching dimensions, file sizes and SHA-256 hashes.
It cannot determine font family, point size, clipping, panel balance, scientific validity
or whether a plot is misleading. Those require source inspection and visual review.
A passing report therefore means PASS_WITH_VISUAL_REVIEW, never unconditional approval.

## Journal override
Worker C retrieves current official figure instructions and records source URL and retrieval
date. Journal-specific dimensions, formats, resolution, colour modes, fonts and file limits
override this baseline; never silently modify the general standard.
