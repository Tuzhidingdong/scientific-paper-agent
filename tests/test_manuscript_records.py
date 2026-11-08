from __future__ import annotations

import json
from pathlib import Path

import pytest

from smaf.project.dependencies import DependencyGraph
from smaf.project.records import (
    ManuscriptRecordError,
    ManuscriptRecordRegistry,
    verify_registered_manuscript_records,
)
from smaf.project.state import ProjectState

ROOT = Path(__file__).resolve().parents[1]


def _records(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    request = ProjectState(project).create_change_request(
        user_request="Create manuscript claim and evidence records.",
        task_type="other",
    )
    registry = ManuscriptRecordRegistry(project)
    evidence = {
        "evidence_id": "EVD-test-001",
        "evidence_type": "derived_analysis",
        "description": "Integrated peak area calculated from the supplied spectrum.",
        "source": {"path_or_identifier": "ART-test-001"},
        "extraction_or_analysis_method": "Trapezoidal integration.",
        "units": "a.u.",
        "conditions": {"temperature_K": 298.15},
        "limitations": ["Baseline choice contributes uncertainty."],
        "verification_status": "verified",
        "verified_by": "author",
        "verified_at": "2026-11-08T08:00:00Z",
    }
    claim = {
        "claim_id": "CLM-test-001",
        "statement": "The integrated signal increases after treatment.",
        "claim_type": "derived_finding",
        "status": "supported",
        "supporting_evidence_ids": ["EVD-test-001"],
        "contradictory_evidence_ids": [],
        "analysis_or_reasoning": "Comparison of integrated peak areas.",
        "limitations": ["Only two replicates are available."],
        "manuscript_location": "Results, paragraph 2",
    }
    return project, request["request_id"], registry, evidence, claim


def test_registers_claim_and_evidence_as_schema_validated_immutable_records(tmp_path: Path):
    project, request_id, registry, evidence, claim = _records(tmp_path)
    evidence_result = registry.register_evidence(evidence, change_request_id=request_id)
    claim_result = registry.register_claim(claim, change_request_id=request_id)

    for result, expected in ((evidence_result, evidence), (claim_result, claim)):
        path = project / result["relative_path"]
        assert path.is_file()
        assert json.loads(path.read_text(encoding="utf-8")) == expected
        assert result["sha256"] == __import__("hashlib").sha256(path.read_bytes()).hexdigest()

    graph_nodes = {item["node_id"]: item["node_type"] for item in DependencyGraph(project).list_nodes()}
    assert graph_nodes["EVD-test-001"] == "evidence"
    assert graph_nodes["CLM-test-001"] == "claim"
    checks = verify_registered_manuscript_records(
        project,
        node_records={item["node_id"]: item for item in DependencyGraph(project).list_nodes()},
        relevant_node_ids={"EVD-test-001", "CLM-test-001"},
    )
    assert checks["claim_record_ids_verified"] == ["CLM-test-001"]
    assert checks["evidence_record_ids_verified"] == ["EVD-test-001"]


def test_invalid_schema_record_is_rejected_before_persistence(tmp_path: Path):
    _, request_id, registry, _, claim = _records(tmp_path)
    invalid = dict(claim, claim_type="invented_type")
    with pytest.raises(ManuscriptRecordError, match="violates claim_record.schema.json"):
        registry.register_claim(invalid, change_request_id=request_id)
    assert not (registry.root / "manuscript_records" / "claims" / "CLM-test-001.json").exists()


def test_unknown_change_request_is_rejected(tmp_path: Path):
    _, _, registry, _, claim = _records(tmp_path)
    with pytest.raises(ManuscriptRecordError, match="not registered"):
        registry.register_claim(claim, change_request_id="CR-does-not-exist")


def test_existing_record_id_cannot_be_overwritten(tmp_path: Path):
    _, request_id, registry, _, claim = _records(tmp_path)
    registry.register_claim(claim, change_request_id=request_id)
    altered = dict(claim, statement="Altered after registration.")
    with pytest.raises(ManuscriptRecordError, match="cannot be replaced"):
        registry.register_claim(altered, change_request_id=request_id)


def test_record_tampering_is_detected_by_registration_event_hash(tmp_path: Path):
    project, request_id, registry, evidence, _ = _records(tmp_path)
    registry.register_evidence(evidence, change_request_id=request_id)
    path = project / "data/registry/manuscript_records/evidence/EVD-test-001.json"
    path.write_text(path.read_text(encoding="utf-8").replace("Integrated peak area", "Tampered peak area"))
    nodes = {item["node_id"]: item for item in DependencyGraph(project).list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="event does not match"):
        verify_registered_manuscript_records(
            project, node_records=nodes, relevant_node_ids={"EVD-test-001"}
        )


def test_missing_registration_event_is_detected(tmp_path: Path):
    project, request_id, registry, _, claim = _records(tmp_path)
    registry.register_claim(claim, change_request_id=request_id)
    event_dir = project / "data/registry/manuscript_records/events"
    for path in event_dir.glob("*.json"):
        path.unlink()
    nodes = {item["node_id"]: item for item in DependencyGraph(project).list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="exactly one"):
        verify_registered_manuscript_records(
            project, node_records=nodes, relevant_node_ids={"CLM-test-001"}
        )


def test_claim_supporting_evidence_ids_must_match_active_graph_edges(tmp_path: Path):
    project, request_id, registry, evidence, claim = _records(tmp_path)
    registry.register_evidence(evidence, change_request_id=request_id)
    registry.register_claim(dict(claim, supporting_evidence_ids=[]), change_request_id=request_id)
    graph = DependencyGraph(project)
    graph.add_edge("EVD-test-001", "CLM-test-001", edge_type="supports")
    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="must match every and only"):
        verify_registered_manuscript_records(
            project, node_records=nodes, relevant_node_ids={"CLM-test-001"},
            active_edges=graph.list_edges(),
        )


def test_claim_supporting_evidence_must_have_a_persistent_record(tmp_path: Path):
    project, request_id, registry, _, claim = _records(tmp_path)
    registry.register_claim(claim, change_request_id=request_id)
    graph = DependencyGraph(project)
    graph.register_node("EVD-test-001", "evidence", change_request_id=request_id)
    graph.add_edge("EVD-test-001", "CLM-test-001", edge_type="supports")
    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="no regular immutable evidence record"):
        verify_registered_manuscript_records(
            project, node_records=nodes, relevant_node_ids={"CLM-test-001"},
            active_edges=graph.list_edges(),
        )


def test_claim_record_and_graph_node_must_share_change_request(tmp_path: Path):
    project, request_id, registry, evidence, claim = _records(tmp_path)
    registry.register_evidence(evidence, change_request_id=request_id)
    registry.register_claim(claim, change_request_id=request_id)
    graph = DependencyGraph(project)
    graph.add_edge("EVD-test-001", "CLM-test-001", edge_type="supports")
    graph_event_dir = project / "state/dependencies/events"
    claim_event = next(
        path for path in graph_event_dir.glob("*.json")
        if (event := json.loads(path.read_text(encoding="utf-8"))).get("event_type") == "dependency_node_registered"
        and event.get("node_id") == "CLM-test-001"
    )
    event = json.loads(claim_event.read_text(encoding="utf-8"))
    event["change_request_id"] = "CR-other"
    claim_event.write_text(json.dumps(event), encoding="utf-8")
    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="must share one Change Request"):
        verify_registered_manuscript_records(
            project, node_records=nodes, relevant_node_ids={"CLM-test-001"},
            active_edges=graph.list_edges(),
        )
