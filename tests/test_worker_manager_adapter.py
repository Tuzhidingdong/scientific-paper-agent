from __future__ import annotations

import hashlib
import json
from pathlib import Path

import jsonschema
import pytest

from smaf.project.state import ProjectState
from smaf.runtime.bridge import SMAFBridge
from smaf.runtime.workflow import WorkflowManager
from smaf.runtime.worker_manager_adapter import (
    DispatchPreviewError,
    authorize_dispatch,
    build_dispatch_preview,
    build_usage_report,
    record_execution,
    verify_authorized_dispatch,
)


def _prepared_worker_c_handoff(tmp_path: Path) -> tuple[Path, str, str]:
    root = tmp_path / "journal-project"
    root.mkdir()
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Audit the exact journal instructions for the selected manuscript.",
        task_type="journal_compliance",
    )
    request_id = request["request_id"]
    state.transition_change_request(
        request_id,
        new_status="in_progress",
        reason="The journal-compliance task is ready for Worker C.",
    )
    prepared = SMAFBridge(root).prepare(
        request_id=request_id,
        target="worker_c",
        objective="Verify the selected journal requirements against official sources.",
    )
    return root, request_id, prepared["handoff_id"]


def _write_model_inventory(root: Path, model_ids: list[str]) -> str:
    inventory_path = root / "state" / "worker_manager" / "model_inventory.json"
    inventory_path.parent.mkdir(parents=True, exist_ok=True)
    inventory = {
        "schema_version": "1.0",
        "source": "opencode_go_inspect",
        "inspected_at": "2026-11-09T10:00:00+08:00",
        "active_models": [{"model_id": item} for item in model_ids],
    }
    inventory_path.write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return inventory_path.relative_to(root).as_posix()


def test_dispatch_preview_is_visible_and_never_starts_worker(tmp_path: Path) -> None:
    root, request_id, handoff_id = _prepared_worker_c_handoff(tmp_path)
    inventory_relative = _write_model_inventory(
        root,
        ["opencode-go/model-fixture-alpha", "opencode-go/model-fixture-beta"],
    )

    receipt = build_dispatch_preview(
        root,
        handoff_id,
        selected_model_id="opencode-go/model-fixture-beta",
        model_inventory_relative_path=inventory_relative,
        session_strategy="new",
    )

    plan_path = root / receipt["plan_relative_path"]
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    jsonschema.validate(
        plan,
        json.loads((schema_root / "worker_manager_dispatch_plan.schema.json").read_text(encoding="utf-8")),
    )
    assert receipt["status"] == "AWAITING_EXPLICIT_AUTHOR_CONFIRMATION"
    assert receipt["start_authorized"] is False
    assert plan["worker_role"] == "worker_c"
    assert plan["model_selection"]["selected_model_id"] == "opencode-go/model-fixture-beta"
    assert plan["model_selection"]["inventory_source"] == "opencode_go_inspect"
    assert plan["session"]["strategy"] == "new"
    assert plan["execution_metadata"]["state"] == "NOT_STARTED"
    assert plan["execution_metadata"]["job_id"] is None
    assert plan["execution_metadata"]["session_id"] is None

    workflow = WorkflowManager(root).status(request_id)
    assert workflow["current_stage"]["status"] == "in_progress"
    assert workflow["current_stage"]["active_handoff_id"] == handoff_id


def test_dispatch_preview_rejects_model_absent_from_active_inventory(tmp_path: Path) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    inventory_relative = _write_model_inventory(root, ["opencode-go/model-fixture-alpha"])

    with pytest.raises(DispatchPreviewError, match="not in the inspected active-model inventory"):
        build_dispatch_preview(
            root,
            handoff_id,
            selected_model_id="opencode-go/model-fixture-inactive",
            model_inventory_relative_path=inventory_relative,
            session_strategy="new",
        )

    plans = root / "tasks" / "worker_manager" / "dispatch_plans"
    assert not plans.exists()


