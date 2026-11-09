# Using the SMAF figure QC/export workflow

Install the optional plotting dependencies in the SMAF environment:

```powershell
python -m pip install -e ".[plotting]"
```

The Arial font must be installed and visible to Matplotlib. SMAF intentionally fails rather than silently substituting another font.

**PDF font audit prerequisite:** install Poppler so the `pdffonts` executable is available on PATH, then verify it with `pdffonts -v`. The exporter requires every PDF font to be embedded Arial TrueType. If `pdffonts` is missing, the report is marked `INCOMPLETE_EXTERNAL_CHECK`; if a font is substituted or not embedded, it is marked `FAIL`. Neither state is deliverable or accepted by the Bridge.

## Canonical policy and override evidence

Framework visual values are owned by `policies/figure_visual_baseline.yaml` and validated by `schemas/figure_visual_baseline.schema.json`. The publication Matplotlib style file is a compatibility profile and is checked against those baseline values.

A structured `FigureSpec` can be schema-validated and resolved into an immutable policy snapshot:

```powershell
smaf-figure-policy resolve --project-root <project> --figure-spec <project-relative-figure-spec.json>
```

This command resolves policy only; it does not render or compose the figure. The bounded Panel Renderer and fixed-grid Figure Composer are separate implemented stages, invoked through `smaf-figure-render` after policy resolution. The legacy Matplotlib route remains available for compatibility, but structured rendering exports through the audited SMAF QC path.

A journal override is accepted only when it references a completed Worker C handoff and its exact compliance-report output. The report path, file size and SHA-256 must match the Worker C result; every overridden value must appear verbatim in a passing official-source check. A standalone JSON field claiming `VERIFIED` is not sufficient evidence.

The resolved `raster_dpi` is passed through to TIFF/PNG export; the exporter must not silently fall back to its default DPI. Journal `allowed_output_formats` is applied to the actual output file set. PDF and TIFF remain mandatory because the current delivery gate requires embedded-font and raster DPI/colour-mode checks; a journal rule excluding either is unsatisfiable and blocks export. Stale files in formats excluded by the current policy also block reuse of that output stem.

## Minimal example

Save the plotting program as a real .py file in the manuscript project. Load the shared style before creating any artists:

```python
from pathlib import Path
import matplotlib.pyplot as plt

from smaf.figures.quality import export_figure

plt.style.use("styles/smaf_publication.mplstyle")

# 183 mm wide, 110 mm high; the dimensions are physical, not pixel values.
fig, ax = plt.subplots(figsize=(183 / 25.4, 110 / 25.4))
ax.plot(x, y, label="Sample A")
ax.set_xlabel("Potential (V)")
ax.set_ylabel("Current density (mA cm$^{-2}$)")
ax.legend()

# Panel labels are the only text allowed to be 8 pt.
ax.text(0.02, 0.96, "a", transform=ax.transAxes,
        fontsize=8, fontweight="bold", color="black", va="top")

report = export_figure(
    fig,
    output_stem="figures/Figure_1",
    profile="double_column",
    metadata={
        "source_artifact_ids": ["ART-EXAMPLE-001"],
        "source_hashes": ["<the exact SHA-256 of ART-EXAMPLE-001>"],
        "source_script": str(Path(__file__).resolve()),
        "figure_spec": {"figure_id": "Figure_1", "panels": ["a"]},
        "notes": [],
    },
)
print(report)
plt.close(fig)
```

Replace x/y with author-supplied or reproducibly derived data. Never invent artifact IDs or hashes. Use the exact values recorded by the project data registry.

## Width profiles

- one_third: 61 mm
- single_column: 89 mm
- double_column: 183 mm

Maximum house height is 230 mm unless the target journal is stricter. Set the figure size before creating axes and artists.

## Expected outputs

The export helper writes:
- Figure_1.pdf — vector master;
- Figure_1.svg — editable vector/text where applicable;
- Figure_1.tif — mandatory 600 dpi RGB raster;
- Figure_1.png — preview;
- Figure_1.qc.json — dimensions, provenance and QC status.

The helper raises an error if deterministic appearance checks fail. The QC JSON records SHA-256 and byte size for each PDF/SVG/TIFF/PNG export, and records the PDF font audit result. Only a confirmed embedded Arial TrueType audit permits `PASS_WITH_VISUAL_REVIEW`; a missing Poppler tool yields `INCOMPLETE_EXTERNAL_CHECK`. The human must still inspect overlap, clipping, scientific integrity, legend/data obstruction and visual balance.

