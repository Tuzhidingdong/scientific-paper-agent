from __future__ import annotations

import json
import sys
from pathlib import Path

import jsonschema
import pytest

from smaf.project.blueprint import BlueprintManager, main as blueprint_main
from smaf.project.registry import DataRegistry

ROOT = Path(__file__).resolve().parents[1]


def _project(tmp_path: Path) -> tuple[Path, Path, str]:
    root = tmp_path / "paper"
    root.mkdir()
    source_file = root / "fixture-source.csv"
    source_file.write_text("x,y\n1,2\n", encoding="utf-8")
    artifact = DataRegistry(root).register(
        [source_file], source_class="instrument_export"
    )[0]
    artifact_id = artifact["artifact_id"]
    proposal = {
        "working_title": "A candidate title",
        "research_question": "Can the model predict the target property?",
        "research_gap": "The gap requires literature verification.",
        "proposed_thesis": "The supplied results may support a data-driven relationship.",
        "narrative_arc": [
            {
                "step": "Establish the evidence base",
                "argument": "The supplied data identify the system under study.",
                "supporting_artifact_ids": [artifact_id],
                "limitations": ["Sample identity requires author confirmation."]
            }
        ],
        "registered_artifact_ids": [artifact_id],
        "author_selected_artifact_ids": [artifact_id],
        "potential_contributions": [
            {
                "statement": "A candidate contribution from the supplied work.",
                "status": "requires_literature_verification",
                "supporting_artifact_ids": [artifact_id],
                "literature_checks_required": ["Compare with recent benchmark models."],
                "confidence": "low"
            }
        ],
        "artifact_assignments": [
            {
                "artifact_id": artifact_id,
                "asset_kind": "dataset",
                "proposed_role": "unassigned",
                "proposed_section": "",
                "related_artifact_ids": [],
                "rationale": "The file is registered but its scientific role is not yet clear.",
                "confidence": "unknown",
                "needs_author_confirmation": True,
                "notes": ""
            }
        ],
        "methods_map": [],
        "figure_plan": [],
        "paper_outline": [
            {
                "section": "Introduction",
                "subsections": ["Research context", "Research gap"],
                "purpose": "Establish the question and motivation.",
                "expected_claims": [],
                "supporting_artifact_ids": [],
                "planned_figure_ids": [],
                "author_notes": []
            }
        ],
        "unassigned_artifact_ids": [artifact_id],
        "open_questions": ["Confirm the source and role of the dataset."],
        "limitations": ["The contribution has not been checked against the literature."]
    }
    proposal_path = root / "blueprint_proposal.json"
    proposal_path.write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding="utf-8")
    return root, proposal_path, artifact_id


def test_blueprint_proposal_schema_and_artifact_coverage(tmp_path: Path) -> None:
    root, proposal_path, artifact_id = _project(tmp_path)
    proposal = json.loads(proposal_path.read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "schemas" / "manuscript_blueprint.schema.json").read_text())
    jsonschema.validate(proposal, schema)

    proposed = BlueprintManager(root).propose(proposal_path)
    assert proposed["current_approval_status"] == "pending_author_approval"
    assert proposed["proposal"]["registered_artifact_ids"] == [artifact_id]
    assert proposed["proposal"]["unassigned_artifact_ids"] == [artifact_id]
    assert proposed["blueprint_version"] == 1


def test_only_explicit_author_approval_opens_the_writing_gate(tmp_path: Path) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)

    with pytest.raises(PermissionError, match="explicit author decision"):
        manager.approve(
            proposed["blueprint_id"],
            decided_by="agent",
            author_approval=False,
            reason="The agent thinks it is ready."
        )
    with pytest.raises(ValueError, match="writing is blocked"):
        manager.require_approved()

    approved = manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="I approve the proposed research story and figure allocation."
    )
    assert approved["current_approval_status"] == "approved"
    assert BlueprintManager(root).require_approved()["blueprint_id"] == proposed["blueprint_id"]


