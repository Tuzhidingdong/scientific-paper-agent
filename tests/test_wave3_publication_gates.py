import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from smaf.table_sanitizer import sanitize_table, round_numeric
from smaf.literature.canonical import normalize_and_deduplicate_dois, render_bibliography, _year_with_source
from smaf.literature.verifier import verify_reference
from smaf.journal_profile_gate import author_voice_gate, journal_profile_audit
from smaf.contract_audit import audit_figure_table_contract, inject_dynamic_si_counts


class TableSanitizerTests(unittest.TestCase):
    def test_wide_table_splits_by_logical_groups_and_rounds(self):
        rows = [{"a": 1.123456789, "b": 2.3456789, "c": 3.2, "d": 4.3}]
        mapping = {"a":{"label":"A","group":"one"},"b":{"label":"B","group":"one"},
                   "c":{"label":"C","group":"two"},"d":{"label":"D","group":"three"}}
        result = sanitize_table(rows,column_display_map=mapping,max_cols_portrait=2)
        self.assertTrue(result["split"])
        self.assertEqual([t["title"] for t in result["tables"]],["Table Sxa","Table Sxb"])
        self.assertEqual(result["tables"][0]["rows"][0]["a"],1.123457)
        self.assertEqual(round_numeric(1.2345675,6),1.234568)

    def test_unmapped_and_bare_underscore_names_fail(self):
        with self.assertRaisesRegex(ValueError,"Unmapped"):
            sanitize_table([{"bare_water_val":1}],column_display_map={})
        with self.assertRaisesRegex(ValueError,"publication label"):
            sanitize_table([{"d_OH_donor_A":1}],column_display_map={"d_OH_donor_A":"d_OH_donor_A"})

    def test_truncation_cells_and_footnote_are_consistent(self):
        result = sanitize_table([{"hash_col":"0123456789abcdef0123456789abcdef"}],
            column_display_map={"hash_col":"Checksum"},truncation_policy={"hash_col":16})
        row = result["tables"][0]["rows"][0]
        self.assertEqual(row["hash_col"],"0123456789abcdef")
        self.assertIn("16 characters",result["tables"][0]["footnotes"][0])
        with self.assertRaises(ValueError):
            sanitize_table([{"hash_col":"abcdef"}],column_display_map={"hash_col":"Checksum"},
                truncation_policy={"hash_col":{"length":16,"note":"truncated to 8 characters"}})


class LiteratureTests(unittest.TestCase):
    def test_ange_anie_doi_versions_are_deduplicated(self):
        result = normalize_and_deduplicate_dois([
            "https://doi.org/10.1002/ange.202400001",
            "10.1002/anie.202400001",
            "10.1002/anie.202400002",
        ])
        self.assertEqual(len(result["records"]),2)
        self.assertEqual(result["mapping"]["10.1002/anie.202400001"],"10.1002/ange.202400001")
        self.assertEqual(result["warnings"][0]["code"],"DUPLICATE_DOI_VERSION")

    def test_print_year_precedes_online_first_year_and_source_is_reported(self):
        year, source = _year_with_source({
            "published-online":{"date-parts":[[2025,12,1]]},
            "published-print":{"date-parts":[[2026,2,1]]},
            "volume":"63",
        })
        self.assertEqual((year,source),(2026,"published-print"))

    def test_angew_and_jacs_styles_render_without_redundant_doi(self):
        record = {"doi":"10.1002/ange.202400001","authors":[{"given":"Ada","family":"Lovelace"}],
            "title":"A Test","journal_abbrev":"Angew. Chem. Int. Ed.","year":2024,
            "volume":"63","pages":"101-110"}
        rendered = render_bibliography([record],style="angew")
        self.assertIn("[1]",rendered)
        self.assertIn("*Angew. Chem. Int. Ed.*",rendered)
        self.assertIn("**2024**",rendered)
        self.assertIn("*63*",rendered)
        self.assertIn("101–110",rendered)
        self.assertNotIn("https://doi.org/",rendered)
        self.assertIn("[1]",render_bibliography([record],style="jacs"))

    def test_known_preprint_prefix_requires_confirmation(self):
        canonical = {"title":"A preprint","authors":[],"journal":"","year":2025,
                     "year_source":"published-online","is_preprint":False}
        with mock.patch("smaf.literature.verifier.fetch_canonical_record",return_value=canonical):
            report = verify_reference({"doi":"10.48550/arxiv.12345","title":"A preprint"})
        self.assertIn("PREPRINT_CONFIRMATION_REQUIRED",report["error_codes"])
        self.assertEqual(report["status"],"FAIL")


