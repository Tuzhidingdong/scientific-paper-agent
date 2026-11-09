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
        "primary_location": {"source": {"display_name": "Journal of Reproducible Examples"}},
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