## Command-line report check

```powershell
smaf-figure-qc --report figures/Figure_1.qc.json
```

This verifies that the QC report and required output files exist, every export still matches its recorded SHA-256/byte size, the TIFF DPI and RGB mode remain valid, and the PDF font audit is confirmed. The live-figure appearance checks happen inside `export_figure` before files are written. Editing an export after QC causes the command to fail.

## Important limitations

The checker currently validates Matplotlib Figure objects. It does not automatically validate figures exported by Origin, Excel, Illustrator or arbitrary third-party software. Such figures must be imported into the project, checked against the written standard, and manually reviewed; they must not be reported as machine-QC-passed.


## Mandatory execution gate (not a reminder)

A figure is not a deliverable merely because a plotting script ran or an image file exists.

1. Read `docs/scientific_figure_standard.md` and this guide before writing or changing plotting code.
2. Load `styles/smaf_publication.mplstyle` before creating the first artist.
3. Create the figure using its source data and FigureSpec. Do not use direct `fig.savefig()`, `plt.savefig()`, PIL export or another unvalidated path for any deliverable Matplotlib figure.
4. Export only through `smaf.figures.quality.export_figure`. It validates the live Matplotlib Figure **before** writing PDF, SVG, TIFF and PNG outputs and creates the companion `.qc.json` report.
5. Run `smaf-figure-qc --report figures/Figure_N.qc.json` and inspect the preview at the intended manuscript size. Machine PASS never replaces human visual review.
6. Include all four exports, the matching `.qc.json` report and the source plotting script in the Worker A/OpenCode result packet. Use `figure=...` for the figure and normal output kinds for its companion files.
7. Insert the QC-passed TIFF/PNG after the first in-text citation using `smaf-manuscript-insert-figure`; do not append all figures to the end of the manuscript.

### Runtime enforcement

The `smaf-bridge complete` and `smaf-bridge collect` operations inspect every figure-like output (including a figure file placed in a `figures/` folder or named `Figure_N`, even when incorrectly labelled `other`). They require:

- sibling PDF, SVG, TIFF and PNG files;
- a sibling `.qc.json` included in the same handoff, with status `PASS_WITH_VISUAL_REVIEW`;
- valid profile/physical dimensions, maximum 230 mm height, Arial 7 pt/8 pt panel labels, black text declaration and at least 600 dpi;
- TIFF readability, RGB mode, DPI metadata and pixel dimensions;
- a `pdffonts` audit confirming every PDF font is embedded Arial TrueType;
- SHA-256 and byte-size agreement between the report and each delivered export;
- SHA-256 and byte-size agreement between the report and the delivered plotting script;
- non-empty FigureSpec, source artifact IDs and corresponding SHA-256 values;
- the source plotting script included in the handoff. The bridge parses this Python script and requires it to load `styles/smaf_publication.mplstyle` via Matplotlib before its first `plt.figure()/plt.subplots()`, import `export_figure` from `smaf.figures.quality`, call it, and contain no direct `.savefig()` call.

A missing, failing, mismatched or malformed report raises a hard error before the result record is written. Changing the output kind from `figure` to `other` does not bypass detection. Collection repeats the checks after verifying output hashes, so modifying a report or figure after completion also blocks integration.

This gate enforces the Matplotlib deliverable route. External tools (Origin, Illustrator, Excel or third-party renderers) are not machine-certified by this validator; do not label them machine-QC-passed. They require a documented human/external-tool inspection route and must not be passed off as a Matplotlib QC result.

### Root cause addressed

Previously, the plotting rules lived in Skills and documentation, while `export_figure` and the `smaf-figure-qc` command were opt-in utilities. The bridge checked output existence and hashes but did not require a QC report. A worker could therefore bypass the approved exporter with raw `savefig` and still return the image successfully. The runtime gate above closes that gap at result completion and collection; the Skill instructions alone are not treated as enforcement.


Failure-state handling: the QC gate applies to outputs marked `completed`, because only completed figure bundles are eligible for integration. A `failed` or `blocked` worker result may retain partial/debug images for diagnosis, but the result remains non-integrable and those images must not be described as accepted figures. Collection does not promote such files into the manuscript.