class JournalGateTests(unittest.TestCase):
    def _png(self,path,width=650,height=591,dpi=300):
        ppm=round(dpi/0.0254)
        with path.open("wb") as stream:
            stream.write(b"\x89PNG\r\n\x1a\n")
            def chunk(kind,data):
                stream.write(struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)))
            chunk(b"IHDR",struct.pack(">IIBBBBB",width,height,8,2,0,0,0))
            chunk(b"pHYs",struct.pack(">IIB",ppm,ppm,1))
            chunk(b"IEND",b"")

    def test_single_author_we_our_us_gate_ignores_quotes(self):
        self.assertEqual(author_voice_gate('We report "Our results" and us.',n_authors=1)["status"],"FAIL")
        self.assertEqual(author_voice_gate('"We report this." The result is shown.',n_authors=1)["status"],"PASS")
        self.assertEqual(author_voice_gate("We report.",n_authors=2)["status"],"PASS")

    def test_angew_limits_keywords_toc_image_and_si_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            image=Path(tmp)/"toc.png"; self._png(image)
            good=journal_profile_audit({"abstract":"word "*200,"body":"word "*5000,
                "toc_text":"A concise graphic summary","toc_image_path":str(image),
                "keywords":["Catalysis","Materials","Surface"],"si_text":"S1\ncontent\nS2"},journal="angew",check_min_length=False)
            self.assertEqual(good["status"],"PASS",good)
            bad=journal_profile_audit({"abstract":"word "*201,"body":"word",
                "toc_text":"summary","toc_image_path":str(image),
                "keywords":["Zinc","Battery","Catalysis"],"si_text":"S1\ncontent\nS3"},journal="angew",check_min_length=False)
            codes={x["code"] for x in bad["findings"]}
            self.assertIn("ABSTRACT_LIMIT_EXCEEDED",codes)
            self.assertIn("KEYWORDS_NOT_ALPHABETICAL",codes)
            self.assertIn("SI_PAGE_NUMBERING_INVALID",codes)


