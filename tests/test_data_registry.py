from __future__ import annotations

import hashlib
import json
from pathlib import Path

import jsonschema
import pytest

from smaf.project.registry import DataRegistry

ROOT = Path(__file__).resolve().parents[1]


def _schema(name: str) -> dict:
    return json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))


def test_register_file_preserves_original_bytes_and_creates_valid_artifact_record(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    source = tmp_path / "instrument-data.csv"
    original = b"sample,energy_eV,intensity\nS1,531.0,120\nS1,532.0,145\n"
    source.write_bytes(original)
    source_hash = hashlib.sha256(original).hexdigest()

    registry = DataRegistry(project)
    records = registry.register([source], source_class="instrument_export", received_from="author")

    assert len(records) == 1
    record = records[0]
    jsonschema.validate(record, _schema("data_artifact.schema.json"))
    stored = project / record["relative_path"]
    assert stored.read_bytes() == original
    assert hashlib.sha256(stored.read_bytes()).hexdigest() == source_hash
    assert source.read_bytes() == original
    assert record["custody_class"] == "original_as_received"
    assert record["quality_status"] == "not_assessed"
    assert record["analysis_eligibility"] == "not_assessed"
    assert record["manuscript_use_status"] == "undecided"


def test_register_directory_batches_files_and_detects_exact_duplicate_hashes(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    incoming = tmp_path / "arrival"
    incoming.mkdir()
    (incoming / "first.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    (incoming / "nested").mkdir()
    (incoming / "nested" / "same-content.csv").write_text("x,y\n1,2\n", encoding="utf-8")

    registry = DataRegistry(project)
    records = registry.register([incoming], source_class="author_processed")

    assert len(records) == 2
    assert records[0]["intake_batch_id"] == records[1]["intake_batch_id"]
    assert records[0]["sha256"] == records[1]["sha256"]
    assert records[0]["duplicate_status"] == "unique"
    assert records[1]["duplicate_status"] == "exact_duplicate"
    assert records[1]["duplicate_of_artifact_id"] == records[0]["artifact_id"]
    assert (project / records[0]["relative_path"]).read_bytes() == (project / records[1]["relative_path"]).read_bytes()

    duplicate_decisions = list((project / "data" / "registry" / "decisions").glob("DEC-*.json"))
    assert len(duplicate_decisions) == 1
    decision = json.loads(duplicate_decisions[0].read_text(encoding="utf-8"))
    jsonschema.validate(decision, _schema("data_decision.schema.json"))


def test_same_filename_with_changed_content_is_a_new_artifact_not_an_overwrite(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    first = tmp_path / "batch1"
    second = tmp_path / "batch2"
    first.mkdir()
    second.mkdir()
    (first / "measurement.csv").write_text("x,y\n1,10\n", encoding="utf-8")
    (second / "measurement.csv").write_text("x,y\n1,11\n", encoding="utf-8")

    registry = DataRegistry(project)
    old = registry.register([first / "measurement.csv"])[0]
    new = registry.register([second / "measurement.csv"])[0]

    assert old["artifact_id"] != new["artifact_id"]
    assert old["sha256"] != new["sha256"]
    assert (project / old["relative_path"]).read_text(encoding="utf-8") == "x,y\n1,10\n"
    assert (project / new["relative_path"]).read_text(encoding="utf-8") == "x,y\n1,11\n"


def test_agent_cannot_decide_that_data_are_not_used_in_the_manuscript(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    source = tmp_path / "sample.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    registry = DataRegistry(project)
    artifact = registry.register([source])[0]

    with pytest.raises(PermissionError):
        registry.record_decision(
            artifact["artifact_id"],
            decision_type="manuscript_use",
            new_value="not_used",
            reason="Agent thinks it is not useful.",
            decided_by="agent_observation",
        )


def test_author_decision_is_append_only_and_effective_state_is_reconstructed(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    source = tmp_path / "sample.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    registry = DataRegistry(project)
    artifact = registry.register([source])[0]

    decision = registry.record_decision(
        artifact["artifact_id"],
        decision_type="manuscript_use",
        new_value="not_used",
        reason="Author decided this dataset is outside the scope of the current manuscript.",
        decided_by="author",
        author_approval=True,
    )
    jsonschema.validate(decision, _schema("data_decision.schema.json"))

    state = registry.current_state(artifact["artifact_id"])
    assert state["manuscript_use_status"] == "not_used"
    assert state["quality_status"] == "not_assessed"
    assert len(state["decision_history"]) == 1
    assert len(list(registry.decisions_root.glob("DEC-*.json"))) == 1


def test_approved_study_rule_requires_a_rule_reference(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    source = tmp_path / "sample.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    registry = DataRegistry(project)
    artifact = registry.register([source])[0]

    with pytest.raises(ValueError):
        registry.record_decision(
            artifact["artifact_id"],
            decision_type="analysis_eligibility",
            new_value="ineligible",
            reason="Study QC rule applied.",
            decided_by="approved_study_rule",
        )


def test_status_listing_keeps_quality_and_manuscript_use_separate(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    source = tmp_path / "sample.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    registry = DataRegistry(project)
    artifact = registry.register([source])[0]

    registry.record_decision(
        artifact["artifact_id"],
        decision_type="quality_assessment",
        new_value="acceptable_with_caveat",
        reason="One non-critical metadata field is missing.",
        decided_by="agent_observation",
    )
    state = registry.list_current_states()[0]
    assert state["quality_status"] == "acceptable_with_caveat"
    assert state["analysis_eligibility"] == "not_assessed"
    assert state["manuscript_use_status"] == "undecided"


def test_registry_refuses_symlink_and_nonexistent_inputs(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    registry = DataRegistry(project)
    outside = tmp_path / "outside.csv"
    outside.write_text("x,y\n1,2\n", encoding="utf-8")

    with pytest.raises(FileNotFoundError):
        registry.register([tmp_path / "missing.csv"])

    link = tmp_path / "linked.csv"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available in this test environment")
    with pytest.raises(ValueError):
        registry.register([link])


def test_registry_rejects_path_traversal_in_batch_and_artifact_ids(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    source = tmp_path / "sample.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    registry = DataRegistry(project)

    with pytest.raises(ValueError):
        registry.register([source], intake_batch_id="../../escape")

    artifact = registry.register([source])[0]
    with pytest.raises(ValueError):
        registry.current_state("../../escape")
    with pytest.raises(ValueError):
        registry.record_decision(
            "../../escape",
            decision_type="quality_assessment",
            new_value="suspect",
            reason="Invalid path identifier test.",
            decided_by="agent_observation",
        )
    assert artifact["relative_path"].startswith("data/original_received/")
