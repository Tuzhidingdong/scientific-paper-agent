from __future__ import annotations

from pathlib import Path
import hashlib
import json
import multiprocessing
import os
import time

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



def _hold_workflow_lock_process(root: str, request_id: str, ready) -> None:
    manager = WorkflowManager(root)
    with manager._locked(request_id):
        ready.set()
        time.sleep(120)


def _complete_opencode_stage(
    root: Path, request_id: str, *, declare_changes: bool = True,
    add_downstream: bool = False, declare_stale: bool = True,
    extra_changed_node_id: str | None = None, extra_changed_node_bound: bool = False,
    recompute_claim_after_stale: bool = False,
    missing_claim_evidence_link: bool = False,
) -> None:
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
    changed_node_ids: list[str] = []
    stale_node_ids: list[str] = []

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
            "change_request_id": request_id,
            "script_relative_path": "scripts/workflow_fixture_computation.py",
            "command_argv": ["python", "scripts/workflow_fixture_computation.py"],
            "input_artifact_ids": [artifacts[0]["artifact_id"]],
            "parameters": {"fixture": True},
            "software_versions": {"python": sys.version.split()[0]},
            "output_paths": ["analysis/workflow_fixture_computation.csv"],
        })
        changed_node_ids = [run["run_id"], *run["output_artifact_ids"]]
        if extra_changed_node_id is not None:
            from smaf.project.dependencies import DependencyGraph

            DependencyGraph(root).register_node(
                extra_changed_node_id,
                "claim",
                change_request_id=request_id if extra_changed_node_bound else None,
            )
            changed_node_ids.append(extra_changed_node_id)
        if add_downstream:
            from smaf.project.dependencies import DependencyGraph

            graph = DependencyGraph(root)
            output_artifact_id = run["output_artifact_ids"][0]
            from smaf.project.records import ManuscriptRecordRegistry

            records = ManuscriptRecordRegistry(root)
            records.register_evidence(
                {
                    "evidence_id": "EVD-dependency-fixture",
                    "evidence_type": "computational_output",
                    "description": "Computed output registered for dependency reconciliation testing.",
                    "source": {"path_or_identifier": output_artifact_id, "sha256": next(item["sha256"] for item in registry.list_artifacts() if item["artifact_id"] == output_artifact_id)},
                    "verification_status": "verified",
                    "verified_by": "fixture",
                    "verified_at": "2026-11-08T08:00:00Z",
                },
                change_request_id=request_id,
            )
            records.register_claim(
                {
                    "claim_id": "CLM-dependency-fixture",
                    "statement": "The computed result changes under the test condition.",
                    "claim_type": "derived_finding",
                    "status": "supported",
                    "supporting_evidence_ids": ["EVD-dependency-fixture"],
                    "contradictory_evidence_ids": [],
                    "analysis_or_reasoning": "Fixture claim linked to its computed evidence.",
                    "limitations": ["Test fixture only."],
                },
                change_request_id=request_id,
            )
            figure_dir = root / "figures" / "workflow-fixture"
            figure_dir.mkdir(parents=True, exist_ok=True)
            script_path = root / "scripts" / "workflow_figure_fixture.py"
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text("print('figure fixture')\\n", encoding="utf-8")
            def figure_file(name: str, content: str):
                path = figure_dir / name
                path.write_text(content, encoding="utf-8")
                data = path.read_bytes()
                return {
                    "relative_path": path.relative_to(root).as_posix(),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "size_bytes": len(data),
                }
            script_bytes = script_path.read_bytes()
            script_record = {
                "relative_path": script_path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(script_bytes).hexdigest(),
                "size_bytes": len(script_bytes),
            }
            outputs = {
                "pdf": figure_file("figure.pdf", "%PDF-fixture"),
                "svg": figure_file("figure.svg", "<svg/>"),
                "tif": figure_file("figure.tif", "TIFF-fixture"),
                "png": figure_file("figure.png", "PNG-fixture"),
            }
            source_record = next(item for item in registry.list_artifacts() if item["artifact_id"] == output_artifact_id)
            qc_report = {
                "status": "PASS_WITH_VISUAL_REVIEW",
                "source_artifact_ids": [output_artifact_id],
                "source_hashes": [source_record["sha256"]],
                "source_script": script_record["relative_path"],
                "source_script_sha256": script_record["sha256"],
                "files": {key: str(root / value["relative_path"]) for key, value in outputs.items()},
            }
            qc_path = figure_dir / "figure.qc.json"
            qc_path.write_text(json.dumps(qc_report), encoding="utf-8")
            qc_bytes = qc_path.read_bytes()
            outputs["qc_json"] = {
                "relative_path": qc_path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(qc_bytes).hexdigest(),
                "size_bytes": len(qc_bytes),
            }
            records.register_figure(
                {
                    "figure_id": "FIG-dependency-fixture",
                    "figure_kind": "figure",
                    "version": "1",
                    "caption": "Figure 1. Workflow fixture.",
                    "figure_spec": {"profile": "single_column", "width_mm": 89},
                    "source_artifact_ids": [output_artifact_id],
                    "claim_ids": ["CLM-dependency-fixture"],
                    "source_script": script_record,
                    "outputs": outputs,
                    "created_at": "2026-11-08T08:00:00Z",
                },
                change_request_id=request_id,
            )
            from smaf.project.records import register_passages_from_manuscript
            from smaf.manuscript.composer import TEMPLATE_ID, compose_manuscript, create_structured_template

            passage_package = root / "manuscript" / "workflow-fixture.content.json"
            passage_package.parent.mkdir(parents=True, exist_ok=True)
            passage_package.write_text(json.dumps({
                "schema_version": "1.0",
                "document": {
                    "document_class": "manuscript_fragment",
                    "article_type": "original_research",
                    "template_id": TEMPLATE_ID,
                    "components": [{
                        "slot": "results",
                        "paragraphs": ["The computed result is described in this fixture paragraph."],
                    }],
                },
                "passage_bindings": [{
                    "passage_id": "TXT-dependency_fixture",
                    "slot": "results",
                    "paragraph_index": 0,
                    "claim_ids": ["CLM-dependency-fixture"],
                    "figure_ids": ["FIG-dependency-fixture"],
                }],
            }), encoding="utf-8")
            passage_template = create_structured_template(root / "manuscript" / "workflow-template.docx")
            passage_docx = compose_manuscript(
                passage_package, passage_template, root / "manuscript" / "workflow-fixture.docx"
            )
            register_passages_from_manuscript(
                root, passage_package, passage_docx, change_request_id=request_id
            )
            graph.add_edge(
                output_artifact_id, "EVD-dependency-fixture",
                edge_type="supports", reason="Fixture evidence is grounded in this computed artifact.",
                change_request_id=request_id,
            )
            if not missing_claim_evidence_link:
                graph.add_edge(
                    "EVD-dependency-fixture", "CLM-dependency-fixture",
                    edge_type="supports", reason="Fixture evidence supports the manuscript claim.",
                    change_request_id=request_id,
                )
            graph.add_edge(
                output_artifact_id, "FIG-dependency-fixture",
                edge_type="derived_from", reason="Fixture figure is rendered from this registered artifact.",
                change_request_id=request_id,
            )
            graph.add_edge(
                "CLM-dependency-fixture", "FIG-dependency-fixture",
                edge_type="illustrates", reason="Fixture figure illustrates the claim.",
                change_request_id=request_id,
            )
            if declare_stale:
                impacted = graph.propagate_stale(
                    output_artifact_id,
                    reason="Fixture recomputation changed an upstream result.",
                    change_request_id=request_id,
                )
                stale_node_ids = [item["node_id"] for item in impacted]
                if recompute_claim_after_stale:
                    graph.mark_current(
                        "EVD-dependency-fixture",
                        reason="The evidence was regenerated after the upstream output changed.",
                        verified_by="fixture",
                        change_request_id=request_id,
                    )
                    graph.mark_current(
                        "CLM-dependency-fixture",
                        reason="The claim was recomputed from the refreshed evidence.",
                        verified_by="fixture",
                        change_request_id=request_id,
                    )
                    changed_node_ids.extend(["EVD-dependency-fixture", "CLM-dependency-fixture"])
                elif missing_claim_evidence_link:
                    graph.mark_current(
                        "CLM-dependency-fixture",
                        reason="The fixture declares this claim as edited but intentionally leaves its evidence link missing.",
                        verified_by="fixture",
                        change_request_id=request_id,
                    )
                    changed_node_ids.append("CLM-dependency-fixture")
        if not declare_changes:
            changed_node_ids = []
        if not declare_stale:
            stale_node_ids = []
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
        changed_node_ids=changed_node_ids,
        stale_node_ids=stale_node_ids,
        gate_evidence_file=evidence_path,
    )
    bridge.collect(receipt["handoff_id"])


