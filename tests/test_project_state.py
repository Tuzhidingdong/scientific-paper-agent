from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from smaf.project.state import ProjectState

ROOT = Path(__file__).resolve().parents[1]


def test_create_request_captures_snapshot_scope_and_manifest_hash(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    (project / "project.yaml").write_text("project_id: PAPER-01\n", encoding="utf-8")
    (project / "manuscript.docx").write_bytes(b"draft-v1")

    manager = ProjectState(project)
    request = manager.create_change_request(
        user_request="Revise only Discussion paragraph 2.",
        task_type="revise_section",
        scope={"manuscript_locations": ["Discussion / paragraph 2"]},
        manuscript_version="v1",
        manuscript_files=["manuscript.docx"],
        expected_outputs=["Revised paragraph"],
        constraints=["Preserve every other section."],
    )

    assert request["status"] == "pending"
    assert request["execution_policy"]["mode"] == "incremental"
    assert request["execution_policy"]["rewrite_unrequested_sections"] is False
    assert request["execution_policy"]["run_worker_b"] is False
    snapshot = json.loads(
        (project / "state" / "snapshots" / f"{request['project_snapshot_id']}.json").read_text()
    )
    assert snapshot["project_manifest"]["relative_path"] == "project.yaml"
    assert snapshot["manuscript_files"][0]["relative_path"] == "manuscript.docx"
    assert snapshot["data_registry"]["artifacts"] == 0
    assert len(snapshot["data_registry"]["sha256"]) == 64
    assert request["scope"]["manuscript_locations"] == ["Discussion / paragraph 2"]
    jsonschema.validate(request, json.loads((ROOT / "schemas" / "change_request.schema.json").read_text()))


def test_request_lifecycle_is_append_only_and_reconstructs_effective_status(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    manager = ProjectState(project)
    request = manager.create_change_request(user_request="Analyse dataset X.")
    request_path = manager.requests_root / f"{request['request_id']}.json"
    original_bytes = request_path.read_bytes()

    manager.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Worker A started the scoped analysis."
    )
    completed = manager.transition_change_request(
        request["request_id"],
        new_status="completed_with_open_items",
        reason="Analysis is complete; one metadata question remains.",
        result_summary="Created analysis ANA-001.",
        changed_artifact_ids=["ANA-001"],
        open_items=["Confirm acquisition temperature."],
    )

    assert request_path.read_bytes() == original_bytes
    assert completed["status"] == "completed_with_open_items"
    assert completed["result_summary"] == "Created analysis ANA-001."
    assert completed["changed_artifact_ids"] == ["ANA-001"]
    assert len(completed["event_history"]) == 2


def test_terminal_request_cannot_be_reopened_or_overwritten(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    manager = ProjectState(project)
    request = manager.create_change_request(user_request="Make a figure.")
    manager.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Started."
    )
    manager.transition_change_request(
        request["request_id"], new_status="completed", reason="Figure created."
    )
    with pytest.raises(ValueError, match="invalid Change Request transition"):
        manager.transition_change_request(
            request["request_id"], new_status="in_progress", reason="Reopen."
        )


def test_full_scope_requires_explicit_author_scope_and_submission_is_task_specific(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    manager = ProjectState(project)
    with pytest.raises(ValueError, match="explicit_full_scope"):
        manager.create_change_request(
            user_request="Review all.", mode="full_requested_scope"
        )
    with pytest.raises(ValueError, match="submission_preparation"):
        manager.create_change_request(
            user_request="Prepare files.", task_type="other", prepare_submission=True
        )
    request = manager.create_change_request(
        user_request="Review the whole project.",
        task_type="full_project_review",
        mode="full_requested_scope",
        explicit_full_scope=True,
    )
    assert request["scope"]["explicit_full_scope"] is True


def test_snapshot_rejects_manuscript_paths_outside_project(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("outside", encoding="utf-8")
    with pytest.raises(ValueError, match="inside the project root"):
        ProjectState(project).create_snapshot(manuscript_files=[outside])


def test_request_list_is_sorted_newest_first_and_missing_ids_fail_closed(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    manager = ProjectState(project)
    first = manager.create_change_request(user_request="First.")
    second = manager.create_change_request(user_request="Second.")
    assert manager.list_change_requests()[0]["request_id"] == second["request_id"]
    with pytest.raises(FileNotFoundError):
        manager.get_change_request("CR-NOT-THERE")



def test_create_request_persists_manuscript_output_contract(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    contract = {
        "document_class": "figure_and_caption",
        "article_type": "original_research",
        "requested_components": ["figure_and_caption"],
        "explicit_exclusions": ["Results prose", "Methods subsection", "QC certificate"],
        "journal_profile": None,
        "no_unrequested_components": True,
        "no_internal_production_or_audit_material": True,
    }
    request = ProjectState(project).create_change_request(
        user_request="Create Figure 4 and its caption in a new Word file only.",
        task_type="update_figure_table",
        scope={"figure_table_ids": ["Figure 4"]},
        manuscript_output_contract=contract,
    )
    assert request["manuscript_output_contract"] == contract
    jsonschema.validate(request, json.loads((ROOT / "schemas" / "change_request.schema.json").read_text()))
    jsonschema.validate(
        request["manuscript_output_contract"],
        json.loads((ROOT / "schemas" / "manuscript_output_contract.schema.json").read_text()),
    )


def test_create_request_rejects_inconsistent_manuscript_output_contract(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    with pytest.raises(ValueError, match="requires the figure_and_caption component"):
        ProjectState(project).create_change_request(
            user_request="Create Figure 4 only.",
            task_type="update_figure_table",
            manuscript_output_contract={
                "document_class": "figure_and_caption",
                "requested_components": ["results"],
            },
        )



def test_change_cli_persists_declared_figure_caption_output_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys
    from smaf.project.state import main

    project = tmp_path / "paper"
    project.mkdir()
    monkeypatch.setattr(sys, "argv", [
        "smaf-change", "create",
        "--project-root", str(project),
        "--request", "Create Figure 4 and caption only.",
        "--task-type", "update_figure_table",
        "--figure-table-id", "Figure 4",
        "--document-class", "figure_and_caption",
        "--article-type", "original_research",
        "--manuscript-component", "figure_and_caption",
        "--exclude-manuscript-component", "Results prose",
        "--exclude-manuscript-component", "Methods subsection",
    ])
    assert main() == 0
    request = json.loads(capsys.readouterr().out)
    assert request["manuscript_output_contract"]["document_class"] == "figure_and_caption"
    assert request["manuscript_output_contract"]["requested_components"] == ["figure_and_caption"]
    assert request["manuscript_output_contract"]["explicit_exclusions"] == [
        "Results prose", "Methods subsection"
    ]
