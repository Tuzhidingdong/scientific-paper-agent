from __future__ import annotations

import json
from pathlib import Path

import pytest

from smaf.project.dependencies import DependencyGraph
from smaf.project.registry import DataRegistry
from smaf.project.records import (
    ManuscriptRecordError,
    ManuscriptRecordRegistry,
    register_passages_from_manuscript,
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
    source_file = project / "source-spectrum.csv"
    source_file.write_text("wavelength,intensity\n400,1.2\n500,2.4\n", encoding="utf-8")
    source_artifact = DataRegistry(project).register(
        [source_file], source_class="instrument_export"
    )[0]
    evidence = {
        "evidence_id": "EVD-test-001",
        "evidence_type": "derived_analysis",
        "description": "Integrated peak area calculated from the supplied spectrum.",
        "source": {
            "path_or_identifier": source_artifact["artifact_id"],
            "sha256": source_artifact["sha256"],
        },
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
    return project, request["request_id"], registry, evidence, claim, source_artifact


def test_registers_claim_and_evidence_as_schema_validated_immutable_records(tmp_path: Path):
    project, request_id, registry, evidence, claim, source_artifact = _records(tmp_path)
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
    _, request_id, registry, _, claim, source_artifact = _records(tmp_path)
    invalid = dict(claim, claim_type="invented_type")
    with pytest.raises(ManuscriptRecordError, match="violates claim_record.schema.json"):
        registry.register_claim(invalid, change_request_id=request_id)
    assert not (registry.root / "manuscript_records" / "claims" / "CLM-test-001.json").exists()


def test_unknown_change_request_is_rejected(tmp_path: Path):
    _, _, registry, _, claim, source_artifact = _records(tmp_path)
    with pytest.raises(ManuscriptRecordError, match="not registered"):
        registry.register_claim(claim, change_request_id="CR-does-not-exist")


def test_existing_record_id_cannot_be_overwritten(tmp_path: Path):
    _, request_id, registry, _, claim, source_artifact = _records(tmp_path)
    registry.register_claim(claim, change_request_id=request_id)
    altered = dict(claim, statement="Altered after registration.")
    with pytest.raises(ManuscriptRecordError, match="cannot be replaced"):
        registry.register_claim(altered, change_request_id=request_id)


def test_record_tampering_is_detected_by_registration_event_hash(tmp_path: Path):
    project, request_id, registry, evidence, _, source_artifact = _records(tmp_path)
    registry.register_evidence(evidence, change_request_id=request_id)
    path = project / "data/registry/manuscript_records/evidence/EVD-test-001.json"
    path.write_text(path.read_text(encoding="utf-8").replace("Integrated peak area", "Tampered peak area"))
    nodes = {item["node_id"]: item for item in DependencyGraph(project).list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="event does not match"):
        verify_registered_manuscript_records(
            project, node_records=nodes, relevant_node_ids={"EVD-test-001"}
        )


def test_missing_registration_event_is_detected(tmp_path: Path):
    project, request_id, registry, _, claim, source_artifact = _records(tmp_path)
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
    project, request_id, registry, evidence, claim, source_artifact = _records(tmp_path)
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
    project, request_id, registry, _, claim, source_artifact = _records(tmp_path)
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
    project, request_id, registry, evidence, claim, source_artifact = _records(tmp_path)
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



def test_evidence_source_artifact_id_and_hash_are_verified(tmp_path: Path):
    project, request_id, registry, evidence, _, artifact = _records(tmp_path)
    registry.register_evidence(evidence, change_request_id=request_id)
    nodes = {item["node_id"]: item for item in DependencyGraph(project).list_nodes()}
    result = verify_registered_manuscript_records(
        project, node_records=nodes, relevant_node_ids={"EVD-test-001"}
    )
    assert result["evidence_source_artifact_ids_verified"] == [artifact["artifact_id"]]
    assert result["evidence_source_hashes_verified"] is True


def test_evidence_source_hash_mismatch_is_rejected(tmp_path: Path):
    project, request_id, registry, evidence, _, _ = _records(tmp_path)
    evidence["source"]["sha256"] = "0" * 64
    registry.register_evidence(evidence, change_request_id=request_id)
    nodes = {item["node_id"]: item for item in DependencyGraph(project).list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="SHA-256 must match"):
        verify_registered_manuscript_records(
            project, node_records=nodes, relevant_node_ids={"EVD-test-001"}
        )


def test_data_derived_evidence_cannot_use_unregistered_source_identifier(tmp_path: Path):
    project, request_id, registry, evidence, _, _ = _records(tmp_path)
    evidence["source"] = {"path_or_identifier": "ART-not-registered", "sha256": "a" * 64}
    registry.register_evidence(evidence, change_request_id=request_id)
    nodes = {item["node_id"]: item for item in DependencyGraph(project).list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="does not resolve to exactly one"):
        verify_registered_manuscript_records(
            project, node_records=nodes, relevant_node_ids={"EVD-test-001"}
        )


def test_evidence_source_exact_relative_path_is_accepted_and_hash_checked(tmp_path: Path):
    project, request_id, registry, evidence, _, artifact = _records(tmp_path)
    evidence["source"]["path_or_identifier"] = artifact["relative_path"]
    registry.register_evidence(evidence, change_request_id=request_id)
    nodes = {item["node_id"]: item for item in DependencyGraph(project).list_nodes()}
    result = verify_registered_manuscript_records(
        project, node_records=nodes, relevant_node_ids={"EVD-test-001"}
    )
    assert result["evidence_source_artifact_ids_verified"] == [artifact["artifact_id"]]



def _figure_record_fixture(tmp_path: Path, *, tamper_qc_output_hash: bool = False):
    import hashlib
    from smaf.project.state import ProjectState

    project = tmp_path / "figure-project"
    project.mkdir()
    request_id = ProjectState(project).create_change_request(
        user_request="Register a publication figure with immutable source and export provenance.",
        task_type="other",
    )["request_id"]
    source = project / "input.csv"
    source.write_text("x,y\\n1,2\\n", encoding="utf-8")
    artifact = DataRegistry(project).register([source], source_class="instrument_export")[0]
    graph = DependencyGraph(project)
    graph.register_node(artifact["artifact_id"], "source_artifact")
    graph.register_node("CLM-figure-001", "claim", change_request_id=request_id)

    files_root = project / "figures"
    files_root.mkdir()
    def add_file(name: str, content: str):
        path = files_root / name
        path.write_text(content, encoding="utf-8")
        data = path.read_bytes()
        return {
            "relative_path": path.relative_to(project).as_posix(),
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
        }

    script = add_file("plot.py", "import matplotlib.pyplot as plt\\n")
    outputs = {
        "pdf": add_file("figure.pdf", "%PDF-placeholder"),
        "svg": add_file("figure.svg", "<svg/>"),
        "tif": add_file("figure.tif", "TIFF-placeholder"),
        "png": add_file("figure.png", "PNG-placeholder"),
    }
    from PIL import Image
    png_path = files_root / "figure.png"
    Image.new("RGB", (120, 80), "white").save(png_path)
    png_bytes = png_path.read_bytes()
    outputs["png"] = {
        "relative_path": png_path.relative_to(project).as_posix(),
        "sha256": hashlib.sha256(png_bytes).hexdigest(),
        "size_bytes": len(png_bytes),
    }
    qc_content = {
        "status": "PASS_WITH_VISUAL_REVIEW",
        "source_artifact_ids": [artifact["artifact_id"]],
        "source_script": script["relative_path"],
        "source_script_sha256": script["sha256"],
        "source_hashes": [artifact["sha256"]],
        "pdf_font_audit": {
            "status": "PASS",
            "tool": "pdffonts",
            "reason": "Fixture declares embedded Arial TrueType fonts.",
            "fonts": [{
                "name": "ABCDEF+Arial",
                "type": "TrueType",
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }],
        },
        "files": {key: str(project / value["relative_path"]) for key, value in outputs.items()},
        "output_hashes": {
            key: {"sha256": value["sha256"], "size_bytes": value["size_bytes"]}
            for key, value in outputs.items()
        },
    }
    if tamper_qc_output_hash:
        qc_content["output_hashes"]["png"]["sha256"] = "f" * 64
    qc_path = files_root / "figure.qc.json"
    qc_path.write_text(json.dumps(qc_content), encoding="utf-8")
    qc_data = qc_path.read_bytes()
    outputs["qc_json"] = {
        "relative_path": qc_path.relative_to(project).as_posix(),
        "sha256": hashlib.sha256(qc_data).hexdigest(),
        "size_bytes": len(qc_data),
    }
    record = {
        "figure_id": "FIG-figure-001",
        "figure_kind": "figure",
        "version": "1",
        "caption": "Figure 1. Example result.",
        "figure_spec": {"profile": "single_column", "width_mm": 89},
        "source_artifact_ids": [artifact["artifact_id"]],
        "claim_ids": ["CLM-figure-001"],
        "source_script": script,
        "outputs": outputs,
        "created_at": "2026-11-08T10:00:00Z",
    }
    registry = ManuscriptRecordRegistry(project)
    registry.register_figure(record, change_request_id=request_id)
    graph.add_edge(artifact["artifact_id"], "FIG-figure-001", edge_type="derived_from", change_request_id=request_id)
    graph.add_edge("CLM-figure-001", "FIG-figure-001", edge_type="illustrates", change_request_id=request_id)
    return project, graph, record, artifact


def _refresh_figure_registration_event_hash(project: Path, figure_id: str) -> None:
    import hashlib

    record_path = project / "data" / "registry" / "manuscript_records" / "figures" / f"{figure_id}.json"
    record_hash = hashlib.sha256(record_path.read_bytes()).hexdigest()
    event_root = project / "data" / "registry" / "manuscript_records" / "events"
    matches = []
    for event_path in event_root.glob("EVT-*.json"):
        event = json.loads(event_path.read_text(encoding="utf-8"))
        if event.get("record_type") == "figure" and event.get("record_id") == figure_id:
            event["record_sha256"] = record_hash
            event_path.write_text(json.dumps(event, ensure_ascii=False, indent=2), encoding="utf-8")
            matches.append(event_path)
    assert len(matches) == 1


def test_docx_figure_binding_matches_figure_record_caption_and_embedded_image(tmp_path: Path):
    from docx import Document
    from smaf.project.records import _verify_docx_figure_bindings

    project, _, record, _ = _figure_record_fixture(tmp_path)
    docx_path = project / "manuscript.docx"
    document = Document()
    document.add_paragraph("The result is shown in Figure 1.")
    image_path = project / record["outputs"]["png"]["relative_path"]
    document.add_paragraph().add_run().add_picture(str(image_path))
    document.add_paragraph(record["caption"])
    document.save(docx_path)

    result = _verify_docx_figure_bindings(
        project, docx_path, {record["figure_id"]}
    )
    assert result["figure_binding_count"] == 1
    assert result["verified_figure_bindings"][0]["figure_id"] == record["figure_id"]
    assert result["figure_media_hashes_verified"] is True
    assert result["figure_captions_verified"] is True


def test_docx_figure_binding_rejects_caption_or_embedded_image_mismatch(tmp_path: Path):
    from docx import Document
    from PIL import Image
    from smaf.project.records import _verify_docx_figure_bindings

    project, _, record, _ = _figure_record_fixture(tmp_path)
    expected_image = project / record["outputs"]["png"]["relative_path"]
    wrong_image = project / "figures" / "wrong.png"
    Image.new("RGB", (120, 80), "black").save(wrong_image)

    wrong_image_docx = project / "wrong_image.docx"
    document = Document()
    document.add_paragraph().add_run().add_picture(str(wrong_image))
    document.add_paragraph(record["caption"])
    document.save(wrong_image_docx)
    with pytest.raises(ManuscriptRecordError, match="embedded DOCX image bytes differ"):
        _verify_docx_figure_bindings(
            project, wrong_image_docx, {record["figure_id"]}
        )

    wrong_caption_docx = project / "wrong_caption.docx"
    document = Document()
    document.add_paragraph().add_run().add_picture(str(expected_image))
    document.add_paragraph("Figure 1. Different scientific caption.")
    document.save(wrong_caption_docx)
    with pytest.raises(ManuscriptRecordError, match="caption differs from immutable FigureRecord"):
        _verify_docx_figure_bindings(
            project, wrong_caption_docx, {record["figure_id"]}
        )


def test_figure_record_binds_script_exports_qc_and_claims(tmp_path: Path):
    project, graph, record, artifact = _figure_record_fixture(tmp_path)
    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    result = verify_registered_manuscript_records(
        project,
        node_records=nodes,
        relevant_node_ids={"FIG-figure-001"},
        active_edges=graph.list_edges(),
    )
    assert result["figure_record_ids_verified"] == ["FIG-figure-001"]
    assert result["evidence_source_artifact_ids_verified"] == [artifact["artifact_id"]]


def test_figure_record_accepts_pdf_tiff_policy_limited_exports(tmp_path: Path):
    import hashlib

    project, graph, record, _ = _figure_record_fixture(tmp_path)
    record_path = project / "data/registry/manuscript_records/figures/FIG-figure-001.json"
    qc_path = project / record["outputs"]["qc_json"]["relative_path"]
    qc = json.loads(qc_path.read_text(encoding="utf-8"))

    for extension in ("svg", "png"):
        record["outputs"].pop(extension)
        stale_path = Path(qc["files"].pop(extension))
        qc["output_hashes"].pop(extension)
        stale_path.unlink()

    qc_path.write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
    qc_bytes = qc_path.read_bytes()
    record["outputs"]["qc_json"]["sha256"] = hashlib.sha256(qc_bytes).hexdigest()
    record["outputs"]["qc_json"]["size_bytes"] = len(qc_bytes)
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    _refresh_figure_registration_event_hash(project, "FIG-figure-001")

    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    result = verify_registered_manuscript_records(
        project,
        node_records=nodes,
        relevant_node_ids={"FIG-figure-001"},
        active_edges=graph.list_edges(),
    )
    assert result["figure_record_ids_verified"] == ["FIG-figure-001"]


def test_manuscript_record_cli_verifies_a_registered_figure(tmp_path: Path, monkeypatch):
    import sys

    from smaf.project.records import main as record_main

    project, _, record, _ = _figure_record_fixture(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smaf-manuscript-record",
            "--project-root",
            str(project),
            "verify",
            "--node-id",
            record["figure_id"],
        ],
    )

    assert record_main() == 0


def test_machine_figure_record_gate_reverifies_registered_figure(tmp_path: Path):
    from smaf.runtime.gates import GateEvaluationError, GateEvaluatorRegistry

    project, _, record, _ = _figure_record_fixture(tmp_path)
    event_root = project / "data" / "registry" / "manuscript_records" / "events"
    registration = next(
        event
        for path in event_root.glob("EVT-*.json")
        for event in [json.loads(path.read_text(encoding="utf-8"))]
        if event.get("record_id") == record["figure_id"]
    )
    request_id = registration["change_request_id"]
    evaluator = GateEvaluatorRegistry(project)
    evidence = {"verified_figure_record_ids": [record["figure_id"]]}
    result = evaluator.evaluate_machine(
        {"gate": "immutable_figure_record_registration"},
        evidence,
        context={"request_id": request_id},
    )

    assert result["outcome"] == "PASS"
    assert result["machine_checks"]["verified_figure_record_ids"] == [record["figure_id"]]
    assert result["machine_checks"]["figure_dependency_graph_reconciled"] is True
    assert result["machine_checks"]["active_change_request_binding_verified"] is True

    changed_export = project / record["outputs"]["tif"]["relative_path"]
    changed_export.write_bytes(b"tampered after Figure record registration")
    with pytest.raises(GateEvaluationError, match="immutable Figure record audit failed"):
        evaluator.evaluate_machine(
            {"gate": "immutable_figure_record_registration"},
            evidence,
            context={"request_id": request_id},
        )


def test_machine_figure_record_gate_rejects_cross_request_record(tmp_path: Path):
    from smaf.runtime.gates import GateEvaluationError, GateEvaluatorRegistry

    project, _, record, _ = _figure_record_fixture(tmp_path)
    evaluator = GateEvaluatorRegistry(project)
    with pytest.raises(GateEvaluationError, match="not registered under active Change Request"):
        evaluator.evaluate_machine(
            {"gate": "immutable_figure_record_registration"},
            {"verified_figure_record_ids": [record["figure_id"]]},
            context={"request_id": "CR-unrelated"},
        )


def test_figure_record_detects_export_tampering(tmp_path: Path):
    project, graph, record, _ = _figure_record_fixture(tmp_path)
    (project / record["outputs"]["png"]["relative_path"]).write_text("tampered", encoding="utf-8")
    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="bytes no longer match"):
        verify_registered_manuscript_records(
            project,
            node_records=nodes,
            relevant_node_ids={"FIG-figure-001"},
            active_edges=graph.list_edges(),
        )


