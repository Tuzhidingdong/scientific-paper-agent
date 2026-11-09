"""Deterministic raster-figure QC for the SMAF general baseline."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_figure(png_path: str | Path, tiff_path: str | Path, *,
                 minimum_dpi: int = 300, one_column_mm: float = 89.0,
                 three_column_mm: float | None = 183.0,
                 target_width_mm: float | None = None) -> dict[str, Any]:
    """Audit a PNG/TIFF pair; visual and scientific review remain separate."""
    try:
        from PIL import Image
    except ImportError as exc:
        raise ImportError('Install figure QC dependencies with: pip install -e ".[manuscript]"') from exc

    checks: list[dict[str, str]] = []
    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    paths = {"png": Path(png_path).expanduser().resolve(),
             "tif": Path(tiff_path).expanduser().resolve()}
    metadata: dict[str, Any] = {}
    for key, path in paths.items():
        if not path.is_file():
            add(f"{key.upper()} export exists", False, f"Missing file: {path}")
            continue
        try:
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                dpi = image.info.get("dpi")
                if isinstance(dpi, (tuple, list)) and len(dpi) >= 2:
                    dpi_x, dpi_y = float(dpi[0]), float(dpi[1])
                else:
                    dpi_x = dpi_y = 0.0
                metadata[key] = {
                    "path": str(path), "format": image.format, "mode": image.mode,
                    "width_px": image.width, "height_px": image.height,
                    "dpi_x": dpi_x, "dpi_y": dpi_y, "size_bytes": path.stat().st_size,
                    "sha256": _sha256(path),
                }
            expected = "PNG" if key == "png" else "TIFF"
            add(f"{key.upper()} format", metadata[key]["format"] == expected,
                f"Expected {expected}; found {metadata[key]['format']}.")
            add(f"{key.upper()} resolution metadata",
                dpi_x >= minimum_dpi and dpi_y >= minimum_dpi,
                f"Recorded resolution: {dpi_x:.1f} × {dpi_y:.1f} dpi; minimum {minimum_dpi} dpi.")
        except Exception as exc:
            add(f"{key.upper()} readable", False, str(exc))

    if len(metadata) == 2:
        width_checks = (
            [("target", target_width_mm)] if target_width_mm is not None else
            [("one-column", one_column_mm)] +
            ([("three-column", three_column_mm)] if three_column_mm is not None else [])
        )
        for label, width_mm in width_checks:
            if width_mm is None or width_mm <= 0:
                add(f"TIFF {label} width", False, "Target width must be positive.")
                continue
            required_px = math.ceil(width_mm / 25.4 * minimum_dpi)
            enough = metadata["tif"]["width_px"] >= required_px
            add(f"TIFF {label} width", enough,
                f"{metadata['tif']['width_px']} px available; {required_px} px required at {minimum_dpi} dpi.")
        add("PNG/TIFF dimensions agree",
            (metadata["png"]["width_px"], metadata["png"]["height_px"]) ==
            (metadata["tif"]["width_px"], metadata["tif"]["height_px"]),
            "PNG and TIFF pixel dimensions must match.")
    failures = sum(item["status"] == "FAIL" for item in checks)
    return {
        "schema_version": "1.0",
        "status": "FAIL" if failures else "PASS_WITH_VISUAL_REVIEW",
        "files": {key: value["path"] for key, value in metadata.items()},
        "metadata": metadata, "checks": checks,
        "summary": {"passed": len(checks) - failures, "failed": failures},
        "limitations": [
            "Raster integrity and resolution only; not a visual-quality assessment.",
            "Font family, point size, colour, clipping, panel alignment and scientific correctness are not inferred from pixels.",
            "Review editable plotting source and inspect the rendered figure before publication.",
            "Matplotlib source checks verify configured font properties; operating-system font substitution still requires visual review.",
        ],
    }



def export_figure(
    figure: Any,
    output_stem: str | Path,
    *,
    width_mm: float = 183.0,
    dpi: int = 300,
    force: bool = False,
) -> dict[str, Any]:
    """Export a Matplotlib Figure as matched PNG/TIFF and write its QC report.

    The figure's aspect ratio is preserved while its final physical width is
    set explicitly. No tight bounding-box crop or upscaling is applied.
    """
    try:
        import matplotlib  # noqa: F401
    except ImportError as exc:
        raise ImportError('Install plotting support with: pip install -e ".[figures]"') from exc
    if dpi < 1 or width_mm <= 0:
        raise ValueError("dpi and width_mm must be positive.")
    stem = Path(output_stem).expanduser().resolve()
    stem.parent.mkdir(parents=True, exist_ok=True)
    png_path = stem.with_suffix(".png")
    tiff_path = stem.with_suffix(".tif")
    report_path = stem.with_name(stem.name + ".figure-qc.json")
    targets = (png_path, tiff_path, report_path)
    existing = [str(path) for path in targets if path.exists()]
    if existing and not force:
        raise FileExistsError("Refusing to overwrite existing figure outputs: " + ", ".join(existing))

    original_size = tuple(float(value) for value in figure.get_size_inches())
    if original_size[0] <= 0 or original_size[1] <= 0:
        raise ValueError("Matplotlib figure has an invalid physical size.")
    target_size = (width_mm / 25.4, original_size[1] * width_mm / 25.4 / original_size[0])
    figure.set_size_inches(*target_size, forward=True)
    render_dpi = dpi + 1  # Avoid metadata/pixel rounding just below the requested minimum.
    try:
        figure.savefig(png_path, format="png", dpi=render_dpi, facecolor="white", edgecolor="white")
        figure.savefig(tiff_path, format="tiff", dpi=render_dpi, facecolor="white", edgecolor="white")
    finally:
        figure.set_size_inches(*original_size, forward=True)

    report = audit_figure(
        png_path, tiff_path, minimum_dpi=dpi, target_width_mm=width_mm
    )
    # Raster pixels cannot prove typography. Inspect the Matplotlib source artists
    # before export so a wrong font/size cannot pass merely because the TIFF is sharp.
    from matplotlib.text import Text
    figure.canvas.draw()
    text_artists = [artist for artist in figure.findobj(match=Text) if artist.get_text().strip()]
    font_errors, colour_warnings = [], []
    for artist in text_artists:
        family = [name.lower() for name in artist.get_fontfamily()]
        if "arial" not in family:
            font_errors.append(f"{artist.get_text()[:40]!r}: font family {artist.get_fontfamily()}")
        if abs(float(artist.get_fontsize()) - 7.0) > 0.01:
            font_errors.append(f"{artist.get_text()[:40]!r}: {artist.get_fontsize():g} pt (expected 7 pt)")
        try:
            from matplotlib.colors import to_rgba
            rgba = to_rgba(artist.get_color())
            if rgba[:3] != (0.0, 0.0, 0.0):
                colour_warnings.append(f"{artist.get_text()[:40]!r}: colour {artist.get_color()}")
        except (TypeError, ValueError):
            colour_warnings.append(f"{artist.get_text()[:40]!r}: unparsed colour {artist.get_color()}")
    report["checks"].append({
        "check": "Matplotlib source typography (Arial, 7 pt)",
        "status": "FAIL" if font_errors else "PASS",
        "detail": "; ".join(font_errors[:20]) if font_errors else f"All {len(text_artists)} non-empty text artists use Arial 7 pt.",
    })
    report["checks"].append({
        "check": "Matplotlib source text colour",
        "status": "WARN" if colour_warnings else "PASS",
        "detail": "; ".join(colour_warnings[:20]) if colour_warnings else "All non-empty text artists are black.",
    })
    failures = sum(item["status"] == "FAIL" for item in report["checks"])
    warnings = sum(item["status"] == "WARN" for item in report["checks"])
    report["status"] = "FAIL" if failures else "PASS_WITH_VISUAL_REVIEW"
    report["summary"] = {"passed": len(report["checks"]) - failures - warnings,
                         "failed": failures, "warnings": warnings}
    report["export"] = {
        "requested_width_mm": width_mm,
        "minimum_dpi": dpi,
        "render_dpi": render_dpi,
        "aspect_ratio_preserved": True,
        "bbox_inches": None,
        "source_figure_size_inches": list(original_size),
        "exported_size_inches": list(target_size),
    }
    report["report_path"] = str(report_path)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report



def main() -> int:
    parser = argparse.ArgumentParser(description="Audit a PNG/TIFF scientific figure export pair.")
    parser.add_argument("png")
    parser.add_argument("tiff")
    parser.add_argument("--minimum-dpi", type=int, default=300)
    parser.add_argument("--one-column-mm", type=float, default=89.0)
    parser.add_argument("--three-column-mm", type=float, default=183.0)
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    if min(args.minimum_dpi, args.one_column_mm, args.three_column_mm) <= 0:
        parser.error("DPI and target widths must be positive.")
    try:
        report = audit_figure(args.png, args.tiff, minimum_dpi=args.minimum_dpi,
                              one_column_mm=args.one_column_mm,
                              three_column_mm=args.three_column_mm)
    except (OSError, ValueError, ImportError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.json_path:
        target = Path(args.json_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["status"] == "PASS_WITH_VISUAL_REVIEW" else 1


if __name__ == "__main__":
    raise SystemExit(main())
