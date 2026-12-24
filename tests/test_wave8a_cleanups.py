import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET
from pathlib import Path
from unittest import mock

from smaf.contract_audit import audit_figure_table_contract
from smaf.editorial_gates import (
    audit_docx,
    docx_heading_structure_gate,
    heading_structure_gate,
    html_markup_leak_gate,
)
from smaf.literature.canonical import (
    fetch_canonical_record, render_bibliography, save_canonical_registry,
)
from smaf.literature.cli import render_main
from smaf.manuscript.docx_builder import (
    build_docx, find_pandoc, prepare_markdown_for_pandoc,
)
from smaf.literature.verifier import verify_reference
from smaf.table_sanitizer import sanitize_table


DOI = "10.1234/synthetic-record"
TITLE = "A Clean Metadata Record"
AUTHOR = [{"given": "<b>Ada</b> &amp; Co", "family": "<i>Lovelace</i>"}]
CROSSREF = {
    "DOI": DOI,
    "type": "journal-article",
    "title": ["<jats:title> A &amp; B\n  Study </jats:title>"],
    "author": AUTHOR,
    "container-title": ["<i>Journal</i> of\n  Example &amp; Research"],
    "short-container-title": ["<jats:abbrev>J. Example</jats:abbrev>"],
    "published-print": {"date-parts": [[2024, 1, 1]]},
    "volume": "12",
    "issue": "3",
    "page": "101-110",
    "relation": {},
}


class SyntheticLiteratureClient:
    def __init__(self, record=None):
        self.record = dict(CROSSREF if record is None else record)

    def crossref_work(self, doi):
        return dict(self.record)

    def openalex_work(self, doi):
        return {}


class Wave8ContractTests(unittest.TestCase):
    def contract(self, coordinate, caption):
        return {
            "figures": [{
                "figure_id": "1",
                "preflight_passed": True,
                "preflight_sha256": "a" * 64,
                "coordinate_system": coordinate,
                "caption": caption,
            }],
            "counts": {"si_figures": 0, "si_tables": 0, "si_references": 0},
        }

    def test_placeholder_coordinate_systems_do_not_pollute_captions(self):
        for coordinate in ("", None, "none", "n/a", "schematic"):
            with self.subTest(coordinate=coordinate):
                report = audit_figure_table_contract(
                    self.contract(coordinate, "A schematic overview."),
                    manuscript_text="Figure 1. A schematic overview.",
                )
                codes = {item["code"] for item in report["findings"]}
                self.assertNotIn("COORDINATE_SYSTEM_MISMATCH", codes)

    def test_real_coordinate_system_still_required(self):
        report = audit_figure_table_contract(
            self.contract("Cartesian", "A schematic overview."),
            manuscript_text="Figure 1. A schematic overview.",
        )
        self.assertIn(
            "COORDINATE_SYSTEM_MISMATCH",
            {item["code"] for item in report["findings"]},
        )

    def test_machine_caption_metadata_is_blocked(self):
        report = audit_figure_table_contract(
            self.contract(
                "none",
                "A schematic overview. Coordinate system: none. Panels: (a), (b).",
            ),
            manuscript_text=(
                "Figure 1. A schematic overview. Coordinate system: none. "
                "Panels: (a), (b)."
            ),
        )
        self.assertIn(
            "CAPTION_METADATA_LEAK",
            {item["code"] for item in report["findings"]},
        )