def test_figure_record_claim_ids_must_match_graph_illustrations(tmp_path: Path):
    project, graph, record, _ = _figure_record_fixture(tmp_path)
    altered = dict(record, claim_ids=["CLM-figure-002"])
    path = project / "data/registry/manuscript_records/figures/FIG-figure-001.json"
    path.write_text(json.dumps(altered), encoding="utf-8")
    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="claim_ids must match every and only"):
        verify_registered_manuscript_records(
            project,
            node_records=nodes,
            relevant_node_ids={"FIG-figure-001"},
            active_edges=graph.list_edges(),
        )


def _register_passage_fixture(tmp_path: Path):
    from smaf.manuscript.composer import TEMPLATE_ID, compose_manuscript, create_structured_template

    project, request_id, registry, _, claim, _ = _records(tmp_path)
    claim = dict(claim, supporting_evidence_ids=[])
    registry.register_claim(claim, change_request_id=request_id)
    package_path = project / "manuscript.content.json"
    package = {
        "schema_version": "1.0",
        "document": {
            "document_class": "manuscript_fragment",
            "article_type": "original_research",
            "template_id": TEMPLATE_ID,
            "components": [{
                "slot": "introduction",
                "paragraphs": ["This paragraph states the registered finding."],
            }],
        },
        "passage_bindings": [{
            "passage_id": "TXT-intro_01",
            "slot": "introduction",
            "paragraph_index": 0,
            "claim_ids": ["CLM-test-001"],
            "figure_ids": [],
        }],
    }
    package_path.write_text(json.dumps(package), encoding="utf-8")
    template = create_structured_template(project / "template.docx")
    docx_path = compose_manuscript(package_path, template, project / "manuscript.docx")
    result = register_passages_from_manuscript(
        project,
        package_path.relative_to(project),
        docx_path.relative_to(project),
        change_request_id=request_id,
    )
    return project, request_id, result, package_path, docx_path



