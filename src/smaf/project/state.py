"""Append-only project snapshots and scoped Change Request lifecycle management."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

TASK_TYPES = {
    "project_initialization", "register_new_material", "data_triage",
    "data_analysis", "data_comparison", "draft_section", "revise_section",
    "replace_evidence", "update_figure_table", "update_claims",
    "integrate_changes", "manuscript_blueprint", "scientific_review", "journal_compliance",
    "submission_preparation", "full_project_review", "literature_research",
    "reference_audit", "restructure_manuscript", "format_manuscript", "argument_review", "other",
}
REQUEST_STATUSES = {
    "pending", "in_progress", "blocked", "completed",
    "completed_with_open_items", "cancelled",
}
ALLOWED_TRANSITIONS = {
    "pending": {"in_progress", "blocked", "cancelled"},
    "in_progress": {"blocked", "completed", "completed_with_open_items", "cancelled"},
    "blocked": {"in_progress", "cancelled"},
    "completed": set(),
    "completed_with_open_items": set(),
    "cancelled": set(),
}
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:8]}"


def _validate_id(value: str, prefix: str) -> str:
    if not isinstance(value, str) or not value.startswith(prefix) or not ID_PATTERN.fullmatch(value):
        raise ValueError(f"invalid {prefix} identifier: {value!r}")
    return value


def _write_json_new(path: Path, payload: dict[str, Any]) -> None:
    """Create a durable immutable record. Existing records are never overwritten."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_project_file(project_root: Path, supplied: str | Path) -> Path:
    candidate = Path(supplied).expanduser()
    if not candidate.is_absolute():
        candidate = project_root / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(f"project file must be inside the project root: {supplied}") from exc
    if not resolved.is_file():
        raise FileNotFoundError(resolved)
    return resolved


