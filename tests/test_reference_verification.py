from __future__ import annotations

import json
from pathlib import Path

import jsonschema

from smaf.project.reference_verification import CrossrefMetadataVerifier


def _record(**overrides):
    record = {
        "reference_id": "REF-smith2020",
        "citation_key": "Smith2020",
        "doi": "10.1000/example",
        "title": "A test paper on zinc",
        "authors": ["Smith J", "Doe A"],
        "year": "2020",
        "container_title": "Journal of Tests",
        "volume": "12",
        "issue": "3",
        "pages": "101-110",
    }
    record.update(overrides)
    return record


def _payload():
    return {"message": {
        "DOI": "10.1000/example",
        "title": ["A test paper on zinc"],
        "author": [{"family": "Smith"}, {"family": "Doe"}],
        "published-print": {"date-parts": [[2020, 5, 1]]},
        "container-title": ["Journal of Tests"],
        "volume": "12", "issue": "3", "page": "101-110",
        "type": "journal-article",
        "update-to": [],
    }}


def test_crossref_metadata_consistent_and_report_schema(tmp_path: Path):
    calls = []
    def fetcher(doi, *, mailto, timeout):
        calls.append((doi, mailto, timeout))
        return 200, _payload(), None
    verifier = CrossrefMetadataVerifier(
        tmp_path, mailto="research@example.org", fetcher=fetcher, request_interval_seconds=0
    )
    report = verifier.verify_records([_record()])
    result = report["results"][0]
    assert result["outcome"] == "metadata_consistent"
    assert result["lookup_source"] == "network"
    assert all(item["result"] in {"matched", "not_supplied"} for item in result["field_checks"])
    assert calls == [("10.1000/example", "research@example.org", 20)]
    schema_path = Path(__file__).resolve().parents[1] / "schemas" / "reference_verification_report.schema.json"
    jsonschema.validate(report, json.loads(schema_path.read_text(encoding="utf-8")))


def test_crossref_response_is_cached_and_reused(tmp_path: Path):
    calls = []
    def fetcher(doi, *, mailto, timeout):
        calls.append(doi)
        return 200, _payload(), None
    verifier = CrossrefMetadataVerifier(tmp_path, fetcher=fetcher, request_interval_seconds=0)
    first = verifier.verify_one(_record())
    second = verifier.verify_one(_record(title="A different title"))
    assert first["lookup_source"] == "network"
    assert second["lookup_source"] == "cache"
    assert second["outcome"] == "metadata_mismatch"
    assert calls == ["10.1000/example"]


def test_crossref_mismatch_is_reported_without_changing_reference(tmp_path: Path):
    verifier = CrossrefMetadataVerifier(
        tmp_path, fetcher=lambda doi, **kwargs: (200, _payload(), None),
        request_interval_seconds=0,
    )
    record = _record(title="Different paper")
    result = verifier.verify_one(record)
    assert result["outcome"] == "metadata_mismatch"
    assert record["title"] == "Different paper"
    assert any(item["field"] == "title" and item["result"] == "mismatch" for item in result["field_checks"])


def test_crossref_404_is_not_reported_as_invalid_doi(tmp_path: Path):
    verifier = CrossrefMetadataVerifier(
        tmp_path, fetcher=lambda doi, **kwargs: (404, {}, "not found"),
        request_interval_seconds=0,
    )
    result = verifier.verify_one(_record())
    assert result["outcome"] == "doi_not_found_in_crossref"
    assert "does not establish" in result["message"]


def test_reference_without_doi_does_not_call_crossref(tmp_path: Path):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("A reference without DOI must not trigger a request.")
    verifier = CrossrefMetadataVerifier(tmp_path, fetcher=fail_if_called, request_interval_seconds=0)
    result = verifier.verify_one(_record(doi=None))
    assert result["outcome"] == "not_checked_no_doi"
    assert result["lookup_source"] == "not_attempted"


def test_crossref_retraction_notice_is_flagged_and_linked(tmp_path: Path):
    payload = _payload()
    payload["message"]["update-to"] = [
        {
            "DOI": "10.1177/17588359231172420",
            "type": "retraction",
            "source": "retraction-watch",
            "label": "Retraction",
            "updated": {"date-time": "2023-04-22T00:00:00Z"},
            "record-id": 44124,
        },
        {
            "DOI": "10.1177/17588359231172420",
            "type": "retraction",
            "source": "publisher",
            "label": "Retraction",
        },
    ]
    verifier = CrossrefMetadataVerifier(
        tmp_path, fetcher=lambda doi, **kwargs: (200, payload, None),
        request_interval_seconds=0,
    )
    record = _record(verification_status="unverified")
    result = verifier.verify_one(record)
    assert result["update_status"] == "retraction_notice_found"
    assert len(result["update_notices"]) == 2
    assert {item["source"] for item in result["update_notices"]} == {"publisher", "retraction-watch"}
    assert "IMPORTANT" in result["message"]
    assert record["verification_status"] == "unverified"


def test_crossref_correction_notice_is_separate_from_metadata_match(tmp_path: Path):
    payload = _payload()
    payload["message"]["update-to"] = [
        {"DOI": "10.1000/correction", "type": "correction", "source": "publisher", "label": "Correction"}
    ]
    verifier = CrossrefMetadataVerifier(
        tmp_path, fetcher=lambda doi, **kwargs: (200, payload, None),
        request_interval_seconds=0,
    )
    result = verifier.verify_one(_record())
    assert result["outcome"] == "metadata_consistent"
    assert result["update_status"] == "correction_notice_found"
    assert result["update_notices"][0]["doi"] == "10.1000/correction"


def test_no_update_recorded_is_not_a_clearance_verdict(tmp_path: Path):
    verifier = CrossrefMetadataVerifier(
        tmp_path, fetcher=lambda doi, **kwargs: (200, _payload(), None),
        request_interval_seconds=0,
    )
    result = verifier.verify_one(_record())
    assert result["update_status"] == "no_update_recorded"
    assert "not proof" in result["message"]
