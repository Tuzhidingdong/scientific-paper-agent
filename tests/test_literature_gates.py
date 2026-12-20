import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from smaf.literature.canonical import fetch_canonical_record, render_bibliography
from smaf.literature.clients import LiteratureClient, LiteratureHTTPError
from smaf.literature.cli import verify_main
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

    def __call__(self, url, headers=None, timeout=10):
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
        bibtex = render_bibliography([record], style="bibtex")
        bibtex_report = verify_bibliography(bibtex, fmt="bibtex", client=self.client)
        self.assertEqual(bibtex_report["summary"]["failed"], 0, bibtex_report)

if __name__ == "__main__":
    unittest.main()
