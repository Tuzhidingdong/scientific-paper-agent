"""Typed deterministic Panel Renderer and Figure Composer.

The renderer accepts only validated FigureSpec data bindings and a persisted
effective-policy record. It never evaluates worker-supplied Python or geometry.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import jsonschema

from smaf.figures.policy import (
    FigurePolicyError,
    _canonical_bytes,
    _load_schema,
    _validate,
    effective_figure_policy_digest,
    figure_policy_baseline_path,
    load_figure_baseline,
    verify_effective_figure_policy_sources,
)
from smaf.figures.semantics import FigureSemanticError, FigureSemanticRegistry


class FigureRenderError(ValueError):
    """A FigureSpec cannot be rendered deterministically from registered data."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _project_file(project_root: Path, value: str | Path, label: str) -> Path:
    supplied = Path(value).expanduser()
    if not supplied.is_absolute():
        supplied = project_root / supplied
    cursor = supplied
    while True:
        if cursor.is_symlink():
            raise FigureRenderError(f"{label} must not traverse symbolic links: {supplied}")
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    try:
        resolved = supplied.resolve(strict=True)
        resolved.relative_to(project_root)
    except (OSError, ValueError) as exc:
        raise FigureRenderError(f"{label} is missing or outside the project: {supplied}") from exc
    if not resolved.is_file():
        raise FigureRenderError(f"{label} is not a regular file: {resolved}")
    return resolved


def _read_json(path: Path, label: str) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FigureRenderError(f"{label} is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise FigureRenderError(f"{label} must be a JSON object")
    return value, raw


def _load_spec_and_policy(
    project_root: Path,
    figure_spec_path: str | Path,
    policy_record_path: str | Path,
) -> tuple[dict[str, Any], dict[str, Any], Path, Path]:
    spec_path = _project_file(project_root, figure_spec_path, "FigureSpec")
    policy_path = _project_file(project_root, policy_record_path, "effective figure policy")
    spec, spec_raw = _read_json(spec_path, "FigureSpec")
    policy, _ = _read_json(policy_path, "effective figure policy")
    try:
        _validate(spec, "figure_spec.schema.json", "FigureSpec")
        _validate(policy, "effective_figure_policy.schema.json", "effective figure policy")
    except FigurePolicyError as exc:
        raise FigureRenderError(str(exc)) from exc

    if policy_path.parent != (project_root / "plans" / "figure_policies" / "records").resolve():
        raise FigureRenderError("effective figure policy must be loaded from the immutable policy-record directory")
    if policy_path.stem != policy["policy_id"]:
        raise FigureRenderError("effective figure policy filename does not match policy_id")
    if policy["figure_id"] != spec["figure_id"]:
        raise FigureRenderError("effective figure policy belongs to a different FigureSpec")
    if policy["canonical_input_hashes"]["figure_spec_sha256"] != hashlib.sha256(spec_raw).hexdigest():
        raise FigureRenderError("FigureSpec bytes differ from the policy snapshot input hash")

    baseline_path = figure_policy_baseline_path()
    if _sha256_file(baseline_path) != policy["canonical_input_hashes"]["baseline_sha256"]:
        raise FigureRenderError("canonical figure baseline changed after policy resolution")
    expected_policy_id = f"FPOL-{effective_figure_policy_digest(policy)[:16]}"
    if policy["policy_id"] != expected_policy_id:
        raise FigureRenderError("effective figure policy integrity hash is invalid")
    try:
        verify_effective_figure_policy_sources(project_root, policy)
    except FigurePolicyError as exc:
        raise FigureRenderError(f"effective figure policy source evidence is no longer valid: {exc}") from exc
    return spec, policy, spec_path, policy_path


def _verified_artifacts(
    project_root: Path,
    figure_spec: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, Path]]:
    from smaf.project.blueprint import BlueprintManager

    manager = BlueprintManager(project_root)
    try:
        approved = manager.require_approved()
    except (OSError, ValueError) as exc:
        raise FigureRenderError(f"figure rendering requires a current approved Blueprint: {exc}") from exc

    snapshot = approved.get("artifact_snapshot", {})
    snapshot_records = {
        item["artifact_id"]: item
        for item in snapshot.get("artifacts", [])
        if isinstance(item, dict) and isinstance(item.get("artifact_id"), str)
    }
    selected_ids = set(approved.get("proposal", {}).get("author_selected_artifact_ids", []))
    required_ids = set(figure_spec["source_artifact_ids"])
    if not required_ids.issubset(selected_ids):
        raise FigureRenderError(
            f"FigureSpec contains ART sources not selected by the author: {sorted(required_ids - selected_ids)}"
        )

    registry = manager._artifact_registry_records()
    records: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    for artifact_id in sorted(required_ids):
        snapshot_record = snapshot_records.get(artifact_id)
        registry_entry = registry.get(artifact_id)
        if snapshot_record is None or registry_entry is None:
            raise FigureRenderError(f"FigureSpec source ART is not registered: {artifact_id}")
        record, registry_sha256, registry_relative = registry_entry
        if (
            snapshot_record.get("registry_record_sha256") != registry_sha256
            or snapshot_record.get("registry_record_relative_path") != registry_relative
            or snapshot_record.get("relative_path") != record.get("relative_path")
            or snapshot_record.get("sha256") != str(record.get("sha256", "")).lower()
            or snapshot_record.get("size_bytes") != record.get("size_bytes")
        ):
            raise FigureRenderError(f"ART registry record differs from the approved Blueprint snapshot: {artifact_id}")
        try:
            source_path = manager._safe_artifact_source(record.get("relative_path"), artifact_id)
        except (OSError, ValueError) as exc:
            raise FigureRenderError(f"ART source is unsafe or missing: {artifact_id}: {exc}") from exc
        if (
            source_path.stat().st_size != snapshot_record["size_bytes"]
            or _sha256_file(source_path) != snapshot_record["sha256"]
        ):
            raise FigureRenderError(f"ART source bytes changed after Blueprint approval: {artifact_id}")
        records[artifact_id] = record
        paths[artifact_id] = source_path
    return records, paths


