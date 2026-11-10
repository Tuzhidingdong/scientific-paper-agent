from __future__ import annotations

from typing import Any

import pytest

from smaf.literature.providers import (
    CrossrefClient,
    LiteratureAPIError,
    OpenAlexClient,
    ReferenceVerifier,
    TavilyClient,
)


def _crossref_message(**overrides: Any) -> dict[str, Any]:
    message: dict[str, Any] = {
        "DOI": "10.1000/example.1",
        "title": ["A carefully measured scientific result"],
        "author": [
            {"given": "Ada", "family": "Lovelace"},
            {"given": "Alan", "family": "Turing"},
        ],
        "container-title": ["Journal of Reproducible Examples"],
        "published-print": {"date-parts": [[2024, 3, 1]]},
        "volume": "12",
        "issue": "2",
        "page": "10-19",
        "publisher": "Example Publisher",
        "type": "journal-article",
        "URL": "https://doi.org/10.1000/example.1",
        "is-referenced-by-count": 17,
        "update-to": [],
    }
    message.update(overrides)
    return message


def test_tavily_search_sends_discovery_only_request() -> None:
    captured: dict[str, Any] = {}

    def requester(url: str, method: str, headers: dict[str, str] | None,
                  payload: dict[str, Any] | None, timeout: int) -> dict[str, Any]:
        captured.update(url=url, method=method, headers=headers, payload=payload, timeout=timeout)
        return {"results": [{
            "title": "Primary research article",
            "url": "https://publisher.example/article",
            "content": "A short search snippet.",
            "published_date": "2024-01-01",
            "score": 0.91,
        }]}

    results = TavilyClient("test-key", requester=requester).search(
        "zinc electrolyte additive interface", include_domains=["publisher.example"]
    )

    assert results[0]["title"] == "Primary research article"
    assert results[0]["provider"] == "Tavily"
    assert captured["url"] == "https://api.tavily.com/search"
    assert captured["method"] == "POST"
    assert captured["headers"]["Authorization"] == "Bearer test-key"
    assert captured["payload"]["include_domains"] == ["publisher.example"]
    assert captured["payload"]["include_answer"] is False
    assert captured["payload"]["include_raw_content"] is False


def test_tavily_requires_api_key_and_valid_search_limit() -> None:
    with pytest.raises(LiteratureAPIError, match="TAVILY_API_KEY"):
        TavilyClient(api_key="").search("electrolyte interface")

    client = TavilyClient("test-key", requester=lambda *_: {"results": []})
    with pytest.raises(ValueError, match="between 1 and 20"):
        client.search("query", max_results=21)


def test_tavily_extract_preserves_partial_failures() -> None:
    def requester(url: str, method: str, headers: dict[str, str] | None,
                  payload: dict[str, Any] | None, timeout: int) -> dict[str, Any]:
        assert url == "https://api.tavily.com/extract"
        assert payload is not None and payload["format"] == "markdown"
        return {
            "results": [{"url": "https://publisher.example/a", "raw_content": "Full page text"}],
            "failed_results": [{"url": "https://publisher.example/b", "error": "blocked"}],
            "request_id": "req-1",
        }

    result = TavilyClient("test-key", requester=requester).extract([
        "https://publisher.example/a", "https://publisher.example/b"
    ])
    assert len(result["results"]) == 1
    assert len(result["failed_results"]) == 1
    assert result["request_id"] == "req-1"


def test_crossref_doi_verification_accepts_matching_metadata() -> None:
    def requester(url: str, method: str, headers: dict[str, str] | None,
                  payload: dict[str, Any] | None, timeout: int) -> dict[str, Any]:
        assert "works/10.1000%2Fexample.1" in url
        return {"message": _crossref_message()}

    verifier = ReferenceVerifier(crossref=CrossrefClient(requester=requester))
    report = verifier.verify({
        "doi": "https://doi.org/10.1000/example.1",
        "title": "A carefully measured scientific result",
        "authors": ["Ada Lovelace"],
        "journal": "Journal of Reproducible Examples",
        "year": 2024,
    })
    assert report.verification_status == "METADATA_VERIFIED"
    assert report.metadata_source == "Crossref"
    assert report.matched_metadata is not None
    assert report.matched_metadata["volume"] == "12"
    assert report.publication_update_signal == "NO_UPDATE_SIGNAL_IN_CROSSREF_RECORD"


