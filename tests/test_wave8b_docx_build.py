from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree as ET

from smaf.editorial_gates import audit_docx, audit_docx_typography
from smaf.manuscript.docx_builder import (
    M_NS,
    W_NS,
    build_docx,
    build_reference_docx,
    find_pandoc,
    postprocess_docx,
    prepare_markdown_for_pandoc,
)

ROOT = Path(__file__).resolve().parents[1]
CSL_DIR = ROOT / "templates" / "csl"
MATH_XML = b'<m:oMath><m:r><m:t>x + y</m:t></m:r></m:oMath>'
MATH_PARA_XML = (
    b'<m:oMathPara><m:oMath><m:r><m:t>a = b</m:t></m:r></m:oMath></m:oMathPara>'
)

def _w(local: str) -> str:
    return f"{{{W_NS}}}{local}"

def _write_minimal_docx(path: Path, *, with_table: bool = True) -> Path:
    table = ""
    if with_table:
        table = (
            '<w:tbl><w:tblPr><w:tblBorders><w:insideV w:val="single"/>'
            '</w:tblBorders></w:tblPr>'
            '<w:tr><w:tc><w:p><w:r><w:t>Header</w:t></w:r></w:p></w:tc></w:tr>'
            '<w:tr><w:tc><w:p><w:r><w:t>Cell value</w:t></w:r></w:p></w:tc></w:tr>'
            '</w:tbl>'
        )
    document = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:document xmlns:w="{W_NS}" xmlns:m="{M_NS}"><w:body>'
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/>'
        '<w:shd w:fill="0000FF"/><w:spacing w:line="300"/></w:pPr>'
        '<w:r><w:rPr><w:color w:val="FF0000" w:themeColor="accent1"/>'
        '<w:sz w:val="28"/></w:rPr><w:t>Synthetic heading</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Body text and equation:</w:t></w:r></w:p>'
        + MATH_XML.decode("utf-8")
        + MATH_PARA_XML.decode("utf-8")
        + table
        + '</w:body></w:document>'
    )
    styles = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:styles xmlns:w="{W_NS}">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:rPr><w:color w:val="FF0000" w:themeColor="accent1"/>'
        '<w:sz w:val="19"/></w:rPr><w:pPr><w:spacing w:line="276"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        '<w:pPr><w:pBdr><w:bottom w:val="single" w:color="0000FF"/></w:pBdr>'
        '<w:shd w:fill="0000FF"/></w:pPr>'
        '<w:rPr><w:color w:val="0000FF" w:themeColor="accent1"/></w:rPr></w:style>'
        '</w:styles>'
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("word/styles.xml", styles)
        archive.writestr("word/footer1.xml", "<footer/>")
    return path

class FindPandocTests(unittest.TestCase):
    def test_prefers_path_executable(self):
        with mock.patch("smaf.manuscript.docx_builder.shutil.which", return_value="/opt/bin/pandoc"):
            self.assertEqual(find_pandoc(), "/opt/bin/pandoc")

    def test_uses_pypandoc_binary_fallback(self):
        fake = SimpleNamespace(get_pandoc_path=lambda: "/bundled/pandoc")
        with (
            mock.patch("smaf.manuscript.docx_builder.shutil.which", return_value=None),
            mock.patch.dict(sys.modules, {"pypandoc": fake}),
        ):
            self.assertEqual(find_pandoc(), "/bundled/pandoc")

    def test_missing_pandoc_has_install_hint(self):
        with (
            mock.patch("smaf.manuscript.docx_builder.shutil.which", return_value=None),
            mock.patch.dict(sys.modules, {"pypandoc": None}),
        ):
            with self.assertRaisesRegex(RuntimeError, "pip install pypandoc-binary"):
                find_pandoc()

