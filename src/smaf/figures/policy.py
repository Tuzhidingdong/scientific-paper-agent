"""Deterministic resolution of the framework and verified journal figure policies.

Agents supply a closed FigureSpec. They do not supply visual geometry, colours,
fonts, or arbitrary renderer parameters. This module resolves those settings
from the canonical framework baseline and an optional verified journal source.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sysconfig
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import jsonschema
import yaml


class FigurePolicyError(ValueError):
    """A FigureSpec or applicable figure policy cannot be resolved safely."""


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def figure_policy_baseline_path() -> Path:
    source = _repo_root() / "policies" / "figure_visual_baseline.yaml"
    installed = (
        Path(sysconfig.get_path("data"))
        / "share" / "smaf" / "policies" / "figure_visual_baseline.yaml"
    )
    for candidate in (source, installed):
        if candidate.is_file():
            return candidate
    raise FigurePolicyError(
        "canonical figure visual baseline is unavailable; install SMAF with policy data"
    )


def _schema_path(name: str) -> Path:
    source = _repo_root() / "schemas" / name
    installed = Path(sysconfig.get_path("data")) / "share" / "smaf" / "schemas" / name
    for candidate in (source, installed):
        if candidate.is_file():
            return candidate
    raise FigurePolicyError(f"canonical SMAF schema is unavailable: {name}")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def effective_figure_policy_digest(record: dict[str, Any]) -> str:
    digest_payload = {
        "figure_id": record["figure_id"],
        "canonical_input_hashes": record["canonical_input_hashes"],
        "resolved_values": record["resolved_values"],
        "source_verification_state": record["source_verification_state"],
        "resolution_outcomes": record["resolution_outcomes"],
        "source_register": record.get("source_register", []),
    }
    return _sha256_bytes(_canonical_bytes(digest_payload))


def _write_new_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    try:
        with path.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise FigurePolicyError(f"cannot verify existing immutable figure policy: {exc}") from exc
        stable_keys = {
            "policy_id", "status", "resolution_outcomes", "figure_id",
            "resolved_values", "source_verification_state",
            "canonical_input_hashes", "source_register",
        }
        if any(existing.get(key) != payload.get(key) for key in stable_keys):
            raise FigurePolicyError(
                f"immutable figure policy ID already exists with different content: {path.name}"
            )


def load_figure_baseline() -> dict[str, Any]:
    """Load the one canonical framework visual-policy file."""
    path = figure_policy_baseline_path()
    try:
        baseline = yaml.safe_load(path.read_bytes())
    except (OSError, yaml.YAMLError) as exc:
        raise FigurePolicyError(f"cannot load figure visual baseline: {exc}") from exc
    if not isinstance(baseline, dict) or baseline.get("authority") != "framework_default":
        raise FigurePolicyError("figure visual baseline has an invalid authority declaration")
    required = {
        "policy_version", "width_profiles_mm", "max_height_mm", "typography",
        "line", "palette", "continuous_colormaps", "raster", "layout_templates", "layout_geometry",
        "supported_plot_types",
    }
    if required - set(baseline):
        raise FigurePolicyError(
            f"figure visual baseline is missing fields: {sorted(required - set(baseline))}"
        )
    schema = _load_schema("figure_visual_baseline.schema.json")
    try:
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(baseline)
    except jsonschema.ValidationError as exc:
        location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
        raise FigurePolicyError(
            f"figure visual baseline violates its schema at {location}: {exc.message}"
        ) from exc
    if baseline["raster"]["default_dpi"] < baseline["raster"]["minimum_dpi"]:
        raise FigurePolicyError("figure baseline default DPI must not be below its minimum DPI")
    for layout_id, layout in baseline["layout_templates"].items():
        if layout["max_panels"] > layout["rows"] * layout["columns"]:
            raise FigurePolicyError(
                f"figure layout {layout_id} declares more panels than its grid cells"
            )
    return baseline


def _load_schema(name: str) -> dict[str, Any]:
    try:
        return json.loads(_schema_path(name).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FigurePolicyError(f"cannot load schema {name}: {exc}") from exc


def _validate(value: Any, schema_name: str, label: str) -> None:
    schema = _load_schema(schema_name)
    try:
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(value)
    except jsonschema.ValidationError as exc:
        location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
        raise FigurePolicyError(
            f"{label} violates {schema_name} at {location}: {exc.message}"
        ) from exc


def _read_json_input(value: dict[str, Any] | str | Path, label: str) -> tuple[dict[str, Any], str]:
    if isinstance(value, dict):
        payload = value
        raw_hash = _sha256_bytes(_canonical_bytes(value))
    else:
        supplied = Path(value).expanduser()
        cursor = supplied
        while True:
            if cursor.is_symlink():
                raise FigurePolicyError(f"{label} path must not traverse symbolic links: {supplied}")
            if cursor.parent == cursor:
                break
            cursor = cursor.parent
        path = supplied.resolve()
        if not path.is_file():
            raise FigurePolicyError(f"{label} must be a regular JSON file: {path}")
        raw = path.read_bytes()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FigurePolicyError(f"{label} is not valid UTF-8 JSON: {exc}") from exc
        raw_hash = _sha256_bytes(raw)
    if not isinstance(payload, dict):
        raise FigurePolicyError(f"{label} must be a JSON object")
    return payload, raw_hash


def _project_relative_file(project_root: Path, relative_path: Any, label: str) -> Path:
    if (
        not isinstance(relative_path, str)
        or not relative_path
        or "\\" in relative_path
        or Path(relative_path).is_absolute()
        or ".." in Path(relative_path).parts
    ):
        raise FigurePolicyError(f"{label} must be a safe project-relative path")
    candidate = project_root / relative_path
    cursor = project_root
    for part in Path(relative_path).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise FigurePolicyError(f"{label} path must not traverse symbolic links: {relative_path}")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(project_root)
    except (OSError, ValueError) as exc:
        raise FigurePolicyError(f"{label} is missing or outside the project: {relative_path}") from exc
    if not resolved.is_file():
        raise FigurePolicyError(f"{label} is not a regular project file: {relative_path}")
    return resolved


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_worker_c_compliance_evidence(
    project_root: Path, override: dict[str, Any]
) -> dict[str, Any]:
    """Authenticate a journal override against a completed Worker C handoff result."""
    handoff_id = override["compliance_handoff_id"]
    request_path = _project_relative_file(
        project_root,
        f"tasks/handoffs/requests/{handoff_id}.json",
        "Worker C handoff request",
    )
    result_path = _project_relative_file(
        project_root,
        f"tasks/handoffs/results/{handoff_id}.json",
        "Worker C handoff result",
    )
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FigurePolicyError(f"cannot read Worker C compliance handoff: {exc}") from exc

    if (
        request.get("handoff_id") != handoff_id
        or request.get("target") != "worker_c"
        or result.get("handoff_id") != handoff_id
        or result.get("request_id") != request.get("request_id")
        or result.get("worker") != "worker_c"
        or result.get("execution_lane") != request.get("execution_lane")
        or result.get("status") != "completed"
    ):
        raise FigurePolicyError(
            "journal figure override must reference one completed Worker C compliance handoff"
        )

    report_path = _project_relative_file(
        project_root,
        override["compliance_report_path"],
        "Worker C compliance report",
    )
    expected_relative = report_path.relative_to(project_root).as_posix()
    outputs = result.get("output_files")
    if not isinstance(outputs, list):
        raise FigurePolicyError("Worker C result has no output-file list")
    matched = [
        item for item in outputs
        if isinstance(item, dict)
        and item.get("kind") == "compliance_report"
        and item.get("relative_path") == expected_relative
    ]
    if len(matched) != 1:
        raise FigurePolicyError(
            "compliance report path must match exactly one compliance_report output in the Worker C result"
        )
    output = matched[0]
    actual_hash = _sha256_file(report_path)
    if (
        actual_hash.lower() != override["compliance_report_sha256"].lower()
        or actual_hash.lower() != str(output.get("sha256", "")).lower()
        or report_path.stat().st_size != output.get("size_bytes")
    ):
        raise FigurePolicyError(
            "Worker C compliance report bytes do not match the handoff result and override hash"
        )

    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FigurePolicyError(f"Worker C compliance report is invalid JSON: {exc}") from exc
    _validate(report, "compliance_report.schema.json", "Worker C compliance report")
    if (
        report["journal"] != override["journal"]
        or report["article_type"] != override["article_type"]
        or report["submission_stage"] != override["submission_stage"]
    ):
        raise FigurePolicyError(
            "Worker C compliance report journal/article type/submission stage does not match the override"
        )

    sources = report["sources"]
    source_by_url = {item["url"]: item for item in sources}
    verified_primary_source = source_by_url.get(override["source_url"])
    if verified_primary_source is None:
        raise FigurePolicyError(
            "journal figure override source URL is absent from the Worker C compliance report source register"
        )
    if verified_primary_source["retrieved_at"] != override["retrieved_at"]:
        raise FigurePolicyError(
            "journal figure override retrieval timestamp differs from the Worker C source register"
        )
    for rule_name, rule_value in override["rules"].items():
        matching_checks = [
            check for check in report["checks"]
            if check.get("status") == "pass"
            and check.get("requirement_class") in {"mandatory", "conditional"}
            and (
                check.get("requirement_class") != "conditional"
                or check.get("condition_applies") is True
            )
            and isinstance(check.get("official_source_location"), str)
            and bool(check["official_source_location"].strip())
            and check.get("official_source_url") == override["source_url"]
            and check.get("verified_figure_rules", {}).get(rule_name, object()) == rule_value
        ]
        if not matching_checks:
            raise FigurePolicyError(
                f"Worker C report has no passing official-source check that verifies figure rule {rule_name!r}"
            )
    return {
        "report": report,
        "report_sha256": actual_hash,
        "report_relative_path": expected_relative,
        "handoff_id": handoff_id,
        "request_sha256": _sha256_file(request_path),
        "result_sha256": _sha256_file(result_path),
        "report_size_bytes": report_path.stat().st_size,
    }


def verify_effective_figure_policy_sources(
    project_root: str | Path,
    policy_record: dict[str, Any],
) -> None:
    """Revalidate the current baseline and every external source behind a policy snapshot.

    A valid policy ID is not, by itself, proof that its Worker C source evidence
    still exists. This function rechecks the report, handoff request/result,
    and every exact verified rule at render, delivery and record reconciliation.
    """
    root = Path(project_root).expanduser().resolve()
    _validate(policy_record, "effective_figure_policy.schema.json", "effective figure policy")
    baseline_path = figure_policy_baseline_path()
    baseline_hash = _sha256_file(baseline_path)
    canonical_hashes = policy_record["canonical_input_hashes"]
    if baseline_hash != canonical_hashes["baseline_sha256"]:
        raise FigurePolicyError("canonical figure baseline changed after policy resolution")

    source_register = policy_record.get("source_register")
    if not isinstance(source_register, list):
        raise FigurePolicyError("effective figure policy has no source register")
    defaults = [
        item for item in source_register
        if isinstance(item, dict) and item.get("authority") == "framework_default"
    ]
    if (
        len(defaults) != 1
        or defaults[0].get("source_id") != "smaf_figure_visual_baseline"
        or defaults[0].get("sha256") != baseline_hash
        or defaults[0].get("path") != baseline_path.name
    ):
        raise FigurePolicyError("effective figure policy framework source register is invalid")

    external = [
        item for item in source_register
        if isinstance(item, dict) and item.get("authority") == "verified_external_source"
    ]
    if len(external) > 1 or len(external) + len(defaults) != len(source_register):
        raise FigurePolicyError("effective figure policy contains unknown or duplicate source authorities")
    if bool(external) != (policy_record.get("source_verification_state") == "VERIFIED"):
        raise FigurePolicyError("effective figure policy source verification state is inconsistent")

    override_hash = canonical_hashes.get("journal_override_sha256")
    if not external:
        if override_hash is not None:
            raise FigurePolicyError("effective figure policy declares an unused journal override hash")
        return
    if not isinstance(override_hash, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", override_hash):
        raise FigurePolicyError("effective figure policy journal override hash is invalid")

    source = external[0]
    rules = source.get("verified_rules")
    required = (
        "source_url", "retrieved_at", "article_type", "submission_stage",
        "override_sha256", "compliance_report_sha256", "compliance_report_path",
        "compliance_handoff_id", "handoff_request_sha256", "handoff_result_sha256",
    )
    if any(key not in source for key in required) or not isinstance(rules, dict) or not rules:
        raise FigurePolicyError("effective figure policy external source register is incomplete")
    if source["override_sha256"] != override_hash:
        raise FigurePolicyError("effective figure policy journal override hash does not match its source register")

    reconstructed_override = {
        "compliance_handoff_id": source["compliance_handoff_id"],
        "compliance_report_path": source["compliance_report_path"],
        "compliance_report_sha256": source["compliance_report_sha256"],
        "source_url": source["source_url"],
        "retrieved_at": source["retrieved_at"],
        "journal": source["source_id"],
        "article_type": source["article_type"],
        "submission_stage": source["submission_stage"],
        "rules": rules,
    }
    evidence = _verify_worker_c_compliance_evidence(root, reconstructed_override)
    if (
        evidence["report_sha256"] != source["compliance_report_sha256"]
        or evidence["report_relative_path"] != source["compliance_report_path"]
        or evidence["handoff_id"] != source["compliance_handoff_id"]
        or evidence["request_sha256"] != source["handoff_request_sha256"]
        or evidence["result_sha256"] != source["handoff_result_sha256"]
        or evidence["report_size_bytes"] != source.get("compliance_report_size_bytes")
    ):
        raise FigurePolicyError(
            "Worker C compliance report or handoff bytes changed after effective policy resolution"
        )


def _verify_project_artifacts(project_root: Path, figure_spec: dict[str, Any]) -> None:
    from smaf.project.blueprint import BlueprintManager

    try:
        approved = BlueprintManager(project_root).require_approved()
    except (OSError, ValueError) as exc:
        raise FigurePolicyError(
            f"FigureSpec resolution requires a current author-approved Blueprint ART snapshot: {exc}"
        ) from exc
    snapshot = approved.get("artifact_snapshot", {})
    registered = {item["artifact_id"] for item in snapshot.get("artifacts", [])}
    selected = set(approved["proposal"].get("author_selected_artifact_ids", []))
    declared = set(figure_spec["source_artifact_ids"])
    missing = sorted(declared - registered)
    if missing:
        raise FigurePolicyError(f"FigureSpec references unregistered or invalid ART IDs: {missing}")
    unselected = sorted(declared - selected)
    if unselected:
        raise FigurePolicyError(
            f"FigureSpec references ART IDs not selected by the author for this manuscript: {unselected}"
        )
    for panel in figure_spec["panels"]:
        panel_sources = set(panel["source_artifact_ids"])
        unknown = sorted(panel_sources - declared)
        if unknown:
            raise FigurePolicyError(
                f"panel {panel['panel_id']} references source ART IDs absent from FigureSpec: {unknown}"
            )
        for series in panel.get("series", []):
            if series["source_artifact_id"] not in panel_sources:
                raise FigurePolicyError(
                    f"panel {panel['panel_id']} series {series['series_id']} references an unlisted source ART"
                )
        image = panel.get("image")
        if image and image["source_artifact_id"] not in panel_sources:
            raise FigurePolicyError(
                f"panel {panel['panel_id']} image binding references an unlisted source ART"
            )


class FigurePolicyResolver:
    """Resolve one immutable policy snapshot for one structured FigureSpec."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)

    def resolve(
        self,
        figure_spec_input: dict[str, Any] | str | Path,
        *,
        journal_override_input: dict[str, Any] | str | Path | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        figure_spec, figure_spec_hash = _read_json_input(figure_spec_input, "FigureSpec")
        _validate(figure_spec, "figure_spec.schema.json", "FigureSpec")
        baseline_path = figure_policy_baseline_path()
        baseline_raw = baseline_path.read_bytes()
        baseline = load_figure_baseline()
        baseline_hash = _sha256_bytes(baseline_raw)

        panel_ids = [item["panel_id"] for item in figure_spec["panels"]]
        expected_panel_ids = list("abcdef")[:len(figure_spec["panels"])]
        if panel_ids != expected_panel_ids:
            raise FigurePolicyError(
                "FigureSpec panels must be ordered and labelled consecutively a, b, c, ..."
            )
        declared_sources = set(figure_spec["source_artifact_ids"])
        declared_claims = set(figure_spec["claim_ids"])
        panel_sources = {
            source_id
            for panel in figure_spec["panels"]
            for source_id in panel["source_artifact_ids"]
        }
        panel_claims = {
            claim_id
            for panel in figure_spec["panels"]
            for claim_id in panel["claim_ids"]
        }
        if panel_sources != declared_sources:
            raise FigurePolicyError(
                "FigureSpec source_artifact_ids must exactly match the union of panel source ART IDs"
            )
        if panel_claims != declared_claims:
            raise FigurePolicyError(
                "FigureSpec claim_ids must exactly match the union of panel Claim IDs"
            )
        for panel in figure_spec["panels"]:
            if panel["plot_type"] not in baseline["supported_plot_types"]:
                raise FigurePolicyError(
                    f"plot type {panel['plot_type']!r} is not supported by the canonical renderer registry"
                )
            image_binding = panel.get("image")
            if image_binding is not None:
                calibration = image_binding.get("calibration_status", "unknown")
                if image_binding.get("scale_bar_source"):
                    raise FigurePolicyError(
                        f"panel {panel['panel_id']} declares scale_bar_source, but the current image renderer "
                        "does not generate or verify scale-bar overlays; provide a registered image with an "
                        "author-verified embedded scale bar or omit quantitative scale-bar claims"
                    )
                if calibration == "verified":
                    raise FigurePolicyError(
                        f"panel {panel['panel_id']} declares verified calibration without a renderable scale bar; "
                        "the current image renderer supports source-image preservation only"
                    )
            series_ids = [item["series_id"] for item in panel.get("series", [])]
            if len(series_ids) != len(set(series_ids)):
                raise FigurePolicyError(f"panel {panel['panel_id']} contains duplicate series IDs")
            panel_claim_ids = set(panel["claim_ids"])
            for series in panel.get("series", []):
                if not set(series["claim_ids"]).issubset(panel_claim_ids):
                    raise FigurePolicyError(
                        f"panel {panel['panel_id']} series {series['series_id']} declares claims not bound to the panel"
                    )
                if panel["plot_type"] in {"heatmap", "contour"} and not series.get("value_field"):
                    raise FigurePolicyError(
                        f"panel {panel['panel_id']} {panel['plot_type']} series must declare value_field"
                    )
                if panel["plot_type"] == "errorbar" and not series.get("error_field"):
                    raise FigurePolicyError(
                        f"panel {panel['panel_id']} errorbar series must declare error_field"
                    )
            for axis_name in ("x_axis", "y_axis"):
                axis = panel.get(axis_name)
                if axis is None:
                    continue
                minimum, maximum = axis.get("minimum"), axis.get("maximum")
                if (minimum is None) != (maximum is None):
                    raise FigurePolicyError(
                        f"panel {panel['panel_id']} {axis_name} limits require both minimum and maximum"
                    )
                if minimum is not None and minimum >= maximum:
                    raise FigurePolicyError(
                        f"panel {panel['panel_id']} {axis_name} minimum must be lower than maximum"
                    )
                if axis["scale"] == "log10" and minimum is not None and minimum <= 0:
                    raise FigurePolicyError(
                        f"panel {panel['panel_id']} {axis_name} log10 limits must be positive"
                    )

        has_continuous_panel = any(
            panel["plot_type"] in {"heatmap", "contour"}
            for panel in figure_spec["panels"]
        )
        if figure_spec.get("shared_colourbar", False) and not has_continuous_panel:
            raise FigurePolicyError(
                "FigureSpec requests a shared colourbar but declares no heatmap or contour panel"
            )
        if figure_spec.get("shared_legend", "none") != "none" and not any(
            panel.get("series") for panel in figure_spec["panels"]
        ):
            raise FigurePolicyError(
                "FigureSpec requests a shared legend but contains no series labels"
            )
        _verify_project_artifacts(self.project_root, figure_spec)
        profile = figure_spec["width_profile"]
        width_mm = baseline["width_profiles_mm"].get(profile)
        if width_mm is None:
            raise FigurePolicyError(f"unknown width profile: {profile}")
        layout = baseline["layout_templates"].get(figure_spec["layout_template"])
        if layout is None:
            raise FigurePolicyError(f"unknown layout template: {figure_spec['layout_template']}")
        if len(figure_spec["panels"]) > layout["max_panels"]:
            raise FigurePolicyError(
                f"layout {figure_spec['layout_template']} supports at most {layout['max_panels']} panels; "
                f"FigureSpec declares {len(figure_spec['panels'])}"
            )
        geometry = baseline["layout_geometry"]
        rows, columns = int(layout["rows"]), int(layout["columns"])
        external_legend = float(geometry["external_legend_margin_mm"])
        left_margin = float(geometry["left_margin_mm"]) + (
            external_legend if figure_spec.get("shared_legend") == "left" else 0.0
        )
        right_margin = float(geometry["right_margin_mm"]) + (
            external_legend if figure_spec.get("shared_legend") == "right" else 0.0
        )
        if figure_spec.get("shared_colourbar", False):
            right_margin += float(geometry["shared_colourbar_margin_mm"])
        top_margin = float(geometry["top_margin_mm"]) + (
            external_legend if figure_spec.get("shared_legend") == "top" else 0.0
        )
        bottom_margin = float(geometry["bottom_margin_mm"]) + (
            external_legend if figure_spec.get("shared_legend") == "bottom" else 0.0
        )
        panel_height = float(geometry["panel_height_mm"])
        total_height = (
            top_margin + bottom_margin + rows * panel_height
            + max(0, rows - 1) * float(geometry["vertical_gap_mm"])
        )
        if total_height > float(baseline["max_height_mm"]):
            raise FigurePolicyError(
                f"layout height {total_height:g} mm exceeds the framework height limit"
            )
        panel_width = (
            float(width_mm) - left_margin - right_margin
            - max(0, columns - 1) * float(geometry["horizontal_gap_mm"])
        ) / columns
        if (
            panel_width < float(geometry["minimum_panel_width_mm"])
            or panel_height < float(geometry["minimum_panel_height_mm"])
        ):
            raise FigurePolicyError(
                f"layout produces undersized panels ({panel_width:.2f} × {panel_height:.2f} mm); "
                "choose a wider width profile or fewer columns"
            )

        journal_override: dict[str, Any] | None = None
        journal_hash: str | None = None
        if journal_override_input is not None:
            journal_override, journal_hash = _read_json_input(
                journal_override_input, "journal figure override"
            )
            _validate(
                journal_override,
                "journal_figure_override.schema.json",
                "journal figure override",
            )
            compliance_evidence = _verify_worker_c_compliance_evidence(
                self.project_root, journal_override
            )

        typography = baseline["typography"]
        raster = baseline["raster"]
        palette = list(baseline["palette"]["colours"])
        colormaps = list(baseline["continuous_colormaps"])
        output_formats = list(raster["output_formats"])
        max_height_mm = float(baseline["max_height_mm"])
        font_family = typography["font_family"]
        text_pt = float(typography["text_pt"])
        panel_label_pt = float(typography["panel_label_pt"])
        raster_dpi = max(int(raster["default_dpi"]), int(raster["minimum_dpi"]))
        source_verification_state = "NOT_REQUIRED"
        source_register: list[dict[str, Any]] = [{
            "source_id": baseline["policy_id"],
            "authority": "framework_default",
            "sha256": baseline_hash,
            "path": baseline_path.name,
        }]

        if journal_override is not None:
            rules = journal_override["rules"]
            source_verification_state = "VERIFIED"
            if "max_height_mm" in rules:
                max_height_mm = min(max_height_mm, float(rules["max_height_mm"]))
            if "minimum_raster_dpi" in rules:
                raster_dpi = max(raster_dpi, int(rules["minimum_raster_dpi"]))
            if "font_family" in rules and rules["font_family"].casefold() != font_family.casefold():
                raise FigurePolicyError(
                    "UNSATISFIABLE_CONSTRAINTS: the verified journal font conflicts with the "
                    f"current deterministic renderer baseline ({font_family})"
                )
            if "text_pt" in rules and float(rules["text_pt"]) != text_pt:
                raise FigurePolicyError(
                    "UNSATISFIABLE_CONSTRAINTS: the verified journal text size conflicts with "
                    f"the current deterministic renderer baseline ({text_pt:g} pt)"
                )
            if "panel_label_pt" in rules and float(rules["panel_label_pt"]) != panel_label_pt:
                raise FigurePolicyError(
                    "UNSATISFIABLE_CONSTRAINTS: the verified journal panel-label size conflicts with "
                    f"the current deterministic renderer baseline ({panel_label_pt:g} pt)"
                )
            if "allowed_output_formats" in rules:
                missing_required_formats = [
                    item for item in output_formats if item not in rules["allowed_output_formats"]
                ]
                if missing_required_formats:
                    raise FigurePolicyError(
                        "UNSATISFIABLE_CONSTRAINTS: the current publication exporter requires "
                        f"{output_formats}, but the verified journal format rule excludes "
                        f"{missing_required_formats}; no partial export is permitted"
                    )
            if "allowed_palette_colours" in rules:
                allowed = {item.upper() for item in rules["allowed_palette_colours"]}
                palette = [item for item in palette if item.upper() in allowed]
                if not palette:
                    raise FigurePolicyError(
                        "UNSATISFIABLE_CONSTRAINTS: journal and framework categorical palettes do not intersect"
                    )
            if "allowed_continuous_colormaps" in rules:
                allowed_maps = set(rules["allowed_continuous_colormaps"])
                colormaps = [item for item in colormaps if item in allowed_maps]
                if not colormaps:
                    raise FigurePolicyError(
                        "UNSATISFIABLE_CONSTRAINTS: journal and framework continuous colormaps do not intersect"
                    )
            width_range = rules.get("width_range_mm")
            if width_range:
                if width_range["minimum"] > width_range["maximum"]:
                    raise FigurePolicyError(
                        "UNSATISFIABLE_CONSTRAINTS: journal figure width range is inverted"
                    )
                if not width_range["minimum"] <= width_mm <= width_range["maximum"]:
                    raise FigurePolicyError(
                        f"UNSATISFIABLE_CONSTRAINTS: {profile} width {width_mm:g} mm is outside "
                        f"the verified journal range {width_range['minimum']:g}–{width_range['maximum']:g} mm"
                    )
            source_register.append({
                "source_id": journal_override["journal"],
                "authority": "verified_external_source",
                "source_url": journal_override["source_url"],
                "retrieved_at": journal_override["retrieved_at"],
                "article_type": journal_override["article_type"],
                "submission_stage": journal_override["submission_stage"],
                "override_sha256": journal_hash,
                "verified_rules": dict(rules),
                "compliance_report_sha256": compliance_evidence["report_sha256"],
                "compliance_report_size_bytes": compliance_evidence["report_size_bytes"],
                "compliance_report_path": compliance_evidence["report_relative_path"],
                "compliance_handoff_id": compliance_evidence["handoff_id"],
                "handoff_request_sha256": compliance_evidence["request_sha256"],
                "handoff_result_sha256": compliance_evidence["result_sha256"],
            })

        if total_height > max_height_mm:
            raise FigurePolicyError(
                f"UNSATISFIABLE_CONSTRAINTS: deterministic layout height {total_height:g} mm "
                f"exceeds the applicable maximum {max_height_mm:g} mm"
            )
        semantic_entities = {
            series.get("entity_id") or f"{series['source_artifact_id']}:{series['series_id']}"
            for panel in figure_spec["panels"]
            for series in panel.get("series", [])
        }
        if len(semantic_entities) > len(palette):
            raise FigurePolicyError(
                f"UNSATISFIABLE_CONSTRAINTS: FigureSpec requires {len(semantic_entities)} distinct "
                f"series colours but the effective palette contains only {len(palette)}"
            )

        resolved_values = {
            "width_profile": profile,
            "width_mm": float(width_mm),
            "height_limit_mm": max_height_mm,
            "layout_template": figure_spec["layout_template"],
            "layout_rows": int(layout["rows"]),
            "layout_columns": int(layout["columns"]),
            "layout_geometry": dict(baseline["layout_geometry"]),
            "font_family": font_family,
            "text_pt": text_pt,
            "panel_label_pt": panel_label_pt,
            "text_colour": typography["text_colour"],
            "background_colour": typography["background_colour"],
            "allow_overall_title": bool(typography["allow_overall_title"]),
            "minimum_line_width_pt": float(baseline["line"]["minimum_width_pt"]),
            "plot_defaults": dict(baseline["line"]),
            "categorical_palette": palette,
            "continuous_colormaps": colormaps,
            "raster_dpi": raster_dpi,
            "tiff_colour_mode": raster["tiff_colour_mode"],
            "output_formats": output_formats,
            "supported_plot_types": list(baseline["supported_plot_types"]),
        }
        baseline_values = {
            "height_limit_mm": float(baseline["max_height_mm"]),
            "font_family": typography["font_family"],
            "text_pt": float(typography["text_pt"]),
            "panel_label_pt": float(typography["panel_label_pt"]),
            "categorical_palette": list(baseline["palette"]["colours"]),
            "continuous_colormaps": list(baseline["continuous_colormaps"]),
            "raster_dpi": max(int(raster["default_dpi"]), int(raster["minimum_dpi"])),
            "output_formats": list(raster["output_formats"]),
        }
        override_used = journal_override is not None and any(
            resolved_values[key] != baseline_values[key]
            for key in baseline_values
        )
        canonical_inputs = {
            "baseline_sha256": baseline_hash,
            "figure_spec_sha256": figure_spec_hash,
            "journal_override_sha256": journal_hash,
        }
        record = {
            "schema_version": "1.0",
            "policy_id": "",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "status": "RESOLVED",
            "resolution_outcomes": (
                ["OVERRIDDEN_DEFAULT"] if override_used else ["RESOLVED"]
            ),
            "figure_id": figure_spec["figure_id"],
            "resolved_values": resolved_values,
            "source_verification_state": source_verification_state,
            "canonical_input_hashes": canonical_inputs,
            "source_register": source_register,
        }
        policy_digest = effective_figure_policy_digest(record)
        record["policy_id"] = f"FPOL-{policy_digest[:16]}"
        _validate(record, "effective_figure_policy.schema.json", "effective figure policy")
        if persist:
            target = (
                self.project_root / "plans" / "figure_policies" / "records"
                / f"{record['policy_id']}.json"
            )
            if target.exists():
                try:
                    existing = json.loads(target.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise FigurePolicyError(f"cannot read existing immutable figure policy: {exc}") from exc
                if any(
                    existing.get(key) != record.get(key)
                    for key in (
                        "policy_id", "status", "resolution_outcomes", "figure_id",
                        "resolved_values", "source_verification_state",
                        "canonical_input_hashes", "source_register",
                    )
                ):
                    raise FigurePolicyError(
                        f"immutable figure policy ID already exists with conflicting inputs: {record['policy_id']}"
                    )
                record = existing
            else:
                _write_new_json(target, record)
            record["record_relative_path"] = target.relative_to(self.project_root).as_posix()
        return record


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve an immutable effective SMAF figure policy.")
    sub = parser.add_subparsers(dest="command", required=True)
    resolve = sub.add_parser("resolve", help="Resolve a FigureSpec and optional verified journal override.")
    resolve.add_argument("--project-root", required=True, type=Path)
    resolve.add_argument("--figure-spec", required=True, type=Path)
    resolve.add_argument("--journal-override", type=Path)
    args = parser.parse_args()
    try:
        result = FigurePolicyResolver(args.project_root).resolve(
            args.figure_spec,
            journal_override_input=args.journal_override,
        )
    except (OSError, ValueError, jsonschema.ValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
