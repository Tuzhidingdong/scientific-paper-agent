from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from smaf.manuscript.integration import ManuscriptIntegrationError, register_manuscript_package
from smaf.project.dependencies import DependencyGraph
from smaf.project.state import ProjectState


def _package(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    request = ProjectState(root).create_change_request(
        user_request="Draft evidence-linked results.", task_type="draft_section"
    )
    source_node_id = "ART-integration-test-001"
    source = root / "data" / "original_received" / "fixture.csv"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    artifact_registry = root / "data" / "registry" / "artifacts"
    artifact_registry.mkdir(parents=True, exist_ok=True)
    artifact_record = {
        "artifact_id": source_node_id,
        "relative_path": source.relative_to(root).as_posix(),
        "size_bytes": source.stat().st_size,
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "custody_class": "original_as_received",
    }
    (artifact_registry / f"{source_node_id}.json").write_text(
        json.dumps(artifact_record), encoding="utf-8"
    )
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
        "passage_bindings": [{
            "passage_id": "TXT-integration_001",
            "slot": "results",
            "paragraph_index": 0,
            "claim_ids": ["CLM-integration-001"],
            "figure_ids": [],
        }],
    }
    content_path = root / "draft.manuscript.json"
    content_path.write_text(json.dumps(content), encoding="utf-8")
    from smaf.manuscript.composer import compose_manuscript, create_structured_template
    template = create_structured_template(root / "template.docx")
    docx_path = compose_manuscript(content_path, template, root / "draft.docx")
    content_hash = hashlib.sha256(content_path.read_bytes()).hexdigest()
    provenance = {
        "schema_version": "1.0",
        "content_package": {"relative_path": "draft.manuscript.json", "sha256": content_hash},
        "evidence_records": [{
            "evidence_id": "EVD-integration-001",
            "evidence_type": "derived_analysis",
            "description": "Integrated signal area from the supplied source data.",
            "source": {"path_or_identifier": source_node_id, "sha256": artifact_record["sha256"]},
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
    return root, request["request_id"], content_path, sidecar, provenance, docx_path


def test_registers_manuscript_package_and_links_source_evidence_claim_and_passage(tmp_path: Path):
    root, request_id, content, sidecar, provenance, docx = _package(tmp_path)
    source_node_id = provenance["evidence_sources"][0]["source_node_id"]
    result = register_manuscript_package(
        root, change_request_id=request_id,
        content_relative_path="draft.manuscript.json",
        provenance_relative_path="draft.provenance.json",
        docx_relative_path="draft.docx",
    )
    assert result["claim_ids_registered"] == ["CLM-integration-001"]
    assert result["evidence_ids_registered"] == ["EVD-integration-001"]
    assert len(result["passage_ids_registered"]) == 1
    graph = DependencyGraph(root)
    edges = graph.list_edges()
    assert any(e["upstream_id"] == source_node_id and e["downstream_id"] == "EVD-integration-001" and e["edge_type"] == "supports" for e in edges)
    assert any(e["upstream_id"] == "EVD-integration-001" and e["downstream_id"] == "CLM-integration-001" and e["edge_type"] == "supports" for e in edges)
    assert any(e["upstream_id"] == "CLM-integration-001" and e["downstream_id"] == result["passage_ids_registered"][0] and e["edge_type"] == "described_by" for e in edges)
    assert (root / "data/registry/manuscript_records/passages/TXT-integration_001.json").is_file()
    event = root / "data/registry/manuscript_records/package_events" / f"{result['package_event_id']}.json"
    assert event.is_file()


def test_rejects_content_package_hash_mismatch_before_any_registration(tmp_path: Path):
    root, request_id, content, sidecar, _, docx = _package(tmp_path)
    content.write_text(content.read_text(encoding="utf-8").replace("increased", "decreased"), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="exact manuscript content package path/hash"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
            docx_relative_path="draft.docx",
        )
    assert not (root / "data/registry/manuscript_records/claims/CLM-integration-001.json").exists()


def test_rejects_unregistered_or_wrong_type_evidence_sources_before_any_registration(tmp_path: Path):
    root, request_id, content, sidecar, provenance, docx = _package(tmp_path)
    provenance["evidence_sources"][0]["source_node_id"] = "NOT-REGISTERED"
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="existing registered ART/analysis"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
            docx_relative_path="draft.docx",
        )
    assert not (root / "data/registry/manuscript_records/evidence/EVD-integration-001.json").exists()


def test_rejects_claim_with_missing_evidence_reference(tmp_path: Path):
    root, request_id, content, sidecar, provenance, docx = _package(tmp_path)
    provenance["claim_records"][0]["supporting_evidence_ids"] = ["EVD-missing"]
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="evidence absent"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
            docx_relative_path="draft.docx",
        )


def test_rejects_paragraph_binding_to_unknown_claim(tmp_path: Path):
    root, request_id, content, sidecar, provenance, docx = _package(tmp_path)
    provenance["paragraph_bindings"][0]["claim_ids"] = ["CLM-missing"]
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="unknown claims"):
        register_manuscript_package(
            root, change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
            docx_relative_path="draft.docx",
        )



def test_rejects_content_passage_claim_mapping_that_differs_from_sidecar(tmp_path: Path):
    root, request_id, content, sidecar, provenance, docx = _package(tmp_path)
    package = json.loads(content.read_text(encoding="utf-8"))
    package["passage_bindings"][0]["claim_ids"] = ["CLM-other"]
    content.write_text(json.dumps(package), encoding="utf-8")
    provenance["content_package"]["sha256"] = hashlib.sha256(content.read_bytes()).hexdigest()
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError, match="content passage Claim IDs differ"):
        register_manuscript_package(
            root,
            change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
            docx_relative_path="draft.docx",
        )
    assert not (root / "data/registry/manuscript_records/claims/CLM-integration-001.json").exists()
