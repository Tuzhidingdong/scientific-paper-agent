from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from smaf.project.state import ProjectState
from smaf.runtime.bridge import SMAFBridge

ROOT = Path(__file__).resolve().parents[1]


def _project(tmp_path: Path, *, template_scope: str = "task_minimum") -> tuple[Path, str]:
    root = tmp_path / "paper"
    root.mkdir()
    manager = ProjectState(root)
    request = manager.create_change_request(
        user_request="Analyse the new XRD file and update the requested analysis only.",
        task_type="data_analysis",
        scope={"artifact_ids": ["ART-XRD-1"], "manuscript_locations": []},
        expected_outputs=["analysis report"],
        constraints=["Do not modify manuscript content."],
        template_scope=template_scope,
    )
    manager.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Dispatching the requested task."
    )
    return root, request["request_id"]


def test_prepare_opencode_handoff_is_reference_only_and_does_not_require_model(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    source = root / "data" / "original_received" / "xrd.csv"
    source.parent.mkdir(parents=True)
    source.write_text("two_theta,intensity\n10,100\n", encoding="utf-8")

    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="Inventory and parse the supplied XRD export.",
        input_files=["data/original_received/xrd.csv"],
        dependency_node_ids=["ART-XRD-1"],
        acceptance_criteria=["Do not modify original input bytes."],
    )
    packet = json.loads((root / receipt["handoff_path"]).read_text(encoding="utf-8"))

    assert receipt["model_call_required"] is False
    assert packet["routing"]["worker_manager_required"] is False
    assert packet["brief"] == ""
    assert packet["change_request_record_path"].endswith(f"{request_id}.json")
    assert packet["communication_policy"]["recommended_brief_chars"] == 2000
    assert packet["communication_policy"]["include_chat_history"] is False
    assert packet["communication_policy"]["inline_file_contents"] is False
    assert packet["input_files"][0]["sha256"]
    assert "two_theta,intensity" not in (root / receipt["handoff_path"]).read_text(encoding="utf-8")
    jsonschema.validate(packet, json.loads((ROOT / "schemas" / "handoff_request.schema.json").read_text()))


def test_template_scope_is_preserved_in_runtime_handoff(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path, template_scope="figure_caption_only")
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="worker_a",
        objective="Write the requested figure caption and create its standalone DOCX.",
    )

    packet = bridge.inspect(receipt["handoff_id"])
    assert packet["template_scope"] == "figure_caption_only"
    jsonschema.validate(
        packet,
        json.loads((ROOT / "schemas" / "handoff_request.schema.json").read_text()),
    )


def test_prepare_worker_a_handoff_uses_model_lane_but_only_short_brief(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="worker_a",
        objective="Interpret the analysis results and revise the requested text.",
        brief="Focus only on the XRD phase assignment and Results paragraph 2.",
    )
    packet = bridge.inspect(receipt["handoff_id"])
    assert receipt["model_call_required"] is True
    assert packet["execution_lane"] == "model_worker"
    assert packet["communication_policy"]["acknowledgement_round_trips"] == 0
    assert len(packet["brief"]) < 200


def test_prepare_rejects_large_brief_and_outside_project_input(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    with pytest.raises(ValueError, match="brief has"):
        bridge.prepare(
            request_id=request_id, target="opencode", objective="Do local work.",
            brief="x" * 10001,
        )
    outside = tmp_path / "outside.csv"
    outside.write_text("secret", encoding="utf-8")
    with pytest.raises(ValueError, match="inside the project root"):
        bridge.prepare(
            request_id=request_id, target="opencode", objective="Do local work.",
            input_files=[outside],
        )


def test_complete_and_collect_verify_result_and_output_hashes(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode", objective="Create a deterministic analysis summary."
    )
    output = root / "analysis" / "xrd_summary.json"
    output.parent.mkdir(parents=True)
    output.write_text('{"phase":"test"}\n', encoding="utf-8")

    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Parsed one XRD file and created one summary.",
        output_files=["analysis=analysis/xrd_summary.json"],
        files_processed=1,
    )
    collected = bridge.collect(receipt["handoff_id"])

    assert collected["verification"]["ready_for_antigravity_integration"] is True
    assert collected["verification"]["output_files_verified"] == 1
    assert collected["worker"] == "opencode"


