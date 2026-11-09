"""Visible Worker Manager dispatch preview; deliberately does not start workers."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import sysconfig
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
REQUEST_ID_PATTERN = re.compile(r"^CR-[A-Za-z0-9._-]+$")


class DispatchPreviewError(ValueError):
    """A Worker Manager dispatch preview is invalid."""


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _schema_path(schema_name: str) -> Path:
    """Locate source-checkout or wheel-installed SMAF data-file schemas."""
    source_path = Path(__file__).resolve().parents[3] / "schemas" / schema_name
    if source_path.is_file():
        return source_path
    installed_path = (
        Path(sysconfig.get_path("data")) / "share" / "smaf" / "schemas" / schema_name
    )
    if installed_path.is_file():
        return installed_path
    raise FileNotFoundError(
        f"SMAF schema {schema_name!r} is unavailable; install the complete distribution "
        "or run from a source checkout containing schemas/."
    )


def _schema() -> dict[str, Any]:
    return json.loads(_schema_path("worker_manager_dispatch_plan.schema.json").read_text(encoding="utf-8"))


def _validate(plan: dict[str, Any]) -> None:
    try:
        jsonschema.Draft202012Validator(
            _schema(), format_checker=jsonschema.FormatChecker()
        ).validate(plan)
    except jsonschema.ValidationError as exc:
        raise DispatchPreviewError(
            f"dispatch plan violates its schema: {exc.message}"
        ) from exc


def build_dispatch_preview(
    project_root: str | Path,
    handoff_id: str,
    *,
    selected_model_id: str,
    model_inventory_relative_path: str,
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
    if (
        not isinstance(model_inventory_relative_path, str)
        or not model_inventory_relative_path
        or Path(model_inventory_relative_path).is_absolute()
        or ".." in Path(model_inventory_relative_path).parts
        or chr(92) in model_inventory_relative_path
    ):
        raise DispatchPreviewError("model inventory path must be a safe project-relative path")
    inventory_path = root / model_inventory_relative_path
    cursor = root
    for part in Path(model_inventory_relative_path).parts:
        cursor /= part
        if cursor.is_symlink():
            raise DispatchPreviewError("model inventory path must not traverse symlinks")
    try:
        inventory_resolved = inventory_path.resolve(strict=True)
        inventory_resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise DispatchPreviewError("model inventory file is missing or outside the project") from exc
    if not inventory_resolved.is_file():
        raise DispatchPreviewError("model inventory must be a regular file")
    inventory_bytes = inventory_resolved.read_bytes()
    try:
        inventory = json.loads(inventory_bytes)
    except json.JSONDecodeError as exc:
        raise DispatchPreviewError("model inventory is not valid JSON") from exc
    inventory_schema_path = _schema_path("worker_manager_model_inventory.schema.json")
    try:
        inventory_schema = json.loads(inventory_schema_path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(
            inventory_schema, format_checker=jsonschema.FormatChecker()
        ).validate(inventory)
    except jsonschema.ValidationError as exc:
        raise DispatchPreviewError(f"model inventory violates its schema: {exc.message}") from exc
    except OSError as exc:
        raise DispatchPreviewError(f"cannot load model inventory schema: {exc}") from exc
    if not isinstance(selected_model_id, str) or not selected_model_id.strip():
        raise DispatchPreviewError("selected_model_id must be non-empty")
    selected_model_id = selected_model_id.strip()
    active_model_ids = [item["model_id"] for item in inventory["active_models"]]
    if selected_model_id not in active_model_ids:
        raise DispatchPreviewError(
            f"selected model {selected_model_id!r} is not in the inspected active-model inventory"
        )
    model_inventory_sha256 = _hash(inventory_bytes)
    inspected = datetime.fromisoformat(inventory["inspected_at"].replace("Z", "+00:00"))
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
            "inventory_relative_path": model_inventory_relative_path,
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
    cursor = root
    for part in Path("tasks/worker_manager/dispatch_plans").parts:
        cursor /= part
        if cursor.exists() and (cursor.is_symlink() or not cursor.is_dir()):
            raise DispatchPreviewError("dispatch-plan directory is unsafe")
        if not cursor.exists():
            cursor.mkdir()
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


def _safe_project_file(root: Path, relative: str) -> Path:
    supplied = Path(relative)
    if (
        not relative or supplied.is_absolute() or ".." in supplied.parts
        or chr(92) in relative
    ):
        raise DispatchPreviewError("expected a safe project-relative path")
    cursor = root
    for part in supplied.parts:
        cursor /= part
        if cursor.is_symlink():
            raise DispatchPreviewError(f"project file must not traverse symlinks: {relative}")
    try:
        resolved = cursor.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise DispatchPreviewError(f"project file is missing or outside the project: {relative}") from exc
    if not resolved.is_file():
        raise DispatchPreviewError(f"expected a regular project file: {relative}")
    return resolved


def _load_dispatch_plan(root: Path, plan_id: str) -> tuple[dict[str, Any], str, str]:
    if not isinstance(plan_id, str) or not plan_id.startswith("WDP-") or not SAFE_ID.fullmatch(plan_id):
        raise DispatchPreviewError(f"invalid dispatch plan ID: {plan_id!r}")
    relative = f"tasks/worker_manager/dispatch_plans/{plan_id}.json"
    path = _safe_project_file(root, relative)
    raw = path.read_bytes()
    try:
        plan = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DispatchPreviewError("dispatch plan is not valid JSON") from exc
    _validate(plan)
    if plan.get("plan_id") != plan_id or plan.get("project_root") != str(root):
        raise DispatchPreviewError("dispatch plan identity/project-root mismatch")
    return plan, relative, _hash(raw)


def _load_inventory_from_plan(root: Path, plan: dict[str, Any]) -> tuple[dict[str, Any], str]:
    model = plan.get("model_selection")
    if not isinstance(model, dict):
        raise DispatchPreviewError("dispatch plan has no model-selection snapshot")
    relative = model.get("inventory_relative_path")
    if not isinstance(relative, str):
        raise DispatchPreviewError("dispatch plan has no model inventory path")
    path = _safe_project_file(root, relative)
    raw = path.read_bytes()
    digest = _hash(raw)
    if digest != model.get("inventory_sha256"):
        raise DispatchPreviewError("model inventory changed after dispatch preview")
    try:
        inventory = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DispatchPreviewError("model inventory is no longer valid JSON") from exc
    schema_path = _schema_path("worker_manager_model_inventory.schema.json")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    ).validate(inventory)
    active_ids = [item["model_id"] for item in inventory["active_models"]]
    if (
        model.get("inventory_source") != inventory.get("source")
        or model.get("inventory_inspected_at") != inventory.get("inspected_at")
        or model.get("selected_model_id") not in active_ids
        or model.get("active_model_ids") != sorted(active_ids)
    ):
        raise DispatchPreviewError("model inventory no longer matches the selected model and inventory snapshot")
    return inventory, relative


def _assert_plan_handoff_current(root: Path, plan: dict[str, Any]) -> None:
    handoff_relative = plan["handoff_relative_path"]
    handoff_path = _safe_project_file(root, handoff_relative)
    handoff_bytes = handoff_path.read_bytes()
    if _hash(handoff_bytes) != plan["handoff_sha256"]:
        raise DispatchPreviewError("prepared handoff changed after dispatch preview")
    packet = json.loads(handoff_bytes)
    if (
        packet.get("handoff_id") != plan["handoff_id"]
        or packet.get("request_id") != plan["request_id"]
        or packet.get("target") != plan["worker_role"]
        or packet.get("execution_lane") != "model_worker"
    ):
        raise DispatchPreviewError("dispatch plan no longer matches the prepared handoff")
    workflow = packet.get("workflow")
    if not isinstance(workflow, dict) or workflow.get("stage_id") != plan["stage_id"]:
        raise DispatchPreviewError("dispatch plan workflow binding differs from the prepared handoff")
    WorkflowManager(root).assert_handoff_current(
        plan["request_id"],
        stage_id=plan["stage_id"],
        handoff_id=plan["handoff_id"],
    )


def _validate_with_schema(root: Path, schema_name: str, record: dict[str, Any]) -> None:
    schema_path = _schema_path(schema_name)
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    try:
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(record)
    except jsonschema.ValidationError as exc:
        raise DispatchPreviewError(
            f"{schema_name} violates its schema: {exc.message}"
        ) from exc


def _write_create_only(root: Path, relative_directory: str, filename: str, record: dict[str, Any]) -> tuple[str, str]:
    directory = root
    for part in Path(relative_directory).parts:
        directory /= part
        if directory.exists() and (directory.is_symlink() or not directory.is_dir()):
            raise DispatchPreviewError(f"record directory is unsafe: {relative_directory}")
        if not directory.exists():
            directory.mkdir()
    relative = f"{relative_directory}/{filename}"
    path = directory / filename
    raw = (json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        import os
        os.fsync(stream.fileno())
    return relative, _hash(raw)


def verify_authorized_dispatch(
    project_root: str | Path,
    plan_id: str,
) -> dict[str, Any]:
    """Revalidate author approval and all pinned inputs immediately before host start."""
    root = Path(project_root).expanduser().resolve()
    plan, plan_relative, plan_digest = _load_dispatch_plan(root, plan_id)
    authorization_relative = f"tasks/worker_manager/authorizations/{plan_id}.json"
    authorization_path = _safe_project_file(root, authorization_relative)
    authorization_bytes = authorization_path.read_bytes()
    try:
        authorization = json.loads(authorization_bytes)
    except json.JSONDecodeError as exc:
        raise DispatchPreviewError("author authorization receipt is not valid JSON") from exc
    _validate_with_schema(root, "worker_manager_authorization.schema.json", authorization)
    if (
        authorization.get("plan_id") != plan_id
        or authorization.get("plan_relative_path") != plan_relative
        or authorization.get("plan_sha256") != plan_digest
        or authorization.get("decision") != "approve"
        or authorization.get("approved_by") != "author"
    ):
        raise DispatchPreviewError("no valid author approval exists for this exact dispatch plan")
    _assert_plan_handoff_current(root, plan)
    _load_inventory_from_plan(root, plan)
    return {
        "plan_id": plan_id,
        "plan_relative_path": plan_relative,
        "plan_sha256": plan_digest,
        "authorization_id": authorization["authorization_id"],
        "authorization_relative_path": authorization_relative,
        "authorization_sha256": _hash(authorization_bytes),
        "request_id": plan["request_id"],
        "workflow_run_id": plan["workflow_run_id"],
        "stage_id": plan["stage_id"],
        "handoff_id": plan["handoff_id"],
        "handoff_relative_path": plan["handoff_relative_path"],
        "worker_role": plan["worker_role"],
        "model_id": plan["model_selection"]["selected_model_id"],
        "session": plan["session"],
        "start_ready": True,
        "worker_manager_started": False,
        "instruction": (
            "All pinned inputs and the explicit author approval are current. "
            "The host may now invoke the existing Worker Manager with these exact values."
        ),
    }


def authorize_dispatch(
    project_root: str | Path,
    plan_id: str,
    *,
    basis: str,
    confirmed_by_author: bool,
) -> dict[str, Any]:
    """Record an explicit author approval; does not call the Worker Manager."""
    root = Path(project_root).expanduser().resolve()
    plan, plan_relative, plan_digest = _load_dispatch_plan(root, plan_id)
    if confirmed_by_author is not True:
        raise DispatchPreviewError("author confirmation is required before recording approval")
    if not isinstance(basis, str) or not basis.strip() or len(basis.strip()) > 2000:
        raise DispatchPreviewError("approval basis must contain 1–2000 non-whitespace characters")
    if plan.get("status") != "AWAITING_EXPLICIT_AUTHOR_CONFIRMATION" or plan.get("start_authorized") is not False:
        raise DispatchPreviewError("dispatch plan is not awaiting author confirmation")
    _assert_plan_handoff_current(root, plan)
    _load_inventory_from_plan(root, plan)

    authorization_id = f"WDA-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid.uuid4().hex[:8]}"
    authorization = {
        "schema_version": "1.0",
        "authorization_id": authorization_id,
        "authorized_at": datetime.now(timezone.utc).isoformat(),
        "decision": "approve",
        "approved_by": "author",
        "basis": basis.strip(),
        "plan_id": plan_id,
        "plan_relative_path": plan_relative,
        "plan_sha256": plan_digest,
    }
    _validate_with_schema(root, "worker_manager_authorization.schema.json", authorization)
    relative, digest = _write_create_only(
        root,
        "tasks/worker_manager/authorizations",
        f"{plan_id}.json",
        authorization,
    )
    return {
        "authorization_id": authorization_id,
        "authorization_relative_path": relative,
        "authorization_sha256": digest,
        "plan_id": plan_id,
        "status": "AUTHOR_APPROVED_HOST_MAY_START_EXISTING_WORKER_MANAGER",
        "worker_manager_started": False,
        "instruction": "The host may now invoke the existing Worker Manager. This receipt does not start, monitor or poll a job.",
    }


def record_execution(
    project_root: str | Path,
    plan_id: str,
    *,
    job_id: str,
    session_id: str,
    model_id: str,
    state: str,
    started_at: str,
    finished_at: str,
    result_summary: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cache_read_tokens: int | None = None,
    cache_write_tokens: int | None = None,
    parent_session_id: str | None = None,
) -> dict[str, Any]:
    """Record actual host-reported execution metadata after wait_result; never polls."""
    root = Path(project_root).expanduser().resolve()
    plan, plan_relative, plan_digest = _load_dispatch_plan(root, plan_id)
    _assert_plan_handoff_current(root, plan)
    _load_inventory_from_plan(root, plan)
    authorization_relative = f"tasks/worker_manager/authorizations/{plan_id}.json"
    authorization_path = _safe_project_file(root, authorization_relative)
    authorization_bytes = authorization_path.read_bytes()
    authorization = json.loads(authorization_bytes)
    _validate_with_schema(root, "worker_manager_authorization.schema.json", authorization)
    if (
        authorization.get("plan_id") != plan_id
        or authorization.get("plan_sha256") != plan_digest
        or authorization.get("decision") != "approve"
        or authorization.get("approved_by") != "author"
    ):
        raise DispatchPreviewError("no valid author approval exists for this exact dispatch plan")

    if not all(isinstance(value, str) and value.strip() for value in (job_id, session_id, model_id)):
        raise DispatchPreviewError("job_id, session_id and model_id must be non-empty host-reported values")
    if model_id != plan["model_selection"]["selected_model_id"]:
        raise DispatchPreviewError("execution model_id differs from the model shown in the approved plan")
    if state not in {"completed", "failed", "cancelled"}:
        raise DispatchPreviewError("execution state must be completed, failed or cancelled")
    if not isinstance(result_summary, str) or not result_summary.strip() or len(result_summary) > 4000:
        raise DispatchPreviewError("result_summary must contain 1–4000 characters")
    try:
        started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        finished = datetime.fromisoformat(finished_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise DispatchPreviewError("started_at and finished_at must be ISO 8601") from exc
    if started.tzinfo is None or finished.tzinfo is None or finished < started:
        raise DispatchPreviewError("execution timestamps must include a timezone and be chronological")

    strategy = plan["session"]["strategy"]
    planned_session = plan["session"]["session_id"]
    planned_parent = plan["session"]["parent_session_id"]
    if strategy == "reuse" and session_id != planned_session:
        raise DispatchPreviewError("returned session_id differs from the session selected for reuse")
    if strategy == "fork" and (
        parent_session_id != planned_parent or session_id == planned_parent
    ):
        raise DispatchPreviewError("fork execution must return a new session ID from the planned parent")
    if strategy in {"new", "reuse"} and parent_session_id is not None:
        raise DispatchPreviewError("unexpected parent_session_id for this session strategy")

    token_values = (input_tokens, output_tokens, cache_read_tokens, cache_write_tokens)
    if any(value is not None and (type(value) is not int or value < 0) for value in token_values):
        raise DispatchPreviewError("token counters must be non-negative integers reported by the host")
    if (input_tokens is None) != (output_tokens is None):
        raise DispatchPreviewError("input_tokens and output_tokens must be supplied together")

    result_relative = f"tasks/handoffs/results/{plan['handoff_id']}.json"
    result_candidate = root / result_relative
    result_available = result_candidate.exists() or result_candidate.is_symlink()
    result_digest: str | None = None
    if result_available:
        result_path = _safe_project_file(root, result_relative)
        result_bytes = result_path.read_bytes()
        try:
            worker_result = json.loads(result_bytes)
        except json.JSONDecodeError as exc:
            raise DispatchPreviewError("Bridge worker result is not valid JSON") from exc
        if (
            not isinstance(worker_result, dict)
            or worker_result.get("handoff_id") != plan["handoff_id"]
            or worker_result.get("request_id") != plan["request_id"]
            or worker_result.get("worker") != plan["worker_role"]
            or worker_result.get("execution_lane") != "model_worker"
        ):
            raise DispatchPreviewError("Bridge worker result does not match the approved dispatch plan")
        if state in {"failed", "cancelled"} and worker_result.get("status") == "completed":
            raise DispatchPreviewError(
                "a failed/cancelled host execution cannot authorize a completed Bridge result"
            )
        result_digest = _hash(result_bytes)
    elif state == "completed":
        raise DispatchPreviewError(
            "host reports completed but the Worker did not write its required Bridge result file"
        )
    # A failed/cancelled host job may terminate before the Worker writes a Bridge
    # result. Preserve the actual host execution receipt with explicit null result
    # references rather than inventing a placeholder result or losing token usage.

    receipt_id = f"WDX-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid.uuid4().hex[:8]}"
    receipt = {
        "schema_version": "1.0",
        "receipt_id": receipt_id,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "plan_id": plan_id,
        "plan_relative_path": plan_relative,
        "plan_sha256": plan_digest,
        "authorization_id": authorization["authorization_id"],
        "authorization_relative_path": authorization_relative,
        "authorization_sha256": _hash(authorization_bytes),
        "project_root": str(root),
        "request_id": plan["request_id"],
        "workflow_run_id": plan["workflow_run_id"],
        "handoff_id": plan["handoff_id"],
        "handoff_result_relative_path": result_relative if result_available else None,
        "handoff_result_sha256": result_digest,
        "worker_role": plan["worker_role"],
        "model_id": model_id,
        "job_id": job_id,
        "session_id": session_id,
        "session_strategy": strategy,
        "parent_session_id": parent_session_id,
        "state": state,
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "result_summary": result_summary.strip(),
        "token_usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_read_tokens": cache_read_tokens,
            "cache_write_tokens": cache_write_tokens,
        },
    }
    _validate_with_schema(root, "worker_manager_execution_receipt.schema.json", receipt)
    manager = WorkflowManager(root)
    receipt_relative = f"tasks/worker_manager/execution_receipts/{plan_id}.json"
    receipt_path = root / receipt_relative
    with manager._locked(plan["request_id"]):
        workflow_state = manager._state_unlocked(plan["request_id"])
        current_stage = workflow_state["current_stage"]
        if (
            current_stage is None
            or current_stage.get("id") != plan["stage_id"]
            or current_stage.get("status") != "in_progress"
            or current_stage.get("active_handoff_id") != plan["handoff_id"]
        ):
            raise DispatchPreviewError(
                "workflow handoff is no longer the active in-progress reservation; "
                "execution receipt was not registered"
            )

        idempotent_replay = receipt_path.exists() or receipt_path.is_symlink()
        if idempotent_replay:
            stored_path = _safe_project_file(root, receipt_relative)
            stored_bytes = stored_path.read_bytes()
            try:
                stored_receipt = json.loads(stored_bytes)
            except json.JSONDecodeError as exc:
                raise DispatchPreviewError("existing execution receipt is not valid JSON") from exc
            _validate_with_schema(root, "worker_manager_execution_receipt.schema.json", stored_receipt)
            comparable_keys = set(receipt) - {"receipt_id", "recorded_at"}
            if any(stored_receipt.get(key) != receipt.get(key) for key in comparable_keys):
                raise DispatchPreviewError(
                    "an execution receipt already exists for this plan but does not match "
                    "the supplied host result; it cannot be overwritten"
                )
            receipt = stored_receipt
            receipt_bytes = stored_bytes
            digest = _hash(receipt_bytes)
            relative = receipt_relative
        else:
            relative, digest = _write_create_only(
                root,
                "tasks/worker_manager/execution_receipts",
                f"{plan_id}.json",
                receipt,
            )

        existing_event = next(
            (
                event for event in workflow_state["events"]
                if event.get("event_type") == "worker_execution_recorded"
                and event.get("receipt_id") == receipt["receipt_id"]
            ),
            None,
        )
        if existing_event:
            if (
                existing_event.get("worker_execution_receipt_relative_path") != relative
                or existing_event.get("worker_execution_receipt_sha256") != digest
                or existing_event.get("plan_id") != plan_id
            ):
                raise DispatchPreviewError(
                    "workflow execution event conflicts with the immutable receipt"
                )
            workflow_event = existing_event
        else:
            workflow_event = manager._append_event_unlocked(
                plan["request_id"],
                {
                    "event_type": "worker_execution_recorded",
                    "actor": "worker_manager_audit",
                    "stage_id": plan["stage_id"],
                    "handoff_id": plan["handoff_id"],
                    "reason": "Recorded host-reported terminal Worker Manager execution metadata.",
                    "plan_id": plan_id,
                    "plan_sha256": plan_digest,
                    "authorization_id": authorization["authorization_id"],
                    "authorization_sha256": _hash(authorization_bytes),
                    "receipt_id": receipt["receipt_id"],
                    "worker_execution_receipt_relative_path": relative,
                    "worker_execution_receipt_sha256": digest,
                    "worker_role": plan["worker_role"],
                    "model_id": model_id,
                    "job_id": job_id,
                    "session_id": session_id,
                    "execution_state": state,
                    "token_usage": receipt["token_usage"],
                },
            )

    return {
        "receipt_id": receipt["receipt_id"],
        "receipt_relative_path": relative,
        "receipt_sha256": digest,
        "workflow_event_id": workflow_event["event_id"],
        "job_id": job_id,
        "session_id": session_id,
        "model_id": model_id,
        "state": state,
        "handoff_id": plan["handoff_id"],
        "token_usage": receipt["token_usage"],
        "idempotent_replay": idempotent_replay,
    }


def verify_execution_receipt_for_collect(
    project_root: str | Path,
    packet: dict[str, Any],
    result_file: str | Path,
) -> dict[str, Any]:
    """Require one exact host execution receipt before collecting a Worker Manager result."""
    root = Path(project_root).expanduser().resolve()
    if not isinstance(packet, dict):
        raise DispatchPreviewError("prepared handoff packet is not an object")
    request_id = packet.get("request_id")
    handoff_id = packet.get("handoff_id")
    worker_role = packet.get("target")
    workflow = packet.get("workflow")
    routing = packet.get("routing")
    if (
        packet.get("execution_lane") != "model_worker"
        or worker_role not in ROLES
        or not isinstance(routing, dict)
        or routing.get("worker_manager_required") is not True
        or not isinstance(workflow, dict)
    ):
        raise DispatchPreviewError(
            "this handoff is not a registered Worker Manager model_worker route"
        )
    if (
        not isinstance(request_id, str)
        or not request_id.startswith("CR-")
        or not isinstance(handoff_id, str)
        or not handoff_id.startswith("HND-")
    ):
        raise DispatchPreviewError("handoff packet is missing a valid request/handoff identity")

    expected_result_relative = f"tasks/handoffs/results/{handoff_id}.json"
    supplied_result = Path(result_file)
    if supplied_result.is_absolute():
        result_candidate = supplied_result
    else:
        result_candidate = root / supplied_result
    result_path = _safe_project_file(root, result_candidate.relative_to(root).as_posix())
    if result_path.relative_to(root).as_posix() != expected_result_relative:
        raise DispatchPreviewError("Bridge result path does not match the current handoff")
    result_bytes = result_path.read_bytes()
    result_digest = _hash(result_bytes)
    try:
        worker_result = json.loads(result_bytes)
    except json.JSONDecodeError as exc:
        raise DispatchPreviewError("Bridge result is not valid JSON during execution audit") from exc
    if (
        worker_result.get("handoff_id") != handoff_id
        or worker_result.get("request_id") != request_id
        or worker_result.get("worker") != worker_role
        or worker_result.get("execution_lane") != "model_worker"
    ):
        raise DispatchPreviewError("Bridge result identity differs from the prepared Worker handoff")

    handoff_relative = f"tasks/handoffs/requests/{handoff_id}.json"
    handoff_path = _safe_project_file(root, handoff_relative)
    handoff_bytes = handoff_path.read_bytes()
    handoff_digest = _hash(handoff_bytes)
    if handoff_bytes != (
        json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8"):
        # The packet reader and writer use sorted/indented JSON. Compare the
        # parsed immutable packet hash as a fallback for earlier serializers.
        try:
            if json.loads(handoff_bytes) != packet:
                raise DispatchPreviewError("prepared handoff packet bytes differ from the collected packet")
        except json.JSONDecodeError as exc:
            raise DispatchPreviewError("prepared handoff packet is no longer valid JSON") from exc

    manager = WorkflowManager(root)
    with manager._locked(request_id):
        state = manager._state_unlocked(request_id)
        current_stage = state["current_stage"]
        if (
            current_stage is None
            or current_stage.get("id") != workflow.get("stage_id")
            or current_stage.get("status") != "in_progress"
            or current_stage.get("active_handoff_id") != handoff_id
        ):
            raise DispatchPreviewError(
                "Worker Manager receipt cannot be verified because this handoff is no longer active"
            )
        events = [
            event for event in state["events"]
            if event.get("event_type") == "worker_execution_recorded"
            and event.get("handoff_id") == handoff_id
        ]

    if not events:
        raise DispatchPreviewError(
            "no host-reported Worker Manager execution receipt is registered for this handoff; "
            "run smaf-worker-manager-plan record-result before collect"
        )

    candidates: list[dict[str, Any]] = []
    for event in events:
        _validate_with_schema(root, "workflow_event.schema.json", event)
        if (
            event.get("actor") != "worker_manager_audit"
            or event.get("request_id") != request_id
            or event.get("stage_id") != workflow.get("stage_id")
            or event.get("handoff_id") != handoff_id
            or event.get("worker_role") != worker_role
        ):
            raise DispatchPreviewError("Worker execution event identity differs from prepared handoff")

        plan_id = event.get("plan_id")
        plan, plan_relative, plan_digest = _load_dispatch_plan(root, plan_id)
        if (
            event.get("plan_sha256") != plan_digest
            or plan.get("request_id") != request_id
            or plan.get("workflow_run_id") != workflow.get("workflow_run_id")
            or plan.get("stage_id") != workflow.get("stage_id")
            or plan.get("handoff_id") != handoff_id
            or plan.get("worker_role") != worker_role
            or plan.get("handoff_relative_path") != handoff_relative
            or plan.get("handoff_sha256") != handoff_digest
            or plan.get("model_selection", {}).get("selected_model_id") != event.get("model_id")
        ):
            raise DispatchPreviewError("Worker execution event does not match its immutable dispatch plan")

        authorization_relative = f"tasks/worker_manager/authorizations/{plan_id}.json"
        authorization_path = _safe_project_file(root, authorization_relative)
        authorization_bytes = authorization_path.read_bytes()
        authorization_digest = _hash(authorization_bytes)
        if event.get("authorization_sha256") != authorization_digest:
            raise DispatchPreviewError("workflow event author-authorization SHA-256 mismatch")
        try:
            authorization = json.loads(authorization_bytes)
        except json.JSONDecodeError as exc:
            raise DispatchPreviewError("author-authorization receipt is not valid JSON") from exc
        _validate_with_schema(root, "worker_manager_authorization.schema.json", authorization)
        if (
            authorization.get("authorization_id") != event.get("authorization_id")
            or authorization.get("plan_id") != plan_id
            or authorization.get("plan_relative_path") != plan_relative
            or authorization.get("plan_sha256") != plan_digest
            or authorization.get("decision") != "approve"
            or authorization.get("approved_by") != "author"
        ):
            raise DispatchPreviewError("Worker execution is not bound to explicit author approval")

        receipt_relative = event.get("worker_execution_receipt_relative_path")
        expected_receipt_relative = f"tasks/worker_manager/execution_receipts/{plan_id}.json"
        if receipt_relative != expected_receipt_relative:
            raise DispatchPreviewError("workflow event points to an unexpected execution receipt path")
        receipt_path = _safe_project_file(root, receipt_relative)
        receipt_bytes = receipt_path.read_bytes()
        receipt_digest = _hash(receipt_bytes)
        if receipt_digest != event.get("worker_execution_receipt_sha256"):
            raise DispatchPreviewError("Worker execution receipt SHA-256 differs from workflow event")
        try:
            execution = json.loads(receipt_bytes)
        except json.JSONDecodeError as exc:
            raise DispatchPreviewError("Worker execution receipt is not valid JSON") from exc
        _validate_with_schema(root, "worker_manager_execution_receipt.schema.json", execution)

        correlations = {
            "receipt_id": execution.get("receipt_id"),
            "plan_id": plan_id,
            "plan_relative_path": plan_relative,
            "plan_sha256": plan_digest,
            "authorization_id": authorization.get("authorization_id"),
            "authorization_relative_path": authorization_relative,
            "authorization_sha256": authorization_digest,
            "project_root": str(root),
            "request_id": request_id,
            "workflow_run_id": workflow.get("workflow_run_id"),
            "handoff_id": handoff_id,
            "worker_role": worker_role,
            "model_id": event.get("model_id"),
            "job_id": event.get("job_id"),
            "session_id": event.get("session_id"),
            "state": event.get("execution_state"),
            "token_usage": event.get("token_usage"),
        }
        if any(execution.get(key) != value for key, value in correlations.items()):
            raise DispatchPreviewError("Worker execution event differs from its immutable receipt")
        session_plan = plan.get("session", {})
        strategy = session_plan.get("strategy")
        if execution.get("session_strategy") != strategy:
            raise DispatchPreviewError("Worker execution session strategy differs from its dispatch plan")
        if strategy == "reuse" and execution.get("session_id") != session_plan.get("session_id"):
            raise DispatchPreviewError("Worker execution reused a different Session than approved")
        if strategy == "fork" and (
            execution.get("parent_session_id") != session_plan.get("parent_session_id")
            or execution.get("session_id") == session_plan.get("parent_session_id")
        ):
            raise DispatchPreviewError("Worker execution does not match the approved fork Session")
        if strategy in {"new", "reuse"} and execution.get("parent_session_id") is not None:
            raise DispatchPreviewError("Worker execution contains an unexpected parent Session")
        if execution.get("handoff_result_relative_path") is None:
            # A terminal failed/cancelled attempt can legitimately end before
            # a Bridge result exists. It is not the execution that produced the
            # result now being collected; a later authorized attempt may do so.
            continue
        if (
            execution.get("handoff_result_relative_path") != expected_result_relative
            or execution.get("handoff_result_sha256") != result_digest
        ):
            raise DispatchPreviewError("Worker execution receipt is not bound to the exact Bridge result bytes")

        result_status = worker_result.get("status")
        if (
            result_status == "completed"
            and execution.get("state") in {"failed", "cancelled"}
        ):
            raise DispatchPreviewError(
                "failed/cancelled Worker Manager execution cannot authorize a completed Bridge result"
            )

        started_at = datetime.fromisoformat(execution["started_at"].replace("Z", "+00:00"))
        finished_at = datetime.fromisoformat(execution["finished_at"].replace("Z", "+00:00"))
        candidates.append({
            "request_id": request_id,
            "handoff_id": handoff_id,
            "worker_role": worker_role,
            "receipt_id": execution["receipt_id"],
            "receipt_relative_path": receipt_relative,
            "receipt_sha256": receipt_digest,
            "plan_id": plan_id,
            "authorization_id": authorization["authorization_id"],
            "job_id": execution["job_id"],
            "session_id": execution["session_id"],
            "model_id": execution["model_id"],
            "session_strategy": execution["session_strategy"],
            "state": execution["state"],
            "started_at": execution["started_at"],
            "finished_at": execution["finished_at"],
            "duration_seconds": round((finished_at - started_at).total_seconds(), 3),
            "result_summary": execution["result_summary"],
            "bridge_result_relative_path": execution["handoff_result_relative_path"],
            "bridge_result_sha256": execution["handoff_result_sha256"],
            "token_usage": execution["token_usage"],
        })

    if not candidates:
        raise DispatchPreviewError(
            "no valid Worker Manager execution receipt is bound to the exact Bridge result bytes"
        )
    if len(candidates) != 1:
        raise DispatchPreviewError(
            "multiple Worker Manager execution receipts match this Bridge result; "
            "resolve the ambiguous execution before collect"
        )
    return candidates[0]


def _aggregate_token_usage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    fields = (
        "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"
    )
    totals: dict[str, Any] = {}
    for field in fields:
        values = [
            row["token_usage"].get(field)
            for row in rows
            if row["token_usage"].get(field) is not None
        ]
        totals[field] = sum(values) if values else None
        totals[f"{field}_reported_jobs"] = len(values)
    paired = [
        row["token_usage"]["input_tokens"] + row["token_usage"]["output_tokens"]
        for row in rows
        if row["token_usage"].get("input_tokens") is not None
        and row["token_usage"].get("output_tokens") is not None
    ]
    totals["input_output_total"] = sum(paired) if paired else None
    totals["input_output_reported_jobs"] = len(paired)
    totals["cache_tokens_included_in_input_output_total"] = False
    return totals


def _aggregate_execution_performance(rows: list[dict[str, Any]]) -> dict[str, Any]:
    durations = [float(row["duration_seconds"]) for row in rows]
    ordered = sorted(durations)
    if ordered:
        middle = len(ordered) // 2
        median = (
            ordered[middle]
            if len(ordered) % 2
            else (ordered[middle - 1] + ordered[middle]) / 2
        )
    else:
        median = None
    throughput_rows = [
        row for row in rows
        if row["token_usage"].get("output_tokens") is not None
        and row["duration_seconds"] > 0
    ]
    throughput_seconds = sum(row["duration_seconds"] for row in throughput_rows)
    output_tokens = sum(
        row["token_usage"]["output_tokens"] for row in throughput_rows
    )
    return {
        "total_duration_seconds": round(sum(durations), 3) if durations else None,
        "mean_duration_seconds": round(sum(durations) / len(durations), 3) if durations else None,
        "median_duration_seconds": round(median, 3) if median is not None else None,
        "output_tokens_per_second": (
            round(output_tokens / throughput_seconds, 3)
            if throughput_seconds > 0 else None
        ),
        "throughput_reported_jobs": len(throughput_rows),
    }


def build_usage_report(
    project_root: str | Path,
    *,
    request_id: str | None = None,
    worker_role: str | None = None,
    model_id: str | None = None,
) -> dict[str, Any]:
    """Aggregate only execution events whose immutable receipt bytes verify."""
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    manager = WorkflowManager(root)
    if request_id is not None and (
        not isinstance(request_id, str) or not REQUEST_ID_PATTERN.fullmatch(request_id)
    ):
        raise ValueError(f"invalid Change Request ID: {request_id!r}")
    if worker_role is not None and worker_role not in ROLES:
        raise ValueError(f"worker_role must be one of {sorted(ROLES)}")
    if model_id is not None:
        if not isinstance(model_id, str) or not model_id.strip():
            raise ValueError("model_id filter must be a non-empty string")
        model_id = model_id.strip()

    if manager.events_root.is_symlink():
        raise DispatchPreviewError("workflow events root must not be a symbolic link")
    if request_id is not None:
        request_ids = [request_id]
    elif manager.events_root.is_dir():
        request_ids = sorted(
            path.name for path in manager.events_root.iterdir()
            if REQUEST_ID_PATTERN.fullmatch(path.name)
        )
    else:
        request_ids = []

    jobs: list[dict[str, Any]] = []
    integrity_issues: list[dict[str, str]] = []
    seen_receipts: set[str] = set()
    for current_request_id in request_ids:
        events_dir = manager._events_dir(current_request_id)
        if events_dir.is_symlink():
            integrity_issues.append({
                "request_id": current_request_id,
                "issue": "workflow event directory is a symbolic link",
            })
            continue
        try:
            with manager._locked(current_request_id):
                request_events = manager._load_events_unlocked(current_request_id)
        except (OSError, ValueError) as exc:
            integrity_issues.append({
                "request_id": current_request_id,
                "issue": f"workflow event log cannot be read: {exc}",
            })
            continue
        for event in request_events:
            if event.get("event_type") != "worker_execution_recorded":
                continue
            receipt_id = event.get("receipt_id")
            relative = event.get("worker_execution_receipt_relative_path")
            expected_digest = event.get("worker_execution_receipt_sha256")
            try:
                if not isinstance(receipt_id, str) or receipt_id in seen_receipts:
                    raise DispatchPreviewError("missing or duplicate receipt ID in workflow event log")
                if not isinstance(relative, str) or not isinstance(expected_digest, str):
                    raise DispatchPreviewError("workflow event has no valid receipt path/hash reference")
                receipt_path = _safe_project_file(root, relative)
                receipt_bytes = receipt_path.read_bytes()
                actual_digest = _hash(receipt_bytes)
                if actual_digest != expected_digest:
                    raise DispatchPreviewError("execution receipt SHA-256 differs from workflow event")
                receipt = json.loads(receipt_bytes)
                _validate_with_schema(root, "worker_manager_execution_receipt.schema.json", receipt)
                _validate_with_schema(root, "workflow_event.schema.json", event)

                expected_receipt_relative = (
                    "tasks/worker_manager/execution_receipts/"
                    f"{receipt['plan_id']}.json"
                )
                if relative != expected_receipt_relative:
                    raise DispatchPreviewError("workflow event receipt path does not match its dispatch plan")

                plan, plan_relative, plan_digest = _load_dispatch_plan(root, receipt["plan_id"])
                if (
                    plan_relative != receipt["plan_relative_path"]
                    or plan_digest != receipt["plan_sha256"]
                    or plan.get("request_id") != receipt["request_id"]
                    or plan.get("workflow_run_id") != receipt["workflow_run_id"]
                    or plan.get("handoff_id") != receipt["handoff_id"]
                    or plan.get("worker_role") != receipt["worker_role"]
                    or plan.get("model_selection", {}).get("selected_model_id") != receipt["model_id"]
                    or plan.get("stage_id") != event.get("stage_id")
                ):
                    raise DispatchPreviewError("execution receipt differs from its immutable dispatch plan")

                authorization_path = _safe_project_file(
                    root, receipt["authorization_relative_path"]
                )
                authorization_bytes = authorization_path.read_bytes()
                if _hash(authorization_bytes) != receipt["authorization_sha256"]:
                    raise DispatchPreviewError("author-authorization receipt SHA-256 mismatch")
                authorization = json.loads(authorization_bytes)
                _validate_with_schema(root, "worker_manager_authorization.schema.json", authorization)
                if (
                    authorization.get("authorization_id") != receipt["authorization_id"]
                    or authorization.get("plan_id") != receipt["plan_id"]
                    or authorization.get("plan_relative_path") != receipt["plan_relative_path"]
                    or authorization.get("plan_sha256") != receipt["plan_sha256"]
                    or authorization.get("decision") != "approve"
                    or authorization.get("approved_by") != "author"
                ):
                    raise DispatchPreviewError("execution receipt differs from its author-authorization receipt")

                correlations = {
                    "receipt_id": receipt_id,
                    "request_id": current_request_id,
                    "plan_id": receipt["plan_id"],
                    "plan_sha256": receipt["plan_sha256"],
                    "authorization_id": receipt["authorization_id"],
                    "authorization_sha256": receipt["authorization_sha256"],
                    "handoff_id": receipt["handoff_id"],
                    "worker_role": receipt["worker_role"],
                    "model_id": receipt["model_id"],
                    "job_id": receipt["job_id"],
                    "session_id": receipt["session_id"],
                    "execution_state": receipt["state"],
                    "token_usage": receipt["token_usage"],
                }
                if any(event.get(key) != value for key, value in correlations.items()):
                    raise DispatchPreviewError("workflow event metadata differs from its immutable receipt")

                bridge_result_status = None
                if receipt["handoff_result_relative_path"] is not None:
                    expected_result_relative = (
                        f"tasks/handoffs/results/{receipt['handoff_id']}.json"
                    )
                    if receipt["handoff_result_relative_path"] != expected_result_relative:
                        raise DispatchPreviewError("execution receipt points to an unexpected Bridge result path")
                    result_path = _safe_project_file(
                        root, receipt["handoff_result_relative_path"]
                    )
                    result_bytes = result_path.read_bytes()
                    if _hash(result_bytes) != receipt["handoff_result_sha256"]:
                        raise DispatchPreviewError("Bridge result SHA-256 differs from execution receipt")
                    try:
                        bridge_result = json.loads(result_bytes)
                    except json.JSONDecodeError as exc:
                        raise DispatchPreviewError("Bridge result is not valid JSON") from exc
                    if (
                        not isinstance(bridge_result, dict)
                        or bridge_result.get("handoff_id") != receipt["handoff_id"]
                        or bridge_result.get("request_id") != current_request_id
                        or bridge_result.get("worker") != receipt["worker_role"]
                        or bridge_result.get("execution_lane") != "model_worker"
                        or bridge_result.get("status") not in {"completed", "blocked", "failed"}
                    ):
                        raise DispatchPreviewError("Bridge result identity/status differs from execution receipt")
                    bridge_result_status = bridge_result["status"]
                    if (
                        receipt["state"] in {"failed", "cancelled"}
                        and bridge_result_status == "completed"
                    ):
                        raise DispatchPreviewError(
                            "failed/cancelled host execution cannot authorize a completed Bridge result"
                        )
                seen_receipts.add(receipt_id)
                if worker_role is not None and receipt["worker_role"] != worker_role:
                    continue
                if model_id is not None and receipt["model_id"] != model_id:
                    continue
            except (OSError, ValueError, KeyError, json.JSONDecodeError, jsonschema.ValidationError) as exc:
                integrity_issues.append({
                    "request_id": current_request_id,
                    "receipt_id": str(receipt_id or ""),
                    "issue": str(exc),
                })
                continue

            started = datetime.fromisoformat(receipt["started_at"].replace("Z", "+00:00"))
            finished = datetime.fromisoformat(receipt["finished_at"].replace("Z", "+00:00"))
            duration_seconds = round((finished - started).total_seconds(), 3)
            jobs.append({
                "request_id": current_request_id,
                "receipt_id": receipt_id,
                "plan_id": receipt["plan_id"],
                "handoff_id": receipt["handoff_id"],
                "worker_role": receipt["worker_role"],
                "model_id": receipt["model_id"],
                "job_id": receipt["job_id"],
                "session_id": receipt["session_id"],
                "host_execution_state": receipt["state"],
                "bridge_result_status": bridge_result_status,
                "started_at": receipt["started_at"],
                "finished_at": receipt["finished_at"],
                "duration_seconds": duration_seconds,
                "result_summary": receipt["result_summary"],
                "token_usage": receipt["token_usage"],
                "receipt_relative_path": relative,
                "receipt_sha256": actual_digest,
            })

    jobs.sort(key=lambda item: (item["started_at"], item["receipt_id"]))
    state_counts = {
        state: sum(1 for row in jobs if row["host_execution_state"] == state)
        for state in ("completed", "failed", "cancelled")
    }
    bridge_result_counts = {
        outcome: sum(1 for row in jobs if row["bridge_result_status"] == outcome)
        for outcome in ("completed", "blocked", "failed")
    }
    bridge_result_counts["not_written"] = sum(
        1 for row in jobs if row["bridge_result_status"] is None
    )
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for job in jobs:
        grouped.setdefault((job["worker_role"], job["model_id"]), []).append(job)
    group_rows = [
        {
            "worker_role": role,
            "model_id": selected_model,
            "jobs": len(rows),
            "host_execution_states": {
                state: sum(1 for row in rows if row["host_execution_state"] == state)
                for state in ("completed", "failed", "cancelled")
            },
            "bridge_result_outcomes": {
                outcome: sum(1 for row in rows if row["bridge_result_status"] == outcome)
                for outcome in ("completed", "blocked", "failed")
            },
            "bridge_result_not_written": sum(
                1 for row in rows if row["bridge_result_status"] is None
            ),
            "token_usage": _aggregate_token_usage(rows),
            "performance": _aggregate_execution_performance(rows),
        }
        for (role, selected_model), rows in sorted(grouped.items())
    ]
    report = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project_root": str(root),
        "filters": {
            "request_id": request_id,
            "worker_role": worker_role,
            "model_id": model_id,
        },
        "source": "append-only workflow events referencing SHA-256-verified execution receipts",
        "jobs": len(jobs),
        "host_execution_states": state_counts,
        "bridge_result_outcomes": bridge_result_counts,
        "token_usage": _aggregate_token_usage(jobs),
        "performance": _aggregate_execution_performance(jobs),
        "group_by_worker_model": group_rows,
        "execution_records": jobs,
        "integrity_issues": integrity_issues,
    }
    _validate_with_schema(root, "worker_manager_usage_report.schema.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prepare and audit explicit Worker Manager dispatches without starting or polling jobs."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    preview = sub.add_parser("preview", help="Validate and save a dispatch preview.")
    preview.add_argument("--project-root", required=True, type=Path)
    preview.add_argument("--handoff-id", required=True)
    preview.add_argument("--model-id", required=True)
    preview.add_argument("--model-inventory-file", required=True)
    preview.add_argument("--session-strategy", required=True, choices=sorted(STRATEGIES))
    preview.add_argument("--session-id")
    preview.add_argument("--parent-session-id")

    verify = sub.add_parser("verify", help="Revalidate author approval and pinned inputs immediately before host start.")
    verify.add_argument("--project-root", required=True, type=Path)
    verify.add_argument("--plan-id", required=True)

    authorize = sub.add_parser("authorize", help="Record explicit author approval; does not start the job.")
    authorize.add_argument("--project-root", required=True, type=Path)
    authorize.add_argument("--plan-id", required=True)
    authorize.add_argument("--basis", required=True)
    authorize.add_argument("--confirmed-by-author", action="store_true", required=True)

    record = sub.add_parser("record-result", help="Record actual Worker Manager result metadata after wait_result.")
    record.add_argument("--project-root", required=True, type=Path)
    record.add_argument("--plan-id", required=True)
    record.add_argument("--job-id", required=True)
    record.add_argument("--session-id", required=True)
    record.add_argument("--model-id", required=True)
    record.add_argument("--state", required=True, choices=["completed", "failed", "cancelled"])
    record.add_argument("--started-at", required=True)
    record.add_argument("--finished-at", required=True)
    record.add_argument("--result-summary", required=True)
    record.add_argument("--input-tokens", type=int)
    record.add_argument("--output-tokens", type=int)
    record.add_argument("--cache-read-tokens", type=int)
    record.add_argument("--cache-write-tokens", type=int)
    record.add_argument("--parent-session-id")

    usage = sub.add_parser("usage", help="Summarize SHA-256-verified Worker executions and host-reported token usage.")
    usage.add_argument("--project-root", required=True, type=Path)
    usage.add_argument("--request-id")
    usage.add_argument("--worker-role", choices=sorted(ROLES))
    usage.add_argument("--model-id")

    args = parser.parse_args()
    try:
        if args.command == "preview":
            result = build_dispatch_preview(
                args.project_root, args.handoff_id,
                selected_model_id=args.model_id,
                model_inventory_relative_path=args.model_inventory_file,
                session_strategy=args.session_strategy,
                session_id=args.session_id,
                parent_session_id=args.parent_session_id,
            )
        elif args.command == "verify":
            result = verify_authorized_dispatch(args.project_root, args.plan_id)
        elif args.command == "authorize":
            result = authorize_dispatch(
                args.project_root, args.plan_id,
                basis=args.basis,
                confirmed_by_author=args.confirmed_by_author,
            )
        elif args.command == "record-result":
            result = record_execution(
                args.project_root, args.plan_id,
                job_id=args.job_id,
                session_id=args.session_id,
                model_id=args.model_id,
                state=args.state,
                started_at=args.started_at,
                finished_at=args.finished_at,
                result_summary=args.result_summary,
                input_tokens=args.input_tokens,
                output_tokens=args.output_tokens,
                cache_read_tokens=args.cache_read_tokens,
                cache_write_tokens=args.cache_write_tokens,
                parent_session_id=args.parent_session_id,
            )
        else:
            result = build_usage_report(
                args.project_root,
                request_id=args.request_id,
                worker_role=args.worker_role,
                model_id=args.model_id,
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (
        OSError, ValueError, KeyError, json.JSONDecodeError,
        jsonschema.ValidationError, WorkflowError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