def test_new_proposal_supersedes_old_approval_until_reapproved(tmp_path: Path) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    first = manager.propose(proposal_path)
    manager.approve(
        first["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approved version 1."
    )

    second = manager.propose(proposal_path)
    assert second["blueprint_version"] == 2
    assert second["supersedes_blueprint_id"] == first["blueprint_id"]
    with pytest.raises(ValueError, match="pending_author_approval"):
        manager.require_approved()


def test_author_can_request_changes_but_cannot_reapprove_unchanged_record(tmp_path: Path) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    changed = manager.request_changes(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Move the model comparison before feature interpretation."
    )
    assert changed["current_approval_status"] == "changes_requested"
    with pytest.raises(ValueError, match="changes_requested"):
        manager.approve(
            proposed["blueprint_id"],
            decided_by="author",
            author_approval=True,
            reason="Trying to approve the unchanged record."
        )


def test_blueprint_must_account_for_every_registered_artifact(tmp_path: Path) -> None:
    root, proposal_path, _ = _project(tmp_path)
    payload = json.loads(proposal_path.read_text(encoding="utf-8"))
    payload["artifact_assignments"] = []
    payload["unassigned_artifact_ids"] = []
    proposal_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="every registered artifact"):
        BlueprintManager(root).propose(proposal_path)



def test_newly_registered_artifacts_make_an_approved_blueprint_stale(tmp_path: Path) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approved before a new intake batch."
    )

    new_source = root / "new-intake.csv"
    new_source.write_text("x,y\n2,3\n", encoding="utf-8")
    DataRegistry(root).register([new_source], source_class="instrument_export")

    with pytest.raises(ValueError, match="registered artifact set has changed"):
        manager.require_approved()
    status = manager.latest()
    assert status["current_approval_status"] == "approved"


def test_non_selected_registered_artifacts_remain_unassigned(tmp_path: Path) -> None:
    root, proposal_path, selected_id = _project(tmp_path)
    other_source = root / "not-selected.csv"
    other_source.write_text("x,y\n3,4\n", encoding="utf-8")
    other_id = DataRegistry(root).register(
        [other_source], source_class="instrument_export"
    )[0]["artifact_id"]
    payload = json.loads(proposal_path.read_text(encoding="utf-8"))
    payload["registered_artifact_ids"].append(other_id)
    payload["artifact_assignments"].append({
        "artifact_id": other_id,
        "asset_kind": "figure_image",
        "proposed_role": "unassigned",
        "rationale": "The author did not select this asset for the current manuscript.",
        "confidence": "unknown",
    })
    payload["unassigned_artifact_ids"].append(other_id)
    proposal_path.write_text(json.dumps(payload), encoding="utf-8")

    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    assert proposed["proposal"]["author_selected_artifact_ids"] == [selected_id]
    snapshot_by_id = {
        item["artifact_id"]: item
        for item in proposed["artifact_snapshot"]["artifacts"]
    }
    assert snapshot_by_id[selected_id]["selected_for_manuscript"] is True
    assert snapshot_by_id[other_id]["selected_for_manuscript"] is False

    payload["artifact_assignments"][-1]["proposed_role"] = "figure_candidate"
    payload["unassigned_artifact_ids"].remove(other_id)
    proposal_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="outside author_selected_artifact_ids"):
        manager.propose(proposal_path)



def _blueprint_status_cli(root: Path, monkeypatch, capsys) -> dict:
    monkeypatch.setattr(
        sys,
        "argv",
        ["smaf-blueprint", "status", "--project-root", str(root)],
    )
    assert blueprint_main() == 0
    return json.loads(capsys.readouterr().out)


def test_blueprint_status_cli_without_blueprint(tmp_path: Path, monkeypatch, capsys) -> None:
    root, _, _ = _project(tmp_path)

    result = _blueprint_status_cli(root, monkeypatch, capsys)

    assert result["current_approval_status"] == "not_created"
    assert result["writing_allowed"] is False


def test_blueprint_status_cli_reports_pending_approval(tmp_path: Path, monkeypatch, capsys) -> None:
    root, proposal_path, _ = _project(tmp_path)
    proposed = BlueprintManager(root).propose(proposal_path)

    result = _blueprint_status_cli(root, monkeypatch, capsys)

    assert result["blueprint_id"] == proposed["blueprint_id"]
    assert result["current_approval_status"] == "pending_author_approval"
    assert result["writing_allowed"] is False
    assert "pending_author_approval" in result["writing_gate_reason"]