class FigureContractTests(unittest.TestCase):
    def contract(self):
        return {"schema_version":"1.0.0","figures":[{
            "figure_id":"FIG-1","file_path":"figures/figure-1.png",
            "coordinate_system":"Cartesian coordinates","panels":["a","b"],
            "entity_colors":{"A":"red","B":"blue"},"atom_color_key":{"carbon":"black"},
            "atom_legend_panel":"b","displayed_values":{"potential":"1.25 V"},
            "preflight_passed":True,"preflight_sha256":"a"*64}],"tables":[],
            "counts":{"figure_count":1,"table_count":0,
                      "si_figures":2,"si_tables":1,"si_references":3}}

    def test_contract_caption_counts_and_dynamic_si_ranges_pass(self):
        caption=("Figure 1. (a) Red and blue profiles in Cartesian coordinates. "
                 "(b) Atom colors: carbon black; 1.25 V.")
        manuscript=caption+"\nFigures S1–S2; Tables S1–S1; references [S1–S3]."
        report=audit_figure_table_contract(self.contract(),manuscript_text=manuscript)
        self.assertEqual(report["status"],"PASS",report)
        rendered=inject_dynamic_si_counts("{{SI_FIG_RANGE}} {{SI_TABLE_RANGE}} {{SI_REF_RANGE}}",self.contract()["counts"])
        self.assertEqual(rendered,"S1–S2 S1–S1 [S1–S3]")

    def test_preflight_panel_and_count_mismatch_fail(self):
        contract=self.contract(); contract["figures"][0]["preflight_passed"]=False
        report=audit_figure_table_contract(contract,manuscript_text="Figure 1. (a) Red profile. (c) Atom colors: black.\nFigures S1–S4")
        codes={x["code"] for x in report["findings"]}
        self.assertIn("FIGURE_PREFLIGHT_NOT_PASSED",codes)
        self.assertIn("PANEL_LETTERS_MISMATCH",codes)
        self.assertIn("SI_COUNT_MISMATCH",codes)

    def test_atom_colour_mapping_must_match_atom_legend(self):
        contract=self.contract()
        caption=("Figure 1. (a) Red and blue profiles in Cartesian coordinates. "
                 "(b) Atom colors: carbon white; 1.25 V.")
        manuscript=caption+"\\nFigures S1–S2; Tables S1–S1; references [S1–S3]."
        report=audit_figure_table_contract(contract,manuscript_text=manuscript)
        self.assertIn("ATOM_COLOR_KEY_MISMATCH",{x["code"] for x in report["findings"]})




    def test_new_contract_identifiers_and_panel_labels_are_parsed_from_the_end(self):
        contract = self.contract()
        contract["figures"][0]["figure_id"] = "FIG-1"
        contract["figures"][0]["number"] = "99"
        contract["figures"][0]["panels"] = ["panel-a", "Panel (b)", "a"]
        caption = (
            "Figure 1. (a) Red profile. (b) Blue profile in Cartesian coordinates. "
            "(b) Atom colors: carbon black; 1.25 V."
        )
        report = audit_figure_table_contract(
            contract, manuscript_text=caption + "\nFigures S1–S2; Tables S1–S1; references [S1–S3]."
        )
        self.assertEqual(report["status"], "PASS", report)
        self.assertEqual(report["findings"], [])

    def test_mapping_and_list_displayed_values_are_flattened_to_display_strings(self):
        from smaf.contract_audit import _displayed_value_strings

        displayed = {
            "peak": {"value": 1.25, "unit": "V"},
            "statistics": {"mean": "2.50", "maximum": 3},
            "extras": ["n = 3", {"value": 4.0, "unit": "mA"}],
        }
        self.assertEqual(
            _displayed_value_strings(displayed),
            ["1.25 V", "2.50", "3", "n = 3", "4.0 mA"],
        )

    def test_hex_entity_colours_do_not_trigger_caption_colour_mismatch(self):
        contract = self.contract()
        figure = contract["figures"][0]
        figure["entity_colors"] = {"C": "#909090", "O": "#FF0D0D", "P": "#FF8000"}
        figure["atom_color_key"] = None
        caption = (
            "Figure 1. (a) Profile A. (b) Profile B in Cartesian coordinates. "
            "1.25 V."
        )
        manuscript = caption + "\nFigures S1–S2; Tables S1–S1; references [S1–S3]."
        report = audit_figure_table_contract(contract, manuscript_text=manuscript)
        self.assertNotIn(
            "ENTITY_COLOURS_MISMATCH", {item["code"] for item in report["findings"]}
        )

    def test_string_atom_color_key_checks_each_element_and_colour(self):
        contract = self.contract()
        figure = contract["figures"][0]
        figure["atom_color_key"] = "Atom colors: H (white), O (red), P (orange)"
        figure["atom_legend_panel"] = "panel-b"
        figure["panels"] = ["panel-a", "panel-b"]
        caption = (
            "Figure 1. (a) Red and blue profiles in Cartesian coordinates. "
            "(b) Atom colors: H (white), O (red), P (orange); 1.25 V."
        )
        manuscript = caption + "\nFigures S1–S2; Tables S1–S1; references [S1–S3]."
        report = audit_figure_table_contract(contract, manuscript_text=manuscript)
        self.assertEqual(report["status"], "PASS", report)

        bad_caption = caption.replace("O (red)", "O (blue)")
        bad = audit_figure_table_contract(
            contract,
            manuscript_text=bad_caption + "\nFigures S1–S2; Tables S1–S1; references [S1–S3].",
        )
        self.assertIn(
            "ATOM_COLOR_KEY_MISMATCH", {item["code"] for item in bad["findings"]}
        )

    def test_legacy_array_displayed_values_remain_supported(self):
        contract = self.contract()
        contract["figures"][0]["displayed_values"] = ["1.25 V", "A = 2"]
        caption = (
            "Figure 1. (a) Red and blue profiles in Cartesian coordinates. "
            "(b) Atom colors: carbon black; 1.25 V; A = 2."
        )
        report = audit_figure_table_contract(
            contract, manuscript_text=caption + "\nFigures S1–S2; Tables S1–S1; references [S1–S3]."
        )
        self.assertEqual(report["status"], "PASS", report)


if __name__ == "__main__":
    unittest.main()