def _read_table(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    suffix = path.suffix.casefold()
    if suffix not in {".csv", ".tsv"}:
        raise FigureRenderError(
            f"numeric plot data must be supplied as registered CSV or TSV files; got {path.name}"
        )
    delimiter = "\t" if suffix == ".tsv" else ","
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, delimiter=delimiter)
            if not reader.fieldnames:
                raise FigureRenderError(f"table has no header row: {path.name}")
            fields = [str(item).strip() for item in reader.fieldnames]
            if len(fields) != len(set(fields)) or any(not field for field in fields):
                raise FigureRenderError(f"table has duplicate or empty column names: {path.name}")
            rows: list[dict[str, str]] = []
            for index, row in enumerate(reader, start=2):
                if None in row:
                    raise FigureRenderError(f"table row {index} has more fields than the header: {path.name}")
                values = {str(key).strip(): (value or "").strip() for key, value in row.items()}
                if not any(values.values()):
                    continue
                rows.append(values)
    except UnicodeDecodeError as exc:
        raise FigureRenderError(f"table is not valid UTF-8 text: {path.name}") from exc
    except OSError as exc:
        raise FigureRenderError(f"cannot read table {path.name}: {exc}") from exc
    if not rows:
        raise FigureRenderError(f"table contains no data rows: {path.name}")
    return fields, rows


