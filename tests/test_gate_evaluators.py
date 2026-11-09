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
    assert len(manager.gate_evaluators.registry["gates"]) == 44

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




def _render_review_fixture(root: Path) -> tuple[str, str, str, str]:
    manuscript = root / "manuscript"
    manuscript.mkdir(parents=True, exist_ok=True)
    source = manuscript / "draft.docx"
    pdf = manuscript / "rendered" / "draft.pdf"
    page = manuscript / "rendered" / "page-0001.png"
    report_path = manuscript / "rendered" / "render_review.json"
    pdf.parent.mkdir(parents=True, exist_ok=True)

    source.write_bytes(b"PK\x03\x04fixture-docx-bytes")
    pdf.write_bytes(b"%PDF-1.4\nfixture-pdf")
    page.write_bytes(b"\x89PNG\r\n\x1a\nfixture-page-image")
    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    report = {
        "schema_version": "1.0",
        "status": "RENDERED_VISUAL_REVIEW_PENDING",
        "created_at": "2026-11-09T04:00:00+00:00",
        "source_document": {
            "relative_path": "manuscript/draft.docx",
            "size_bytes": source.stat().st_size,
            "sha256": digest(source),
        },
        "pdf": {
            "relative_path": "manuscript/rendered/draft.pdf",
            "size_bytes": pdf.stat().st_size,
            "sha256": digest(pdf),
            "page_count": 1,
        },
        "rendered_pages": [{
            "page_number": 1,
            "relative_path": "manuscript/rendered/page-0001.png",
            "size_bytes": page.stat().st_size,
            "sha256": digest(page),
        }],
        "render_tools": {
            "libreoffice": "LibreOffice 25",
            "pdfinfo": "Poppler 25",
            "pdftoppm": "Poppler 25",
            "dpi": 120,
        },
        "visual_review": {
            "status": "PENDING",
            "automated_visual_verdict": False,
            "instruction": "Inspect page images manually.",
        },
    }
    report_path.write_text(json.dumps(report), encoding="utf-8")
    return (
        "manuscript/draft.docx",
        "manuscript/rendered/render_review.json",
        digest(source),
        digest(report_path),
    )