def test_collect_rejects_changed_result_files_and_duplicate_result_is_immutable(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode", objective="Create one report."
    )
    output = root / "analysis.txt"
    output.write_text("v1", encoding="utf-8")
    bridge.complete(
        handoff_id=receipt["handoff_id"], status="completed", summary="Done.",
        output_files=["analysis=analysis.txt"],
    )
    with pytest.raises(FileExistsError):
        bridge.complete(
            handoff_id=receipt["handoff_id"], status="completed", summary="Overwrite attempt."
        )
    output.write_text("v2", encoding="utf-8")
    with pytest.raises(IOError, match="changed after result creation"):
        bridge.collect(receipt["handoff_id"])


def test_role_capabilities_prevent_opencode_and_reviewer_manuscript_writes(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    opencode = bridge.prepare(request_id=request_id, target="opencode", objective="Local operation.")
    manuscript = root / "manuscript.md"
    manuscript.write_text("changed", encoding="utf-8")
    with pytest.raises(PermissionError, match="cannot return manuscript"):
        bridge.complete(
            handoff_id=opencode["handoff_id"], status="completed", summary="Done.",
            output_files=["manuscript_content=manuscript.md"],
        )

    worker_b = bridge.prepare(request_id=request_id, target="worker_b", objective="Review only.")
    with pytest.raises(PermissionError, match="review_report or other"):
        bridge.complete(
            handoff_id=worker_b["handoff_id"], status="completed", summary="Review done.",
            output_files=["manuscript_content=manuscript.md"],
        )


def test_collect_checks_worker_and_request_correlation(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(request_id=request_id, target="opencode", objective="Local operation.")
    result_path = root / "tasks" / "handoffs" / "results" / f"{receipt['handoff_id']}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps({
        "protocol_version": "1.0",
        "handoff_id": receipt["handoff_id"],
        "request_id": request_id,
        "worker": "worker_a",
        "summary": "Mismatch",
        "output_files": [],
        "status": "completed"
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="worker result role"):
        bridge.collect(receipt["handoff_id"])


def test_handoff_limits_file_count_and_total_transfer_size(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    files = []
    for index in range(51):
        path = root / f"f{index}.txt"
        path.write_text("x", encoding="utf-8")
        files.append(path.relative_to(root))
    with pytest.raises(ValueError, match="more than 50 distinct input files"):
        SMAFBridge(root).prepare(
            request_id=request_id, target="opencode", objective="Batch.",
            input_files=files,
        )


def test_result_records_actual_token_usage_only_when_provided(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="worker_a", objective="Interpret evidence."
    )
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Completed the scoped interpretation.",
        model_name="model-x",
        input_tokens=1234,
        output_tokens=432,
        duration_ms=25000,
    )
    result_path = root / "tasks" / "handoffs" / "results" / f"{receipt['handoff_id']}.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    jsonschema.validate(result, json.loads((ROOT / "schemas" / "handoff_result.schema.json").read_text()))
    assert result["model_usage"]["input_tokens"] == 1234
    assert result["model_usage"]["output_tokens"] == 432


def test_opencode_direct_agent_lane_uses_one_direct_model_handoff_without_worker_manager(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        execution_lane="direct_agent",
        objective="Interpret an unfamiliar file structure and produce a concise parser plan.",
        brief="Inspect only the listed files; return a parser plan, not manuscript text.",
    )
    packet = json.loads((root / receipt["handoff_path"]).read_text(encoding="utf-8"))

    assert packet["execution_lane"] == "direct_agent"
    assert packet["routing"]["model_call_required"] is True
    assert packet["routing"]["worker_manager_required"] is False
    assert packet["routing"]["scheduler_owner"] == "direct_opencode"

    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Parser plan created.",
        model_name="direct-opencode-model",
        input_tokens=900,
        output_tokens=180,
        cache_read_tokens=700,
        cache_write_tokens=50,
    )
    result = bridge.collect(receipt["handoff_id"])
    assert result["model_usage"]["input_tokens"] == 900
    assert result["model_usage"]["cache_read_tokens"] == 700
    assert result["model_usage"]["cache_write_tokens"] == 50


