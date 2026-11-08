"""Deterministic appearance checks and publication exports for Matplotlib figures."""
from __future__ import annotations

import argparse
import json
import math
import hashlib
import sys
import shutil
import subprocess
from pathlib import Path
from typing import Any

MM_PER_INCH = 25.4
WIDTHS_MM = {"one_third": 61.0, "single_column": 89.0, "double_column": 183.0}
MAX_HEIGHT_MM = 230.0
TEXT_PT = 7.0
PANEL_PT = 8.0
BLACK = (0.0, 0.0, 0.0, 1.0)
PALETTE = {
    (0.0, 0.0, 0.0, 1.0),
    (0.902, 0.624, 0.0, 1.0),
    (0.337, 0.706, 0.914, 1.0),
    (0.0, 0.620, 0.451, 1.0),
    (0.941, 0.894, 0.259, 1.0),
    (0.0, 0.447, 0.698, 1.0),
    (0.835, 0.369, 0.0, 1.0),
    (0.8, 0.475, 0.655, 1.0),
}


def _rgba(value: Any) -> tuple[float, float, float, float] | None:
    try:
        from matplotlib.colors import to_rgba
        return tuple(round(float(x), 5) for x in to_rgba(value))
    except Exception:
        return None


def _is_panel_label(text: Any) -> bool:
    value = text.get_text().strip()
    return value in set("abcdefghijklmnopqrstuvwxyz") and text.get_fontweight() in {"bold", "heavy", "700", 700}


