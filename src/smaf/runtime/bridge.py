"""Low-overhead filesystem handoff between Antigravity and OpenCode/Workers.

The bridge is a task/result protocol, not a scheduler. The existing Worker
Manager remains responsible for launching and waiting on model workers.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import uuid
from importlib.resources import files as package_files
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from smaf.figures.policy import load_figure_baseline
from smaf.project.blueprint import BlueprintManager, WRITING_TASK_TYPES
from smaf.project.state import ProjectState, _read_json, _write_json_new
from smaf.runtime.workflow import WorkflowError, WorkflowManager

PROTOCOL_VERSION = "1.2"
PREVIOUS_WORKFLOW_PROTOCOL_VERSION = "1.1"
LEGACY_PROTOCOL_VERSION = "1.0"
WORKFLOW_PROTOCOLS = {PREVIOUS_WORKFLOW_PROTOCOL_VERSION, PROTOCOL_VERSION}
TARGETS = {"opencode", "worker_a", "worker_b", "worker_c"}
OUTPUT_KINDS = {
    "data", "analysis", "figure", "table", "blueprint", "manuscript_content", "manuscript_provenance",
    "review_report", "compliance_report", "script", "log", "other",
}
MAX_BRIEF_CHARS = 10_000
RECOMMENDED_BRIEF_CHARS = 2_000
MAX_OBJECTIVE_CHARS = 1_000
MAX_SUMMARY_CHARS = 4_000
MAX_INPUT_FILES = 50
MAX_TOTAL_INPUT_BYTES = 10 * 1024 * 1024 * 1024
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"HND-{stamp}-{uuid.uuid4().hex[:8]}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_file(root: Path, supplied: str | Path) -> Path:
    candidate = Path(supplied).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"file must be inside the project root: {supplied}") from exc
    if candidate.is_symlink() or not resolved.is_file():
        raise ValueError(f"expected a regular, non-symlink project file: {supplied}")
    return resolved


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _parse_output(value: str) -> tuple[str, str]:
    if "=" not in value:
        return "other", value
    kind, path = value.split("=", 1)
    if kind not in OUTPUT_KINDS or not path:
        raise ValueError(f"output must be KIND=PROJECT_RELATIVE_PATH: {value!r}")
    return kind, path


FIGURE_EXTENSIONS = {".pdf", ".svg", ".tif", ".tiff", ".png"}
_FIGURE_POLICY_BASELINE = load_figure_baseline()
FIGURE_WIDTHS_MM = {
    key: float(value) for key, value in _FIGURE_POLICY_BASELINE["width_profiles_mm"].items()
}
FIGURE_MAX_HEIGHT_MM = float(_FIGURE_POLICY_BASELINE["max_height_mm"])
FIGURE_MIN_DPI = int(_FIGURE_POLICY_BASELINE["raster"]["minimum_dpi"])
FIGURE_TEXT_PT = float(_FIGURE_POLICY_BASELINE["typography"]["text_pt"])
FIGURE_PANEL_LABEL_PT = float(_FIGURE_POLICY_BASELINE["typography"]["panel_label_pt"])
FIGURE_TEXT_COLOUR = str(_FIGURE_POLICY_BASELINE["typography"]["text_colour"])
FIGURE_FONT_FAMILY = str(_FIGURE_POLICY_BASELINE["typography"]["font_family"])


def _safe_report_path(root: Path, value: str | Path) -> Path:
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    return _safe_file(root, candidate)


def _is_figure_output(output: dict[str, Any]) -> bool:
    path = Path(output["relative_path"])
    if path.suffix.lower() not in FIGURE_EXTENSIONS:
        return False
    if output.get("kind") == "figure":
        return True
    if any(part.casefold() in {"figure", "figures"} for part in path.parts[:-1]):
        return True
    return bool(re.match(r"^(?:figure|fig)[-_. ]?\d+", path.stem, re.IGNORECASE))


def _validate_figure_qc_outputs(project_root: Path, outputs: list[dict[str, Any]]) -> list[str]:
    """Hard-gate every delivered figure on its real companion QC report.

    This deliberately detects image outputs by kind, folder, and filename so
    changing KIND=figure to KIND=other does not bypass the gate.
    """
    candidates = [item for item in outputs if _is_figure_output(item)]
    if not candidates:
        return []

    output_paths = {item["relative_path"] for item in outputs}
    stems = {Path(item["relative_path"]).with_suffix("").as_posix() for item in candidates}
    verified: list[str] = []
    for stem_text in sorted(stems):
        stem = Path(stem_text)
        qc_relative = stem.with_suffix(".qc.json").as_posix()
        if qc_relative not in output_paths:
            raise PermissionError(
                f"FIGURE_QC_GATE: figure {stem_text} has no companion {qc_relative} in the worker result. "
                "Use smaf.figures.quality.export_figure; direct savefig output is not deliverable."
            )
        qc_path = _safe_file(project_root, qc_relative)
        try:
            report = json.loads(qc_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ValueError(f"FIGURE_QC_GATE: cannot read {qc_relative}: {exc}") from exc

        if report.get("status") != "PASS_WITH_VISUAL_REVIEW":
            raise PermissionError(
                f"FIGURE_QC_GATE: {qc_relative} status must be PASS_WITH_VISUAL_REVIEW."
            )
        font_audit = report.get("pdf_font_audit")
        audited_fonts = font_audit.get("fonts") if isinstance(font_audit, dict) else None
        if (
            not isinstance(font_audit, dict)
            or font_audit.get("status") != "PASS"
            or not isinstance(audited_fonts, list)
            or not audited_fonts
            or any(
                not isinstance(font, dict)
                or font.get("embedded") is not True
                or font.get("is_arial") is not True
                or font.get("is_truetype") is not True
                for font in audited_fonts
            )
        ):
            raise PermissionError(
                f"FIGURE_QC_GATE: {qc_relative} has no confirmed embedded Arial TrueType PDF font audit."
            )
        profile = report.get("profile")
        if profile not in FIGURE_WIDTHS_MM:
            raise ValueError(f"FIGURE_QC_GATE: invalid width profile in {qc_relative}: {profile!r}")
        width = report.get("width_mm")
        height = report.get("height_mm")
        dpi = report.get("raster_dpi")
        if not isinstance(width, (int, float)) or abs(width - FIGURE_WIDTHS_MM[profile]) > 0.5:
            raise ValueError(f"FIGURE_QC_GATE: wrong physical width in {qc_relative}")
        if not isinstance(height, (int, float)) or not 0 < height <= FIGURE_MAX_HEIGHT_MM:
            raise ValueError(f"FIGURE_QC_GATE: figure height exceeds {FIGURE_MAX_HEIGHT_MM:g} mm or is invalid in {qc_relative}")
        if not isinstance(dpi, (int, float)) or dpi < FIGURE_MIN_DPI:
            raise ValueError(f"FIGURE_QC_GATE: raster DPI must be at least {FIGURE_MIN_DPI} in {qc_relative}")
        if (
            report.get("font_family") != FIGURE_FONT_FAMILY
            or report.get("text_pt") != FIGURE_TEXT_PT
            or report.get("panel_label_pt") != FIGURE_PANEL_LABEL_PT
            or str(report.get("text_colour", "")).upper() != FIGURE_TEXT_COLOUR.upper()
        ):
            raise ValueError(f"FIGURE_QC_GATE: typography/colour declaration is invalid in {qc_relative}")

        artifact_ids = report.get("source_artifact_ids")
        source_hashes = report.get("source_hashes")
        if (
            not isinstance(artifact_ids, list) or not artifact_ids
            or not isinstance(source_hashes, list) or len(source_hashes) != len(artifact_ids)
            or any(not isinstance(h, str) or not re.fullmatch(r"[a-f0-9]{64}", h) for h in source_hashes)
        ):
            raise ValueError(f"FIGURE_QC_GATE: source artifact provenance is missing/invalid in {qc_relative}")
        if not isinstance(report.get("figure_spec"), dict) or not report["figure_spec"]:
            raise ValueError(f"FIGURE_QC_GATE: figure_spec is missing in {qc_relative}")

        structured_spec = report["figure_spec"].get("schema_version") == "1.0"
        policy_id = report.get("effective_policy_id")
        if structured_spec and policy_id is None:
            raise PermissionError(
                f"FIGURE_QC_GATE: structured FigureSpec 1.0 output must include its immutable effective policy snapshot in {qc_relative}."
            )
        policy_formats: set[str] | None = None
        if policy_id is not None:
            policy_path_value = report.get("effective_policy_path")
            policy_hash_value = report.get("effective_policy_sha256")
            if (
                not isinstance(policy_id, str)
                or not re.fullmatch(r"FPOL-[a-f0-9]{16}", policy_id)
                or not isinstance(policy_path_value, str)
                or not isinstance(policy_hash_value, str)
                or not re.fullmatch(r"[a-fA-F0-9]{64}", policy_hash_value)
            ):
                raise ValueError(f"FIGURE_QC_GATE: effective policy identity is malformed in {qc_relative}")
            policy_file = _safe_report_path(project_root, policy_path_value)
            policy_relative = policy_file.relative_to(project_root).as_posix()
            required_policy_path = (
                Path("plans") / "figure_policies" / "records" / f"{policy_id}.json"
            ).as_posix()
            policy_output = next(
                (item for item in outputs if item["relative_path"] == policy_relative),
                None,
            )
            if policy_relative != required_policy_path or policy_output is None:
                raise PermissionError(
                    f"FIGURE_QC_GATE: immutable effective policy {required_policy_path} must be included in the worker result."
                )
            if (
                _sha256(policy_file).lower() != policy_hash_value.lower()
                or policy_output.get("sha256", "").lower() != policy_hash_value.lower()
                or policy_file.stat().st_size != policy_output.get("size_bytes")
            ):
                raise ValueError(f"FIGURE_QC_GATE: effective policy bytes do not match {qc_relative}")
            try:
                policy_record = json.loads(policy_file.read_text(encoding="utf-8"))
                from smaf.figures.policy import (
                    _validate,
                    effective_figure_policy_digest,
                    verify_effective_figure_policy_sources,
                )
                _validate(
                    policy_record,
                    "effective_figure_policy.schema.json",
                    "effective figure policy",
                )
                verify_effective_figure_policy_sources(project_root, policy_record)
            except Exception as exc:
                raise ValueError(f"FIGURE_QC_GATE: cannot validate effective policy record: {exc}") from exc
            if (
                policy_record.get("policy_id") != policy_id
                or policy_record.get("figure_id") != report["figure_spec"].get("figure_id")
                or policy_id != f"FPOL-{effective_figure_policy_digest(policy_record)[:16]}"
            ):
                raise ValueError(f"FIGURE_QC_GATE: effective policy record identity/integrity is invalid in {qc_relative}")
            resolved_policy_values = policy_record.get("resolved_values")
            declared_formats = (
                resolved_policy_values.get("output_formats")
                if isinstance(resolved_policy_values, dict)
                else None
            )
            supported_formats = {"pdf", "svg", "tif", "png"}
            if (
                not isinstance(declared_formats, list)
                or any(not isinstance(item, str) for item in declared_formats)
                or len(declared_formats) != len(set(declared_formats))
                or not {"pdf", "tif"}.issubset(declared_formats)
                or not set(declared_formats).issubset(supported_formats)
            ):
                raise ValueError(
                    f"FIGURE_QC_GATE: effective policy has invalid output_formats in {qc_relative}"
                )
            policy_formats = set(declared_formats)
            policy_spec_hash = policy_record.get("canonical_input_hashes", {}).get("figure_spec_sha256")
            spec_path_value = report.get("figure_spec_path")
            spec_hash_value = report.get("figure_spec_sha256")
            if (
                not isinstance(policy_spec_hash, str)
                or not isinstance(spec_path_value, str)
                or not isinstance(spec_hash_value, str)
                or not re.fullmatch(r"[a-fA-F0-9]{64}", spec_hash_value)
                or policy_spec_hash.lower() != spec_hash_value.lower()
            ):
                raise ValueError(f"FIGURE_QC_GATE: effective policy does not bind the declared FigureSpec in {qc_relative}")
            spec_path = _safe_report_path(project_root, spec_path_value)
            spec_relative = spec_path.relative_to(project_root).as_posix()
            spec_output = next(
                (item for item in outputs if item["relative_path"] == spec_relative),
                None,
            )
            if (
                spec_output is None
                or spec_path.stat().st_size != spec_output.get("size_bytes")
                or _sha256(spec_path).lower() != spec_hash_value.lower()
                or spec_output.get("sha256", "").lower() != spec_hash_value.lower()
            ):
                raise PermissionError(
                    f"FIGURE_QC_GATE: immutable FigureSpec source {spec_relative} must be included and hash-bound in the worker result."
                )
            try:
                spec_payload = json.loads(spec_path.read_text(encoding="utf-8"))
                from smaf.figures.policy import _validate
                _validate(spec_payload, "figure_spec.schema.json", "FigureSpec")
            except Exception as exc:
                raise ValueError(f"FIGURE_QC_GATE: FigureSpec source is invalid: {exc}") from exc
            if spec_payload != report["figure_spec"]:
                raise ValueError(f"FIGURE_QC_GATE: FigureSpec object differs from its source file in {qc_relative}")
            if spec_payload.get("schema_version") == "1.0":
                if artifact_ids != spec_payload.get("source_artifact_ids"):
                    raise ValueError(
                        f"FIGURE_QC_GATE: QC source ART IDs/order differ from the FigureSpec in {qc_relative}"
                    )
                try:
                    from smaf.figures.renderer import _verified_artifacts
                    verified_sources, _ = _verified_artifacts(project_root, spec_payload)
                except Exception as exc:
                    raise ValueError(
                        f"FIGURE_QC_GATE: approved Blueprint source ART verification failed: {exc}"
                    ) from exc
                expected_source_hashes = [
                    str(verified_sources[artifact_id].get("sha256", "")).lower()
                    for artifact_id in artifact_ids
                ]
                if [value.lower() for value in source_hashes] != expected_source_hashes:
                    raise ValueError(
                        f"FIGURE_QC_GATE: source ART hashes do not match the current approved registry and source bytes in {qc_relative}"
                    )

            semantic_assignments = report.get("semantic_assignments")
            if not isinstance(semantic_assignments, list):
                raise ValueError(f"FIGURE_QC_GATE: semantic assignment record list is missing in {qc_relative}")
            expected_entities = {
                series.get("entity_id") or f"{series['source_artifact_id']}:{series['series_id']}"
                for panel in spec_payload["panels"]
                for series in panel.get("series", [])
            }
            seen_entities: set[str] = set()
            expected_palette_hash = hashlib.sha256(
                json.dumps(
                    policy_record["resolved_values"]["categorical_palette"],
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            for assignment in semantic_assignments:
                if not isinstance(assignment, dict):
                    raise ValueError(f"FIGURE_QC_GATE: malformed semantic assignment entry in {qc_relative}")
                entity_id = assignment.get("entity_id")
                relative_value = assignment.get("relative_path")
                if (
                    not isinstance(entity_id, str)
                    or entity_id in seen_entities
                    or not isinstance(relative_value, str)
                    or not re.fullmatch(
                        r"plans/figure_semantics/entities/[a-f0-9]{64}\.json",
                        relative_value,
                    )
                    or Path(relative_value).stem != hashlib.sha256(entity_id.encode("utf-8")).hexdigest()
                ):
                    raise ValueError(f"FIGURE_QC_GATE: invalid semantic assignment identity/path in {qc_relative}")
                assignment_path = _safe_report_path(project_root, relative_value)
                assignment_output = next(
                    (item for item in outputs if item["relative_path"] == relative_value),
                    None,
                )
                if (
                    assignment_output is None
                    or assignment_path.stat().st_size != assignment.get("size_bytes")
                    or assignment_output.get("size_bytes") != assignment.get("size_bytes")
                    or _sha256(assignment_path).lower() != str(assignment.get("sha256", "")).lower()
                    or assignment_output.get("sha256", "").lower() != str(assignment.get("sha256", "")).lower()
                ):
                    raise PermissionError(
                        f"FIGURE_QC_GATE: semantic assignment {relative_value} must be included and hash-bound in the worker result."
                    )
                try:
                    assignment_record = json.loads(assignment_path.read_text(encoding="utf-8"))
                    from smaf.figures.semantics import _validate_assignment
                    _validate_assignment(assignment_record)
                except Exception as exc:
                    raise ValueError(f"FIGURE_QC_GATE: semantic assignment is invalid: {exc}") from exc
                if (
                    assignment_record.get("entity_id") != entity_id
                    or assignment_record.get("colour_hex") != assignment.get("colour_hex")
                    or assignment_record.get("colour_hex") not in policy_record["resolved_values"]["categorical_palette"]
                    or assignment_record.get("palette_sha256") != expected_palette_hash
                    or assignment.get("palette_sha256") != expected_palette_hash
                ):
                    raise ValueError(f"FIGURE_QC_GATE: semantic assignment record does not match QC metadata: {entity_id}")
                seen_entities.add(entity_id)
            if seen_entities != expected_entities:
                raise ValueError(f"FIGURE_QC_GATE: semantic assignments do not cover every and only FigureSpec series entity in {qc_relative}")

        source_script_value = report.get("source_script")
        if not isinstance(source_script_value, str) or not source_script_value.strip():
            raise ValueError(f"FIGURE_QC_GATE: source_script is missing in {qc_relative}")
        source_script = _safe_report_path(project_root, source_script_value)
        source_script_relative = source_script.relative_to(project_root).as_posix()
        source_script_output = next(
            (item for item in outputs if item["relative_path"] == source_script_relative),
            None,
        )
        if source_script_output is None:
            raise PermissionError(
                f"FIGURE_QC_GATE: plotting script {source_script_relative} must be included in the worker result."
            )
        if (
            report.get("source_script_sha256") != source_script_output.get("sha256")
            or source_script.stat().st_size != source_script_output.get("size_bytes")
        ):
            raise ValueError(
                f"FIGURE_QC_GATE: plotting script bytes do not match the QC report: {source_script_relative}"
            )
        if _sha256(source_script) != report.get("source_script_sha256"):
            raise ValueError(
                f"FIGURE_QC_GATE: plotting script changed after QC: {source_script_relative}"
            )
        if source_script_relative not in output_paths:
            raise PermissionError(
                f"FIGURE_QC_GATE: plotting script {source_script_relative} must be included in the worker result."
            )
        if source_script.suffix.lower() != ".py":
            raise ValueError("FIGURE_QC_GATE: Matplotlib figure source_script must be a Python .py file.")
        try:
            plotting_source = source_script.read_text(encoding="utf-8")
            plotting_tree = ast.parse(plotting_source, filename=source_script_relative)
        except UnicodeDecodeError as exc:
            raise ValueError(f"FIGURE_QC_GATE: plotting script must be UTF-8 text: {source_script_relative}") from exc
        except SyntaxError as exc:
            raise ValueError(f"FIGURE_QC_GATE: plotting script has a Python syntax error: {source_script_relative}") from exc

        calls = [node for node in ast.walk(plotting_tree) if isinstance(node, ast.Call)]

        def called_name(node: ast.Call) -> str | None:
            if isinstance(node.func, ast.Name):
                return node.func.id
            if isinstance(node.func, ast.Attribute):
                return node.func.attr
            return None

        style_calls = []
        for node in calls:
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "use"
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "style"
            ):
                source_segment = ast.get_source_segment(plotting_source, node) or ""
                if "smaf_publication.mplstyle" in source_segment:
                    style_calls.append(node)
        if not style_calls:
            raise PermissionError(
                f"FIGURE_QC_GATE: plotting script {source_script_relative} must load "
                "styles/smaf_publication.mplstyle through Matplotlib's style API."
            )
        style_call = min(style_calls, key=lambda node: node.lineno)

        figure_calls = [
            node for node in calls
            if called_name(node) in {"figure", "subplots"}
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id in {"plt", "pyplot"}
        ]
        if figure_calls and style_call.lineno > min(node.lineno for node in figure_calls):
            raise PermissionError(
                "FIGURE_QC_GATE: the shared publication style must be loaded before creating plot artists."
            )
        exporter_imported = any(
            isinstance(node, ast.ImportFrom)
            and node.module == "smaf.figures.quality"
            and any(alias.name == "export_figure" for alias in node.names)
            for node in ast.walk(plotting_tree)
        )
        if not exporter_imported or not any(called_name(node) == "export_figure" for node in calls):
            raise PermissionError(
                f"FIGURE_QC_GATE: plotting script {source_script_relative} must import "
                "export_figure from smaf.figures.quality and call it."
            )
        if any(called_name(node) == "savefig" for node in calls):
            raise PermissionError(
                "FIGURE_QC_GATE: raw Matplotlib savefig() calls are prohibited in deliverable plotting scripts."
            )

        files = report.get("files")
        hashes = report.get("output_hashes")
        if not isinstance(files, dict):
            raise ValueError(f"FIGURE_QC_GATE: files map is missing in {qc_relative}")
        if not isinstance(hashes, dict):
            raise ValueError(f"FIGURE_QC_GATE: output_hashes map is missing in {qc_relative}")
        expected_formats = policy_formats if policy_formats is not None else {"pdf", "svg", "tif", "png"}
        if set(files) != expected_formats or set(hashes) != expected_formats:
            raise ValueError(
                f"FIGURE_QC_GATE: delivered formats and QC hashes must exactly match the effective policy "
                f"({sorted(expected_formats)}); found files={sorted(files)}, hashes={sorted(hashes)}"
            )
        excluded_formats = {"pdf", "svg", "tif", "png"} - expected_formats
        stale_deliverables = [
            stem.with_suffix(f".{extension}").as_posix()
            for extension in sorted(excluded_formats)
            if (
                stem.with_suffix(f".{extension}").as_posix() in output_paths
                or (project_root / stem.with_suffix(f".{extension}")).exists()
                or (project_root / stem.with_suffix(f".{extension}")).is_symlink()
            )
        ]
        if stale_deliverables:
            raise PermissionError(
                f"FIGURE_QC_GATE: output bundle contains formats excluded by the effective policy: {stale_deliverables}"
            )
        for extension in sorted(expected_formats):
            expected = stem.with_suffix(f".{extension}").as_posix()
            if expected not in output_paths:
                raise PermissionError(
                    f"FIGURE_QC_GATE: missing required {extension.upper()} output {expected}."
                )
            reported = files.get(extension)
            if not isinstance(reported, str):
                raise ValueError(f"FIGURE_QC_GATE: {extension} path missing in {qc_relative}")
            reported_path = _safe_report_path(project_root, reported)
            if reported_path.relative_to(project_root).as_posix() != expected:
                raise ValueError(
                    f"FIGURE_QC_GATE: {extension} path in {qc_relative} does not match {expected}."
                )
            if not reported_path.is_file() or reported_path.stat().st_size == 0:
                raise ValueError(f"FIGURE_QC_GATE: missing/empty {extension} output: {expected}")
            declared_hash = hashes.get(extension)
            delivered = next(
                (item for item in outputs if item["relative_path"] == expected),
                None,
            )
            if (
                not isinstance(declared_hash, dict)
                or not isinstance(declared_hash.get("sha256"), str)
                or not re.fullmatch(r"[a-fA-F0-9]{64}", declared_hash["sha256"])
                or not isinstance(declared_hash.get("size_bytes"), int)
                or delivered is None
                or delivered.get("sha256", "").lower() != declared_hash["sha256"].lower()
                or delivered.get("size_bytes") != declared_hash["size_bytes"]
                or reported_path.stat().st_size != declared_hash["size_bytes"]
                or _sha256(reported_path).lower() != declared_hash["sha256"].lower()
            ):
                raise ValueError(
                    f"FIGURE_QC_GATE: {extension.upper()} bytes do not match the QC report: {expected}"
                )

        tif_path = _safe_file(project_root, stem.with_suffix(".tif"))
        try:
            from PIL import Image
            with Image.open(tif_path) as image:
                actual_dpi = image.info.get("dpi", (0, 0))
                expected_px = (round(width / 25.4 * dpi), round(height / 25.4 * dpi))
                if image.mode not in {"RGB", "RGBA"}:
                    raise ValueError(f"FIGURE_QC_GATE: TIFF must be RGB/RGBA, found {image.mode}")
                if not actual_dpi or min(actual_dpi) < dpi * 0.98:
                    raise ValueError(f"FIGURE_QC_GATE: TIFF DPI metadata is below {dpi}")
                if abs(image.width - expected_px[0]) > 2 or abs(image.height - expected_px[1]) > 2:
                    raise ValueError(
                        f"FIGURE_QC_GATE: TIFF pixel dimensions {image.size} differ from expected {expected_px}"
                    )
        except ImportError as exc:
            raise RuntimeError(
                'FIGURE_QC_GATE: Pillow is required; install SMAF with the "plotting" extra.'
            ) from exc
        except OSError as exc:
            raise ValueError(f"FIGURE_QC_GATE: TIFF cannot be read: {exc}") from exc

        verified.append(qc_relative)
    return verified




def _compose_structured_manuscript_outputs(
    project_root: Path, outputs: list[dict[str, Any]], target: str,
    content_contract: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> list[dict[str, Any]]:
    """Turn Worker A's structured content JSON into a template-based DOCX."""
    if target != "worker_a":
        return outputs
    contract = content_contract or {}
    document_class = contract.get("document_class")
    text_document_classes = {"full_manuscript", "manuscript_fragment", "academic_section"}
    packages = [
        item for item in outputs
        if item["kind"] == "manuscript_content"
        and Path(item["relative_path"]).name.endswith(".manuscript.json")
    ]
    if document_class in text_document_classes and any(
        item["kind"] == "manuscript_content"
        or Path(item["relative_path"]).suffix.lower() == ".docx"
        for item in outputs
    ):
        journal_profile = contract.get("journal_profile")
        if journal_profile not in (None, "", "GENERAL_BASELINE"):
            raise PermissionError(
                f"JOURNAL_DOCX_PROFILE_GATE: structured Composer v1 only supports "
                f"GENERAL_BASELINE; received {journal_profile!r}."
            )
    if document_class in text_document_classes:
        direct_docx = [
            item["relative_path"] for item in outputs
            if Path(item["relative_path"]).suffix.lower() == ".docx"
        ]
        if direct_docx:
            raise PermissionError(
                "MANUSCRIPT_COMPOSER_GATE: Worker A must return structured content JSON; "
                "the final DOCX is generated by SMAF, not authored by the model."
            )
        non_package_manuscript = [
            item["relative_path"] for item in outputs
            if item["kind"] == "manuscript_content"
            and not Path(item["relative_path"]).name.endswith(".manuscript.json")
        ]
        if non_package_manuscript:
            raise PermissionError(
                "MANUSCRIPT_COMPOSER_GATE: text manuscript outputs must be *.manuscript.json packages."
            )
    if not packages:
        return outputs
    journal_profile = contract.get("journal_profile")
    if journal_profile not in (None, "", "GENERAL_BASELINE"):
        raise PermissionError(
            f"JOURNAL_DOCX_PROFILE_GATE: structured Composer v1 only supports "
            f"GENERAL_BASELINE; received {journal_profile!r}."
        )
    from smaf.manuscript.composer import TEMPLATE_ID, compose_manuscript, create_structured_template
    if not isinstance(request_id, str) or not request_id:
        raise PermissionError("MANUSCRIPT_PROVENANCE_GATE: writing handoff has no Change Request ID.")
    from smaf.manuscript.integration import register_manuscript_package
    template = (project_root / "templates/manuscript_templates/general_original_research_v1.docx").resolve()
    template.relative_to(project_root.resolve())
    if not template.is_file():
        template.parent.mkdir(parents=True, exist_ok=True)
        bundled = package_files("smaf.manuscript").joinpath("templates/general_original_research_v1.docx")
        if bundled.is_file():
            with bundled.open("rb") as source, template.open("wb") as destination:
                shutil.copyfileobj(source, destination)
            registry_source = package_files("smaf.manuscript").joinpath("templates/general_original_research_v1.json")
            registry_target = template.with_suffix(".json")
            if registry_source.is_file() and not registry_target.exists():
                with registry_source.open("r", encoding="utf-8") as source:
                    registry_target.write_text(source.read(), encoding="utf-8")
        else:
            create_structured_template(template)
    result = list(outputs)
    known = {item["relative_path"] for item in result}
    for item in packages:
        package_path = _safe_file(project_root, item["relative_path"])
        package_name = Path(item["relative_path"]).name
        provenance_relative = str(
            Path(item["relative_path"]).with_name(
                package_name.removesuffix(".manuscript.json") + ".provenance.json"
            )
        ).replace("\\", "/")
        provenance_items = [
            output for output in outputs
            if output["relative_path"] == provenance_relative
            and output["kind"] == "manuscript_provenance"
        ]
        if len(provenance_items) != 1:
            raise PermissionError(
                "MANUSCRIPT_PROVENANCE_GATE: every *.manuscript.json must have exactly one "
                f"companion *.provenance.json output of kind manuscript_provenance: {provenance_relative}"
            )
        package = json.loads(package_path.read_text(encoding="utf-8"))
        document = package.get("document", {})
        if document.get("template_id") != TEMPLATE_ID:
            raise ValueError("MANUSCRIPT_COMPOSER_GATE: content package template_id is not registered.")
        if document.get("document_class") != contract.get("document_class"):
            raise ValueError("MANUSCRIPT_COMPOSER_GATE: package document_class differs from its Change Request.")
        if document.get("article_type", "unknown") != contract.get("article_type", "unknown"):
            raise ValueError("MANUSCRIPT_COMPOSER_GATE: package article_type differs from its Change Request.")
        package_slots = [entry.get("slot") for entry in document.get("components", [])]
        if set(package_slots) != set(contract.get("requested_components", [])):
            raise ValueError(
                "MANUSCRIPT_COMPOSER_GATE: package slots must exactly match the Change Request's "
                "requested_components."
            )
        relative_output = str(Path(item["relative_path"]).with_suffix(".docx")).replace("\\", "/")
        if relative_output in known:
            raise FileExistsError(f"MANUSCRIPT_COMPOSER_GATE: output already exists in handoff: {relative_output}")
        output_path = (project_root / relative_output).resolve()
        output_path.relative_to(project_root.resolve())
        if output_path.exists():
            raise FileExistsError(f"MANUSCRIPT_COMPOSER_GATE: refusing to overwrite {relative_output}")
        compose_manuscript(package_path, template, output_path)
        from smaf.manuscript.formatting import audit_document, audit_manuscript_content
        from smaf.manuscript.composer import audit_docx_template_conformance

        content_report = audit_manuscript_content(
            output_path, document["document_class"],
            contract.get("requested_components", []), document.get("article_type", "unknown"),
        )
        formatting_report = audit_document(
            output_path, document["document_class"], contract.get("requested_components", [])
        )
        template_report = audit_docx_template_conformance(output_path, template)
        if (
            content_report.get("status") != "PASS"
            or formatting_report.get("status") != "PASS_WITH_VISUAL_REVIEW"
            or template_report.get("status") != "PASS"
        ):
            output_path.unlink(missing_ok=True)
            details = (
                content_report.get("errors", [])
                + [item.get("detail", "") for item in formatting_report.get("checks", []) if item.get("status") == "FAIL"]
                + template_report.get("errors", [])
            )
            raise PermissionError(
                "MANUSCRIPT_COMPOSER_GATE: DOCX failed deterministic QC before provenance registration: "
                + "; ".join(item for item in details if item)
            )
        register_manuscript_package(
            project_root,
            change_request_id=request_id,
            content_relative_path=item["relative_path"],
            provenance_relative_path=provenance_relative,
            docx_relative_path=relative_output,
        )
        result.append({
            "kind": "manuscript_content",
            "relative_path": relative_output,
            "file_name": output_path.name,
            "size_bytes": output_path.stat().st_size,
            "sha256": _sha256(output_path),
        })
        known.add(relative_output)
    return result