def test_standalone_passage_registration_also_persists_references(tmp_path: Path):
    from smaf.manuscript.composer import TEMPLATE_ID, compose_manuscript, create_structured_template

    project, request_id, registry, _, claim, _ = _records(tmp_path)
    registry.register_claim(dict(claim, supporting_evidence_ids=[]), change_request_id=request_id)
    paragraph = "The treatment changes the signal (Smith et al., 2020)."
    bibliography = "Smith J, Doe A. Example paper. Journal of Tests. 2020;1:1-5."
    package = {
        "schema_version": "1.0",
        "document": {
            "document_class": "manuscript_fragment",
            "article_type": "original_research",
            "template_id": TEMPLATE_ID,
            "components": [
                {"slot": "introduction", "paragraphs": [paragraph]},
                {"slot": "references", "paragraphs": [bibliography]},
            ],
        },
        "passage_bindings": [{
            "passage_id": "TXT-cited_paragraph",
            "slot": "introduction",
            "paragraph_index": 0,
            "claim_ids": ["CLM-test-001"],
            "figure_ids": [],
            "citation_ids": ["REF-smith2020"],
        }],
        "references": [{
            "reference_id": "REF-smith2020",
            "citation_key": "Smith2020",
            "in_text_forms": ["(Smith et al., 2020)"],
            "source_type": "journal_article",
            "bibliography_text": bibliography,
            "bibliography_paragraph_index": 0,
            "verification_status": "unverified",
        }],
    }
    package_path = project / "cited.manuscript.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    template = create_structured_template(project / "template.docx")
    docx_path = compose_manuscript(package_path, template, project / "cited.docx")

    result = register_passages_from_manuscript(
        project, package_path, docx_path, change_request_id=request_id
    )
    assert result["registered_reference_count"] == 1
    assert result["references"][0]["record_id"] == "REF-smith2020"
    graph = DependencyGraph(project)
    edges = graph.list_edges()
    assert any(
        edge["upstream_id"] == "REF-smith2020"
        and edge["downstream_id"] == "TXT-cited_paragraph"
        and edge["edge_type"] == "cited_by"
        for edge in edges
    )
    checks = verify_registered_manuscript_records(
        project,
        node_records={item["node_id"]: item for item in graph.list_nodes()},
        relevant_node_ids={"TXT-cited_paragraph"},
        active_edges=edges,
    )
    assert checks["reference_record_ids_verified"] == ["REF-smith2020"]