class ReferenceDocxTests(unittest.TestCase):
    def test_reference_docx_has_editorial_defaults_and_passes_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build_reference_docx(Path(temp) / "reference.docx")
            self.assertTrue(path.is_file())
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
                self.assertIn("word/document.xml", names)
                self.assertIn("word/styles.xml", names)
                self.assertIn("word/settings.xml", names)
                self.assertIn("word/footer1.xml", names)
                settings = archive.read("word/settings.xml").decode("utf-8")
                document_xml = archive.read("word/document.xml").decode("utf-8")
                footer = archive.read("word/footer1.xml").decode("utf-8")
                styles = ET.fromstring(archive.read("word/styles.xml"))
            self.assertIn('lnNumType', document_xml)
            self.assertIn('w:restart="continuous"', document_xml)
            self.assertNotIn('lnNumType', settings)
            self.assertIn("PAGE", footer)
            normal = next(
                style for style in styles.iter(_w("style"))
                if style.get(_w("styleId")) == "Normal"
            )
            self.assertEqual(normal.find(f".//{_w('rFonts')}").get(_w("ascii")), "Arial")
            self.assertEqual(normal.find(f".//{_w('sz')}").get(_w("val")), "22")
            self.assertEqual(normal.find(f".//{_w('spacing')}").get(_w("line")), "360")
            self.assertTrue(audit_docx(path)["ok"])

    def test_caption_and_bibliography_styles_use_requested_typography(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build_reference_docx(Path(temp) / "reference.docx")
            with zipfile.ZipFile(path) as archive:
                styles = ET.fromstring(archive.read("word/styles.xml"))

        for style_id in ("Caption", "ImageCaption"):
            with self.subTest(style_id=style_id):
                style = next(style for style in styles.iter(_w("style")) if style.get(_w("styleId")) == style_id)
                self.assertEqual(style.find(f"./{_w('rPr')}/{_w('rFonts')}").get(_w("ascii")), "Arial")
                self.assertEqual(style.find(f"./{_w('rPr')}/{_w('sz')}").get(_w("val")), "22")
                self.assertEqual(style.find(f"./{_w('pPr')}/{_w('spacing')}").get(_w("line")), "240")
                self.assertEqual(style.find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "both")

        bibliography = next(style for style in styles.iter(_w("style")) if style.get(_w("styleId")) == "Bibliography")
        self.assertEqual(bibliography.find(f"./{_w('rPr')}/{_w('rFonts')}").get(_w("ascii")), "Arial")
        self.assertEqual(bibliography.find(f"./{_w('rPr')}/{_w('sz')}").get(_w("val")), "20")
        self.assertEqual(bibliography.find(f"./{_w('pPr')}/{_w('spacing')}").get(_w("line")), "240")
        self.assertEqual(bibliography.find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "left")

    def test_reference_docx_accepts_custom_font(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build_reference_docx(Path(temp) / "reference.docx", font_name="Liberation Serif")
            with zipfile.ZipFile(path) as archive:
                styles = ET.fromstring(archive.read("word/styles.xml"))
            fonts = [node.get(_w("ascii")) for node in styles.iter(_w("rFonts"))]
            self.assertIn("Liberation Serif", fonts)

class PostprocessDocxTests(unittest.TestCase):
    def test_black_three_line_tables_and_math_xml_are_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            path = _write_minimal_docx(Path(temp) / "sample.docx")
            report = postprocess_docx(path)
            with zipfile.ZipFile(path) as archive:
                document_bytes = archive.read("word/document.xml")
                document = ET.fromstring(document_bytes)
                styles = ET.fromstring(archive.read("word/styles.xml"))

            self.assertIn(MATH_XML, document_bytes)
            self.assertIn(MATH_PARA_XML, document_bytes)
            self.assertEqual(report["math_blocks_preserved_verbatim"], 2)
            self.assertEqual(report["tables_processed"], 1)
            self.assertTrue(audit_docx(path)["ok"])

            for root in (document, styles):
                for color in root.iter(_w("color")):
                    self.assertEqual(color.get(_w("val")), "000000")
                    self.assertIsNone(color.get(_w("themeColor")))

            normal_style = next(
                style for style in styles.iter(_w("style"))
                if style.get(_w("styleId")) == "Normal"
            )
            self.assertEqual(normal_style.find(".//w:sz", {"w": W_NS}).get(_w("val")), "22")
            self.assertEqual(normal_style.find(".//w:spacing", {"w": W_NS}).get(_w("line")), "360")

            heading_style = next(
                style for style in styles.iter(_w("style"))
                if style.get(_w("styleId")) == "Heading1"
            )
            self.assertIsNone(heading_style.find(f".//{_w('pBdr')}"))
            self.assertIsNone(heading_style.find(f".//{_w('shd')}"))

            table = next(document.iter(_w("tbl")))
            borders = table.find(f"./{_w('tblPr')}/{_w('tblBorders')}")
            by_edge = {node.tag.split("}")[-1]: node for node in borders}
            self.assertEqual(by_edge["top"].get(_w("sz")), "12")
            self.assertEqual(by_edge["bottom"].get(_w("sz")), "12")
            self.assertEqual(by_edge["left"].get(_w("val")), "nil")
            self.assertEqual(by_edge["right"].get(_w("val")), "nil")
            self.assertEqual(by_edge["insideH"].get(_w("val")), "nil")
            self.assertEqual(by_edge["insideV"].get(_w("val")), "nil")

            rows = table.findall(_w("tr"))
            self.assertEqual(len(rows), 2)
            for row in rows:
                tr_pr = row.find(_w("trPr"))
                self.assertIsNotNone(tr_pr.find(_w("cantSplit")))
            self.assertIsNotNone(rows[0].find(f"./{_w('trPr')}/{_w('tblHeader')}"))
            header_cell_borders = rows[0].find(f".//{_w('tcBorders')}")
            self.assertEqual(header_cell_borders.find(_w("bottom")).get(_w("sz")), "6")
            cell_size = rows[0].find(f".//{_w('sz')}")
            self.assertEqual(cell_size.get(_w("val")), "18")

            lines = {
                int(node.get(_w("line")))
                for node in document.iter(_w("spacing")) if node.get(_w("line"))
            }
            self.assertTrue(lines.issubset({240, 276, 360}))
            sizes = {
                int(node.get(_w("val")))
                for node in document.iter(_w("sz")) if node.get(_w("val"))
            }
            self.assertTrue(sizes.issubset({18, 19, 20, 22, 24, 28}))

    def test_caption_and_bibliography_paragraphs_override_pandoc_formatting(self):
        document = (
            f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<w:document xmlns:w="{W_NS}"><w:body>'
            '<w:p><w:pPr><w:pStyle w:val="Caption"/>'
            '<w:jc w:val="left"/><w:spacing w:line="360"/>'
            '</w:pPr><w:r><w:rPr><w:sz w:val="20"/>'
            '<w:szCs w:val="20"/></w:rPr><w:t>Figure 1. Caption</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="ImageCaption"/>'
            '<w:spacing w:line="480"/></w:pPr>'
            '<w:r><w:rPr><w:sz w:val="18"/></w:rPr><w:t>Image caption</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:jc w:val="left"/><w:spacing w:line="360"/></w:pPr>'
            '<w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:t>Table 1. Table note</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="Bibliography"/>'
            '<w:spacing w:line="480"/></w:pPr><w:r><w:t>Reference entry</w:t></w:r></w:p>'
            '</w:body></w:document>'
        )
        styles = f'<?xml version="1.0"?><w:styles xmlns:w="{W_NS}"/>'
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "caption-reference.docx"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("word/document.xml", document)
                archive.writestr("word/styles.xml", styles)
            report = postprocess_docx(path)
            with zipfile.ZipFile(path) as archive:
                root = ET.fromstring(archive.read("word/document.xml"))

        paragraphs = list(root.iter(_w("p")))
        for paragraph in paragraphs[:3]:
            ppr = paragraph.find(_w("pPr"))
            self.assertEqual(ppr.find(_w("jc")).get(_w("val")), "both")
            self.assertEqual(ppr.find(_w("spacing")).get(_w("line")), "240")
            for run in paragraph.iter(_w("r")):
                self.assertEqual(run.find(f"./{_w('rPr')}/{_w('sz')}").get(_w("val")), "22")
                self.assertEqual(run.find(f"./{_w('rPr')}/{_w('szCs')}").get(_w("val")), "22")
        self.assertEqual(paragraphs[3].find(f"./{_w('pPr')}/{_w('spacing')}").get(_w("line")), "240")
        self.assertEqual(report["caption_bibliography_formatting"]["caption_paragraphs"], 3)
        self.assertEqual(report["caption_bibliography_formatting"]["bibliography_paragraphs"], 1)

    def test_tableless_document_still_normalises_and_audits(self):
        with tempfile.TemporaryDirectory() as temp:
            path = _write_minimal_docx(Path(temp) / "plain.docx", with_table=False)
            report = postprocess_docx(path)
            self.assertEqual(report["tables_processed"], 0)
            self.assertTrue(audit_docx(path)["ok"])


class MarkdownPrebuildNormalisationTests(unittest.TestCase):
    def _write_bibliography(self, path: Path, count: int = 8) -> Path:
        path.write_text(
            json.dumps([{"id": f"id{index}", "type": "article-journal"}
                        for index in range(1, count + 1)]),
            encoding="utf-8",
        )
        return path

    def test_duplicate_yaml_title_and_adjacent_citations_are_normalised(self):
        with tempfile.TemporaryDirectory() as temp:
            bibliography = self._write_bibliography(Path(temp) / "refs.csl.json")
            tick = chr(96)
            code_fence = tick * 3
            source = (
                "---\ntitle: Synthetic Manuscript\n---\n\n"
                "#  synthetic manuscript  \n\n"
                "Text [@a][@b] and [@c] [@d].\n"
                "Legacy [2][3][4], mixed [2]3[4]5 and [6]78, "
                "range [2–5], and list [2,3].\n"
                f"Inline code {tick}[6]{tick} and math $[7]$ stay untouched.\n"
                f"{code_fence}text\n[8]\n{code_fence}\n"
            )
            prepared = prepare_markdown_for_pandoc(
                source, csl_json_path=bibliography
            )
            self.assertNotIn("#  synthetic manuscript", prepared)
            self.assertIn("[@a; @b]", prepared)
            self.assertIn("[@c; @d]", prepared)
            self.assertIn("[@id2; @id3; @id4]", prepared)
            self.assertIn("[@id2; @id3; @id4; @id5]", prepared)
            self.assertIn(
                "mixed [@id2; @id3; @id4; @id5] and [@id6; @id7; @id8]",
                prepared,
            )
            self.assertIn("[@id6; @id7; @id8]", prepared)
            self.assertIn("[@id2; @id3]", prepared)
            self.assertIn(f"{tick}[6]{tick}", prepared)
            self.assertIn("$[7]$", prepared)
            display_math = (
                "Before display math.\n"
                + "$" * 2 + "\n"
                + "[9] + x = y\n"
                + "$" * 2 + "\n"
                + "After display math [1].\n"
            )
            display_prepared = prepare_markdown_for_pandoc(
                display_math, csl_json_path=bibliography
            )
            self.assertIn("[9] + x = y", display_prepared)
            self.assertIn("After display math [@id1].", display_prepared)
            self.assertIn(f"{code_fence}text\n[8]\n{code_fence}", prepared)

    def test_yaml_title_also_removes_standalone_bold_si_title(self):
        cases = (
            (
                "title: \"Supplementary Information.\"",
                "**  SUPPLEMENTARY Information  **",
            ),
            (
                "title: Main Manuscript.",
                "# main manuscript",
            ),
            (
                "title: Main Manuscript",
                "# Main Manuscript.",
            ),
        )
        for metadata, duplicate in cases:
            with self.subTest(duplicate=duplicate):
                source = f"---\n{metadata}\n---\n\n{duplicate}\n\nActual content.\n"
                prepared = prepare_markdown_for_pandoc(source)
                self.assertNotIn(duplicate, prepared)
                self.assertIn("Actual content.", prepared)

    def test_bracketed_and_bare_doi_citation_chains_are_merged_only_for_known_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            bibliography = Path(temp) / "doi-refs.csl.json"
            bibliography.write_text(
                json.dumps([
                    {"id": "10.1021/a", "type": "article-journal"},
                    {"id": "10.1016/b", "type": "article-journal"},
                    {"id": "10.1021/c", "type": "article-journal"},
                    {"id": "a", "type": "article-journal"},
                    {"id": "b", "type": "article-journal"},
                    {"id": "c", "type": "article-journal"},
                    {"id": "d", "type": "article-journal"},
                ]),
                encoding="utf-8",
            )
            tick = chr(96)
            source = (
                "Known DOI chain @10.1021/a @10.1016/b, @10.1021/c. "
                "Bracketed [@a], [@b] and [@c] [@d]. "
                f"Inline code {tick}@10.1021/a @10.1016/b{tick} stays literal. "
                "Unknown chain @10.1021/a @unknown/ref must stay unchanged.\n"
            )
            prepared = prepare_markdown_for_pandoc(
                source, csl_json_path=bibliography
            )
            self.assertIn(
                "[@10.1021/a; @10.1016/b; @10.1021/c]",
                prepared,
            )
            self.assertIn("[@a; @b]", prepared)
            self.assertIn("[@c; @d]", prepared)
            self.assertIn(
                f"Inline code {tick}@10.1021/a @10.1016/b{tick}",
                prepared,
            )
            self.assertIn(
                "Unknown chain @10.1021/a @unknown/ref must stay unchanged",
                prepared,
            )

    def test_references_anchor_precedes_acknowledgements_and_removes_any_bibliography_placeholder(self):
        with tempfile.TemporaryDirectory() as temp:
            bibliography = Path(temp) / "refs.csl.json"
            bibliography.write_text(
                json.dumps([{"id": "ref-a", "type": "article-journal"}]),
                encoding="utf-8",
            )
            source = (
                "Evidence [@ref-a].\n\n"
                "[AUTHOR INPUT REQUIRED: bibliography metadata pending]\n\n"
                "## Acknowledgements\n"
                "We thank the synthetic contributors.\n"
            )
            prepared = prepare_markdown_for_pandoc(
                source, csl_json_path=bibliography
            )
            self.assertLess(
                prepared.index("## References"),
                prepared.index("## Acknowledgements"),
            )
            self.assertIn("## References\n\n::: {#refs}\n:::", prepared)
            self.assertNotIn("AUTHOR INPUT REQUIRED: bibliography", prepared)
            self.assertEqual(prepared.count("::: {#refs}"), 1)

    def test_invalid_numeric_citation_index_is_left_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            bibliography = self._write_bibliography(Path(temp) / "refs.csl.json", 2)
            prepared = prepare_markdown_for_pandoc(
                "Text [1] and out-of-range [2–4].\n",
                csl_json_path=bibliography,
            )
            self.assertIn("[@id1]", prepared)
            self.assertIn("[2–4]", prepared)

    def test_references_anchor_hint_and_empty_tail_heading(self):
        source = (
            "Text citing a source.\n\n"
            "## References\n\n"
            "[AUTHOR INPUT REQUIRED: bibliography will be inserted here]\n\n"
            "## Figure Captions\n"
        )
        prepared = prepare_markdown_for_pandoc(source)
        self.assertIn("## References\n\n::: {#refs}\n:::", prepared)
        self.assertNotIn("AUTHOR INPUT REQUIRED", prepared)
        self.assertNotIn("Figure Captions", prepared)
        self.assertTrue(prepared.rstrip().endswith(":::"))

    def test_existing_refs_anchor_is_not_duplicated(self):
        source = "## References\n\n::: {#refs}\n:::\n"
        prepared = prepare_markdown_for_pandoc(source)
        self.assertEqual(prepared.count("::: {#refs}"), 1)

    def test_missing_references_heading_is_added_for_live_citations(self):
        with tempfile.TemporaryDirectory() as temp:
            bibliography = self._write_bibliography(Path(temp) / "refs.csl.json", 2)
            prepared = prepare_markdown_for_pandoc(
                "A cited statement [@id1].\n",
                csl_json_path=bibliography,
            )
            self.assertIn("## References\n\n::: {#refs}\n:::", prepared)
            self.assertEqual(prepared.count("::: {#refs}"), 1)

    def test_existing_refs_anchor_without_heading_gets_heading(self):
        with tempfile.TemporaryDirectory() as temp:
            bibliography = self._write_bibliography(Path(temp) / "refs.csl.json", 1)
            prepared = prepare_markdown_for_pandoc(
                "A cited statement [@id1].\n\n::: {#refs}\n:::\n",
                csl_json_path=bibliography,
            )
            self.assertIn("## References\n\n::: {#refs}", prepared)
            self.assertEqual(prepared.count("::: {#refs}"), 1)

    def test_no_missing_references_heading_without_live_citation(self):
        with tempfile.TemporaryDirectory() as temp:
            bibliography = self._write_bibliography(Path(temp) / "refs.csl.json", 1)
            prepared = prepare_markdown_for_pandoc(
                "Plain text only.\n",
                csl_json_path=bibliography,
            )
            self.assertNotIn("## References", prepared)

    def test_pipe_table_integer_columns_and_empty_tail_rows(self):
        source = (
            "| Sample | Condition | Count | Ratio |\n"
            "| --- | --- | ---: | ---: |\n"
            "| A | fresh | 903636.0 | 2.5 |\n"
            "| C | internal blank |  |  |\n"
            "| B | aged | 10.0 | 3.0 |\n"
            "| D | trailing blank |  |  |\n"
        )
        prepared = prepare_markdown_for_pandoc(source)
        self.assertIn("| A | fresh | 903636 | 2.5 |", prepared)
        self.assertIn("| B | aged | 10 | 3.0 |", prepared)
        self.assertIn("| C | internal blank |", prepared)
        self.assertNotIn("| D | trailing blank |", prepared)

    def test_build_uses_temporary_normalised_markdown_and_preserves_source_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            manuscript = Path(temp) / "manuscript.md"
            bibliography = Path(temp) / "refs.csl.json"
            bibliography.write_text(
                json.dumps([{"id": "synthetic-1", "type": "article-journal"}]),
                encoding="utf-8",
            )
            reference = build_reference_docx(Path(temp) / "reference.docx")
            manuscript.write_text(
                "---\ntitle: Synthetic manuscript\n---\n\n"
                "# Synthetic manuscript\n\nBody text.\n",
                encoding="utf-8",
            )
            original = manuscript.read_bytes()
            output = Path(temp) / "out.docx"
            captured = {}

            def fake_run(command, **kwargs):
                captured["markdown_path"] = next(
                    Path(argument) for argument in command
                    if isinstance(argument, str) and argument.endswith(".md")
                )
                captured["markdown"] = captured["markdown_path"].read_text(
                    encoding="utf-8"
                )
                _write_minimal_docx(output, with_table=False)
                return SimpleNamespace(stdout="built", stderr="")

            with (
                mock.patch("smaf.manuscript.docx_builder.find_pandoc", return_value="pandoc"),
                mock.patch("smaf.manuscript.docx_builder.subprocess.run", side_effect=fake_run),
                mock.patch("smaf.manuscript.docx_builder.shutil.which", return_value=None),
            ):
                report = build_docx(
                    manuscript, output, csl_json_path=bibliography,
                    reference_doc=reference, run_audit=False,
                )

            self.assertNotEqual(captured["markdown_path"], manuscript)
            self.assertEqual(captured["markdown_path"].parent, manuscript.parent)
            self.assertNotIn("# Synthetic manuscript", captured["markdown"])
            self.assertFalse(captured["markdown_path"].exists())
            self.assertEqual(manuscript.read_bytes(), original)
            self.assertEqual(report["status"], "PASS")


class BuiltinCslStyleTests(unittest.TestCase):
    CSL_NS = {"c": "http://purl.org/net/xbiblio/csl"}

    def _root(self, name: str):
        source = (CSL_DIR / name).read_text(encoding="utf-8")
        self.assertNotIn("\\t", source)
        root = ET.fromstring(source)
        namespace = self.CSL_NS["c"]
        self.assertEqual(root.tag, f"{{{namespace}}}style")
        return root

    def test_bundled_styles_are_well_formed_and_use_numeric_collapse(self):
        for style in ("nature.csl", "angew.csl", "jacs.csl"):
            with self.subTest(style=style):
                root = self._root(style)
                citation = root.find("c:citation", self.CSL_NS)
                self.assertIsNotNone(citation)
                self.assertEqual(citation.get("collapse"), "citation-number")
                self.assertIn(citation.get("after-collapse-delimiter"), (",", ", "))
                self.assertIn(citation.get("cite-group-delimiter"), (",", ", "))
                layout = citation.find("c:layout", self.CSL_NS)
                self.assertIsNotNone(layout)
                self.assertIn(layout.get("delimiter"), (",", ", "))
                journal_macro = root.find("c:macro[@name='container-title']", self.CSL_NS)
                if journal_macro is None:
                    journal_macro = root.find("c:macro[@name='journal-title']", self.CSL_NS)
                self.assertIsNotNone(journal_macro)
                self.assertIsNotNone(
                    journal_macro.find(".//c:text[@variable='container-title-short']", self.CSL_NS)
                )
                fallback = journal_macro.find(".//c:text[@variable='container-title']", self.CSL_NS)
                self.assertIsNotNone(fallback)
                self.assertIsNone(fallback.get("form"))
                locale = root.find(
                    "c:locale[@xml:lang='en']",
                    {**self.CSL_NS, "xml": "http://www.w3.org/XML/1998/namespace"},
                )
                self.assertIsNotNone(locale)
                range_term = locale.find(
                    "c:terms/c:term[@name='citation-range-delimiter']", self.CSL_NS
                )
                self.assertIsNotNone(range_term)
                self.assertEqual(range_term.text, "–")
                source_style = Path(__file__).resolve().parents[1] / "src" / "smaf" / "csl" / style
                self.assertEqual(source_style.read_bytes(), (CSL_DIR / style).read_bytes())

    def test_nature_volume_and_author_truncation_match_official_style(self):
        root = self._root("nature.csl")
        bibliography = root.find("c:bibliography", self.CSL_NS)
        self.assertEqual(bibliography.get("et-al-min"), "6")
        self.assertEqual(bibliography.get("et-al-use-first"), "1")
        volume = root.find(
            "c:macro[@name='volume']/c:choose/c:if/c:text[@variable='volume']", self.CSL_NS
        )
        self.assertIsNotNone(volume)
        self.assertEqual(volume.get("font-weight"), "bold")

    def test_anew_and_jacs_keep_page_range_and_typography_rules(self):
        angew = self._root("angew.csl")
        jacs = self._root("jacs.csl")
        self.assertEqual(angew.get("page-range-format"), "expanded")
        self.assertEqual(jacs.get("page-range-format"), "expanded")
        angew_journal = angew.find("c:macro[@name='container-title']", self.CSL_NS)
        self.assertIsNotNone(
            angew_journal.find(".//c:text[@variable='container-title-short']", self.CSL_NS)
        )
        jacs_journal = jacs.find("c:macro[@name='journal-title']", self.CSL_NS)
        self.assertIsNotNone(
            jacs_journal.find(".//c:text[@variable='container-title-short']", self.CSL_NS)
        )
        issued = jacs.find(".//c:text[@macro='issued'][@font-weight='bold']", self.CSL_NS)
        volume = jacs.find(".//c:text[@variable='volume'][@font-style='italic']", self.CSL_NS)
        self.assertIsNotNone(issued)
        self.assertIsNotNone(volume)

    @unittest.skipUnless(shutil.which("pandoc"), "Pandoc is not installed in this environment")
    def test_pandoc_citeproc_collapses_ranges_and_separates_nonconsecutive_numbers(self):
        references = [
            {
                "id": f"r{index}",
                "type": "article-journal",
                "author": [{"family": "Example", "given": "A."}],
                "title": f"Synthetic source {index}",
                "container-title": "Journal of Synthetic Tests",
                "container-title-short": "J. Synth. Tests",
                "issued": {"date-parts": [[2024]]},
                "volume": "12",
                "page": f"{index * 10}-{index * 10 + 4}",
            }
            for index in range(1, 6)
        ]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bibliography = root / "refs.json"
            markdown = root / "paper.md"
            bibliography.write_text(json.dumps(references), encoding="utf-8")
            markdown.write_text(
                "First [@r1]. Consecutive [@r2; @r3; @r4; @r5]. "
                "Nonconsecutive [@r1; @r3].\n",
                encoding="utf-8",
            )
            superscript = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
            for style in ("nature.csl", "angew.csl", "jacs.csl"):
                with self.subTest(style=style):
                    completed = subprocess.run(
                        [
                            shutil.which("pandoc"),
                            "--from=markdown",
                            "--to=plain",
                            "--citeproc",
                            f"--csl={CSL_DIR / style}",
                            f"--bibliography={bibliography}",
                            str(markdown),
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                    rendered = completed.stdout.translate(superscript)
                    self.assertIn("2–5", rendered)
                    self.assertRegex(rendered, r"1,\s*3")


class PandocBuildTests(unittest.TestCase):
    def _inputs(self, temp: str) -> tuple[Path, Path, Path]:
        root = Path(temp)
        manuscript = root / "manuscript.md"
        manuscript.write_text(
            "---\ntitle: Synthetic manuscript\n---\n\nSynthetic body text.\n",
            encoding="utf-8",
        )
        bibliography = root / "references.csl.json"
        bibliography.write_text(
            json.dumps([{
                "id": "synthetic-1", "type": "article-journal",
                "title": "A synthetic reference", "author": [{"family": "Example", "given": "A."}],
                "container-title": "Journal of Examples", "issued": {"date-parts": [[2024]]},
            }]),
            encoding="utf-8",
        )
        reference = build_reference_docx(root / "reference.docx")
        return manuscript, bibliography, reference

    def test_pandoc_arguments_include_citeproc_bibliography_and_csl(self):
        with tempfile.TemporaryDirectory() as temp:
            manuscript, bibliography, reference = self._inputs(temp)
            output = Path(temp) / "out.docx"

            def fake_run(command, **kwargs):
                _write_minimal_docx(output, with_table=False)
                return SimpleNamespace(stdout="built", stderr="")

            with (
                mock.patch("smaf.manuscript.docx_builder.find_pandoc", return_value="pandoc"),
                mock.patch("smaf.manuscript.docx_builder.subprocess.run", side_effect=fake_run),
                mock.patch("smaf.manuscript.docx_builder.shutil.which", return_value=None),
            ):
                report = build_docx(
                    manuscript, output, csl_json_path=bibliography,
                    journal="angew", reference_doc=reference, preview_dir=Path(temp) / "preview",
                )
            command = report["command"]
            self.assertEqual(command[0], "pandoc")
            self.assertIn("--from=markdown+yaml_metadata_block+tex_math_dollars+pipe_tables+subscript+superscript", command)
            self.assertIn("--to=docx", command)
            self.assertIn("--citeproc", command)
            self.assertIn(f"--bibliography={bibliography}", command)
            self.assertIn(f"--csl={CSL_DIR / 'angew.csl'}", command)
            self.assertIn(f"--reference-doc={reference}", command)
            self.assertEqual(report["preview"], "SKIPPED_NO_RENDERER")
            self.assertTrue(report["audit"]["ok"])
            self.assertEqual(report["status"], "PASS")

    def test_no_bibliography_omits_citeproc(self):
        with tempfile.TemporaryDirectory() as temp:
            manuscript, _, reference = self._inputs(temp)
            output = Path(temp) / "out.docx"

            def fake_run(command, **kwargs):
                _write_minimal_docx(output, with_table=False)
                return SimpleNamespace(stdout="", stderr="")

            with (
                mock.patch("smaf.manuscript.docx_builder.find_pandoc", return_value="pandoc"),
                mock.patch("smaf.manuscript.docx_builder.subprocess.run", side_effect=fake_run),
            ):
                report = build_docx(manuscript, output, reference_doc=reference, run_audit=False)
            self.assertNotIn("--citeproc", report["command"])
            self.assertNotIn("--csl", " ".join(report["command"]))
            self.assertEqual(report["status"], "PASS")

    def test_custom_csl_without_bibliography_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as temp:
            manuscript, _, reference = self._inputs(temp)
            custom_csl = Path(temp) / "custom.csl"
            custom_csl.write_text((CSL_DIR / "nature.csl").read_text(encoding="utf-8"), encoding="utf-8")
            output = Path(temp) / "out.docx"

            def fake_run(command, **kwargs):
                _write_minimal_docx(output, with_table=False)
                return SimpleNamespace(stdout="", stderr="")

            with (
                mock.patch("smaf.manuscript.docx_builder.find_pandoc", return_value="pandoc"),
                mock.patch("smaf.manuscript.docx_builder.subprocess.run", side_effect=fake_run),
            ):
                report = build_docx(
                    manuscript, output, csl_path=custom_csl,
                    reference_doc=reference, run_audit=False,
                )
            self.assertIn("--citeproc", report["command"])
            self.assertIn(f"--csl={custom_csl}", report["command"])
            self.assertFalse(any(arg.startswith("--bibliography=") for arg in report["command"]))

    def test_custom_official_csl_path_is_used(self):
        with tempfile.TemporaryDirectory() as temp:
            manuscript, bibliography, reference = self._inputs(temp)
            custom_csl = Path(temp) / "custom.csl"
            custom_csl.write_text((CSL_DIR / "nature.csl").read_text(encoding="utf-8"), encoding="utf-8")
            output = Path(temp) / "out.docx"

            def fake_run(command, **kwargs):
                _write_minimal_docx(output, with_table=False)
                return SimpleNamespace(stdout="", stderr="")

            with (
                mock.patch("smaf.manuscript.docx_builder.find_pandoc", return_value="pandoc"),
                mock.patch("smaf.manuscript.docx_builder.subprocess.run", side_effect=fake_run),
            ):
                report = build_docx(
                    manuscript, output, csl_json_path=bibliography, csl_path=custom_csl,
                    reference_doc=reference, run_audit=False,
                )
            self.assertIn(f"--csl={custom_csl}", report["command"])

class CslStyleTests(unittest.TestCase):
    def test_builtin_csl_styles_are_xml_and_declared_as_102(self):
        for name in ("nature", "angew", "jacs"):
            with self.subTest(style=name):
                root = ET.parse(CSL_DIR / f"{name}.csl").getroot()
                self.assertEqual(root.tag, "{http://purl.org/net/xbiblio/csl}style")
                self.assertEqual(root.attrib["version"], "1.0")
                citation = root.find("{http://purl.org/net/xbiblio/csl}citation")
                self.assertEqual(citation.attrib["collapse"], "citation-number")
                layout = citation.find("{http://purl.org/net/xbiblio/csl}layout")
                expected_alignment = "baseline" if name == "angew" else "sup"
                self.assertEqual(layout.attrib["vertical-align"], expected_alignment)

    def test_angew_has_upright_bracketed_number_and_journal_year_volume_emphasis(self):
        root = ET.parse(CSL_DIR / "angew.csl").getroot()
        namespace = "{http://purl.org/net/xbiblio/csl}"
        citation_layout = root.find(f".//{namespace}citation/{namespace}layout")
        self.assertEqual(citation_layout.get("vertical-align"), "baseline")
        self.assertEqual(citation_layout.get("prefix"), "[")
        self.assertEqual(citation_layout.get("suffix"), "]")
        number = root.find(f".//{namespace}bibliography/{namespace}layout/{namespace}text")
        self.assertEqual(number.attrib["prefix"], "[")
        self.assertEqual(number.attrib["suffix"], "] ")
        self.assertIsNone(number.get("font-style"))
        journal_macro = root.find(f".//{namespace}macro[@name='container-title']")
        journal = journal_macro.find(f".//{namespace}text[@variable='container-title-short']")
        volume = root.find(f".//{namespace}bibliography/{namespace}layout//{namespace}text[@variable='volume']")
        year = root.find(f".//{namespace}macro[@name='year-date']//{namespace}date-part[@name='year']")
        self.assertEqual(journal.get("font-style"), "italic")
        self.assertEqual(volume.get("font-style"), "italic")
        self.assertEqual(year.get("font-weight"), "bold")
        self.assertIn("–", "".join(node.text or "" for node in root.iter()))

class OptionalPandocSmokeTest(unittest.TestCase):
    def test_real_pandoc_compile_when_binary_is_available(self):
        try:
            find_pandoc()
        except RuntimeError:
            self.skipTest("Pandoc is not installed in this test environment")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manuscript = root / "smoke.md"
            manuscript.write_text("A synthetic Pandoc smoke test.\n", encoding="utf-8")
            output = root / "smoke.docx"
            report = build_docx(manuscript, output, run_audit=False)
            self.assertTrue(output.is_file())
            self.assertEqual(report["status"], "PASS")

if __name__ == "__main__":
    unittest.main()


class ArialAlignmentAndStyleTests(unittest.TestCase):
    def _style_map(self, styles):
        return {
            style.get(_w("styleId")): style
            for style in styles.iter(_w("style"))
        }

    def test_reference_template_has_pandoc_styles_and_exact_arial_hierarchy(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build_reference_docx(Path(temp) / "reference.docx")
            with zipfile.ZipFile(path) as archive:
                styles = ET.fromstring(archive.read("word/styles.xml"))
            by_id = self._style_map(styles)
            expected_ids = {
                "Normal", "Title", "Heading1", "Heading2", "Heading3",
                "BodyText", "FirstParagraph", "Compact", "Caption",
                "ImageCaption", "Bibliography",
            }
            self.assertTrue(expected_ids.issubset(by_id))
            inherited_ids = {
                "BodyText", "FirstParagraph", "Compact",
                "Caption", "ImageCaption", "Bibliography",
            }
            for style_id in expected_ids:
                style = by_id[style_id]
                fonts = style.find(f".//{_w('rFonts')}")
                self.assertIsNotNone(fonts, style_id)
                for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
                    self.assertEqual(fonts.get(_w(attribute)), "Arial", style_id)
                self.assertFalse(any(name.endswith("Theme") or name.endswith("theme") for name in fonts.attrib))
            for style_id in inherited_ids:
                self.assertEqual(by_id[style_id].find(_w("basedOn")).get(_w("val")), "Normal")

            def size(style_id):
                return by_id[style_id].find(f".//{_w('sz')}").get(_w("val"))

            def alignment(style_id):
                return by_id[style_id].find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val"))

            self.assertEqual(size("Title"), "28")
            self.assertEqual(alignment("Title"), "center")
            self.assertIsNotNone(by_id["Title"].find(f".//{_w('b')}"))
            self.assertEqual(size("Heading1"), "24")
            self.assertEqual(alignment("Heading1"), "left")
            self.assertIsNotNone(by_id["Heading1"].find(f".//{_w('b')}"))
            self.assertEqual(size("Heading2"), "22")
            self.assertIsNotNone(by_id["Heading2"].find(f".//{_w('b')}"))
            self.assertEqual(size("Heading3"), "22")
            self.assertIsNotNone(by_id["Heading3"].find(f".//{_w('b')}"))
            self.assertIsNotNone(by_id["Heading3"].find(f".//{_w('i')}"))
            for style_id in ("Normal", "BodyText", "FirstParagraph", "Compact"):
                self.assertEqual(size(style_id), "22")
                self.assertEqual(alignment(style_id), "both")
                spacing = by_id[style_id].find(f"./{_w('pPr')}/{_w('spacing')}")
                self.assertEqual(spacing.get(_w("line")), "360")
                self.assertEqual(spacing.get(_w("after")), "120")
            for style_id in ("Caption", "ImageCaption"):
                self.assertEqual(size(style_id), "22")
                self.assertEqual(alignment(style_id), "both")
                self.assertEqual(by_id[style_id].find(f"./{_w('pPr')}/{_w('spacing')}").get(_w("line")), "240")
            self.assertEqual(size("Bibliography"), "20")
            self.assertEqual(alignment("Bibliography"), "left")
            self.assertIsNone(by_id["Bibliography"].find(f".//{_w('b')}"))
            self.assertIsNone(by_id["Bibliography"].find(f".//{_w('i')}"))

    def test_postprocess_strips_theme_fonts_and_enforces_title_body_and_caption_alignment(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "alignment.docx"
            document = (
                f'<w:document xmlns:w="{W_NS}" xmlns:m="{M_NS}"><w:body>'
                '<w:p><w:pPr><w:pStyle w:val="Title"/><w:jc w:val="left"/></w:pPr>'
                '<w:r><w:rPr><w:rFonts w:asciiTheme="minorHAnsi" w:hAnsiTheme="minorHAnsi" '
                'w:eastAsiaTheme="minorEastAsia" w:cstheme="minorBidi"/><w:b/><w:i/></w:rPr>'
                '<w:t>Manuscript title</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="BodyText"/><w:jc w:val="left"/></w:pPr>'
                '<w:r><w:rPr><w:rFonts w:asciiTheme="minorHAnsi"/></w:rPr><w:t>Body paragraph</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr><w:r><w:t>Figure 1. Caption text.</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>Unstyled body paragraph.</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr><w:r><w:t>Fig. 2. A second caption.</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr><w:r><w:t>Table 1. A table caption.</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/><w:jc w:val="center"/></w:pPr><w:r><w:t>Heading remains centered.</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Bibliography"/><w:jc w:val="left"/></w:pPr>'
                '<w:r><w:rPr><w:b/><w:i/></w:rPr><w:t>Reference entry</w:t></w:r></w:p>'
                '<w:tbl><w:tr><w:tc><w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
                '<w:r><w:t>Table cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                + MATH_XML.decode("utf-8") +
                '</w:body></w:document>'
            )
            styles = (
                f'<w:styles xmlns:w="{W_NS}">'
                '<w:style w:type="paragraph" w:styleId="Normal"><w:rPr>'
                '<w:rFonts w:asciiTheme="minorHAnsi" w:hAnsiTheme="minorHAnsi"/>'
                '<w:sz w:val="22"/></w:rPr><w:pPr><w:spacing w:line="360"/></w:pPr></w:style>'
                '<w:style w:type="paragraph" w:styleId="Title"><w:pPr><w:jc w:val="left"/></w:pPr>'
                '<w:rPr><w:rFonts w:eastAsiaTheme="minorEastAsia"/></w:rPr></w:style>'
                '</w:styles>'
            )
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("word/document.xml", document)
                archive.writestr("word/styles.xml", styles)
            report = postprocess_docx(path)
            with zipfile.ZipFile(path) as archive:
                document_bytes = archive.read("word/document.xml")
                document_root = ET.fromstring(document_bytes)
                styles_root = ET.fromstring(archive.read("word/styles.xml"))
            self.assertIn(MATH_XML, document_bytes)
            for root in (document_root, styles_root):
                for fonts in root.iter(_w("rFonts")):
                    self.assertEqual(
                        [fonts.get(_w(name)) for name in ("ascii", "hAnsi", "eastAsia", "cs")],
                        ["Arial", "Arial", "Arial", "Arial"],
                    )
                    self.assertFalse(any(name.endswith("Theme") or name.endswith("theme") for name in fonts.attrib))
            paragraphs = document_root.find(_w("body")).findall(_w("p"))
            def pstyle(paragraph):
                ppr = paragraph.find(_w("pPr"))
                style = ppr.find(_w("pStyle")) if ppr is not None else None
                return style.get(_w("val")) if style is not None else ""
            def align(paragraph):
                return paragraph.find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val"))
            by_style = {pstyle(p): p for p in paragraphs if pstyle(p)}
            self.assertEqual(align(by_style["Title"]), "center")
            self.assertEqual(align(by_style["BodyText"]), "both")
            self.assertEqual(align(by_style["Normal"]), "both")
            self.assertEqual(
                align(next(p for p in paragraphs if "Fig. 2." in "".join(t.text or "" for t in p.iter(_w("t"))))),
                "both",
            )
            self.assertEqual(
                align(next(p for p in paragraphs if "Table 1." in "".join(t.text or "" for t in p.iter(_w("t"))))),
                "both",
            )
            self.assertEqual(
                align(next(p for p in paragraphs if "Heading remains centered." in "".join(t.text or "" for t in p.iter(_w("t"))))),
                "center",
            )
            plain = next(p for p in paragraphs if not pstyle(p) and "Unstyled" in "".join(t.text or "" for t in p.iter(_w("t"))))
            self.assertEqual(align(plain), "both")
            self.assertEqual(align(by_style["Bibliography"]), "left")
            table_paragraph = next(document_root.iter(_w("tbl"))).find(f".//{_w('p')}")
            self.assertEqual(align(table_paragraph), "center")
            title_run = next(by_style["Title"].iter(_w("r")))
            self.assertIsNotNone(title_run.find(f"./{_w('rPr')}/{_w('b')}"))
            self.assertIsNotNone(title_run.find(f"./{_w('rPr')}/{_w('i')}"))
            bibliography_run = next(by_style["Bibliography"].iter(_w("r")))
            self.assertIsNotNone(bibliography_run.find(f"./{_w('rPr')}/{_w('b')}"))
            self.assertIsNotNone(bibliography_run.find(f"./{_w('rPr')}/{_w('i')}"))
            self.assertEqual(report["math_blocks_preserved_verbatim"], 1)
            self.assertTrue(audit_docx_typography(path)["ok"])

    def test_title_heading_font_sizes_are_accepted_by_default_typography_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sizes.docx"
            document = (
                f'<w:document xmlns:w="{W_NS}"><w:body>'
                + "".join(
                    f'<w:p><w:pPr><w:spacing w:line="{line}"/></w:pPr>'
                    f'<w:r><w:rPr><w:sz w:val="{size}"/></w:rPr>'
                    f'<w:t>Size {size}</w:t></w:r></w:p>'
                    for size in (18, 19, 20, 22, 24, 28)
                    for line in ({18: 240, 19: 276, 20: 360, 22: 360, 24: 360, 28: 360}[size],)
                )
                + '</w:body></w:document>'
            )
            styles = (
                f'<w:styles xmlns:w="{W_NS}"><w:style w:type="paragraph" '
                'w:styleId="Normal"><w:rPr><w:sz w:val="22"/></w:rPr>'
                '<w:pPr><w:spacing w:line="360"/></w:pPr></w:style></w:styles>'
            )
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("word/document.xml", document)
                archive.writestr("word/styles.xml", styles)
            report = audit_docx_typography(path)
            self.assertTrue(report["ok"], report)
            self.assertEqual(report["sizes_half_points"], [18, 19, 20, 22, 24, 28])
            self.assertEqual(report["line_spacings"], [240, 276, 360])


class FigureCaptionSectionDedupTests(unittest.TestCase):
    def test_trailing_figure_captions_section_is_removed_when_inline_caption_already_exists(self):
        source = (
            "## Results\n\n"
            "![Overview](figures/figure1.png)\n\n"
            "Figure 1. The inline figure caption.\n\n"
            "## Figure Captions\n\n"
            "Figure 1. The inline figure caption.\n"
        )
        prepared = prepare_markdown_for_pandoc(source)
        self.assertNotIn("## Figure Captions", prepared)
        self.assertEqual(prepared.count("Figure 1."), 1)
        self.assertIn("![Overview](figures/figure1.png)", prepared)

    def test_caption_section_followed_by_references_is_removed_and_unicode_caption_wins(self):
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
        self.assertIn("Figure 1. The β3 response and ΔG decrease from −0.5 V.", prepared)
        self.assertNotIn("beta3", prepared)
        self.assertEqual(prepared.count("Figure 1."), 1)

    def test_caption_section_is_retained_without_matching_embedded_image_and_caption(self):
        source = (
            "## Results\n\n"
            "Figure 1. An inline caption without an embedded image.\n\n"
            "## Figure Captions\n\n"
            "Figure 1. An inline caption without an embedded image.\n"
        )
        self.assertIn("## Figure Captions", prepare_markdown_for_pandoc(source))

    def test_caption_section_is_removed_when_figure_numbers_match_even_if_text_differs(self):
        source = (
            "## Results\n\n"
            "![Overview](figures/figure1.png)\n\n"
            "Figure 1. Inline caption.\n\n"
            "## Figure Captions\n\n"
            "Figure 1. A different canonical caption.\n"
        )
        prepared = prepare_markdown_for_pandoc(source)
        self.assertNotIn("## Figure Captions", prepared)
        self.assertIn("Figure 1. Inline caption.", prepared)
        self.assertEqual(prepared.count("Figure 1."), 1)




class FigureThemeAndInsertRegressionTests(unittest.TestCase):
    A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"

    def test_theme_fonts_and_missing_style_rfonts_are_pinned_to_arial(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "theme-fonts.docx"
            document = (
                f'<w:document xmlns:w="{W_NS}"><w:body>'
                '<w:p><w:pPr><w:pStyle w:val="Abstract"/></w:pPr><w:r><w:t>Abstract text</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="SMAFFigureCaption"/></w:pPr><w:r><w:t>Figure 1. Caption</w:t></w:r></w:p>'
                '<w:p><w:r><w:drawing/></w:r></w:p>'
                '</w:body></w:document>'
            )
            styles = (
                f'<w:styles xmlns:w="{W_NS}">'
                '<w:docDefaults><w:pPrDefault><w:pPr/></w:pPrDefault></w:docDefaults>'
                '<w:style w:type="paragraph" w:styleId="Abstract"><w:name w:val="Abstract"/></w:style>'
                '<w:style w:type="paragraph" w:styleId="SMAFFigureCaption"><w:name w:val="SMAF Figure Caption"/></w:style>'
                '<w:style w:type="character" w:styleId="Emphasis"><w:name w:val="Emphasis"/></w:style>'
                '<w:style w:type="paragraph" w:styleId="Title"><w:pPr><w:jc w:val="left"/></w:pPr></w:style>'
                '<w:style w:type="paragraph" w:styleId="Heading1"><w:pPr><w:jc w:val="center"/></w:pPr></w:style>'
                '<w:style w:type="paragraph" w:styleId="Bibliography"><w:pPr><w:jc w:val="left"/></w:pPr></w:style>'
                '</w:styles>'
            )
            theme = (
                f'<a:theme xmlns:a="{self.A_NS}" name="Office Theme"><a:themeElements>'
                '<a:fontScheme name="Office"><a:majorFont>'
                '<a:latin typeface="Aptos"/><a:ea typeface="Calibri"/><a:cs typeface="Aptos Display"/>'
                '</a:majorFont><a:minorFont><a:latin typeface="Calibri"/>'
                '<a:ea typeface=""/><a:cs typeface="Arial"/></a:minorFont></a:fontScheme>'
                '</a:themeElements></a:theme>'
            )
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("word/document.xml", document)
                archive.writestr("word/styles.xml", styles)
                archive.writestr("word/theme/theme1.xml", theme)

            postprocess_docx(path)

            with zipfile.ZipFile(path) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
                styles_root = ET.fromstring(archive.read("word/styles.xml"))
                theme_bytes = archive.read("word/theme/theme1.xml")
                theme_root = ET.fromstring(theme_bytes)

            self.assertNotIn(b"Aptos", theme_bytes)
            self.assertNotIn(b"Calibri", theme_bytes)
            for node in theme_root.iter():
                if node.tag in {
                    f"{{{self.A_NS}}}latin", f"{{{self.A_NS}}}ea", f"{{{self.A_NS}}}cs"
                } and node.get("typeface"):
                    self.assertEqual(node.get("typeface"), "Arial")

            defaults = styles_root.find(f"./{_w('docDefaults')}/{_w('rPrDefault')}/{_w('rPr')}")
            self.assertIsNotNone(defaults)
            self.assertEqual(
                [defaults.find(_w("rFonts")).get(_w(name)) for name in ("ascii", "hAnsi", "eastAsia", "cs")],
                ["Arial"] * 4,
            )
            for style in styles_root.iter(_w("style")):
                if style.get(_w("type")) in {"paragraph", "character"}:
                    fonts = style.find(f"./{_w('rPr')}/{_w('rFonts')}")
                    self.assertIsNotNone(fonts, style.get(_w("styleId")))
                    self.assertEqual(
                        [fonts.get(_w(name)) for name in ("ascii", "hAnsi", "eastAsia", "cs")],
                        ["Arial"] * 4,
                    )

            paragraphs = document_root.find(_w("body")).findall(_w("p"))
            def paragraph_alignment(paragraph):
                return paragraph.find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val"))
            self.assertEqual(paragraph_alignment(paragraphs[0]), "both")
            self.assertEqual(paragraph_alignment(paragraphs[1]), "both")
            self.assertEqual(paragraph_alignment(paragraphs[2]), "center")
            styles_by_id = {s.get(_w("styleId")): s for s in styles_root.iter(_w("style"))}
            self.assertEqual(styles_by_id["Title"].find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "center")
            self.assertEqual(styles_by_id["Heading1"].find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "center")
            self.assertEqual(styles_by_id["Bibliography"].find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "left")

    def test_docx_figure_captions_upgrade_unicode_then_remove_duplicate_section(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "build-then-insert.docx"
            document = (
                f'<w:document xmlns:w="{W_NS}"><w:body>'
                '<w:p><w:r><w:drawing/></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="SMAFFigureCaption"/></w:pPr>'
                '<w:r><w:rPr><w:b/></w:rPr><w:t>Figure 1. </w:t></w:r>'
                '<w:r><w:t>The beta3 intermediate shifts DeltaG by -0.5 V.</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Figure Captions</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="SMAFFigureCaption"/></w:pPr><w:r>'
                '<w:t>Figure 1. The β3 intermediate shifts ΔG by −0.5 V.</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>References</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>[1] A preserved reference entry.</w:t></w:r></w:p>'
                '</w:body></w:document>'
            )
            styles = (
                f'<w:styles xmlns:w="{W_NS}"><w:docDefaults><w:rPrDefault><w:rPr/></w:rPrDefault></w:docDefaults>'
                '<w:style w:type="paragraph" w:styleId="Normal"><w:rPr/><w:pPr/></w:style>'
                '<w:style w:type="paragraph" w:styleId="SMAFFigureCaption"><w:rPr/><w:pPr/></w:style>'
                '<w:style w:type="paragraph" w:styleId="Heading1"><w:rPr/><w:pPr/></w:style>'
                '</w:styles>'
            )
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("word/document.xml", document)
                archive.writestr("word/styles.xml", styles)

            report = postprocess_docx(path)
            with zipfile.ZipFile(path) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
            body = document_root.find(_w("body"))
            all_text = "".join(node.text or "" for node in body.iter(_w("t")))
            paragraphs = body.findall(_w("p"))
            inline = next(p for p in paragraphs if "Figure 1." in "".join(t.text or "" for t in p.iter(_w("t"))))
            inline_text = "".join(node.text or "" for node in inline.iter(_w("t")))
            self.assertIn("β3", inline_text)
            self.assertIn("ΔG", inline_text)
            self.assertIn("−0.5 V", inline_text)
            self.assertNotIn("beta3", all_text)
            self.assertNotIn("Figure Captions", all_text)
            self.assertIn("References", all_text)
            self.assertIn("A preserved reference entry", all_text)
            self.assertEqual(report["figure_caption_deduplication"]["inline_captions_upgraded"], 1)
            self.assertEqual(report["figure_caption_deduplication"]["duplicate_captions_removed"], 1)
            self.assertEqual(report["figure_caption_deduplication"]["sections_removed"], 1)
            ppr = inline.find(_w("pPr"))
            self.assertEqual(ppr.find(_w("pStyle")).get(_w("val")), "SMAFFigureCaption")

    def test_insert_figure_postprocesses_caption_as_arial_11pt_single_line_justified_black(self):
        try:
            from docx import Document
        except ImportError:
            self.skipTest("python-docx is not installed in this environment")
        import base64
        from smaf.manuscript import formatting as formatting_module

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source.docx"
            image = root / "figure.png"
            qc = root / "qc.json"
            output = root / "inserted.docx"
            image.write_bytes(base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/F/8AAAAASUVORK5CYII="
            ))
            doc = Document()
            formatting_module._configure_styles(doc)
            doc.add_paragraph("The electrochemical response is shown in Figure 1.")
            doc.save(source)
            qc.write_text(json.dumps({"status": "PASS"}), encoding="utf-8")

            formatting_module.insert_figure_after_first_citation(
                source, image, 1, "The β3 intermediate shifts ΔG by −0.5 V.", qc, output,
            )
            self.assertTrue(output.is_file())
            with zipfile.ZipFile(output) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
                styles_root = ET.fromstring(archive.read("word/styles.xml"))
                theme_bytes = archive.read("word/theme/theme1.xml")
                theme_root = ET.fromstring(theme_bytes)

            body = document_root.find(_w("body"))
            caption = next(
                p for p in body.findall(_w("p"))
                if "".join(t.text or "" for t in p.iter(_w("t"))).startswith("Figure 1.")
            )
            caption_text = "".join(t.text or "" for t in caption.iter(_w("t")))
            self.assertIn("β3", caption_text)
            self.assertIn("ΔG", caption_text)
            self.assertIn("−0.5 V", caption_text)
            self.assertEqual(caption.find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "both")
            spacing = caption.find(f"./{_w('pPr')}/{_w('spacing')}")
            self.assertEqual(spacing.get(_w("line")), "240")
            self.assertEqual(spacing.get(_w("lineRule")), "auto")
            for run in caption.iter(_w("r")):
                rpr = run.find(_w("rPr"))
                self.assertIsNotNone(rpr)
                self.assertEqual(rpr.find(_w("sz")).get(_w("val")), "22")
                self.assertEqual(rpr.find(_w("szCs")).get(_w("val")), "22")

            style = next(s for s in styles_root.iter(_w("style")) if s.get(_w("styleId")) == "SMAFFigureCaption")
            style_fonts = style.find(f"./{_w('rPr')}/{_w('rFonts')}")
            self.assertEqual(
                [style_fonts.get(_w(name)) for name in ("ascii", "hAnsi", "eastAsia", "cs")],
                ["Arial"] * 4,
            )
            for xml_root in (document_root, styles_root):
                for color in xml_root.iter(_w("color")):
                    self.assertEqual(color.get(_w("val")), "000000")
                    self.assertIsNone(color.get(_w("themeColor")))
            with zipfile.ZipFile(output) as archive:
                self.assertIn("word/theme/theme1.xml", archive.namelist())
            self.assertNotIn(b"Aptos", theme_bytes)
            self.assertNotIn(b"Calibri", theme_bytes)
            self.assertGreater(sum(1 for node in theme_root.iter() if node.get("typeface") == "Arial"), 0)



class SpacingHeadingAndCaptionMathRegressionTests(unittest.TestCase):
    def _write_docx(self, path: Path, document: str, styles: str) -> None:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", document)
            archive.writestr("word/styles.xml", styles)

    def test_body_paragraph_is_not_misclassified_as_caption(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "caption-spacing.docx"
            document = (
                f'<w:document xmlns:w="{W_NS}"><w:body>'
                '<w:p><w:pPr><w:spacing w:line="240" w:lineRule="auto"/></w:pPr>'
                '<w:r><w:t>Figure 1 therefore demonstrates the trend.</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>Figure 1. Caption text.</w:t></w:r></w:p>'
                '</w:body></w:document>'
            )
            styles = (
                f'<w:styles xmlns:w="{W_NS}">'
                '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
                '<w:name w:val="Normal"/><w:pPr><w:spacing w:line="360"/></w:pPr></w:style>'
                '</w:styles>'
            )
            self._write_docx(path, document, styles)
            postprocess_docx(path)
            with zipfile.ZipFile(path) as archive:
                root = ET.fromstring(archive.read("word/document.xml"))
            paragraphs = root.find(_w("body")).findall(_w("p"))
            spacings = [p.find(f"./{_w('pPr')}/{_w('spacing')}") for p in paragraphs]
            self.assertEqual(spacings[0].get(_w("line")), "360")
            self.assertEqual(spacings[0].get(_w("lineRule")), "auto")
            self.assertEqual(spacings[1].get(_w("line")), "240")
            self.assertEqual(spacings[1].get(_w("lineRule")), "auto")

    def test_heading4_style_and_heading_runs_are_bold_and_left_aligned(self):
        from smaf.manuscript.docx_builder import _style_xml

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "heading4.docx"
            styles_root = ET.fromstring(_style_xml())
            heading4 = next(
                style for style in styles_root.iter(_w("style"))
                if style.get(_w("styleId")) == "Heading4"
            )
            heading4_ppr = heading4.find(_w("pPr"))
            self.assertEqual(heading4_ppr.find(_w("jc")).get(_w("val")), "left")
            self.assertEqual(heading4_ppr.find(_w("spacing")).get(_w("before")), "120")
            self.assertEqual(heading4_ppr.find(_w("spacing")).get(_w("after")), "60")
            self.assertEqual(heading4_ppr.find(_w("spacing")).get(_w("line")), "360")
            self.assertEqual(heading4_ppr.find(_w("outlineLvl")).get(_w("val")), "3")
            self.assertIsNotNone(heading4_ppr.find(_w("keepNext")))
            heading4_rpr = heading4.find(_w("rPr"))
            self.assertEqual(heading4_rpr.find(_w("sz")).get(_w("val")), "22")
            self.assertIsNotNone(heading4_rpr.find(_w("b")))
            self.assertIsNotNone(heading4_rpr.find(_w("bCs")))

            document = (
                f'<w:document xmlns:w="{W_NS}"><w:body>'
                '<w:p><w:pPr><w:pStyle w:val="Heading4"/><w:jc w:val="left"/></w:pPr>'
                '<w:r><w:rPr><w:b w:val="0"/><w:bCs w:val="0"/></w:rPr>'
                '<w:t>Data Availability</w:t></w:r></w:p>'
                '</w:body></w:document>'
            )
            for level in (5, 6):
                style = ET.SubElement(styles_root, _w("style"), {
                    _w("type"): "paragraph", _w("styleId"): f"Heading{level}"
                })
                ppr = ET.SubElement(style, _w("pPr"))
                ET.SubElement(ppr, _w("jc"), {_w("val"): "left"})
            self._write_docx(path, document, ET.tostring(styles_root, encoding="unicode"))
            postprocess_docx(path)
            with zipfile.ZipFile(path) as archive:
                out_document = ET.fromstring(archive.read("word/document.xml"))
                out_styles = ET.fromstring(archive.read("word/styles.xml"))
            out_heading4 = next(
                s for s in out_styles.iter(_w("style"))
                if s.get(_w("styleId")) == "Heading4"
            )
            out_rpr = out_heading4.find(_w("rPr"))
            self.assertIsNotNone(out_rpr.find(_w("b")))
            self.assertIsNotNone(out_rpr.find(_w("bCs")))
            paragraph = out_document.find(f"./{_w('body')}/{_w('p')}")
            self.assertEqual(paragraph.find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "left")
            run_rpr = paragraph.find(f"./{_w('r')}/{_w('rPr')}")
            self.assertIsNone(run_rpr.find(_w("b")))
            self.assertIsNone(run_rpr.find(_w("bCs")))
            for level in (5, 6):
                style = next(
                    s for s in out_styles.iter(_w("style"))
                    if s.get(_w("styleId")) == f"Heading{level}"
                )
                self.assertIsNotNone(style.find(f"./{_w('rPr')}/{_w('b')}"))
                self.assertIsNotNone(style.find(f"./{_w('rPr')}/{_w('bCs')}"))

    def test_canonical_figure_caption_copies_unicode_and_omml_subtree(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "caption-omml.docx"
            document = (
                f'<w:document xmlns:w="{W_NS}" xmlns:m="{M_NS}"><w:body>'
                '<w:p><w:r><w:drawing/></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="SMAFFigureCaption"/></w:pPr>'
                '<w:r><w:t>Figure 1. beta3 / DeltaG / 10 -56.</w:t></w:r>'
                '<m:oMath><m:r><m:t>obsolete inline</m:t></m:r></m:oMath></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
                '<w:r><w:t>Figure Captions</w:t></w:r></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="SMAFFigureCaption"/></w:pPr>'
                '<w:r><w:t>Figure 1. β3 / ΔG / 10−56.</w:t></w:r>'
                '<m:oMath><m:r><m:t>Kd(app)</m:t></m:r></m:oMath></w:p>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
                '<w:r><w:t>References</w:t></w:r></w:p>'
                '</w:body></w:document>'
            )
            styles = (
                f'<w:styles xmlns:w="{W_NS}">'
                '<w:style w:type="paragraph" w:styleId="Normal"><w:rPr/><w:pPr/></w:style>'
                '<w:style w:type="paragraph" w:styleId="SMAFFigureCaption"><w:rPr/><w:pPr/></w:style>'
                '<w:style w:type="paragraph" w:styleId="Heading1"><w:rPr/><w:pPr/></w:style>'
                '</w:styles>'
            )
            self._write_docx(path, document, styles)
            report = postprocess_docx(path)
            with zipfile.ZipFile(path) as archive:
                document_bytes = archive.read("word/document.xml")
                root = ET.fromstring(document_bytes)
            body = root.find(_w("body"))
            paragraphs = body.findall(_w("p"))
            inline = next(
                p for p in paragraphs
                if _paragraph_text_for_test(p).startswith("Figure 1.")
            )
            inline_text = _paragraph_text_for_test(inline)
            all_text = "".join(node.text or "" for node in body.iter(_w("t")))
            self.assertIn("β3", inline_text)
            self.assertIn("ΔG", inline_text)
            self.assertIn("10−56", inline_text)
            self.assertNotIn("beta3", all_text)
            self.assertIn(b"<m:oMath>", document_bytes)
            self.assertIn(b"Kd(app)", document_bytes)
            self.assertNotIn(b"SmafMathPlaceholder", document_bytes)
            self.assertEqual(
                inline.find(f"./{_w('pPr')}/{_w('pStyle')}").get(_w("val")),
                "SMAFFigureCaption",
            )
            self.assertEqual(report["figure_caption_deduplication"]["inline_captions_upgraded"], 1)
            self.assertEqual(report["figure_caption_deduplication"]["duplicate_captions_removed"], 1)
            self.assertEqual(report["math_blocks_preserved_verbatim"], 1)


def _paragraph_text_for_test(paragraph: ET.Element) -> str:
    return "".join(node.text or "" for node in paragraph.iter(_w("t")))



class JournalTemplateScriptAndAuthorshipTests(unittest.TestCase):
    def _geometry(self, path: Path):
        with zipfile.ZipFile(path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
        section = next(root.iter(_w("sectPr")))
        page_size = section.find(_w("pgSz"))
        page_margin = section.find(_w("pgMar"))
        return (
            dict(page_size.attrib) if page_size is not None else {},
            dict(page_margin.attrib) if page_margin is not None else {},
        )

    def test_builtin_reference_defaults_to_a4_and_one_inch_margins(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build_reference_docx(Path(temp) / "a4.docx")
            size, margin = self._geometry(path)
            self.assertEqual(size[_w("w")], "11906")
            self.assertEqual(size[_w("h")], "16838")
            self.assertEqual(
                [margin[_w(side)] for side in ("top", "right", "bottom", "left")],
                ["1440"] * 4,
            )

    def test_reference_docx_accepts_letter_and_margin_mm(self):
        with tempfile.TemporaryDirectory() as temp:
            path = build_reference_docx(
                Path(temp) / "letter.docx", page_size="letter", margin_mm=20
            )
            size, margin = self._geometry(path)
            self.assertEqual((size[_w("w")], size[_w("h")]), ("12240", "15840"))
            expected = str(round(20 * 1440 / 25.4))
            self.assertEqual(
                [margin[_w(side)] for side in ("top", "right", "bottom", "left")],
                [expected] * 4,
            )

    def test_postprocess_preserves_external_template_page_geometry(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "external.docx"
            document = (
                f'<w:document xmlns:w="{W_NS}"><w:body><w:p><w:r><w:t>Text</w:t></w:r></w:p>'
                '<w:sectPr><w:pgSz w:w="10000" w:h="14000" w:orient="landscape"/>'
                '<w:pgMar w:top="900" w:right="1100" w:bottom="1300" w:left="1500" '
                'w:header="500" w:footer="600" w:gutter="20"/></w:sectPr>'
                '</w:body></w:document>'
            )
            styles = (
                f'<w:styles xmlns:w="{W_NS}"><w:style w:type="paragraph" '
                'w:default="1" w:styleId="Normal"><w:rPr/><w:pPr/></w:style></w:styles>'
            )
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("word/document.xml", document)
                archive.writestr("word/styles.xml", styles)
            before = self._geometry(path)
            postprocess_docx(path)
            self.assertEqual(self._geometry(path), before)

    def test_unicode_scripts_convert_only_in_regular_markdown_text(self):
        tick = chr(96)
        fence = tick * 3
        source = (
            "---\ntitle: Formula H₂O\n---\n\n"
            "H₂O and Zn²⁺ with 10⁻⁵⁶; inline " + tick + "H₂O" + tick + " and $H₂O$.\n\n"
            + fence + "text\nZn²⁺ and H₂O\n" + fence + "\n"
        )
        prepared = prepare_markdown_for_pandoc(source)
        self.assertIn("H~2~O", prepared)
        self.assertIn("Zn^2+^", prepared)
        self.assertIn("10^-56^", prepared)
        self.assertIn("title: Formula H₂O", prepared)
        self.assertIn(tick + "H₂O" + tick, prepared)
        self.assertIn("$H₂O$", prepared)
        self.assertIn("Zn²⁺ and H₂O", prepared)

    def test_unicode_scripts_keep_spaces_escaped_in_superscript_run(self):
        from smaf.manuscript.docx_builder import _convert_unicode_scripts_to_pandoc
        self.assertEqual(
            _convert_unicode_scripts_to_pandoc("x⁺ ⁻"),
            "x^+\\ -^",
        )

    def test_front_matter_metadata_injects_author_affiliations_and_correspondence_once(self):
        source = (
            "---\ntitle: Synthetic paper\n"
            "authors:\n"
            "  - name: Alice Smith\n"
            "    affiliations: [1]\n"
            "  - name: Bob Jones\n"
            "    affiliations: [2]\n"
            "affiliations:\n"
            "  - id: 1\n"
            "    name: Department of Chemistry, Example University\n"
            "  - id: 2\n"
            "    name: Materials Research Centre, Example Institute\n"
            "correspondence: alice@example.org\n"
            "---\n\n# Synthetic paper\n\nBody text.\n"
        )
        prepared = prepare_markdown_for_pandoc(source)
        self.assertIn('::: {custom-style="Author"}', prepared)
        self.assertIn("Alice Smith^1^, Bob Jones^2^", prepared)
        self.assertIn('::: {custom-style="Affiliation"}', prepared)
        self.assertIn("^1^ Department of Chemistry, Example University", prepared)
        self.assertIn("^2^ Materials Research Centre, Example Institute", prepared)
        self.assertIn("Correspondence: alice@example.org", prepared)
        self.assertNotRegex(prepared, r"(?m)^authors?:")
        self.assertNotRegex(prepared, r"(?m)^affiliations?:")
        self.assertEqual(prepared.count("Alice Smith^1^"), 1)

    def test_external_json_metadata_is_shared_by_manuscript_and_si_builds(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            metadata = root / "authors.json"
            metadata.write_text(json.dumps({
                "authors": [{"name": "Alice Example", "affiliations": [1]}],
                "affiliations": [{"id": 1, "name": "Department of Chemistry"}],
                "corresponding_author": {"name": "Alice Example", "email": "alice@example.org"},
            }), encoding="utf-8")
            captured = []
            for filename in ("manuscript.md", "supporting-information.md"):
                manuscript = root / filename
                manuscript.write_text("---\ntitle: Synthetic\n---\n\nBody.\n", encoding="utf-8")
                output = root / (filename + ".docx")

                def fake_run(command, **kwargs):
                    prepared_path = next(
                        Path(argument) for argument in command
                        if isinstance(argument, str) and argument.endswith(".md")
                    )
                    captured.append(prepared_path.read_text(encoding="utf-8"))
                    _write_minimal_docx(output, with_table=False)
                    return SimpleNamespace(stdout="", stderr="")

                with (
                    mock.patch("smaf.manuscript.docx_builder.find_pandoc", return_value="pandoc"),
                    mock.patch("smaf.manuscript.docx_builder.subprocess.run", side_effect=fake_run),
                    mock.patch("smaf.manuscript.docx_builder.shutil.which", return_value=None),
                ):
                    report = build_docx(
                        manuscript, output, metadata_path=metadata, run_audit=False
                    )
                self.assertEqual(report["status"], "PASS")
            self.assertEqual(len(captured), 2)
            for prepared in captured:
                self.assertIn("Alice Example^1^", prepared)
                self.assertIn("^1^ Department of Chemistry", prepared)
                self.assertIn("Correspondence: Alice Example (alice@example.org)", prepared)

    def test_metadata_path_accepts_simple_yaml(self):
        with tempfile.TemporaryDirectory() as temp:
            metadata = Path(temp) / "authors.yaml"
            metadata.write_text(
                "authors:\n  - name: Alice Example\n    affiliations: [1]\n"
                "affiliations:\n  - id: 1\n    name: Chemistry Department\n"
                "correspondence:\n  name: Alice Example\n  email: alice@example.org\n",
                encoding="utf-8",
            )
            source = "---\ntitle: SI\n---\n\nContent.\n"
            manuscript = Path(temp) / "si.md"
            manuscript.write_text(source, encoding="utf-8")
            prepared = prepare_markdown_for_pandoc(source, metadata_path=metadata)
            self.assertIn("Alice Example^1^", prepared)
            self.assertIn("^1^ Chemistry Department", prepared)
            self.assertIn("Correspondence: Alice Example (alice@example.org)", prepared)

    def test_journal_template_lookup_obeys_documented_candidate_order(self):
        from smaf.manuscript.docx_builder import _find_journal_reference_docx
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = root / "templates" / "docx" / "nature.docx"
            second = root / "publisher_guides" / "journals" / "nature" / "template.docx"
            first.parent.mkdir(parents=True)
            second.parent.mkdir(parents=True)
            first.write_bytes(b"first")
            second.write_bytes(b"second")
            self.assertEqual(_find_journal_reference_docx("nature", root), first)
            first.unlink()
            self.assertEqual(_find_journal_reference_docx("nature", root), second)

    def test_author_and_affiliation_styles_are_centered_and_typographically_distinct(self):
        from smaf.manuscript.docx_builder import _style_xml
        styles = ET.fromstring(_style_xml())
        by_id = {
            style.get(_w("styleId")): style
            for style in styles.iter(_w("style"))
        }
        author = by_id["Author"]
        affiliation = by_id["Affiliation"]
        self.assertEqual(author.find(f"./{_w('rPr')}/{_w('sz')}").get(_w("val")), "22")
        self.assertEqual(author.find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "center")
        self.assertEqual(author.find(f"./{_w('pPr')}/{_w('spacing')}").get(_w("line")), "276")
        self.assertEqual(author.find(f"./{_w('pPr')}/{_w('spacing')}").get(_w("after")), "80")
        self.assertEqual(affiliation.find(f"./{_w('rPr')}/{_w('sz')}").get(_w("val")), "20")
        self.assertIsNotNone(affiliation.find(f"./{_w('rPr')}/{_w('i')}"))
        self.assertEqual(affiliation.find(f"./{_w('pPr')}/{_w('jc')}").get(_w("val")), "center")


class DocxBuilderCliGeometryTests(unittest.TestCase):
    def test_cli_exposes_geometry_and_metadata_options(self):
        from smaf.manuscript import docx_builder
        with (
            mock.patch("smaf.manuscript.docx_builder.build_docx", return_value={"status": "PASS"}) as build,
            mock.patch("builtins.print"),
        ):
            status = docx_builder.main([
                "manuscript.md", "output.docx", "--metadata", "authors.yaml",
                "--page-size", "letter", "--margin-mm", "18.5", "--no-audit",
            ])
        self.assertEqual(status, 0)
        self.assertEqual(build.call_args.kwargs["metadata_path"], "authors.yaml")
        self.assertEqual(build.call_args.kwargs["page_size"], "letter")
        self.assertEqual(build.call_args.kwargs["margin_mm"], 18.5)


class OptionalPandocNativeScriptTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("pandoc"), "Pandoc is not installed in this environment")
    def test_real_docx_contains_native_subscript_and_superscript_vert_align(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manuscript = root / "scripts.md"
            manuscript.write_text("H₂O and Zn²⁺ with 10⁻⁵⁶.\n", encoding="utf-8")
            output = root / "scripts.docx"
            report = build_docx(manuscript, output, run_audit=False)
            self.assertEqual(report["status"], "PASS")
            with zipfile.ZipFile(output) as archive:
                document = ET.fromstring(archive.read("word/document.xml"))
            values = {node.get(_w("val")) for node in document.iter(_w("vertAlign"))}
            self.assertIn("subscript", values)
            self.assertIn("superscript", values)


class ZeroIndentAndFigureCenteringTests(unittest.TestCase):
    def _write_docx(self, path: Path, document: str, styles: str) -> None:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", document)
            archive.writestr("word/styles.xml", styles)

    def test_style_xml_declares_zero_indent_for_requested_paragraph_styles(self):
        from smaf.manuscript.docx_builder import _style_xml

        styles = ET.fromstring(_style_xml())
        required = {
            "Normal", "BodyText", "FirstParagraph", "Compact", "Caption",
            "ImageCaption", "Title", "Author", "Affiliation",
            "Heading1", "Heading2", "Heading3", "Heading4",
        }
        by_id = {
            style.get(_w("styleId")): style
            for style in styles.iter(_w("style"))
        }
        for style_id in required:
            with self.subTest(style_id=style_id):
                indent = by_id[style_id].find(f"./{_w('pPr')}/{_w('ind')}")
                self.assertIsNotNone(indent)
                self.assertEqual(
                    [indent.get(_w(key)) for key in ("left", "right", "firstLine")],
                    ["0", "0", "0"],
                )
        bibliography = by_id["Bibliography"]
        self.assertIsNone(bibliography.find(f"./{_w('pPr')}/{_w('ind')}"))

    def test_postprocess_zeroes_body_caption_and_image_but_preserves_lists_and_bibliography(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "external-template.docx"
            indent = (
                '<w:ind w:left="720" w:right="720" w:firstLine="720" '
                'w:hanging="360" w:firstLineChars="20" w:leftChars="10" w:rightChars="10"/>'
            )
            document = (
                f'<w:document xmlns:w="{W_NS}"><w:body>'
                f'<w:p><w:pPr><w:pStyle w:val="Normal"/>{indent}</w:pPr>'
                '<w:r><w:t>Body paragraph.</w:t></w:r></w:p>'
                f'<w:p><w:pPr><w:pStyle w:val="Caption"/>{indent}</w:pPr>'
                '<w:r><w:t>A figure caption.</w:t></w:r></w:p>'
                f'<w:p><w:pPr><w:pStyle w:val="Normal"/>{indent}</w:pPr>'
                '<w:r><w:drawing/><w:t> </w:t></w:r></w:p>'
                f'<w:p><w:pPr><w:pStyle w:val="SMAFFigureImage"/>{indent}</w:pPr>'
                '<w:r><w:t>hidden alt text</w:t></w:r></w:p>'
                f'<w:p><w:pPr><w:pStyle w:val="ListParagraph"/>'
                '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
                f'{indent}</w:pPr><w:r><w:t>Numbered item.</w:t></w:r></w:p>'
                f'<w:p><w:pPr><w:pStyle w:val="Bibliography"/>{indent}</w:pPr>'
                '<w:r><w:t>Reference entry.</w:t></w:r></w:p>'
                '</w:body></w:document>'
            )
            style_ids = ("Normal", "Caption", "SMAFFigureImage", "ListParagraph", "Bibliography")
            styles = f'<w:styles xmlns:w="{W_NS}">' + "".join(
                f'<w:style w:type="paragraph" w:styleId="{style_id}">'
                f'<w:pPr>{indent}</w:pPr></w:style>'
                for style_id in style_ids
            ) + '</w:styles>'
            self._write_docx(path, document, styles)

            postprocess_docx(path)
            with zipfile.ZipFile(path) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
                styles_root = ET.fromstring(archive.read("word/styles.xml"))

            body_paragraphs = document_root.find(_w("body")).findall(_w("p"))
            for index in (0, 1):
                with self.subTest(paragraph=index):
                    paragraph_indent = body_paragraphs[index].find(
                        f"./{_w('pPr')}/{_w('ind')}"
                    )
                    self.assertEqual(
                        [paragraph_indent.get(_w(key)) for key in ("left", "right", "firstLine")],
                        ["0", "0", "0"],
                    )
                    for attribute in ("hanging", "firstLineChars", "leftChars", "rightChars"):
                        self.assertIsNone(paragraph_indent.get(_w(attribute)))

            for index in (2, 3):
                paragraph = body_paragraphs[index]
                ppr = paragraph.find(_w("pPr"))
                paragraph_indent = ppr.find(_w("ind"))
                self.assertEqual(ppr.find(_w("jc")).get(_w("val")), "center")
                self.assertEqual(
                    [paragraph_indent.get(_w(key)) for key in ("left", "right", "firstLine")],
                    ["0", "0", "0"],
                )
                for attribute in ("hanging", "firstLineChars", "leftChars", "rightChars"):
                    self.assertIsNone(paragraph_indent.get(_w(attribute)))

            for index in (4, 5):
                paragraph_indent = body_paragraphs[index].find(
                    f"./{_w('pPr')}/{_w('ind')}"
                )
                self.assertEqual(paragraph_indent.get(_w("firstLine")), "720")

            styles_by_id = {
                style.get(_w("styleId")): style
                for style in styles_root.iter(_w("style"))
            }
            for style_id in ("Normal", "Caption", "SMAFFigureImage"):
                style_indent = styles_by_id[style_id].find(f"./{_w('pPr')}/{_w('ind')}")
                self.assertEqual(style_indent.get(_w("firstLine")), "0")
            for style_id in ("ListParagraph", "Bibliography"):
                style_indent = styles_by_id[style_id].find(f"./{_w('pPr')}/{_w('ind')}")
                self.assertEqual(style_indent.get(_w("firstLine")), "720")

    def test_inserted_figure_uses_actual_wide_margin_section_width_and_is_centered(self):
        try:
            import base64
            from docx import Document
            from docx.shared import Inches
        except ImportError:
            self.skipTest("python-docx is not installed in this environment")
        from smaf.manuscript import formatting as formatting_module

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "wide-margin-source.docx"
            image = root / "figure.png"
            qc = root / "qc.json"
            output = root / "wide-margin-output.docx"
            image.write_bytes(base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/F/8AAAAASUVORK5CYII="
            ))
            doc = Document()
            formatting_module._configure_styles(doc)
            section = doc.sections[0]
            section.left_margin = Inches(1.5)
            section.right_margin = Inches(1.5)
            section_width_inches = (
                section.page_width - section.left_margin - section.right_margin
            ).inches
            doc.add_paragraph("The electrochemical response is shown in Figure 1.")
            doc.save(source)
            qc.write_text(json.dumps({"status": "PASS"}), encoding="utf-8")

            formatting_module.insert_figure_after_first_citation(
                source, image, 1, "A figure on a wide-margin page.", qc, output,
            )

            with zipfile.ZipFile(output) as archive:
                document_root = ET.fromstring(archive.read("word/document.xml"))
            image_paragraph = next(
                paragraph for paragraph in document_root.find(_w("body")).findall(_w("p"))
                if paragraph.find(f".//{_w('drawing')}") is not None
            )
            ppr = image_paragraph.find(_w("pPr"))
            indent = ppr.find(_w("ind"))
            self.assertEqual(ppr.find(_w("jc")).get(_w("val")), "center")
            self.assertEqual(
                [indent.get(_w(key)) for key in ("left", "right", "firstLine")],
                ["0", "0", "0"],
            )
            extent = image_paragraph.find(
                ".//{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent"
            )
            self.assertIsNotNone(extent)
            actual_width_inches = int(extent.get("cx")) / 914400.0
            self.assertAlmostEqual(actual_width_inches, section_width_inches, delta=0.01)
