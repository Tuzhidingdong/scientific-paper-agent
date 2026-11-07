# SMAF Scientific Figure Standard v1.0

**Status:** Framework-wide default profile  
**Primary reference:** Nature Portfolio figure guidance  
**Compatibility intent:** Broadly compatible with common requirements from Nature Portfolio, Elsevier, ACS and Wiley. This is a conservative SMAF house standard, not a claim that every publisher mandates identical numerical values.

## 1. Scope and precedence

This standard governs the appearance and technical preparation of every figure generated for an SMAF manuscript: typography, colour, dimensions, line work, axes, panel layout, image resolution, export and source-file retention. It does not decide which scientific result belongs in a figure.

Apply rules in this order:

1. Research integrity and image/data provenance requirements are non-negotiable.
2. The selected journal's current official instructions override this profile only where they explicitly differ.
3. Otherwise, this SMAF profile applies to every figure, every worker and every plotting script.
4. A deviation requires a recorded reason in the figure specification; silent local style changes are prohibited.

Publisher requirements vary by journal and article type. Nature's 89/183 mm widths and 5–7 pt lettering are used as the default because they are explicit, practical reference dimensions. Elsevier's common 90/190 mm widths are close. The target journal must still be checked before final submission.

## 2. Canvas and physical dimensions

| Profile | Width | Intended use |
|---|---:|---|
| Single column | 89 mm | One-column figure |
| Double column | 183 mm | Full-width figure |
| Intermediate | 120–136 mm | Only when the target layout requires it |

- Default maximum figure height: 170 mm, unless the target journal specifies otherwise.
- Specify dimensions in millimetres or inches in the figure specification; do not rely on arbitrary pixel dimensions.
- Compose the figure at its intended final publication size. Do not create oversized artwork and rely on later reduction.
- Multi-panel figures must use a consistent panel grid, aligned axes where scientifically appropriate, consistent spacing and panel labels in reading order.
- Remove unnecessary whitespace, but do not crop labels, uncertainty bars, scale bars or data.

## 3. Typography

- Primary typeface: Arial.
- Permitted fallback when Arial is unavailable: Helvetica, Liberation Sans. Record the actual font used. Do not mix typefaces within a figure.
- Use sans-serif type for all ordinary labels, ticks, legends and annotations.
- Standard text size: 7 pt at final physical size.
- Minimum text size: 5 pt. Anything smaller fails quality control.
- Panel labels: lowercase bold a, b, c, etc., 8 pt, placed consistently.
- Use proper mathematical typesetting for Greek letters, superscripts, subscripts and scientific notation. Do not approximate symbols with visually similar characters.
- Use black or near-black text. Do not use colour as decoration for labels.
- Keep text editable in vector outputs. Do not convert text to outlines or rasterize it unnecessarily.
- Embed TrueType fonts in PDF output (Matplotlib PDF font type 42). Keep SVG text as text where possible.

## 4. Colour

### 4.1 Default categorical palette

Use the Wong colour-blind-friendly palette as the default categorical palette:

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

Use only as many colours as needed. Do not use the palette as a requirement to make every figure colourful.

### 4.2 Colour assignment rules

- The same sample, material, treatment, simulation condition or model must retain the same colour throughout a manuscript.
- Maintain a project-level colour mapping for recurring entities; do not reassign colours independently in each figure.
- Do not rely on hue alone: combine colour with marker shape, line style, fill or position where series must remain distinguishable.
- Check contrast against a white background and simulate common colour-vision deficiencies where practical.
- Avoid red/green-only contrasts and rainbow/jet maps.
- For continuous data, use a perceptually ordered, colour-vision-aware sequential or diverging map appropriate to the data. State the scale meaning and units.
- Do not use coloured text, gradients, shadows or decorative colour effects by default.
- RGB is the default working/export colour space. Convert only when the target journal or production workflow explicitly requires another colour space.

## 5. Lines, markers and axes

| Element | Default |
|---|---:|
| Data lines | 1.0 pt |
| Axis and tick lines | 0.7 pt |
| Minimum line width | 0.25 pt |
| Marker size | 4 pt |
| Error-bar cap size | 2.5 pt |

- Use solid lines by default; use dashed/dotted styles only to distinguish series or encode a meaningful category.
- Axis lines and tick marks must be visible.
- Label every quantitative axis with the measured quantity and unit, e.g. Current density (mA cm−2). Use accepted SI or field-standard notation consistently.
- Do not omit units, use ambiguous abbreviations, or place units only in the legend when they belong on the axis.
- Tick labels must be legible and use sensible significant figures. Avoid excessive tick density and unnecessary decimal places.
- Do not truncate axes or manipulate axis limits to exaggerate effects. Any non-zero baseline, broken axis, log scale or other non-obvious transformation must be scientifically justified and clearly indicated.
- Background gridlines are off by default. Add subtle gridlines only when they materially improve quantitative reading.
- Do not add chart titles inside the plotting area by default; use the manuscript caption unless a title is necessary to interpret a standalone graphic.
- Legends must not cover data. Remove redundant legend entries and unnecessary frames.