def test_passage_registration_binds_content_docx_claim_and_graph(tmp_path: Path):
    project, request_id, result, package_path, docx_path = _register_passage_fixture(tmp_path)
    assert result["registered_passage_count"] == 1
    assert result["passages"][0]["record"]["record_type"] == "passage"
    graph = DependencyGraph(project)
    edges = graph.list_edges()
    assert any(
        edge["upstream_id"] == "CLM-test-001"
        and edge["downstream_id"] == "TXT-intro_01"
        and edge["edge_type"] == "described_by"
        and edge["change_request_id"] == request_id
        for edge in edges
    )
    checks = verify_registered_manuscript_records(
        project,
        node_records={item["node_id"]: item for item in graph.list_nodes()},
        relevant_node_ids={"TXT-intro_01"},
        active_edges=edges,
    )
    assert checks["passage_record_ids_verified"] == ["TXT-intro_01"]
    assert checks["claim_record_ids_verified"] == ["CLM-test-001"]


def test_passage_docx_tampering_is_detected(tmp_path: Path):
    project, _, _, _, docx_path = _register_passage_fixture(tmp_path)
    docx_path.write_bytes(docx_path.read_bytes() + b"tampered")
    graph = DependencyGraph(project)
    with pytest.raises(ManuscriptRecordError, match="bytes no longer match"):
        verify_registered_manuscript_records(
            project,
            node_records={item["node_id"]: item for item in graph.list_nodes()},
            relevant_node_ids={"TXT-intro_01"},
            active_edges=graph.list_edges(),
        )


