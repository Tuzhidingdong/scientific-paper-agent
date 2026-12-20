import tempfile
import unittest
import zipfile
from pathlib import Path

from smaf.editorial_gates import (
    audit_docx,
    audit_docx_colours,
    audit_docx_typography,
    check_cross_section_consistency,
    citation_superscript_report,
    constant_collision_report,
    docx_text,
    equation_numbering_report,
    find_code_scientific_notation,
    phi_glyph_report,
    scan_jargon,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _fake_docx(path: Path, body: str, styles: str = "") -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f'<?xml version="1.0"?><w:document xmlns:w="{W}" xmlns:m="{M}">'
            f"<w:body>{body}</w:body></w:document>",
        )
        archive.writestr(
            "word/styles.xml",
            f'<?xml version="1.0"?><w:styles xmlns:w="{W}">{styles}</w:styles>',
        )
    return path


class EditorialTextGateTests(unittest.TestCase):
    def test_jargon_and_placeholder_scan(self):
        text = ("We used branch 0b and job 194560 of the lite model.\n"
                "The archive link is [TODO: insert DOI] and [Zenodo DOI].")
        hits = scan_jargon(text)
        terms = {hit["term"].lower() for hit in hits}
        self.assertIn("branch 0b", terms)
        self.assertIn("job 194560", terms)
        self.assertIn("lite", terms)
        self.assertTrue(any(hit["kind"] == "placeholder" for hit in hits))
        self.assertEqual(scan_jargon("ordinary manuscript prose"), [])

    def test_jargon_allow_list(self):
        self.assertTrue(scan_jargon("the Lite product"))
        self.assertFalse(scan_jargon("the Lite product", allow=("Lite",)))

    def test_cross_section_consistency(self):
        sections = {"abstract": "range 2.5-9.4x", "results": "range 2.5-9.4x",
                    "cover": "no range"}
        report = check_cross_section_consistency(sections, ["2.5-9.4x"])
        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], {"2.5-9.4x": ["cover"]})

    def test_code_scientific_notation(self):
        text = "A value of 1.5e-08 is code-style; 10.1371/journal.pone.0117722 is a DOI."
        hits = find_code_scientific_notation(text)
        self.assertEqual([hit["match"] for hit in hits], ["1.5e-08"])

    def test_phi_glyph(self):
        self.assertTrue(phi_glyph_report("only \u03c6 here")["ok"])
        mixed = phi_glyph_report("both \u03c6 and \u03d5")
        self.assertFalse(mixed["ok"])
        self.assertEqual(mixed["symbol_u03d5"], 1)

    def test_citation_superscripts(self):
        self.assertEqual(citation_superscript_report("word.<sup>1,2</sup>"), [])
        kinds = [item["kind"] for item in citation_superscript_report("word <sup>1</sup>")]
        self.assertIn("leading-space", kinds)
        kinds = [item["kind"] for item in citation_superscript_report("word<sup>1</sup>.")]
        self.assertIn("citation-before-punctuation", kinds)
        self.assertEqual(citation_superscript_report("10<sup>-3</sup> M"), [])

    def test_equation_numbering(self):
        text = "$$a\\qquad(1)$$ $$b\\qquad(2)$$"
        self.assertTrue(equation_numbering_report(text)["ok"])
        self.assertFalse(equation_numbering_report("$$a\\qquad(1)$$ $$b\\qquad(3)$$")["ok"])
        self.assertTrue(equation_numbering_report("$$a\\qquad(S1)$$ $$b\\qquad(S2)$$",
                                                  prefix="S")["ok"])

    def test_constant_collision(self):
        report = constant_collision_report({"K": ["equilibrium constant", "Kelvin"],
                                            "D": ["diffusion coefficient"]})
        self.assertFalse(report["ok"])
        self.assertEqual(list(report["collisions"]), ["K"])


class EditorialDocxGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_black_document_passes_colour_gate(self):
        path = _fake_docx(self.root / "ok.docx",
                          '<w:p><w:r><w:rPr><w:color w:val="000000"/></w:rPr>'
                          "<w:t>black text</w:t></w:r></w:p>")
        self.assertTrue(audit_docx_colours(path)["ok"])

    def test_theme_blue_fails_colour_gate(self):
        path = _fake_docx(
            self.root / "blue.docx",
            '<w:p><w:r><w:rPr><w:color w:val="4472C4" w:themeColor="accent1"/>'
            "</w:rPr><w:t>heading</w:t></w:r></w:p>",
            styles='<w:style w:type="paragraph" w:styleId="Heading1"><w:rPr>'
                   '<w:color w:val="2F5496" w:themeColor="accent1"/></w:rPr></w:style>',
        )
        report = audit_docx_colours(path)
        self.assertFalse(report["ok"])
        self.assertEqual(len(report["findings"]), 2)

    def test_typography_profile(self):
        body = ('<w:p><w:r><w:rPr><w:sz w:val="22"/></w:rPr><w:t>body</w:t></w:r></w:p>'
                '<w:p><w:r><w:rPr><w:sz w:val="19"/></w:rPr><w:t>caption</w:t></w:r></w:p>')
        styles = ('<w:style w:type="paragraph" w:styleId="Normal"><w:rPr>'
                  '<w:sz w:val="22"/></w:rPr><w:pPr><w:spacing w:line="360"/></w:pPr>'
                  "</w:style>")
        path = _fake_docx(self.root / "type.docx", body, styles)
        report = audit_docx_typography(path, normal_size=22, normal_line=360)
        self.assertTrue(report["ok"])
        self.assertEqual(report["sizes_half_points"], [19, 22])

    def test_off_profile_size_fails(self):
        path = _fake_docx(self.root / "off.docx",
                          '<w:p><w:r><w:rPr><w:sz w:val="17"/></w:rPr><w:t>x</w:t></w:r></w:p>')
        self.assertFalse(audit_docx_typography(path)["ok"])

    def test_docx_text_and_phi_gate(self):
        path = _fake_docx(self.root / "phi.docx",
                          "<w:p><w:r><w:t>pore </w:t></w:r>"
                          '<m:oMath><m:r><m:t>\u03d5</m:t></m:r></m:oMath></w:p>')
        self.assertIn("\u03d5", docx_text(path))
        self.assertFalse(audit_docx(path)["ok"])

    def test_clean_docx_passes_combined_audit(self):
        path = _fake_docx(
            self.root / "clean.docx",
            '<w:p><w:r><w:rPr><w:sz w:val="22"/></w:rPr><w:t>pore \u03c6</w:t>'
            "</w:r></w:p>",
            styles='<w:style w:type="paragraph" w:styleId="Normal"><w:rPr>'
                   '<w:sz w:val="22"/></w:rPr><w:pPr><w:spacing w:line="360"/>'
                   "</w:pPr></w:style>",
        )
        self.assertTrue(audit_docx(path)["ok"])


class PackageExportTests(unittest.TestCase):
    def test_core_gates_are_exported_from_the_package(self):
        import smaf

        self.assertIs(smaf.editorial_gates.scan_jargon, smaf.scan_jargon)
        for name in (
            "scan_jargon",
            "check_cross_section_consistency",
            "find_code_scientific_notation",
            "phi_glyph_report",
            "citation_superscript_report",
            "equation_numbering_report",
            "constant_collision_report",
            "audit_docx_colours",
            "audit_docx_typography",
            "audit_docx",
        ):
            self.assertTrue(callable(getattr(smaf, name)), name)
        self.assertIn("editorial_gates", smaf.__all__)


if __name__ == "__main__":
    unittest.main()
