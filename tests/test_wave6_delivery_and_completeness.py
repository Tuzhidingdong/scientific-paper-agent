import contextlib
import hashlib
import io
import json
import struct
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

from smaf.delivery_gate import (
    governance_mode_gate, main as delivery_gate_main, run_delivery_gate, validate_ref_verify_report,
)
from smaf.editorial_gates import (
    bibliography_closure_gate, citation_coverage_gate, docx_figure_placement_gate,
    methods_citation_completeness_gate,
)
from smaf.journal_profile_gate import manuscript_depth_gate


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _words(count):
    return " ".join(f"word{i}" for i in range(count))


def _docx(path, paragraphs):
    body = "".join(f"<w:p>{part}</w:p>" for part in paragraphs)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml",
            f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
        archive.writestr("word/styles.xml",
            f'<?xml version="1.0"?><w:styles xmlns:w="{W}">'
            '<w:style w:type="paragraph" w:styleId="Normal">'
            '<w:name w:val="Normal"/><w:rPr><w:sz w:val="22"/></w:rPr>'
            '<w:pPr><w:spacing w:line="360"/></w:pPr>'
            '</w:style></w:styles>')
    return path


def _png_chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


def _valid_toc_png(path):
    width, height = 650, 591
    pixels = (b"\x00" + b"\xff\xff\xff" * width) * height
    ppm = round(300 / 0.0254)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + _png_chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1))
        + _png_chunk(b"IDAT", zlib.compress(pixels))
        + _png_chunk(b"IEND", b"")
    )
    path.write_bytes(png)
    return path


def _valid_delivery_inputs(root):
    markdown = root / "manuscript.md"
    intro_citations = " ".join(f"[{index}]" for index in range(1, 9))
    methods_citations = " ".join(f"[{index}]" for index in range(9, 15))
    results_citations = " ".join(f"[{index}]" for index in range(15, 31))
    references = "\n".join(f"[{index}] Synthetic reference metadata." for index in range(1, 31))
    markdown.write_text(
        "# Abstract\n" + _words(130)
        + "\n# Introduction\n" + _words(420) + " " + intro_citations
        + "\n# Methods\n" + _words(320) + " " + methods_citations
        + "\n# Results and Discussion\n" + _words(1800) + " " + results_citations
        + "\n# Conclusions\n" + _words(500)
        + "\n# References\n" + references,
        encoding="utf-8",
    )
    docx = _docx(root / "manuscript.docx", ["<w:r><w:t>Synthetic manuscript.</w:t></w:r>"])
    ref_report = root / "ref-verify.json"
    ref_report.write_text(json.dumps({
        "status": "PASS", "format": "markdown",
        "items": [
            {"status": "PASS", "canonical_fix": {
                "doi": f"10.0000/offline-{index}",
                "title": f"Synthetic title {index}", "authors": [],
                "source_sha256": "a" * 64, "fetched_at": "2026-12-22T00:00:00Z",
            }}
            for index in range(1, 31)
        ],
        "summary": {
            "total": 30, "passed": 30, "failed": 0, "retracted": 0,
            "unverified": 0, "duplicates": 0,
        },
    }), encoding="utf-8")
    return markdown, docx, ref_report


class DepthGateTests(unittest.TestCase):
    def test_article_type_thresholds_and_overrides(self):
        text = ("# Abstract\n" + _words(10) + "\n# Introduction\n" + _words(20)
                + "\n# Results and Discussion\n" + _words(30) + "\n# Methods\n" + _words(15))
        report = manuscript_depth_gate(text, article_type="communication")
        codes = {item["code"] for item in report["findings"]}
        self.assertTrue({"ABSTRACT_TOO_SHORT", "MANUSCRIPT_TOO_SHORT", "SECTION_TOO_SHORT"} <= codes)
        passed = manuscript_depth_gate(text, article_type="communication", overrides={
            "abstract_min_words": 5, "body_min_words": 5, "introduction_min_words": 5,
            "results_discussion_min_words": 5, "methods_min_words": 5})
        self.assertEqual(passed["status"], "PASS")

    def test_per_figure_discussion_depth(self):
        text = ("# Abstract\n" + _words(120) + "\n# Introduction\n" + _words(400)
                + "\n# Results and Discussion\nFigure 1 shows the trend. " + _words(10)
                + "\n# Methods\n" + _words(300))
        report = manuscript_depth_gate(text, overrides={
            "abstract": 1, "body": 1, "introduction": 1, "results_discussion": 1, "methods": 1})
        self.assertIn("FIGURE_DISCUSSION_TOO_SHORT", {x["code"] for x in report["findings"]})