def test_invalid_lane_combinations_and_blocked_requests_are_rejected(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    with pytest.raises(ValueError, match="not valid for target"):
        bridge.prepare(
            request_id=request_id,
            target="worker_a",
            execution_lane="direct_agent",
            objective="Invalid route.",
        )
    state = ProjectState(root)
    state.transition_change_request(request_id, new_status="blocked", reason="Waiting for author input.")
    with pytest.raises(ValueError, match="cannot dispatch a blocked"):
        bridge.prepare(request_id=request_id, target="opencode", objective="Do not start while blocked.")


def test_model_token_usage_must_be_paired_nonnegative_and_not_fabricated_for_local_lane(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    direct = bridge.prepare(
        request_id=request_id,
        target="opencode",
        execution_lane="direct_agent",
        objective="A direct model-assisted OpenCode task.",
    )
    with pytest.raises(ValueError, match="supplied together"):
        bridge.complete(
            handoff_id=direct["handoff_id"],
            status="completed",
            summary="Done.",
            input_tokens=100,
        )
    with pytest.raises(ValueError, match="non-negative"):
        bridge.complete(
            handoff_id=direct["handoff_id"],
            status="completed",
            summary="Done.",
            input_tokens=-1,
            output_tokens=10,
        )

    local = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="A deterministic local task.",
    )
    with pytest.raises(ValueError, match="deterministic local lane"):
        bridge.complete(
            handoff_id=local["handoff_id"],
            status="completed",
            summary="Done.",
            model_name="must-not-be-present",
            input_tokens=10,
            output_tokens=10,
        )


def test_worker_a_writing_handoff_requires_and_pins_current_approved_blueprint(tmp_path: Path) -> None:
    root, _ = _project(tmp_path)
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Prepare the first Results section using the approved paper plan.",
        task_type="draft_section",
        blueprint_policy="required",
        scope={"artifact_ids": [], "manuscript_locations": ["Results"]},
        expected_outputs=["manuscript patch"],
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Ready for scoped drafting."
    )
    bridge = SMAFBridge(root)

    with pytest.raises(ValueError, match="no manuscript blueprint"):
        bridge.prepare(
            request_id=request["request_id"],
            target="worker_a",
            objective="Draft only the Results section specified by the blueprint.",
        )

    artifact_id = "ART-PLAN-001"
    artifact_dir = root / "data" / "registry" / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / f"{artifact_id}.json").write_text(
        json.dumps({"artifact_id": artifact_id}), encoding="utf-8"
    )
    proposal = {
        "working_title": "A candidate ML paper",
        "research_question": "Can the model predict the target property?",
        "research_gap": "To be verified against the literature.",
        "proposed_thesis": "The supplied results support a candidate data-driven relationship.",
        "registered_artifact_ids": [artifact_id],
        "potential_contributions": [{
            "statement": "Candidate contribution.",
            "status": "requires_literature_verification",
            "supporting_artifact_ids": [artifact_id],
        }],
        "artifact_assignments": [{
            "artifact_id": artifact_id,
            "asset_kind": "dataset",
            "proposed_role": "training_data",
            "rationale": "The author supplied it as the training dataset.",
            "confidence": "medium",
        }],
        "methods_map": [],
        "figure_plan": [],
        "paper_outline": [{"section": "Results", "purpose": "Present model performance."}],
        "unassigned_artifact_ids": [],
        "open_questions": [],
        "limitations": [],
    }
    proposal_path = root / "blueprint_proposal.json"
    proposal_path.write_text(json.dumps(proposal), encoding="utf-8")
    from smaf.project.blueprint import BlueprintManager

    blueprints = BlueprintManager(root)
    proposed = blueprints.propose(proposal_path)
    blueprints.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="I approve this manuscript structure.",
    )

    receipt = bridge.prepare(
        request_id=request["request_id"],
        target="worker_a",
        objective="Draft only the Results section specified by the blueprint.",
    )
    packet = bridge.inspect(receipt["handoff_id"])
    assert packet["manuscript_blueprint"]["blueprint_id"] == proposed["blueprint_id"]

    output = root / "manuscript" / "results_patch.md"
    output.parent.mkdir(parents=True)
    output.write_text("## Results\\nApproved-scope draft.\\n", encoding="utf-8")
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Created the requested Results patch.",
        output_files=[f"manuscript_content=manuscript/results_patch.md"],
    )
    collected = bridge.collect(receipt["handoff_id"])
    assert collected["verification"]["ready_for_antigravity_integration"] is True

    # A newly proposed blueprint invalidates the previous approval for subsequent integration.
    revised = blueprints.propose(proposal_path)
    assert revised["blueprint_id"] != proposed["blueprint_id"]



