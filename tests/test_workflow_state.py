from __future__ import annotations

from pathlib import Path
import hashlib
import json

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
    import sys

    from smaf.project.computational_provenance import ComputationalRunRegistry
    from smaf.project.registry import DataRegistry

    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="Complete the current deterministic workflow stage for this test.",
    )
    stage_id = receipt["workflow"]["stage_id"]
    stage_gate = receipt["workflow"]["stage_gate"]
    output = root / "analysis" / f"{stage_id}.json"
    output.parent.mkdir(parents=True, exist_ok=True)

    if stage_gate == "script_parameters_software_version_and_output_hashes_are_recorded":
        registry = DataRegistry(root)
        artifacts = registry.list_artifacts()
        if not artifacts:
            source = root / "test-fixtures" / "workflow_computation_input.csv"
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text("x,y\\n1,2\\n", encoding="utf-8")
            artifacts = registry.register([source], source_class="instrument_export")
        script = root / "scripts" / "workflow_fixture_computation.py"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text("print('workflow computation fixture')\\n", encoding="utf-8")
        source_output = root / "analysis" / "workflow_fixture_computation.csv"
        source_output.write_text("x,y\\n1,2\\n", encoding="utf-8")
        run = ComputationalRunRegistry(root).register({
            "script_relative_path": "scripts/workflow_fixture_computation.py",
            "command_argv": ["python", "scripts/workflow_fixture_computation.py"],
            "input_artifact_ids": [artifacts[0]["artifact_id"]],
            "parameters": {"fixture": True},
            "software_versions": {"python": sys.version.split()[0]},
            "output_paths": ["analysis/workflow_fixture_computation.csv"],
        })
        output = root / run["relative_path"]
        output_kind = "other"
    else:
        output.write_text(json.dumps({"fixture": True}), encoding="utf-8")
        output_kind = "analysis"

    evidence = {
        "gate_id": stage_gate,
        "kind": "worker_evidence",
        "outcome": "EVIDENCE_RECORDED",
        "basis": "The deterministic fixture wrote the expected stage output.",
        "evidence_refs": [{
            "relative_path": output.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        }],
        "limitations": ["Fixture evidence does not establish scientific validity."],
        "author_questions": [],
    }
    evidence_path = root / "decisions" / f"{stage_id}_gate.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Deterministic stage completed.",
        output_files=[f"{output_kind}={output.relative_to(root).as_posix()}"],
        gate_evidence_file=evidence_path,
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
    request_path = root / "tasks" / "change_requests" / "records" / f"{request_id}.json"
    condition_evidence_path = root / "decisions" / "scientific_interpretation_skip.json"
    condition_evidence_path.parent.mkdir(parents=True, exist_ok=True)
    condition_evidence_path.write_text(
        json.dumps({
            "condition_id": status["current_stage"]["when"],
            "condition_result": False,
            "evaluated_by": "antigravity",
            "basis": "The request asks only for deterministic numerical outputs and does not request scientific interpretation.",
            "source_refs": [{
                "relative_path": request_path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(request_path.read_bytes()).hexdigest(),
            }],
        }, indent=2),
        encoding="utf-8",
    )
    with pytest.raises(WorkflowError, match="cannot verify structured condition evidence"):
        manager.skip_optional_stage(
            request_id,
            stage_id="scientific_interpretation",
            reason="A reason without evidence is insufficient.",
            condition_false=True,
            evidence_file=root / "missing-condition-evidence.json",
        )
    skipped = manager.skip_optional_stage(
        request_id,
        stage_id="scientific_interpretation",
        reason="The request asks only for deterministic numerical outputs.",
        condition_false=True,
        evidence_file=condition_evidence_path,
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
    evidence_path = root / "decisions" / "project_scope_gate_evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps({
        "gate_id": stage["gate"],
        "kind": "control_attestation",
        "outcome": "RECORDED",
        "basis": "The project identity and request scope were explicitly recorded.",
        "evidence_refs": [],
    }), encoding="utf-8")
    manager.complete_manual_stage(
        request_id,
        stage_id=stage["id"],
        actor="antigravity",
        reason="Project scope has been recorded.",
        evidence_file=evidence_path,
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


def test_skip_condition_evidence_must_match_registered_condition_and_source_hashes(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(root, request_id)
    stage = manager.status(request_id)["current_stage"]

    source = root / "analysis" / "condition_basis.txt"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("Evidence used to evaluate the optional condition.", encoding="utf-8")
    evidence_path = root / "decisions" / "condition_evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)

    evidence_path.write_text(json.dumps({
        "condition_id": "a-different-condition",
        "condition_result": False,
        "evaluated_by": "antigravity",
        "basis": "Condition is false.",
    }), encoding="utf-8")
    with pytest.raises(WorkflowError, match="does not match the exact condition"):
        manager.skip_optional_stage(
            request_id, stage_id=stage["id"], reason="Skip.", condition_false=True,
            evidence_file=evidence_path,
        )

    evidence_path.write_text(json.dumps({
        "condition_id": stage["when"],
        "condition_result": False,
        "evaluated_by": "antigravity",
        "basis": "The request does not require scientific interpretation.",
        "source_refs": [{
            "relative_path": source.relative_to(root).as_posix(),
            "sha256": "0" * 64,
        }],
    }), encoding="utf-8")
    with pytest.raises(WorkflowError, match="source reference hash"):
        manager.skip_optional_stage(
            request_id, stage_id=stage["id"], reason="Skip.", condition_false=True,
            evidence_file=evidence_path,
        )


def test_runtime_registry_rejects_invalid_actor_mode_and_optional_condition():
    manager = WorkflowManager(Path(__file__).resolve().parents[1])
    original = manager.registry
    try:
        manager.registry = json.loads(json.dumps(original))
        workflow = next(item for item in manager.registry["workflows"] if item["id"] == "scientific_analysis")
        workflow["stages"][0]["actor"] = "worker_a"
        with pytest.raises(WorkflowError, match="invalid actor/mode pair"):
            manager._validate_registry()

        manager.registry = json.loads(json.dumps(original))
        workflow = next(item for item in manager.registry["workflows"] if item["id"] == "scientific_analysis")
        workflow["stages"][2]["when"] = ""
        with pytest.raises(WorkflowError, match="must declare a non-empty"):
            manager._validate_registry()
    finally:
        manager.registry = original