def test_optional_render_condition_survives_registry_and_run_schemas(tmp_path: Path) -> None:
    root, manager = _manager(tmp_path)
    from smaf.runtime.workflow import _registry_path

    repository_root = _registry_path().parents[1]
    workflow_schema = json.loads(
        (repository_root / "schemas" / "task_workflow_registry.schema.json").read_text(
            encoding="utf-8"
        )
    )
    run_schema = json.loads(
        (repository_root / "schemas" / "workflow_run.schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.validate(manager.registry, workflow_schema)

    request_id = next(
        path.stem for path in (root / "tasks/change_requests/records").glob("CR-*.json")
    )
    run_path = root / "state" / "workflows" / "records" / f"{request_id}.json"
    run_record = json.loads(run_path.read_text(encoding="utf-8"))
    jsonschema.validate(run_record, run_schema)
    render_stage = next(
        item for item in run_record["stages"]
        if item["id"] == "optional_rendered_page_preflight"
    )
    assert render_stage["required"] is False
    assert render_stage["when"] == "rendered_page_review_is_requested_or_required_by_layout_risk"


def test_rendered_page_review_schema_accepts_structured_author_review(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    schema = json.loads(
        (root / "schemas" / "gate_evidence.schema.json").read_text(encoding="utf-8")
    )
    evidence = {
        "gate_id": "author_has_reviewed_changed_content_before_final_acceptance",
        "kind": "author_decision",
        "decision": "approve",
        "basis": "The changed scientific content and rendered layout were reviewed.",
        "evidence_refs": [{
            "relative_path": "manuscript/rendered/render_review.json",
            "sha256": "a" * 64,
        }],
        "rendered_page_review": {
            "reviewed": True,
            "report_refs": [{
                "relative_path": "manuscript/rendered/render_review.json",
                "sha256": "a" * 64,
            }],
            "disposition": "acceptable_with_limitations",
            "findings": [{
                "report_relative_path": "manuscript/rendered/render_review.json",
                "page_number": 2,
                "category": "caption",
                "severity": "minor",
                "disposition": "accepted",
                "observation": "Caption wraps to one additional line but remains readable.",
            }],
            "reviewer_note": "One minor caption-wrap issue was accepted.",
        },
    }
    jsonschema.validate(evidence, schema)

    invalid = dict(
        evidence,
        rendered_page_review=dict(evidence["rendered_page_review"], reviewed=False),
    )
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(invalid, schema)


def test_optional_render_stage_is_conditionally_registered_and_not_required(tmp_path: Path) -> None:
    _, manager = _manager(tmp_path)
    workflow = next(
        item for item in manager.registry["workflows"] if item["id"] == "manuscript_writing"
    )
    stages = workflow["stages"]
    render_index = next(
        i for i, item in enumerate(stages) if item["id"] == "optional_rendered_page_preflight"
    )
    author_index = next(i for i, item in enumerate(stages) if item["id"] == "author_review")
    stage = stages[render_index]
    assert stage["required"] is False
    assert stage["when"] == "rendered_page_review_is_requested_or_required_by_layout_risk"
    assert stage["actor"] == "python"
    assert stage["mode"] == "deterministic"
    assert render_index < author_index


def test_render_review_gate_binds_every_page_to_the_exact_composed_docx(tmp_path: Path) -> None:
    root, manager = _manager(tmp_path)
    from smaf.manuscript.rendering import RENDER_GATE_ID

    docx_relative, report_relative, docx_hash, _ = _render_review_fixture(root)
    stage = {"gate": RENDER_GATE_ID}
    composition_event = {
        "event_type": "stage_completed",
        "stage_id": "deterministic_docx_composition",
        "gate_evaluation": {
            "verified_evidence_refs": [{"relative_path": docx_relative, "sha256": docx_hash}]
        },
    }
    render_stage_evidence = {
        "verified_render_review_reports": [report_relative],
        "trigger_codes": ["author_request"],
        "trigger_basis": "The author explicitly requested a PDF and page-image layout check.",
    }
    result = manager.gate_evaluators.evaluate_machine(
        stage,
        render_stage_evidence,
        context={"workflow_events": [composition_event]},
    )
    assert result["accepted"] is True
    assert result["machine_checks"]["page_count"] == 1
    assert result["machine_checks"]["rendered_pages_visual_approval"] == "PENDING"

    assert result["machine_checks"]["trigger_codes"] == ["author_request"]
    with pytest.raises(GateEvaluationError, match="trigger_codes must be a non-empty unique subset"):
        manager.gate_evaluators.evaluate_machine(
            stage,
            {
                "verified_render_review_reports": [report_relative],
                "trigger_codes": [],
                "trigger_basis": "",
            },
            context={"workflow_events": [composition_event]},
        )


def test_render_review_gate_rejects_tampered_page_image(tmp_path: Path) -> None:
    root, manager = _manager(tmp_path)
    from smaf.manuscript.rendering import RENDER_GATE_ID

    docx_relative, report_relative, docx_hash, _ = _render_review_fixture(root)
    (root / "manuscript" / "rendered" / "page-0001.png").write_bytes(b"tampered page")
    composition_event = {
        "event_type": "stage_completed",
        "stage_id": "deterministic_docx_composition",
        "gate_evaluation": {
            "verified_evidence_refs": [{"relative_path": docx_relative, "sha256": docx_hash}]
        },
    }
    with pytest.raises(GateEvaluationError, match="rendered page hash/size mismatch"):
        manager.gate_evaluators.evaluate_machine(
            {"gate": RENDER_GATE_ID},
            {
                "verified_render_review_reports": [report_relative],
                "trigger_codes": ["known_layout_defect"],
                "trigger_basis": "The prior review identified a clipped table.",
            },
            context={"workflow_events": [composition_event]},
        )


def test_author_review_must_reference_and_acknowledge_rendered_pages_when_rendered(
    tmp_path: Path,
) -> None:
    root, manager = _manager(tmp_path)
    docx_relative, report_relative, docx_hash, report_hash = _render_review_fixture(root)
    stage = {"gate": "author_has_reviewed_changed_content_before_final_acceptance"}
    render_stage_evidence = {
        "verified_render_review_reports": [report_relative],
        "trigger_codes": ["figure_table_or_caption_change"],
        "trigger_basis": "The Change Request changes the table placement and caption wrapping.",
    }
    render_event = {
        "event_type": "stage_completed",
        "stage_id": "optional_rendered_page_preflight",
        "evidence": render_stage_evidence,
        "gate_evaluation": {
            "verified_evidence_refs": [
                {"relative_path": report_relative, "sha256": report_hash}
            ]
        },
    }

    composition_event = {
        "event_type": "stage_completed",
        "stage_id": "deterministic_docx_composition",
        "gate_evaluation": {
            "verified_evidence_refs": [
                {"relative_path": docx_relative, "sha256": docx_hash}
            ]
        },
    }
    render_context = {"workflow_events": [composition_event, render_event]}
    evidence = {
        "gate_id": stage["gate"],
        "kind": "author_decision",
        "decision": "approve",
        "basis": "I inspected the rendered pages and page images, including the table and figure breaks.",
        "evidence_refs": [{"relative_path": report_relative, "sha256": report_hash}],
        "rendered_page_review": {
            "reviewed": True,
            "report_refs": [{"relative_path": report_relative, "sha256": report_hash}],
            "disposition": "acceptable",
            "findings": [],
            "reviewer_note": "All rendered pages were inspected; no layout defects were found.",
        },
    }
    result = manager.gate_evaluators.evaluate_manual(
        stage, evidence, context=render_context
    )
    assert result["accepted"] is True
    assert result["rendered_page_review_status"] == "VISUAL_REVIEW_RECORDED"
    assert result["rendered_page_review"]["finding_count"] == 0
    assert result["rendered_page_review"]["bundle_revalidated_at_author_review"] is True

    report_path = root / report_relative
    original_report_bytes = report_path.read_bytes()
    report_path.write_bytes(original_report_bytes + b"\n")
    changed_report_reference = {
        "relative_path": report_relative,
        "sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
    }
    tampered_evidence = dict(
        evidence,
        evidence_refs=[changed_report_reference],
        rendered_page_review=dict(
            evidence["rendered_page_review"],
            report_refs=[changed_report_reference],
        ),
    )
    with pytest.raises(GateEvaluationError, match="exact hash recorded by preflight"):
        manager.gate_evaluators.evaluate_manual(
            stage, tampered_evidence, context=render_context
        )
    report_path.write_bytes(original_report_bytes)

    page_path = root / "manuscript" / "rendered" / "page-0001.png"
    original_page_bytes = page_path.read_bytes()
    page_path.write_bytes(original_page_bytes + b"tampered-after-preflight")
    with pytest.raises(GateEvaluationError, match="rendered page hash/size mismatch"):
        manager.gate_evaluators.evaluate_manual(
            stage, evidence, context=render_context
        )
    page_path.write_bytes(original_page_bytes)

    not_scheduled_evidence = dict(
        evidence,
        basis="I reviewed the changed scientific content.",
        evidence_refs=[],
    )
    not_scheduled_evidence.pop("rendered_page_review")
    not_scheduled = manager.gate_evaluators.evaluate_manual(
        stage,
        not_scheduled_evidence,
        context={"workflow_events": []},
    )
    assert not_scheduled["accepted"] is True
    assert not_scheduled["rendered_page_review_status"] == "NOT_SCHEDULED"

    without_report = dict(evidence, evidence_refs=[])
    with pytest.raises(GateEvaluationError, match="must reference every rendered-page report"):
        manager.gate_evaluators.evaluate_manual(
            stage, without_report, context=render_context
        )

    without_structured_review = dict(evidence)
    without_structured_review.pop("rendered_page_review")
    with pytest.raises(GateEvaluationError, match="requires a structured rendered_page_review"):
        manager.gate_evaluators.evaluate_manual(
            stage, without_structured_review, context=render_context
        )

    false_review = dict(
        evidence,
        rendered_page_review=dict(evidence["rendered_page_review"], reviewed=False),
    )
    with pytest.raises(GateEvaluationError, match="reviewed must be true"):
        manager.gate_evaluators.evaluate_manual(
            stage, false_review, context=render_context
        )

    major_unresolved = {
        "report_relative_path": report_relative,
        "page_number": 1,
        "category": "clipping",
        "severity": "major",
        "disposition": "accepted",
        "observation": "The right edge of the table is clipped.",
    }
    unsafe_review = dict(
        evidence,
        rendered_page_review=dict(
            evidence["rendered_page_review"],
            disposition="acceptable_with_limitations",
            findings=[major_unresolved],
        ),
    )
    with pytest.raises(GateEvaluationError, match="major rendered-page finding cannot be accepted"):
        manager.gate_evaluators.evaluate_manual(
            stage, unsafe_review, context=render_context
        )

    accepted_minor = {
        "report_relative_path": report_relative,
        "page_number": 1,
        "category": "caption",
        "severity": "minor",
        "disposition": "accepted",
        "observation": "The caption wraps to one additional line but remains readable.",
    }
    limited_review = dict(
        evidence,
        rendered_page_review=dict(
            evidence["rendered_page_review"],
            disposition="acceptable_with_limitations",
            findings=[accepted_minor],
            reviewer_note="One minor caption-wrap issue was accepted.",
        ),
    )
    limited_result = manager.gate_evaluators.evaluate_manual(
        stage, limited_review, context=render_context
    )
    assert limited_result["accepted"] is True
    assert limited_result["rendered_page_review"]["disposition"] == "acceptable_with_limitations"
    assert limited_result["rendered_page_review"]["accepted_findings"] == 1
