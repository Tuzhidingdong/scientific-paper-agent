from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from smaf.manuscript.integration import ManuscriptIntegrationError, register_manuscript_package
from smaf.project.dependencies import DependencyGraph
from smaf.project.state import ProjectState


def _package(tmp_path: Path, *, approve_blueprint: bool = True):
    root = tmp_path / "project"
    root.mkdir()
    request = ProjectState(root).create_change_request(
        user_request="Draft evidence-linked results.", task_type="draft_section"
    )
    source = root / "fixture.csv"
    source.write_text("x,y\\n1,2\\n", encoding="utf-8")
    from smaf.project.registry import DataRegistry

    artifact_record = DataRegistry(root).register(
        [source], source_class="instrument_export"
    )[0]
    source_node_id = artifact_record["artifact_id"]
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
    if approve_blueprint:
        _approve_test_blueprint(root)
    return root, request["request_id"], content_path, sidecar, provenance, docx_path


def _approve_test_blueprint(root: Path) -> dict:
    from smaf.project.blueprint import BlueprintManager
    from smaf.project.registry import DataRegistry

    artifacts = DataRegistry(root).list_artifacts()
    artifact_ids = [item["artifact_id"] for item in artifacts]
    if not artifact_ids:
        raise AssertionError("test Blueprint requires at least one ART record")
    assignments = []
    for artifact in artifacts:
        is_literature = artifact["source_class"] == "literature_document"
        assignments.append({
            "artifact_id": artifact["artifact_id"],
            "asset_kind": "literature" if is_literature else "dataset",
            "proposed_role": "literature_background" if is_literature else "raw_data",
            "rationale": "Deterministic test fixture; all fixture assets are explicitly selected.",
            "confidence": "medium",
        })
    proposal = {
        "working_title": "Evidence-linked integration test",
        "research_question": "Does the registered test evidence support the test claim?",
        "research_gap": "Test fixture only.",
        "proposed_thesis": "The test fixtures provide a source-linked example.",
        "narrative_arc": [{
            "step": "Connect registered sources to a manuscript claim.",
            "argument": "Each supplied fixture asset is included in the deterministic integration test.",
            "supporting_artifact_ids": artifact_ids,
            "limitations": ["This is not a scientific conclusion."],
        }],
        "registered_artifact_ids": artifact_ids,
        "author_selected_artifact_ids": artifact_ids,
        "potential_contributions": [],
        "artifact_assignments": assignments,
        "methods_map": [],
        "figure_plan": [],
        "paper_outline": [{
            "section": "Results",
            "purpose": "Exercise structured manuscript integration.",
            "supporting_artifact_ids": artifact_ids,
        }],
        "unassigned_artifact_ids": [],
        "open_questions": [],
        "limitations": ["Test fixture only."],
    }
    proposal_path = root / "test-blueprint-proposal.json"
    proposal_path.write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding="utf-8")
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    return manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approve the exact ART snapshot for this integration fixture.",
    )


def test_manuscript_integration_blocks_writing_without_approved_blueprint(tmp_path: Path):
    root, request_id, _, _, _, _ = _package(tmp_path, approve_blueprint=False)

    with pytest.raises(
        ManuscriptIntegrationError,
        match="blocked by the approved Blueprint ART snapshot",
    ):
        register_manuscript_package(
            root,
            change_request_id=request_id,
            content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",
            docx_relative_path="draft.docx",
        )

    records_root = root / "data" / "registry" / "manuscript_records"
    assert not (records_root / "evidence" / "EVD-integration-001.json").exists()
    assert not (records_root / "claims" / "CLM-integration-001.json").exists()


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