def _validate_manuscript_content_outputs(
    project_root: Path, outputs: list[dict[str, Any]], target: str,
    content_contract: dict[str, Any] | None = None,
) -> list[str]:
    """Reject internal production material in every Worker A DOCX manuscript deliverable."""
    candidates = [
        item for item in outputs
        if Path(item["relative_path"]).suffix.lower() == ".docx"
        and (item["kind"] == "manuscript_content" or target == "worker_a")
    ]
    if not candidates:
        return []
    try:
        from smaf.manuscript.formatting import audit_document, audit_manuscript_content
        from smaf.manuscript.composer import audit_docx_template_conformance
    except ImportError as exc:
        raise RuntimeError(
            'MANUSCRIPT_CONTENT_GATE: install SMAF with the "manuscript" extra to validate DOCX outputs.'
        ) from exc

    verified: list[str] = []
    for item in candidates:
        path = _safe_file(project_root, item["relative_path"])
        contract = content_contract or {}
        document_class = contract.get("document_class", "manuscript_fragment")
        requested_components = contract.get("requested_components", [])
        if not requested_components:
            raise PermissionError(
                "MANUSCRIPT_CONTENT_GATE: every Worker A DOCX needs an explicit non-empty "
                "requested_components list in its Change Request."
            )
        content_report = audit_manuscript_content(
            path, document_class, requested_components,
            contract.get("article_type", "unknown"),
        )
        if content_report.get("status") != "PASS":
            details = "; ".join(content_report.get("errors", []))
            raise PermissionError(
                f"MANUSCRIPT_CONTENT_GATE: {item['relative_path']} contains non-manuscript "
                f"or internal production material: {details}"
            )
        journal_profile = contract.get("journal_profile")
        if journal_profile not in (None, "", "GENERAL_BASELINE"):
            raise PermissionError(
                f"JOURNAL_DOCX_PROFILE_GATE: no deterministic DOCX normaliser/auditor is registered "
                f"for journal profile {journal_profile!r}. Do not apply GENERAL_BASELINE typography "
                "to an exact journal template; register and test its profile-specific rules first."
            )
        if document_class in {"full_manuscript", "manuscript_fragment", "academic_section"}:
            template_path = (
                project_root / "templates/manuscript_templates/general_original_research_v1.docx"
            ).resolve()
            try:
                template_path.relative_to(project_root.resolve())
            except ValueError as exc:
                raise ValueError("MANUSCRIPT_TEMPLATE_GATE: project template path escaped project root.") from exc
            if not template_path.is_file():
                raise FileNotFoundError(
                    "MANUSCRIPT_TEMPLATE_GATE: project Word template is missing; structured composition "
                    "must create or register it before DOCX validation."
                )
            template_report = audit_docx_template_conformance(path, template_path)
            if template_report.get("status") != "PASS":
                raise PermissionError(
                    f"DOCX_TEMPLATE_GATE: {item['relative_path']} differs from its registered Word template: "
                    + "; ".join(template_report.get("errors", [])[:12])
                )
        else:
            # Figure/table-only documents remain on the legacy typed-deliverable path.
            from smaf.manuscript.formatting import audit_docx_typography
            typography_report = audit_docx_typography(path)
            if typography_report.get("status") != "PASS":
                details = "; ".join(typography_report.get("errors", [])[:12])
                raise PermissionError(
                    f"DOCX_TYPOGRAPHY_GATE: {item['relative_path']} failed the existing figure/table baseline: {details}"
                )
        formatting_report = audit_document(path, document_class, requested_components)
        if formatting_report.get("status") != "PASS_WITH_VISUAL_REVIEW":
            details = "; ".join(
                f"{check['check']}: {check['detail']}"
                for check in formatting_report.get("checks", [])
                if check.get("status") == "FAIL"
            )
            raise PermissionError(
                f"DOCX_FORMAT_GATE: {item['relative_path']} failed its document-class layout QC: {details}"
            )
        verified.append(item["relative_path"])
    return verified


