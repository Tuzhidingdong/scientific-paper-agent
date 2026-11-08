"""Append-only computational run provenance registration and verification.

This module records metadata for computations already performed by the researcher
or an external deterministic tool. It never launches the recorded command.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from smaf.project.dependencies import DependencyGraph
from smaf.project.registry import DataRegistry, _write_new_json
from smaf.project.state import ProjectState


class ComputationalProvenanceError(ValueError):
    """A computational run manifest or its registered files are invalid."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:8]}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_file(root: Path, relative: Any, label: str) -> tuple[Path, str]:
    if not isinstance(relative, str) or not relative:
        raise ComputationalProvenanceError(f"{label} must be a non-empty project-relative path")
    supplied = Path(relative)
    if supplied.is_absolute() or ".." in supplied.parts:
        raise ComputationalProvenanceError(f"{label} must not be absolute or traverse outside the project")
    candidate = root / supplied
    cursor = root
    for part in supplied.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ComputationalProvenanceError(f"{label} must not traverse symlinks: {relative}")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise ComputationalProvenanceError(f"{label} is missing or outside the project: {relative}") from exc
    if not resolved.is_file():
        raise ComputationalProvenanceError(f"{label} is not a regular file: {relative}")
    return resolved, supplied.as_posix()


def _copy_and_hash(source: Path, destination: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".smaf-tmp")
    try:
        with source.open("rb") as src, temporary.open("xb") as dst:
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                dst.write(chunk)
                digest.update(chunk)
                size += len(chunk)
            dst.flush()
            os.fsync(dst.fileno())
        temporary.replace(destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return digest.hexdigest(), size


def _validate_unique_strings(value: Any, label: str) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or any(not isinstance(item, str) or not item.strip() for item in value)
    ):
        raise ComputationalProvenanceError(f"{label} must be a non-empty array of non-empty strings")
    if len(value) != len(set(value)):
        raise ComputationalProvenanceError(f"{label} must not contain duplicates")
    return value


