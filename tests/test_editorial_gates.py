import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from smaf.editorial_gates import (
    audit_docx,
    audit_docx_colours,
    audit_docx_typography,
    check_cross_section_consistency,
    citation_order_monotonic_gate,
    citation_superscript_report,
    constant_collision_report,
    docx_text,
    equation_numbering_report,
    find_code_scientific_notation,
    main,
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


class CitationOrderGateTests(unittest.TestCase):
    def test_monotonic_order_with_later_repeats(self):
        text = "A<sup>1</sup> B<sup>2,3</sup> C<sup>1</sup> D<sup>3\u20134</sup>"
        report = citation_order_monotonic_gate(text)
        self.assertTrue(report["ok"], report["violations"])
        self.assertEqual(report["first_appearance_order"], [1, 2, 3, 4])
        self.assertEqual(report["citation_stream"], [1, 2, 3, 1, 3, 4])

    def test_jump_ahead_reports_the_skipped_numbers(self):
        early = ", ".join(str(number) for number in range(1, 33))
        text = f"<sup>{early}</sup> <sup>36</sup> <sup>33\u201335</sup>"
        report = citation_order_monotonic_gate(text)
        self.assertFalse(report["ok"])
        first = report["violations"][0]
        self.assertEqual(first["kind"], "jump-ahead")
        self.assertEqual(first["number"], 36)
        self.assertEqual(first["skipped"], [33, 34, 35])
        late = [item for item in report["violations"]
                if item["kind"] == "late-first-appearance"]
        self.assertEqual([item["number"] for item in late], [33, 34, 35])

    def test_scientific_notation_and_reference_list_are_ignored(self):
        text = ("A value of 10<sup>-3</sup> and Fe<sup>3+</sup>.\n"
                "## References\n"
                "1. Ref one.\n"
                "9. Out-of-order marker <sup>9</sup> in the list.\n")
        report = citation_order_monotonic_gate(text)
        self.assertTrue(report["ok"])
        self.assertEqual(report["marker_count"], 0)
        self.assertTrue(report["references_section_truncated"])

    def test_cli_exit_code_reflects_the_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            good = root / "good.md"
            bad = root / "bad.md"
            good.write_text("A<sup>1</sup> B<sup>2</sup>", encoding="utf-8")
            bad.write_text("A<sup>2</sup> B<sup>1</sup>", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--skip-coverage-gate", str(good)]), 0)
                self.assertEqual(main(["--skip-coverage-gate", str(bad)]), 1)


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
            "citation_order_monotonic_gate",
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


class WaveTwoEditorialGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_new_jargon_and_exact_allow_scopes(self):
        from smaf.editorial_gates import scan_jargon
        text = ("sealed; patched; smoke test; TO BE COMPLETED; Verified against; "
                "in the Markdown view\n- none\nmodel_name\n$math_name$ "
                "https://example.org/url_name\n"
                + chr(36) * 2 + "\nformula_name\n" + chr(36) * 2 + "\n"
                + "## Methods\n### Software\npymc_adapter\n"
                "## Results\npymc_adapter\n")
        hits = scan_jargon(text, methods_allow=("pymc_adapter",))
        terms = [hit["term"].casefold() for hit in hits]
        for term in ("sealed", "patched", "smoke test", "to be completed",
                     "verified against", "in the markdown view", "- none"):
            self.assertIn(term, terms)
        self.assertEqual(terms.count("pymc_adapter"), 1)
        self.assertEqual(terms.count("model_name"), 1)
        self.assertNotIn("math_name", terms)
        self.assertNotIn("url_name", terms)
        self.assertNotIn("formula_name", terms)
        self.assertFalse(scan_jargon("model_name", allow=("model_name",)))

    def test_cjk_float_and_heading_gates(self):
        from smaf.editorial_gates import cjk_character_gate, raw_float_precision_gate, heading_structure_gate
        self.assertFalse(cjk_character_gate("Text 中文")["ok"])
        self.assertEqual(cjk_character_gate("Text 中文")["count"], 2)
        self.assertTrue(cjk_character_gate("English only")["ok"])
        floats = raw_float_precision_gate(
            "bad 1.1234567; energy -123.123456789 Ha; hash 0x1234567890abcdef"
        )
        self.assertEqual([hit["value"] for hit in floats["hits"]], ["1.1234567"])
        self.assertTrue(raw_float_precision_gate("1.123456")["ok"])
        headings = heading_structure_gate(
            "## Supporting Information\n## Supporting information\nBody\n## End\n"
        )
        self.assertFalse(headings["ok"])
        self.assertEqual(len(headings["duplicates"]), 1)
        self.assertEqual([x["kind"] for x in headings["empty_sections"]],
                         ["consecutive-empty-heading", "empty-at-end"])
        self.assertTrue(heading_structure_gate("## Methods\nBody text\n")["ok"])

    def test_si_citations_and_methods_completeness(self):
        from smaf.editorial_gates import citation_order_monotonic_gate, methods_citation_completeness_gate
        good = ("Text<sup>S1,S2</sup> [S3–S4] [S2].\n## References\n"
                "Main-text references and Supporting Information references are numbered separately.\n")
        report = citation_order_monotonic_gate(good, prefix="S")
        self.assertTrue(report["ok"], report["violations"])
        self.assertEqual(report["first_appearance_order"], ["S1", "S2", "S3", "S4"])
        bad = citation_order_monotonic_gate(
            "Text [2] and SI [S2].\n## References\n1. Ref\n",
            prefix="S", require_cross_doc_note=True,
        )
        self.assertTrue(any(x["kind"] == "missing_cross_doc_note" for x in bad["violations"]))
        methods = methods_citation_completeness_gate(
            "## Computational Methods\nCP2K and PBE [1].\nSobol sampling [2].\n## Results\nStable.\n"
        )
        self.assertTrue(methods["ok"], methods["violations"])
        self.assertFalse(methods_citation_completeness_gate(
            "## Methods\nCP2K and PBE used.\n"
        )["ok"])

    def test_deprecated_registry_and_docx_markup(self):
        from smaf.editorial_gates import deprecated_registry_gate, load_deprecated_registry, docx_markup_leak_gate
        dep = deprecated_registry_gate(
            {"manuscript.md": "Old value 7.25", "retired_engine.py": "removed_adapter"},
            deprecated_values=("7.25",), deprecated_modules=("retired_engine", "removed_adapter"),
        )
        self.assertFalse(dep["ok"])
        self.assertTrue(deprecated_registry_gate(
            {"manuscript.md": "No retired entries here."},
            deprecated_values=("7.25",), deprecated_modules=("retired_engine",),
        )["ok"])
        registry = self.root / "registry.json"
        registry.write_text(json.dumps({"deprecated_values": ["7.25"],
                                        "deprecated_modules": ["retired_engine"]}), encoding="utf-8")
        loaded = load_deprecated_registry(registry)
        self.assertEqual(loaded["deprecated_values"], ["7.25"])
        self.assertEqual(loaded["deprecated_modules"], ["retired_engine"])
        docx = _fake_docx(
            self.root / "leak.docx",
            '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>table text</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
        )
        with zipfile.ZipFile(docx, "a") as archive:
            archive.writestr("word/header1.xml",
                f'<w:hdr xmlns:w="{W}"><w:p><w:r><w:t>model_name</w:t></w:r></w:p></w:hdr>')
            archive.writestr("word/footer1.xml",
                f'<w:ftr xmlns:w="{W}"><w:p><w:r><w:t>x^2 um (A)</w:t></w:r></w:p></w:ftr>')
        clean_docx = _fake_docx(
            self.root / "clean-markup.docx",
            '<w:p><w:r><w:t>Plain publication text</w:t></w:r></w:p>',
        )
        self.assertTrue(docx_markup_leak_gate(clean_docx)["ok"])
        leaks = docx_markup_leak_gate(docx)
        self.assertFalse(leaks["ok"])
        self.assertEqual({x["kind"] for x in leaks["findings"]},
                         {"underscore", "caret", "unit-residue", "ascii-unit"})
        self.assertTrue(docx_markup_leak_gate(docx, allow=("model_name",))["count"] < leaks["count"])

    def test_docx_audit_wires_language_precision_and_cli_codes(self):
        path = _fake_docx(
            self.root / "combined.docx",
            '<w:p><w:r><w:t>正文 1.12345678</w:t></w:r></w:p>',
            styles='<w:style w:type="paragraph" w:styleId="Normal"><w:rPr>'
                   '<w:sz w:val="22"/></w:rPr><w:pPr><w:spacing w:line="360"/>'
                   '</w:pPr></w:style>',
        )
        report = audit_docx(path)
        self.assertFalse(report["ok"])
        self.assertEqual(report["cjk_characters"]["count"], 2)
        self.assertEqual(report["raw_float_precision"]["count"], 1)
        self.assertTrue(audit_docx(path, english_only=False)["cjk_characters"]["ok"])
        with tempfile.TemporaryDirectory() as temp:
            good, bad = Path(temp)/"good.md", Path(temp)/"bad.md"
            good.write_text("## Methods\nVASP [1].\n", encoding="utf-8")
            bad.write_text("## Methods\nCP2K used.\n正文 1.12345678\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--check-methods-citations", "--skip-coverage-gate", str(good)]), 0)
                self.assertEqual(main(["--check-methods-citations", "--skip-coverage-gate", str(bad)]), 1)
                self.assertEqual(main(["--allow-cjk", "--skip-coverage-gate", str(bad)]), 1)
                cjk_only = self.root / "cjk-only.md"
                cjk_only.write_text("A sentence with 中文.\n", encoding="utf-8")
                self.assertEqual(main(["--skip-coverage-gate", str(cjk_only)]), 1)
                self.assertEqual(main(["--allow-cjk", "--skip-coverage-gate", str(cjk_only)]), 0)

                si_good = self.root / "si-good.md"
                si_bad = self.root / "si-bad.md"
                si_good.write_text(
                    "Text [S1].\n## References\n"
                    "The main text and Supporting Information references are numbered separately.\n",
                    encoding="utf-8",
                )
                si_bad.write_text(
                    "Text [2] and [S2].\n## References\n1. Reference\n",
                    encoding="utf-8",
                )
                self.assertEqual(main(["--si-mode", "--skip-coverage-gate", str(si_good)]), 0)
                self.assertEqual(main(["--si-mode", "--skip-coverage-gate", str(si_bad)]), 1)

                registry = self.root / "deprecated.json"
                registry.write_text(json.dumps({
                    "deprecated_values": ["retired-value"],
                    "deprecated_modules": ["retired-module"],
                }), encoding="utf-8")
                clean = self.root / "clean.md"
                retired = self.root / "retired.md"
                clean.write_text("Ordinary text.\n", encoding="utf-8")
                retired.write_text("The retired-value remains.\n", encoding="utf-8")
                self.assertEqual(main([
                    "--deprecated-registry", str(registry), "--skip-coverage-gate", str(clean)
                ]), 0)
                self.assertEqual(main([
                    "--deprecated-registry", str(registry), "--skip-coverage-gate", str(retired)
                ]), 1)

    def test_wave_two_package_exports(self):
        import smaf
        for name in ("cjk_character_gate", "raw_float_precision_gate",
                     "heading_structure_gate", "docx_markup_leak_gate",
                     "deprecated_registry_gate", "load_deprecated_registry",
                     "methods_citation_completeness_gate", "DEFAULT_METHODS_KEYWORDS"):
            self.assertTrue(hasattr(smaf, name), name)
            self.assertIn(name, smaf.__all__)

if __name__ == "__main__":
    unittest.main()