class Wave8CanonicalReferenceTests(unittest.TestCase):
    def test_canonical_metadata_cleans_markup_entities_and_whitespace(self):
        record = fetch_canonical_record(DOI, client=SyntheticLiteratureClient())
        self.assertEqual(record["title"], "A & B Study")
        self.assertEqual(record["journal"], "Journal of Example & Research")
        self.assertEqual(record["journal_abbrev"], "J. Example")
        self.assertEqual(record["authors"][0]["given"], "Ada & Co")
        self.assertEqual(record["authors"][0]["family"], "Lovelace")
        self.assertNotIn("<", json.dumps(record, ensure_ascii=False))

    def test_csl_json_style_emits_clean_standard_record_and_author_flag(self):
        source = dict(CROSSREF)
        source["author"] = []
        record = fetch_canonical_record(DOI, client=SyntheticLiteratureClient(source))
        payload = json.loads(render_bibliography([record], style="csl-json"))
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]["type"], "article-journal")
        self.assertEqual(payload[0]["title"], "A & B Study")
        self.assertEqual(payload[0]["author"], [])
        self.assertTrue(payload[0]["missing_authors"])

    def test_render_cleans_encoded_html_tags_after_entity_decoding(self):
        rendered = render_bibliography(
            [{"title": "&lt;b&gt;Encoded title&lt;/b&gt;", "authors": []}],
            style="csl-json",
        )
        payload = json.loads(rendered)
        self.assertEqual(payload[0]["title"], "Encoded title")

    def test_registry_persistence_uses_the_same_metadata_cleaner(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "registry.json"
            save_canonical_registry(
                [{
                    "title": "<i>Clean</i> &amp; clear",
                    "journal": "<b>Journal</b>",
                    "journal_abbrev": "J.\n  Clean",
                    "authors": [{"given": "<b>Ada</b>", "family": "Lovelace"}],
                }],
                target,
            )
            record = json.loads(target.read_text(encoding="utf-8"))["records"][0]
            self.assertEqual(record["title"], "Clean & clear")
            self.assertEqual(record["journal"], "Journal")
            self.assertEqual(record["journal_abbrev"], "J. Clean")
            self.assertEqual(record["authors"][0]["given"], "Ada")

    def test_missing_authors_fails_without_editor_or_organization(self):
        report = verify_reference(
            {
                "doi": DOI, "title": "A & B Study",
                "journal": "Journal of Example & Research",
                "year": 2024, "volume": "12", "issue": "3", "pages": "101-110",
            },
            client=SyntheticLiteratureClient(),
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["error_codes"], ["MISSING_AUTHORS"])

    def test_editor_or_organization_is_an_institutional_author_path(self):
        source = dict(CROSSREF)
        source["author"] = []
        entry = {
            "doi": DOI,
            "title": "A & B Study",
            "organization": "Example Organization",
            "journal": "Journal of Example & Research",
            "year": 2024,
            "volume": "12",
            "issue": "3",
            "pages": "101-110",
        }
        report = verify_reference(entry, client=SyntheticLiteratureClient(source))
        self.assertNotIn("MISSING_AUTHORS", report["error_codes"])

    def test_ref_render_cli_accepts_csl_json(self):
        record = {
            "doi": DOI, "title": "Example", "authors": [],
            "journal": "Journal", "journal_abbrev": "J.",
            "year": 2024, "volume": "1", "issue": "2", "pages": "3-4",
            "missing_authors": True,
        }
        output = io.StringIO()
        with mock.patch(
            "smaf.literature.cli.fetch_canonical_record", return_value=record
        ), contextlib.redirect_stdout(output):
            code = render_main(["--doi", DOI, "--style", "csl-json"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.getvalue())[0]["missing_authors"])


class Wave8TableSanitizerTests(unittest.TestCase):
    DISPLAY = {
        "id": "Identifier",
        "group": "Group",
        "count": "Count",
        "p_value": "p value",
        "score": "Score",
    }

    def test_generic_placeholder_titles_are_rejected(self):
        for title in ("Standardised audit data", "Standardized audit data", "Table data"):
            with self.subTest(title=title), self.assertRaises(ValueError):
                sanitize_table(
                    [{"id": "x", "group": "a", "count": 1}],
                    column_display_map=self.DISPLAY,
                    title=title,
                )

    def test_integer_count_values_drop_trailing_decimal(self):
        report = sanitize_table(
            [{"id": "x", "group": "a", "count": 903636.0}],
            column_display_map=self.DISPLAY,
        )
        self.assertEqual(report["tables"][0]["rows"][0]["count"], 903636)
        self.assertIsInstance(report["tables"][0]["rows"][0]["count"], int)

    def test_zero_p_values_are_rejected(self):
        for value in (0, 0.0, "0", "0.0"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                sanitize_table(
                    [{"id": "x", "group": "a", "p_value": value}],
                    column_display_map=self.DISPLAY,
                )

    def test_small_nonzero_p_value_uses_scientific_notation_when_rounding_to_zero(self):
        report = sanitize_table(
            [{"id": "x", "group": "a", "p_value": 1e-17}],
            column_display_map=self.DISPLAY,
            rounding_rules={"p_value": 6},
        )
        self.assertIn("E-17", report["tables"][0]["rows"][0]["p_value"])

    def test_empty_numeric_rows_fail_by_ratio_and_are_reported(self):
        rows = [
            {"id": "a", "group": "x", "count": 1},
            {"id": "b", "group": "x", "count": None},
            {"id": "c", "group": "x", "count": None},
            {"id": "d", "group": "x", "count": 2},
        ]
        report = sanitize_table(
            rows, column_display_map=self.DISPLAY, min_non_empty_ratio=0.75
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["empty_data_rows"], [2, 3])

    def test_more_than_three_consecutive_empty_numeric_rows_fail(self):
        rows = [
            {"id": str(index), "group": "x", "count": None}
            for index in range(1, 5)
        ] + [{"id": "5", "group": "x", "count": 1}]
        report = sanitize_table(
            rows, column_display_map=self.DISPLAY, min_non_empty_ratio=0.1
        )
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["empty_data_rows"], [1, 2, 3, 4])

    def test_debug_key_value_and_raw_row_leaks_are_rejected(self):
        cases = ("conc=NaN", "value=1; count=2", "raw rows; retained per record")
        for value in cases:
            with self.subTest(value=value), self.assertRaises(ValueError):
                sanitize_table(
                    [{"id": "x", "group": "a", "score": value}],
                    column_display_map=self.DISPLAY,
                )


class Wave8EditorialGateTests(unittest.TestCase):
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    M = "http://schemas.openxmlformats.org/officeDocument/2006/math"

    def fake_docx(self, path, body):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                "word/document.xml",
                f'<?xml version="1.0"?><w:document xmlns:w="{self.W}" xmlns:m="{self.M}">'
                f"<w:body>{body}</w:body></w:document>",
            )
            archive.writestr(
                "word/styles.xml",
                f'<w:styles xmlns:w="{self.W}"><w:style w:type="paragraph" '
                'w:styleId="Normal"><w:rPr><w:sz w:val="22"/></w:rPr>'
                '<w:pPr><w:spacing w:line="360"/></w:pPr></w:style></w:styles>',
            )
        return path

    def test_markdown_orphaned_and_blank_headings_fail(self):
        report = heading_structure_gate("## Methods\nBody text.\n## Figure Captions\n")
        self.assertFalse(report["ok"])
        self.assertEqual(report["empty_sections"][-1]["kind"], "empty-at-end")
        blank = heading_structure_gate("## Methods\nBody text.\n## \n")
        self.assertFalse(blank["ok"])
        self.assertIn("empty-heading", {item["kind"] for item in blank["empty_sections"]})

    def test_markup_tags_and_entities_fail_but_semantic_sup_is_allowed(self):
        report = html_markup_leak_gate(
            "Text <b>bold</b> and <i>italic</i>; unresolved &amp; &lt; &gt;. Ref<sup>1</sup>."
        )
        self.assertFalse(report["ok"])
        terms = {item["term"] for item in report["findings"]}
        self.assertTrue({"<b>", "</b>", "<i>", "&amp;", "&lt;", "&gt;"}.issubset(terms))
        self.assertNotIn("<sup>", terms)

    def test_docx_audit_catches_orphaned_heading_and_html_markup(self):
        with tempfile.TemporaryDirectory() as temp:
            path = self.fake_docx(
                Path(temp) / "heading.docx",
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
                "<w:r><w:t>Figure Captions</w:t></w:r></w:p>",
            )
            heading = docx_heading_structure_gate(path)
            self.assertFalse(heading["ok"])
            self.assertEqual(
                heading["findings"][0]["code"], "ORPHANED_EMPTY_HEADING"
            )
            report = audit_docx(path, check_text="Residual <b>markup</b> &amp; entity.")
            self.assertFalse(report["ok"])
            self.assertFalse(report["html_markup_leaks"]["ok"])