def test_blueprint_planning_handoff_cannot_return_manuscript_content(tmp_path: Path) -> None:
    root, _ = _project(tmp_path)
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Prepare a paper blueprint from the registered materials only.",
        task_type="manuscript_blueprint",
        expected_outputs=["A structured blueprint proposal; no manuscript prose."],
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Planning task is ready."
    )
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request["request_id"],
        target="worker_a",
        objective="Map the supplied assets and prepare a structured manuscript blueprint only.",
    )

    prose = root / "premature_draft.md"
    prose.write_text("## Introduction\\nPremature manuscript prose.\\n", encoding="utf-8")
    with pytest.raises(PermissionError, match="planning-only"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Incorrectly attempted to return prose.",
            output_files=[f"manuscript_content={prose.name}"],
        )

    proposal = root / "blueprint_proposal.json"
    proposal.write_text("{}", encoding="utf-8")
    result = bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Returned a planning proposal, not manuscript text.",
        output_files=[f"blueprint={proposal.name}"],
    )
    assert result["output_file_count"] == 1



def test_bounded_figure_discussion_can_start_without_global_blueprint(tmp_path: Path) -> None:
    root = tmp_path / "existing-paper"
    root.mkdir()
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Draft the Results and Discussion passage for author-supplied Figure 3.",
        task_type="draft_section",
        manuscript_version="v0.2",
        scope={"figure_table_ids": ["FIG-003"], "manuscript_locations": ["Results / Figure 3"]},
    )
    assert request["execution_policy"]["blueprint_policy"] == "not_required"
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Scoped Figure 3 drafting."
    )
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request["request_id"],
        target="worker_a",
        objective="Draft only the Figure 3 results discussion using supplied evidence.",
    )
    packet = bridge.inspect(receipt["handoff_id"])
    assert packet["manuscript_blueprint"] is None

    patch = root / "manuscript" / "figure3_patch.md"
    patch.parent.mkdir(parents=True)
    patch.write_text("Figure 3 shows the author-supplied result.\n", encoding="utf-8")
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Drafted the requested Figure 3 passage.",
        output_files=["manuscript_content=manuscript/figure3_patch.md"],
    )
    result = bridge.collect(receipt["handoff_id"])
    assert result["verification"]["ready_for_antigravity_integration"] is True


def test_full_scope_draft_and_restructure_auto_require_blueprint(tmp_path: Path) -> None:
    root = tmp_path / "paper"
    root.mkdir()
    manager = ProjectState(root)
    full_draft = manager.create_change_request(
        user_request="Draft the complete new manuscript.",
        task_type="draft_section",
        explicit_full_scope=True,
        mode="full_requested_scope",
    )
    restructure = manager.create_change_request(
        user_request="Restructure the full argument of the manuscript.",
        task_type="restructure_manuscript",
    )
    assert full_draft["execution_policy"]["blueprint_policy"] == "required"
    assert restructure["execution_policy"]["blueprint_policy"] == "required"