def validate_figure(fig: Any, profile: str, *, allow_title: bool = False) -> list[dict[str, str]]:
    """Return deterministic violations for a live Matplotlib Figure."""
    from matplotlib import font_manager

    errors: list[dict[str, str]] = []
    if profile not in WIDTHS_MM:
        return [{"code": "INVALID_WIDTH_PROFILE", "detail": profile}]
    width_in, height_in = fig.get_size_inches()
    width_mm, height_mm = width_in * MM_PER_INCH, height_in * MM_PER_INCH
    if not math.isclose(width_mm, WIDTHS_MM[profile], abs_tol=0.5):
        errors.append({"code": "WIDTH_MISMATCH", "detail": f"{width_mm:.2f} mm; expected {WIDTHS_MM[profile]:.0f} mm"})
    if height_mm <= 0 or height_mm > MAX_HEIGHT_MM:
        errors.append({"code": "HEIGHT_OUT_OF_RANGE", "detail": f"{height_mm:.2f} mm; maximum {MAX_HEIGHT_MM:.0f} mm"})
    try:
        font_manager.findfont("Arial", fallback_to_default=False)
    except Exception:
        errors.append({"code": "FONT_NOT_AVAILABLE", "detail": "Arial is not installed or discoverable"})

    if _rgba(fig.get_facecolor()) != (1.0, 1.0, 1.0, 1.0):
        errors.append({"code": "FIGURE_BACKGROUND", "detail": "figure background must be opaque white"})
    for ax_index, ax in enumerate(fig.axes):
        if _rgba(ax.get_facecolor()) != (1.0, 1.0, 1.0, 1.0):
            errors.append({"code": "AXES_BACKGROUND", "detail": f"axes[{ax_index}] background must be opaque white"})
        if ax.get_title().strip() and not allow_title:
            errors.append({"code": "IN_PLOT_TITLE", "detail": f"axes[{ax_index}] has an overall title"})
        artists = [ax.title, ax.xaxis.label, ax.yaxis.label, ax.xaxis.get_offset_text(), ax.yaxis.get_offset_text(),
                   *ax.get_xticklabels(), *ax.get_yticklabels()]
        artists.extend(ax.texts)
        if ax.get_legend():
            artists.extend(ax.get_legend().get_texts())
            if ax.get_legend().get_title().get_text().strip():
                artists.append(ax.get_legend().get_title())
        for item in artists:
            if not item.get_visible() or not item.get_text().strip():
                continue
            panel = _is_panel_label(item)
            expected_size = PANEL_PT if panel else TEXT_PT
            size = float(item.get_fontsize())
            if not math.isclose(size, expected_size, abs_tol=0.05):
                errors.append({"code": "TEXT_SIZE", "detail": f"text {item.get_text()!r}: {size:g} pt; expected {expected_size:g} pt"})
            if not any(str(name).lower() == "arial" for name in item.get_fontfamily()):
                errors.append({"code": "FONT_FAMILY", "detail": f"text {item.get_text()!r}: expected Arial"})
            if _rgba(item.get_color()) != BLACK:
                errors.append({"code": "TEXT_COLOUR", "detail": f"text {item.get_text()!r}: expected pure black"})
        for line in ax.lines:
            if _rgba(line.get_color()) is None or tuple(round(v, 3) for v in _rgba(line.get_color())) not in {tuple(round(v, 3) for v in colour) for colour in PALETTE}:
                errors.append({"code": "DATA_COLOUR", "detail": "line colour is outside the approved Wong palette"})
            if line.get_linewidth() < 0.25:
                errors.append({"code": "LINE_TOO_THIN", "detail": f"line width {line.get_linewidth():g} pt"})
        for spine in ax.spines.values():
            if spine.get_visible() and spine.get_linewidth() < 0.25:
                errors.append({"code": "SPINE_TOO_THIN", "detail": f"spine width {spine.get_linewidth():g} pt"})
    suptitle = getattr(fig, "_suptitle", None)
    if suptitle is not None and suptitle.get_text().strip() and not allow_title:
        errors.append({"code": "IN_PLOT_TITLE", "detail": "figure has a suptitle"})
    for item in fig.texts:
        if not item.get_visible() or not item.get_text().strip():
            continue
        panel = _is_panel_label(item)
        expected_size = PANEL_PT if panel else TEXT_PT
        if not math.isclose(float(item.get_fontsize()), expected_size, abs_tol=0.05):
            errors.append({"code": "TEXT_SIZE", "detail": f"figure text {item.get_text()!r} has wrong size"})
        if not any(str(name).lower() == "arial" for name in item.get_fontfamily()):
            errors.append({"code": "FONT_FAMILY", "detail": f"figure text {item.get_text()!r} is not Arial"})
        if _rgba(item.get_color()) != BLACK:
            errors.append({"code": "TEXT_COLOUR", "detail": f"figure text {item.get_text()!r} is not pure black"})
    return errors


