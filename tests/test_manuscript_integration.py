from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from smaf.manuscript.integration import ManuscriptIntegrationError, register_manuscript_package
from smaf.project.state import ProjectState


def _package(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    request = ProjectState(root).create_change_request(
        user_request="Draft evidence-linked results.", task_type="draft_section"
    )
    from smaf.project.registry import DataRegistry

    source = tmp_path / "source.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    artifact = DataRegistry(root).register([source], source_class="instrument_export")[0]
    source_node_id = artifact["artifact_id"]
    content = {
        "schema_version": "1.0",
        "document": {
            "document_class": "academic_section",
            "article_type": "original_research",
            "template_id": "general_original_research_v1",
            "components": [{"slot": "results", "heading": "Results", "paragraphs": [
                "The integrated signal increased after treatment."
            ]}],
        },
    }
    content_path = root / "draft.manuscript.json"
    content_path.write_text(json.dumps(content), encoding="utf-8")
    content_hash = hashlib.sha256(content_path.read_bytes()).hexdigest()
    provenance = {
        "schema_version": "1.0",
        "content_package": {"relative_path": "draft.manuscript.json", "sha256": content_hash},
        "evidence_records": [{
            "evidence_id": "EVD-integration-001",
            "evidence_type": "derived_analysis",
            "description": "Integrated signal area from the supplied source data.",
            "source": {"path_or_identifier": source_node_id},
            "extraction_or_analysis_method": "Trapezoidal integration",
            "units": "a.u.",
            "verification_status": "verified",
        }],
        "claim_records": [{
            "claim_id": "CLM-integration-001",
            "statement": "The integrated signal increased after treatment.",
            "claim_type": "derived_finding",
            "status": "supported",
            "supporting_evidence_ids": ["EVD-integration-001"],
            "contradictory_evidence_ids": [],
            "analysis_or_reasoning": "Comparison of integrated areas.",
            "limitations": ["One dataset."],
        }],
        "evidence_sources": [{"evidence_id": "EVD-integration-001", "source_node_id": source_node_id}],
        "paragraph_bindings": [{"slot": "results", "paragraph_index": 0, "claim_ids": ["CLM-integration-001"]}],
    }
    sidecar = root / "draft.provenance.json"
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    return root, request["request_id"], content_path, sidecar, provenance


def test_registers_manuscript_package_and_links_source_evidence_claim_and_passage(tmp_path: Path):
    root, request_id, content, sidecar, _ = _package(tmp_path)
    result = register_manuscript_package(
        root, change_request_id=request_id,
        content_relative_path="draft.manuscript.json",
        provenance_relative_path="draft.provenance.json",
    )
    assert result["claim_ids_registered"] == ["CLM-integration-001"]
    assert result["evidence_ids_registered"] == ["EVD-integration-001"]
    assert len(result["passage_ids_registered"]) == 1
    graph = DependencyGraph(root)
    edges = graph.list_edges()
    assert any(e["upstream_id"] == source_node_id and e["downstream_id"] == "EVD-integration-001" and e["edge_type"] == "supports" for e in edges)
    assert any(e["upstream_id"] == "EVD-integration-001" and e["downstream_id"] == "CLM-integration-001" and e["edge_type"] == "supports" for e in edges)
    assert any(e["upstream_id"] == "CLM-integration-001" and e["downstream_id"] == result["passage_ids_registered"][0] and e["edge_type"] == "supports" for e in edges)
    event = root / "data/registry/manuscript_records/package_events" / f"{result['package_event_id']}.json"
    assert event.is_file()


def test_rejects_content_package_hash_mismatch_before_any_registration(tmp_path: Path):
    root, request_id, content, sidecar, _ = _package(tmp_path)
    content.write_text(content.read_text(encoding="utf-8").replace("increased", "decreased"), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="exact manuscript content package path/hash"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
        )
    assert not (root / "data/registry/manuscript_records/claims/CLM-integration-001.json").exists()


def test_rejects_unregistered_or_wrong_type_evidence_sources_before_any_registration(tmp_path: Path):
    root, request_id, content, sidecar, provenance = _package(tmp_path)
    provenance["evidence_sources"][0]["source_node_id"] = "NOT-REGISTERED"
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="existing ART/analysis"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
        )
    assert not (root / "data/registry/manuscript_records/evidence/EVD-integration-001.json").exists()


def test_rejects_claim_with_missing_evidence_reference(tmp_path: Path):
    root, request_id, content, sidecar, provenance = _package(tmp_path)
    provenance["claim_records"][0]["supporting_evidence_ids"] = ["EVD-missing"]
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="evidence absent"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
        )


def test_rejects_paragraph_binding_to_unknown_claim(tmp_path: Path):
    root, request_id, content, sidecar, provenance = _package(tmp_path)
    provenance["paragraph_bindings"][0]["claim_ids"] = ["CLM-missing"]
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="unknown claims"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
        )

def test_rejects_claim_not_ready_for_manuscript_integration(tmp_path: Path):
    root, request_id, content, sidecar, provenance = _package(tmp_path)
    provenance["claim_records"][0]["status"] = "author_confirmation_required"
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="cannot be integrated as manuscript prose"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
        )
    assert not (root / "data/registry/manuscript_records/claims/CLM-integration-001.json").exists()


def test_rejects_claim_record_not_bound_to_any_manuscript_paragraph(tmp_path: Path):
    root, request_id, content, sidecar, provenance = _package(tmp_path)
    provenance["claim_records"].append({
        "claim_id": "CLM-orphan-002",
        "statement": "An orphan claim.",
        "claim_type": "derived_finding",
        "status": "supported",
        "supporting_evidence_ids": ["EVD-integration-001"],
        "contradictory_evidence_ids": [],
        "analysis_or_reasoning": "Fixture only.",
        "limitations": ["None."],
    })
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="unbound claims"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
        )
