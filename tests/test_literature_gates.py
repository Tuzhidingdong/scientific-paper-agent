import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

from smaf.literature.canonical import fetch_canonical_record, render_bibliography
from smaf.literature.clients import LiteratureClient, LiteratureHTTPError
from smaf.literature.cli import _safe_print, select_main, verify_main
from smaf.literature.selector import select_references
from smaf.literature.verifier import verify_bibliography, verify_reference


DOI = "10.1234/example"
TITLE = "A Precise Example of Reference Integrity"
AUTHORS = [
    {"given": "Ada", "family": "Lovelace"},
    {"given": "Alan", "family": "Turing"},
]
CROSSREF = {
    "DOI": DOI,
    "type": "journal-article",
    "title": [TITLE],
    "author": AUTHORS,
    "container-title": ["Journal of Example Research"],
    "short-container-title": ["J. Example Res."],
    "published-print": {"date-parts": [[2024, 5, 1]]},
    "volume": "12",
    "issue": "3",
    "page": "101-110",
    "relation": {},
}
SOURCE = {
    "id": "https://openalex.org/S123",
    "display_name": "Journal of Example Research",
    "type": "journal",
    "issn": ["1234-5678"],
    "is_core": True,
    "is_suspected_hijacked": False,
    "summary_stats": {"2yr_mean_citedness": 4.5, "h_index": 75},
}
OPENALEX = {
    "id": "https://openalex.org/W123",
    "doi": "https://doi.org/" + DOI,
    "type": "article",
    "is_retracted": False,
    "publication_year": 2024,
    "cited_by_count": 250,
    "authorships": [
        {"author": {"display_name": "Ada Lovelace"}},
        {"author": {"display_name": "Alan Turing"}},
    ],
    "primary_location": {"source": SOURCE},
}


class MockTransport:
    def __init__(self):
        self.works = {DOI: dict(CROSSREF)}
        self.openalex = {DOI: dict(OPENALEX)}
        self.search_items = []
        self.sources = {"S123": dict(SOURCE)}
        self.calls = []

    def __call__(self, url, headers=None, timeout=10):
        self.calls.append((url, timeout))
        parsed = urlparse(url)
        path = parsed.path
        if parsed.netloc == "api.crossref.org" and path.startswith("/works/"):
            doi = path.removeprefix("/works/")
            if doi not in self.works:
                raise LiteratureHTTPError(404, url, "not found")
            return {"message": self.works[doi]}
        if parsed.netloc == "api.crossref.org" and path == "/works":
            return {"message": {"items": self.search_items}}
        if parsed.netloc == "doi.org":
            doi = path.lstrip("/")
            if doi not in self.works:
                raise LiteratureHTTPError(404, url, "not found")
            item = self.works[doi]
            return {
                "DOI": doi,
                "title": item.get("title"),
                "author": item.get("author"),
                "container-title": item.get("container-title"),
                "issued": item.get("published-print"),
                "volume": item.get("volume"),
                "issue": item.get("issue"),
                "page": item.get("page"),
            }
        if parsed.netloc == "api.openalex.org":
            if path == "/sources":
                query = parse_qs(parsed.query)
                requested = query.get("filter", [""])[0].removeprefix("openalex:").split("|")
                return {
                    "results": [
                        self.sources[source_id]
                        for source_id in requested
                        if source_id in self.sources
                    ]
                }
            if path.startswith("/works/"):
                doi = path.removeprefix("/works/")
                return self.openalex.get(doi, {})
            if path == "/works":
                query = parse_qs(parsed.query)
                if query.get("filter"):
                    filter_value = query["filter"][0]
                    doi = filter_value.removeprefix("doi:")
                    return {"results": [self.openalex[doi]] if doi in self.openalex else []}
                return {"results": self.search_items}
            if path.startswith("/sources/"):
                return dict(SOURCE)
        raise AssertionError("Unexpected mock request: " + url)


class LiteratureGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.transport = MockTransport()
        self.client = LiteratureClient(
            cache_dir=self.temp.name,
            transport=self.transport,
            retries=0,
            backoff=0,
            min_interval=0,
        )

    def tearDown(self):
        self.temp.cleanup()

    def valid_entry(self):
        return {
            "doi": DOI,
            "title": TITLE,
            "authors": [{"family": "Lovelace"}, {"family": "Turing"}],
            "journal": "Journal of Example Research",
            "year": 2024,
            "volume": "12",
            "issue": "3",
            "pages": "101-110",
        }

    def test_canonical_record_and_single_source_rendering(self):
        record = fetch_canonical_record(DOI, client=self.client)
        self.assertEqual(record["title"], TITLE)
        self.assertEqual(record["authors"][0]["family"], "Lovelace")
        self.assertEqual(record["source_sha256"].__len__(), 64)
        self.assertIn(TITLE, render_bibliography([record], style="nature"))
        self.assertIn("@article", render_bibliography([record], style="bibtex"))
        self.assertIn("J. Example Res.", render_bibliography([record], style="acs"))

    def test_exact_reference_passes(self):
        report = verify_reference(self.valid_entry(), client=self.client)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["error_codes"], [])

    def test_one_character_title_typo_fails_with_character_diff(self):
        entry = self.valid_entry()
        entry["title"] = TITLE.replace("Precise", "Precisee")
        report = verify_reference(entry, client=self.client)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("TITLE_MISMATCH", report["error_codes"])
        self.assertTrue(report["diff"]["title"]["character_changes"])

    def test_author_order_mismatch_fails(self):
        entry = self.valid_entry()
        entry["authors"] = [{"family": "Turing"}, {"family": "Lovelace"}]
        report = verify_reference(entry, client=self.client)
        self.assertIn("AUTHOR_MISMATCH", report["error_codes"])

    def test_year_volume_and_pages_mismatch_fail(self):
        entry = self.valid_entry()
        entry.update({"year": 2023, "volume": "13", "pages": "111-120"})
        report = verify_reference(entry, client=self.client)
        self.assertIn("METADATA_MISMATCH", report["error_codes"])
        fields = {item["field"] for item in report["diff"]["metadata"]}
        self.assertEqual(fields, {"year", "volume", "pages_or_article_number"})

    def test_retracted_work_fails(self):
        self.transport.openalex[DOI] = dict(OPENALEX, is_retracted=True)
        report = verify_reference(self.valid_entry(), client=self.client)
        self.assertIn("RETRACTED", report["error_codes"])

    def test_crossref_retraction_relation_fails(self):
        self.transport.works[DOI] = dict(
            CROSSREF,
            **{"update-to": [{"type": "retraction", "DOI": "10.5678/retraction"}]},
        )
        report = verify_reference(self.valid_entry(), client=self.client)
        self.assertIn("RETRACTED", report["error_codes"])

    def test_preprint_labelled_as_journal_fails(self):
        preprint_doi = "10.1234/preprint"
        self.transport.works[preprint_doi] = dict(
            CROSSREF, DOI=preprint_doi, type="posted-content", **{"container-title": []}
        )
        self.transport.openalex[preprint_doi] = dict(
            OPENALEX, doi="https://doi.org/" + preprint_doi, type="preprint"
        )
        entry = self.valid_entry()
        entry["doi"] = preprint_doi
        report = verify_reference(entry, client=self.client)
        self.assertIn("PREPRINT_MISMATCH", report["error_codes"])

    def test_invalid_doi_fails(self):
        entry = self.valid_entry()
        entry["doi"] = "10.1234/not-real"
        report = verify_reference(entry, client=self.client)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("MISSING_OR_INVALID_DOI", report["error_codes"])

    def test_missing_doi_returns_suggestion_without_passing(self):
        self.transport.search_items = [{"DOI": DOI}]
        entry = self.valid_entry()
        entry.pop("doi")
        report = verify_reference(entry, client=self.client)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["suggested_doi"], DOI)

    def test_selector_orders_classics_and_recent_and_filters_bad_sources(self):
        classic = dict(
            OPENALEX,
            id="https://openalex.org/W1",
            doi="https://doi.org/10.1111/classic",
            publication_year=2000,
            cited_by_count=1200,
        )
        recent = dict(
            OPENALEX,
            id="https://openalex.org/W2",
            doi="https://doi.org/10.1111/recent",
            publication_year=2024,
            cited_by_count=300,
        )
        hijacked = dict(
            OPENALEX,
            id="https://openalex.org/W3",
            doi="https://doi.org/10.1111/hijacked",
            primary_location={"source": dict(SOURCE, is_suspected_hijacked=True)},
        )
        retracted = dict(
            OPENALEX,
            id="https://openalex.org/W4",
            doi="https://doi.org/10.1111/retracted",
            is_retracted=True,
        )
        no_doi = dict(OPENALEX, id="https://openalex.org/W5", doi=None)
        preprint = dict(
            OPENALEX,
            id="https://openalex.org/W6",
            doi="https://doi.org/10.1111/preprint",
            type="preprint",
        )
        repository = dict(
            OPENALEX,
            id="https://openalex.org/W7",
            doi="https://doi.org/10.1111/repository",
            primary_location={"source": dict(SOURCE, type="repository")},
        )
        self.transport.search_items = [classic, recent, hijacked, retracted, no_doi, preprint, repository]
        result = select_references("general topic", top_k=10, client=self.client)
        self.assertEqual({row["doi"] for row in result}, {"10.1111/classic", "10.1111/recent"})
        by_doi = {row["doi"]: row for row in result}
        self.assertEqual(by_doi["10.1111/classic"]["category"], "classic_foundational")
        self.assertEqual(by_doi["10.1111/recent"]["category"], "high_impact_recent")

    def test_selector_hydrates_compact_source_metadata(self):
        compact = dict(
            OPENALEX,
            primary_location={"source": {"id": SOURCE["id"], "display_name": SOURCE["display_name"]}},
        )
        self.transport.search_items = [compact]
        result = select_references("general topic", top_k=5, client=self.client)
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["is_core"])
        self.assertEqual(result[0]["journal_2yr_mean_citedness"], 4.5)

    def test_bibliography_verifier_supports_csl_json(self):
        payload = [{
            "DOI": DOI,
            "title": TITLE,
            "author": AUTHORS,
            "container-title": ["Journal of Example Research"],
            "issued": {"date-parts": [[2024]]},
            "volume": "12",
            "issue": "3",
            "page": "101-110",
        }]
        report = verify_bibliography(json.dumps(payload), fmt="csl-json", client=self.client)
        self.assertEqual(report["summary"]["failed"], 0)

    def test_empty_and_unparseable_bibliographies_fail_closed(self):
        cases = [
            ("", "markdown"),
            ("  \n\n", "markdown"),
            ("[]", "csl-json"),
            ("@article{broken", "bibtex"),
        ]
        for source, fmt in cases:
            with self.subTest(fmt=fmt, source=source):
                report = verify_bibliography(source, fmt=fmt, client=self.client)
                self.assertEqual(report["status"], "FAIL")
                self.assertEqual(report["error_codes"], ["EMPTY_BIBLIOGRAPHY"])
                self.assertEqual(report["summary"]["total"], 0)
                self.assertEqual(report["summary"]["failed"], 1)

    def test_cli_exit_codes_pass_zero_fail_one(self):
        payload = [{
            "DOI": DOI,
            "title": TITLE,
            "author": AUTHORS,
            "container-title": ["Journal of Example Research"],
            "issued": {"date-parts": [[2024]]},
            "volume": "12",
            "issue": "3",
            "page": "101-110",
        }]
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.json"
            bad = Path(tmp) / "bad.json"
            empty = Path(tmp) / "empty.json"
            good.write_text(json.dumps(payload), encoding="utf-8")
            payload[0]["title"] = "Typo"
            bad.write_text(json.dumps(payload), encoding="utf-8")
            empty.write_text("[]", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(verify_main([str(good)], client=self.client), 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(verify_main([str(bad)], client=self.client), 1)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(verify_main([str(empty)], client=self.client), 1)


    def test_bibliography_verifier_supports_markdown_and_bibtex(self):
        record = fetch_canonical_record(DOI, client=self.client)
        markdown = "## References\n" + render_bibliography([record], style="nature")
        self.assertIn("12(3)", markdown)
        markdown_report = verify_bibliography(markdown, fmt="markdown", client=self.client)
        self.assertEqual(markdown_report["summary"]["failed"], 0, markdown_report)
        acs = render_bibliography([record], style="acs")
        acs_report = verify_bibliography(acs, fmt="markdown", client=self.client)
        self.assertEqual(acs_report["summary"]["failed"], 0, acs_report)
        bibtex = render_bibliography([record], style="bibtex")
        bibtex_report = verify_bibliography(bibtex, fmt="bibtex", client=self.client)
        self.assertEqual(bibtex_report["summary"]["failed"], 0, bibtex_report)

    def test_parenthesized_four_digit_issues_do_not_become_publication_years(self):
        cases = [
            ("10.1234/nature-issue", "Nature", 2015, "521", "7553", "436-444"),
            ("10.1234/science-issue", "Science", 2004, "306", "5696", "123-130"),
            ("10.1234/lancet-issue", "The Lancet", 1998, "351", "9103", "456-462"),
        ]
        for doi, journal, year, volume, issue, pages in cases:
            with self.subTest(journal=journal):
                metadata = dict(CROSSREF)
                metadata.update({
                    "DOI": doi,
                    "container-title": [journal],
                    "short-container-title": [journal],
                    "published-print": {"date-parts": [[year, 1, 1]]},
                    "volume": volume,
                    "issue": issue,
                    "page": pages,
                })
                self.transport.works[doi] = metadata
                self.transport.openalex[doi] = dict(
                    OPENALEX,
                    doi="https://doi.org/" + doi,
                    primary_location={"source": SOURCE},
                )
                record = fetch_canonical_record(doi, client=self.client)
                rendered = render_bibliography([record], style="nature")
                report = verify_bibliography(rendered, fmt="markdown", client=self.client)
                self.assertEqual(report["status"], "PASS", report)
                self.assertNotIn("METADATA_MISMATCH", report["items"][0]["error_codes"])

    def test_selector_bulk_hydrates_multiple_sources_in_one_request(self):
        first = dict(
            OPENALEX,
            id="https://openalex.org/W-bulk-1",
            doi="https://doi.org/10.1111/bulk-one",
            primary_location={"source": {
                "id": "https://openalex.org/S123",
                "display_name": "Core Journal",
            }},
        )
        second = dict(
            OPENALEX,
            id="https://openalex.org/W-bulk-2",
            doi="https://doi.org/10.1111/bulk-two",
            primary_location={"source": {
                "id": "https://openalex.org/S124",
                "display_name": "Hijacked Journal",
            }},
        )
        self.transport.sources["S124"] = dict(
            SOURCE,
            id="https://openalex.org/S124",
            display_name="Hijacked Journal",
            is_suspected_hijacked=True,
        )
        self.transport.search_items = [first, second]

        result = select_references("general topic", top_k=5, client=self.client)

        source_calls = [
            (url, timeout)
            for url, timeout in self.transport.calls
            if urlparse(url).netloc == "api.openalex.org" and urlparse(url).path == "/sources"
        ]
        self.assertEqual(len(source_calls), 1, source_calls)
        source_query = parse_qs(urlparse(source_calls[0][0]).query)
        self.assertEqual(
            source_query["filter"][0],
            "openalex:S123|S124",
        )
        self.assertEqual([row["doi"] for row in result], ["10.1111/bulk-one"])
        self.assertTrue(result[0]["is_core"])
        self.assertFalse(result[0]["is_suspected_hijacked"])
        self.assertEqual(result[0]["journal_2yr_mean_citedness"], 4.5)
        self.assertEqual(result[0]["journal_h_index"], 75)

    def test_invalid_doi_404_is_negative_cached_and_doi_fallback_is_fast(self):
        missing_doi = "10.1234/definitely-missing"
        with self.assertRaises(LiteratureHTTPError):
            fetch_canonical_record(missing_doi, client=self.client)
        first_request_count = len(self.transport.calls)
        doi_fallback_calls = [
            timeout for url, timeout in self.transport.calls
            if urlparse(url).netloc == "doi.org"
        ]
        self.assertEqual(len(doi_fallback_calls), 1)
        self.assertLessEqual(doi_fallback_calls[0], 8.0)

        with self.assertRaises(LiteratureHTTPError):
            fetch_canonical_record(missing_doi, client=self.client)
        self.assertEqual(len(self.transport.calls), first_request_count)

    def test_select_cli_writes_utf8_json_and_prints_safely_on_legacy_encodings(self):
        payload = [{"title": "α φ – café"}]
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "references.json"
            with mock.patch("smaf.literature.cli.select_references", return_value=payload):
                self.assertEqual(
                    select_main(["general topic", "--output", str(output)]),
                    0,
                )
            written = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(written["references"], payload)

        class EncodingStream:
            def __init__(self, encoding):
                self.encoding = encoding
                self.value = ""

            def write(self, content):
                content.encode(self.encoding)
                self.value += content

        for encoding in ("cp936", "ascii"):
            with self.subTest(encoding=encoding):
                stream = EncodingStream(encoding)
                _safe_print({"title": payload[0]["title"]}, file=stream)
                decoded = json.loads(stream.value)
                self.assertEqual(decoded["title"], payload[0]["title"])
                self.assertIn("\\u03b1", stream.value)
                self.assertIn("\\u03c6", stream.value)
                self.assertIn("\\u2013", stream.value)


class Wave7BibliographyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.transport = MockTransport()
        self.client = LiteratureClient(
            cache_dir=self.temp.name, transport=self.transport,
            retries=0, backoff=0, min_interval=0,
        )

    def tearDown(self):
        self.temp.cleanup()

    def _csl_record(self, doi, title=TITLE):
        return {
            "DOI": doi,
            "title": title,
            "author": AUTHORS,
            "container-title": ["Journal of Example Research"],
            "issued": {"date-parts": [[2024]]},
            "volume": "12",
            "issue": "3",
            "page": "101-110",
        }

    def test_duplicate_doi_prefix_case_and_normalized_title_are_blocked(self):
        records = [
            self._csl_record(DOI),
            self._csl_record("https://doi.org/10.1234/EXAMPLE"),
        ]
        report = verify_bibliography(json.dumps(records), fmt="csl-json", client=self.client)
        self.assertEqual(report["summary"]["duplicates"], 1)
        self.assertEqual(report["summary"]["failed"], 1)
        self.assertIn("DUPLICATE_REFERENCE", report["items"][1]["error_codes"])
        self.assertEqual(report["duplicate_pairs"][0]["reference_numbers"], [1, 2])

        other = "10.1234/another-doi"
        title_records = [
            self._csl_record(DOI),
            self._csl_record(other, "A PRECISE Example of Reference-Integrity"),
        ]
        title_report = verify_bibliography(
            json.dumps(title_records), fmt="csl-json", client=self.client
        )
        self.assertEqual(title_report["summary"]["duplicates"], 1)
        self.assertEqual(title_report["duplicate_pairs"][0]["reason"], "normalized_title")

    def test_wiley_ange_anie_translated_editions_are_duplicates(self):
        ange = "10.1002/ange.202612345"
        anie = "10.1002/anie.202612345"
        self.transport.works[ange] = dict(CROSSREF, DOI=ange)
        self.transport.openalex[ange] = dict(OPENALEX, doi="https://doi.org/" + ange)
        report = verify_bibliography(
            json.dumps([self._csl_record(ange), self._csl_record(anie)]),
            fmt="csl-json", client=self.client,
        )
        self.assertEqual(report["summary"]["duplicates"], 1)
        self.assertEqual(report["items"][1]["error_codes"], ["DUPLICATE_REFERENCE"])
        self.assertEqual(report["duplicate_pairs"][0]["reason"], "doi")

    def test_http_404_is_marked_suspected_hallucination(self):
        entry = {
            "doi": "10.1234/definitely-missing", "title": TITLE,
            "authors": AUTHORS, "journal": "Journal of Example Research",
            "year": 2024, "volume": "12", "issue": "3", "pages": "101-110",
        }
        report = verify_reference(entry, client=self.client)
        self.assertEqual(report["status"], "FAIL")
        self.assertIn("MISSING_OR_INVALID_DOI", report["error_codes"])
        self.assertIs(report["suspected_hallucination"], True)

    def test_missing_doi_title_lookup_network_failure_is_unverified(self):
        def offline_transport(*args, **kwargs):
            raise RuntimeError("synthetic Crossref search unavailable")

        client = LiteratureClient(
            cache_dir=self.temp.name, transport=offline_transport,
            retries=0, backoff=0, min_interval=0,
        )
        entry = {"title": TITLE, "authors": AUTHORS}
        report = verify_reference(entry, client=client)
        self.assertEqual(report["status"], "UNVERIFIED")
        self.assertEqual(report["error_codes"], ["UNVERIFIED_NEEDS_REVIEW"])
        self.assertIs(report["manual_review_required"], True)

    def test_http_429_and_503_are_unverified_not_missing_doi(self):
        for status in (429, 503):
            def transient_transport(url, headers=None, timeout=10, code=status):
                raise LiteratureHTTPError(code, url, "synthetic transient response")

            client = LiteratureClient(
                cache_dir=str(Path(self.temp.name) / str(status)),
                transport=transient_transport,
                retries=0, backoff=0, min_interval=0,
            )
            entry = {
                "doi": DOI, "title": TITLE, "authors": AUTHORS,
                "journal": "Journal of Example Research", "year": 2024,
                "volume": "12", "issue": "3", "pages": "101-110",
            }
            with self.subTest(http_status=status):
                report = verify_reference(entry, client=client)
                self.assertEqual(report["status"], "UNVERIFIED")
                self.assertEqual(report["http_status"], status)
                self.assertEqual(report["error_codes"], ["UNVERIFIED_NEEDS_REVIEW"])

    def test_transient_network_failure_is_unverified_and_summary_blocks(self):
        def offline_transport(*args, **kwargs):
            raise RuntimeError("synthetic network unavailable")

        client = LiteratureClient(
            cache_dir=self.temp.name, transport=offline_transport,
            retries=0, backoff=0, min_interval=0,
        )
        entry = {
            "doi": DOI, "title": TITLE, "authors": AUTHORS,
            "journal": "Journal of Example Research", "year": 2024,
            "volume": "12", "issue": "3", "pages": "101-110",
        }
        item = verify_reference(entry, client=client)
        self.assertEqual(item["status"], "UNVERIFIED")
        self.assertEqual(item["error_codes"], ["UNVERIFIED_NEEDS_REVIEW"])
        self.assertIs(item["manual_review_required"], True)

        report = verify_bibliography(
            json.dumps([self._csl_record(DOI)]), fmt="csl-json", client=client
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["summary"]["unverified"], 1)
        self.assertEqual(report["summary"]["failed"], 1)



if __name__ == "__main__":
    unittest.main()