def test_dispatch_preview_rejects_invalid_inventory_bytes_or_schema(tmp_path: Path) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    inventory = root / "state" / "worker_manager" / "bad_inventory.json"
    inventory.parent.mkdir(parents=True, exist_ok=True)
    inventory.write_text(
        json.dumps({
            "schema_version": "1.0",
            "source": "manual_guess",
            "inspected_at": "not-a-date",
            "active_models": [],
        }),
        encoding="utf-8",
    )

    with pytest.raises(DispatchPreviewError, match="model inventory violates its schema"):
        build_dispatch_preview(
            root,
            handoff_id,
            selected_model_id="opencode-go/model-fixture-alpha",
            model_inventory_relative_path="state/worker_manager/bad_inventory.json",
            session_strategy="new",
        )


@pytest.mark.parametrize(
    ("strategy", "session_id", "parent_session_id", "valid"),
    [
        ("new", None, None, True),
        ("reuse", "ses-existing", None, True),
        ("fork", None, "ses-parent", True),
        ("new", "ses-existing", None, False),
        ("reuse", None, None, False),
        ("fork", "ses-existing", None, False),
    ],
)
def test_dispatch_preview_validates_session_strategy(
    tmp_path: Path,
    strategy: str,
    session_id: str | None,
    parent_session_id: str | None,
    valid: bool,
) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    inventory_relative = _write_model_inventory(root, ["opencode-go/model-fixture-alpha"])
    kwargs = {
        "session_strategy": strategy,
        "session_id": session_id,
        "parent_session_id": parent_session_id,
    }
    if valid:
        result = build_dispatch_preview(
            root,
            handoff_id,
            selected_model_id="opencode-go/model-fixture-alpha",
            model_inventory_relative_path=inventory_relative,
            **kwargs,
        )
        assert result["start_authorized"] is False
    else:
        with pytest.raises(DispatchPreviewError):
            build_dispatch_preview(
                root,
                handoff_id,
                selected_model_id="opencode-go/model-fixture-alpha",
                model_inventory_relative_path=inventory_relative,
                **kwargs,
            )


def _preview_for_authorization(root: Path, handoff_id: str) -> tuple[dict, str]:
    inventory_relative = _write_model_inventory(
        root,
        ["opencode-go/model-fixture-alpha", "opencode-go/model-fixture-beta"],
    )
    preview = build_dispatch_preview(
        root,
        handoff_id,
        selected_model_id="opencode-go/model-fixture-beta",
        model_inventory_relative_path=inventory_relative,
        session_strategy="new",
    )
    return preview, inventory_relative


def test_dispatch_authorization_requires_confirmation_and_never_starts_worker(
    tmp_path: Path,
) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)

    with pytest.raises(DispatchPreviewError, match="author confirmation is required"):
        authorize_dispatch(
            root,
            preview["plan_id"],
            basis="The displayed worker dispatch is approved.",
            confirmed_by_author=False,
        )

    approved = authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I reviewed the project, Worker C role, selected model and new-session strategy.",
        confirmed_by_author=True,
    )
    assert approved["status"] == "AUTHOR_APPROVED_HOST_MAY_START_EXISTING_WORKER_MANAGER"
    assert approved["worker_manager_started"] is False
    assert (root / approved["authorization_relative_path"]).is_file()

    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    authorization = json.loads(
        (root / approved["authorization_relative_path"]).read_text(encoding="utf-8")
    )
    jsonschema.validate(
        authorization,
        json.loads((schema_root / "worker_manager_authorization.schema.json").read_text(encoding="utf-8")),
    )
    assert authorization["plan_id"] == preview["plan_id"]
    assert authorization["plan_sha256"] == preview["plan_sha256"]

    ready = verify_authorized_dispatch(root, preview["plan_id"])
    assert ready["start_ready"] is True
    assert ready["worker_manager_started"] is False
    assert ready["handoff_id"] == handoff_id
    assert ready["worker_role"] == "worker_c"
    assert ready["model_id"] == "opencode-go/model-fixture-beta"


