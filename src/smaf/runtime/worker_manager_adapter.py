"""Visible Worker Manager dispatch preview; deliberately does not start workers."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import jsonschema

from smaf.runtime.bridge import SMAFBridge
from smaf.runtime.workflow import WorkflowError, WorkflowManager

SCHEMA_VERSION = "1.0"
ROLES = {"worker_a", "worker_b", "worker_c"}
STRATEGIES = {"new", "reuse", "fork"}
SHA256 = re.compile(r"^[a-f0-9]{64}$")
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class DispatchPreviewError(ValueError):
    """A Worker Manager dispatch preview is invalid."""


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _schema() -> dict[str, Any]:
    path = Path(__file__).resolve().parents[3] / "schemas" / "worker_manager_dispatch_plan.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _validate(plan: dict[str, Any]) -> None:
    jsonschema.Draft202012Validator(
        _schema(), format_checker=jsonschema.FormatChecker()
    ).validate(plan)


def build_dispatch_preview(
    project_root: str | Path,
    handoff_id: str,
    *,
    selected_model_id: str,
    active_model_ids: list[str],
    model_inventory_sha256: str,
    model_inventory_inspected_at: str,
    session_strategy: str,
    session_id: str | None = None,
    parent_session_id: str | None = None,
) -> dict[str, Any]:
    """Validate the current Worker handoff and save an awaiting-author-confirmation preview."""
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    if not isinstance(handoff_id, str) or not handoff_id.startswith("HND-") or not SAFE_ID.fullmatch(handoff_id):
        raise DispatchPreviewError(f"invalid handoff ID: {handoff_id!r}")
    if not isinstance(selected_model_id, str) or not selected_model_id.strip():
        raise DispatchPreviewError("selected_model_id must be non-empty")
    if (
        not isinstance(active_model_ids, list) or not active_model_ids
        or any(not isinstance(x, str) or not x.strip() for x in active_model_ids)
        or len(active_model_ids) != len(set(active_model_ids))
    ):
        raise DispatchPreviewError("active_model_ids must be a non-empty unique list from opencode_go_inspect")
    if selected_model_id not in active_model_ids:
        raise DispatchPreviewError(f"selected model {selected_model_id!r} is not in the inspected active-model list")
    if not isinstance(model_inventory_sha256, str) or not SHA256.fullmatch(model_inventory_sha256):
        raise DispatchPreviewError("model_inventory_sha256 must be a lowercase SHA-256 digest")
    if not isinstance(model_inventory_inspected_at, str) or not model_inventory_inspected_at.strip():
        raise DispatchPreviewError("model_inventory_inspected_at is required")
    try:
        inspected = datetime.fromisoformat(model_inventory_inspected_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DispatchPreviewError("model inventory inspection time must be ISO 8601") from exc
    if inspected.tzinfo is None:
        raise DispatchPreviewError("model inventory inspection time must include a timezone")
    if session_strategy not in STRATEGIES:
        raise DispatchPreviewError(f"session_strategy must be one of {sorted(STRATEGIES)}")
    if session_strategy == "new" and (session_id or parent_session_id):
        raise DispatchPreviewError("new strategy must not include an existing session ID")
    if session_strategy == "reuse" and (not session_id or parent_session_id):
        raise DispatchPreviewError("reuse strategy requires session_id only")
    if session_strategy == "fork" and (not parent_session_id or session_id):
        raise DispatchPreviewError("fork strategy requires parent_session_id only")

    bridge = SMAFBridge(root)
    packet = bridge._load_handoff(handoff_id)
    role = packet.get("target")
    if role not in ROLES or packet.get("execution_lane") != "model_worker":
        raise DispatchPreviewError("handoff is not a Worker A/B/C model_worker handoff")
    routing = packet.get("routing")
    if (
        not isinstance(routing, dict)
        or routing.get("worker_manager_required") is not True
        or routing.get("scheduler_owner") != "existing_worker_manager"
    ):
        raise DispatchPreviewError("handoff is not assigned to the existing Worker Manager")
    workflow = packet.get("workflow")
    request_id = packet.get("request_id")
    if not isinstance(workflow, dict) or not isinstance(request_id, str):
        raise DispatchPreviewError("handoff is missing workflow/request binding")
    stage_id = workflow.get("stage_id")
    if not isinstance(stage_id, str):
        raise DispatchPreviewError("handoff workflow stage ID is missing")

    manager = WorkflowManager(root)
    manager.assert_handoff_current(request_id, stage_id=stage_id, handoff_id=handoff_id)
    status = manager.status(request_id)
    stage = status.get("current_stage")
    if (
        not isinstance(stage, dict) or stage.get("id") != stage_id
        or stage.get("actor") != role or stage.get("mode") != "agent"
        or stage.get("status") != "in_progress"
    ):
        raise WorkflowError("preview does not match the active registered Worker stage")

    handoff_relative = f"tasks/handoffs/requests/{handoff_id}.json"
    handoff_path = root / handoff_relative
    if handoff_path.is_symlink() or not handoff_path.is_file():
        raise DispatchPreviewError("prepared handoff packet is missing or unsafe")
    handoff_bytes = handoff_path.read_bytes()
    if json.loads(handoff_bytes) != packet:
        raise DispatchPreviewError("prepared handoff packet changed during preview")

    plan_id = f"WDP-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid.uuid4().hex[:8]}"
    plan = {
        "schema_version": SCHEMA_VERSION,
        "plan_id": plan_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "AWAITING_EXPLICIT_AUTHOR_CONFIRMATION",
        "start_authorized": False,
        "automatic_start_permitted": False,
        "project_root": str(root),
        "request_id": request_id,
        "workflow_run_id": status["workflow_run_id"],
        "workflow_id": status["workflow_id"],
        "stage_id": stage_id,
        "handoff_id": handoff_id,
        "handoff_relative_path": handoff_relative,
        "handoff_sha256": _hash(handoff_bytes),
        "worker_role": role,
        "execution_lane": "model_worker",
        "scheduler_owner": "existing_worker_manager",
        "model_selection": {
            "selected_model_id": selected_model_id,
            "inventory_source": "opencode_go_inspect",
            "inventory_inspected_at": inspected.isoformat(),
            "inventory_sha256": model_inventory_sha256,
            "active_model_ids": sorted(active_model_ids),
        },
        "session": {
            "strategy": session_strategy,
            "session_id": session_id,
            "parent_session_id": parent_session_id,
        },
        "author_confirmation": {
            "required": True,
            "decision": "pending",
            "instruction": "Display project, role, model, session strategy and handoff summary; obtain explicit author confirmation before starting the existing Worker Manager.",
        },
        "execution_metadata": {
            "job_id": None,
            "session_id": None,
            "model_id": None,
            "state": "NOT_STARTED",
            "token_usage": None,
        },
    }
    _validate(plan)

    plans_dir = root / "tasks" / "worker_manager" / "dispatch_plans"
    plans_dir.mkdir(parents=True, exist_ok=True)
    cursor = root
    for part in Path("tasks/worker_manager/dispatch_plans").parts:
        cursor /= part
        if cursor.is_symlink():
            raise DispatchPreviewError("dispatch-plan directory must not traverse symlinks")
    plan_path = plans_dir / f"{plan_id}.json"
    with plan_path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        stream.flush()
        import os
        os.fsync(stream.fileno())

    return {
        "plan_id": plan_id,
        "plan_relative_path": plan_path.relative_to(root).as_posix(),
        "plan_sha256": _hash(plan_path.read_bytes()),
        "status": plan["status"],
        "start_authorized": False,
        "project_root": str(root),
        "worker_role": role,
        "selected_model_id": selected_model_id,
        "session_strategy": session_strategy,
        "handoff_id": handoff_id,
        "workflow_run_id": status["workflow_run_id"],
        "instruction": "Show this preview and wait for explicit author confirmation. This command does not start or poll a Worker Manager job.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prepare a visible Worker Manager dispatch preview; never starts a model worker."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    preview = sub.add_parser("preview", help="Validate and save a dispatch preview.")
    preview.add_argument("--project-root", required=True, type=Path)
    preview.add_argument("--handoff-id", required=True)
    preview.add_argument("--model-id", required=True)
    preview.add_argument("--active-model-id", action="append", required=True)
    preview.add_argument("--model-inventory-sha256", required=True)
    preview.add_argument("--model-inventory-inspected-at", required=True)
    preview.add_argument("--session-strategy", required=True, choices=sorted(STRATEGIES))
    preview.add_argument("--session-id")
    preview.add_argument("--parent-session-id")
    args = parser.parse_args()
    try:
        result = build_dispatch_preview(
            args.project_root, args.handoff_id,
            selected_model_id=args.model_id,
            active_model_ids=args.active_model_id,
            model_inventory_sha256=args.model_inventory_sha256,
            model_inventory_inspected_at=args.model_inventory_inspected_at,
            session_strategy=args.session_strategy,
            session_id=args.session_id,
            parent_session_id=args.parent_session_id,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError, jsonschema.ValidationError, WorkflowError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