class ProjectState:
    """Persistent state for one manuscript project.

    Snapshots and request records are immutable JSON files. Request lifecycle
    changes are separate append-only events; effective status is reconstructed
    from the original request plus its event history.
    """

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.snapshots_root = self.project_root / "state" / "snapshots"
        self.requests_root = self.project_root / "tasks" / "change_requests" / "records"
        self.request_events_root = self.project_root / "tasks" / "change_requests" / "events"

    def _dependency_fingerprint(self) -> dict[str, Any]:
        root = self.project_root / "state" / "dependencies"
        counts: dict[str, int] = {}
        digest = hashlib.sha256()
        for label, folder in (
            ("nodes", root / "nodes"),
            ("edges", root / "edges"),
            ("events", root / "events"),
        ):
            files = sorted(folder.glob("*.json")) if folder.is_dir() else []
            counts[label] = len(files)
            for path in files:
                digest.update(path.name.encode("utf-8"))
                digest.update(_sha256(path).encode("ascii"))
        return {**counts, "sha256": digest.hexdigest()}

    def _data_registry_fingerprint(self) -> dict[str, Any]:
        root = self.project_root / "data" / "registry"
        counts: dict[str, int] = {}
        digest = hashlib.sha256()
        for label in ("artifacts", "decisions", "events"):
            folder = root / label
            files = sorted(folder.glob("*.json")) if folder.is_dir() else []
            counts[label] = len(files)
            for path in files:
                digest.update(path.name.encode("utf-8"))
                digest.update(_sha256(path).encode("ascii"))
        return {**counts, "sha256": digest.hexdigest()}

    def _literature_registry_fingerprint(self) -> dict[str, Any]:
        root = self.project_root / "literature"
        counts: dict[str, int] = {}
        digest = hashlib.sha256()
        for label in ("searches", "references", "claim_links"):
            folder = root / label
            files = sorted(folder.glob("*.json")) if folder.is_dir() else []
            counts[label] = len(files)
            for path in files:
                digest.update(path.name.encode("utf-8"))
                digest.update(_sha256(path).encode("ascii"))
        return {**counts, "sha256": digest.hexdigest()}

    def create_snapshot(
        self,
        *,
        manuscript_version: str | None = None,
        manuscript_files: Iterable[str | Path] = (),
        note: str | None = None,
    ) -> dict[str, Any]:
        """Capture metadata and hashes; does not copy or modify project files."""
        manifest_candidates = ("project.yaml", "project.yml", "project_manifest.yaml")
        manifest_path = next(
            (self.project_root / name for name in manifest_candidates
             if (self.project_root / name).is_file()),
            None,
        )
        manifest_info = None
        if manifest_path:
            manifest_info = {
                "relative_path": manifest_path.relative_to(self.project_root).as_posix(),
                "sha256": _sha256(manifest_path),
            }

        manuscript_records = []
        for supplied in manuscript_files:
            path = _safe_project_file(self.project_root, supplied)
            manuscript_records.append({
                "relative_path": path.relative_to(self.project_root).as_posix(),
                "size_bytes": path.stat().st_size,
                "sha256": _sha256(path),
            })

        artifact_dir = self.project_root / "data" / "registry" / "artifacts"
        artifact_ids = sorted(
            path.stem for path in artifact_dir.glob("ART-*.json")
        ) if artifact_dir.is_dir() else []
        request_count = len(list(self.requests_root.glob("CR-*.json"))) if self.requests_root.is_dir() else 0

        snapshot = {
            "snapshot_id": _new_id("SNAP"),
            "created_at": utc_now(),
            "project_root_name": self.project_root.name,
            "project_manifest": manifest_info,
            "base_manuscript_version": manuscript_version,
            "manuscript_files": manuscript_records,
            "registered_artifact_ids": artifact_ids,
            "change_request_count_before_snapshot": request_count,
            "dependency_graph": self._dependency_fingerprint(),
            "data_registry": self._data_registry_fingerprint(),
            "literature_registry": self._literature_registry_fingerprint(),
            "note": note,
            "snapshot_scope": (
                "manifest hash, explicitly supplied manuscript-file hashes, registered artifact IDs, "
                "data-registry, literature-registry and dependency-log fingerprints"
            ),
        }
        _write_json_new(self.snapshots_root / f"{snapshot['snapshot_id']}.json", snapshot)
        return snapshot

    def create_change_request(
        self,
        *,
        user_request: str,
        task_type: str = "other",
        scope: dict[str, Any] | None = None,
        expected_outputs: Iterable[str] = (),
        constraints: Iterable[str] = (),
        manuscript_version: str | None = None,
        manuscript_files: Iterable[str | Path] = (),
        mode: str = "incremental",
        recompute_dependents: bool = False,
        explicit_full_scope: bool = False,
        prepare_submission: bool = False,
        run_worker_b: bool = False,
        run_worker_c: bool = False,
        blueprint_policy: str = "auto",
        template_scope: str = "task_minimum",
        selected_source_asset: str | Path | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not user_request or not user_request.strip():
            raise ValueError("user_request must not be empty")
        if task_type not in TASK_TYPES:
            raise ValueError(f"unsupported task_type: {task_type}")
        if mode not in {"incremental", "recompute_dependents", "full_requested_scope"}:
            raise ValueError(f"unsupported execution mode: {mode}")
        if mode == "full_requested_scope" and not explicit_full_scope:
            raise ValueError("full_requested_scope requires explicit_full_scope=true")
        if prepare_submission and task_type != "submission_preparation":
            raise ValueError("prepare_submission is allowed only for submission_preparation tasks")
        if blueprint_policy not in {"auto", "required", "not_required"}:
            raise ValueError("blueprint_policy must be auto, required or not_required")
        allowed_template_scopes = {
            "figure_caption_only", "selected_sections_only", "full_manuscript",
            "artifact_specific", "task_minimum",
        }
        if template_scope not in allowed_template_scopes:
            raise ValueError(
                "template_scope must be one of: " + ", ".join(sorted(allowed_template_scopes))
            )
        if blueprint_policy == "auto":
            # A bounded Figure/section task can start independently. Require an
            # author-approved global plan for substantial story restructuring or
            # an explicitly full-scope first draft. Existing projects can revise
            # locally without repeating whole-paper approval.
            blueprint_policy = (
                "required" if task_type == "restructure_manuscript"
                or (task_type in {"draft_section", "integrate_changes"} and explicit_full_scope)
                else "not_required"
            )

        selected_asset_record = None
        if selected_source_asset is not None:
            asset_path = _safe_project_file(self.project_root, selected_source_asset)
            selected_asset_record = {
                "relative_path": asset_path.relative_to(self.project_root).as_posix(),
                "file_name": asset_path.name,
                "size_bytes": asset_path.stat().st_size,
                "sha256": _sha256(asset_path),
            }

        request_id = request_id or _new_id("CR")
        _validate_id(request_id, "CR-")
        request_path = self.requests_root / f"{request_id}.json"
        if request_path.exists():
            raise FileExistsError(f"Change Request already exists: {request_id}")
        snapshot = self.create_snapshot(
            manuscript_version=manuscript_version,
            manuscript_files=manuscript_files,
            note="Automatically captured when the Change Request was created.",
        )

        supplied_scope = scope or {}
        normalized_scope = {
            "artifact_ids": list(supplied_scope.get("artifact_ids", [])),
            "selected_source_asset": selected_asset_record,
            "analysis_ids": list(supplied_scope.get("analysis_ids", [])),
            "claim_ids": list(supplied_scope.get("claim_ids", [])),
            "figure_table_ids": list(supplied_scope.get("figure_table_ids", [])),
            "manuscript_locations": list(supplied_scope.get("manuscript_locations", [])),
            "explicit_full_scope": bool(explicit_full_scope),
        }
        request = {
            "request_id": request_id,
            "created_at": utc_now(),
            "project_snapshot_id": snapshot["snapshot_id"],
            "base_manuscript_version": manuscript_version or "not_recorded",
            "task_type": task_type,
            "user_request": user_request.strip(),
            "scope": normalized_scope,
            "execution_policy": {
                "mode": mode,
                "recompute_dependents": bool(recompute_dependents),
                "rewrite_unrequested_sections": False,
                "prepare_submission": bool(prepare_submission),
                "run_worker_b": bool(run_worker_b),
                "run_worker_c": bool(run_worker_c),
                "blueprint_policy": blueprint_policy,
                "template_scope": template_scope,
            },
            "expected_outputs": list(expected_outputs),
            "constraints": list(constraints),
            "dependency_impact": [],
            "changed_artifact_ids": [],
            "stale_artifact_ids": [],
            "status": "pending",
            "result_summary": "",
            "open_items": [],
        }
        _write_json_new(request_path, request)
        return request

    def _request_events(self, request_id: str) -> list[dict[str, Any]]:
        _validate_id(request_id, "CR-")
        if not (self.requests_root / f"{request_id}.json").is_file():
            raise FileNotFoundError(f"unknown Change Request: {request_id}")
        events = []
        for path in self.request_events_root.glob("EVT-*.json"):
            item = _read_json(path)
            if item.get("request_id") == request_id:
                events.append(item)
        return sorted(events, key=lambda item: (item["recorded_at"], item["event_id"]))

    def get_change_request(self, request_id: str) -> dict[str, Any]:
        _validate_id(request_id, "CR-")
        path = self.requests_root / f"{request_id}.json"
        if not path.is_file():
            raise FileNotFoundError(f"unknown Change Request: {request_id}")
        request = _read_json(path)
        events = self._request_events(request_id)
        effective = dict(request)
        effective["event_history"] = events
        for event in events:
            if "new_status" in event:
                effective["status"] = event["new_status"]
            for key in (
                "result_summary", "changed_artifact_ids", "stale_artifact_ids",
                "dependency_impact", "open_items", "output_paths",
            ):
                if key in event:
                    effective[key] = event[key]
        return effective

    def transition_change_request(
        self,
        request_id: str,
        *,
        new_status: str,
        reason: str,
        result_summary: str | None = None,
        changed_artifact_ids: Iterable[str] = (),
        stale_artifact_ids: Iterable[str] = (),
        dependency_impact: Iterable[str] = (),
        open_items: Iterable[str] = (),
        output_paths: Iterable[str] = (),
    ) -> dict[str, Any]:
        if new_status not in REQUEST_STATUSES:
            raise ValueError(f"unsupported request status: {new_status}")
        if not reason or not reason.strip():
            raise ValueError("a non-empty transition reason is required")
        current = self.get_change_request(request_id)
        previous = current["status"]
        if new_status not in ALLOWED_TRANSITIONS[previous]:
            raise ValueError(f"invalid Change Request transition: {previous} -> {new_status}")
        event = {
            "event_id": _new_id("EVT"),
            "event_type": "change_request_status_changed",
            "request_id": request_id,
            "recorded_at": utc_now(),
            "previous_status": previous,
            "new_status": new_status,
            "reason": reason.strip(),
        }
        optional = {
            "result_summary": result_summary,
            "changed_artifact_ids": list(changed_artifact_ids),
            "stale_artifact_ids": list(stale_artifact_ids),
            "dependency_impact": list(dependency_impact),
            "open_items": list(open_items),
            "output_paths": list(output_paths),
        }
        event.update({key: value for key, value in optional.items() if value is not None})
        _write_json_new(self.request_events_root / f"{event['event_id']}.json", event)
        return self.get_change_request(request_id)

    def list_change_requests(self) -> list[dict[str, Any]]:
        requests = [
            self.get_change_request(path.stem)
            for path in self.requests_root.glob("CR-*.json")
        ] if self.requests_root.is_dir() else []
        return sorted(requests, key=lambda item: item["created_at"], reverse=True)


def _json_print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage append-only SMAF project snapshots and Change Requests.")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="Create a scoped Change Request and base snapshot.")
    create.add_argument("--project-root", required=True, type=Path)
    create.add_argument("--request", required=True)
    create.add_argument("--task-type", choices=sorted(TASK_TYPES), default="other")
    create.add_argument("--manuscript-version")
    create.add_argument("--manuscript-file", action="append", default=[])
    create.add_argument(
        "--source-asset",
        help="Exact project-relative source asset selected for this task; its path, size and SHA-256 are pinned.",
    )
    create.add_argument("--artifact-id", action="append", default=[])
    create.add_argument("--analysis-id", action="append", default=[])
    create.add_argument("--claim-id", action="append", default=[])
    create.add_argument("--figure-table-id", action="append", default=[])
    create.add_argument("--location", action="append", default=[])
    create.add_argument("--expect", action="append", default=[])
    create.add_argument("--constraint", action="append", default=[])
    create.add_argument("--mode", choices=["incremental", "recompute_dependents", "full_requested_scope"], default="incremental")
    create.add_argument("--recompute-dependents", action="store_true")
    create.add_argument("--explicit-full-scope", action="store_true")
    create.add_argument("--prepare-submission", action="store_true")
    create.add_argument("--run-worker-b", action="store_true")
    create.add_argument("--run-worker-c", action="store_true")
    create.add_argument("--blueprint-policy", choices=["auto", "required", "not_required"], default="auto")
    create.add_argument(
        "--template-scope",
        choices=[
            "figure_caption_only", "selected_sections_only", "full_manuscript",
            "artifact_specific", "task_minimum",
        ],
        default="task_minimum",
        help="Load only the template scope needed for this task; full_manuscript is opt-in.",
    )
    create.add_argument("--request-id")

    show = sub.add_parser("show", help="Show a request and its reconstructed event history.")
    show.add_argument("--project-root", required=True, type=Path)
    show.add_argument("--request-id", required=True)

    listing = sub.add_parser("list", help="List requests, newest first.")
    listing.add_argument("--project-root", required=True, type=Path)

    transition = sub.add_parser("transition", help="Append a request lifecycle event.")
    transition.add_argument("--project-root", required=True, type=Path)
    transition.add_argument("--request-id", required=True)
    transition.add_argument("--to", required=True, choices=sorted(REQUEST_STATUSES))
    transition.add_argument("--reason", required=True)
    transition.add_argument("--result-summary")
    transition.add_argument("--changed-id", action="append", default=[])
    transition.add_argument("--stale-id", action="append", default=[])
    transition.add_argument("--impact", action="append", default=[])
    transition.add_argument("--open-item", action="append", default=[])
    transition.add_argument("--output", action="append", default=[])

    snapshot = sub.add_parser("snapshot", help="Create a metadata snapshot without starting a request.")
    snapshot.add_argument("--project-root", required=True, type=Path)
    snapshot.add_argument("--manuscript-version")
    snapshot.add_argument("--manuscript-file", action="append", default=[])
    snapshot.add_argument("--note")

    args = parser.parse_args()
    manager = ProjectState(args.project_root)
    if args.command == "create":
        result = manager.create_change_request(
            user_request=args.request,
            task_type=args.task_type,
            scope={
                "artifact_ids": args.artifact_id,
                "analysis_ids": args.analysis_id,
                "claim_ids": args.claim_id,
                "figure_table_ids": args.figure_table_id,
                "manuscript_locations": args.location,
            },
            expected_outputs=args.expect,
            constraints=args.constraint,
            manuscript_version=args.manuscript_version,
            manuscript_files=args.manuscript_file,
            mode=args.mode,
            recompute_dependents=args.recompute_dependents,
            explicit_full_scope=args.explicit_full_scope,
            prepare_submission=args.prepare_submission,
            run_worker_b=args.run_worker_b,
            run_worker_c=args.run_worker_c,
            blueprint_policy=args.blueprint_policy,
            template_scope=args.template_scope,
            selected_source_asset=args.source_asset,
            request_id=args.request_id,
        )
    elif args.command == "show":
        result = manager.get_change_request(args.request_id)
    elif args.command == "list":
        result = manager.list_change_requests()
    elif args.command == "transition":
        result = manager.transition_change_request(
            args.request_id,
            new_status=args.to,
            reason=args.reason,
            result_summary=args.result_summary,
            changed_artifact_ids=args.changed_id,
            stale_artifact_ids=args.stale_id,
            dependency_impact=args.impact,
            open_items=args.open_item,
            output_paths=args.output,
        )
    else:
        result = manager.create_snapshot(
            manuscript_version=args.manuscript_version,
            manuscript_files=args.manuscript_file,
            note=args.note,
        )
    _json_print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