def test_dispatch_authorization_rejects_changed_model_inventory(tmp_path: Path) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, inventory_relative = _preview_for_authorization(root, handoff_id)
    inventory_path = root / inventory_relative
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    inventory["active_models"] = [{"model_id": "opencode-go/model-fixture-alpha"}]
    inventory_path.write_text(json.dumps(inventory), encoding="utf-8")

    with pytest.raises(DispatchPreviewError, match="model inventory changed after dispatch preview"):
        authorize_dispatch(
            root,
            preview["plan_id"],
            basis="The original inventory changed and must not be used.",
            confirmed_by_author=True,
        )
    assert not (root / "tasks" / "worker_manager" / "authorizations" / f"{preview['plan_id']}.json").exists()


def test_record_execution_binds_actual_host_receipt_to_bridge_result_bytes(
    tmp_path: Path,
) -> None:
    root, request_id, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)
    authorization = authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve this exact Worker C dispatch.",
        confirmed_by_author=True,
    )

    result_path = root / "tasks" / "handoffs" / "results" / f"{handoff_id}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "protocol_version": "1.2",
        "handoff_id": handoff_id,
        "request_id": request_id,
        "worker": "worker_c",
        "execution_lane": "model_worker",
        "status": "completed",
        "summary": "The official journal requirements were audited.",
        "output_files": [],
        "model_usage": {
            "input_tokens": 1234,
            "output_tokens": 456,
            "cache_read_tokens": 789,
            "cache_write_tokens": 12,
        },
    }
    result_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    result_bytes = result_path.read_bytes()

    receipt = record_execution(
        root,
        preview["plan_id"],
        job_id="job-fixture-001",
        session_id="ses-fixture-001",
        model_id="opencode-go/model-fixture-beta",
        state="completed",
        started_at="2026-11-09T10:10:00+08:00",
        finished_at="2026-11-09T10:11:30+08:00",
        result_summary="Worker C completed the journal-compliance audit.",
        input_tokens=1234,
        output_tokens=456,
        cache_read_tokens=789,
        cache_write_tokens=12,
    )

    receipt_path = root / receipt["receipt_relative_path"]
    stored = json.loads(receipt_path.read_text(encoding="utf-8"))
    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    jsonschema.validate(
        stored,
        json.loads((schema_root / "worker_manager_execution_receipt.schema.json").read_text(encoding="utf-8")),
    )
    assert receipt["state"] == "completed"
    assert receipt["job_id"] == "job-fixture-001"
    assert receipt["model_id"] == "opencode-go/model-fixture-beta"
    assert stored["authorization_id"] == authorization["authorization_id"]
    assert stored["handoff_result_relative_path"] == result_path.relative_to(root).as_posix()
    assert stored["handoff_result_sha256"] == hashlib.sha256(result_bytes).hexdigest()
    assert stored["token_usage"] == {
        "input_tokens": 1234,
        "output_tokens": 456,
        "cache_read_tokens": 789,
        "cache_write_tokens": 12,
    }
    assert WorkflowManager(root).status(request_id)["current_stage"]["status"] == "in_progress"


def test_record_execution_rejects_model_or_bridge_result_mismatch(tmp_path: Path) -> None:
    root, request_id, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)
    authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve this exact Worker C dispatch.",
        confirmed_by_author=True,
    )

    result_path = root / "tasks" / "handoffs" / "results" / f"{handoff_id}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps({
        "handoff_id": handoff_id,
        "request_id": request_id,
        "worker": "worker_a",
        "execution_lane": "model_worker",
        "status": "completed",
        "summary": "Wrong worker role.",
        "output_files": [],
    }), encoding="utf-8")

    kwargs = {
        "job_id": "job-fixture-002",
        "session_id": "ses-fixture-002",
        "model_id": "opencode-go/model-fixture-beta",
        "state": "completed",
        "started_at": "2026-11-09T10:10:00+08:00",
        "finished_at": "2026-11-09T10:11:30+08:00",
        "result_summary": "The host reported completion.",
    }
    with pytest.raises(DispatchPreviewError, match="differs from the approved dispatch plan"):
        record_execution(root, preview["plan_id"], **kwargs)

    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["worker"] = "worker_c"
    result_path.write_text(json.dumps(result), encoding="utf-8")
    with pytest.raises(DispatchPreviewError, match="execution model_id differs"):
        record_execution(
            root,
            preview["plan_id"],
            **{**kwargs, "model_id": "opencode-go/model-fixture-alpha"},
        )
    assert not (root / "tasks" / "worker_manager" / "execution_receipts" / f"{preview['plan_id']}.json").exists()