def _numeric(value: Any, *, context: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise FigureRenderError(f"{context} must be numeric; found {value!r}") from exc
    if not math.isfinite(result):
        raise FigureRenderError(f"{context} must be finite; found {value!r}")
    return result


def _comparable(value: str) -> float | str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    return number if math.isfinite(number) else value


def _matches_filters(row: dict[str, str], filters: list[dict[str, Any]]) -> bool:
    for item in filters:
        field = item["field"]
        if field not in row:
            raise FigureRenderError(f"filter field is absent from the registered table: {field}")
        actual = _comparable(row[field])
        expected = item["value"]
        if item["operator"] == "in":
            candidates = [_comparable(str(value)) for value in expected]
            matched = actual in candidates
        else:
            target = _comparable(str(expected))
            operation = item["operator"]
            if operation == "eq":
                matched = actual == target
            elif operation == "neq":
                matched = actual != target
            elif operation in {"gt", "gte", "lt", "lte"}:
                if not isinstance(actual, float) or not isinstance(target, float):
                    raise FigureRenderError(f"ordered filter {field!r} requires numeric values")
                matched = {
                    "gt": actual > target,
                    "gte": actual >= target,
                    "lt": actual < target,
                    "lte": actual <= target,
                }[operation]
            else:
                raise FigureRenderError(f"unsupported filter operator: {operation}")
        if not matched:
            return False
    return True


def _load_series(
    series: dict[str, Any],
    artifact_paths: dict[str, Path],
    table_cache: dict[str, tuple[list[str], list[dict[str, str]]]],
    *,
    require_numeric_x: bool,
) -> dict[str, Any]:
    artifact_id = series["source_artifact_id"]
    path = artifact_paths[artifact_id]
    if artifact_id not in table_cache:
        table_cache[artifact_id] = _read_table(path)
    fields, rows = table_cache[artifact_id]
    required_fields = [series["x_field"], series["y_field"]]
    if series.get("error_field"):
        required_fields.append(series["error_field"])
    if series.get("value_field"):
        required_fields.append(series["value_field"])
    missing = sorted(set(required_fields) - set(fields))
    if missing:
        raise FigureRenderError(
            f"series {series['series_id']} references absent columns in {path.name}: {missing}"
        )
    selected = [row for row in rows if _matches_filters(row, series.get("filters", []))]
    if not selected:
        raise FigureRenderError(f"series {series['series_id']} has no rows after applying its filters")
    raw_x = [row[series["x_field"]] for row in selected]
    if require_numeric_x:
        x_values: list[Any] = [
            _numeric(value, context=f"{path.name}:{series['x_field']}")
            for value in raw_x
        ]
    else:
        x_values = []
        for value in raw_x:
            try:
                number = float(value)
            except ValueError:
                x_values.append(value)
            else:
                if not math.isfinite(number):
                    raise FigureRenderError(f"non-finite x value in {path.name}:{series['x_field']}")
                x_values.append(number)
    y_values = [
        _numeric(row[series["y_field"]], context=f"{path.name}:{series['y_field']}")
        for row in selected
    ]
    error_values = None
    if series.get("error_field"):
        error_values = [
            _numeric(row[series["error_field"]], context=f"{path.name}:{series['error_field']}")
            for row in selected
        ]
        if any(value < 0 for value in error_values):
            raise FigureRenderError(f"series {series['series_id']} contains a negative error magnitude")
    value_values = None
    if series.get("value_field"):
        value_values = [
            _numeric(row[series["value_field"]], context=f"{path.name}:{series['value_field']}")
            for row in selected
        ]
    return {
        "series_id": series["series_id"],
        "label": series["label"],
        "entity_id": series.get("entity_id") or f"{artifact_id}:{series['series_id']}",
        "source_artifact_id": artifact_id,
        "x": x_values,
        "y": y_values,
        "error": error_values,
        "value": value_values,
    }


def _prepare_panels(
    figure_spec: dict[str, Any],
    artifact_paths: dict[str, Path],
) -> list[dict[str, Any]]:
    table_cache: dict[str, tuple[list[str], list[dict[str, str]]]] = {}
    prepared: list[dict[str, Any]] = []
    for panel in figure_spec["panels"]:
        kind = panel["plot_type"]
        if kind == "image":
            artifact_id = panel["image"]["source_artifact_id"]
            image_path = artifact_paths[artifact_id]
            if image_path.suffix.casefold() not in {".png", ".tif", ".tiff", ".jpg", ".jpeg"}:
                raise FigureRenderError(
                    f"image panel {panel['panel_id']} requires a registered PNG/TIFF/JPEG source; "
                    f"got {image_path.name}"
                )
            prepared.append({"panel": panel, "image_path": image_path, "series": []})
            continue
        series_items = []
        numeric_x = kind in {"line", "scatter", "errorbar", "heatmap", "contour"}
        for series in panel["series"]:
            series_items.append(
                _load_series(
                    series,
                    artifact_paths,
                    table_cache,
                    require_numeric_x=numeric_x,
                )
            )
        if kind in {"heatmap", "contour"}:
            if len(series_items) != 1:
                raise FigureRenderError(f"{kind} panels currently require exactly one gridded series")
            item = series_items[0]
            coordinates = list(zip(item["x"], item["y"], item["value"], strict=True))
            x_grid = sorted({entry[0] for entry in coordinates})
            y_grid = sorted({entry[1] for entry in coordinates})
            if len(x_grid) < 2 or len(y_grid) < 2:
                raise FigureRenderError(f"{kind} requires at least two unique x and y coordinates")
            import numpy as np

            matrix = np.full((len(y_grid), len(x_grid)), np.nan, dtype=float)
            x_index = {value: index for index, value in enumerate(x_grid)}
            y_index = {value: index for index, value in enumerate(y_grid)}
            for x_value, y_value, z_value in coordinates:
                row_index, column_index = y_index[y_value], x_index[x_value]
                if not math.isnan(matrix[row_index, column_index]):
                    raise FigureRenderError(
                        f"{kind} data contain duplicate coordinate pair ({x_value}, {y_value})"
                    )
                matrix[row_index, column_index] = z_value
            if np.isnan(matrix).any():
                raise FigureRenderError(f"{kind} data do not form a complete rectangular grid")
            prepared.append({
                "panel": panel,
                "series": series_items,
                "x_grid": x_grid,
                "y_grid": y_grid,
                "matrix": matrix,
            })
        else:
            prepared.append({"panel": panel, "series": series_items})
    return prepared


def _axis_label(axis: dict[str, Any]) -> str:
    unit = axis.get("unit")
    return f"{axis['label']} ({unit})" if unit else axis["label"]


def _configure_axis(ax: Any, panel: dict[str, Any], values: dict[str, Any]) -> None:
    for name, setter in (("x_axis", ax.set_xlabel), ("y_axis", ax.set_ylabel)):
        axis = panel.get(name)
        if axis is None:
            continue
        setter(_axis_label(axis))
        scale = "log" if axis["scale"] == "log10" else "linear"
        (ax.set_xscale if name == "x_axis" else ax.set_yscale)(scale)
        minimum, maximum = axis.get("minimum"), axis.get("maximum")
        if minimum is not None and maximum is not None:
            (ax.set_xlim if name == "x_axis" else ax.set_ylim)(minimum, maximum)
    ax.tick_params(axis="both", which="both", colors=values["text_colour"], labelsize=float(values["text_pt"]))
    ax.set_axisbelow(True)


def _render_bar(ax: Any, panel: dict[str, Any], series: list[dict[str, Any]], colours: dict[str, str], defaults: dict[str, Any]) -> None:
    categories: list[Any] = []
    for item in series:
        for value in item["x"]:
            if value not in categories:
                categories.append(value)
    if not categories:
        raise FigureRenderError(f"bar panel {panel['panel_id']} has no categories")
    positions = list(range(len(categories)))
    group_width = float(defaults["bar_group_width_fraction"])
    individual_width = group_width / max(1, len(series))
    for series_index, item in enumerate(series):
        if len(item["x"]) != len(set(item["x"])):
            raise FigureRenderError(
                f"bar series {item['series_id']} contains duplicate category values; aggregation must be explicit"
            )
        lookup = dict(zip(item["x"], item["y"], strict=True))
        offset = (series_index - (len(series) - 1) / 2) * individual_width
        values = [lookup.get(category, float("nan")) for category in categories]
        if any(not math.isfinite(value) for value in values):
            raise FigureRenderError(
                f"bar series {item['series_id']} is missing one or more categories present in its group"
            )
        ax.bar(
            [position + offset for position in positions],
            values,
            width=individual_width * 0.9,
            label=item["label"],
            color=colours[item["entity_id"]],
            edgecolor="black",
            linewidth=float(defaults["bar_edge_width_pt"]),
        )
    ax.set_xticks(positions, [str(value) for value in categories])


def _render_panel(
    ax: Any,
    prepared: dict[str, Any],
    colours: dict[str, str],
    *,
    norm: Any,
    cmap: str,
    plot_defaults: dict[str, Any],
    policy_values: dict[str, Any],
) -> Any | None:
    panel = prepared["panel"]
    kind = panel["plot_type"]
    mappable = None
    if kind == "image":
        from PIL import Image

        try:
            with Image.open(prepared["image_path"]) as source_image:
                source_image.load()
                image = source_image.convert("RGB")
        except (OSError, ValueError) as exc:
            raise FigureRenderError(
                f"image panel {panel['panel_id']} source cannot be decoded as a supported raster image: {exc}"
            ) from exc
        try:
            ax.imshow(image, aspect="equal", interpolation=plot_defaults["image_interpolation"])
        finally:
            image.close()
        ax.set_axis_off()
    elif kind in {"bar", "grouped_bar"}:
        _render_bar(ax, panel, prepared["series"], colours, plot_defaults)
    elif kind == "line":
        for item in prepared["series"]:
            ax.plot(
                item["x"],
                item["y"],
                color=colours[item["entity_id"]],
                linewidth=float(plot_defaults["default_width_pt"]),
                label=item["label"],
            )
    elif kind == "scatter":
        for item in prepared["series"]:
            ax.scatter(
                item["x"],
                item["y"],
                color=colours[item["entity_id"]],
                s=float(plot_defaults["marker_size_pt"]) ** 2,
                label=item["label"],
                edgecolors="none",
            )
    elif kind == "errorbar":
        for item in prepared["series"]:
            ax.errorbar(
                item["x"],
                item["y"],
                yerr=item["error"],
                color=colours[item["entity_id"]],
                linewidth=float(plot_defaults["default_width_pt"]),
                capsize=float(plot_defaults["errorbar_cap_size_pt"]),
                markersize=float(plot_defaults["marker_size_pt"]),
                marker="o",
                label=item["label"],
            )
    elif kind == "heatmap":
        mappable = ax.pcolormesh(
            prepared["x_grid"],
            prepared["y_grid"],
            prepared["matrix"],
            cmap=cmap,
            norm=norm,
            shading="auto",
        )
    elif kind == "contour":
        mappable = ax.contourf(
            prepared["x_grid"],
            prepared["y_grid"],
            prepared["matrix"],
            levels=int(plot_defaults["contour_levels"]),
            cmap=cmap,
            norm=norm,
        )
    else:
        raise FigureRenderError(f"no deterministic renderer registered for plot type {kind!r}")

    _configure_axis(ax, panel, policy_values)
    ax.text(
        0.02,
        0.98,
        panel["panel_id"],
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=float(policy_values["panel_label_pt"]),
        fontweight="bold",
        color=policy_values["text_colour"],
        clip_on=False,
    )
    return mappable


class PanelRenderer:
    """Render one validated PanelSpec into a Python-owned Matplotlib Axes."""

    def __init__(self, policy_values: dict[str, Any]):
        self.policy_values = policy_values
        self.palette = list(policy_values["categorical_palette"])
        self.continuous_colormaps = list(policy_values["continuous_colormaps"])
        self.plot_defaults = dict(policy_values["plot_defaults"])
        if not self.continuous_colormaps:
            raise FigureRenderError("effective figure policy contains no allowed continuous colormap")

    def render(self, ax: Any, prepared_panel: dict[str, Any], colours: dict[str, str], *, norm: Any) -> Any | None:
        return _render_panel(
            ax,
            prepared_panel,
            colours,
            norm=norm,
            cmap=self.continuous_colormaps[0],
            plot_defaults=self.plot_defaults,
            policy_values=self.policy_values,
        )


class FigureComposer:
    """Compose ordered panels using only the effective policy's finite layout."""

    def __init__(self, effective_policy: dict[str, Any]):
        self.policy = effective_policy
        self.values = effective_policy["resolved_values"]

    def compose(
        self,
        figure_spec: dict[str, Any],
        prepared_panels: list[dict[str, Any]],
        colours: dict[str, str],
    ) -> Any:
        import numpy as np
        import matplotlib.pyplot as plt
        from matplotlib.colors import Normalize
        from cycler import cycler

        values = self.values
        rows = int(values["layout_rows"])
        columns = int(values["layout_columns"])
        width_mm = float(values["width_mm"])
        geometry = values["layout_geometry"]
        height_mm = (
            float(geometry["top_margin_mm"])
            + float(geometry["bottom_margin_mm"])
            + rows * float(geometry["panel_height_mm"])
            + max(0, rows - 1) * float(geometry["vertical_gap_mm"])
        )
        if height_mm > float(values["height_limit_mm"]):
            raise FigureRenderError(
                f"deterministic layout height {height_mm:g} mm exceeds policy limit {values['height_limit_mm']:g} mm"
            )

        shared_legend = figure_spec.get("shared_legend", "none")
        shared_colourbar = bool(figure_spec.get("shared_colourbar", False))
        extras = float(geometry["external_legend_margin_mm"])
        cbar_extra = float(geometry["shared_colourbar_margin_mm"])
        left_mm = float(geometry["left_margin_mm"]) + (extras if shared_legend == "left" else 0.0)
        right_mm = float(geometry["right_margin_mm"])
        if shared_legend == "right":
            right_mm += extras
        if shared_colourbar:
            right_mm += cbar_extra
        top_mm = float(geometry["top_margin_mm"]) + (extras if shared_legend == "top" else 0.0)
        bottom_mm = float(geometry["bottom_margin_mm"]) + (extras if shared_legend == "bottom" else 0.0)
        if left_mm + right_mm >= width_mm or top_mm + bottom_mm >= height_mm:
            raise FigureRenderError("effective external legend/colourbar margins leave no usable panel area")
        panel_width_mm = (
            width_mm - left_mm - right_mm
            - max(0, columns - 1) * float(geometry["horizontal_gap_mm"])
        ) / columns
        if (
            panel_width_mm < float(geometry["minimum_panel_width_mm"])
            or float(geometry["panel_height_mm"]) < float(geometry["minimum_panel_height_mm"])
        ):
            raise FigureRenderError(
                f"layout produces undersized panels ({panel_width_mm:.2f} × "
                f"{float(geometry['panel_height_mm']):.2f} mm); choose a wider profile or fewer columns"
            )

        palette = list(values["categorical_palette"])
        rc = {
            "font.family": values["font_family"],
            "font.size": values["text_pt"],
            "axes.labelsize": values["text_pt"],
            "xtick.labelsize": values["text_pt"],
            "ytick.labelsize": values["text_pt"],
            "legend.fontsize": values["text_pt"],
            "text.color": values["text_colour"],
            "axes.labelcolor": values["text_colour"],
            "xtick.color": values["text_colour"],
            "ytick.color": values["text_colour"],
            "figure.facecolor": values["background_colour"],
            "axes.facecolor": values["background_colour"],
            "axes.prop_cycle": cycler(color=palette),
            "lines.linewidth": float(values["plot_defaults"]["default_width_pt"]),
            "lines.markersize": float(values["plot_defaults"]["marker_size_pt"]),
            "patch.linewidth": float(values["plot_defaults"]["bar_edge_width_pt"]),
            "axes.grid": False,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "svg.fonttype": "none",
        }
        with plt.rc_context(rc):
            fig, axes_grid = plt.subplots(
                rows,
                columns,
                figsize=(width_mm / 25.4, height_mm / 25.4),
                squeeze=False,
                facecolor=values["background_colour"],
            )
            fig.subplots_adjust(
                left=left_mm / width_mm,
                right=1.0 - right_mm / width_mm,
                bottom=bottom_mm / height_mm,
                top=1.0 - top_mm / height_mm,
                wspace=float(geometry["horizontal_gap_mm"]) / max(1.0, (width_mm - left_mm - right_mm) / columns),
                hspace=float(geometry["vertical_gap_mm"]) / float(geometry["panel_height_mm"]),
            )
            all_z: list[float] = []
            for prepared in prepared_panels:
                if "matrix" in prepared:
                    all_z.extend(float(value) for value in np.asarray(prepared["matrix"]).ravel())
            norm = None
            if all_z:
                z_min, z_max = min(all_z), max(all_z)
                if math.isclose(z_min, z_max):
                    delta = abs(z_min) * 0.01 or 1.0
                    z_min, z_max = z_min - delta, z_max + delta
                norm = Normalize(vmin=z_min, vmax=z_max)

            renderer = PanelRenderer(values)
            active_axes: list[Any] = []
            mappables: list[Any] = []
            legend_handles: dict[str, Any] = {}
            legend_labels: dict[str, str] = {}
            for index, prepared in enumerate(prepared_panels):
                row, column = divmod(index, columns)
                ax = axes_grid[row][column]
                active_axes.append(ax)
                mappable = renderer.render(ax, prepared, colours, norm=norm)
                if mappable is not None:
                    mappables.append(mappable)
                handles, labels = ax.get_legend_handles_labels()
                for handle, label in zip(handles, labels, strict=True):
                    legend_handles.setdefault(label, handle)
                    legend_labels.setdefault(label, label)
                if shared_legend == "none" and len(labels) > 1:
                    legend = ax.legend(frameon=False)
                    for text_item in legend.get_texts():
                        text_item.set_color("black")
                        text_item.set_fontsize(float(values["text_pt"]))
            for index in range(len(prepared_panels), rows * columns):
                row, column = divmod(index, columns)
                axes_grid[row][column].set_visible(False)

            if shared_legend != "none" and legend_handles:
                location_map = {
                    "top": ("upper center", (0.5, 1.0)),
                    "bottom": ("lower center", (0.5, 0.0)),
                    "left": ("center left", (0.0, 0.5)),
                    "right": ("center right", (1.0, 0.5)),
                }
                location, anchor = location_map[shared_legend]
                legend = fig.legend(
                    list(legend_handles.values()),
                    list(legend_labels.values()),
                    loc=location,
                    bbox_to_anchor=anchor,
                    ncol=min(4, max(1, len(legend_handles))),
                    frameon=False,
                )
                for text_item in legend.get_texts():
                    text_item.set_color("black")
                    text_item.set_fontsize(float(values["text_pt"]))
            if shared_colourbar:
                if not mappables:
                    plt.close(fig)
                    raise FigureRenderError("FigureSpec requests a shared colourbar but no panel renders a continuous field")
                colourbar = fig.colorbar(mappables[0], ax=active_axes, location="right")
                colourbar.ax.tick_params(labelsize=float(values["text_pt"]), colors="black")
                colourbar.set_label("Value", color="black", fontsize=float(values["text_pt"]))
            return fig


def render_figure_content(
    project_root: str | Path,
    figure_spec_path: str | Path,
    policy_record_path: str | Path,
    *,
    source_script_path: str | Path,
) -> tuple[Any, dict[str, Any]]:
    """Render a persisted FigureSpec under its immutable effective policy."""
    root = Path(project_root).expanduser().resolve()
    spec, policy, spec_path, _ = _load_spec_and_policy(root, figure_spec_path, policy_record_path)
    records, artifact_paths = _verified_artifacts(root, spec)
    prepared = _prepare_panels(spec, artifact_paths)
    values = policy["resolved_values"]

    entity_ids = [
        series.get("entity_id") or f"{series['source_artifact_id']}:{series['series_id']}"
        for panel in spec["panels"]
        for series in panel.get("series", [])
    ]
    semantic_registry = FigureSemanticRegistry(root, list(values["categorical_palette"]))
    try:
        colours = semantic_registry.assign(entity_ids)
        semantic_assignments = semantic_registry.describe(entity_ids)
    except FigureSemanticError as exc:
        raise FigureRenderError(str(exc)) from exc

    composer = FigureComposer(policy)
    figure = composer.compose(spec, prepared, colours)
    source_ids = list(spec["source_artifact_ids"])
    source_script = _project_file(root, source_script_path, "figure runner script")
    policy_file = root / "plans" / "figure_policies" / "records" / f"{policy['policy_id']}.json"
    metadata = {
        "source_artifact_ids": source_ids,
        "source_hashes": [records[item]["sha256"] for item in source_ids],
        "figure_spec": spec,
        "figure_spec_path": spec_path.relative_to(root).as_posix(),
        "figure_spec_sha256": _sha256_file(spec_path),
        "semantic_assignments": semantic_assignments,
        "source_script": str(source_script),
        "effective_policy_id": policy["policy_id"],
        "effective_policy_path": policy_file.relative_to(root).as_posix(),
        "effective_policy_sha256": _sha256_file(policy_file),
        "effective_policy_values": dict(policy["resolved_values"]),
        "notes": [
            f"effective_policy_id={policy['policy_id']}",
            f"effective_policy_sha256={_sha256_file(policy_file)}",
            f"project_semantic_registry={semantic_registry.records_root.relative_to(root).as_posix()}",
        ],
    }
    return figure, metadata


def _write_runner_script(
    project_root: Path,
    figure_spec_path: Path,
    policy_record_path: Path,
    output_stem: Path,
) -> Path:
    relative_spec = figure_spec_path.relative_to(project_root).as_posix()
    relative_policy = policy_record_path.relative_to(project_root).as_posix()
    relative_stem = output_stem.relative_to(project_root).as_posix()
    identity = hashlib.sha256(
        _canonical_bytes({
            "figure_spec": _sha256_file(figure_spec_path),
            "policy_record": _sha256_file(policy_record_path),
            "output_stem": relative_stem,
        })
    ).hexdigest()[:12]
    figure_spec, _ = _read_json(figure_spec_path, "FigureSpec")
    width_profile = figure_spec["width_profile"]
    scripts_root = project_root / "scripts" / "figures"
    scripts_root.mkdir(parents=True, exist_ok=True)
    if scripts_root.is_symlink():
        raise FigureRenderError("figure runner scripts directory must not be a symbolic link")
    script_path = scripts_root / f"{Path(relative_stem).stem}_{identity}.py"
    script = f'''"""Generated deterministic runner for SMAF figure {Path(relative_stem).stem}."""
from pathlib import Path
import matplotlib.pyplot as plt

plt.style.use("styles/smaf_publication.mplstyle")

from smaf.figures.renderer import render_figure_content
from smaf.figures.quality import export_figure

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIGURE_SPEC_PATH = PROJECT_ROOT / {relative_spec!r}
POLICY_RECORD_PATH = PROJECT_ROOT / {relative_policy!r}
OUTPUT_STEM = PROJECT_ROOT / {relative_stem!r}

fig, metadata = render_figure_content(
    PROJECT_ROOT,
    FIGURE_SPEC_PATH,
    POLICY_RECORD_PATH,
    source_script_path=Path(__file__),
)
try:
    export_figure(
        fig,
        OUTPUT_STEM,
        {width_profile!r},
        metadata=metadata,
    )
finally:
    plt.close(fig)
'''
    encoded = script.encode("utf-8")
    if script_path.exists():
        if script_path.read_bytes() != encoded:
            raise FigureRenderError(f"generated figure runner already exists with different content: {script_path}")
    else:
        with script_path.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    return script_path


def render_main() -> int:
    parser = argparse.ArgumentParser(description="Render a constrained SMAF FigureSpec and export publication files.")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--figure-spec", required=True, type=Path)
    parser.add_argument("--policy-record", required=True, type=Path)
    parser.add_argument("--output-stem", required=True, type=Path)
    args = parser.parse_args()
    root = args.project_root.expanduser().resolve()
    try:
        spec_path = _project_file(root, args.figure_spec, "FigureSpec")
        policy_path = _project_file(root, args.policy_record, "effective figure policy")
        output_stem = args.output_stem.expanduser()
        if not output_stem.is_absolute():
            output_stem = root / output_stem
        output_stem.parent.mkdir(parents=True, exist_ok=True)
        resolved_parent = output_stem.parent.resolve()
        resolved_parent.relative_to(root)
        if output_stem.parent.is_symlink():
            raise FigureRenderError("figure output directory must not be a symbolic link")
        script_path = _write_runner_script(root, spec_path, policy_path, output_stem.resolve())
        result = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise FigureRenderError(
                f"deterministic figure runner failed with exit code {result.returncode}:\n"
                f"{result.stdout}\n{result.stderr}"
            )
        report_path = output_stem.with_suffix(".qc.json")
        report, _ = _read_json(report_path, "figure QC report")
        if report.get("status") != "PASS_WITH_VISUAL_REVIEW":
            font_audit = report.get("pdf_font_audit", {})
            reason = font_audit.get("reason") if isinstance(font_audit, dict) else "QC did not pass"
            raise FigureRenderError(
                f"figure exports were created but are not delivery-eligible: "
                f"QC status={report.get('status')!r}; {reason}"
            )
        outputs = {
            "runner_script": script_path.relative_to(root).as_posix(),
            "qc_report": report_path.relative_to(root).as_posix(),
            "policy_record": policy_path.relative_to(root).as_posix(),
            "figure_spec": report["figure_spec_path"],
            "semantic_assignment_records": [
                item["relative_path"] for item in report.get("semantic_assignments", [])
            ],
            "files": {
                key: Path(value).relative_to(root).as_posix()
                for key, value in report["files"].items()
            },
            "policy_id": report["notes"][0].split("=", 1)[1],
        }
    except (OSError, ValueError, jsonschema.ValidationError) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    print(json.dumps({"status": "RENDERED_NEEDS_VISUAL_REVIEW", **outputs}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(render_main())