def test_crossref_mismatch_is_not_silently_accepted() -> None:
    client = CrossrefClient(
        requester=lambda *_: {"message": _crossref_message()}
    )
    report = ReferenceVerifier(crossref=client).verify({
        "doi": "10.1000/example.1",
        "title": "A different article title",
        "year": 2020,
        "journal": "Another Journal",
        "authors": ["Grace Hopper"],
    })
    assert report.verification_status == "METADATA_MISMATCH"
    assert len(report.discrepancies) == 4


def test_crossref_404_is_not_reported_as_proof_of_fake_doi() -> None:
    def missing(*_: Any) -> dict[str, Any]:
        raise LiteratureAPIError("HTTP", "not found", status_code=404)

    crossref = CrossrefClient(requester=missing)
    openalex = OpenAlexClient(requester=lambda *_: {
        "id": "https://openalex.org/W123",
        "doi": "https://doi.org/10.1000/example.1",
        "title": "A carefully measured scientific result",
        "publication_year": 2024,
        "authorships": [{"author": {"display_name": "Ada Lovelace"}}],
        "primary_location": {"landing_page_url": "https://publisher.example/article", "source": {"display_name": "Journal of Reproducible Examples"}},
        "open_access": {"is_oa": True, "oa_status": "green", "oa_url": "https://repository.example/article.pdf", "any_repository_has_fulltext": True},
        "locations": [{"landing_page_url": "https://repository.example/article", "pdf_url": "https://repository.example/article.pdf", "is_oa": True, "source": {"display_name": "Institutional Repository"}}],
    })
    report = ReferenceVerifier(crossref=crossref, openalex=openalex).verify({
        "doi": "10.1000/example.1",
        "title": "A carefully measured scientific result",
    })
    assert report.verification_status == "FOUND_OPENALEX_ONLY"
    assert any("registration agency" in item for item in report.limitations)


def test_no_registry_match_remains_unverified_not_declared_fake() -> None:
    def missing(*_: Any) -> dict[str, Any]:
        raise LiteratureAPIError("HTTP", "not found", status_code=404)

    report = ReferenceVerifier(
        crossref=CrossrefClient(requester=missing),
        openalex=OpenAlexClient(requester=missing),
    ).verify({"doi": "10.1000/not-in-registry"})
    assert report.verification_status == "UNVERIFIED_NOT_FOUND"
    assert "does not prove the DOI is invalid" in report.limitations[0]


def test_title_only_search_is_candidate_discovery_not_verification() -> None:
    crossref = CrossrefClient(requester=lambda *_: {
        "message": {"items": [_crossref_message()]}
    })
    report = ReferenceVerifier(crossref=crossref).verify({
        "title": "A carefully measured scientific result"
    })
    assert report.verification_status == "CANDIDATES_FOUND_REQUIRES_EXACT_MATCH"
    assert "does not establish an exact identity match" in report.limitations[0]


def test_retraction_signal_is_reported_separately() -> None:
    message = _crossref_message(update_to=[{
        "DOI": "10.1000/retraction.1",
        "type": "retraction",
        "update-type": "retraction",
    }])
    report = ReferenceVerifier(crossref=CrossrefClient(
        requester=lambda *_: {"message": message}
    )).verify({"doi": "10.1000/example.1"})
    assert report.publication_update_signal == "RETRACTION_RECORDED"
    assert report.verification_status == "METADATA_VERIFIED"



