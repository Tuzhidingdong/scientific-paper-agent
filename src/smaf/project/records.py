"""Append-only persistence for manuscript claims and evidence records.

Records are validated against the repository's canonical JSON Schemas and are
never overwritten. Dependency-graph nodes and registration events provide the
separate lineage/control layer; this module does not judge scientific validity.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import jsonschema

from smaf.project.dependencies import DependencyGraph

RECORDS = {
    "claim": {
        "prefix": "CLM",
        "schema": "claim_record.schema.json",
        "directory": "claims",
        "node_type": "claim",
        "id_field": "claim_id",
    },
    "evidence": {
        "prefix": "EVD",
        "schema": "evidence_record.schema.json",
        "directory": "evidence",
        "node_type": "evidence",
        "id_field": "evidence_id",
    },
    "figure": {
        "prefix": "FIG",
        "schema": "figure_record.schema.json",
        "directory": "figures",
        "node_type": "figure_table",
        "id_field": "figure_id",
    },
}


class ManuscriptRecordError(ValueError):
    """A claim/evidence record or its append-only registration is invalid."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"EVT-{stamp}-{uuid.uuid4().hex[:8]}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_new(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _schema_root() -> Path:
    # In a source checkout, src/smaf/project/ is three levels below the repo root.
    source_root = Path(__file__).resolve().parents[3] / "schemas"
    installed_root = Path(sys.prefix) / "share" / "smaf" / "schemas"
    for candidate in (source_root, installed_root):
        if candidate.is_dir():
            return candidate
    raise ManuscriptRecordError(
        "canonical SMAF schemas are unavailable; install the project with its schema data"
    )


def _validate_record(record_type: str, record: Any) -> dict[str, Any]:
    if record_type not in RECORDS:
        raise ManuscriptRecordError(f"unsupported manuscript record type: {record_type}")
    if not isinstance(record, dict):
        raise ManuscriptRecordError(f"{record_type} record must be a JSON object")
    spec = RECORDS[record_type]
    identifier = record.get(spec["id_field"])
    if not isinstance(identifier, str) or not re.fullmatch(
        rf"{spec['prefix']}-[A-Za-z0-9._-]+", identifier
    ):
        raise ManuscriptRecordError(
            f"{spec['id_field']} must match {spec['prefix']}-<identifier>"
        )
    schema_path = _schema_root() / spec["schema"]
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(record)
    except (OSError, json.JSONDecodeError) as exc:
        raise ManuscriptRecordError(f"cannot load canonical {record_type} schema: {exc}") from exc
    except jsonschema.ValidationError as exc:
        location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
        raise ManuscriptRecordError(
            f"{record_type} record violates {spec['schema']} at {location}: {exc.message}"
        ) from exc
    return record


class ManuscriptRecordRegistry:
    """Append-only claim/evidence record store bound to dependency graph events."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.root = self.project_root / "data" / "registry"
        self.records_root = self.root / "manuscript_records"
        self.events_root = self.records_root / "events"
        for directory in (self.root, self.records_root, self.events_root):
            if directory.is_symlink():
                raise ManuscriptRecordError(
                    f"manuscript registry directory must not be a symlink: {directory}"
                )
            directory.mkdir(parents=True, exist_ok=True)

    def _record_path(self, record_type: str, record_id: str) -> Path:
        spec = RECORDS[record_type]
        return self.root / "manuscript_records" / spec["directory"] / f"{record_id}.json"

    def register(
        self,
        record_type: str,
        record: dict[str, Any],
        *,
        change_request_id: str,
    ) -> dict[str, Any]:
        record = _validate_record(record_type, record)
        if not isinstance(change_request_id, str) or not re.fullmatch(
            r"CR-[A-Za-z0-9._-]+", change_request_id
        ):
            raise ManuscriptRecordError("change_request_id must be a valid CR-... identifier")
        from smaf.project.state import ProjectState
        try:
            ProjectState(self.project_root).get_change_request(change_request_id)
        except (OSError, ValueError) as exc:
            raise ManuscriptRecordError(
                f"change_request_id is not registered in this project: {change_request_id}"
            ) from exc

        spec = RECORDS[record_type]
        record_id = record[spec["id_field"]]
        record_path = self._record_path(record_type, record_id)
        for directory in (self.root, self.records_root, record_path.parent):
            if directory.is_symlink():
                raise ManuscriptRecordError(
                    f"manuscript record directory must not be a symlink: {directory}"
                )
            directory.mkdir(parents=True, exist_ok=True)
        if record_path.exists() or record_path.is_symlink():
            raise ManuscriptRecordError(
                f"{record_type} record ID already exists; immutable records cannot be replaced: {record_id}"
            )

        _write_new(record_path, record)
        record_hash = _sha256(record_path)
        event = {
            "event_id": _new_id(),
            "event_type": f"{record_type}_record_registered",
            "record_type": record_type,
            "record_id": record_id,
            "record_relative_path": record_path.relative_to(self.project_root).as_posix(),
            "record_sha256": record_hash,
            "change_request_id": change_request_id,
            "recorded_at": _now(),
        }
        _write_new(self.events_root / f"{event['event_id']}.json", event)
        DependencyGraph(self.project_root).register_node(
            record_id, spec["node_type"], change_request_id=change_request_id
        )
        return {
            "record_id": record_id,
            "record_type": record_type,
            "relative_path": event["record_relative_path"],
            "sha256": record_hash,
            "change_request_id": change_request_id,
            "event_id": event["event_id"],
        }

    def register_claim(self, record: dict[str, Any], *, change_request_id: str) -> dict[str, Any]:
        return self.register("claim", record, change_request_id=change_request_id)

    def register_evidence(self, record: dict[str, Any], *, change_request_id: str) -> dict[str, Any]:
        return self.register("evidence", record, change_request_id=change_request_id)

    def register_figure(self, record: dict[str, Any], *, change_request_id: str) -> dict[str, Any]:
        return self.register("figure", record, change_request_id=change_request_id)



def _verify_project_file(project_root: Path, item: dict[str, Any], *, label: str) -> None:
    relative = item.get("relative_path")
    expected_hash = item.get("sha256")
    expected_size = item.get("size_bytes")
    if (
        not isinstance(relative, str) or not relative or "\\" in relative
        or Path(relative).is_absolute() or ".." in Path(relative).parts
        or not isinstance(expected_hash, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash)
        or not isinstance(expected_size, int) or isinstance(expected_size, bool) or expected_size < 0
    ):
        raise ManuscriptRecordError(f"{label} has invalid path/hash/size metadata")
    candidate = project_root / relative
    cursor = project_root
    for part in Path(relative).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ManuscriptRecordError(f"{label} path contains a symbolic link")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(project_root)
    except (OSError, ValueError) as exc:
        raise ManuscriptRecordError(f"{label} file is missing or outside project") from exc
    if not resolved.is_file() or resolved.stat().st_size != expected_size or _sha256(resolved).lower() != expected_hash.lower():
        raise ManuscriptRecordError(f"{label} bytes no longer match their recorded size/SHA-256")


def _verify_evidence_artifact_source(
    project_root: Path, record: dict[str, Any]
) -> str | None:
    """Bind an explicitly project-local evidence source to one immutable ART record."""
    source = record.get("source", {})
    identifier = source.get("path_or_identifier")
    if not isinstance(identifier, str) or not identifier.strip():
        raise ManuscriptRecordError(
            f"evidence source path_or_identifier is empty: {record.get('evidence_id')}"
        )
    artifacts_root = project_root / "data" / "registry" / "artifacts"
    if artifacts_root.is_symlink():
        raise ManuscriptRecordError("artifact registry directory must not be a symlink")
    artifact_records: list[dict[str, Any]] = []
    if artifacts_root.is_dir():
        for path in sorted(artifacts_root.glob("ART-*.json")):
            if path.is_symlink():
                raise ManuscriptRecordError(f"artifact registry record is a symlink: {path.name}")
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ManuscriptRecordError(f"cannot read artifact registry record {path.name}: {exc}") from exc
            if isinstance(item, dict):
                artifact_records.append(item)
    matches = [
        item for item in artifact_records
        if identifier == item.get("artifact_id") or identifier == item.get("relative_path")
    ]
    requires_artifact = record.get("evidence_type") in {
        "supplied_data", "derived_analysis", "computational_output", "ml_output"
    }
    is_artifact_reference = identifier.startswith("ART-") or any(
        identifier == item.get("relative_path") for item in artifact_records
    )
    if not matches:
        if requires_artifact or is_artifact_reference:
            raise ManuscriptRecordError(
                f"evidence source does not resolve to exactly one registered ART record: "
                f"{record.get('evidence_id')} -> {identifier}"
            )
        return None
    if len(matches) != 1:
        raise ManuscriptRecordError(
            f"evidence source is ambiguous across ART records: {record.get('evidence_id')} -> {identifier}"
        )
    artifact = matches[0]
    artifact_id = artifact.get("artifact_id")
    if not isinstance(artifact_id, str) or not re.fullmatch(r"ART-[A-Za-z0-9._-]+", artifact_id):
        raise ManuscriptRecordError(f"invalid artifact identity for evidence source: {identifier}")
    expected_hash, expected_size = artifact.get("sha256"), artifact.get("size_bytes")
    supplied_hash = source.get("sha256")
    if (
        not isinstance(expected_hash, str)
        or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash)
        or not isinstance(expected_size, int)
        or isinstance(expected_size, bool)
        or expected_size < 0
    ):
        raise ManuscriptRecordError(f"ART record has invalid hash/size metadata: {artifact_id}")
    if not isinstance(supplied_hash, str) or supplied_hash.lower() != expected_hash.lower():
        raise ManuscriptRecordError(
            f"evidence source SHA-256 must match its ART registry record: {record.get('evidence_id')}"
        )
    relative = artifact.get("relative_path")
    if (
        not isinstance(relative, str) or not relative or "\\" in relative
        or Path(relative).is_absolute() or ".." in Path(relative).parts
    ):
        raise ManuscriptRecordError(f"ART record has an unsafe relative path: {artifact_id}")
    candidate = project_root / relative
    cursor = project_root
    for part in Path(relative).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ManuscriptRecordError(f"ART source path contains a symlink: {artifact_id}")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(project_root)
    except (OSError, ValueError) as exc:
        raise ManuscriptRecordError(f"ART source file is missing or outside project: {artifact_id}") from exc
    if (
        not resolved.is_file()
        or resolved.stat().st_size != expected_size
        or _sha256(resolved).lower() != expected_hash.lower()
    ):
        raise ManuscriptRecordError(f"ART source bytes no longer match registry record: {artifact_id}")
    return artifact_id


def verify_registered_manuscript_records(
    project_root: str | Path,
    *,
    node_records: dict[str, dict[str, Any]],
    relevant_node_ids: set[str] | list[str],
    active_edges: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Revalidate touched CLM/EVD records, schema/hash events and graph bindings."""
    root = Path(project_root).expanduser().resolve()
    registry_root = root / "data" / "registry" / "manuscript_records"
    event_root = registry_root / "events"
    events: list[dict[str, Any]] = []
    if event_root.exists():
        for path in sorted(event_root.glob("EVT-*.json")):
            if path.is_symlink():
                raise ManuscriptRecordError(f"manuscript registration event is a symlink: {path.name}")
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ManuscriptRecordError(f"cannot read manuscript registration event {path.name}: {exc}") from exc
            if isinstance(item, dict):
                if item.get("event_id") != path.stem:
                    raise ManuscriptRecordError(
                        f"manuscript registration event ID mismatch: {path.name}"
                    )
                events.append(item)

    verified: dict[str, list[str]] = {"claim": [], "evidence": [], "figure": []}
    verified_source_artifacts: set[str] = set()
    incoming_supports: dict[str, set[str]] = {}
    linked_evidence_ids: set[str] = set()
    for edge in active_edges or []:
        upstream_id = edge.get("upstream_id")
        downstream_id = edge.get("downstream_id")
        if (
            edge.get("edge_type") == "supports"
            and node_records.get(upstream_id, {}).get("node_type") == "evidence"
            and node_records.get(downstream_id, {}).get("node_type") == "claim"
        ):
            incoming_supports.setdefault(downstream_id, set()).add(upstream_id)
            linked_evidence_ids.add(upstream_id)

    # Validate upstream EVD records linked to touched claims, even though they
    # are not necessarily in the downstream dependency-impact set.
    target_ids = set(relevant_node_ids) | linked_evidence_ids
    for node_id in sorted(target_ids):
        node = node_records.get(node_id)
        if node is None or node.get("node_type") not in {"claim", "evidence", "figure_table"}:
            continue
        record_type = "figure" if node["node_type"] == "figure_table" else node["node_type"]
        spec = RECORDS[record_type]
        record_path = registry_root / spec["directory"] / f"{node_id}.json"
        if any(
            path.is_symlink()
            for path in (root / "data", root / "data" / "registry", registry_root,
                         record_path.parent, record_path)
        ) or not record_path.is_file():
            raise ManuscriptRecordError(
                f"dependency node has no regular immutable {record_type} record: {node_id}"
            )
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManuscriptRecordError(f"cannot read {record_type} record {node_id}: {exc}") from exc
        _validate_record(record_type, record)
        if record.get(spec["id_field"]) != node_id:
            raise ManuscriptRecordError(f"{record_type} record identity mismatch: {node_id}")
        if record_type == "evidence":
            artifact_id = _verify_evidence_artifact_source(root, record)
            if artifact_id:
                verified_source_artifacts.add(artifact_id)
        if record_type == "figure":
            _verify_project_file(root, record["source_script"], label=f"figure {node_id} source script")
            for fmt, item in record["outputs"].items():
                _verify_project_file(root, item, label=f"figure {node_id} {fmt}")
            qc_path = root / record["outputs"]["qc_json"]["relative_path"]
            try:
                qc = json.loads(qc_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ManuscriptRecordError(f"figure QC report is unreadable: {node_id}") from exc
            if (
                qc.get("status") != "PASS_WITH_VISUAL_REVIEW"
                or qc.get("source_artifact_ids") != record["source_artifact_ids"]
                or qc.get("source_script") != record["source_script"]["relative_path"]
                or qc.get("source_script_sha256") != record["source_script"]["sha256"]
            ):
                raise ManuscriptRecordError(f"figure QC report does not bind the registered sources/script: {node_id}")
            source_hashes = []
            for artifact_id in record["source_artifact_ids"]:
                artifact_path = root / "data" / "registry" / "artifacts" / f"{artifact_id}.json"
                if artifact_path.is_symlink() or not artifact_path.is_file():
                    raise ManuscriptRecordError(f"figure references an unregistered source ART: {artifact_id}")
                artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
                if artifact.get("artifact_id") != artifact_id:
                    raise ManuscriptRecordError(f"figure source ART identity mismatch: {artifact_id}")
                _verify_project_file(root, {
                    "relative_path": artifact.get("relative_path"),
                    "sha256": artifact.get("sha256"),
                    "size_bytes": artifact.get("size_bytes"),
                }, label=f"figure source {artifact_id}")
                verified_source_artifacts.add(artifact_id)
                source_hashes.append(artifact.get("sha256"))
            if qc.get("source_hashes") != source_hashes:
                raise ManuscriptRecordError(f"figure QC report source hashes do not match ART records: {node_id}")
            qc_files = qc.get("files", {})
            for fmt in ("pdf", "svg", "tif", "png"):
                recorded = (root / record["outputs"][fmt]["relative_path"]).resolve()
                reported = Path(qc_files.get(fmt, "")).resolve()
                if reported != recorded:
                    raise ManuscriptRecordError(f"figure QC report output path mismatch ({fmt}): {node_id}")
        if record_type == "figure" and active_edges is not None:
            declared_claims = set(record["claim_ids"])
            linked_claims = {
                edge.get("upstream_id") for edge in active_edges
                if edge.get("downstream_id") == node_id and edge.get("edge_type") == "illustrates"
                and node_records.get(edge.get("upstream_id"), {}).get("node_type") == "claim"
            }
            if declared_claims != linked_claims:
                raise ManuscriptRecordError(
                    f"figure claim_ids must match every and only active incoming illustrates edges: {node_id}"
                )
            incoming_figure_sources = [
                edge for edge in active_edges
                if edge.get("downstream_id") == node_id and edge.get("edge_type") in {"derived_from", "depends_on"}
            ]
            graph_sources: set[str] = set()
            pending = [edge.get("upstream_id") for edge in incoming_figure_sources]
            visited_sources: set[str] = set()
            while pending:
                source_id = pending.pop()
                if source_id in visited_sources:
                    continue
                visited_sources.add(source_id)
                source_node = node_records.get(source_id, {})
                source_type = source_node.get("node_type")
                if source_type in {"source_artifact", "derived_artifact"}:
                    graph_sources.add(source_id)
                elif source_type == "analysis":
                    pending.extend(
                        edge.get("upstream_id") for edge in active_edges
                        if edge.get("downstream_id") == source_id
                        and edge.get("edge_type") in {"derived_from", "depends_on"}
                    )
                else:
                    raise ManuscriptRecordError(
                        f"figure source lineage contains an unsupported node: {node_id} -> {source_id}"
                    )
            if graph_sources != set(record["source_artifact_ids"]):
                raise ManuscriptRecordError(
                    f"figure source_artifact_ids must match the complete graph ART ancestry: {node_id}"
                )
        if record_type == "claim" and active_edges is not None:
            declared = record.get("supporting_evidence_ids", [])
            if (
                not isinstance(declared, list)
                or any(not isinstance(item, str) for item in declared)
                or len(declared) != len(set(declared))
                or set(declared) != incoming_supports.get(node_id, set())
            ):
                raise ManuscriptRecordError(
                    "claim supporting_evidence_ids must match every and only active incoming "
                    f"supports edge from evidence nodes: {node_id}"
                )
            contradictory = record.get("contradictory_evidence_ids", [])
            if (
                not isinstance(contradictory, list)
                or any(not isinstance(item, str) for item in contradictory)
                or len(contradictory) != len(set(contradictory))
                or set(contradictory) & set(declared)
            ):
                raise ManuscriptRecordError(
                    f"claim contradictory_evidence_ids must be unique and disjoint from supporting evidence: {node_id}"
                )
        matches = [
            item for item in events
            if item.get("event_type") == f"{record_type}_record_registered"
            and item.get("record_id") == node_id
        ]
        if len(matches) != 1:
            raise ManuscriptRecordError(
                f"{record_type} record must have exactly one append-only registration event: {node_id}"
            )
        event = matches[0]
        relative = record_path.relative_to(root).as_posix()
        if (
            event.get("record_type") != record_type
            or event.get("record_relative_path") != relative
            or event.get("record_sha256") != _sha256(record_path)
            or not isinstance(event.get("change_request_id"), str)
            or not re.fullmatch(r"CR-[A-Za-z0-9._-]+", event["change_request_id"])
        ):
            raise ManuscriptRecordError(
                f"{record_type} registration event does not match immutable record bytes: {node_id}"
            )
        graph_event_root = root / "state" / "dependencies" / "events"
        if graph_event_root.is_symlink():
            raise ManuscriptRecordError("dependency graph event directory must not be a symlink")
        graph_registrations = []
        if graph_event_root.is_dir():
            for graph_path in graph_event_root.glob("EVT-*.json"):
                if graph_path.is_symlink():
                    raise ManuscriptRecordError(
                        f"dependency registration event is a symlink: {graph_path.name}"
                    )
                try:
                    graph_event = json.loads(graph_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ManuscriptRecordError(
                        f"cannot read dependency registration event {graph_path.name}: {exc}"
                    ) from exc
                if (
                    isinstance(graph_event, dict)
                    and graph_event.get("event_type") == "dependency_node_registered"
                    and graph_event.get("node_id") == node_id
                ):
                    graph_registrations.append(graph_event)
        if (
            len(graph_registrations) != 1
            or graph_registrations[0].get("change_request_id") != event.get("change_request_id")
        ):
            raise ManuscriptRecordError(
                f"{record_type} record and dependency-node registration must share one Change Request: {node_id}"
            )
        try:
            from smaf.project.state import ProjectState
            ProjectState(root).get_change_request(event["change_request_id"])
        except (OSError, ValueError) as exc:
            raise ManuscriptRecordError(
                f"{record_type} registration references an unknown Change Request: {node_id}"
            ) from exc
        verified[record_type].append(node_id)

    return {
        "claim_record_ids_verified": verified["claim"],
        "evidence_record_ids_verified": verified["evidence"],
        "figure_record_ids_verified": verified["figure"],
        "record_schemas_verified": True,
        "registration_events_verified": True,
        "evidence_source_artifact_ids_verified": sorted(verified_source_artifacts),
        "evidence_source_hashes_verified": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Register immutable SMAF claim/evidence records against canonical schemas."
    )
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--change-request-id", required=True)
    sub = parser.add_subparsers(dest="record_type", required=True)
    for record_type in RECORDS:
        command = sub.add_parser(f"register-{record_type}")
        command.add_argument("--record-json", required=True, type=Path)
    args = parser.parse_args()
    try:
        payload = json.loads(args.record_json.read_text(encoding="utf-8"))
        result = ManuscriptRecordRegistry(args.project_root).register(
            args.record_type.removeprefix("register-"), payload,
            change_request_id=args.change_request_id
        )
    except (OSError, json.JSONDecodeError, ManuscriptRecordError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