class SMAFBridge:
    """Create immutable task contracts and verify immutable worker results."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.state = ProjectState(self.project_root)
        self.requests_root = self.project_root / "tasks" / "handoffs" / "requests"
        self.results_root = self.project_root / "tasks" / "handoffs" / "results"

    def _handoff_path(self, handoff_id: str) -> Path:
        if not isinstance(handoff_id, str) or not handoff_id.startswith("HND-") or not SAFE_ID.fullmatch(handoff_id):
            raise ValueError(f"invalid handoff identifier: {handoff_id!r}")
        return self.requests_root / f"{handoff_id}.json"

    def _load_handoff(self, handoff_id: str) -> dict[str, Any]:
        path = self._handoff_path(handoff_id)
        if not path.is_file():
            raise FileNotFoundError(f"unknown handoff: {handoff_id}")
        return _read_json(path)

    def prepare(
        self,
        *,
        request_id: str,
        target: str,
        objective: str,
        execution_lane: str | None = None,
        brief: str | None = None,
        brief_file: str | Path | None = None,
        input_files: Iterable[str | Path] = (),
        artifact_ids: Iterable[str] = (),
        dependency_node_ids: Iterable[str] = (),
        expected_outputs: Iterable[str] = (),
        acceptance_criteria: Iterable[str] = (),
        constraints: Iterable[str] = (),
        handoff_id: str | None = None,
    ) -> dict[str, Any]:
        if target not in TARGETS:
            raise ValueError(f"unsupported target: {target}")
        if execution_lane is None:
            execution_lane = "deterministic_local" if target == "opencode" else "model_worker"
        allowed_lanes = {"deterministic_local", "direct_agent"} if target == "opencode" else {"model_worker"}
        if execution_lane not in allowed_lanes:
            raise ValueError(f"execution lane {execution_lane!r} is not valid for target {target!r}")
        if not objective or not objective.strip():
            raise ValueError("objective must not be empty")
        if len(objective) > MAX_OBJECTIVE_CHARS:
            raise ValueError(f"objective exceeds {MAX_OBJECTIVE_CHARS} characters; move details to the brief or referenced files")
        if brief is not None and brief_file is not None:
            raise ValueError("provide brief or brief_file, not both")
        if brief_file is not None:
            brief_path = _safe_file(self.project_root, brief_file)
            with brief_path.open("r", encoding="utf-8") as stream:
                brief = stream.read(MAX_BRIEF_CHARS + 1)
        if brief is None:
            # The original wording remains available in the Change Request record.
            # Do not duplicate the full user prompt into every worker handoff.
            brief = ""
        if len(brief) > MAX_BRIEF_CHARS:
            raise ValueError(
                f"brief has {len(brief)} characters; limit is {MAX_BRIEF_CHARS}. "
                "Pass concise task context and reference source files instead."
            )

        request = self.state.get_change_request(request_id)
        if request["status"] not in {"pending", "in_progress"}:
            raise ValueError(
                f"cannot dispatch a {request['status']} Change Request; create a new request for follow-up"
            )

        approved_blueprint = None
        if target == "worker_a" and request["task_type"] in WRITING_TASK_TYPES:
            if not request.get("manuscript_output_contract"):
                raise ValueError(
                    "Worker A manuscript writing is blocked: declare manuscript_output_contract "
                    "with document_class and requested_components in the Change Request first."
                )
            approved_blueprint = BlueprintManager(self.project_root).require_approved()

        workflow_manager = WorkflowManager(self.project_root)
        workflow_state = workflow_manager.start(request_id)
        current_stage = workflow_state.get("current_stage")
        if (
            current_stage
            and current_stage.get("actor") == "runtime_bridge"
            and current_stage.get("gate") in {
                "latest_blueprint_is_approved_and_pinned",
                "latest_blueprint_is_approved_and_pinned_for_figure_update",
            }
        ):
            approved_blueprint = BlueprintManager(self.project_root).require_approved()
            workflow_manager.complete_internal_stage(
                request_id,
                stage_id=current_stage["id"],
                actor="runtime_bridge",
                gate=current_stage["gate"],
                evidence={
                    "blueprint_id": approved_blueprint["blueprint_id"],
                    "blueprint_version": approved_blueprint["blueprint_version"],
                    "approval_verified": True,
                },
            )
        workflow_context = workflow_manager.authorize_handoff(
            request_id, target=target, execution_lane=execution_lane
        )
        workflow_context["gate_evaluator_registry_version"] = workflow_state.get(
            "gate_evaluator_registry_version"
        )
        workflow_context["gate_evaluator_registry_sha256"] = workflow_state.get(
            "gate_evaluator_registry_sha256"
        )
        packet_protocol_version = (
            PROTOCOL_VERSION
            if workflow_state.get("gate_evaluator_registry_sha256")
            else PREVIOUS_WORKFLOW_PROTOCOL_VERSION
        )

        refs: list[dict[str, Any]] = []
        seen: set[str] = set()
        total_bytes = 0
        for supplied in input_files:
            path = _safe_file(self.project_root, supplied)
            relative = _relative(self.project_root, path)
            if relative in seen:
                continue
            if len(refs) >= MAX_INPUT_FILES:
                raise ValueError(f"more than {MAX_INPUT_FILES} distinct input files; split the operation into bounded batches")
            size = path.stat().st_size
            if total_bytes + size > MAX_TOTAL_INPUT_BYTES:
                raise ValueError(
                    f"input files would exceed {MAX_TOTAL_INPUT_BYTES} referenced bytes; "
                    "split the operation into bounded batches"
                )
            seen.add(relative)
            total_bytes += size
            refs.append({
                "relative_path": relative,
                "file_name": path.name,
                "size_bytes": size,
                "sha256": _sha256(path),
            })
        if len(refs) > MAX_INPUT_FILES:
            raise ValueError(f"{len(refs)} input files exceeds the per-handoff limit ({MAX_INPUT_FILES})")
        if total_bytes > MAX_TOTAL_INPUT_BYTES:
            raise ValueError(
                f"input files total {total_bytes} bytes; limit is {MAX_TOTAL_INPUT_BYTES}. "
                "Split the operation into bounded batches."
            )

        handoff_id = handoff_id or _new_id()
        handoff_path = self._handoff_path(handoff_id)
        if handoff_path.exists():
            raise FileExistsError(f"handoff already exists: {handoff_id}")

        if target == "opencode":
            scheduler_owner = "none" if execution_lane == "deterministic_local" else "direct_opencode"
        else:
            scheduler_owner = "existing_worker_manager"
        packet: dict[str, Any] = {
            "protocol_version": packet_protocol_version,
            "handoff_id": handoff_id,
            "created_at": _now(),
            "request_id": request_id,
            "change_request_record_path": f"tasks/change_requests/records/{request_id}.json",
            "workflow": workflow_context,
            "target": target,
            "execution_lane": execution_lane,
            "objective": objective.strip(),
            "brief": brief,
            "scope": request["scope"],
            "artifact_ids": sorted(set(artifact_ids) | set(request["scope"].get("artifact_ids", []))),
            "dependency_node_ids": sorted(set(dependency_node_ids)),
            "input_files": refs,
            "expected_outputs": list(expected_outputs) or list(request.get("expected_outputs", [])),
            "acceptance_criteria": list(acceptance_criteria),
            "constraints": list(constraints) or list(request.get("constraints", [])),
            "manuscript_blueprint": (
                {
                    "blueprint_id": approved_blueprint["blueprint_id"],
                    "blueprint_version": approved_blueprint["blueprint_version"],
                    "record_path": (
                        f"plans/blueprints/records/{approved_blueprint['blueprint_id']}.json"
                    ),
                }
                if approved_blueprint else None
            ),
            "communication_policy": {
                "transport": "project_filesystem",
                "include_chat_history": False,
                "inline_file_contents": False,
                "file_transfer": "path_size_sha256_reference_only",
                "max_brief_chars": MAX_BRIEF_CHARS,
                "recommended_brief_chars": RECOMMENDED_BRIEF_CHARS,
                "max_input_files": MAX_INPUT_FILES,
                "max_total_input_bytes": MAX_TOTAL_INPUT_BYTES,
                "result_summary_max_chars": MAX_SUMMARY_CHARS,
                "batch_related_operations": True,
                "status_polling": False,
                "acknowledgement_round_trips": 0,
            },
            "manuscript_content_contract": (
                {
                    "rules_document": "docs/manuscript_content_contract.md",
                    "schema": "schemas/manuscript_output_contract.schema.json",
                    "document_class": request.get("manuscript_output_contract", {}).get(
                        "document_class", "manuscript_fragment"
                    ),
                    "article_type": request.get("manuscript_output_contract", {}).get(
                        "article_type", "unknown"
                    ),
                    "requested_components": list(
                        request.get("manuscript_output_contract", {}).get("requested_components", [])
                    ),
                    "explicit_exclusions": list(
                        request.get("manuscript_output_contract", {}).get("explicit_exclusions", [])
                    ),
                    "journal_profile": request.get("manuscript_output_contract", {}).get(
                        "journal_profile"
                    ),
                    "policy": "requested_academic_paper_components_only",
                    "no_unrequested_components": True,
                    "no_internal_production_or_audit_material": True,
                    "task_type": request["task_type"],
                    "requested_manuscript_locations": list(
                        request["scope"].get("manuscript_locations", [])
                    ),
                    "requested_figure_table_ids": list(
                        request["scope"].get("figure_table_ids", [])
                    ),
                }
                if target == "worker_a" else None
            ),
            "quality_gates": {
                "figure_export": "smaf.figures.quality.export_figure",
                "figure_qc_report_required": True,
                "figure_qc_status": "PASS_WITH_VISUAL_REVIEW",
                "required_exports": ["pdf", "svg", "tif", "png"],
                "no_direct_savefig_delivery": True,
                "shared_style": "styles/smaf_publication.mplstyle",
                "shared_style_before_artists": True,
                "source_script_must_call_export_figure": True,
            },
            "routing": {
                "model_call_required": execution_lane != "deterministic_local",
                "worker_manager_required": execution_lane == "model_worker",
                "scheduler_owner": scheduler_owner,
            },
            "packet_metrics": {
                "input_file_count": len(refs),
                "referenced_input_bytes": total_bytes,
                "brief_chars": len(brief),
            },
        }
        workflow_manager.reserve_handoff(
            request_id,
            workflow_context=workflow_context,
            handoff_id=handoff_id,
            target=target,
            lane=execution_lane,
        )
        try:
            _write_json_new(handoff_path, packet)
        except Exception:
            workflow_manager.cancel_handoff_reservation(
                request_id,
                stage_id=workflow_context["stage_id"],
                handoff_id=handoff_id,
                reason="Handoff packet creation failed before dispatch.",
            )
            raise
        packet_bytes = handoff_path.stat().st_size
        return {
            "handoff_id": handoff_id,
            "request_id": request_id,
            "target": target,
            "execution_lane": execution_lane,
            "handoff_path": _relative(self.project_root, handoff_path),
            "input_file_count": len(refs),
            "referenced_input_bytes": total_bytes,
            "brief_chars": len(brief),
            "contract_bytes": packet_bytes,
            "model_call_required": execution_lane != "deterministic_local",
            "workflow": workflow_context,
        }

    def inspect(self, handoff_id: str) -> dict[str, Any]:
        packet = self._load_handoff(handoff_id)
        return {
            "handoff_id": packet["handoff_id"],
            "request_id": packet["request_id"],
            "change_request_record_path": packet["change_request_record_path"],
            "workflow": packet.get("workflow"),
            "target": packet["target"],
            "execution_lane": packet["execution_lane"],
            "objective": packet["objective"],
            "brief": packet["brief"],
            "scope": packet["scope"],
            "artifact_ids": packet["artifact_ids"],
            "dependency_node_ids": packet["dependency_node_ids"],
            "input_files": packet["input_files"],
            "expected_outputs": packet["expected_outputs"],
            "acceptance_criteria": packet["acceptance_criteria"],
            "constraints": packet["constraints"],
            "manuscript_blueprint": packet.get("manuscript_blueprint"),
            "manuscript_content_contract": packet.get("manuscript_content_contract"),
            "communication_policy": packet["communication_policy"],
            "quality_gates": packet.get("quality_gates", {}),
        }

    @staticmethod
    def _validate_output_kind(target: str, kind: str) -> None:
        if target == "opencode" and kind in {"manuscript_content", "review_report", "compliance_report"}:
            raise PermissionError("OpenCode lane cannot return manuscript or reviewer content")
        if target == "worker_b" and kind not in {"review_report", "other"}:
            raise PermissionError("Worker B may return review_report or other outputs only")
        if target == "worker_c" and kind not in {"compliance_report", "other"}:
            raise PermissionError("Worker C may return compliance_report or other outputs only")
        if kind == "blueprint" and target != "worker_a":
            raise PermissionError("only Worker A may return a manuscript blueprint proposal")
        if kind == "manuscript_provenance" and target != "worker_a":
            raise PermissionError("only Worker A may return manuscript provenance packages")

    def complete(
        self,
        *,
        handoff_id: str,
        status: str,
        summary: str,
        output_files: Iterable[str] = (),
        changed_node_ids: Iterable[str] = (),
        stale_node_ids: Iterable[str] = (),
        open_items: Iterable[str] = (),
        model_name: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cache_read_tokens: int | None = None,
        cache_write_tokens: int | None = None,
        duration_ms: int | None = None,
        files_processed: int | None = None,
        gate_evidence_file: str | Path | None = None,
    ) -> dict[str, Any]:
        packet = self._load_handoff(handoff_id)
        if packet.get("protocol_version") in WORKFLOW_PROTOCOLS:
            workflow_context = packet.get("workflow")
            if not isinstance(workflow_context, dict):
                raise PermissionError("WORKFLOW_GATE: protocol 1.1 handoff has no workflow stage binding")
            WorkflowManager(self.project_root).assert_handoff_current(
                packet["request_id"],
                stage_id=workflow_context["stage_id"],
                handoff_id=handoff_id,
            )
        elif packet.get("protocol_version") != LEGACY_PROTOCOL_VERSION:
            raise ValueError("unsupported handoff protocol version")
        protocol_version = packet.get("protocol_version", LEGACY_PROTOCOL_VERSION)
        if protocol_version == PROTOCOL_VERSION and status == "completed" and gate_evidence_file is None:
            raise PermissionError(
                "GATE_EVIDENCE_REQUIRED: protocol 1.2 completed handoffs must provide --gate-evidence-file"
            )
        gate_evidence = None
        gate_evidence_meta = None
        if gate_evidence_file is not None:
            evidence_path = _safe_file(self.project_root, gate_evidence_file)
            try:
                gate_evidence = _read_json(evidence_path)
            except (OSError, ValueError) as exc:
                raise ValueError(f"cannot read gate evidence JSON: {exc}") from exc
            if not isinstance(gate_evidence, dict):
                raise ValueError("gate evidence JSON must contain an object")
            workflow_context = packet.get("workflow") or {}
            if gate_evidence.get("gate_id") != workflow_context.get("stage_gate"):
                raise PermissionError("GATE_EVIDENCE_MISMATCH: evidence gate_id does not match the handoff stage")
            gate_evidence_meta = {
                "relative_path": _relative(self.project_root, evidence_path),
                "size_bytes": evidence_path.stat().st_size,
                "sha256": _sha256(evidence_path),
            }
        if status not in {"completed", "blocked", "failed"}:
            raise ValueError(f"unsupported result status: {status}")
        if not summary or not summary.strip():
            raise ValueError("summary must not be empty")
        if len(summary) > MAX_SUMMARY_CHARS:
            raise ValueError(
                f"summary has {len(summary)} characters; limit is {MAX_SUMMARY_CHARS}. "
                "Keep the return message concise and put details in output files."
            )

        request = self.state.get_change_request(packet["request_id"])
        outputs: list[dict[str, Any]] = []
        seen_outputs: set[str] = set()
        for supplied in output_files:
            kind, raw_path = _parse_output(supplied)
            self._validate_output_kind(packet["target"], kind)
            if (
                packet["target"] == "worker_a"
                and request["task_type"] == "manuscript_blueprint"
                and kind == "manuscript_content"
            ):
                raise PermissionError(
                    "a manuscript_blueprint task is planning-only and cannot return manuscript_content"
                )
            path = _safe_file(self.project_root, raw_path)
            relative = _relative(self.project_root, path)
            if relative in seen_outputs:
                continue
            seen_outputs.add(relative)
            outputs.append({
                "kind": kind,
                "relative_path": relative,
                "file_name": path.name,
                "size_bytes": path.stat().st_size,
                "sha256": _sha256(path),
            })

        if status == "completed":
            outputs = _compose_structured_manuscript_outputs(
                self.project_root, outputs, packet["target"],
                packet.get("manuscript_content_contract"),
                packet.get("request_id"),
            )
        figure_qc_reports = (
            _validate_figure_qc_outputs(self.project_root, outputs) if status == "completed" else []
        )
        manuscript_content_docs = (
            _validate_manuscript_content_outputs(
                self.project_root, outputs, packet["target"], packet.get("manuscript_content_contract")
            )
            if status == "completed" else []
        )

        result_path = self.results_root / f"{handoff_id}.json"
        if result_path.exists():
            raise FileExistsError(f"result already recorded for handoff: {handoff_id}")

        if (input_tokens is None) != (output_tokens is None):
            raise ValueError("input_tokens and output_tokens must be supplied together")
        token_values = (input_tokens, output_tokens, cache_read_tokens, cache_write_tokens)
        if any(value is not None and value < 0 for value in token_values):
            raise ValueError("token usage values must be non-negative")
        if duration_ms is not None and duration_ms < 0:
            raise ValueError("duration_ms must be non-negative")
        if files_processed is not None and files_processed < 0:
            raise ValueError("files_processed must be non-negative")
        if packet["execution_lane"] == "deterministic_local" and any(
            value is not None for value in (model_name, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens)
        ):
            raise ValueError("the deterministic local lane must not report model token usage")

        result: dict[str, Any] = {
            "protocol_version": packet.get("protocol_version", LEGACY_PROTOCOL_VERSION),
            "handoff_id": handoff_id,
            "request_id": packet["request_id"],
            "worker": packet["target"],
            "execution_lane": packet["execution_lane"],
            "completed_at": _now(),
            "status": status,
            "summary": summary.strip(),
            "output_files": outputs,
            "quality_gate_results": {
                "figure_qc_reports_verified": figure_qc_reports,
                "manuscript_content_docx_verified": manuscript_content_docs,
            },
            "changed_node_ids": sorted(set(changed_node_ids)),
            "stale_node_ids": sorted(set(stale_node_ids)),
            "open_items": list(open_items),
        }
        usage = {}
        if model_name is not None:
            usage["model_name"] = model_name
        if input_tokens is not None:
            usage["input_tokens"] = input_tokens
        if output_tokens is not None:
            usage["output_tokens"] = output_tokens
        if cache_read_tokens is not None:
            usage["cache_read_tokens"] = cache_read_tokens
        if cache_write_tokens is not None:
            usage["cache_write_tokens"] = cache_write_tokens
        if gate_evidence is not None:
            result["gate_evidence"] = gate_evidence
            result["gate_evidence_file"] = gate_evidence_meta
        if usage:
            result["model_usage"] = usage
        metrics = {}
        if duration_ms is not None:
            metrics["duration_ms"] = duration_ms
        if files_processed is not None:
            metrics["files_processed"] = files_processed
        if metrics:
            result["execution_metrics"] = metrics

        _write_json_new(result_path, result)
        return {
            "handoff_id": handoff_id,
            "result_path": _relative(self.project_root, result_path),
            "status": status,
            "output_file_count": len(outputs),
            "summary_chars": len(summary),
        }

    def collect(self, handoff_id: str) -> dict[str, Any]:
        packet = self._load_handoff(handoff_id)
        result_path = self.results_root / f"{handoff_id}.json"
        if not result_path.is_file():
            raise FileNotFoundError(f"worker result not found for handoff: {handoff_id}")
        result = _read_json(result_path)
        if result.get("protocol_version") != packet.get("protocol_version", LEGACY_PROTOCOL_VERSION):
            raise ValueError("worker result protocol version mismatch")
        if result.get("handoff_id") != packet["handoff_id"]:
            raise ValueError("worker result handoff_id mismatch")
        if result.get("request_id") != packet["request_id"]:
            raise ValueError("worker result request_id mismatch")
        if result.get("worker") != packet["target"]:
            raise ValueError("worker result role does not match the handoff target")
        if packet["target"] == "worker_a":
            request = self.state.get_change_request(packet["request_id"])
            if request["task_type"] in WRITING_TASK_TYPES:
                current_blueprint = BlueprintManager(self.project_root).require_approved()
                packet_blueprint = packet.get("manuscript_blueprint") or {}
                if current_blueprint["blueprint_id"] != packet_blueprint.get("blueprint_id"):
                    raise ValueError(
                        "the approved manuscript blueprint changed after handoff; "
                        "do not integrate this result against a different blueprint"
                    )
        if result.get("execution_lane") != packet["execution_lane"]:
            raise ValueError("worker result execution lane does not match the handoff")
        if result.get("status") not in {"completed", "blocked", "failed"}:
            raise ValueError("worker result has an unsupported status")
        if not isinstance(result.get("summary"), str) or not result["summary"].strip():
            raise ValueError("worker result summary must not be empty")
        if len(result.get("summary", "")) > MAX_SUMMARY_CHARS:
            raise ValueError("worker result summary exceeds the protocol limit")

        worker_execution_audit = None
        if packet.get("protocol_version") in WORKFLOW_PROTOCOLS:
            workflow_context = packet.get("workflow")
            if not isinstance(workflow_context, dict):
                raise PermissionError("WORKFLOW_GATE: protocol 1.1 result has no workflow binding")
            WorkflowManager(self.project_root).assert_handoff_current(
                packet["request_id"], stage_id=workflow_context["stage_id"], handoff_id=handoff_id
            )
            manager_worker_route = (
                packet.get("protocol_version") == PROTOCOL_VERSION
                and packet.get("target") in {"worker_a", "worker_b", "worker_c"}
                and packet.get("execution_lane") == "model_worker"
            )
            if manager_worker_route:
                routing = packet.get("routing")
                if not isinstance(routing, dict) or routing.get("worker_manager_required") is not True:
                    raise PermissionError(
                        "WORKER_MANAGER_AUDIT_REQUIRED: protocol 1.2 Worker routes must "
                        "declare the existing Worker Manager as scheduler owner"
                    )
                from smaf.runtime.worker_manager_adapter import (
                    DispatchPreviewError,
                    verify_execution_receipt_for_collect,
                )
                try:
                    worker_execution_audit = verify_execution_receipt_for_collect(
                        self.project_root, packet, result_path
                    )
                except (DispatchPreviewError, OSError, ValueError, KeyError) as exc:
                    raise PermissionError(
                        "WORKER_MANAGER_AUDIT_REQUIRED: Bridge collection is blocked until "
                        f"the exact host execution receipt is verified: {exc}"
                    ) from exc
        elif packet.get("protocol_version") != LEGACY_PROTOCOL_VERSION:
            raise ValueError("unsupported handoff protocol version")

        usage = result.get("model_usage", {})
        has_input_tokens = "input_tokens" in usage
        has_output_tokens = "output_tokens" in usage
        if has_input_tokens != has_output_tokens:
            raise ValueError("worker result must provide input_tokens and output_tokens together")
        if any(
            value < 0 for key, value in usage.items()
            if key.endswith("_tokens") and isinstance(value, (int, float))
        ):
            raise ValueError("worker result token usage must be non-negative")
        if packet["execution_lane"] == "deterministic_local" and usage:
            raise ValueError("deterministic local result must not report model token usage")
        metrics = result.get("execution_metrics", {})
        if any(value < 0 for value in metrics.values() if isinstance(value, (int, float))):
            raise ValueError("worker result execution metrics must be non-negative")
        verified_outputs = []
        seen_outputs: set[str] = set()
        for output in result.get("output_files", []):
            self._validate_output_kind(packet["target"], output["kind"])
            if output["relative_path"] in seen_outputs:
                raise ValueError("worker result contains duplicate output paths")
            seen_outputs.add(output["relative_path"])
            path = _safe_file(self.project_root, output["relative_path"])
            actual_size = path.stat().st_size
            actual_hash = _sha256(path)
            if actual_size != output["size_bytes"] or actual_hash != output["sha256"]:
                raise IOError(f"worker output changed after result creation: {output['relative_path']}")
            verified_outputs.append(output["relative_path"])
        figure_qc_reports = (
            _validate_figure_qc_outputs(self.project_root, result.get("output_files", []))
            if result.get("status") == "completed" else []
        )
        manuscript_content_docs = (
            _validate_manuscript_content_outputs(
                self.project_root, result.get("output_files", []), packet["target"],
                packet.get("manuscript_content_contract"),
            )
            if result.get("status") == "completed" else []
        )
        workflow_status = None
        gate_evidence_for_evaluation = None
        if packet.get("protocol_version") == PROTOCOL_VERSION and result["status"] == "completed":
            evidence_meta = result.get("gate_evidence_file")
            if not isinstance(evidence_meta, dict):
                raise PermissionError("GATE_EVIDENCE_REQUIRED: completed protocol 1.2 result has no evidence-file record")
            evidence_path = _safe_file(self.project_root, evidence_meta.get("relative_path", ""))
            if (
                evidence_path.stat().st_size != evidence_meta.get("size_bytes")
                or _sha256(evidence_path) != evidence_meta.get("sha256")
            ):
                raise IOError("gate evidence file changed after handoff completion")
            gate_evidence_for_evaluation = _read_json(evidence_path)
            if gate_evidence_for_evaluation != result.get("gate_evidence"):
                raise IOError("gate evidence file content differs from the immutable handoff result")
        if packet.get("protocol_version") in WORKFLOW_PROTOCOLS:
            workflow_manager = WorkflowManager(self.project_root)
            workflow_status = workflow_manager.complete_handoff_stage(
                packet["request_id"],
                stage_id=packet["workflow"]["stage_id"],
                handoff_id=handoff_id,
                actor=packet["target"],
                result_status=result["status"],
                result_path=_relative(self.project_root, result_path),
                result_sha256=_sha256(result_path),
                gate_evidence=gate_evidence_for_evaluation,
                verified_outputs=result.get("output_files", []),
                machine_context={
                    "packet": packet,
                    "verified_outputs": result.get("output_files", []),
                    "handoff_id": handoff_id,
                },
                enforce_gate_evidence=packet.get("protocol_version") == PROTOCOL_VERSION,
            )
            if result["status"] == "completed":
                # These stages are completed only by deterministic checks which
                # have just run above; Agents cannot claim them in their result.
                while workflow_status.get("current_stage"):
                    stage = workflow_status["current_stage"]
                    gate_evidence = None
                    if stage["actor"] == "python":
                        if stage["gate"] in {
                            "template_conformance_and_docx_qc_pass",
                        } and manuscript_content_docs:
                            gate_evidence = {"verified_docx_paths": manuscript_content_docs}
                        elif stage["gate"] == "current_exporter_and_mechanical_qc_pass" and figure_qc_reports:
                            gate_evidence = {"verified_figure_qc_reports": figure_qc_reports}
                    elif stage["actor"] == "runtime_bridge":
                        if (
                            stage["gate"] == "required_exports_script_provenance_and_qc_report_are_verified"
                            and figure_qc_reports
                        ):
                            gate_evidence = {
                                "verified_figure_qc_reports": figure_qc_reports,
                                "verified_output_paths": verified_outputs,
                            }
                    if gate_evidence is None:
                        break
                    workflow_status = workflow_manager.complete_internal_stage(
                        packet["request_id"],
                        stage_id=stage["id"],
                        actor=stage["actor"],
                        gate=stage["gate"],
                        evidence=gate_evidence,
                    )
        return {
            **result,
            "verification": {
                "handoff_matches": True,
                "worker_role_matches": True,
                "worker_manager_execution_verified": worker_execution_audit is not None,
                "worker_execution_receipt": worker_execution_audit,
                "output_files_verified": len(verified_outputs),
                "verified_output_paths": verified_outputs,
                "figure_qc_reports_verified": figure_qc_reports,
                "manuscript_content_docx_verified": manuscript_content_docs,
                "gate_evaluation": next((item.get("gate_evaluation") for item in workflow_status.get("stages", []) if item.get("id") == packet.get("workflow", {}).get("stage_id")), None) if workflow_status else None,
                "ready_for_antigravity_integration": result["status"] == "completed" and (
                    workflow_status is None
                    or workflow_status.get("current_stage") is None
                    or workflow_status["current_stage"].get("id") != packet.get("workflow", {}).get("stage_id")
                ),
                "workflow_status": workflow_status["status"] if workflow_status else None,
                "workflow_current_stage": workflow_status["current_stage"] if workflow_status else None,
            },
        }


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Low-overhead filesystem handoff between Antigravity and OpenCode/Workers."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="Create one immutable task packet for a worker.")
    prepare.add_argument("--project-root", required=True, type=Path)
    prepare.add_argument("--request-id", required=True)
    prepare.add_argument("--target", required=True, choices=sorted(TARGETS))
    prepare.add_argument(
        "--execution-lane",
        choices=["deterministic_local", "direct_agent", "model_worker"],
        help="Defaults to deterministic_local for OpenCode and model_worker for Worker A/B/C.",
    )
    prepare.add_argument("--objective", required=True)
    prepare.add_argument("--brief")
    prepare.add_argument("--brief-file")
    prepare.add_argument("--input-file", action="append", default=[])
    prepare.add_argument("--artifact-id", action="append", default=[])
    prepare.add_argument("--dependency-node-id", action="append", default=[])
    prepare.add_argument("--expect", action="append", default=[])
    prepare.add_argument("--acceptance", action="append", default=[])
    prepare.add_argument("--constraint", action="append", default=[])
    prepare.add_argument("--handoff-id")

    inspect = sub.add_parser("inspect", help="Read a prepared contract.")
    inspect.add_argument("--project-root", required=True, type=Path)
    inspect.add_argument("--handoff-id", required=True)

    complete = sub.add_parser("complete", help="Write one immutable worker result.")
    complete.add_argument("--project-root", required=True, type=Path)
    complete.add_argument("--handoff-id", required=True)
    complete.add_argument("--status", required=True, choices=["completed", "blocked", "failed"])
    complete.add_argument("--summary", required=True)
    complete.add_argument("--output", action="append", default=[], help="KIND=PROJECT_RELATIVE_PATH")
    complete.add_argument("--changed-node-id", action="append", default=[])
    complete.add_argument("--stale-node-id", action="append", default=[])
    complete.add_argument("--open-item", action="append", default=[])
    complete.add_argument("--model-name")
    complete.add_argument("--input-tokens", type=int)
    complete.add_argument("--output-tokens", type=int)
    complete.add_argument("--cache-read-tokens", type=int)
    complete.add_argument("--cache-write-tokens", type=int)
    complete.add_argument("--duration-ms", type=int)
    complete.add_argument("--files-processed", type=int)
    complete.add_argument("--gate-evidence-file", help="Structured gate evidence JSON; required for completed protocol 1.2 handoffs.")

    collect = sub.add_parser("collect", help="Verify and collect the worker result.")
    collect.add_argument("--project-root", required=True, type=Path)
    collect.add_argument("--handoff-id", required=True)

    args = parser.parse_args()
    bridge = SMAFBridge(args.project_root)
    if args.command == "prepare":
        result = bridge.prepare(
            request_id=args.request_id,
            target=args.target,
            objective=args.objective,
            execution_lane=args.execution_lane,
            brief=args.brief,
            brief_file=args.brief_file,
            input_files=args.input_file,
            artifact_ids=args.artifact_id,
            dependency_node_ids=args.dependency_node_id,
            expected_outputs=args.expect,
            acceptance_criteria=args.acceptance,
            constraints=args.constraint,
            handoff_id=args.handoff_id,
        )
    elif args.command == "inspect":
        result = bridge.inspect(args.handoff_id)
    elif args.command == "complete":
        if args.input_tokens is not None and args.input_tokens < 0:
            parser.error("--input-tokens must be non-negative")
        if args.output_tokens is not None and args.output_tokens < 0:
            parser.error("--output-tokens must be non-negative")
        result = bridge.complete(
            handoff_id=args.handoff_id,
            status=args.status,
            summary=args.summary,
            output_files=args.output,
            changed_node_ids=args.changed_node_id,
            stale_node_ids=args.stale_node_id,
            open_items=args.open_item,
            model_name=args.model_name,
            input_tokens=args.input_tokens,
            output_tokens=args.output_tokens,
            cache_read_tokens=args.cache_read_tokens,
            cache_write_tokens=args.cache_write_tokens,
            duration_ms=args.duration_ms,
            files_processed=args.files_processed,
            gate_evidence_file=args.gate_evidence_file,
        )
    else:
        result = bridge.collect(args.handoff_id)
    _print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