def test_metadata_audit_checks_volume_issue_and_pages() -> None:
    client = CrossrefClient(requester=lambda *_: {"message": _crossref_message()})
    report = ReferenceVerifier(crossref=client).verify({
        "doi": "10.1000/example.1",
        "title": "A carefully measured scientific result",
        "authors": ["Ada Lovelace"],
        "journal": "Journal of Reproducible Examples",
        "year": 2024,
        "volume": "99",
        "issue": "2",
        "page": "20-29",
    })
    assert report.verification_status == "METADATA_MISMATCH"
    assert any(item.startswith("volume mismatch") for item in report.discrepancies)
    assert any(item.startswith("page mismatch") for item in report.discrepancies)


def test_author_order_is_checked_only_when_supplied_list_is_complete() -> None:
    client = CrossrefClient(requester=lambda *_: {"message": _crossref_message()})
    verifier = ReferenceVerifier(crossref=client)
    partial = verifier.verify({
        "doi": "10.1000/example.1",
        "authors": ["Ada Lovelace"],
    })
    complete = verifier.verify({
        "doi": "10.1000/example.1",
        "authors": ["Alan Turing", "Ada Lovelace"],
        "authors_complete": True,
    })
    assert partial.verification_status == "METADATA_VERIFIED"
    assert complete.verification_status == "METADATA_MISMATCH"
    assert any("author order/list mismatch" in item for item in complete.discrepancies)



def test_openalex_metadata_exposes_oa_landing_page_and_pdf_candidates() -> None:
    result = OpenAlexClient(requester=lambda *_: {
        "id": "https://openalex.org/W123",
        "doi": "https://doi.org/10.1000/example.1",
        "title": "A carefully measured scientific result",
        "publication_year": 2024,
        "authorships": [{"author": {"display_name": "Ada Lovelace"}}],
        "primary_location": {
            "landing_page_url": "https://publisher.example/article",
            "pdf_url": None,
            "source": {"display_name": "Journal of Reproducible Examples"},
        },
        "open_access": {
            "is_oa": True,
            "oa_status": "green",
            "oa_url": "https://repository.example/article.pdf",
            "any_repository_has_fulltext": True,
        },
        "locations": [{
            "landing_page_url": "https://repository.example/article",
            "pdf_url": "https://repository.example/article.pdf",
            "is_oa": True,
            "source": {"display_name": "Institutional Repository"},
        }],
    }).get_by_doi("10.1000/example.1")
    assert result is not None
    assert result["url"] == "https://publisher.example/article"
    assert result["open_access"]["oa_url"] == "https://repository.example/article.pdf"
    assert result["locations"][0]["source"] == "Institutional Repository"


def test_literature_reference_and_claim_link_records_match_schemas(tmp_path: Path) -> None:
    import json
    from pathlib import Path
    import jsonschema
    from smaf.literature import LiteratureRegistry

    project = tmp_path / "paper"
    project.mkdir()
    registry = LiteratureRegistry(project)
    audit = registry.record_reference_audit(verification={
        "verification_status": "METADATA_VERIFIED",
        "supplied_reference": {"doi": "10.1000/example.1"},
        "matched_metadata": {"doi": "10.1000/example.1", "url": "https://doi.org/10.1000/example.1"},
        "metadata_source": "Crossref",
        "publication_update_signal": "NO_UPDATE_SIGNAL_IN_CROSSREF_RECORD",
        "limitations": ["Metadata does not verify claim support."],
        "discrepancies": [],
    })
    reference_record = json.loads((project / audit["record_path"]).read_text(encoding="utf-8"))
    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    jsonschema.validate(reference_record, json.loads((schema_root / "literature_reference.schema.json").read_text(encoding="utf-8")))
    link = registry.record_claim_reference_link(
        claim_id="CLM-001",
        reference_id=audit["reference_id"],
        support_type="direct",
        verification_status="CLAIM_VERIFIED",
        assessment="Inspected source passage supports the bounded claim.",
        source_locator={"section": "Results"},
        reviewed_by="worker_a",
        request_id="CR-20261109T120000000000Z-a1b2c3d4",
    )
    link_record = json.loads((project / link["record_path"]).read_text(encoding="utf-8"))
    jsonschema.validate(link_record, json.loads((schema_root / "claim_reference_link.schema.json").read_text(encoding="utf-8")))



