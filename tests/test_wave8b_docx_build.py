from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from xml.etree import ElementTree as ET

from smaf.editorial_gates import audit_docx
from smaf.manuscript.docx_builder import (
    M_NS,
    W_NS,
    build_docx,
    build_reference_docx,
    find_pandoc,
    postprocess_docx,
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
            self.assertTrue(sizes.issubset({18, 19, 22}))

    def test_tableless_document_still_normalises_and_audits(self):
        with tempfile.TemporaryDirectory() as temp:
            path = _write_minimal_docx(Path(temp) / "plain.docx", with_table=False)
            report = postprocess_docx(path)
            self.assertEqual(report["tables_processed"], 0)
            self.assertTrue(audit_docx(path)["ok"])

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
            self.assertIn("--from=markdown+yaml_metadata_block+tex_math_dollars+pipe_tables", command)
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
                self.assertEqual(layout.attrib["vertical-align"], "sup")

    def test_angew_has_upright_bracketed_number_and_journal_year_volume_emphasis(self):
        root = ET.parse(CSL_DIR / "angew.csl").getroot()
        namespace = "{http://purl.org/net/xbiblio/csl}"
        number = root.find(f".//{namespace}bibliography/{namespace}layout/{namespace}text")
        self.assertEqual(number.attrib["prefix"], "[")
        self.assertEqual(number.attrib["suffix"], "] ")
        self.assertIsNone(number.get("font-style"))
        texts = list(root.findall(f".//{namespace}bibliography/{namespace}layout/{namespace}text"))
        journal = next(item for item in texts if item.get("variable") == "container-title")
        volume = next(item for item in texts if item.get("variable") == "volume")
        self.assertEqual(journal.get("font-style"), "italic")
        self.assertEqual(volume.get("font-style"), "italic")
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