def test_blueprint_status_cli_reports_approved_blueprint(tmp_path: Path, monkeypatch, capsys) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="The author approves this blueprint.",
    )

    result = _blueprint_status_cli(root, monkeypatch, capsys)

    assert result["current_approval_status"] == "approved"
    assert result["writing_allowed"] is True


def test_blueprint_status_cli_blocks_changed_artifact_registry(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approved before the next intake batch.",
    )
    new_source = root / "new-intake.csv"
    new_source.write_text("x,y\n4,5\n", encoding="utf-8")
    DataRegistry(root).register([new_source], source_class="instrument_export")

    result = _blueprint_status_cli(root, monkeypatch, capsys)

    assert result["current_approval_status"] == "approved"
    assert result["writing_allowed"] is False
    assert "registered artifact set has changed" in result["writing_gate_reason"]


def test_blueprint_status_cli_reports_changes_requested(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    manager.request_changes(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Revise the narrative sequence.",
    )

    result = _blueprint_status_cli(root, monkeypatch, capsys)

    assert result["current_approval_status"] == "changes_requested"
    assert result["writing_allowed"] is False
    assert "changes_requested" in result["writing_gate_reason"]



def test_blueprint_snapshot_records_source_and_registry_hashes(tmp_path: Path) -> None:
    root, proposal_path, artifact_id = _project(tmp_path)
    proposed = BlueprintManager(root).propose(proposal_path)
    snapshot = proposed["artifact_snapshot"]
    snapshot_schema = json.loads(
        (ROOT / "schemas" / "blueprint_artifact_snapshot.schema.json").read_text()
    )

    jsonschema.validate(snapshot, snapshot_schema)

    assert snapshot["artifact_count"] == 1
    assert snapshot["artifacts"][0]["artifact_id"] == artifact_id
    assert snapshot["artifacts"][0]["selected_for_manuscript"] is True
    assert len(snapshot["artifacts"][0]["sha256"]) == 64
    assert len(snapshot["artifacts"][0]["registry_record_sha256"]) == 64


def test_approved_blueprint_is_invalidated_when_source_bytes_change(tmp_path: Path) -> None:
    root, proposal_path, artifact_id = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approve the exact supplied dataset.",
    )
    artifact = proposed["artifact_snapshot"]["artifacts"][0]
    source_file = root / artifact["relative_path"]
    source_file.write_text("x,y\n999,999\n", encoding="utf-8")

    with pytest.raises(ValueError, match="ART source file bytes no longer match the registry record"):
        manager.require_approved()


def test_approved_blueprint_is_invalidated_when_artifact_registry_record_changes(
    tmp_path: Path,
) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approve the exact ART registry snapshot.",
    )
    artifact = proposed["artifact_snapshot"]["artifacts"][0]
    registry_path = root / artifact["registry_record_relative_path"]
    record = json.loads(registry_path.read_text(encoding="utf-8"))
    record["notes"] = "The registry record was altered after author approval."
    registry_path.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(ValueError, match="ART registry record or source file changed"):
        manager.require_approved()


def test_approved_blueprint_is_invalidated_when_source_file_is_missing(tmp_path: Path) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approve the exact supplied dataset.",
    )
    artifact = proposed["artifact_snapshot"]["artifacts"][0]
    (root / artifact["relative_path"]).unlink()

    with pytest.raises(ValueError, match="ART source file is missing"):
        manager.require_approved()



def test_blueprint_approval_refuses_source_bytes_changed_after_proposal(tmp_path: Path) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    artifact = proposed["artifact_snapshot"]["artifacts"][0]
    (root / artifact["relative_path"]).write_text("replacement bytes\\n", encoding="utf-8")

    with pytest.raises(ValueError, match="ART source file bytes no longer match the registry record"):
        manager.approve(
            proposed["blueprint_id"],
            decided_by="author",
            author_approval=True,
            reason="This must fail because the exact source bytes changed after the proposal.",
        )

    assert manager.show(proposed["blueprint_id"])["current_approval_status"] == "pending_author_approval"