def _skip_interpretation_stage(root: Path, request_id: str, manager: WorkflowManager) -> None:
    status = manager.status(request_id)
    stage = status["current_stage"]
    assert stage["id"] == "scientific_interpretation"
    request_path = root / "tasks" / "change_requests" / "records" / f"{request_id}.json"
    evidence_path = root / "decisions" / "skip_scientific_interpretation.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps({
        "condition_id": stage["when"],
        "condition_result": False,
        "evaluated_by": "antigravity",
        "basis": "The fixture tests deterministic computation and dependency reconciliation only.",
        "source_refs": [{
            "relative_path": request_path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(request_path.read_bytes()).hexdigest(),
        }],
    }), encoding="utf-8")
    manager.skip_optional_stage(
        request_id,
        stage_id=stage["id"],
        reason="The fixture does not request scientific interpretation.",
        condition_false=True,
        evidence_file=evidence_path,
    )


def _dependency_reconciliation_evidence(root: Path, request_id: str, *, include_refs: bool = True) -> Path:
    run_paths = sorted((root / "data/registry/computations/runs").glob("RUN-*.json"))
    refs = []
    if include_refs:
        for path in run_paths:
            refs.append({
                "relative_path": path.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            })
    evidence_path = root / "decisions" / "dependency_reconciliation.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps({
        "gate_id": "derived_artifacts_and_real_dependency_edges_are_registered",
        "kind": "control_attestation",
        "outcome": "RECORDED",
        "basis": "The collected computation, registered outputs, graph edges and stale propagation were inspected.",
        "evidence_refs": refs,
    }), encoding="utf-8")
    return evidence_path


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