def test_failed_worker_without_bridge_result_still_records_real_usage(tmp_path: Path) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)
    authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve the planned Worker C attempt.",
        confirmed_by_author=True,
    )

    receipt = record_execution(
        root,
        preview["plan_id"],
        job_id="job-fixture-failed-001",
        session_id="ses-fixture-failed-001",
        model_id="opencode-go/model-fixture-beta",
        state="failed",
        started_at="2026-11-09T10:10:00+08:00",
        finished_at="2026-11-09T10:10:42+08:00",
        result_summary="The Worker failed before writing a Bridge result.",
        input_tokens=900,
        output_tokens=88,
        cache_read_tokens=120,
        cache_write_tokens=0,
    )

    stored = json.loads(
        (root / receipt["receipt_relative_path"]).read_text(encoding="utf-8")
    )
    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    jsonschema.validate(
        stored,
        json.loads((schema_root / "worker_manager_execution_receipt.schema.json").read_text(encoding="utf-8")),
    )
    assert stored["state"] == "failed"
    assert stored["handoff_result_relative_path"] is None
    assert stored["handoff_result_sha256"] is None
    assert stored["token_usage"] == {
        "input_tokens": 900,
        "output_tokens": 88,
        "cache_read_tokens": 120,
        "cache_write_tokens": 0,
    }
    status = WorkflowManager(root).status(stored["request_id"])
    assert status["worker_execution_summary"]["jobs"] == 1
    assert status["worker_execution_summary"]["host_execution_states"]["failed"] == 1
    usage = build_usage_report(root, request_id=stored["request_id"])
    assert usage["jobs"] == 1
    assert usage["host_execution_states"]["failed"] == 1
    assert usage["token_usage"]["input_output_total"] == 988


def test_completed_host_job_can_report_a_blocked_bridge_outcome(tmp_path: Path) -> None:
    root, request_id, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)
    authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve this exact Worker C dispatch.",
        confirmed_by_author=True,
    )
    result_path = root / "tasks" / "handoffs" / "results" / f"{handoff_id}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps({
        "protocol_version": "1.2",
        "handoff_id": handoff_id,
        "request_id": request_id,
        "worker": "worker_c",
        "execution_lane": "model_worker",
        "status": "blocked",
        "summary": "Official instructions require an author decision.",
        "output_files": [],
    }), encoding="utf-8")

    receipt = record_execution(
        root,
        preview["plan_id"],
        job_id="job-host-completed-bridge-blocked",
        session_id="ses-host-completed-bridge-blocked",
        model_id="opencode-go/model-fixture-beta",
        state="completed",
        started_at="2026-11-09T10:10:00+08:00",
        finished_at="2026-11-09T10:11:00+08:00",
        result_summary="The Worker job terminated normally and returned a blocked task outcome.",
        input_tokens=140,
        output_tokens=35,
    )
    assert receipt["state"] == "completed"
    report = build_usage_report(root, request_id=request_id)
    assert report["host_execution_states"] == {"completed": 1, "failed": 0, "cancelled": 0}
    assert report["bridge_result_outcomes"] == {
        "completed": 0, "blocked": 1, "failed": 0, "not_written": 0
    }
    assert report["execution_records"][0]["host_execution_state"] == "completed"
    assert report["execution_records"][0]["bridge_result_status"] == "blocked"
    assert report["token_usage"]["input_output_total"] == 175