class CitationGateTests(unittest.TestCase):
    def test_sentence_level_method_citations(self):
        good = "## Computational Methodology\nVASP was used [1]. The settings followed prior work [1]."
        bad = "## Experimental methods\nCP2K was used. The samples were washed carefully."
        self.assertTrue(methods_citation_completeness_gate(good)["ok"])
        report = methods_citation_completeness_gate(bad)
        self.assertFalse(report["ok"])
        self.assertTrue(any(x["kind"] == "uncited-method-keyword" for x in report["violations"]))

    def test_chemistry_symbols_do_not_trigger_single_letter_software_keyword(self):
        text = ("## Methods\n"
                "The radial distribution function g(r) was evaluated. "
                "The gas constant R = 8.314 was applied. "
                "The procedure followed prior work [1].")
        report = methods_citation_completeness_gate(text)
        self.assertTrue(report["ok"], report["violations"])
        self.assertEqual(report["keyword_hits"], [])

    def test_unique_citation_coverage(self):
        text = ("## Introduction\n" + " ".join(f"claim [{i}]" for i in range(1, 9))
                + "\n## Methods\n" + " ".join(f"method [{i}]" for i in range(8, 11))
                + "\n## Results\n" + " ".join(f"result [{i}]" for i in range(11, 16))
                + "\n## References\n" + _words(60))
        report = citation_coverage_gate(text, article_type="communication", min_total_refs=15)
        self.assertEqual(report["counts"], {"total": 15, "introduction": 8, "methods": 3})
        self.assertEqual(report["status"], "PASS")