def _attach_reference(root: Path, content_path: Path, docx_path: Path, sidecar: Path):
    from smaf.manuscript.composer import compose_manuscript
    content = json.loads(content_path.read_text(encoding="utf-8"))
    content["document"]["components"][0]["paragraphs"][0] += " (Smith et al., 2020)."
    bibliography = "Smith J, Doe A. Example paper. Journal of Tests. 2020;1:1-5. https://doi.org/10.1000/example"
    content["document"]["components"].append({"slot": "references", "paragraphs": [bibliography]})
    content["passage_bindings"][0]["citation_ids"] = ["REF-smith2020"]
    content["references"] = [{
        "reference_id":"REF-smith2020","citation_key":"Smith2020","in_text_forms":["(Smith et al., 2020)"],
        "source_type":"journal_article","bibliography_text":bibliography,"bibliography_paragraph_index":0,
        "authors":["Smith J","Doe A"],"year":"2020","title":"Example paper","container_title":"Journal of Tests",
        "volume":"1","pages":"1-5","doi":"10.1000/example","verification_status":"unverified"
    }]
    content_path.write_text(json.dumps(content,ensure_ascii=False),encoding="utf-8")
    docx_path.unlink()
    compose_manuscript(content_path,root/"template.docx",docx_path)
    provenance=json.loads(sidecar.read_text(encoding="utf-8"))
    provenance["content_package"]["sha256"]=hashlib.sha256(content_path.read_bytes()).hexdigest()
    sidecar.write_text(json.dumps(provenance),encoding="utf-8")


def test_registers_persistent_reference_and_links_it_to_cited_passage(tmp_path: Path):
    root, request_id, content, sidecar, _, docx = _package(tmp_path)
    _attach_reference(root,content,docx,sidecar)
    result=register_manuscript_package(root,change_request_id=request_id,content_relative_path="draft.manuscript.json",
        provenance_relative_path="draft.provenance.json",docx_relative_path="draft.docx")
    assert result["reference_ids_registered"]==["REF-smith2020"]
    reference=json.loads((root/"data/registry/manuscript_records/references/REF-smith2020.json").read_text(encoding="utf-8"))
    assert reference["citation_key"]=="Smith2020" and reference["verification_status"]=="unverified"
    edges=DependencyGraph(root).list_edges()
    assert any(e["upstream_id"]=="REF-smith2020" and e["downstream_id"]=="TXT-integration_001" and e["edge_type"]=="cited_by" for e in edges)
    assert result["persistent_record_checks"]["reference_record_ids_verified"]==["REF-smith2020"]


