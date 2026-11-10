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
    assert request["execution_policy"]["blueprint_policy"] == "not_required"
    assert request["execution_policy"]["template_scope"] == "task_minimum"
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


def test_change_request_records_explicit_template_scope_and_rejects_unknown_scope(
    tmp_path: Path,
) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    manager = ProjectState(project)

    request = manager.create_change_request(
        user_request="Create Figure 4 and its caption in a new Word document.",
        task_type="update_figure_table",
        template_scope="figure_caption_only",
        expected_outputs=["Standalone Figure 4 DOCX"],
    )

    assert request["execution_policy"]["template_scope"] == "figure_caption_only"
    jsonschema.validate(
        request,
        json.loads((ROOT / "schemas" / "change_request.schema.json").read_text()),
    )
    with pytest.raises(ValueError, match="template_scope must be one of"):
        manager.create_change_request(
            user_request="Create a document.", template_scope="all_templates"
        )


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



def test_blueprint_policy_is_task_scoped_and_full_scope_requires_approval(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    manager = ProjectState(project)
    local = manager.create_change_request(
        user_request="Write the Figure 3 discussion.",
        task_type="draft_section",
        manuscript_version="v0.2",
    )
    full = manager.create_change_request(
        user_request="Draft the complete manuscript.",
        task_type="draft_section",
        mode="full_requested_scope",
        explicit_full_scope=True,
    )
    restructure = manager.create_change_request(
        user_request="Rebuild the full argument.",
        task_type="restructure_manuscript",
    )
    assert local["execution_policy"]["blueprint_policy"] == "not_required"
    assert full["execution_policy"]["blueprint_policy"] == "required"
    assert restructure["execution_policy"]["blueprint_policy"] == "required"
    jsonschema.validate(local, json.loads((ROOT / "schemas" / "change_request.schema.json").read_text()))



def test_snapshot_captures_literature_registry_fingerprint(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    manager = ProjectState(project)
    initial = manager.create_snapshot()
    assert initial["literature_registry"]["searches"] == 0
    assert initial["literature_registry"]["references"] == 0
    assert initial["literature_registry"]["claim_links"] == 0

    from smaf.literature.registry import LiteratureRegistry

    registry = LiteratureRegistry(project)
    registry.record_search(
        provider="Tavily",
        query="zinc battery electrolyte additive interface",
        results=[{"title": "Candidate article", "url": "https://publisher.example/article"}],
    )
    changed = manager.create_snapshot()
    assert changed["literature_registry"]["searches"] == 1
    assert changed["literature_registry"]["sha256"] != initial["literature_registry"]["sha256"]


def test_literature_registry_is_append_only_and_records_verification(tmp_path: Path) -> None:
    from smaf.literature.registry import LiteratureRegistry

    project = tmp_path / "paper"
    project.mkdir()
    registry = LiteratureRegistry(project)
    first = registry.record_reference_audit(
        verification={
            "verification_status": "METADATA_VERIFIED",
            "supplied_reference": {"doi": "10.1000/example"},
            "matched_metadata": {"doi": "10.1000/example"},
        }
    )
    second = registry.record_reference_audit(
        verification={
            "verification_status": "METADATA_MISMATCH",
            "supplied_reference": {"doi": "10.1000/example"},
            "matched_metadata": {"doi": "10.1000/example"},
        }
    )
    assert first["reference_audit_id"] != second["reference_audit_id"]
    assert (project / first["record_path"]).is_file()
    assert (project / second["record_path"]).is_file()


def test_claim_reference_link_must_point_to_an_existing_audited_reference(tmp_path: Path) -> None:
    from smaf.literature.registry import LiteratureRegistry

    project = tmp_path / "paper"
    project.mkdir()
    registry = LiteratureRegistry(project)
    with pytest.raises(ValueError, match="reference_id"):
        registry.record_claim_reference_link(
            claim_id="CLM-001",
            reference_id="LREF-missing",
            support_type="direct",
            verification_status="CLAIM_VERIFIED",
            assessment="This should not be accepted without an audited source record.",
        )