if __name__ == "__main__":
    unittest.main()


class CslJournalArticleTypeTests(unittest.TestCase):
    def test_review_and_journal_article_types_map_to_article_journal(self):
        for source_type in ("review", "review-article", "journal-article"):
            with self.subTest(source_type=source_type):
                payload = json.loads(render_bibliography([{
                    "type": source_type,
                    "doi": f"10.1234/{source_type}",
                    "title": "A Review of Example",
                    "authors": [],
                }], style="csl-json"))
                self.assertEqual(payload[0]["type"], "article-journal")

    def test_article_with_issue_only_metadata_maps_to_article_journal(self):
        payload = json.loads(render_bibliography([{
            "type": "article", "doi": "10.1234/issue-only",
            "title": "An Issue-Metadata Article", "authors": [], "issue": "3",
        }], style="csl-json"))
        self.assertEqual(payload[0]["type"], "article-journal")

    def test_openalex_article_with_journal_metadata_maps_to_article_journal(self):
        record = {
            "id": "openalex-journal-record",
            "type": "article",
            "doi": "10.1234/example.2024.1",
            "title": "A Journal Article",
            "authors": [{"given": "Ada", "family": "Lovelace"}],
            "journal": "Journal of Example",
            "journal_abbrev": "J. Example",
            "volume": "12",
            "year": 2024,
        }
        payload = json.loads(render_bibliography([record], style="csl-json"))
        self.assertEqual(payload[0]["type"], "article-journal")
        self.assertEqual(payload[0]["container-title"], "Journal of Example")
        self.assertEqual(payload[0]["container-title-short"], "J. Example")
        self.assertEqual(payload[0]["volume"], "12")

    def test_container_title_field_also_identifies_a_journal_article(self):
        record = {
            "type": "article",
            "doi": "10.1234/container-title",
            "title": "A Journal Article",
            "authors": [],
            "container-title": "Example Journal",
        }
        payload = json.loads(render_bibliography([record], style="csl-json"))
        self.assertEqual(payload[0]["type"], "article-journal")
        self.assertEqual(payload[0]["container-title"], "Example Journal")

    def test_only_posted_content_or_known_preprint_doi_prefixes_remain_article(self):
        prefixes = ("10.1101/", "10.26434/", "10.21203/", "10.48550/", "10.31223/")
        for prefix in prefixes:
            with self.subTest(prefix=prefix):
                record = {
                    "type": "article",
                    "doi": "https://doi.org/" + prefix + "2024.01.01.123456",
                    "title": "A Preprint",
                    "authors": [],
                    "journal": "Journal metadata should not override a preprint DOI",
                    "volume": "1",
                }
                payload = json.loads(render_bibliography([record], style="csl-json"))
                self.assertEqual(payload[0]["type"], "article")
        posted = render_bibliography(
            [{"type": "posted-content", "title": "A Preprint", "authors": [],
              "journal": "Journal metadata", "volume": "1"}],
            style="csl-json",
        )
        self.assertEqual(json.loads(posted)[0]["type"], "article")

    def test_nature_csl_contract_uses_italic_journal_and_bold_volume_for_journal_articles(self):
        csl_path = Path(__file__).resolve().parents[1] / "templates" / "csl" / "nature.csl"
        root = ET.parse(csl_path).getroot()
        ns = {"csl": "http://purl.org/net/xbiblio/csl"}
        bibliography = root.find("csl:bibliography", ns)
        self.assertEqual(bibliography.get("line-spacing"), "1")
        macros = {macro.get("name"): macro for macro in root.findall("csl:macro", ns)}
        volume_macro = macros["volume"]
        self.assertTrue(any(
            node.get("variable") == "volume" and node.get("font-weight") == "bold"
            for node in volume_macro.findall(".//csl:text", ns)
        ))
        journal_macro = macros["container-title"]
        self.assertTrue(any(
            node.get("variable") == "container-title-short" and node.get("font-style") == "italic"
            for node in journal_macro.findall(".//csl:text", ns)
        ))
        self.assertNotIn("Preprint at", Path(csl_path).read_text(encoding="utf-8"))
        mapped = json.loads(render_bibliography([{
            "type": "article", "doi": "10.1234/nature.1", "title": "Example",
            "authors": [], "journal": "Journal of Example",
            "journal_abbrev": "J. Example", "volume": "12",
        }], style="csl-json"))[0]
        self.assertEqual(mapped["type"], "article-journal")

    def test_figure_captions_with_reference_section_are_deduplicated_by_number(self):
        source = (
            "## Results\n\n"
            "![Overview](figures/figure1.png)\n\n"
            "Figure 1. The beta3 response and DeltaG decrease from -0.5 V.\n\n"
            "## Figure Captions\n\n"
            "Figure 1. The β3 response and ΔG decrease from −0.5 V.\n\n"
            "## References\n\n"
            "[1] A reference entry.\n"
        )
        prepared = prepare_markdown_for_pandoc(source)
        self.assertNotIn("## Figure Captions", prepared)
        self.assertIn("## References", prepared)
        self.assertIn("β3", prepared)
        self.assertIn("ΔG", prepared)
        self.assertIn("−0.5 V", prepared)
        self.assertNotIn("beta3", prepared)
        self.assertEqual(prepared.count("Figure 1."), 1)

    def test_nature_csl_citeproc_renders_italic_abbreviation_and_bold_volume_when_pandoc_is_available(self):
        try:
            find_pandoc()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bibliography = root / "references.json"
            manuscript = root / "manuscript.md"
            output = root / "rendered.docx"
            bibliography.write_text(json.dumps([{
                "id": "journal-ref",
                "type": "article-journal",
                "title": "A citeproc formatting test",
                "author": [{"given": "Ada", "family": "Lovelace"}],
                "container-title": "Journal of Example",
                "container-title-short": "J. Example",
                "volume": "12",
                "page": "101-110",
                "issued": {"date-parts": [[2024]]},
                "DOI": "10.1234/example.2024.1",
            }]), encoding="utf-8")
            manuscript.write_text("A citation [@journal-ref].\n", encoding="utf-8")
            report = build_docx(
                manuscript, output, csl_json_path=bibliography,
                journal="nature", run_audit=False,
            )
            self.assertEqual(report["status"], "PASS")
            with zipfile.ZipFile(output) as archive:
                document = ET.fromstring(archive.read("word/document.xml"))
            paragraphs = list(document.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"))
            bibliography_paragraphs = [
                paragraph for paragraph in paragraphs
                if "J. Example" in "".join(
                    node.text or "" for node in paragraph.iter(
                        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                    )
                )
            ]
            self.assertTrue(bibliography_paragraphs, "Nature citeproc bibliography entry was not rendered")
            runs = list(bibliography_paragraphs[0].iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r"))
            italic_journal = any(
                any("J. Example" in (node.text or "") for node in run.iter(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                ))
                and run.find(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}i") is not None
                for run in runs
            )
            bold_volume = any(
                any((node.text or "").strip() == "12" for node in run.iter(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                ))
                and run.find(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}b") is not None
                for run in runs
            )
            self.assertTrue(italic_journal, "journal abbreviation should be italic")
            self.assertTrue(bold_volume, "journal volume should be bold")
            rendered_text = "".join(
                node.text or "" for node in document.iter(
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
                )
            )
            self.assertNotIn("Preprint at", rendered_text)