def test_rejects_reference_without_matching_in_text_citation_before_registration(tmp_path: Path):
    root, request_id, content, sidecar, _, docx = _package(tmp_path)
    _attach_reference(root,content,docx,sidecar)
    package=json.loads(content.read_text(encoding="utf-8"))
    package["document"]["components"][0]["paragraphs"][0]="The integrated signal increased after treatment."
    content.write_text(json.dumps(package),encoding="utf-8")
    provenance=json.loads(sidecar.read_text(encoding="utf-8"))
    provenance["content_package"]["sha256"]=hashlib.sha256(content.read_bytes()).hexdigest()
    sidecar.write_text(json.dumps(provenance),encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError,match="no declared in-text citation form"):
        register_manuscript_package(root,change_request_id=request_id,content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",docx_relative_path="draft.docx")
    assert not (root/"data/registry/manuscript_records/claims/CLM-integration-001.json").exists()


def test_reference_graph_edges_must_match_passage_citation_ids(tmp_path: Path):
    root, request_id, content, sidecar, _, docx = _package(tmp_path)
    _attach_reference(root,content,docx,sidecar)
    register_manuscript_package(root,change_request_id=request_id,content_relative_path="draft.manuscript.json",
        provenance_relative_path="draft.provenance.json",docx_relative_path="draft.docx")
    graph=DependencyGraph(root)
    edge=next(e for e in graph.list_edges() if e["upstream_id"]=="REF-smith2020" and e["downstream_id"]=="TXT-integration_001")
    graph.retire_edge(edge["edge_id"],reason="Regression test removes the citation link.")
    nodes={item["node_id"]:item for item in graph.list_nodes()}
    from smaf.project.records import ManuscriptRecordError,verify_registered_manuscript_records
    with pytest.raises(ManuscriptRecordError,match="passage citation_ids must match"):
        verify_registered_manuscript_records(root,node_records=nodes,relevant_node_ids={"TXT-integration_001"},
            active_edges=graph.list_edges())



def _attach_literature_evidence(root: Path, content_path: Path, sidecar: Path, docx_path: Path):
    from smaf.manuscript.composer import compose_manuscript
    content = json.loads(content_path.read_text(encoding="utf-8"))
    content["document"]["components"][0]["paragraphs"][0] += " (Smith et al., 2020)."
    bibliography = "Smith J, Doe A. Example paper. Journal of Tests. 2020;1:1-5. https://doi.org/10.1000/example"
    content["document"]["components"].append({"slot": "references", "paragraphs": [bibliography]})
    content["passage_bindings"][0]["citation_ids"] = ["REF-smith2020"]
    content["references"] = [{
        "reference_id":"REF-smith2020","citation_key":"Smith2020","in_text_forms":["(Smith et al., 2020)"],
        "source_type":"journal_article","bibliography_text":bibliography,"bibliography_paragraph_index":0,
        "authors":["Smith J","Doe A"],"year":"2020","title":"Example paper","container_title":"Journal of Tests",
        "volume":"1","pages":"1-5","doi":"10.1000/example","verification_status":"unverified"
    }]
    content_path.write_text(json.dumps(content,ensure_ascii=False),encoding="utf-8")
    docx_path.unlink()
    compose_manuscript(content_path,root/"template.docx",docx_path)

    source_file = root/"smith2020.pdf"
    source_bytes = b"%PDF-1.4\\nSMAF test-only registered source copy\\n%%EOF\\n"
    source_file.write_bytes(source_bytes)
    from smaf.project.registry import DataRegistry

    artifact = DataRegistry(root).register(
        [source_file], source_class="literature_document"
    )[0]
    artifact_id = artifact["artifact_id"]

    provenance=json.loads(sidecar.read_text(encoding="utf-8"))
    literature_record={
        "evidence_id":"EVD-literature-smith2020",
        "evidence_type":"literature",
        "description":"Reported electrolyte conductivity under the cited concentration condition.",
        "source":{
            "path_or_identifier":artifact_id,
            "reference_id":"REF-smith2020",
            "doi":"10.1000/example",
            "sha256":artifact["sha256"],
            "page":"4",
            "section":"Results",
            "quote":"The conductivity increased from 12 to 18 mS cm-1 under the stated condition."
        },
        "extraction_or_analysis_method":"Direct inspection of the registered publisher PDF.",
        "limitations":["Only the cited result and surrounding page were assessed."],
        "verification_status":"partially_verified"
    }
    provenance["evidence_records"].append(literature_record)
    provenance["evidence_sources"].append({"evidence_id":"EVD-literature-smith2020","source_node_id":artifact_id})
    provenance["claim_records"][0]["supporting_evidence_ids"].append("EVD-literature-smith2020")
    provenance["content_package"]["sha256"]=hashlib.sha256(content_path.read_bytes()).hexdigest()
    sidecar.write_text(json.dumps(provenance,ensure_ascii=False),encoding="utf-8")
    _approve_test_blueprint(root)
    return artifact_id


def test_literature_evidence_links_reference_claim_and_registered_source_artifact(tmp_path: Path):
    root, request_id, content, sidecar, _, docx = _package(tmp_path)
    artifact_id = _attach_literature_evidence(root,content,sidecar,docx)
    result=register_manuscript_package(root,change_request_id=request_id,content_relative_path="draft.manuscript.json",
        provenance_relative_path="draft.provenance.json",docx_relative_path="draft.docx")
    assert "EVD-literature-smith2020" in result["evidence_ids_registered"]
    edges=DependencyGraph(root).list_edges()
    assert any(e["upstream_id"]==artifact_id and e["downstream_id"]=="EVD-literature-smith2020" and e["edge_type"]=="supports" for e in edges)
    assert any(e["upstream_id"]=="REF-smith2020" and e["downstream_id"]=="EVD-literature-smith2020" and e["edge_type"]=="documents" for e in edges)
    assert result["persistent_record_checks"]["reference_record_ids_verified"]==["REF-smith2020"]
    assert "ART-literature-smith2020" in result["persistent_record_checks"]["evidence_source_artifact_ids_verified"]


def test_literature_evidence_cannot_be_registered_without_bound_reference_and_artifact(tmp_path: Path):
    root, request_id, content, sidecar, _, docx = _package(tmp_path)
    _attach_reference(root,content,docx,sidecar)
    provenance=json.loads(sidecar.read_text(encoding="utf-8"))
    provenance["evidence_records"][0]["evidence_type"]="literature"
    provenance["evidence_records"][0]["source"].update({
        "reference_id":"REF-missing","doi":"10.1000/example","quote":"A sufficiently long source excerpt appears here.",
        "page":"3","sha256":"0"*64
    })
    sidecar.write_text(json.dumps(provenance),encoding="utf-8")
    with pytest.raises(ManuscriptIntegrationError,match="REF ID absent"):
        register_manuscript_package(root,change_request_id=request_id,content_relative_path="draft.manuscript.json",
            provenance_relative_path="draft.provenance.json",docx_relative_path="draft.docx")
    assert not (root/"data/registry/manuscript_records/evidence/EVD-integration-001.json").exists()



def _save_crossref_update_audit(root: Path, *, update_to: list[dict]):
    from smaf.project.reference_verification import CrossrefMetadataVerifier

    payload = {"message": {
        "DOI": "10.1000/example",
        "title": ["Example paper"],
        "author": [{"family": "Smith"}, {"family": "Doe"}],
        "published-print": {"date-parts": [[2020, 1, 1]]},
        "container-title": ["Journal of Tests"],
        "volume": "1",
        "update-to": update_to,
    }}
    audit = CrossrefMetadataVerifier(
        root, fetcher=lambda doi, **kwargs: (200, payload, None),
        request_interval_seconds=0,
    ).verify_records([{
        "reference_id":"REF-smith2020","citation_key":"Smith2020","doi":"10.1000/example",
        "title":"Example paper","year":"2020","container_title":"Journal of Tests","volume":"1",
    }])
    audit_dir = root / "data" / "audit"
    audit_dir.mkdir(parents=True, exist_ok=True)
    audit_path = audit_dir / "reference_verification_fixture.json"
    audit_path.write_text(json.dumps(audit), encoding="utf-8")
    return audit, hashlib.sha256(audit_path.read_bytes()).hexdigest()


def _literature_review_report(artifact_id: str, artifact_hash: str, audit: dict | None = None, audit_hash: str | None = None):
    return {
        "review_id": "REV-literature-source-001",
        "reviewer_role": "worker_b_critical_reviewer",
        "manuscript_version": "draft-v1",
        "overall_assessment": "The claim is traceable and the cited primary source was inspected.",
        "major_issues": [],
        "minor_issues": [],
        "strengths": ["The exact source excerpt is registered."],
        "unavailable_evidence": [],
        "recommendation": "minor_revision",
        "reviewed_claim_ids": ["CLM-integration-001"],
        "literature_assessments": [{
            "claim_id": "CLM-integration-001",
            "evidence_id": "EVD-literature-smith2020",
            "reference_id": "REF-smith2020",
            "source_artifact_id": artifact_id,
            "source_artifact_sha256": artifact_hash,
            "assessment": "supports",
            "source_access": "full_text",
            "source_location": {"page": "4", "section": "Results"},
            "quoted_text": "The conductivity increased from 12 to 18 mS cm-1 under the stated condition.",
            "reasoning": "The excerpt reports the same measured change under the stated condition.",
            "limitations": ["This source supports the narrow conductivity statement only."]
        }],
        "reference_update_reviews": [{
            "reference_id": "REF-smith2020",
            "crossref_audit_sha256": audit_hash,
            "crossref_outcome": audit["results"][0]["outcome"] if audit else "no_audit_report",
            "update_status": audit["results"][0]["update_status"] if audit else "not_checked",
            "notice_dois": [item["doi"] for item in audit["results"][0]["update_notices"]] if audit else [],
            "publisher_notice_check": (
                "checked_no_relevant_notice"
                if audit and audit["results"][0]["update_status"] == "no_update_recorded"
                else "unavailable"
            ),
            "publisher_notice_url": (
                "https://example.org/publisher-update-check"
                if audit and audit["results"][0]["update_status"] == "no_update_recorded"
                else None
            ),
            "review_disposition": (
                "no_known_update"
                if audit and audit["results"][0]["update_status"] == "no_update_recorded"
                else "unresolved"
            ),
            "reasoning": "Crossref update data and the publisher notice page were assessed for this fixture.",
            "limitations": [] if audit and audit["results"][0]["update_status"] == "no_update_recorded" else ["No complete update notice assessment was available."]
        }]
    }


def _registered_literature_project(tmp_path: Path):
    root, request_id, content, sidecar, _, docx = _package(tmp_path)
    artifact_id = _attach_literature_evidence(root, content, sidecar, docx)
    result = register_manuscript_package(
        root, change_request_id=request_id,
        content_relative_path="draft.manuscript.json",
        provenance_relative_path="draft.provenance.json",
        docx_relative_path="draft.docx",
    )
    evidence = json.loads(
        (root / "data/registry/manuscript_records/evidence/EVD-literature-smith2020.json")
        .read_text(encoding="utf-8")
    )
    return root, request_id, artifact_id, evidence["source"]["sha256"], result


def test_worker_b_literature_assessment_is_bound_to_claim_reference_and_source_art(tmp_path: Path):
    from smaf.project.review_validation import audit_review_report

    root, request_id, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    audit, audit_hash = _save_crossref_update_audit(root, update_to=[])
    result = audit_review_report(root, _literature_review_report(artifact_id, source_hash, audit, audit_hash))
    assert result["validation_status"] == "STRUCTURALLY_VALID"
    assert result["literature_assessments_validated"] == 1
    assert result["validated_reference_ids"] == ["REF-smith2020"]
    assert result["validated_source_artifact_ids"] == [artifact_id]
    assert result["scientific_verdict"] == "not_assessed"


def test_worker_b_must_assess_every_reviewed_claim_literature_pair(tmp_path: Path):
    from smaf.project.review_validation import ReviewValidationError, audit_review_report

    root, _, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    report = _literature_review_report(artifact_id, source_hash)
    report["literature_assessments"] = []
    with pytest.raises(ReviewValidationError, match="cover every and only"):
        audit_review_report(root, report)


def test_worker_b_cannot_claim_full_text_support_from_abstract_only_access(tmp_path: Path):
    from smaf.project.review_validation import ReviewValidationError, audit_review_report

    root, _, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    report = _literature_review_report(artifact_id, source_hash)
    report["literature_assessments"][0]["source_access"] = "abstract_only"
    with pytest.raises(ReviewValidationError, match="review report violates"):
        audit_review_report(root, report)


def test_worker_b_quote_must_match_registered_literature_excerpt(tmp_path: Path):
    from smaf.project.review_validation import ReviewValidationError, audit_review_report

    root, _, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    report = _literature_review_report(artifact_id, source_hash)
    report["literature_assessments"][0]["quoted_text"] = "Different source text that is not the recorded excerpt."
    with pytest.raises(ReviewValidationError, match="review quote differs"):
        audit_review_report(root, report)


def test_worker_b_unavailable_source_is_reported_as_unverifiable(tmp_path: Path):
    from smaf.project.review_validation import audit_review_report

    root, _, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    report = _literature_review_report(artifact_id, source_hash)
    item = report["literature_assessments"][0]
    item.update({
        "assessment": "unverifiable",
        "source_access": "metadata_only",
        "source_location": {},
        "quoted_text": "",
        "limitations": ["The source copy is registered but its full text was unavailable to the reviewer."]
    })
    result = audit_review_report(root, report)
    assert result["validation_status"] == "VALID_WITH_UNVERIFIABLE_SOURCES_AND_UNRESOLVED_UPDATES"
    assert result["unverifiable_pairs"] == [{
        "claim_id": "CLM-integration-001", "evidence_id": "EVD-literature-smith2020"
    }]
    assert result["validation_status"] == "VALID_WITH_UNVERIFIABLE_SOURCES_AND_UNRESOLVED_UPDATES"



def test_worker_b_must_disclose_crossref_retraction_notice(tmp_path: Path):
    from smaf.project.review_validation import ReviewValidationError, audit_review_report

    root, _, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    notice = [{
        "DOI":"10.1177/17588359231172420","type":"retraction",
        "source":"retraction-watch","label":"Retraction"
    }]
    audit, audit_hash = _save_crossref_update_audit(root, update_to=notice)
    report = _literature_review_report(artifact_id, source_hash, audit, audit_hash)
    report["reference_update_reviews"][0].update({
        "publisher_notice_check":"checked_no_relevant_notice",
        "publisher_notice_url":"https://example.org/publisher-update-check",
        "review_disposition":"no_known_update"
    })
    with pytest.raises(ReviewValidationError, match="Crossref reports an update notice"):
        audit_review_report(root, report)


def test_worker_b_can_keep_retraction_impact_unresolved(tmp_path: Path):
    from smaf.project.review_validation import audit_review_report

    root, _, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    notice = [{
        "DOI":"10.1177/17588359231172420","type":"retraction",
        "source":"retraction-watch","label":"Retraction"
    }]
    audit, audit_hash = _save_crossref_update_audit(root, update_to=notice)
    report = _literature_review_report(artifact_id, source_hash, audit, audit_hash)
    item = report["reference_update_reviews"][0]
    item.update({
        "publisher_notice_check":"unavailable",
        "publisher_notice_url":None,
        "review_disposition":"unresolved",
        "reasoning":"The linked retraction notice exists but its effect could not be determined.",
        "limitations":["The linked notice could not be accessed."]
    })
    result = audit_review_report(root, report)
    assert result["validation_status"] == "VALID_WITH_UNRESOLVED_UPDATES"
    assert result["unresolved_reference_update_ids"] == ["REF-smith2020"]


def test_worker_b_must_match_crossref_update_notice_doi_list(tmp_path: Path):
    from smaf.project.review_validation import ReviewValidationError, audit_review_report

    root, _, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    notice = [{
        "DOI":"10.1177/17588359231172420","type":"retraction",
        "source":"retraction-watch","label":"Retraction"
    }]
    audit, audit_hash = _save_crossref_update_audit(root, update_to=notice)
    report = _literature_review_report(artifact_id, source_hash, audit, audit_hash)
    report["reference_update_reviews"][0].update({
        "notice_dois":[],
        "publisher_notice_check":"unavailable",
        "review_disposition":"unresolved",
        "limitations":["The linked notice was not independently assessed."]
    })
    with pytest.raises(ReviewValidationError, match="notice_dois"):
        audit_review_report(root, report)



def test_worker_b_review_is_registered_as_immutable_record_and_reviewed_by_edges(tmp_path: Path):
    from smaf.project.review_validation import register_review_report

    root, request_id, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    audit, audit_hash = _save_crossref_update_audit(root, update_to=[])
    report = _literature_review_report(artifact_id, source_hash, audit, audit_hash)
    report_path = root / "data" / "reviews" / "worker_b_review.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    result = register_review_report(root, report_path, change_request_id=request_id)
    review_id = "REV-literature-source-001"
    review_path = root / "data/registry/manuscript_records/reviews" / f"{review_id}.json"
    review = json.loads(review_path.read_text(encoding="utf-8"))
    assert result["review_record"]["record_id"] == review_id
    assert review["reviewed_claim_ids"] == ["CLM-integration-001"]
    assert review["reviewed_evidence_ids"] == ["EVD-integration-001", "EVD-literature-smith2020"]
    assert review["reference_ids"] == ["REF-smith2020"]
    assert review["source_artifact_ids"] == [artifact_id]
    assert review["validation_status"] == "STRUCTURALLY_VALID"
    assert review["scientific_verdict"] == "not_assessed"

    edges = DependencyGraph(root).list_edges()
    expected_parents = {
        "CLM-integration-001", "EVD-integration-001",
        "EVD-literature-smith2020", "REF-smith2020", artifact_id,
    }
    actual_parents = {
        edge["upstream_id"] for edge in edges
        if edge["downstream_id"] == review_id and edge["edge_type"] == "reviewed_by"
    }
    assert actual_parents == expected_parents
    assert review["review_report_file"]["sha256"] == hashlib.sha256(report_path.read_bytes()).hexdigest()
    assert result["persistent_record_checks"]["review_record_ids_verified"] == [review_id]


def test_registered_review_record_detects_review_json_tampering(tmp_path: Path):
    from smaf.project.review_validation import register_review_report
    from smaf.project.records import ManuscriptRecordError, verify_registered_manuscript_records

    root, request_id, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    audit, audit_hash = _save_crossref_update_audit(root, update_to=[])
    report = _literature_review_report(artifact_id, source_hash, audit, audit_hash)
    report_path = root / "data" / "reviews" / "worker_b_review.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report), encoding="utf-8")
    register_review_report(root, report_path, change_request_id=request_id)

    report_path.write_text(report_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    graph = DependencyGraph(root)
    with pytest.raises(ManuscriptRecordError, match="bytes no longer match"):
        verify_registered_manuscript_records(
            root,
            node_records={node["node_id"]: node for node in graph.list_nodes()},
            relevant_node_ids={"REV-literature-source-001"},
            active_edges=graph.list_edges(),
        )


def test_registered_review_record_requires_every_reviewed_by_parent(tmp_path: Path):
    from smaf.project.review_validation import register_review_report
    from smaf.project.records import ManuscriptRecordError, verify_registered_manuscript_records

    root, request_id, artifact_id, source_hash, _ = _registered_literature_project(tmp_path)
    audit, audit_hash = _save_crossref_update_audit(root, update_to=[])
    report = _literature_review_report(artifact_id, source_hash, audit, audit_hash)
    report_path = root / "data" / "reviews" / "worker_b_review.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report), encoding="utf-8")
    register_review_report(root, report_path, change_request_id=request_id)

    graph = DependencyGraph(root)
    edge = next(
        item for item in graph.list_edges()
        if item["upstream_id"] == "REF-smith2020"
        and item["downstream_id"] == "REV-literature-source-001"
        and item["edge_type"] == "reviewed_by"
    )
    graph.retire_edge(edge["edge_id"], reason="Regression test removes the reviewed Reference edge.")
    with pytest.raises(ManuscriptRecordError, match="every and only incoming reviewed_by"):
        verify_registered_manuscript_records(
            root,
            node_records={node["node_id"]: node for node in graph.list_nodes()},
            relevant_node_ids={"REV-literature-source-001"},
            active_edges=graph.list_edges(),
        )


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