def test_passage_claim_links_must_match_recorded_claim_ids(tmp_path: Path):
    project, _, _, _, _ = _register_passage_fixture(tmp_path)
    graph = DependencyGraph(project)
    edge = next(
        item for item in graph.list_edges()
        if item["upstream_id"] == "CLM-test-001" and item["downstream_id"] == "TXT-intro_01"
    )
    graph.retire_edge(edge["edge_id"], reason="Regression test removes the Claim link.")
    with pytest.raises(ManuscriptRecordError, match="passage claim_ids must match"):
        verify_registered_manuscript_records(
            project,
            node_records={item["node_id"]: item for item in graph.list_nodes()},
            relevant_node_ids={"TXT-intro_01"},
            active_edges=graph.list_edges(),
        )



def test_direct_figure_record_registration_requires_approved_blueprint(tmp_path: Path) -> None:
    project, _, record, _ = _figure_record_fixture(tmp_path)
    request = ProjectState(project).create_change_request(
        user_request="Update a manuscript figure under a registered scientific argument.",
        task_type="update_figure_table",
    )

    with pytest.raises(
        ManuscriptRecordError,
        match="blocked by the approved Blueprint ART snapshot",
    ):
        ManuscriptRecordRegistry(project).register_figure(
            record, change_request_id=request["request_id"]
        )