## 6. Statistical and uncertainty presentation

- Error bars must correspond to the actual reported statistic (SD, SEM, confidence interval or other interval); define them in the caption.
- State exact sample size n and distinguish independent replicates from technical repeats where relevant.
- Do not add error bars, smoothing, fitted curves, significance markers or confidence bands unless supported by the source data and analysis record.
- Statistical annotations must identify the comparison and use a consistent notation; exact values should be reported where required by the journal or appropriate to the analysis.
- Plot individual observations where useful and avoid bar charts that conceal distributions when a more informative representation is suitable.

## 7. Raster images, microscopy and composite figures

- Photographic and microscopy content: at least 300 dpi at final physical size.
- Mixed raster/vector artwork: at least 500 dpi for raster components when exported as a raster composite; prefer vector PDF/SVG with original high-resolution raster images embedded.
- Pure line art raster fallback: at least 1000 dpi. Vector is preferred for plots, text and diagrams.
- Do not artificially upscale a low-resolution image and claim that its effective resolution has improved.
- Preserve original image data. Brightness, contrast or colour adjustments must be applied transparently and must not obscure, remove, move, add or selectively enhance scientific features.
- Use scale bars rather than magnification labels. Keep scale bars and labels editable/separate from the original image where feasible.
- Identify joins, crops or composite regions clearly; do not make unrelated fields/exposures appear to be one continuous image.
- Do not remove background features or selectively process regions to make a result appear stronger.

## 8. Export and deliverables

Every generated figure must retain:
1. Editable plotting source (Python script/notebook or native source where appropriate).
2. The source data/artifact IDs and hashes used to generate it.
3. The figure specification and any non-default style overrides.
4. A vector publication output: PDF and/or SVG for plots, diagrams and text.
5. A high-resolution raster output when required: TIFF or PNG, with resolution appropriate to the content and target journal.
6. A short generation record including software versions and any warnings.

Default export settings:
- PDF: embed TrueType fonts; use vector paths/text for vector elements.
- SVG: preserve editable text where possible.
- Raster: RGB, tightly cropped, 300 dpi minimum for photographs; use 500 dpi for mixed composites and 1000 dpi for pure line-art raster fallback.
- Never use a screenshot as the master publication figure.
- Do not flatten vector elements into a bitmap unless required by the target journal.

## 9. Required quality-control checklist

A figure is not publication-ready until all applicable checks pass:

- [ ] Correct final physical width and height.
- [ ] One consistent approved typeface; text is 5–7 pt except panel labels at 8 pt.
- [ ] Axis labels contain correct quantities and units.
- [ ] Axis/tick marks and data lines remain visible at final size; no line is below 0.25 pt.
- [ ] Colour choices are distinguishable and not dependent on red/green contrast alone.
- [ ] Entity-to-colour mapping is consistent with other figures in the manuscript.
- [ ] No rainbow/jet map or decorative effects.
- [ ] Legends, labels, panel letters, scale bars and error bars are legible and do not obscure data.
- [ ] Error bars/statistics and n are defined and traceable to the analysis.
- [ ] No unexplained axis truncation, transformation, omitted data or image manipulation.
- [ ] Raster components meet effective resolution at final size.
- [ ] Vector output is editable and fonts are embedded.
- [ ] Source script, data lineage, specification and generation record are retained.

Checks that cannot be verified mechanically must be marked NEEDS_VISUAL_REVIEW, not silently treated as PASS.

## 10. Journal-specific override record

Before final submission, Worker C must inspect the current official instructions for the exact journal and article type. Record:
- journal and article type;
- official guideline URL and date checked;
- required column width/maximum height;
- font family and size;
- line-width constraints;
- resolution by artwork type;
- accepted file formats and colour space;
- any special rules for microscopy, chemical structures, graphical abstracts or supplementary figures;
- each deviation from this SMAF profile and its reason.

Do not invent a publisher rule from a general convention. If the journal's instruction is unclear or unavailable, mark it NEEDS_AUTHOR_CONFIRMATION.

## 11. Reference basis

This profile is informed by the following official or publisher-hosted guidance:

- Nature Research Figure Guide — specifications, text, colour, resolution and scale bars: https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications/
- Nature Research Figure Guide — panel construction, figure dimensions and fonts: https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/
- Nature final submission guidance: https://www.nature.com/nature/for-authors/final-submission
- Elsevier artwork sizing: https://www.elsevier.com/about/policies-and-standards/author/artwork-and-media-instructions/artwork-sizing
- Elsevier artwork types: https://www.elsevier.com/about/policies-and-standards/author/artwork-and-media-instructions/artwork-types
- Elsevier colour accessibility and image integrity: https://www.elsevier.com/about/policies-and-standards/author/artwork-and-media-instructions
- ACS manuscript submission and graphics guidance: https://pubs.acs.org/page/4authors/submission_guide
- Wiley electronic artwork guidelines: https://authorservices.wiley.com/asset/photos/electronic_artwork_guidelines.pdf

Publisher instructions change. Re-check the official target-journal page before final submission.
