# Using the SMAF figure QC/export workflow

Install the optional plotting dependencies in the SMAF environment:

```powershell
python -m pip install -e ".[plotting]"
```

The Arial font must be installed and visible to Matplotlib. SMAF intentionally fails rather than silently substituting another font.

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

The helper raises an error if deterministic appearance checks fail. A successful report is still marked PASS_WITH_VISUAL_REVIEW: the human must inspect overlap, clipping, scientific integrity, legend/data obstruction and visual balance.

## Command-line report check

```powershell
smaf-figure-qc --report figures/Figure_1.qc.json
```

This verifies that the QC report and required output files exist and that TIFF DPI metadata is present. The live-figure appearance checks happen inside export_figure before files are written.

## Important limitations

The checker currently validates Matplotlib Figure objects. It does not automatically validate figures exported by Origin, Excel, Illustrator or arbitrary third-party software. Such figures must be imported into the project, checked against the written standard, and manually reviewed; they must not be reported as machine-QC-passed.