def test_supplied_bibliography_fields_missing_from_registry_are_partially_verified() -> None:
    client = CrossrefClient(requester=lambda *_: {
        "message": _crossref_message(issue=None, volume=None, page=None)
    })
    report = ReferenceVerifier(crossref=client).verify({
        "doi": "10.1000/example.1",
        "title": "A carefully measured scientific result",
        "year": 2024,
        "journal": "Journal of Reproducible Examples",
        "volume": "12",
        "issue": "2",
        "page": "10-19",
    })
    assert report.verification_status == "PARTIALLY_VERIFIED"
    assert set(report.unverified_fields) == {"volume", "issue", "page"}


def test_metadata_verified_does_not_mean_claim_verified() -> None:
    client = CrossrefClient(requester=lambda *_: {"message": _crossref_message()})
    report = ReferenceVerifier(crossref=client).verify({
        "doi": "10.1000/example.1",
        "title": "A carefully measured scientific result",
        "year": 2024,
    }).to_dict()
    assert report["verification_status"] == "METADATA_VERIFIED"
    assert "claim support" in report["limitations"][0].lower()


def test_claim_reference_link_api_records_inspected_support(tmp_path: Path) -> None:
    import json
    from smaf.literature import LiteratureRegistry

    project = tmp_path / "paper"
    project.mkdir()
    registry = LiteratureRegistry(project)
    reference = registry.record_reference_audit(verification={
        "verification_status": "METADATA_VERIFIED",
        "supplied_reference": {"doi": "10.1000/example.1"},
        "matched_metadata": {"doi": "10.1000/example.1", "url": "https://doi.org/10.1000/example.1"},
        "metadata_source": "Crossref",
        "limitations": ["Metadata does not verify claim support."],
    })
    link = registry.record_claim_reference_link(
        claim_id="CLM-001",
        reference_id=reference["reference_id"],
        support_type="direct",
        verification_status="CLAIM_VERIFIED",
        assessment="The inspected Results paragraph directly supports this statement.",
        source_locator={"section": "Results", "page": 4},
        reviewed_by="worker_a",
        request_id="CR-001",
    )
    link_json = json.loads((project / link["record_path"]).read_text(encoding="utf-8"))
    assert link_json["claim_id"] == "CLM-001"
    assert link_json["reference_id"] == reference["reference_id"]
    assert link_json["source_locator"]["page"] == 4

def test_claim_reference_link_rejects_missing_or_malformed_reference_id(tmp_path: Path) -> None:
    from smaf.literature import LiteratureRegistry

    project = tmp_path / "paper"
    project.mkdir()
    registry = LiteratureRegistry(project)
    base = {
        "claim_id": "CLM-001",
        "support_type": "direct",
        "verification_status": "CLAIM_VERIFIED",
        "assessment": "The inspected passage directly supports the bounded claim.",
    }
    with pytest.raises(ValueError, match="reference audit does not exist"):
        registry.record_claim_reference_link(
            **base, reference_id="LREF-20261110T120000000000Z-a1b2c3d4"
        )
    with pytest.raises(ValueError, match="valid LREF"):
        registry.record_claim_reference_link(
            **base, reference_id="LREF-../../outside"
        )

def test_claim_reference_link_omits_unset_optional_fields(tmp_path: Path) -> None:
    import json
    from smaf.literature import LiteratureRegistry

    project = tmp_path / "paper"
    project.mkdir()
    registry = LiteratureRegistry(project)
    reference = registry.record_reference_audit(verification={
        "verification_status": "METADATA_VERIFIED",
        "supplied_reference": {"doi": "10.1000/example.1"},
        "matched_metadata": {"doi": "10.1000/example.1"},
        "metadata_source": "Crossref",
    })
    link = registry.record_claim_reference_link(
        claim_id="CLM-002",
        reference_id=reference["reference_id"],
        support_type="not_assessed",
        verification_status="NOT_CHECKED",
        assessment="The source has not yet been inspected.",
    )
    record = json.loads((project / link["record_path"]).read_text(encoding="utf-8"))
    assert "change_request_id" not in record
    assert "reviewed_by" not in record
