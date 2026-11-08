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
    "submission_preparation", "full_project_review", "other",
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


MANUSCRIPT_DOCUMENT_CLASSES = {
    "full_manuscript", "manuscript_fragment", "academic_section",
    "figure_and_caption", "table_and_caption", "supporting_information",
}
MANUSCRIPT_ARTICLE_TYPES = {
    "original_research", "review", "systematic_review_meta_analysis",
    "methods_protocol_resource", "short_communication", "perspective_commentary",
    "case_report", "other", "unknown",
}
MANUSCRIPT_COMPONENTS = {
    "title", "author_block", "abstract", "keywords", "introduction",
    "materials_and_methods", "results", "discussion", "conclusions", "references",
    "figure_and_caption", "table_and_caption", "equations", "declarations",
    "supporting_information", "appendix", "other_academic_component",
}


def _validate_manuscript_output_contract(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("manuscript_output_contract must be an object")
    allowed_keys = {
        "document_class", "article_type", "requested_components", "explicit_exclusions",
        "journal_profile", "no_unrequested_components", "no_internal_production_or_audit_material",
    }
    unknown = set(value) - allowed_keys
    if unknown:
        raise ValueError(f"unsupported manuscript output contract fields: {sorted(unknown)}")
    document_class = value.get("document_class")
    if document_class not in MANUSCRIPT_DOCUMENT_CLASSES:
        raise ValueError(f"unsupported manuscript document_class: {document_class!r}")
    article_type = value.get("article_type", "unknown")
    if article_type not in MANUSCRIPT_ARTICLE_TYPES:
        raise ValueError(f"unsupported manuscript article_type: {article_type!r}")
    components = value.get("requested_components", [])
    if not isinstance(components, list) or not components:
        raise ValueError("manuscript_output_contract requires at least one requested_component")
    if (
        any(not isinstance(item, str) for item in components)
        or len(components) != len(set(components))
        or any(item not in MANUSCRIPT_COMPONENTS for item in components)
    ):
        raise ValueError("manuscript_output_contract contains duplicate or unsupported requested_components")
    if document_class == "figure_and_caption" and "figure_and_caption" not in components:
        raise ValueError("figure_and_caption document_class requires the figure_and_caption component")
    if document_class == "table_and_caption" and "table_and_caption" not in components:
        raise ValueError("table_and_caption document_class requires the table_and_caption component")
    exclusions = value.get("explicit_exclusions", [])
    if not isinstance(exclusions, list) or any(not isinstance(item, str) for item in exclusions):
        raise ValueError("explicit_exclusions must be an array of strings")
    if value.get("no_unrequested_components", True) is not True:
        raise ValueError("no_unrequested_components must be true")
    if value.get("no_internal_production_or_audit_material", True) is not True:
        raise ValueError("no_internal_production_or_audit_material must be true")
    journal_profile = value.get("journal_profile")
    if journal_profile is not None and not isinstance(journal_profile, str):
        raise ValueError("journal_profile must be a string or null")
    return {
        "document_class": document_class,
        "article_type": article_type,
        "requested_components": components,
        "explicit_exclusions": exclusions,
        "journal_profile": journal_profile,
        "no_unrequested_components": True,
        "no_internal_production_or_audit_material": True,
    }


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
        for label, relative in (
            ("artifacts", "artifacts"),
            ("decisions", "decisions"),
            ("events", "events"),
            ("computational_runs", "computations/runs"),
            ("computational_run_events", "computations/events"),
        ):
            folder = root / relative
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
            "note": note,
            "snapshot_scope": (
                "manifest hash, explicitly supplied manuscript-file hashes, registered artifact IDs, "
                "data-registry fingerprint and dependency-log fingerprint"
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
        manuscript_output_contract: dict[str, Any] | None = None,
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
        manuscript_output_contract = _validate_manuscript_output_contract(
            manuscript_output_contract
        )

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
            },
            "expected_outputs": list(expected_outputs),
            "constraints": list(constraints),
            **(
                {"manuscript_output_contract": manuscript_output_contract}
                if manuscript_output_contract is not None else {}
            ),
            "dependency_impact": [],
            "changed_artifact_ids": [],
            "stale_artifact_ids": [],
            "changed_node_ids": [],
            "stale_node_ids": [],
            "registered_run_ids": [],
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
                "changed_node_ids", "stale_node_ids", "registered_run_ids",
                "dependency_impact", "open_items", "output_paths",
            ):
                if key in event:
                    effective[key] = event[key]
        return effective

    def record_dependency_reconciliation(
        self,
        request_id: str,
        *,
        reason: str,
        changed_artifact_ids: Iterable[str],
        stale_artifact_ids: Iterable[str],
        changed_node_ids: Iterable[str],
        stale_node_ids: Iterable[str],
        dependency_impact: Iterable[str],
        registered_run_ids: Iterable[str],
        output_paths: Iterable[str],
    ) -> dict[str, Any]:
        """Append the verified dependency integration result without changing CR status."""
        if not reason or not reason.strip():
            raise ValueError("dependency reconciliation requires a non-empty reason")
        current = self.get_change_request(request_id)
        normalized: dict[str, list[str]] = {}
        for key, values in (
            ("changed_artifact_ids", changed_artifact_ids),
            ("stale_artifact_ids", stale_artifact_ids),
            ("changed_node_ids", changed_node_ids),
            ("stale_node_ids", stale_node_ids),
            ("dependency_impact", dependency_impact),
            ("registered_run_ids", registered_run_ids),
            ("output_paths", output_paths),
        ):
            items = list(values)
            if any(not isinstance(item, str) or not item for item in items):
                raise ValueError(f"{key} must contain only non-empty strings")
            if len(items) != len(set(items)):
                raise ValueError(f"{key} must not contain duplicates")
            normalized[key] = sorted(items)
        prior = [
            event for event in current.get("event_history", [])
            if event.get("event_type") == "change_request_dependency_reconciliation_recorded"
        ]
        if prior:
            latest = prior[-1]
            if any(latest.get(key) != value for key, value in normalized.items()):
                raise ValueError("a different dependency reconciliation is already recorded for this Change Request")
            return current
        event = {
            "event_id": _new_id("EVT"),
            "event_type": "change_request_dependency_reconciliation_recorded",
            "request_id": request_id,
            "recorded_at": utc_now(),
            "reason": reason.strip(),
            **normalized,
        }
        _write_json_new(self.request_events_root / f"{event['event_id']}.json", event)
        return self.get_change_request(request_id)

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
    create.add_argument("--request-id")
    create.add_argument(
        "--document-class",
        choices=sorted(MANUSCRIPT_DOCUMENT_CLASSES),
        help="Declare the academic-paper DOCX output class.",
    )
    create.add_argument(
        "--article-type", choices=sorted(MANUSCRIPT_ARTICLE_TYPES), default="unknown"
    )
    create.add_argument(
        "--manuscript-component", action="append", choices=sorted(MANUSCRIPT_COMPONENTS), default=[]
    )
    create.add_argument("--exclude-manuscript-component", action="append", default=[])
    create.add_argument("--journal-profile")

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
    if args.command == "create":
        has_contract_options = bool(
            args.manuscript_component or args.exclude_manuscript_component
            or args.journal_profile or args.article_type != "unknown"
        )
        if args.document_class and not args.manuscript_component:
            parser.error("--document-class requires at least one --manuscript-component")
        if not args.document_class and has_contract_options:
            parser.error("manuscript output options require --document-class")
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
            manuscript_output_contract=(
                {
                    "document_class": args.document_class,
                    "article_type": args.article_type,
                    "requested_components": args.manuscript_component,
                    "explicit_exclusions": args.exclude_manuscript_component,
                    "journal_profile": args.journal_profile,
                    "no_unrequested_components": True,
                    "no_internal_production_or_audit_material": True,
                }
                if args.document_class else None
            ),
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
