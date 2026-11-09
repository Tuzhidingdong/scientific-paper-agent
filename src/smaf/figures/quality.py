"""Deterministic appearance checks and publication exports for Matplotlib figures."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import shutil
import subprocess
from pathlib import Path
from typing import Any

from smaf.figures.policy import load_figure_baseline

_BASELINE = load_figure_baseline()


def _hex_to_rgba(value: str) -> tuple[float, float, float, float]:
    raw = value.removeprefix("#")
    if len(raw) != 6 or any(char not in "0123456789abcdefABCDEF" for char in raw):
        raise ValueError(f"invalid canonical figure-policy colour: {value!r}")
    return (
        int(raw[0:2], 16) / 255.0,
        int(raw[2:4], 16) / 255.0,
        int(raw[4:6], 16) / 255.0,
        1.0,
    )


MM_PER_INCH = 25.4
WIDTHS_MM = {key: float(value) for key, value in _BASELINE["width_profiles_mm"].items()}
MAX_HEIGHT_MM = float(_BASELINE["max_height_mm"])
TEXT_PT = float(_BASELINE["typography"]["text_pt"])
PANEL_PT = float(_BASELINE["typography"]["panel_label_pt"])
BLACK = _hex_to_rgba(_BASELINE["typography"]["text_colour"])
WHITE = _hex_to_rgba(_BASELINE["typography"]["background_colour"])
TRANSPARENT = (0.0, 0.0, 0.0, 0.0)
PALETTE = {_hex_to_rgba(value) for value in _BASELINE["palette"]["colours"]}
ALLOWED_CONTINUOUS_COLORMAPS = set(_BASELINE["continuous_colormaps"])
MIN_LINE_WIDTH_PT = float(_BASELINE["line"]["minimum_width_pt"])
DEFAULT_RASTER_DPI = int(_BASELINE["raster"]["default_dpi"])
MIN_RASTER_DPI = int(_BASELINE["raster"]["minimum_dpi"])
TIFF_COLOUR_MODE = str(_BASELINE["raster"]["tiff_colour_mode"])
OUTPUT_FORMATS = tuple(_BASELINE["raster"]["output_formats"])


def _rgba(value: Any) -> tuple[float, float, float, float] | None:
    try:
        from matplotlib.colors import to_rgba
        return tuple(round(float(x), 5) for x in to_rgba(value))
    except Exception:
        return None


def _is_panel_label(text: Any) -> bool:
    value = text.get_text().strip()
    return value in set("abcdefghijklmnopqrstuvwxyz") and text.get_fontweight() in {"bold", "heavy", "700", 700}


def _normalised_colour(value: Any) -> tuple[float, float, float, float] | None:
    colour = _rgba(value)
    return tuple(round(item, 3) for item in colour) if colour is not None else None


def _allowed_data_colour(value: Any) -> bool:
    colour = _normalised_colour(value)
    allowed = {
        tuple(round(item, 3) for item in entry)
        for entry in (PALETTE | {WHITE, TRANSPARENT})
    }
    return colour in allowed


def _colour_array_errors(values: Any, *, label: str, code: str) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    try:
        colours = list(values)
    except (TypeError, ValueError):
        return [{"code": code, "detail": f"{label}: colour values could not be inspected"}]
    for colour in colours:
        if not _allowed_data_colour(colour):
            errors.append({
                "code": code,
                "detail": f"{label}: colour {_rgba(colour)!r} is outside the approved palette",
            })
    return errors


def _colormap_name(artist: Any) -> str | None:
    try:
        cmap = artist.get_cmap()
        return str(cmap.name) if cmap is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


def _has_scalar_mapping(artist: Any) -> bool:
    try:
        return artist.get_array() is not None
    except (AttributeError, TypeError):
        return False


def _check_mapped_artist(artist: Any, *, label: str) -> list[dict[str, str]]:
    cmap = _colormap_name(artist)
    if cmap not in ALLOWED_CONTINUOUS_COLORMAPS:
        return [{
            "code": "UNAPPROVED_COLORMAP",
            "detail": f"{label}: colormap {cmap!r} is not in the approved sequential/diverging set",
        }]
    return []


def _check_text_artist(item: Any, *, label: str) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    if not item.get_visible() or not item.get_text().strip():
        return errors
    panel = _is_panel_label(item)
    expected_size = PANEL_PT if panel else TEXT_PT
    size = float(item.get_fontsize())
    if not math.isclose(size, expected_size, abs_tol=0.05):
        errors.append({
            "code": "TEXT_SIZE",
            "detail": f"{label} {item.get_text()!r}: {size:g} pt; expected {expected_size:g} pt",
        })
    if not any(str(name).lower() == "arial" for name in item.get_fontfamily()):
        errors.append({
            "code": "FONT_FAMILY",
            "detail": f"{label} {item.get_text()!r}: expected Arial",
        })
    if _rgba(item.get_color()) != BLACK:
        errors.append({
            "code": "TEXT_COLOUR",
            "detail": f"{label} {item.get_text()!r}: expected pure black",
        })
    return errors


def validate_figure(fig: Any, profile: str, *, allow_title: bool = False) -> list[dict[str, str]]:
    """Inspect text and common Matplotlib artist families before any export."""
    from matplotlib import font_manager

    errors: list[dict[str, str]] = []
    if profile not in WIDTHS_MM:
        return [{"code": "INVALID_WIDTH_PROFILE", "detail": profile}]
    try:
        fig.canvas.draw()
    except Exception as exc:
        return [{"code": "CANVAS_DRAW_FAILED", "detail": str(exc)}]

    width_in, height_in = fig.get_size_inches()
    width_mm, height_mm = width_in * MM_PER_INCH, height_in * MM_PER_INCH
    if not math.isclose(width_mm, WIDTHS_MM[profile], abs_tol=0.5):
        errors.append({"code": "WIDTH_MISMATCH", "detail": f"{width_mm:.2f} mm; expected {WIDTHS_MM[profile]:.0f} mm"})
    if height_mm <= 0 or height_mm > MAX_HEIGHT_MM:
        errors.append({"code": "HEIGHT_OUT_OF_RANGE", "detail": f"{height_mm:.2f} mm; maximum {MAX_HEIGHT_MM:.0f} mm"})
    try:
        font_path = font_manager.findfont("Arial", fallback_to_default=False)
        if "arial" not in Path(font_path).name.casefold():
            errors.append({"code": "FONT_NOT_AVAILABLE", "detail": f"Arial resolved to an unexpected font file: {font_path}"})
    except Exception:
        errors.append({"code": "FONT_NOT_AVAILABLE", "detail": "Arial is not installed or discoverable"})

    if _rgba(fig.get_facecolor()) != WHITE:
        errors.append({"code": "FIGURE_BACKGROUND", "detail": "figure background must be opaque white"})

    for ax_index, ax in enumerate(fig.axes):
        ax_label = f"axes[{ax_index}]"
        if _rgba(ax.get_facecolor()) != WHITE:
            errors.append({"code": "AXES_BACKGROUND", "detail": f"{ax_label} background must be opaque white"})
        if ax.get_title().strip() and not allow_title:
            errors.append({"code": "IN_PLOT_TITLE", "detail": f"{ax_label} has an overall title"})

        texts = [
            ax.title, ax.xaxis.label, ax.yaxis.label,
            ax.xaxis.get_offset_text(), ax.yaxis.get_offset_text(),
            *ax.get_xticklabels(), *ax.get_yticklabels(), *ax.texts,
        ]
        legend = ax.get_legend()
        if legend is not None:
            texts.extend(legend.get_texts())
            if legend.get_title().get_text().strip():
                texts.append(legend.get_title())
            frame = legend.get_frame()
            if frame.get_visible() and _rgba(frame.get_facecolor()) not in {WHITE, TRANSPARENT}:
                errors.append({"code": "LEGEND_FRAME_COLOUR", "detail": f"{ax_label} legend frame must be white or transparent"})
        for item in texts:
            errors.extend(_check_text_artist(item, label=ax_label))

        for line_index, line in enumerate(ax.lines):
            label = f"{ax_label}.lines[{line_index}]"
            line_colour = _normalised_colour(line.get_color())
            approved_series_colours = {
                tuple(round(value, 3) for value in colour) for colour in PALETTE
            }
            if line_colour not in approved_series_colours:
                errors.append({"code": "DATA_COLOUR", "detail": f"{label}: line colour is outside the approved Wong palette"})
            if line.get_linewidth() < MIN_LINE_WIDTH_PT:
                errors.append({"code": "LINE_TOO_THIN", "detail": f"{label}: line width {line.get_linewidth():g} pt"})
            marker = line.get_marker()
            if marker not in {None, "", "None", "none", " "}:
                for field, getter in (
                    ("marker face", line.get_markerfacecolor),
                    ("marker edge", line.get_markeredgecolor),
                ):
                    colour = getter()
                    if isinstance(colour, str) and colour.casefold() == "auto":
                        colour = line.get_color()
                    if not _allowed_data_colour(colour):
                        errors.append({"code": "MARKER_COLOUR", "detail": f"{label}: {field} colour is outside the approved palette"})

        for collection_index, collection in enumerate(ax.collections):
            label = f"{ax_label}.collections[{collection_index}]"
            if _has_scalar_mapping(collection):
                errors.extend(_check_mapped_artist(collection, label=label))
            else:
                errors.extend(_colour_array_errors(collection.get_facecolors(), label=f"{label} face", code="COLLECTION_COLOUR"))
                errors.extend(_colour_array_errors(collection.get_edgecolors(), label=f"{label} edge", code="COLLECTION_COLOUR"))
            widths = collection.get_linewidths()
            if len(widths) and min(float(width) for width in widths) < MIN_LINE_WIDTH_PT:
                errors.append({"code": "LINE_TOO_THIN", "detail": f"{label}: collection line width is below {MIN_LINE_WIDTH_PT:g} pt"})

        for patch_index, patch in enumerate(ax.patches):
            label = f"{ax_label}.patches[{patch_index}]"
            if not _allowed_data_colour(patch.get_facecolor()):
                errors.append({"code": "PATCH_COLOUR", "detail": f"{label}: face colour is outside the approved palette"})
            if not _allowed_data_colour(patch.get_edgecolor()):
                errors.append({"code": "PATCH_COLOUR", "detail": f"{label}: edge colour is outside the approved palette"})
            if patch.get_linewidth() and patch.get_linewidth() < MIN_LINE_WIDTH_PT:
                errors.append({"code": "LINE_TOO_THIN", "detail": f"{label}: patch edge is below {MIN_LINE_WIDTH_PT:g} pt"})

        for image_index, image in enumerate(ax.images):
            label = f"{ax_label}.images[{image_index}]"
            errors.extend(_check_mapped_artist(image, label=label))

        for spine_name, spine in ax.spines.items():
            if spine.get_visible() and spine.get_linewidth() < MIN_LINE_WIDTH_PT:
                errors.append({"code": "SPINE_TOO_THIN", "detail": f"{ax_label}.{spine_name}: spine width {spine.get_linewidth():g} pt"})

    suptitle = getattr(fig, "_suptitle", None)
    if suptitle is not None and suptitle.get_text().strip() and not allow_title:
        errors.append({"code": "IN_PLOT_TITLE", "detail": "figure has a suptitle"})
    for item in fig.texts:
        errors.extend(_check_text_artist(item, label="figure text"))
    for legend_index, legend in enumerate(getattr(fig, "legends", [])):
        for item in legend.get_texts():
            errors.extend(_check_text_artist(item, label=f"figure legend[{legend_index}]"))
        if legend.get_title().get_text().strip():
            errors.extend(_check_text_artist(legend.get_title(), label=f"figure legend[{legend_index}] title"))
    return errors


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def audit_pdf_fonts(pdf_path: str | Path) -> dict[str, Any]:
    """Require pdffonts to confirm every embedded PDF font is Arial TrueType."""
    executable = shutil.which("pdffonts")
    if not executable:
        return {
            "status": "NEEDS_EXTERNAL_CHECK",
            "tool": "pdffonts",
            "reason": "Poppler pdffonts was not found; PDF font embedding cannot be certified.",
            "fonts": [],
        }
    try:
        result = subprocess.run(
            [executable, str(pdf_path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return {
            "status": "NEEDS_EXTERNAL_CHECK",
            "tool": "pdffonts",
            "reason": f"pdffonts could not be executed: {exc}",
            "fonts": [],
        }
    if result.returncode != 0:
        return {
            "status": "FAIL",
            "tool": "pdffonts",
            "reason": result.stderr.strip() or f"pdffonts exited with code {result.returncode}",
            "fonts": [],
        }

    fonts: list[dict[str, Any]] = []
    for line in result.stdout.splitlines():
        stripped = line.strip()
        if not stripped or stripped.lower().startswith("name ") or set(stripped) <= {"-", " "}:
            continue
        columns = stripped.split()
        if len(columns) < 8:
            continue
        # Read from the right so multi-word types such as "CID TrueType"
        # do not shift the embedded/subset/unicode columns.
        name = columns[0]
        font_type = " ".join(columns[1:-5])
        embedded = columns[-5].casefold() == "yes"
        is_arial = "arial" in name.casefold()
        is_truetype = "truetype" in font_type.casefold()
        fonts.append({
            "name": name,
            "type": font_type,
            "embedded": embedded,
            "is_arial": is_arial,
            "is_truetype": is_truetype,
        })
    if not fonts:
        return {
            "status": "FAIL",
            "tool": "pdffonts",
            "reason": "No PDF font rows were found; Arial embedding could not be verified.",
            "fonts": [],
        }
    failures = [
        item for item in fonts
        if not item["embedded"] or not item["is_arial"] or not item["is_truetype"]
    ]
    return {
        "status": "FAIL" if failures else "PASS",
        "tool": "pdffonts",
        "reason": (
            "Every reported PDF font is embedded Arial TrueType."
            if not failures
            else "All PDF fonts must be embedded Arial TrueType; one or more font rows failed."
        ),
        "fonts": fonts,
    }


def export_figure(fig: Any, output_stem: str | Path, profile: str, *,
                  metadata: dict[str, Any], allow_title: bool = False,
                  dpi: int = DEFAULT_RASTER_DPI) -> dict[str, Any]:
    """Validate and export the policy-selected formats with hashes and font audit."""
    from PIL import Image

    policy_values = metadata.get("effective_policy_values")
    if policy_values is not None:
        if not isinstance(policy_values, dict):
            raise ValueError("effective_policy_values must be an object")
        policy_dpi = policy_values.get("raster_dpi")
        if not isinstance(policy_dpi, int) or isinstance(policy_dpi, bool):
            raise ValueError("effective figure policy must provide an integer raster_dpi")
        if dpi != DEFAULT_RASTER_DPI and dpi != policy_dpi:
            raise ValueError("explicit export DPI conflicts with the effective figure policy")
        dpi = policy_dpi
        policy_formats = policy_values.get("output_formats")
        if (
            not isinstance(policy_formats, list)
            or any(not isinstance(item, str) for item in policy_formats)
            or not {"pdf", "tif"}.issubset(policy_formats)
            or not set(policy_formats).issubset(OUTPUT_FORMATS)
        ):
            raise ValueError(
                "effective figure policy output_formats must be a supported subset containing PDF and TIFF"
            )
    errors = validate_figure(fig, profile, allow_title=allow_title)
    if errors:
        raise ValueError(json.dumps({"status": "FAIL", "errors": errors}, ensure_ascii=False))
    required_metadata = ("source_artifact_ids", "source_hashes", "figure_spec", "source_script")
    missing_metadata = [key for key in required_metadata if not metadata.get(key)]
    if missing_metadata:
        raise ValueError(f"required figure provenance metadata missing: {missing_metadata}")
    artifact_ids = metadata["source_artifact_ids"]
    source_hashes = metadata["source_hashes"]
    if (
        not isinstance(artifact_ids, list)
        or not artifact_ids
        or any(not isinstance(value, str) or not value.startswith("ART-") for value in artifact_ids)
        or not isinstance(source_hashes, list)
        or len(artifact_ids) != len(source_hashes)
        or any(not isinstance(value, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", value) for value in source_hashes)
    ):
        raise ValueError("source ART IDs and SHA-256 values must be valid, non-empty, and one-to-one")
    source_script = Path(metadata["source_script"]).expanduser().resolve()
    if not source_script.is_file():
        raise ValueError(f"source plotting script does not exist: {source_script}")
    if not isinstance(metadata["figure_spec"], dict) or not metadata["figure_spec"]:
        raise ValueError("figure_spec must be a non-empty object")
    if not isinstance(dpi, int) or isinstance(dpi, bool) or dpi < MIN_RASTER_DPI:
        raise ValueError(f"raster DPI must be an integer of at least {MIN_RASTER_DPI}")

    stem = Path(output_stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    requested_formats = (
        list(policy_values["output_formats"])
        if policy_values is not None
        else list(OUTPUT_FORMATS)
    )
    if (
        not isinstance(requested_formats, list)
        or not requested_formats
        or any(not isinstance(item, str) for item in requested_formats)
        or len(requested_formats) != len(set(requested_formats))
        or not set(requested_formats).issubset(OUTPUT_FORMATS)
        or not {"pdf", "tif"}.issubset(requested_formats)
    ):
        raise ValueError(
            "effective output formats must be a unique supported subset containing PDF and TIFF for mandatory QC"
        )
    paths = {ext: stem.with_suffix(f".{ext}") for ext in requested_formats}
    stale_outputs = [
        stem.with_suffix(f".{extension}")
        for extension in OUTPUT_FORMATS
        if extension not in requested_formats and stem.with_suffix(f".{extension}").exists()
    ]
    if stale_outputs:
        raise ValueError(
            "stale output files are present for formats excluded by the effective policy; "
            f"use a clean output stem or move them first: {stale_outputs}"
        )
    format_names = {"pdf": "pdf", "svg": "svg", "tif": "tiff", "png": "png"}
    for extension, file_path in paths.items():
        fig.savefig(file_path, format=format_names[extension], dpi=dpi)
    expected_px = (round(fig.get_figwidth() * dpi), round(fig.get_figheight() * dpi))
    rgb_temp_path = paths["tif"].with_name(paths["tif"].stem + ".rgb-tmp.tif")
    needs_rgb_conversion = False
    with Image.open(paths["tif"]) as image_file:
        if image_file.size != expected_px:
            raise ValueError(f"TIFF_PIXEL_DIMENSIONS_FAILED: found {image_file.size}, expected {expected_px}")
        dpi_info = image_file.info.get("dpi", (0, 0))
        if not dpi_info or min(dpi_info) < dpi * 0.98:
            raise ValueError(f"TIFF_DPI_CHECK_FAILED: found {dpi_info}, expected {dpi}")
        needs_rgb_conversion = image_file.mode != TIFF_COLOUR_MODE
        if needs_rgb_conversion:
            rgb_image = image_file.convert("RGB")
            try:
                rgb_image.save(rgb_temp_path, format="TIFF", dpi=(dpi, dpi))
            finally:
                rgb_image.close()
    if needs_rgb_conversion:
        rgb_temp_path.replace(paths["tif"])
    with Image.open(paths["tif"]) as image_file:
        if image_file.mode != TIFF_COLOUR_MODE:
            raise ValueError(f"TIFF_COLOUR_MODE_FAILED: {image_file.mode}; expected {TIFF_COLOUR_MODE}")
        if image_file.size != expected_px:
            raise ValueError(f"TIFF_PIXEL_DIMENSIONS_FAILED after RGB conversion: {image_file.size}, expected {expected_px}")
        dpi_info = image_file.info.get("dpi", (0, 0))
        if not dpi_info or min(dpi_info) < dpi * 0.98:
            raise ValueError(f"TIFF_DPI_CHECK_FAILED after RGB conversion: found {dpi_info}, expected {dpi}")

    output_hashes: dict[str, dict[str, Any]] = {}
    for extension, file_path in paths.items():
        if not file_path.is_file() or file_path.stat().st_size == 0:
            raise ValueError(f"OUTPUT_MISSING_OR_EMPTY: {file_path}")
        output_hashes[extension] = {
            "sha256": _sha256_file(file_path),
            "size_bytes": file_path.stat().st_size,
        }
    font_audit = audit_pdf_fonts(paths["pdf"])
    if font_audit["status"] == "PASS":
        qc_status = "PASS_WITH_VISUAL_REVIEW"
    elif font_audit["status"] == "NEEDS_EXTERNAL_CHECK":
        qc_status = "INCOMPLETE_EXTERNAL_CHECK"
    else:
        qc_status = "FAIL"

    effective_policy_id = metadata.get("effective_policy_id")
    effective_policy_sha256 = metadata.get("effective_policy_sha256")
    figure_spec_path_value = metadata.get("figure_spec_path")
    figure_spec_sha256 = metadata.get("figure_spec_sha256")
    semantic_assignments = metadata.get("semantic_assignments")
    if effective_policy_id is not None or effective_policy_sha256 is not None or policy_values is not None:
        if (
            not isinstance(effective_policy_id, str)
            or not re.fullmatch(r"FPOL-[a-f0-9]{16}", effective_policy_id)
            or not isinstance(effective_policy_sha256, str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}", effective_policy_sha256)
            or not isinstance(metadata.get("effective_policy_path"), str)
            or not isinstance(figure_spec_path_value, str)
            or not isinstance(figure_spec_sha256, str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}", figure_spec_sha256)
            or not isinstance(semantic_assignments, list)
        ):
            raise ValueError(
                "structured figure provenance must include policy, FigureSpec and semantic assignment records"
            )
        from smaf.figures.policy import _validate
        from smaf.figures.semantics import _validate_assignment

        cwd = Path.cwd().resolve()
        spec_relative = Path(figure_spec_path_value)
        if (
            spec_relative.is_absolute()
            or ".." in spec_relative.parts
            or "\\" in figure_spec_path_value
        ):
            raise ValueError("FigureSpec source path must be a safe project-relative path")
        spec_path = cwd / spec_relative
        cursor = cwd
        for part in spec_relative.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError("FigureSpec source path must not traverse symbolic links")
        spec_path = spec_path.resolve(strict=True)
        spec_path.relative_to(cwd)
        if _sha256_file(spec_path) != figure_spec_sha256:
            raise ValueError("FigureSpec source bytes do not match structured renderer metadata")
        spec_payload = json.loads(spec_path.read_text(encoding="utf-8"))
        _validate(spec_payload, "figure_spec.schema.json", "FigureSpec")
        if spec_payload != metadata["figure_spec"]:
            raise ValueError("FigureSpec object in renderer metadata differs from the source file")

        required_entities = {
            series.get("entity_id") or f"{series['source_artifact_id']}:{series['series_id']}"
            for panel in spec_payload["panels"]
            for series in panel.get("series", [])
        }
        seen_entities: set[str] = set()
        for assignment in semantic_assignments:
            if not isinstance(assignment, dict):
                raise ValueError("semantic assignment metadata must contain objects")
            relative_value = assignment.get("relative_path")
            relative = Path(relative_value) if isinstance(relative_value, str) else Path()
            if (
                not isinstance(relative_value, str)
                or relative.is_absolute()
                or ".." in relative.parts
                or "\\" in relative_value
            ):
                raise ValueError("semantic assignment path must be project-relative")
            assignment_path = cwd / relative
            cursor = cwd
            for part in relative.parts:
                cursor = cursor / part
                if cursor.is_symlink():
                    raise ValueError("semantic assignment path must not traverse symbolic links")
            assignment_path = assignment_path.resolve(strict=True)
            assignment_path.relative_to(cwd)
            assignment_bytes = assignment_path.read_bytes()
            if (
                len(assignment_bytes) != assignment.get("size_bytes")
                or hashlib.sha256(assignment_bytes).hexdigest() != assignment.get("sha256")
            ):
                raise ValueError("semantic assignment bytes do not match renderer metadata")
            record = json.loads(assignment_bytes.decode("utf-8"))
            _validate_assignment(record)
            entity_id = assignment.get("entity_id")
            if (
                entity_id in seen_entities
                or record.get("entity_id") != entity_id
                or record.get("colour_hex") != assignment.get("colour_hex")
                or record.get("palette_sha256") != assignment.get("palette_sha256")
            ):
                raise ValueError("semantic assignment metadata does not match its immutable record")
            seen_entities.add(entity_id)
        if seen_entities != required_entities:
            raise ValueError(
                "semantic assignment records must cover every and only categorical series entity in the FigureSpec"
            )
    report = {
        "status": qc_status,
        "profile": profile,
        "effective_policy_id": effective_policy_id,
        "effective_policy_path": metadata.get("effective_policy_path"),
        "effective_policy_sha256": effective_policy_sha256,
        "width_mm": round(float(fig.get_figwidth() * MM_PER_INCH), 3),
        "height_mm": round(float(fig.get_figheight() * MM_PER_INCH), 3),
        "font_family": str(_BASELINE["typography"]["font_family"]),
        "text_pt": TEXT_PT,
        "panel_label_pt": PANEL_PT,
        "text_colour": str(_BASELINE["typography"]["text_colour"]),
        "raster_dpi": dpi,
        "source_artifact_ids": artifact_ids,
        "source_hashes": [value.lower() for value in source_hashes],
        "figure_spec": metadata["figure_spec"],
        "figure_spec_path": figure_spec_path_value,
        "figure_spec_sha256": figure_spec_sha256,
        "semantic_assignments": semantic_assignments,
        "source_script": str(source_script),
        "source_script_sha256": _sha256_file(source_script),
        "files": {key: str(file_path) for key, file_path in paths.items()},
        "output_hashes": output_hashes,
        "visual_review": "NEEDS_VISUAL_REVIEW",
        "pdf_font_audit": font_audit,
        "notes": metadata.get("notes", []),
    }
    stem.with_suffix(".qc.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def _verify_structured_qc_provenance(
    project_root: Path,
    report: dict[str, Any],
    declared_formats: set[str],
) -> None:
    """Recheck immutable policy, FigureSpec and approved ART inputs for CLI QC."""
    spec = report.get("figure_spec")
    if not isinstance(spec, dict) or spec.get("schema_version") != "1.0":
        return

    from smaf.figures.policy import (
        _validate,
        effective_figure_policy_digest,
        verify_effective_figure_policy_sources,
    )
    from smaf.figures.renderer import _verified_artifacts

    def project_file(value: Any, label: str) -> Path:
        if (
            not isinstance(value, str)
            or not value
            or "\\" in value
            or Path(value).is_absolute()
            or ".." in Path(value).parts
        ):
            raise ValueError(f"{label} must be a safe project-relative path")
        candidate = project_root / value
        cursor = project_root
        for part in Path(value).parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError(f"{label} must not traverse symbolic links")
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(project_root)
        if not resolved.is_file():
            raise ValueError(f"{label} is not a regular file")
        return resolved

    policy_id = report.get("effective_policy_id")
    policy_hash = report.get("effective_policy_sha256")
    expected_policy_path = (
        Path("plans") / "figure_policies" / "records" / f"{policy_id}.json"
    ).as_posix() if isinstance(policy_id, str) else None
    policy_path_value = report.get("effective_policy_path")
    if (
        not isinstance(policy_id, str)
        or not re.fullmatch(r"FPOL-[a-f0-9]{16}", policy_id)
        or not isinstance(policy_hash, str)
        or not re.fullmatch(r"[a-fA-F0-9]{64}", policy_hash)
        or policy_path_value != expected_policy_path
    ):
        raise ValueError("structured FigureSpec requires an immutable effective policy ID/path/SHA-256")

    policy_path = project_file(policy_path_value, "effective figure policy")
    if _sha256_file(policy_path).lower() != policy_hash.lower():
        raise ValueError("effective figure policy bytes do not match the QC report")
    policy_record = json.loads(policy_path.read_text(encoding="utf-8"))
    _validate(policy_record, "effective_figure_policy.schema.json", "effective figure policy")
    verify_effective_figure_policy_sources(project_root, policy_record)
    if (
        policy_record.get("policy_id") != policy_id
        or policy_id != f"FPOL-{effective_figure_policy_digest(policy_record)[:16]}"
        or policy_record.get("figure_id") != spec.get("figure_id")
    ):
        raise ValueError("effective figure policy identity or integrity hash is invalid")

    values = policy_record.get("resolved_values")
    formats = values.get("output_formats") if isinstance(values, dict) else None
    if (
        not isinstance(formats, list)
        or any(not isinstance(item, str) for item in formats)
        or len(formats) != len(set(formats))
        or not {"pdf", "tif"}.issubset(formats)
        or not set(formats).issubset(set(OUTPUT_FORMATS))
        or set(formats) != declared_formats
    ):
        raise ValueError("QC output formats do not match the immutable effective policy")
    if report.get("raster_dpi") != values.get("raster_dpi"):
        raise ValueError("QC raster DPI does not match the immutable effective policy")
    pdf_value = report.get("files", {}).get("pdf")
    if not isinstance(pdf_value, str):
        raise ValueError("structured QC report must include its PDF master")
    pdf_path = Path(pdf_value).expanduser().resolve(strict=True)
    pdf_path.relative_to(project_root)
    output_stem = pdf_path.with_suffix("")
    stale_files = [
        output_stem.with_suffix(f".{extension}")
        for extension in {"pdf", "svg", "tif", "png"} - set(formats)
        if (
            output_stem.with_suffix(f".{extension}").exists()
            or output_stem.with_suffix(f".{extension}").is_symlink()
        )
    ]
    if stale_files:
        raise ValueError(
            f"project folder contains output formats excluded by the effective policy: {stale_files}"
        )

    spec_path_value = report.get("figure_spec_path")
    spec_hash = report.get("figure_spec_sha256")
    if not isinstance(spec_hash, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", spec_hash):
        raise ValueError("structured FigureSpec source SHA-256 is missing or malformed")
    spec_path = project_file(spec_path_value, "FigureSpec source")
    if _sha256_file(spec_path).lower() != spec_hash.lower():
        raise ValueError("FigureSpec source bytes do not match the QC report")
    spec_payload = json.loads(spec_path.read_text(encoding="utf-8"))
    _validate(spec_payload, "figure_spec.schema.json", "FigureSpec")
    if (
        spec_payload != spec
        or policy_record.get("canonical_input_hashes", {}).get("figure_spec_sha256") != spec_hash
    ):
        raise ValueError("FigureSpec source, report and immutable policy snapshot are not consistently bound")

    artifact_ids = report.get("source_artifact_ids")
    source_hashes = report.get("source_hashes")
    if artifact_ids != spec_payload.get("source_artifact_ids"):
        raise ValueError("QC source ART IDs/order differ from the structured FigureSpec")
    verified_records, _ = _verified_artifacts(project_root, spec_payload)
    expected_hashes = [str(verified_records[item].get("sha256", "")).lower() for item in artifact_ids]
    if (
        not isinstance(source_hashes, list)
        or [str(item).lower() for item in source_hashes] != expected_hashes
    ):
        raise ValueError("QC source ART hashes do not match the approved Blueprint, registry and source bytes")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a SMAF figure QC report and its output files.")
    parser.add_argument("--report", type=Path, required=True, help="QC JSON produced by export_figure")
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"FAIL: cannot read report: {exc}", file=sys.stderr)
        return 2

    supported = set(OUTPUT_FORMATS)
    mandatory = {"pdf", "tif"}
    files = report.get("files", {})
    hashes = report.get("output_hashes", {})
    declared = set(files) if isinstance(files, dict) else set()
    missing = sorted(mandatory - declared)
    unsupported = sorted(declared - supported)
    format_set_mismatch = not isinstance(hashes, dict) or set(hashes) != declared
    structured_provenance_error = None
    try:
        _verify_structured_qc_provenance(Path.cwd().resolve(), report, declared)
    except Exception as exc:
        structured_provenance_error = str(exc)
    invalid: list[str] = []
    mismatched: list[str] = []
    for extension in sorted(declared & supported):
        try:
            path = Path(files[extension]).expanduser()
            if not path.is_file() or path.stat().st_size == 0:
                invalid.append(extension)
                continue
            entry = hashes.get(extension) if isinstance(hashes, dict) else None
            if (
                not isinstance(entry, dict)
                or not isinstance(entry.get("sha256"), str)
                or not re.fullmatch(r"[a-fA-F0-9]{64}", entry["sha256"])
                or entry.get("size_bytes") != path.stat().st_size
            ):
                mismatched.append(extension)
                continue
            if _sha256_file(path).lower() != entry["sha256"].lower():
                mismatched.append(extension)
        except (OSError, TypeError, ValueError):
            invalid.append(extension)

    tiff_dpi_ok = False
    tif_value = files.get("tif") if isinstance(files, dict) else None
    if isinstance(tif_value, str) and Path(tif_value).is_file():
        try:
            from PIL import Image
            with Image.open(tif_value) as image_file:
                dpi_info = image_file.info.get("dpi", (0, 0))
                tiff_dpi_ok = (
                    bool(dpi_info)
                    and min(dpi_info) >= float(report.get("raster_dpi", 600)) * 0.98
                    and image_file.mode == TIFF_COLOUR_MODE
                )
        except Exception:
            tiff_dpi_ok = False
    font_audit = report.get("pdf_font_audit", {})
    audited_fonts = font_audit.get("fonts") if isinstance(font_audit, dict) else None
    font_pass = (
        isinstance(font_audit, dict)
        and font_audit.get("status") == "PASS"
        and isinstance(audited_fonts, list)
        and bool(audited_fonts)
        and all(
            isinstance(font, dict)
            and font.get("embedded") is True
            and font.get("is_arial") is True
            and font.get("is_truetype") is True
            for font in audited_fonts
        )
    )
    if (
        report.get("status") != "PASS_WITH_VISUAL_REVIEW"
        or missing or unsupported or format_set_mismatch or invalid or mismatched
        or structured_provenance_error is not None
        or not tiff_dpi_ok or not font_pass
    ):
        print(json.dumps({
            "status": "FAIL",
            "missing": missing,
            "unsupported": unsupported,
            "format_set_mismatch": format_set_mismatch,
            "structured_provenance_error": structured_provenance_error,
            "invalid": invalid,
            "mismatched": mismatched,
            "tiff_dpi_or_mode_ok": tiff_dpi_ok,
            "pdf_font_audit": font_audit,
        }, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