def test_failed_host_job_cannot_authorize_a_completed_bridge_result(tmp_path: Path) -> None:
    root, request_id, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)
    authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve this exact Worker C dispatch.",
        confirmed_by_author=True,
    )
    result_path = root / "tasks" / "handoffs" / "results" / f"{handoff_id}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps({
        "protocol_version": "1.2",
        "handoff_id": handoff_id,
        "request_id": request_id,
        "worker": "worker_c",
        "execution_lane": "model_worker",
        "status": "completed",
        "summary": "This result claims completion.",
        "output_files": [],
    }), encoding="utf-8")

    with pytest.raises(DispatchPreviewError, match="failed/cancelled host execution"):
        record_execution(
            root,
            preview["plan_id"],
            job_id="job-host-failed-bridge-completed",
            session_id="ses-host-failed-bridge-completed",
            model_id="opencode-go/model-fixture-beta",
            state="failed",
            started_at="2026-11-09T10:10:00+08:00",
            finished_at="2026-11-09T10:11:00+08:00",
            result_summary="The Worker Manager reports failure.",
            input_tokens=140,
            output_tokens=35,
        )
    assert not (
        root / "tasks" / "worker_manager" / "execution_receipts"
        / f"{preview['plan_id']}.json"
    ).exists()


def test_completed_worker_cannot_record_execution_without_bridge_result(tmp_path: Path) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)
    authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve the planned Worker C attempt.",
        confirmed_by_author=True,
    )

    with pytest.raises(DispatchPreviewError, match="did not write its required Bridge result file"):
        record_execution(
            root,
            preview["plan_id"],
            job_id="job-fixture-completed-001",
            session_id="ses-fixture-completed-001",
            model_id="opencode-go/model-fixture-beta",
            state="completed",
            started_at="2026-11-09T10:10:00+08:00",
            finished_at="2026-11-09T10:11:00+08:00",
            result_summary="The host reported completion without a Bridge result.",
        )



def test_pre_start_verification_rejects_inventory_changed_after_author_approval(
    tmp_path: Path,
) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, inventory_relative = _preview_for_authorization(root, handoff_id)
    authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve this exact Worker C dispatch.",
        confirmed_by_author=True,
    )

    inventory_path = root / inventory_relative
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    inventory["active_models"] = [{"model_id": "opencode-go/model-fixture-alpha"}]
    inventory_path.write_text(json.dumps(inventory), encoding="utf-8")

    with pytest.raises(DispatchPreviewError, match="model inventory changed after dispatch preview"):
        verify_authorized_dispatch(root, preview["plan_id"])

