# SMAF Scientific Figure and Table Standard v1.1

**Mandatory SMAF house style.** Nature Portfolio guidance is the primary visual reference. This is a strict common default, not a claim that all publishers impose identical values. The exact target journal's current official rules override only the conflicting property, and every override must be recorded.

## 1. Hard defaults

- Typeface: **Arial only**. No silent font substitution. If Arial is unavailable, generation fails.
- All text: **exactly 7 pt, pure black (#000000)**. This includes axes, ticks, legends, annotations, colour bars, scale-bar labels, table content and footnotes.
- Sole exception: panel labels are **8 pt, bold, black Arial**.
- White background. No gradients, shadows, decorative borders or coloured text.
- No overall title inside the plotting area by default. Put the descriptive title and explanation in the manuscript caption.
- Data series use the approved Wong palette. Text remains black regardless of data-series colours.
- Compose at final physical dimensions. Do not shrink text to make an overcrowded figure fit.

## 1A. Canonical machine-readable figure policy

The framework-wide visual defaults are defined in `policies/figure_visual_baseline.yaml` and validated by `schemas/figure_visual_baseline.schema.json`. Width profiles, typography, line-width floor, categorical palette, continuous colormaps, raster requirements, supported plot types and finite layout templates must be read from this baseline rather than redefined independently in Skills or renderer code.

A structured `FigureSpec` is validated with `schemas/figure_spec.schema.json`. It may specify scientific purpose, key message, width profile, a finite layout template, ordered panels, source ART IDs, Claim IDs, plot type, data-field bindings, axis semantics and limitations. It must not supply panel coordinates, arbitrary dimensions, font settings, colours, gaps, line widths or renderer code.

A policy-only proposal can be checked and resolved with:

```powershell
smaf-figure-policy resolve --project-root <project> --figure-spec <project-relative-figure-spec.json>
```

The command writes an immutable effective-policy snapshot under `plans/figure_policies/records/`. It requires the current author-approved Blueprint and only author-selected, hash-valid ART sources. Policy resolution is a separate stage from rendering; the bounded deterministic Panel Renderer and fixed-grid Figure Composer are implemented and invoked by `smaf-figure-render` below.

Journal-specific figure rules are not accepted from a standalone JSON that self-declares `VERIFIED`. A journal override must bind to a completed Worker C handoff, the exact hash-verified compliance report output, the same journal/article type/submission stage, and passing Worker C checks that carry the exact structured figure-rule values. If any evidence is missing or conflicts with the framework constraints, resolution stops.

## 1B. Structured rendering contract

The initial deterministic renderer is invoked after a FigureSpec has been approved and a policy snapshot has been resolved:

```powershell
smaf-figure-policy resolve --project-root <project> --figure-spec plans/figures/specs/Figure_1.json
smaf-figure-render --project-root <project> --figure-spec plans/figures/specs/Figure_1.json --policy-record plans/figure_policies/records/FPOL-<id>.json --output-stem figures/Figure_1
```

The renderer currently supports line, scatter, bar/grouped-bar, errorbar, heatmap, contour and registered raster-image panels. Numeric panels require registered CSV/TSV source files and explicit column bindings. Heatmap/contour inputs must form a complete rectangular numeric grid. Bar categories must be unique within each series; the renderer never silently aggregates repeated categories. Unsupported file formats or missing columns fail explicitly.

The runner creates a reproducible Python script that loads the publication style before rendering and exports only through `smaf.figures.quality.export_figure`. The result bundle includes that script, the FigureSpec, effective policy record, QC JSON and exactly the formats selected by the policy (PDF and TIFF are mandatory; default policy also produces SVG and PNG). Bridge requires the effective policy record and verifies its identity/hash alongside the QC/export hashes and approved ART source bytes.

Panel geometry is Python-owned: layout templates, panel dimensions, margins, gaps and minimum panel sizes come from the canonical baseline. The project semantic registry assigns a stable palette colour to each entity and never silently changes an existing assignment. A full palette or unsupported layout is a hard error, not a reason to reuse a colour or squeeze the figure.

This is an initial bounded renderer, not a universal plotting engine. New plot families require a schema decision, deterministic renderer implementation, negative tests and explicit acceptance before registration in the supported plot-type list.

## 2. Figure width and height

| Profile | Width | Use |
|---|---:|---|
| one_third | **61 mm** | Narrow one-third-page/column-width figure |
| single_column | **89 mm** | Standard single-column figure |
| double_column | **183 mm** | Full-width, two-column figure |

- SMAF default maximum height: **230 mm**. This is deliberately more generous than many journal page-area limits; a stricter target-journal limit takes precedence.
- Select one of the three named width profiles. An intermediate width requires a recorded journal requirement or layout justification.
- Record profile, width and height in the FigureSpec. Use physical units, not arbitrary pixel sizes.
- Multi-panel figures use a consistent grid, aligned axes where appropriate, even spacing and reading order left-to-right, top-to-bottom.
- Do not use tight bounding-box export to silently alter the specified physical dimensions. Control margins within the canvas.

## 3. Typography and panel labels

- Arial only. If the font cannot be located, fail with FONT_NOT_AVAILABLE. Do not silently fall back to Helvetica, Liberation Sans or DejaVu Sans.
- All visible text objects are 7 pt black, including axis labels, tick labels, legends, annotations, colour-bar labels and scale-bar text.
- Panel labels are lowercase a, b, c ...; Arial 8 pt bold black; placed consistently at the upper-left of each panel without obscuring data.
- Mathematical notation must use correct Greek letters, superscripts, subscripts and scientific notation while preserving the required rendered size.
- PDF must embed TrueType fonts (Matplotlib PDF/PS font type 42); SVG text should remain editable text.

## 4. Colour

Default categorical palette (Wong colour-blind-friendly palette):

| Name | Hex |
|---|---|
| Black | #000000 |
| Orange | #E69F00 |
| Sky blue | #56B4E9 |
| Bluish green | #009E73 |
| Yellow | #F0E442 |
| Blue | #0072B2 |
| Vermilion | #D55E00 |
| Reddish purple | #CC79A7 |

- Use only as many colours as needed. Assign colours by sample/material/condition identity, not by incidental plotting order.
- Keep the same entity colour across every figure in a manuscript; maintain a project-level colour mapping.
- Combine colour with marker shape or line style where needed. Do not rely on hue alone.
- Avoid red/green-only contrasts and rainbow/jet maps.
- Continuous data use perceptually ordered sequential/diverging maps appropriate to the variable (default sequential: viridis). Colour bars identify quantity and unit.
- Text is never coloured. White background is mandatory.

## 5. Lines, axes, legends and statistics

| Element | Default |
|---|---:|
| Data lines | 1.0 pt |
| Axis spines | 0.7 pt |
| Major/minor ticks | 0.7 / 0.6 pt |
| Minimum meaningful line | 0.25 pt |
| Markers | 4 pt |
| Error-bar caps | 2.5 pt |

- Solid lines by default; dashed/dotted lines only encode meaningful distinctions.
- Every quantitative axis identifies quantity and unit, e.g. Current density (mA cm⁻²). No unexplained abbreviations or missing units.
- Tick values use sensible significant figures; avoid unnecessary decimals and overcrowding.
- No misleading truncation, broken axes or arbitrary limits. Log scales and non-zero baselines require scientific justification and clear indication.
- Gridlines off by default. Add only sparse, subtle gridlines when they improve quantitative reading.
- No in-plot title by default. Use the manuscript caption.
- Legends must not obscure data; remove redundant entries and frames.
- Error bars must represent actual SD, SEM, confidence intervals or another defined statistic. State the definition and sample size n in the caption. Distinguish independent from technical replicates.
- Do not add unsupported smoothing, fits, uncertainty bands, significance markers or interpolated data.

## 6. Raster images and microscopy

- Photographic/microscopy raster components: minimum 300 dpi at final placed size.
- Mixed raster/vector compositions: minimum 500 dpi for raster components if flattened; prefer vector PDF/SVG with original high-resolution raster embedded.
- Pure line-art raster fallback: minimum 1000 dpi; vector is preferred.
- Default TIFF export: 600 dpi, RGB. A stricter journal-specific resolution/colour mode overrides this.
- Never claim resolution has improved by upscaling. Preserve original image data and record all processing.
- Brightness/contrast adjustments must be uniform and recorded. Never add, remove, move, conceal or selectively enhance scientific features.
- Use calibrated scale bars rather than magnification labels. Never infer calibration visually.
- Identify joins, crops and composite regions. Do not make separate fields/exposures appear continuous.

## 7. Required figure deliverables

Every figure must retain:
1. Editable plotting source.
2. Source artifact IDs, file hashes, selected columns/ranges and transformation parameters.
3. FigureSpec and approved deviations.
4. PDF vector master for plots/diagrams, with embedded TrueType fonts.
5. SVG editable vector/text output where applicable.
6. **TIFF raster deliverable, default 600 dpi RGB.**
7. PNG preview (not the publication master).
8. Generation record: software versions, actual font, dimensions, DPI, source hashes and warnings.
9. QC report with PASS/FAIL/NEEDS_VISUAL_REVIEW states.

For image-only figures, PDF/SVG may embed raster content, but TIFF is still mandatory. Never use screenshots as master figures. Do not flatten vector elements unless required by the target journal.

## 8. Figure titles and captions

- Do not put an overall title inside the figure by default.
- The manuscript caption contains the figure number, concise descriptive lead sentence, panel-by-panel explanation, sample/condition definitions, abbreviations, units, statistical methods, n, error-bar meaning and relevant processing.
- Artwork panel labels and caption panel references must match exactly.
- In-plot text is limited to axes, legends, panel labels, scale bars and concise annotations needed to interpret data.
- A title exception requires a documented reason in FigureSpec and journal review.

## 9. Table standard

Tables are editable, structured manuscript objects, never screenshots of spreadsheets.

### Typography and layout
- Arial only; every table text element and footnote is exactly 7 pt, pure black.
- Caption/title sits above the table in the manuscript, not as a table row. Footnotes sit below.
- Fit to manuscript text width. Do not shrink text to fit a wide table; use landscape orientation, split logically, or move extended data to supplementary files.
- Maintain readable row height and cell padding.

### Rules and shading
- Default three-rule layout: top rule, rule below header, bottom rule.
- No vertical gridlines by default.
- No full-cell grid boxes, coloured fills, gradients, decorative borders or alternating coloured rows.
- Header is bold (still 7 pt, black); additional horizontal rules only separate meaningful groups.

### Content
- Column headings identify variable and unit, e.g. Capacity (mAh g⁻¹); do not repeat units in every cell.
- Left-align text; align numerical values by decimal place where practical.
- Comparable columns use consistent significant figures/decimal places reflecting measurement uncertainty.
- State n, uncertainty/statistical definition and test details in caption/footnote where relevant.
- Define abbreviations and missing-value symbols (e.g. em dash); never leave ambiguous blank cells.
- Avoid merged cells unless needed for hierarchical headers.
- Do not round, omit or selectively hide inconvenient results.
- Keep tables editable in DOCX/LaTeX/HTML. Never rasterize.
- Preserve CSV/XLSX source, source artifact IDs, transformation script, units, rounding rules and missing-value conventions for data-heavy tables.

## 10. Deterministic QC

A successful script run is not a QC pass. The QC workflow must inspect the live Matplotlib Figure before export and inspect output files afterwards.

Machine checks include: approved width profile; height limit; Arial availability and family on all text objects; exact 7 pt text/8 pt bold panel labels; pure-black text; no unapproved in-plot title; white background; line-width floor; Wong-palette colours across line, marker, collection and patch artists; approved perceptually ordered colormaps for continuous images/collections; existence of exactly the effective-policy-selected format set (PDF and TIFF mandatory); embedded Arial TrueType PDF fonts confirmed by `pdffonts`; TIFF DPI and RGB colour mode; dimensions; source script, FigureSpec, effective policy, source IDs/hashes and generation metadata. The QC report must record byte size and SHA-256 for every selected export, and all downstream delivery/registration/insertion gates must recheck those exact bytes and verify source ART hashes against the approved Blueprint snapshot and registered source files.

Visual balance, overlap, cropped labels, legend/data obstruction, image integrity and scientific appropriateness require human review. Mark these NEEDS_VISUAL_REVIEW, never PASS by assumption.

Table QC must inspect structured source/document representation where supported: Arial, 7 pt black, caption placement, units in headers, three-rule layout, no vertical rules/fills, numeric consistency and provenance. A raster table screenshot fails.

## 11. Journal overrides

Before submission, Worker C checks the current official instructions for the exact journal and article type. Record official URL/date, dimensions, font/size, line constraints, resolution by artwork type, file formats, colour mode, table requirements and every deviation. Override only the conflicting property, not the entire style. If the official rule is unclear or unavailable, mark NEEDS_AUTHOR_CONFIRMATION.

## 12. Official reference basis

- Nature Research Figure Guide: https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications/
- Nature Research Figure Guide, panel construction/export: https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/
- Nature final submission: https://www.nature.com/nature/for-authors/final-submission
- Elsevier artwork sizing: https://www.elsevier.com/about/policies-and-standards/author/artwork-and-media-instructions/artwork-sizing
- Elsevier artwork types: https://www.elsevier.com/about/policies-and-standards/author/artwork-and-media-instructions/artwork-types
- ACS submission and graphics: https://pubs.acs.org/page/4authors/submission_guide
- Wiley electronic artwork: https://authorservices.wiley.com/asset/photos/electronic_artwork_guidelines.pdf

Publisher guidance changes. Re-check the exact target journal before submission.