def export_figure(fig: Any, output_stem: str | Path, profile: str, *,
                  metadata: dict[str, Any], allow_title: bool = False,
                  dpi: int = 600) -> dict[str, Any]:
    """Validate and export PDF, SVG, TIFF and PNG with provenance."""
    from PIL import Image

    errors = validate_figure(fig, profile, allow_title=allow_title)
    if errors:
        raise ValueError(json.dumps({"status": "FAIL", "errors": errors}, ensure_ascii=False))
    required_metadata = ("source_artifact_ids", "source_hashes", "figure_spec", "source_script")
    missing_metadata = [key for key in required_metadata if not metadata.get(key)]
    if missing_metadata:
        raise ValueError(f"required figure provenance metadata missing: {missing_metadata}")
    if not isinstance(metadata["source_artifact_ids"], list) or not isinstance(metadata["source_hashes"], list):
        raise ValueError("source_artifact_ids and source_hashes must be arrays")
    if len(metadata["source_artifact_ids"]) != len(metadata["source_hashes"]):
        raise ValueError("each source artifact ID must have exactly one corresponding SHA-256 hash")
    if not Path(metadata["source_script"]).is_file():
        raise ValueError(f"source plotting script does not exist: {metadata['source_script']}")
    stem = Path(output_stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    paths = {ext: stem.with_suffix(f".{ext}") for ext in ("pdf", "svg", "tif", "png")}
    fig.savefig(paths["pdf"], format="pdf", dpi=dpi)
    fig.savefig(paths["svg"], format="svg", dpi=dpi)
    fig.savefig(paths["tif"], format="tiff", dpi=dpi)
    fig.savefig(paths["png"], format="png", dpi=dpi)
    with Image.open(paths["tif"]) as image:
        expected_px = (round(fig.get_figwidth() * dpi), round(fig.get_figheight() * dpi))
        if image.size != expected_px:
            raise ValueError(f"TIFF_PIXEL_DIMENSIONS_FAILED: found {image.size}, expected {expected_px}")
        dpi_info = image.info.get("dpi", (0, 0))
        if not dpi_info or min(dpi_info) < dpi * 0.98:
            raise ValueError(f"TIFF_DPI_CHECK_FAILED: found {dpi_info}, expected {dpi}")
        if image.mode not in {"RGB", "RGBA"}:
            raise ValueError(f"TIFF_COLOUR_MODE_FAILED: {image.mode}; expected RGB/RGBA")
    for path in paths.values():
        if not path.exists() or path.stat().st_size == 0:
            raise ValueError(f"OUTPUT_MISSING_OR_EMPTY: {path}")
    font_audit = "NEEDS_EXTERNAL_CHECK"
    pdffonts = shutil.which("pdffonts")
    if pdffonts:
        result = subprocess.run([pdffonts, str(paths["pdf"])], capture_output=True, text=True, check=False)
        if result.returncode != 0 or "Arial" not in result.stdout:
            raise ValueError("PDF_FONT_EMBEDDING_FAILED: pdffonts did not confirm Arial")
        font_audit = "Arial detected by pdffonts; inspect embedding flags"
    report = {
        "status": "PASS_WITH_VISUAL_REVIEW",
        "profile": profile,
        "width_mm": round(float(fig.get_figwidth() * MM_PER_INCH), 3),
        "height_mm": round(float(fig.get_figheight() * MM_PER_INCH), 3),
        "font_family": "Arial",
        "text_pt": TEXT_PT,
        "panel_label_pt": PANEL_PT,
        "text_colour": "#000000",
        "raster_dpi": dpi,
        "source_artifact_ids": metadata["source_artifact_ids"],
        "source_hashes": metadata["source_hashes"],
        "figure_spec": metadata["figure_spec"],
        "source_script": str(metadata["source_script"]),
        "source_script_sha256": hashlib.sha256(Path(metadata["source_script"]).read_bytes()).hexdigest(),
        "files": {key: str(path) for key, path in paths.items()},
        "visual_review": "NEEDS_VISUAL_REVIEW",
        "pdf_font_audit": font_audit,
        "notes": metadata.get("notes", []),
    }
    stem.with_suffix(".qc.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a SMAF figure QC report and its output files.")
    parser.add_argument("--report", type=Path, required=True, help="QC JSON produced by export_figure")
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"FAIL: cannot read report: {exc}", file=sys.stderr)
        return 2
    required = {"pdf", "svg", "tif", "png"}
    files = report.get("files", {})
    missing = sorted(required - set(files))
    invalid = [name for name in required if name in files and (not Path(files[name]).is_file() or Path(files[name]).stat().st_size == 0)]
    tiff_dpi_ok = False
    if "tif" in files and Path(files["tif"]).is_file():
        try:
            from PIL import Image
            with Image.open(files["tif"]) as image:
                dpi = image.info.get("dpi", (0, 0))
                tiff_dpi_ok = bool(dpi and min(dpi) >= float(report.get("raster_dpi", 600)) * 0.98)
        except Exception:
            tiff_dpi_ok = False
    if report.get("status") != "PASS_WITH_VISUAL_REVIEW" or missing or invalid or not tiff_dpi_ok:
        print(json.dumps({"status": "FAIL", "missing": missing, "invalid": invalid}, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