class FigurePlacementTests(unittest.TestCase):
    def test_clustered_end_figures_fail(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "stacked.docx"
            _docx(path, [
                "<w:r><w:t>Introduction. Figure 1 and Figure 2 show the results.</w:t></w:r>",
                "<w:r><w:t>Additional discussion text.</w:t></w:r>",
                "<w:r><w:drawing/></w:r>",
                "<w:r><w:t>Figure 1. Caption one.</w:t></w:r>",
                "<w:r><w:drawing/></w:r>",
                "<w:r><w:t>Figure 2. Caption two.</w:t></w:r>",
                "<w:r><w:t>References</w:t></w:r>",
            ])
            report = docx_figure_placement_gate(path)
            self.assertIn("FIGURES_CLUSTERED_AT_END", {x["code"] for x in report["findings"]})

    def test_detached_caption_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "detached.docx"
            _docx(path, ["<w:r><w:drawing/></w:r>", "<w:r><w:t>Not a caption.</w:t></w:r>"])
            self.assertIn("FIGURE_CAPTION_DETACHED",
                          {x["code"] for x in docx_figure_placement_gate(path)["findings"]})

    def test_si_captions_with_optional_prefix_and_leading_zeros_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "si-figures.docx"
            _docx(path, [
                "<w:r><w:t>Supporting evidence is summarized in Figure S1.</w:t></w:r>",
                "<w:r><w:drawing/></w:r>",
                "<w:r><w:t>Figure S1. First supporting caption.</w:t></w:r>",
                "<w:r><w:t>Further detail appears in Figure S2.</w:t></w:r>",
                "<w:r><w:drawing/></w:r>",
                "<w:r><w:t>Fig. S02. Second supporting caption.</w:t></w:r>",
                "<w:r><w:t>Closing remarks continue the discussion.</w:t></w:r>",
            ])
            report = docx_figure_placement_gate(path)
            self.assertEqual(report["status"], "PASS", report["findings"])
            self.assertEqual(report["figure_count"], 2)

    def test_si_figure_before_first_mention_or_detached_caption_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            early = root / "early.docx"
            _docx(early, [
                "<w:r><w:drawing/></w:r>",
                "<w:r><w:t>Figure S1. Caption before mention.</w:t></w:r>",
                "<w:r><w:t>The first mention of Figure S1 appears later.</w:t></w:r>",
            ])
            self.assertIn("FIGURE_BEFORE_FIRST_CITATION",
                          {x["code"] for x in docx_figure_placement_gate(early)["findings"]})
            detached = root / "detached-si.docx"
            _docx(detached, [
                "<w:r><w:t>Figure S1 is cited first.</w:t></w:r>",
                "<w:r><w:drawing/></w:r>",
                "<w:r><w:t>Caption is missing here.</w:t></w:r>",
            ])
            self.assertIn("FIGURE_CAPTION_DETACHED",
                          {x["code"] for x in docx_figure_placement_gate(detached)["findings"]})


class FigurePreflightCompatibilityTests(unittest.TestCase):
    def test_legacy_preflight_and_contract_flags(self):
        try:
            from smaf.manuscript.formatting import _figure_qc_report_accepted
        except ImportError:
            self.skipTest("python-docx is an optional manuscript-formatting dependency")
        image = Path("synthetic.png").resolve()
        self.assertTrue(_figure_qc_report_accepted(
            {"status": "PASS_WITH_VISUAL_REVIEW", "files": {"png": str(image)}}, image, 1))
        self.assertTrue(_figure_qc_report_accepted({"status": "PASS"}, image, 1))
        self.assertTrue(_figure_qc_report_accepted({"preflight_passed": True}, image, 1))
        contract = {"figures": [{
            "figure_id": "FIG-1", "file_path": "synthetic.png", "preflight_passed": True,
        }]}
        self.assertTrue(_figure_qc_report_accepted(contract, image, 1, Path.cwd()))


class DeliveryGateTests(unittest.TestCase):
    def test_handwritten_crossref_shape_is_rejected(self):
        payload = {"status": "PASS", "format": "crossref", "items": [{"doi": "10.synthetic"}],
                   "summary": {"failed": 0, "retracted": 0}}
        report = validate_ref_verify_report(payload)
        self.assertFalse(report["ok"])
        self.assertTrue(any("canonical" in reason for reason in report["reasons"]))

    def test_smaf_verifier_shape_is_accepted(self):
        payload = {"status": "PASS", "format": "markdown",
                   "items": [{"status": "PASS", "canonical_fix": {
                       "doi": "10.0000/offline", "title": "Synthetic title",
                       "authors": [], "source_sha256": "a" * 64,
                       "fetched_at": "2026-12-22T00:00:00Z",
                   }}],
                   "summary": {
                       "total": 1, "passed": 1, "failed": 0, "retracted": 0,
                       "unverified": 0, "duplicates": 0,
                   }}
        self.assertTrue(validate_ref_verify_report(payload)["ok"])

    def test_verifier_report_requires_explicit_zero_unverified_and_duplicates(self):
        payload = {"status": "PASS", "format": "markdown",
                   "items": [{"status": "PASS", "canonical_fix": {
                       "doi": "10.0000/offline", "title": "Synthetic title",
                       "authors": [], "source_sha256": "a" * 64,
                       "fetched_at": "2026-12-22T00:00:00Z",
                   }}],
                   "summary": {
                       "total": 1, "passed": 1, "failed": 0, "retracted": 0,
                   }}
        report = validate_ref_verify_report(payload)
        self.assertFalse(report["ok"])
        self.assertTrue(any("unverified" in reason for reason in report["reasons"]))
        self.assertTrue(any("duplicates" in reason for reason in report["reasons"]))

    def test_governance_modes(self):
        self.assertEqual(governance_mode_gate("streamlined")["governance_mode"], "streamlined")
        with tempfile.TemporaryDirectory() as temp:
            result = governance_mode_gate("full_governance", temp)
            self.assertEqual(result["status"], "FAIL")
            codes = {item["code"] for item in result["findings"]}
            self.assertEqual(codes, {"APPROVED_BLUEPRINT_RECORD_MISSING", "CHANGE_REQUEST_RECORD_MISSING"})
            root = Path(temp)
            records = root / "plans" / "blueprints" / "records"
            events = root / "plans" / "blueprints" / "events"
            requests = root / "tasks" / "change_requests" / "records"
            records.mkdir(parents=True)
            events.mkdir(parents=True)
            requests.mkdir(parents=True)
            (records / "MBP-1.json").write_text(json.dumps({
                "blueprint_id": "MBP-1", "blueprint_version": 1,
            }), encoding="utf-8")
            (events / "BPE-1.json").write_text(json.dumps({
                "blueprint_id": "MBP-1", "new_status": "approved", "recorded_at": "2026-12-22T00:00:00Z",
            }), encoding="utf-8")
            (requests / "CR-1.json").write_text("{}", encoding="utf-8")
            self.assertEqual(governance_mode_gate("full_governance", root)["status"], "PASS")

    def test_run_delivery_gate_passes_without_toc_image(self):
        with tempfile.TemporaryDirectory() as temp:
            markdown, docx, ref_report = _valid_delivery_inputs(Path(temp))
            report = run_delivery_gate(
                manuscript_path=markdown, docx_path=docx,
                ref_verify_report_path=ref_report, governance_mode="streamlined",
                toc_text="A concise graphical summary of the reported material response.",
                keywords=["catalysis", "materials", "reaction"],
            )
            self.assertEqual(report["status"], "PASS", report)
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["inputs"]["toc_image"], "SKIPPED_NOT_PROVIDED")
            self.assertEqual(report["journal_profile"]["metrics"]["toc_image"]["status"],
                             "SKIPPED_NOT_PROVIDED")

    def test_run_delivery_gate_passes_with_valid_toc_image_and_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            markdown, docx, ref_report = _valid_delivery_inputs(root)
            toc_image = _valid_toc_png(root / "toc.png")
            report = run_delivery_gate(
                manuscript_path=markdown, docx_path=docx,
                ref_verify_report_path=ref_report, governance_mode="streamlined",
                toc_image_path=toc_image,
                toc_text="A concise graphical summary of the reported material response.",
                keywords=["catalysis", "materials", "reaction"],
            )
            self.assertEqual(report["status"], "PASS", report)
            self.assertEqual(report["exit_code"], 0)
            self.assertEqual(report["journal_profile"]["metrics"]["toc_image"]["status"], "PASS")
            self.assertTrue(report["journal_profile"]["metrics"]["toc_image"]["size_ok"])
            self.assertTrue(report["journal_profile"]["metrics"]["toc_image"]["dpi_ok"])
            self.assertEqual(
                report["inputs"]["toc_image"]["sha256"],
                hashlib.sha256(toc_image.read_bytes()).hexdigest(),
            )

    def test_delivery_gate_cli_passes_with_and_without_toc_image_flag(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            markdown, docx, ref_report = _valid_delivery_inputs(root)
            toc_image = _valid_toc_png(root / "toc.png")
            for image_path in (None, toc_image):
                arguments = [
                    "--manuscript", str(markdown), "--docx", str(docx),
                    "--ref-verify-report", str(ref_report),
                    "--toc-text", "A concise graphical summary of the reported material response.",
                    "--keywords", "catalysis", "materials", "reaction",
                ]
                if image_path is not None:
                    arguments.extend(["--toc-image", str(image_path)])
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    exit_code = delivery_gate_main(arguments)
                receipt = json.loads(output.getvalue())
                self.assertEqual(exit_code, 0, receipt)
                self.assertEqual(receipt["exit_code"], 0)
                if image_path is None:
                    self.assertEqual(receipt["journal_profile"]["metrics"]["toc_image"]["status"],
                                     "SKIPPED_NOT_PROVIDED")
                else:
                    self.assertEqual(receipt["journal_profile"]["metrics"]["toc_image"]["status"], "PASS")
                    self.assertEqual(
                        receipt["inputs"]["toc_image"]["sha256"],
                        hashlib.sha256(toc_image.read_bytes()).hexdigest(),
                    )

    def test_run_delivery_gate_rejects_handwritten_crossref_json(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            markdown = root / "manuscript.md"
            markdown.write_text("# Abstract\nsynthetic text", encoding="utf-8")
            docx = root / "manuscript.docx"
            _docx(docx, ["<w:r><w:t>synthetic</w:t></w:r>"])
            ref_report = root / "crossref.json"
            ref_report.write_text(json.dumps({
                "status": "PASS", "format": "crossref",
                "items": [{"doi": "10.0000/offline"}],
                "summary": {"failed": 0, "retracted": 0},
            }), encoding="utf-8")
            report = run_delivery_gate(
                manuscript_path=markdown, docx_path=docx,
                ref_verify_report_path=ref_report, governance_mode="streamlined",
            )
            self.assertEqual(report["reference_verification"]["status"], "FAIL")
            self.assertEqual(report["governance"]["governance_mode"], "streamlined")
            self.assertEqual(report["exit_code"], 1)



class Wave7ReferenceClosureAndMethodsTests(unittest.TestCase):
    def test_bibliography_closure_detects_both_directions_and_numbering(self):
        matched = (
            "## Introduction\nThe claims are supported [1] and [2].\n"
            "## References\n[1] First source.\n[2] Second source.\n"
        )
        self.assertTrue(bibliography_closure_gate(matched)["ok"])

        missing = bibliography_closure_gate(
            "## Introduction\nClaim [1] and claim [2].\n"
            "## References\n[1] First source.\n"
        )
        self.assertIn(
            "MISSING_BIBLIOGRAPHY_ENTRY",
            {item["code"] for item in missing["findings"]},
        )

        ghost = bibliography_closure_gate(
            "## Introduction\nClaim [1].\n"
            "## References\n[1] First source.\n[2] Never cited.\n"
        )
        self.assertIn(
            "UNCITED_BIBLIOGRAPHY_ENTRY",
            {item["code"] for item in ghost["findings"]},
        )

        malformed = bibliography_closure_gate(
            "## Introduction\nClaim [1] and claim [3].\n"
            "## References\n[1] First source.\n[3] Third source.\n"
        )
        self.assertIn(
            "MALFORMED_BIBLIOGRAPHY_NUMBERING",
            {item["code"] for item in malformed["findings"]},
        )

        repeated = bibliography_closure_gate(
            "## Introduction\nClaim [1].\n"
            "## References\n[1] First source.\n[1] Duplicate number.\n"
        )
        self.assertIn(
            "MALFORMED_BIBLIOGRAPHY_NUMBERING",
            {item["code"] for item in repeated["findings"]},
        )

        out_of_order = bibliography_closure_gate(
            "## Introduction\nClaim [1] and [2].\n"
            "## References\n[2] Second source.\n[1] First source.\n"
        )
        self.assertIn(
            "MALFORMED_BIBLIOGRAPHY_NUMBERING",
            {item["code"] for item in out_of_order["findings"]},
        )
        self.assertTrue(out_of_order["numbering_out_of_order"])

    def test_full_article_defaults_to_30_total_and_6_methods_references(self):
        text = (
            "## Introduction\n" + " ".join(f"claim [{i}]" for i in range(1, 9))
            + "\n## Methods\n" + " ".join(f"method [{i}]" for i in range(9, 15))
            + "\n## Results\n" + " ".join(f"result [{i}]" for i in range(15, 30))
            + "\n## References\n" + "\n".join(f"[{i}] source" for i in range(1, 30))
        )
        report = citation_coverage_gate(text)
        self.assertEqual(report["minimums"]["total"], 30)
        self.assertEqual(report["minimums"]["methods"], 6)
        self.assertIn("INSUFFICIENT_TOTAL_CITATIONS", {x["code"] for x in report["findings"]})
        communication = citation_coverage_gate(text, article_type="communication")
        self.assertEqual(communication["minimums"]["total"], 15)
        self.assertEqual(communication["minimums"]["methods"], 3)

        full_coverage = text.replace("claim [8]", "claim [8] [30]")
        full_report = citation_coverage_gate(full_coverage)
        self.assertEqual(full_report["counts"]["total"], 30)
        self.assertTrue(full_report["ok"], full_report["findings"])

    def test_full_parameter_keywords_and_adapted_protocols_require_same_sentence_citation(self):
        uncited = (
            "## Methods\n"
            "The UFF force field, Nosé-Hoover thermostat and Savitzky-Golay fitting were used. "
            "The protocol was adapted from a previously reported procedure.\n"
            "A citation appears only in the next sentence [1].\n"
        )
        report = methods_citation_completeness_gate(uncited)
        self.assertFalse(report["ok"])
        kinds = {item["kind"] for item in report["violations"]}
        self.assertIn("uncited-method-keyword", kinds)
        self.assertIn("uncited-adapted-protocol", kinds)

    def test_three_method_parameters_with_one_citation_emit_review_warning(self):
        text = "## Methods\nUFF, OPLS and TIP3P were applied as described [1].\n"
        report = methods_citation_completeness_gate(
            text, keywords=("UFF", "OPLS", "TIP3P"),
        )
        self.assertTrue(report["ok"], report["violations"])
        self.assertTrue(any(
            item["kind"] == "under_cited_method_sentence" for item in report["warnings"]
        ))

    def test_delivery_gate_rejects_reference_report_count_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            markdown, docx, ref_report = _valid_delivery_inputs(root)
            payload = json.loads(ref_report.read_text(encoding="utf-8"))
            payload["items"] = payload["items"][:5]
            payload["summary"].update({"total": 5, "passed": 5})
            ref_report.write_text(json.dumps(payload), encoding="utf-8")
            report = run_delivery_gate(
                manuscript_path=markdown, docx_path=docx,
                ref_verify_report_path=ref_report, governance_mode="streamlined",
            )
            codes = {item.get("code") for item in report["reference_verification"].get("findings", [])}
            self.assertIn("REF_VERIFY_COUNT_MISMATCH", codes)
            self.assertEqual(report["reference_count_crosscheck"]["verified_total"], 5)
            self.assertEqual(report["reference_count_crosscheck"]["unique_body_citations"], 30)
            self.assertEqual(report["exit_code"], 1)



if __name__ == "__main__":
    unittest.main()
