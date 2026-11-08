"""Author-reviewed manuscript blueprint proposals and a fail-closed writing gate."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from smaf.project.state import _read_json, _write_json_new

REQUIRED_FIELDS = {
    "working_title",
    "research_question",
    "research_gap",
    "proposed_thesis",
    "narrative_arc",
    "potential_contributions",
    "artifact_assignments",
    "methods_map",
    "figure_plan",
    "paper_outline",
    "unassigned_artifact_ids",
    "open_questions",
    "limitations",
}
CONFIDENCE = {"high", "medium", "low", "unknown"}
WRITING_TASK_TYPES = {
    "draft_section",
    "revise_section",
    "update_figure_table",
    "update_claims",
    "integrate_changes",
}


def _now() -> str:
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


def _canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class BlueprintManager:
    """Store immutable blueprint proposals and append-only author decisions.

    The newest proposal is authoritative. A pending or changes-requested newest
    proposal blocks writing even when an older proposal had been approved.
    """

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.records_root = self.project_root / "plans" / "blueprints" / "records"
        self.events_root = self.project_root / "plans" / "blueprints" / "events"

    def _artifact_registry_records(self) -> dict[str, tuple[dict[str, Any], str, str]]:
        folder = self.project_root / "data" / "registry" / "artifacts"
        if folder.is_symlink():
            raise ValueError("artifact registry directory must not be a symbolic link")
        result: dict[str, tuple[dict[str, Any], str, str]] = {}
        if not folder.is_dir():
            return result
        for path in sorted(folder.glob("ART-*.json")):
            if path.is_symlink():
                raise ValueError(f"artifact registry record must not be a symbolic link: {path.name}")
            try:
                raw = path.read_bytes()
                record = json.loads(raw.decode("utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"cannot read artifact registry record {path.name}: {exc}") from exc
            artifact_id = record.get("artifact_id") if isinstance(record, dict) else None
            if not isinstance(artifact_id, str) or artifact_id != path.stem:
                raise ValueError(f"artifact registry identity does not match its filename: {path.name}")
            if not re.fullmatch(r"ART-[A-Za-z0-9._-]+", artifact_id):
                raise ValueError(f"invalid artifact identifier in registry: {path.name}")
            result[artifact_id] = (
                record,
                hashlib.sha256(raw).hexdigest(),
                path.relative_to(self.project_root).as_posix(),
            )
        return result

    def _registered_artifact_ids(self) -> set[str]:
        return set(self._artifact_registry_records())

    def _safe_artifact_source(self, relative_path: Any, artifact_id: str) -> Path:
        if (
            not isinstance(relative_path, str)
            or not relative_path
            or "\\" in relative_path
            or re.match(r"^[A-Za-z]:", relative_path)
        ):
            raise ValueError(f"ART source path is invalid: {artifact_id}")
        pure = PurePosixPath(relative_path)
        if pure.is_absolute() or ".." in pure.parts:
            raise ValueError(f"ART source path is unsafe: {artifact_id}")
        cursor = self.project_root
        for part in pure.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError(f"ART source path contains a symbolic link: {artifact_id}")
        candidate = self.project_root.joinpath(*pure.parts)
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(self.project_root)
        except (OSError, ValueError) as exc:
            raise ValueError(f"ART source file is missing or outside the project: {artifact_id}") from exc
        if not resolved.is_file():
            raise ValueError(f"ART source path is not a regular file: {artifact_id}")
        return resolved

    @staticmethod
    def _validate_artifact_snapshot_schema(snapshot: Any) -> None:
        try:
            import jsonschema
            from smaf.project.records import _schema_root

            schema_path = _schema_root() / "blueprint_artifact_snapshot.schema.json"
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator(
                schema, format_checker=jsonschema.FormatChecker()
            ).validate(snapshot)
        except jsonschema.ValidationError as exc:
            location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
            raise ValueError(
                f"Blueprint ART snapshot violates its schema at {location}: {exc.message}"
            ) from exc
        except (OSError, json.JSONDecodeError, jsonschema.SchemaError) as exc:
            raise ValueError(f"cannot validate Blueprint ART snapshot schema: {exc}") from exc

    def _capture_artifact_snapshot(self, selected_artifact_ids: set[str]) -> dict[str, Any]:
        records = self._artifact_registry_records()
        artifacts = []
        for artifact_id, (record, registry_sha256, registry_relative_path) in sorted(records.items()):
            relative_path = record.get("relative_path")
            size_bytes = record.get("size_bytes")
            source_sha256 = record.get("sha256")
            custody_class = record.get("custody_class")
            source_class = record.get("source_class")
            if (
                not isinstance(size_bytes, int)
                or isinstance(size_bytes, bool)
                or size_bytes < 0
                or not isinstance(source_sha256, str)
                or not re.fullmatch(r"[a-fA-F0-9]{64}", source_sha256)
                or custody_class not in {"original_as_received", "smaf_generated"}
                or source_class not in {
                    "instrument_raw", "instrument_export", "author_processed",
                    "computational_output", "ml_output", "published_dataset",
                    "literature_document", "manuscript_asset", "other", "unknown",
                }
            ):
                raise ValueError(f"ART registry record lacks valid identity/provenance fields: {artifact_id}")
            source_path = self._safe_artifact_source(relative_path, artifact_id)
            before = source_path.stat()
            actual_sha256 = _sha256(source_path)
            after = source_path.stat()
            if (
                before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns
                or after.st_size != size_bytes
                or actual_sha256.lower() != source_sha256.lower()
            ):
                raise ValueError(
                    f"ART source file bytes no longer match the registry record: {artifact_id}"
                )
            artifacts.append({
                "artifact_id": artifact_id,
                "relative_path": PurePosixPath(relative_path).as_posix(),
                "size_bytes": size_bytes,
                "sha256": source_sha256.lower(),
                "custody_class": custody_class,
                "source_class": source_class,
                "selected_for_manuscript": artifact_id in selected_artifact_ids,
                "registry_record_relative_path": registry_relative_path,
                "registry_record_sha256": registry_sha256,
            })
        artifact_set_sha256 = _canonical_sha256(artifacts)
        snapshot = {
            "schema_version": 1,
            "captured_at": _now(),
            "artifact_count": len(artifacts),
            "artifact_set_sha256": artifact_set_sha256,
            "artifacts": artifacts,
        }
        self._validate_artifact_snapshot_schema(snapshot)
        return snapshot

    def _verify_artifact_snapshot(self, blueprint: dict[str, Any]) -> dict[str, Any]:
        snapshot = blueprint.get("artifact_snapshot")
        if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 1:
            raise ValueError(
                "manuscript writing is blocked: the approved blueprint has no supported immutable "
                "ART snapshot; create and approve a refreshed blueprint"
            )
        self._validate_artifact_snapshot_schema(snapshot)
        artifacts = snapshot.get("artifacts")
        if (
            not isinstance(artifacts, list)
            or snapshot.get("artifact_count") != len(artifacts)
            or snapshot.get("artifact_set_sha256") != _canonical_sha256(artifacts)
        ):
            raise ValueError("approved blueprint ART snapshot is incomplete or its integrity hash is invalid")
        artifact_ids = [item.get("artifact_id") for item in artifacts if isinstance(item, dict)]
        if len(artifact_ids) != len(artifacts) or len(artifact_ids) != len(set(artifact_ids)):
            raise ValueError("approved blueprint ART snapshot contains invalid or duplicate artifact IDs")
        proposal = blueprint.get("proposal", {})
        selected = proposal.get("author_selected_artifact_ids", [])
        if (
            set(artifact_ids) != set(proposal.get("registered_artifact_ids", []))
            or any(
                item.get("selected_for_manuscript") is not (item.get("artifact_id") in set(selected))
                for item in artifacts
            )
        ):
            raise ValueError("approved blueprint ART snapshot does not match its declared asset selection")
        current = self._capture_artifact_snapshot(set(selected))
        if (
            current["artifact_set_sha256"] != snapshot["artifact_set_sha256"]
            or current["artifacts"] != artifacts
        ):
            raise ValueError(
                "manuscript writing is blocked: an ART registry record or source file changed since "
                "the blueprint was proposed; create and approve a refreshed blueprint"
            )
        return snapshot

    def _record_paths(self) -> list[Path]:
        if not self.records_root.is_dir():
            return []
        return sorted(self.records_root.glob("MBP-*.json"))

    def _read_events(self, blueprint_id: str) -> list[dict[str, Any]]:
        if not self.events_root.is_dir():
            return []
        events = []
        for path in self.events_root.glob("BPE-*.json"):
            event = _read_json(path)
            if event.get("blueprint_id") == blueprint_id:
                events.append(event)
        return sorted(events, key=lambda item: (item["recorded_at"], item["event_id"]))

    @staticmethod
    def _current_status(record: dict[str, Any], events: list[dict[str, Any]]) -> str:
        status = "pending_author_approval"
        for event in events:
            status = event.get("new_status", status)
        return status

    def _validate_references(self, payload: dict[str, Any], registered: set[str]) -> None:
        declared = payload.get("registered_artifact_ids")
        if not isinstance(declared, list) or set(declared) != registered or len(declared) != len(set(declared)):
            missing = sorted(registered - set(declared or []))
            unknown = sorted(set(declared or []) - registered)
            raise ValueError(
                "registered_artifact_ids must exactly match the project registry; "
                f"missing={missing}, unknown={unknown}"
            )

        selected = payload.get("author_selected_artifact_ids")
        if not isinstance(selected, list) or not selected or len(selected) != len(set(selected)):
            raise ValueError("author_selected_artifact_ids must be a non-empty unique array")
        if not set(selected).issubset(registered):
            raise ValueError("author_selected_artifact_ids must refer only to registered artifacts")

        assignments = payload.get("artifact_assignments")
        if not isinstance(assignments, list):
            raise ValueError("artifact_assignments must be an array")
        assigned = [item.get("artifact_id") for item in assignments if isinstance(item, dict)]
        if len(assigned) != len(assignments) or len(assigned) != len(set(assigned)):
            raise ValueError("each artifact must have exactly one unique artifact assignment")
        if set(assigned) != registered:
            raise ValueError(
                "every registered artifact must be assigned or explicitly marked unassigned; "
                f"missing={sorted(registered - set(assigned))}, unknown={sorted(set(assigned) - registered)}"
            )
        unselected_roles = {
            item["artifact_id"]: item["proposed_role"]
            for item in assignments
            if item["artifact_id"] not in set(selected)
        }
        incorrectly_assigned = sorted(
            artifact_id for artifact_id, role in unselected_roles.items() if role != "unassigned"
        )
        if incorrectly_assigned:
            raise ValueError(
                "artifacts outside author_selected_artifact_ids must remain unassigned for this manuscript; "
                f"found={incorrectly_assigned}"
            )

        def visit(value: Any, key: str = "") -> None:
            if isinstance(value, dict):
                for child_key, child in value.items():
                    visit(child, child_key)
            elif isinstance(value, list):
                for child in value:
                    visit(child, key)
            elif isinstance(value, str) and (key == "artifact_id" or key.endswith("_artifact_ids")):
                if value not in registered:
                    raise ValueError(f"blueprint references an unregistered artifact ID: {value}")

        visit(payload)

    def _validate_payload(self, payload: Any) -> None:
        if not isinstance(payload, dict):
            raise ValueError("blueprint proposal must be a JSON object")
        missing = sorted(REQUIRED_FIELDS - set(payload))
        if missing:
            raise ValueError(f"blueprint proposal is missing required fields: {missing}")
        for field in ("working_title", "research_question", "research_gap", "proposed_thesis"):
            if not isinstance(payload[field], str) or not payload[field].strip():
                raise ValueError(f"{field} must be a non-empty string")
        for field in (
            "registered_artifact_ids", "author_selected_artifact_ids", "narrative_arc", "potential_contributions", "artifact_assignments",
            "methods_map", "figure_plan", "paper_outline", "unassigned_artifact_ids",
            "open_questions", "limitations",
        ):
            if not isinstance(payload.get(field), list):
                raise ValueError(f"{field} must be an array")
        if not payload["narrative_arc"]:
            raise ValueError("narrative_arc must contain at least one proposed reasoning step")
        if not payload["paper_outline"]:
            raise ValueError("paper_outline must contain at least one proposed section")
        if not set(payload["unassigned_artifact_ids"]).issubset(
            {item.get("artifact_id") for item in payload["artifact_assignments"] if isinstance(item, dict)}
        ):
            raise ValueError("unassigned_artifact_ids must refer to listed artifact assignments")
        declared_unassigned = set(payload["unassigned_artifact_ids"])
        role_unassigned = {
            item.get("artifact_id")
            for item in payload["artifact_assignments"]
            if isinstance(item, dict) and item.get("proposed_role") == "unassigned"
        }
        if declared_unassigned != role_unassigned:
            raise ValueError(
                "unassigned_artifact_ids must exactly match assignments whose proposed_role is 'unassigned'"
            )
        for item in payload["artifact_assignments"]:
            if not isinstance(item, dict):
                raise ValueError("each artifact assignment must be an object")
            for key in ("artifact_id", "asset_kind", "proposed_role", "rationale", "confidence"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise ValueError(f"each artifact assignment requires non-empty {key}")
            if item["confidence"] not in CONFIDENCE:
                raise ValueError(f"unsupported artifact-assignment confidence: {item['confidence']}")
        for contribution in payload["potential_contributions"]:
            if not isinstance(contribution, dict) or not contribution.get("statement"):
                raise ValueError("each potential contribution requires a statement")
            if contribution.get("status") not in {
                "candidate", "supported_by_supplied_evidence",
                "requires_literature_verification", "not_supported",
            }:
                raise ValueError("each potential contribution requires a valid status")
        for figure in payload["figure_plan"]:
            if not isinstance(figure, dict):
                raise ValueError("each figure plan must be an object")
            for key in ("figure_id", "working_title", "key_message", "status", "confidence"):
                if not isinstance(figure.get(key), str) or not figure[key].strip():
                    raise ValueError(f"each figure plan requires non-empty {key}")
            if figure["confidence"] not in CONFIDENCE:
                raise ValueError(f"unsupported figure-plan confidence: {figure['confidence']}")

    def propose(self, proposal_file: str | Path) -> dict[str, Any]:
        supplied = Path(proposal_file).expanduser()
        if not supplied.is_absolute():
            supplied = self.project_root / supplied
        path = supplied.resolve()
        try:
            path.relative_to(self.project_root)
        except ValueError as exc:
            raise ValueError("blueprint proposal file must be inside the project root") from exc
        if not path.is_file():
            raise FileNotFoundError(path)
        payload = _read_json(path)
        self._validate_payload(payload)
        registered = self._registered_artifact_ids()
        self._validate_references(payload, registered)
        artifact_snapshot = self._capture_artifact_snapshot(
            set(payload["author_selected_artifact_ids"])
        )

        previous = self.latest()
        version = 1 if previous is None else int(previous["blueprint_version"]) + 1
        blueprint_id = _new_id("MBP")
        record = {
            "blueprint_id": blueprint_id,
            "blueprint_version": version,
            "created_at": _now(),
            "approval_status_at_creation": "pending_author_approval",
            "supersedes_blueprint_id": previous["blueprint_id"] if previous else None,
            "artifact_snapshot": artifact_snapshot,
            "proposal_source": {
                "relative_path": path.relative_to(self.project_root).as_posix(),
                "size_bytes": path.stat().st_size,
                "sha256": _sha256(path),
            },
            "proposal": payload,
        }
        _write_json_new(self.records_root / f"{blueprint_id}.json", record)
        self._append_event(
            blueprint_id,
            event_type="blueprint_proposed",
            new_status="pending_author_approval",
            decided_by="agent",
            reason="A new immutable manuscript blueprint proposal was recorded.",
        )
        return self.show(blueprint_id)

    def _append_event(
        self,
        blueprint_id: str,
        *,
        event_type: str,
        new_status: str,
        decided_by: str,
        reason: str,
    ) -> dict[str, Any]:
        event = {
            "event_id": _new_id("BPE"),
            "event_type": event_type,
            "blueprint_id": blueprint_id,
            "recorded_at": _now(),
            "new_status": new_status,
            "decided_by": decided_by,
            "reason": reason.strip(),
        }
        _write_json_new(self.events_root / f"{event['event_id']}.json", event)
        return event

    def show(self, blueprint_id: str) -> dict[str, Any]:
        path = self.records_root / f"{blueprint_id}.json"
        if not path.is_file():
            raise FileNotFoundError(f"unknown manuscript blueprint: {blueprint_id}")
        record = _read_json(path)
        events = self._read_events(blueprint_id)
        result = dict(record)
        result["current_approval_status"] = self._current_status(record, events)
        result["event_history"] = events
        return result

    def list(self) -> list[dict[str, Any]]:
        records = [self.show(path.stem) for path in self._record_paths()]
        return sorted(records, key=lambda item: item["blueprint_version"], reverse=True)

    def latest(self) -> dict[str, Any] | None:
        records = self.list()
        return records[0] if records else None

    def approve(
        self,
        blueprint_id: str,
        *,
        decided_by: str,
        author_approval: bool,
        reason: str,
    ) -> dict[str, Any]:
        if decided_by != "author" or not author_approval:
            raise PermissionError("blueprint approval must be an explicit author decision")
        if not reason or not reason.strip():
            raise ValueError("an approval reason is required")
        latest = self.latest()
        if latest is None or latest["blueprint_id"] != blueprint_id:
            raise ValueError("only the newest manuscript blueprint can be approved")
        current = self.show(blueprint_id)
        if current["current_approval_status"] != "pending_author_approval":
            raise ValueError(
                f"blueprint cannot be approved from status {current['current_approval_status']}"
            )
        self._verify_artifact_snapshot(current)
        self._append_event(
            blueprint_id,
            event_type="blueprint_approved",
            new_status="approved",
            decided_by="author",
            reason=reason,
        )
        return self.show(blueprint_id)

    def request_changes(
        self,
        blueprint_id: str,
        *,
        decided_by: str,
        author_approval: bool,
        reason: str,
    ) -> dict[str, Any]:
        if decided_by != "author" or not author_approval:
            raise PermissionError("blueprint change requests must be explicit author decisions")
        if not reason or not reason.strip():
            raise ValueError("a change-request reason is required")
        latest = self.latest()
        if latest is None or latest["blueprint_id"] != blueprint_id:
            raise ValueError("only the newest manuscript blueprint can receive a decision")
        current = self.show(blueprint_id)
        if current["current_approval_status"] != "pending_author_approval":
            raise ValueError(
                f"blueprint cannot receive change requests from status {current['current_approval_status']}"
            )
        self._append_event(
            blueprint_id,
            event_type="blueprint_changes_requested",
            new_status="changes_requested",
            decided_by="author",
            reason=reason,
        )
        return self.show(blueprint_id)

    def require_approved(self) -> dict[str, Any]:
        latest = self.latest()
        if latest is None:
            raise ValueError(
                "manuscript writing is blocked: no manuscript blueprint exists; "
                "propose a blueprint and obtain author approval first"
            )
        if latest["current_approval_status"] != "approved":
            raise ValueError(
                "manuscript writing is blocked: the newest blueprint is "
                f"{latest['current_approval_status']}; obtain author approval first"
            )

        current_artifact_ids = self._registered_artifact_ids()
        planned_artifact_ids = set(latest["proposal"].get("registered_artifact_ids", []))
        if current_artifact_ids != planned_artifact_ids:
            raise ValueError(
                "manuscript writing is blocked: the registered artifact set has changed since "
                "the newest blueprint was proposed; create and approve a refreshed blueprint "
                f"(new artifacts={sorted(current_artifact_ids - planned_artifact_ids)}, "
                f"no longer registered={sorted(planned_artifact_ids - current_artifact_ids)})"
            )
        self._verify_artifact_snapshot(latest)
        return latest


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage author-approved manuscript blueprints.")
    sub = parser.add_subparsers(dest="command", required=True)

    propose = sub.add_parser("propose", help="Record a new immutable blueprint proposal from a JSON file.")
    propose.add_argument("--project-root", required=True, type=Path)
    propose.add_argument("--file", required=True, type=Path)

    show = sub.add_parser("show", help="Show a blueprint and its approval history.")
    show.add_argument("--project-root", required=True, type=Path)
    show.add_argument("--blueprint-id", required=True)

    listing = sub.add_parser("list", help="List blueprint versions, newest first.")
    listing.add_argument("--project-root", required=True, type=Path)

    status = sub.add_parser("status", help="Show the current blueprint and writing-gate status.")
    status.add_argument("--project-root", required=True, type=Path)

    approve = sub.add_parser("approve", help="Record explicit author approval.")
    approve.add_argument("--project-root", required=True, type=Path)
    approve.add_argument("--blueprint-id", required=True)
    approve.add_argument("--decided-by", required=True, choices=["author"])
    approve.add_argument("--author-approval", action="store_true")
    approve.add_argument("--reason", required=True)

    changes = sub.add_parser("request-changes", help="Record an author request to revise the proposal.")
    changes.add_argument("--project-root", required=True, type=Path)
    changes.add_argument("--blueprint-id", required=True)
    changes.add_argument("--decided-by", required=True, choices=["author"])
    changes.add_argument("--author-approval", action="store_true")
    changes.add_argument("--reason", required=True)

    args = parser.parse_args()
    manager = BlueprintManager(args.project_root)
    if args.command == "propose":
        result = manager.propose(args.file)
    elif args.command == "show":
        result = manager.show(args.blueprint_id)
    elif args.command == "list":
        result = manager.list()
    elif args.command == "status":
        latest = manager.latest()
        result = latest or {"current_approval_status": "not_created", "writing_allowed": False}
        if latest:
            try:
                manager.require_approved()
                result["writing_allowed"] = True
                result["writing_gate_reason"] = "latest blueprint is approved and covers the current artifact registry"
            except ValueError as exc:
                result["writing_allowed"] = False
                result["writing_gate_reason"] = str(exc)
    elif args.command == "approve":
        result = manager.approve(
            args.blueprint_id,
            decided_by=args.decided_by,
            author_approval=args.author_approval,
            reason=args.reason,
        )
    else:
        result = manager.request_changes(
            args.blueprint_id,
            decided_by=args.decided_by,
            author_approval=args.author_approval,
            reason=args.reason,
        )
    _print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
