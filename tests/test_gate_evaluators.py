from __future__ import annotations

import hashlib
import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from smaf.project.state import ProjectState
from smaf.project.registry import DataRegistry
from smaf.ingestion.inventory import inventory_directory, write_jsonl
from smaf.runtime.gates import GateEvaluationError, GateEvaluatorRegistry
from smaf.runtime.workflow import WorkflowManager


def _manager(tmp_path: Path) -> tuple[Path, WorkflowManager]:
    root = tmp_path / "gate-project"
    root.mkdir()
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Test evaluator registry contracts.",
        task_type="data_analysis",
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Evaluator tests."
    )
    manager = WorkflowManager(root)
    manager.start(request["request_id"])
    return root, manager


def _verified_output(root: Path) -> tuple[dict, dict]:
    output = root / "analysis" / "worker_report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"observations": ["fixture"]}), encoding="utf-8")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    reference = {"relative_path": output.relative_to(root).as_posix(), "sha256": digest}
    manifest = {**reference, "size_bytes": output.stat().st_size}
    return reference, manifest


def _worker_evidence(gate_id: str, reference: dict, outcome: str = "EVIDENCE_RECORDED") -> dict:
    return {
        "gate_id": gate_id,
        "kind": "worker_evidence",
        "outcome": outcome,
        "basis": "A fixture report records the evidence used by this stage.",
        "evidence_refs": [reference],
        "limitations": [],
        "author_questions": [],
    }


def test_all_workflow_gates_have_one_exact_evaluator_mapping(tmp_path: Path) -> None:
    _, manager = _manager(tmp_path)
    manager.gate_evaluators.validate_workflow_registry(manager.registry["workflows"])
    assert len(manager.gate_evaluators.registry["gates"]) == 43

    figure_workflow = next(
        item for item in manager.registry["workflows"] if item["id"] == "figure_table_update"
    )
    figure_record_stage = next(
        item for item in figure_workflow["stages"]
        if item["id"] == "immutable_figure_record_registration"
    )
    assert figure_record_stage["gate"] == "immutable_figure_record_registration"
    assert figure_record_stage["actor"] == "python"
    assert figure_record_stage["mode"] == "deterministic"
    assert "immutable_figure_record_registration" in figure_workflow["current_route"]
    assert "immutable_figure_record_registration" in figure_workflow["target_route"]


def test_worker_evidence_is_recorded_not_scientifically_passed(tmp_path: Path) -> None:
    root, manager = _manager(tmp_path)
    request_id = next(p.stem for p in (root / "tasks/change_requests/records").glob("CR-*.json"))
    stage = manager.status(request_id)["current_stage"]
    reference, manifest = _verified_output(root)

    evaluation = manager.gate_evaluators.evaluate_worker_evidence(
        stage, _worker_evidence(stage["gate"], reference), [manifest]
    )

    assert evaluation["outcome"] == "EVIDENCE_RECORDED"
    assert evaluation["accepted"] is True
    assert evaluation["scientific_validity_assessed"] is False


def test_worker_cannot_claim_pass_and_needs_author_blocks_stage(tmp_path: Path) -> None:
    root, manager = _manager(tmp_path)
    request_id = next(p.stem for p in (root / "tasks/change_requests/records").glob("CR-*.json"))
    stage = manager.status(request_id)["current_stage"]
    reference, manifest = _verified_output(root)

    invalid = _worker_evidence(stage["gate"], reference, "PASS")
    with pytest.raises(GateEvaluationError, match="worker gate outcome"):
        manager.gate_evaluators.evaluate_worker_evidence(stage, invalid, [manifest])

    needs_author = _worker_evidence(stage["gate"], reference, "NEEDS_AUTHOR")
    needs_author["author_questions"] = ["Please confirm the measurement interpretation."]
    evaluation = manager.gate_evaluators.evaluate_worker_evidence(stage, needs_author, [manifest])
    assert evaluation["accepted"] is False
    assert evaluation["outcome"] == "NEEDS_AUTHOR"


def test_worker_evidence_must_reference_a_verified_handoff_output(tmp_path: Path) -> None:
    root, manager = _manager(tmp_path)
    request_id = next(p.stem for p in (root / "tasks/change_requests/records").glob("CR-*.json"))
    stage = manager.status(request_id)["current_stage"]
    reference, manifest = _verified_output(root)
    forged = dict(reference, sha256="0" * 64)

    with pytest.raises(GateEvaluationError, match="SHA-256 mismatch"):
        manager.gate_evaluators.evaluate_worker_evidence(
            stage, _worker_evidence(stage["gate"], forged), [manifest]
        )

    with pytest.raises(GateEvaluationError, match="verified handoff output"):
        manager.gate_evaluators.evaluate_worker_evidence(
            stage, _worker_evidence(stage["gate"], reference), []
        )


def test_author_decision_is_checked_against_gate_specific_allowed_values(tmp_path: Path) -> None:
    _, manager = _manager(tmp_path)
    stage = {"gate": "explicit_author_release_approval_exists"}
    evidence = {
        "gate_id": stage["gate"],
        "kind": "author_decision",
        "decision": "release",
        "basis": "The author explicitly approved the final package for release.",
        "evidence_refs": [],
    }
    evaluation = manager.gate_evaluators.evaluate_manual(stage, evidence)
    assert evaluation["accepted"] is True
    assert evaluation["outcome"] == "DECISION_RECORDED"

    evidence["decision"] = "approve"
    rejected = manager.gate_evaluators.evaluate_manual(stage, evidence)
    assert rejected["accepted"] is False
    assert rejected["outcome"] == "DECISION_NOT_ACCEPTED"