def test_execution_receipt_is_indexed_and_usage_report_verifies_its_hash(
    tmp_path: Path,
) -> None:
    root, request_id, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)
    authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve this exact Worker C execution.",
        confirmed_by_author=True,
    )

    result_path = root / "tasks" / "handoffs" / "results" / f"{handoff_id}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps({
        "protocol_version": "1.2",
        "handoff_id": handoff_id,
        "request_id": request_id,
        "worker": "worker_c",
        "execution_lane": "model_worker",
        "status": "completed",
        "summary": "The selected journal requirements were checked.",
        "output_files": [],
    }), encoding="utf-8")

    execution = {
        "job_id": "job-usage-fixture-001",
        "session_id": "ses-usage-fixture-001",
        "model_id": "opencode-go/model-fixture-beta",
        "state": "completed",
        "started_at": "2026-11-09T10:10:00+08:00",
        "finished_at": "2026-11-09T10:11:30+08:00",
        "result_summary": "Worker C completed the official journal audit.",
        "input_tokens": 1500,
        "output_tokens": 450,
        "cache_read_tokens": 900,
        "cache_write_tokens": 25,
    }
    receipt = record_execution(root, preview["plan_id"], **execution)

    events_dir = root / "state" / "workflows" / "events" / request_id
    event_files = sorted(events_dir.glob("*.json"))
    audit_events = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in event_files
        if json.loads(path.read_text(encoding="utf-8")).get("event_type")
        == "worker_execution_recorded"
    ]
    assert len(audit_events) == 1
    event = audit_events[0]
    assert event["receipt_id"] == receipt["receipt_id"]
    assert event["worker_execution_receipt_sha256"] == receipt["receipt_sha256"]
    assert event["token_usage"]["input_tokens"] == 1500

    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    jsonschema.validate(
        event,
        json.loads((schema_root / "workflow_event.schema.json").read_text(encoding="utf-8")),
    )

    status = WorkflowManager(root).status(request_id)
    assert status["worker_execution_summary"]["jobs"] == 1
    assert status["worker_execution_summary"]["host_execution_states"] == {
        "completed": 1, "failed": 0, "cancelled": 0
    }
    assert status["current_stage"]["status"] == "in_progress"

    report = build_usage_report(root, request_id=request_id)
    jsonschema.validate(
        report,
        json.loads((schema_root / "worker_manager_usage_report.schema.json").read_text(encoding="utf-8")),
    )
    assert report["jobs"] == 1
    assert report["host_execution_states"] == {
        "completed": 1, "failed": 0, "cancelled": 0
    }
    assert report["bridge_result_outcomes"] == {
        "completed": 1, "blocked": 0, "failed": 0, "not_written": 0
    }
    assert report["execution_records"][0]["host_execution_state"] == "completed"
    assert report["execution_records"][0]["bridge_result_status"] == "completed"
    assert report["token_usage"]["input_tokens"] == 1500
    assert report["token_usage"]["output_tokens"] == 450
    assert report["token_usage"]["input_output_total"] == 1950
    assert report["token_usage"]["cache_read_tokens"] == 900
    assert report["token_usage"]["cache_write_tokens"] == 25
    assert report["token_usage"]["cache_tokens_included_in_input_output_total"] is False
    assert report["group_by_worker_model"][0]["worker_role"] == "worker_c"
    assert report["execution_records"][0]["duration_seconds"] == 90
    assert report["performance"]["median_duration_seconds"] == 90
    assert report["performance"]["output_tokens_per_second"] == 5
    assert report["integrity_issues"] == []

    # Replaying the same host-reported result repairs a missing event if needed,
    # but cannot duplicate a receipt or usage row.
    replay = record_execution(root, preview["plan_id"], **execution)
    assert replay["idempotent_replay"] is True
    assert replay["receipt_id"] == receipt["receipt_id"]
    assert WorkflowManager(root).status(request_id)["worker_execution_summary"]["jobs"] == 1
    assert build_usage_report(root, request_id=request_id)["jobs"] == 1


def test_usage_report_excludes_receipt_whose_bytes_no_longer_match_workflow_event(
    tmp_path: Path,
) -> None:
    root, request_id, handoff_id = _prepared_worker_c_handoff(tmp_path)
    preview, _ = _preview_for_authorization(root, handoff_id)
    authorize_dispatch(
        root,
        preview["plan_id"],
        basis="I approve this exact Worker C execution.",
        confirmed_by_author=True,
    )
    result_path = root / "tasks" / "handoffs" / "results" / f"{handoff_id}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps({
        "handoff_id": handoff_id,
        "request_id": request_id,
        "worker": "worker_c",
        "execution_lane": "model_worker",
        "status": "completed",
        "summary": "Completed.",
        "output_files": [],
    }), encoding="utf-8")
    receipt = record_execution(
        root,
        preview["plan_id"],
        job_id="job-tamper-fixture-001",
        session_id="ses-tamper-fixture-001",
        model_id="opencode-go/model-fixture-beta",
        state="completed",
        started_at="2026-11-09T10:10:00+08:00",
        finished_at="2026-11-09T10:11:00+08:00",
        result_summary="Completed.",
        input_tokens=100,
        output_tokens=20,
    )
    (root / receipt["receipt_relative_path"]).write_text("{}\n", encoding="utf-8")

    report = build_usage_report(root, request_id=request_id)
    assert report["jobs"] == 0
    assert report["token_usage"]["input_tokens"] is None
    assert len(report["integrity_issues"]) == 1
    assert "SHA-256 differs" in report["integrity_issues"][0]["issue"]