def test_dependency_reconciliation_updates_change_request_only_after_graph_matches(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(root, request_id, add_downstream=True)
    _skip_interpretation_stage(root, request_id, manager)

    request_record_path = root / "tasks/change_requests/records" / f"{request_id}.json"
    original_request_bytes = request_record_path.read_bytes()
    stage = manager.status(request_id)["current_stage"]
    assert stage["id"] == "register_outputs_and_dependencies"
    evidence = _dependency_reconciliation_evidence(root, request_id)
    status = manager.complete_manual_stage(
        request_id,
        stage_id=stage["id"],
        actor="antigravity",
        reason="The computed artifact lineage and downstream stale state were reconciled.",
        evidence_file=evidence,
    )

    assert status["current_stage"] is None
    completed = next(item for item in status["stages"] if item["id"] == stage["id"])
    assert completed["gate_evaluation"]["evaluator_id"] == "evaluate_dependency_reconciliation"
    assert completed["gate_evaluation"]["outcome"] == "RECORDED"
    provenance = completed["gate_evaluation"]["machine_checks"]["claim_evidence_figure_provenance"]
    assert provenance["claim_ids_verified"] == ["CLM-dependency-fixture"]
    assert provenance["figure_table_ids_verified"] == ["FIG-dependency-fixture"]
    assert provenance["manuscript_passage_ids_verified"] == ["TXT-dependency_fixture"]
    assert provenance["evidence_ids_verified"] == ["EVD-dependency-fixture"]
    assert provenance["persistent_record_checks"]["claim_record_ids_verified"] == ["CLM-dependency-fixture"]
    assert provenance["persistent_record_checks"]["evidence_record_ids_verified"] == ["EVD-dependency-fixture"]
    assert request_record_path.read_bytes() == original_request_bytes
    request = ProjectState(root).get_change_request(request_id)
    assert len(request["registered_run_ids"]) == 1
    assert any(
        event.get("event_type") == "change_request_dependency_reconciliation_recorded"
        for event in request["event_history"]
    )
    assert len(request["changed_artifact_ids"]) == 1
    assert request["changed_node_ids"] == sorted([
        request["registered_run_ids"][0],
        request["changed_artifact_ids"][0],
    ])
    assert request["stale_node_ids"] == [
        "CLM-dependency-fixture", "EVD-dependency-fixture",
        "FIG-dependency-fixture", "TXT-dependency_fixture",
    ]
    assert request["stale_artifact_ids"] == []
    assert request["dependency_impact"] == [
        "CLM-dependency-fixture", "EVD-dependency-fixture",
        "FIG-dependency-fixture", "TXT-dependency_fixture",
    ]


def test_dependency_reconciliation_accepts_node_recomputed_after_initial_stale_propagation(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(
        root,
        request_id,
        add_downstream=True,
        recompute_claim_after_stale=True,
    )
    _skip_interpretation_stage(root, request_id, manager)

    stage = manager.status(request_id)["current_stage"]
    evidence = _dependency_reconciliation_evidence(root, request_id)
    status = manager.complete_manual_stage(
        request_id,
        stage_id=stage["id"],
        actor="antigravity",
        reason="The downstream claim was recomputed after the original stale propagation.",
        evidence_file=evidence,
    )
    request = ProjectState(root).get_change_request(request_id)

    assert status["current_stage"] is None
    assert request["changed_node_ids"] == sorted([
        request["registered_run_ids"][0],
        request["changed_artifact_ids"][0],
        "EVD-dependency-fixture",
        "CLM-dependency-fixture",
    ])
    assert request["stale_node_ids"] == ["FIG-dependency-fixture", "TXT-dependency_fixture"]
    assert request["dependency_impact"] == [
        "CLM-dependency-fixture", "EVD-dependency-fixture",
        "FIG-dependency-fixture", "TXT-dependency_fixture",
    ]


def test_dependency_reconciliation_rejects_claim_without_evidence_support(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(
        root, request_id, add_downstream=True, missing_claim_evidence_link=True
    )
    _skip_interpretation_stage(root, request_id, manager)

    stage = manager.status(request_id)["current_stage"]
    evidence = _dependency_reconciliation_evidence(root, request_id)
    with pytest.raises(WorkflowError, match="claim node has no incoming supports edge from an EVD evidence node"):
        manager.complete_manual_stage(
            request_id, stage_id=stage["id"], actor="antigravity",
            reason="The fixture deliberately omits the claim evidence edge.",
            evidence_file=evidence,
        )
    assert manager.status(request_id)["current_stage"]["status"] == "pending"
    assert not any(
        event.get("event_type") == "change_request_dependency_reconciliation_recorded"
        for event in ProjectState(root).get_change_request(request_id)["event_history"]
    )


def test_dependency_reconciliation_blocks_when_worker_omits_computed_changed_nodes(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(root, request_id, declare_changes=False)
    _skip_interpretation_stage(root, request_id, manager)

    stage = manager.status(request_id)["current_stage"]
    evidence = _dependency_reconciliation_evidence(root, request_id)
    with pytest.raises(WorkflowError, match="do not declare all computed run/output nodes"):
        manager.complete_manual_stage(
            request_id, stage_id=stage["id"], actor="antigravity",
            reason="A deliberately incomplete changed-node declaration.",
            evidence_file=evidence,
        )
    assert manager.status(request_id)["current_stage"]["status"] == "pending"
    assert ProjectState(root).get_change_request(request_id)["registered_run_ids"] == []


def test_dependency_reconciliation_blocks_when_downstream_nodes_are_not_stale(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(root, request_id, add_downstream=True, declare_stale=False)
    _skip_interpretation_stage(root, request_id, manager)

    stage = manager.status(request_id)["current_stage"]
    evidence = _dependency_reconciliation_evidence(root, request_id)
    with pytest.raises(WorkflowError, match="was not marked STALE"):
        manager.complete_manual_stage(
            request_id, stage_id=stage["id"], actor="antigravity",
            reason="A deliberately incomplete stale propagation.",
            evidence_file=evidence,
        )



def test_dependency_reconciliation_rejects_changed_nodes_unbound_to_current_request(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(
        root,
        request_id,
        extra_changed_node_id="CLM-unbound-to-request",
        extra_changed_node_bound=False,
    )
    _skip_interpretation_stage(root, request_id, manager)

    stage = manager.status(request_id)["current_stage"]
    evidence = _dependency_reconciliation_evidence(root, request_id)
    with pytest.raises(WorkflowError, match="no registration/CURRENT event bound"):
        manager.complete_manual_stage(
            request_id,
            stage_id=stage["id"],
            actor="antigravity",
            reason="A deliberately unbound changed-node declaration.",
            evidence_file=evidence,
        )
    assert ProjectState(root).get_change_request(request_id)["registered_run_ids"] == []


def test_dependency_reconciliation_requires_all_run_record_references(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    manager = WorkflowManager(root)
    manager.start(request_id)
    _complete_opencode_stage(root, request_id)
    _complete_opencode_stage(root, request_id)
    _skip_interpretation_stage(root, request_id, manager)

    stage = manager.status(request_id)["current_stage"]
    evidence = _dependency_reconciliation_evidence(root, request_id, include_refs=False)
    with pytest.raises(WorkflowError, match="must reference every registered run record"):
        manager.complete_manual_stage(
            request_id, stage_id=stage["id"], actor="antigravity",
            reason="A deliberately unlinked reconciliation.",
            evidence_file=evidence,
        )



def test_workflow_os_lock_is_released_after_owner_process_terminates(tmp_path: Path) -> None:
    root, request_id = _request(tmp_path)
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    process = context.Process(
        target=_hold_workflow_lock_process,
        args=(str(root), request_id, ready),
    )
    manager = WorkflowManager(root)
    process.start()
    try:
        assert ready.wait(timeout=15), "lock owner process did not acquire the workflow lock"
        with pytest.raises(WorkflowError, match="locked by another process"):
            with manager._locked(request_id):
                pass
    finally:
        if process.is_alive():
            process.terminate()
        process.join(timeout=15)
        if process.is_alive():
            process.kill()
            process.join(timeout=5)

    assert process.exitcode is not None
    # The persistent lock file is only diagnostic metadata. The OS lock is
    # released automatically when the owner process exits, so acquisition works.
    with manager._locked(request_id):
        pass

    lock_path = root / "state" / "workflows" / "locks" / f"{request_id}.lock"
    lock_metadata = json.loads(lock_path.read_text(encoding="utf-8"))
    assert lock_metadata["request_id"] == request_id
    assert lock_metadata["pid"] == os.getpid()


def test_rendered_page_preflight_is_skippable_for_low_risk_text_only_change(
    tmp_path: Path,
) -> None:
    root, request_id = _request(tmp_path, task_type="draft_section")
    manager = WorkflowManager(root)
    manager.start(request_id)

    prior_stages = [
        ("approved_blueprint_gate", "runtime_bridge"),
        ("evidence_grounded_structured_content", "worker_a"),
        ("deterministic_docx_composition", "python"),
    ]
    with manager._locked(request_id):
        for stage_id, actor in prior_stages:
            manager._append_event_unlocked(
                request_id,
                {
                    "event_type": "stage_completed",
                    "stage_id": stage_id,
                    "actor": actor,
                    "reason": "Advance the fixture to the optional page-review decision.",
                },
            )

    current = manager.status(request_id)["current_stage"]
    assert current["id"] == "optional_rendered_page_preflight"
    evidence_path = root / "decisions" / "skip_rendered_page_preflight.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence = {
        "condition_id": "rendered_page_review_is_requested_or_required_by_layout_risk",
        "condition_result": False,
        "evaluated_by": "antigravity",
        "basis": (
            "This Change Request changes wording in two existing Results paragraphs only; "
            "it does not change page geometry, figures, tables, captions or section order."
        ),
    }
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")

    skipped = manager.skip_optional_stage(
        request_id,
        stage_id="optional_rendered_page_preflight",
        reason="The scoped edit has no rendered-layout impact.",
        evidence_file=evidence_path,
        condition_false=True,
    )
    render_stage = next(
        item for item in skipped["stages"]
        if item["id"] == "optional_rendered_page_preflight"
    )
    assert render_stage["status"] == "skipped"
    assert skipped["current_stage"]["id"] == "author_review"
    assert skipped["status"] == "in_progress"

    import jsonschema

    repository_root = Path(__file__).resolve().parents[1]
    event_schema = json.loads(
        (repository_root / "schemas" / "workflow_event.schema.json").read_text(
            encoding="utf-8"
        )
    )
    event_files = sorted(
        (root / "state" / "workflows" / "events" / request_id).glob("*.json")
    )
    skip_event = next(
        json.loads(path.read_text(encoding="utf-8"))
        for path in event_files
        if json.loads(path.read_text(encoding="utf-8")).get("event_type") == "stage_skipped"
    )
    jsonschema.validate(skip_event, event_schema)
    assert skip_event["condition_evaluation"]["evaluated_by"] == "antigravity"
    assert skip_event["condition_result"] is False