def test_machine_blueprint_evaluator_requires_verified_approval_flag(tmp_path: Path) -> None:
    _, manager = _manager(tmp_path)
    stage = {"gate": "latest_blueprint_is_approved_and_pinned"}
    with pytest.raises(GateEvaluationError, match="required true fields"):
        manager.gate_evaluators.evaluate_machine(
            stage,
            {"blueprint_id": "BP-1", "blueprint_version": 2, "approval_verified": False},
        )

    passed = manager.gate_evaluators.evaluate_machine(
        stage,
        {"blueprint_id": "BP-1", "blueprint_version": 2, "approval_verified": True},
    )
    assert passed["outcome"] == "PASS"
    assert passed["scientific_validity_assessed"] is False


def test_workflow_run_fails_closed_when_pinned_gate_registry_changes(tmp_path: Path) -> None:
    _, manager = _manager(tmp_path)
    manager.gate_evaluators.registry_sha256 = "0" * 64
    request_id = next(p.stem for p in (manager.project_root / "tasks/change_requests/records").glob("CR-*.json"))
    from smaf.runtime.workflow import WorkflowError
    with pytest.raises(WorkflowError, match="gate evaluator registry hash differs"):
        manager.status(request_id)


def test_gate_registry_rejects_duplicate_or_missing_gate_mapping(tmp_path: Path) -> None:
    _, manager = _manager(tmp_path)
    entries = manager.gate_evaluators.registry["gates"]
    original = list(entries)
    try:
        manager.gate_evaluators.registry["gates"] = original + [dict(original[0])]
        with pytest.raises(GateEvaluationError, match="duplicate gate IDs"):
            manager.gate_evaluators._validate_registry_shape()
    finally:
        manager.gate_evaluators.registry["gates"] = original

def test_protocol_12_schema_requires_gate_evidence_for_completed_results(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / "schemas" / "handoff_result.schema.json").read_text(encoding="utf-8"))
    result = {
        "protocol_version": "1.2",
        "handoff_id": "HND-test",
        "request_id": "CR-test",
        "worker": "opencode",
        "execution_lane": "deterministic_local",
        "completed_at": "2026-11-08T00:00:00Z",
        "status": "completed",
        "summary": "Fixture completed.",
        "output_files": [{
            "kind": "analysis", "relative_path": "analysis/out.json",
            "file_name": "out.json", "size_bytes": 2, "sha256": "a" * 64
        }],
        "quality_gate_results": {
            "figure_qc_reports_verified": [],
            "manuscript_content_docx_verified": []
        },
        "changed_node_ids": [],
        "stale_node_ids": [],
        "open_items": [],
        "gate_evidence": {
            "gate_id": "source_ids_fields_units_and_known_conditions_are_registered",
            "kind": "worker_evidence",
            "outcome": "EVIDENCE_RECORDED",
            "basis": "The output report records the process evidence.",
            "evidence_refs": [{"relative_path": "analysis/out.json", "sha256": "a" * 64}]
        },
        "gate_evidence_file": {
            "relative_path": "decisions/gate.json", "size_bytes": 128, "sha256": "b" * 64
        }
    }
    jsonschema.validate(result, schema)
    without_evidence = dict(result)
    without_evidence.pop("gate_evidence")
    without_evidence.pop("gate_evidence_file")
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(without_evidence, schema)


def test_workflow_dispatches_machine_gate_to_local_registry_evaluator(tmp_path: Path) -> None:
    root = tmp_path / "registered-project"
    root.mkdir()
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Register one received instrument export.",
        task_type="register_new_material",
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Starting registry integrity test."
    )
    workflow = WorkflowManager(root)
    workflow.start(request["request_id"])
    stage = workflow.status(request["request_id"])["current_stage"]
    assert stage["gate"] == "source_and_registered_copy_hashes_match"

    source = tmp_path / "source.csv"
    source.write_text("x,y\\n1,3\\n", encoding="utf-8")
    DataRegistry(root).register([source], source_class="instrument_export")

    context = workflow.authorize_handoff(
        request["request_id"], target="opencode", execution_lane="deterministic_local"
    )
    handoff_id = "HND-machine-gate-test"
    workflow.reserve_handoff(
        request["request_id"],
        workflow_context=context,
        handoff_id=handoff_id,
        target="opencode",
        lane="deterministic_local",
    )
    status = workflow.complete_handoff_stage(
        request["request_id"],
        stage_id=stage["id"],
        handoff_id=handoff_id,
        actor="opencode",
        result_status="completed",
        result_path="tasks/handoffs/results/HND-machine-gate-test.json",
        result_sha256="a" * 64,
        gate_evidence=None,
        verified_outputs=[],
        machine_context={"packet": {"input_files": []}, "verified_outputs": []},
        enforce_gate_evidence=True,
    )
    completed = next(item for item in status["stages"] if item["id"] == stage["id"])
    assert completed["status"] == "completed"
    assert completed["gate_evaluation"]["evaluator_id"] == "evaluate_data_registry_integrity"
    assert completed["gate_evaluation"]["outcome"] == "PASS"

