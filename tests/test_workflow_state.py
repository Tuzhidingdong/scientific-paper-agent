from __future__ import annotations

from pathlib import Path

import pytest

from smaf.project.state import ProjectState
from smaf.runtime.bridge import SMAFBridge
from smaf.runtime.workflow import WorkflowError, WorkflowManager


def _request(tmp_path: Path, task_type: str = "data_analysis") -> tuple[Path, str]:
    root = tmp_path / "paper"
    root.mkdir()
    state = ProjectState(root)
    request = state.create_change_request(
        user_request=f"Exercise the {task_type} workflow.",
        task_type=task_type,
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Workflow test is ready."
    )
    return root, request["request_id"]


def _complete_opencode_stage(root: Path, request_id: str) -> None:
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="Complete the current deterministic workflow stage for this test.",
    )
    output = root / "analysis" / f"{receipt['workflow']['stage_id']}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text('{"fixture": true}\n', encoding="utf-8")
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Deterministic stage completed.",
        output_files=[f"analysis={output.relative_to(root).as_posix()}"],
    )
    bridge.collect(receipt["handoff_id"])


def test_workflow_run_is_a_frozen_snapshot_and_events_are_append_only(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    status = manager.start(request_id)
    record_path = root / status["record_path"]
    original = record_path.read_bytes()

    assert status["workflow_id"] == "scientific_analysis"
    assert status["current_stage"]["id"] == "resolve_sources_and_conditions"
    assert status["workflow_registry_sha256"]

    _complete_opencode_stage(root, request_id)

    assert record_path.read_bytes() == original
    updated = manager.status(request_id)
    assert updated["current_stage"]["id"] == "deterministic_computation"
    assert updated["event_count"] >= 3


def test_bridge_rejects_wrong_actor_lane_and_duplicate_stage_dispatch(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    bridge = SMAFBridge(root)

    with pytest.raises(WorkflowError, match="requires opencode/deterministic"):
        bridge.prepare(request_id=request_id, target="worker_a", objective="Wrong stage.")

    first = bridge.prepare(request_id=request_id, target="opencode", objective="Correct first stage.")
    with pytest.raises(WorkflowError, match="in_progress"):
        bridge.prepare(request_id=request_id, target="opencode", objective="Duplicate dispatch.")

    bridge.complete(handoff_id=first["handoff_id"], status="blocked", summary="Needs metadata.")
    result = bridge.collect(first["handoff_id"])
    assert result["verification"]["workflow_status"] == "blocked"

    with pytest.raises(WorkflowError, match="in_progress|blocked"):
        bridge.prepare(request_id=request_id, target="opencode", objective="Retry without resume.")


def test_failed_stage_must_be_resumed_before_a_new_handoff(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    bridge = SMAFBridge(root)
    first = bridge.prepare(request_id=request_id, target="opencode", objective="Fail intentionally.")
    bridge.complete(handoff_id=first["handoff_id"], status="failed", summary="Tool unavailable.")
    bridge.collect(first["handoff_id"])

    manager = WorkflowManager(root)
    resumed = manager.resume(request_id, reason="The local reader is now available.")
    assert resumed["current_stage"]["status"] == "pending"
    second = bridge.prepare(request_id=request_id, target="opencode", objective="Retry after resume.")
    assert second["workflow"]["stage_id"] == first["workflow"]["stage_id"]


def test_mandatory_stage_cannot_be_skipped_and_optional_stage_requires_false_condition(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)

    with pytest.raises(WorkflowError, match="only a conditional stage"):
        manager.skip_optional_stage(
            request_id,
            stage_id="resolve_sources_and_conditions",
            reason="Try to skip required deterministic work.",
            condition_false=True,
        )

    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(root, request_id)
    status = manager.status(request_id)
    assert status["current_stage"]["id"] == "scientific_interpretation"

    with pytest.raises(WorkflowError, match="condition-false"):
        manager.skip_optional_stage(
            request_id,
            stage_id="scientific_interpretation",
            reason="No interpretation requested.",
            condition_false=False,
        )
    skipped = manager.skip_optional_stage(
        request_id,
        stage_id="scientific_interpretation",
        reason="The request asks only for deterministic numerical outputs.",
        condition_false=True,
    )
    assert skipped["current_stage"]["id"] == "register_outputs_and_dependencies"
    assert skipped["stages"][2]["status"] == "skipped"


def test_control_stage_requires_registered_actor_and_sequence(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path, "project_initialization")
    manager = WorkflowManager(root)
    status = manager.start(request_id)
    stage = status["current_stage"]
    assert stage["actor"] == "antigravity"

    with pytest.raises(WorkflowError, match="not 'author'"):
        manager.complete_manual_stage(
            request_id,
            stage_id=stage["id"],
            actor="author",
            reason="Wrong actor.",
        )
    manager.complete_manual_stage(
        request_id,
        stage_id=stage["id"],
        actor="antigravity",
        reason="Project scope has been recorded.",
    )
    assert manager.status(request_id)["current_stage"]["id"] == "initialise_or_reconcile_workspace"


def test_workflow_start_refuses_terminal_change_requests(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    ProjectState(root).transition_change_request(
        request_id, new_status="completed", reason="Terminal fixture."
    )
    with pytest.raises(WorkflowError, match="status"):
        WorkflowManager(root).start(request_id)