def _bind_structured_figure_policy(
    project: Path,
    record: dict,
    *,
    tamper_policy: bool = False,
    output_formats: list[str] | None = None,
) -> None:
    import hashlib
    from datetime import datetime, timezone

    from smaf.figures.policy import effective_figure_policy_digest
    from smaf.figures.policy import figure_policy_baseline_path

    figure_spec = {
        "schema_version": "1.0",
        "figure_id": record["figure_id"],
        "purpose": "Test the persistent structured Figure record.",
        "key_message": "The source-linked test fixture is recorded.",
        "width_profile": "single_column",
        "layout_template": "single",
        "panels": [{
            "panel_id": "a",
            "role": "main_result",
            "message": "Fixture panel.",
            "plot_type": "line",
            "source_artifact_ids": record["source_artifact_ids"],
            "claim_ids": record["claim_ids"],
            "x_axis": {"label": "X", "unit": None, "scale": "linear", "minimum": None, "maximum": None},
            "y_axis": {"label": "Y", "unit": None, "scale": "linear", "minimum": None, "maximum": None},
            "series": [{
                "series_id": "fixture_series",
                "label": "Fixture",
                "entity_id": "fixture:entity",
                "source_artifact_id": record["source_artifact_ids"][0],
                "x_field": "x",
                "y_field": "y",
                "error_field": None,
                "value_field": None,
                "filters": [],
                "claim_ids": record["claim_ids"],
                "limitations": [],
            }],
            "limitations": [],
        }],
        "shared_legend": "none",
        "shared_colourbar": False,
        "source_artifact_ids": record["source_artifact_ids"],
        "claim_ids": record["claim_ids"],
        "rationale": "Persistent record test fixture.",
        "open_questions": [],
    }
    spec_dir = project / "plans" / "figures" / "specs"
    spec_dir.mkdir(parents=True, exist_ok=True)
    spec_path = spec_dir / f"{record['figure_id']}.json"
    spec_bytes = (json.dumps(figure_spec, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    spec_path.write_bytes(spec_bytes)
    spec_source = {
        "relative_path": spec_path.relative_to(project).as_posix(),
        "sha256": hashlib.sha256(spec_bytes).hexdigest(),
        "size_bytes": len(spec_bytes),
    }

    baseline_path = figure_policy_baseline_path()
    baseline_hash = hashlib.sha256(baseline_path.read_bytes()).hexdigest()
    policy_record = {
        "schema_version": "1.0",
        "policy_id": "",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "RESOLVED",
        "resolution_outcomes": ["RESOLVED"],
        "figure_id": record["figure_id"],
        "resolved_values": {
            "width_mm": 89.0,
            "categorical_palette": ["#000000"],
            "output_formats": output_formats or ["pdf", "svg", "tif", "png"],
        },
        "source_verification_state": "NOT_REQUIRED",
        "canonical_input_hashes": {
            "baseline_sha256": baseline_hash,
            "figure_spec_sha256": spec_source["sha256"],
            "journal_override_sha256": None,
        },
        "source_register": [{
            "source_id": "smaf_figure_visual_baseline",
            "authority": "framework_default",
            "sha256": baseline_hash,
            "path": baseline_path.name,
        }],
    }
    policy_record["policy_id"] = f"FPOL-{effective_figure_policy_digest(policy_record)[:16]}"
    policy_dir = project / "plans" / "figure_policies" / "records"
    policy_dir.mkdir(parents=True, exist_ok=True)
    policy_path = policy_dir / f"{policy_record['policy_id']}.json"
    policy_bytes = (json.dumps(policy_record, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    policy_path.write_bytes(policy_bytes)
    policy_file = {
        "relative_path": policy_path.relative_to(project).as_posix(),
        "sha256": hashlib.sha256(policy_bytes).hexdigest(),
        "size_bytes": len(policy_bytes),
    }

    record["figure_spec"] = figure_spec
    record["figure_spec_source"] = spec_source
    record["effective_policy"] = {
        "policy_id": policy_record["policy_id"],
        "record": policy_file,
    }
    entity_id = "fixture:entity"
    palette = policy_record["resolved_values"]["categorical_palette"]
    palette_sha256 = hashlib.sha256(
        json.dumps(palette, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    entity_hash = hashlib.sha256(entity_id.encode("utf-8")).hexdigest()
    semantic_path = project / "plans" / "figure_semantics" / "entities" / f"{entity_hash}.json"
    semantic_path.parent.mkdir(parents=True, exist_ok=True)
    semantic_record = {
        "schema_version": 1,
        "entity_id": entity_id,
        "colour_hex": palette[0],
        "palette_sha256": palette_sha256,
        "assigned_at": datetime.now(timezone.utc).isoformat(),
        "assigned_by": "smaf.figure_semantic_registry",
        "host": "test-host",
    }
    semantic_bytes = (json.dumps(semantic_record, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    semantic_path.write_bytes(semantic_bytes)
    record["semantic_assignments"] = [{
        "entity_id": entity_id,
        "colour_hex": palette[0],
        "palette_sha256": palette_sha256,
        "relative_path": semantic_path.relative_to(project).as_posix(),
        "sha256": hashlib.sha256(semantic_bytes).hexdigest(),
        "size_bytes": len(semantic_bytes),
    }]
    qc_path = project / record["outputs"]["qc_json"]["relative_path"]
    qc = json.loads(qc_path.read_text(encoding="utf-8"))
    qc["figure_spec"] = figure_spec
    qc["figure_spec_path"] = spec_source["relative_path"]
    qc["figure_spec_sha256"] = spec_source["sha256"]
    qc["semantic_assignments"] = record["semantic_assignments"]
    qc["effective_policy_id"] = policy_record["policy_id"]
    qc["effective_policy_path"] = policy_file["relative_path"]
    qc["effective_policy_sha256"] = policy_file["sha256"]
    qc_path.write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
    qc_bytes = qc_path.read_bytes()
    record["outputs"]["qc_json"]["sha256"] = hashlib.sha256(qc_bytes).hexdigest()
    record["outputs"]["qc_json"]["size_bytes"] = len(qc_bytes)
    if tamper_policy:
        policy_path.write_text(policy_path.read_text(encoding="utf-8") + " ", encoding="utf-8")


def test_structured_figure_record_binds_spec_policy_qc_and_baseline(tmp_path: Path):
    import jsonschema

    project, graph, record, artifact = _figure_record_fixture(tmp_path)
    _bind_structured_figure_policy(project, record)
    figure_schema = json.loads(
        (Path(__file__).resolve().parents[1] / "schemas" / "figure_record.schema.json").read_text()
    )
    jsonschema.validate(record, figure_schema)
    record_path = project / "data/registry/manuscript_records/figures/FIG-figure-001.json"
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    _refresh_figure_registration_event_hash(project, "FIG-figure-001")

    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    result = verify_registered_manuscript_records(
        project,
        node_records=nodes,
        relevant_node_ids={"FIG-figure-001"},
        active_edges=graph.list_edges(),
    )
    assert result["figure_record_ids_verified"] == ["FIG-figure-001"]


def test_structured_figure_record_accepts_policy_limited_pdf_tiff_exports(tmp_path: Path):
    import hashlib

    project, graph, record, _ = _figure_record_fixture(tmp_path)
    record_path = project / "data/registry/manuscript_records/figures/FIG-figure-001.json"
    qc_path = project / record["outputs"]["qc_json"]["relative_path"]
    qc = json.loads(qc_path.read_text(encoding="utf-8"))

    for extension in ("svg", "png"):
        record["outputs"].pop(extension)
        stale_path = Path(qc["files"].pop(extension))
        qc["output_hashes"].pop(extension)
        stale_path.unlink()

    qc_path.write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
    qc_bytes = qc_path.read_bytes()
    record["outputs"]["qc_json"]["sha256"] = hashlib.sha256(qc_bytes).hexdigest()
    record["outputs"]["qc_json"]["size_bytes"] = len(qc_bytes)
    _bind_structured_figure_policy(project, record, output_formats=["pdf", "tif"])
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    _refresh_figure_registration_event_hash(project, "FIG-figure-001")

    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    result = verify_registered_manuscript_records(
        project,
        node_records=nodes,
        relevant_node_ids={"FIG-figure-001"},
        active_edges=graph.list_edges(),
    )
    assert result["figure_record_ids_verified"] == ["FIG-figure-001"]


def test_structured_figure_record_rejects_stale_policy_excluded_export(tmp_path: Path):
    import hashlib

    project, graph, record, _ = _figure_record_fixture(tmp_path)
    record_path = project / "data/registry/manuscript_records/figures/FIG-figure-001.json"
    qc_path = project / record["outputs"]["qc_json"]["relative_path"]
    qc = json.loads(qc_path.read_text(encoding="utf-8"))

    for extension in ("svg", "png"):
        record["outputs"].pop(extension)
        qc["files"].pop(extension)
        qc["output_hashes"].pop(extension)

    qc_path.write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
    qc_bytes = qc_path.read_bytes()
    record["outputs"]["qc_json"]["sha256"] = hashlib.sha256(qc_bytes).hexdigest()
    record["outputs"]["qc_json"]["size_bytes"] = len(qc_bytes)
    _bind_structured_figure_policy(project, record, output_formats=["pdf", "tif"])
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    _refresh_figure_registration_event_hash(project, "FIG-figure-001")

    nodes = {item["node_id"]: item for item in graph.list_nodes()}
    with pytest.raises(ManuscriptRecordError, match="contains formats excluded"):
        verify_registered_manuscript_records(
            project,
            node_records=nodes,
            relevant_node_ids={"FIG-figure-001"},
            active_edges=graph.list_edges(),
        )


def test_structured_figure_record_rejects_tampered_semantic_assignment(tmp_path: Path):
    project, graph, record, _ = _figure_record_fixture(tmp_path)
    _bind_structured_figure_policy(project, record)
    record_path = project / "data/registry/manuscript_records/figures/FIG-figure-001.json"
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    semantic_path = project / record["semantic_assignments"][0]["relative_path"]
    semantic = json.loads(semantic_path.read_text(encoding="utf-8"))
    semantic["colour_hex"] = "#E69F00"
    semantic_path.write_text(json.dumps(semantic, ensure_ascii=False, indent=2), encoding="utf-8")
    nodes = {item["node_id"]: item for item in graph.list_nodes()}

    with pytest.raises(ManuscriptRecordError, match="bytes no longer match"):
        verify_registered_manuscript_records(
            project,
            node_records=nodes,
            relevant_node_ids={"FIG-figure-001"},
            active_edges=graph.list_edges(),
        )


def test_structured_figure_record_rejects_tampered_effective_policy(tmp_path: Path):
    project, graph, record, _ = _figure_record_fixture(tmp_path)
    _bind_structured_figure_policy(project, record, tamper_policy=True)
    record_path = project / "data/registry/manuscript_records/figures/FIG-figure-001.json"
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    nodes = {item["node_id"]: item for item in graph.list_nodes()}

    with pytest.raises(ManuscriptRecordError, match="bytes no longer match"):
        verify_registered_manuscript_records(
            project,
            node_records=nodes,
            relevant_node_ids={"FIG-figure-001"},
            active_edges=graph.list_edges(),
        )


def test_figure_record_reconciliation_rejects_qc_output_hash_mismatch(tmp_path: Path):
    project, graph, _, _ = _figure_record_fixture(tmp_path, tamper_qc_output_hash=True)
    nodes = {item["node_id"]: item for item in graph.list_nodes()}

    with pytest.raises(ManuscriptRecordError, match="QC report output hash/size differs"):
        verify_registered_manuscript_records(
            project,
            node_records=nodes,
            relevant_node_ids={"FIG-figure-001"},
            active_edges=graph.list_edges(),
        )