class ComputationalRunRegistry:
    """Register one completed computation without executing it.

    The registry verifies current file bytes, copies output files into the
    immutable derived store, creates artifact records and dependency edges,
    and writes a completion event last. A run without that event is incomplete.
    """

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.data_registry = DataRegistry(self.project_root)
        self.runs_root = self.project_root / "data" / "registry" / "computations" / "runs"
        self.run_events_root = self.project_root / "data" / "registry" / "computations" / "events"
        self.runs_root.mkdir(parents=True, exist_ok=True)
        self.run_events_root.mkdir(parents=True, exist_ok=True)

    def register(self, manifest: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(manifest, dict):
            raise ComputationalProvenanceError("run manifest must be a JSON object")
        required = {
            "change_request_id", "script_relative_path", "command_argv", "input_artifact_ids",
            "parameters", "software_versions", "output_paths",
        }
        allowed = required | {"notes"}
        missing = sorted(required - set(manifest))
        unknown = sorted(set(manifest) - allowed)
        if missing or unknown:
            raise ComputationalProvenanceError(
                f"run manifest fields mismatch; missing={missing}, unsupported={unknown}"
            )

        change_request_id = manifest["change_request_id"]
        if not isinstance(change_request_id, str) or not change_request_id.startswith("CR-"):
            raise ComputationalProvenanceError("change_request_id must identify the active CR-... Change Request")
        try:
            ProjectState(self.project_root).get_change_request(change_request_id)
        except (OSError, ValueError) as exc:
            raise ComputationalProvenanceError(
                f"change_request_id is not registered in this project: {change_request_id}"
            ) from exc

        script, script_relative = _safe_file(
            self.project_root, manifest["script_relative_path"], "script_relative_path"
        )
        script_hash = _sha256(script)
        command = manifest["command_argv"]
        if (
            not isinstance(command, list) or not command
            or any(not isinstance(item, str) or not item.strip() for item in command)
        ):
            raise ComputationalProvenanceError(
                "command_argv must be a non-empty array of non-empty argument strings"
            )
        input_ids = _validate_unique_strings(manifest["input_artifact_ids"], "input_artifact_ids")
        output_paths = _validate_unique_strings(manifest["output_paths"], "output_paths")
        parameters = manifest["parameters"]
        software_versions = manifest["software_versions"]
        if not isinstance(parameters, dict):
            raise ComputationalProvenanceError("parameters must be a JSON object")
        if (
            not isinstance(software_versions, dict)
            or not software_versions
            or any(
                not isinstance(name, str) or not name.strip()
                or not isinstance(version, str) or not version.strip()
                for name, version in software_versions.items()
            )
        ):
            raise ComputationalProvenanceError(
                "software_versions must map tool names to non-empty version strings"
            )
        notes = manifest.get("notes", "")
        if not isinstance(notes, str):
            raise ComputationalProvenanceError("notes must be a string")

        artifacts = {
            item.get("artifact_id"): item for item in self.data_registry.list_artifacts()
            if isinstance(item, dict) and isinstance(item.get("artifact_id"), str)
        }
        input_records: list[dict[str, Any]] = []
        for artifact_id in input_ids:
            artifact = artifacts.get(artifact_id)
            if artifact is None:
                raise ComputationalProvenanceError(f"input artifact is not registered: {artifact_id}")
            stored, normalized = _safe_file(
                self.project_root, artifact.get("relative_path"), f"input artifact {artifact_id}"
            )
            actual_hash = _sha256(stored)
            actual_size = stored.stat().st_size
            if actual_hash != artifact.get("sha256") or actual_size != artifact.get("size_bytes"):
                raise ComputationalProvenanceError(f"registered input artifact has changed: {artifact_id}")
            input_records.append({
                "artifact_id": artifact_id,
                "relative_path": normalized,
                "size_bytes": actual_size,
                "sha256": actual_hash,
            })

        protected_prefixes = (
            "data/original_received/", "data/derived/", "data/registry/",
        )
        outputs: list[tuple[Path, str, str, int]] = []
        input_paths = {item["relative_path"] for item in input_records}
        for relative in output_paths:
            source, normalized = _safe_file(self.project_root, relative, "output path")
            if normalized == script_relative or normalized in input_paths:
                raise ComputationalProvenanceError(
                    f"script/input cannot also be declared as an output: {normalized}"
                )
            if normalized.startswith(protected_prefixes):
                raise ComputationalProvenanceError(
                    f"output path is inside a protected registry/original store: {normalized}"
                )
            outputs.append((source, normalized, _sha256(source), source.stat().st_size))

        run_id = _new_id("RUN")
        output_records = []
        for source, source_relative, digest, size in outputs:
            artifact_id = _new_id("ART")
            stored_relative = (
                Path("data") / "derived" / run_id / artifact_id / source.name
            ).as_posix()
            output_records.append({
                "artifact_id": artifact_id,
                "source_relative_path": source_relative,
                "relative_path": stored_relative,
                "size_bytes": size,
                "sha256": digest,
            })

        record = {
            "schema_version": "1.1",
            "run_id": run_id,
            "change_request_id": change_request_id,
            "status": "completed",
            "recorded_at": _utc_now(),
            "script": {"relative_path": script_relative, "sha256": script_hash},
            "command_argv": command,
            "input_artifacts": input_records,
            "parameters": parameters,
            "software_versions": software_versions,
            "outputs": output_records,
            "notes": notes,
        }
        run_path = self.runs_root / f"{run_id}.json"

        # Preserve every generated output in the project-owned derived store.
        for (source, source_relative, expected_hash, expected_size), output in zip(outputs, output_records):
            destination = self.project_root / output["relative_path"]
            copied_hash, copied_size = _copy_and_hash(source, destination)
            if copied_hash != expected_hash or copied_size != expected_size:
                raise IOError(f"derived-output copy integrity check failed: {source_relative}")
            artifact = {
                "artifact_id": output["artifact_id"],
                "dataset_id": None,
                "relative_path": output["relative_path"],
                "file_name": destination.name,
                "size_bytes": copied_size,
                "sha256": copied_hash,
                "received_at": _utc_now(),
                "intake_batch_id": run_id,
                "source_class": "computational_output",
                "custody_class": "smaf_generated",
                "processing_stage": "smaf_derived",
                "quality_status": "not_assessed",
                "analysis_eligibility": "not_assessed",
                "manuscript_use_status": "undecided",
                "duplicate_status": "unique",
                "derived_from_artifact_ids": list(input_ids),
                "related_artifact_ids": [],
                "format_id": destination.suffix.lower().lstrip(".") or "unknown",
                "provenance": {
                    "received_from": "other",
                    "notes": "SMAF-registered generated output; see derivation metadata.",
                },
                "derivation": {
                    "computational_run_id": run_id,
                    "change_request_id": change_request_id,
                    "script_relative_path": script_relative,
                    "script_sha256": script_hash,
                    "command_argv": command,
                    "parameters": parameters,
                    "software_versions": software_versions,
                    "parent_artifact_ids": list(input_ids),
                },
                "notes": "Generated output copied byte-for-byte into the immutable SMAF derived store.",
            }
            _write_new_json(
                self.data_registry.artifacts_root / f"{output['artifact_id']}.json",
                artifact,
            )
            registration_event = {
                "event_id": _new_id("EVT"),
                "event_type": "artifact_registered",
                "recorded_at": _utc_now(),
                "artifact_id": output["artifact_id"],
                "intake_batch_id": run_id,
                "source_sha256": copied_hash,
                "computational_run_id": run_id,
            }
            _write_new_json(
                self.data_registry.events_root / f"{registration_event['event_id']}.json",
                registration_event,
            )

        graph = DependencyGraph(self.project_root)
        graph.register_node(run_id, "analysis", label=f"Computational run {run_id}", change_request_id=change_request_id)
        for input_record in input_records:
            node_type = (
                "derived_artifact"
                if artifacts[input_record["artifact_id"]].get("custody_class") == "smaf_generated"
                else "source_artifact"
            )
            graph.register_node(input_record["artifact_id"], node_type)
            graph.add_edge(
                input_record["artifact_id"], run_id,
                edge_type="derived_from",
                reason=f"Computational run {run_id} used this registered input.",
                change_request_id=change_request_id,
            )
        for output in output_records:
            graph.register_node(output["artifact_id"], "derived_artifact", change_request_id=change_request_id)
            graph.add_edge(
                run_id, output["artifact_id"],
                edge_type="derived_from",
                reason=f"Computational run {run_id} generated this registered output.",
                change_request_id=change_request_id,
            )

        # Publish the immutable run record only after all copies and graph edges exist.
        _write_new_json(run_path, record)
        event = {
            "event_id": _new_id("EVT"),
            "event_type": "computational_run_registered",
            "recorded_at": _utc_now(),
            "run_id": run_id,
            "change_request_id": change_request_id,
            "run_record_sha256": _sha256(run_path),
            "input_artifact_ids": list(input_ids),
            "output_artifact_ids": [item["artifact_id"] for item in output_records],
        }
        _write_new_json(self.run_events_root / f"{event['event_id']}.json", event)
        return {
            "run_id": run_id,
            "relative_path": run_path.relative_to(self.project_root).as_posix(),
            "sha256": _sha256(run_path),
            "size_bytes": run_path.stat().st_size,
            "input_count": len(input_records),
            "output_count": len(output_records),
            "output_artifact_ids": [item["artifact_id"] for item in output_records],
            "event_id": event["event_id"],
        }


def register_main() -> int:
    parser = argparse.ArgumentParser(
        description="Register metadata and verified file hashes for an already completed computation."
    )
    parser.add_argument("command", choices=["register"])
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    args = parser.parse_args()
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        result = ComputationalRunRegistry(args.project_root).register(manifest)
    except (OSError, json.JSONDecodeError, ComputationalProvenanceError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(register_main())
