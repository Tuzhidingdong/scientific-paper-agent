import json
import sys
from pathlib import Path

import jsonschema

import matplotlib.pyplot as plt
import pytest
from PIL import Image
from matplotlib import font_manager

from smaf.figures import quality
from smaf.figures.quality import WIDTHS_MM, _is_panel_label, validate_figure


class FakeText:
    def __init__(self, text, weight="normal"):
        self.text = text
        self.weight = weight

    def get_text(self):
        return self.text

    def get_fontweight(self):
        return self.weight


def test_width_profiles_are_fixed():
    assert WIDTHS_MM == {"one_third": 61.0, "single_column": 89.0, "double_column": 183.0}


def test_panel_label_requires_single_lowercase_bold_letter():
    assert _is_panel_label(FakeText("a", "bold"))
    assert _is_panel_label(FakeText("z", "heavy"))
    assert not _is_panel_label(FakeText("a", "normal"))
    assert not _is_panel_label(FakeText("ab", "bold"))
    assert not _is_panel_label(FakeText("A", "bold"))


@pytest.fixture
def arial_lookup(monkeypatch):
    monkeypatch.setattr(font_manager, "findfont", lambda *args, **kwargs: "/mock/Arial.ttf")


def test_valid_figure_passes_mechanical_checks(arial_lookup):
    with plt.rc_context({
        "font.family": "Arial",
        "font.size": 7,
        "axes.labelsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "text.color": "black",
        "axes.labelcolor": "black",
        "xtick.color": "black",
        "ytick.color": "black",
    }):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.plot([0, 1], [0, 1], linewidth=1.0, color="#0072B2")
        ax.set_xlabel("Potential (V)")
        ax.set_ylabel("Current (mA)")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)
    assert errors == []


def test_marker_auto_colours_inherit_approved_line_colour(arial_lookup):
    with plt.rc_context({
        "font.family": "Arial",
        "font.size": 7,
        "axes.labelsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "text.color": "black",
        "axes.labelcolor": "black",
        "xtick.color": "black",
        "ytick.color": "black",
    }):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.plot([0, 1], [0, 1], marker="o", linewidth=1.0, color="#0072B2")
        ax.set_xlabel("Potential (V)")
        ax.set_ylabel("Current (mA)")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)

    assert errors == []


def test_nonstandard_font_size_is_rejected(arial_lookup):
    with plt.rc_context({"font.family": "Arial", "font.size": 7}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.set_xlabel("Potential (V)", fontsize=6, color="black")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)
    assert any(error["code"] == "TEXT_SIZE" for error in errors)


def test_unapproved_in_plot_title_is_rejected(arial_lookup):
    with plt.rc_context({"font.family": "Arial", "font.size": 7}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.set_title("My plot", color="black", fontsize=7)
        errors = validate_figure(fig, "single_column")
        plt.close(fig)
    assert any(error["code"] == "IN_PLOT_TITLE" for error in errors)

def test_shared_mplstyle_loads_and_enforces_fixed_typography():
    from matplotlib import rc_params_from_file

    params = rc_params_from_file("styles/smaf_publication.mplstyle", use_default_template=False)
    assert params["font.family"] == ["Arial"]
    assert params["font.size"] == 7
    assert params["axes.labelsize"] == 7
    assert params["xtick.labelsize"] == 7
    assert params["ytick.labelsize"] == 7
    assert params["legend.fontsize"] == 7
    assert params["text.color"] == "black"
    assert len(params["axes.prop_cycle"]) == 8



def test_scatter_collection_rejects_unapproved_series_colour(arial_lookup):
    with plt.rc_context({"font.family": "Arial", "font.size": 7}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.scatter([0, 1], [0, 1], color="red")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)

    assert any(error["code"] == "COLLECTION_COLOUR" for error in errors)


def test_bar_patch_rejects_unapproved_fill_colour(arial_lookup):
    with plt.rc_context({"font.family": "Arial", "font.size": 7}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.bar([0, 1], [1, 2], color="red")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)

    assert any(error["code"] == "PATCH_COLOUR" for error in errors)


def test_heatmap_rejects_rainbow_colormap(arial_lookup):
    with plt.rc_context({"font.family": "Arial", "font.size": 7}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.imshow([[1, 2], [3, 4]], cmap="jet")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)

    assert any(error["code"] == "UNAPPROVED_COLORMAP" for error in errors)


def test_heatmap_accepts_approved_viridis_colormap(arial_lookup):
    with plt.rc_context({"font.family": "Arial", "font.size": 7}):
        fig, ax = plt.subplots(figsize=(89 / 25.4, 60 / 25.4), facecolor="white")
        ax.set_facecolor("white")
        ax.imshow([[1, 2], [3, 4]], cmap="viridis")
        errors = validate_figure(fig, "single_column")
        plt.close(fig)

    assert not any(error["code"] == "UNAPPROVED_COLORMAP" for error in errors)


def test_pdf_font_audit_requires_embedded_arial_truetype(monkeypatch, tmp_path: Path):
    from types import SimpleNamespace

    pdf_path = tmp_path / "figure.pdf"
    pdf_path.write_bytes(b"%PDF-test")
    monkeypatch.setattr(quality.shutil, "which", lambda _: "/usr/bin/pdffonts")
    monkeypatch.setattr(
        quality.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stderr="",
            stdout=(
                "name                                 type              encoding         emb sub uni object ID\n"
                "------------------------------------ ----------------- ---------------- --- --- --- ---------\n"
                "ABCDEF+Arial                        TrueType          WinAnsi          yes yes yes      7  0\n"
            ),
        ),
    )

    result = quality.audit_pdf_fonts(pdf_path)

    assert result["status"] == "PASS"
    assert result["fonts"][0]["embedded"] is True
    assert result["fonts"][0]["is_truetype"] is True


def test_pdf_font_audit_rejects_unembedded_or_substituted_font(monkeypatch, tmp_path: Path):
    from types import SimpleNamespace

    pdf_path = tmp_path / "figure.pdf"
    pdf_path.write_bytes(b"%PDF-test")
    monkeypatch.setattr(quality.shutil, "which", lambda _: "/usr/bin/pdffonts")
    monkeypatch.setattr(
        quality.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stderr="",
            stdout=(
                "name type encoding emb sub uni object ID\n"
                "---- ---- -------- --- --- --- ---------\n"
                "DejaVuSans TrueType WinAnsi no yes yes 7 0\n"
            ),
        ),
    )

    result = quality.audit_pdf_fonts(pdf_path)

    assert result["status"] == "FAIL"


def test_pdf_font_audit_is_incomplete_when_pdffonts_is_unavailable(monkeypatch, tmp_path: Path):
    pdf_path = tmp_path / "figure.pdf"
    pdf_path.write_bytes(b"%PDF-test")
    monkeypatch.setattr(quality.shutil, "which", lambda _: None)

    result = quality.audit_pdf_fonts(pdf_path)

    assert result["status"] == "NEEDS_EXTERNAL_CHECK"


def test_export_report_binds_all_four_output_files_to_hashes(monkeypatch, tmp_path: Path):
    script = tmp_path / "plot.py"
    script.write_text("# test plotting source\n", encoding="utf-8")
    monkeypatch.setattr(quality, "validate_figure", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        quality,
        "audit_pdf_fonts",
        lambda _: {"status": "PASS", "tool": "pdffonts", "reason": "fixture", "fonts": [{
                "name": "ABCDEF+Arial",
                "type": "TrueType",
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }]},
    )
    fig, _ = plt.subplots(figsize=(89 / 25.4, 45 / 25.4), facecolor="white")
    stem = tmp_path / "Figure_1"

    try:
        report = quality.export_figure(
            fig,
            stem,
            "single_column",
            metadata={
                "source_artifact_ids": ["ART-test-001"],
                "source_hashes": ["a" * 64],
                "figure_spec": {"figure_id": "FIG-test-001"},
                "source_script": str(script),
            },
        )
    finally:
        plt.close(fig)

    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert set(report["output_hashes"]) == {"pdf", "svg", "tif", "png"}
    for extension, item in report["output_hashes"].items():
        path = stem.with_suffix(f".{extension}")
        assert item["size_bytes"] == path.stat().st_size
        assert item["sha256"] == quality._sha256_file(path)



def test_export_uses_raster_dpi_from_effective_policy(monkeypatch, tmp_path: Path):
    script = tmp_path / "plot.py"
    script.write_text("# test plotting source\\n", encoding="utf-8")
    monkeypatch.setattr(quality, "validate_figure", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        quality,
        "audit_pdf_fonts",
        lambda _: {"status": "PASS", "tool": "pdffonts", "reason": "fixture", "fonts": [{
            "name": "ABCDEF+Arial",
            "type": "TrueType",
            "embedded": True,
            "is_arial": True,
            "is_truetype": True,
        }]},
    )
    spec = {
        "schema_version": "1.0",
        "figure_id": "FIG-policy-dpi",
        "purpose": "DPI policy integration test",
        "key_message": "The effective policy controls raster export.",
        "width_profile": "one_third",
        "layout_template": "single",
        "panels": [{
            "panel_id": "a",
            "role": "context",
            "message": "Registered source image.",
            "plot_type": "image",
            "source_artifact_ids": ["ART-test-policy-dpi"],
            "claim_ids": ["CLM-policy-dpi"],
            "image": {
                "source_artifact_id": "ART-test-policy-dpi",
                "description": "Test image",
                "calibration_status": "not_applicable",
            },
        }],
        "source_artifact_ids": ["ART-test-policy-dpi"],
        "claim_ids": ["CLM-policy-dpi"],
    }
    spec_path = tmp_path / "figure_spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    spec_hash = quality._sha256_file(spec_path)
    monkeypatch.chdir(tmp_path)
    fig, _ = plt.subplots(figsize=(40 / 25.4, 30 / 25.4), facecolor="white")
    stem = tmp_path / "Figure_policy_dpi"
    try:
        report = quality.export_figure(
            fig,
            stem,
            "one_third",
            metadata={
                "source_artifact_ids": ["ART-test-policy-dpi"],
                "source_hashes": ["d" * 64],
                "figure_spec": spec,
                "figure_spec_path": "figure_spec.json",
                "figure_spec_sha256": spec_hash,
                "source_script": str(script),
                "effective_policy_id": "FPOL-" + "1" * 16,
                "effective_policy_path": "plans/figure_policies/records/FPOL-" + "1" * 16 + ".json",
                "effective_policy_sha256": "e" * 64,
                "semantic_assignments": [],
                "effective_policy_values": {
                    "raster_dpi": 1200,
                    "output_formats": ["pdf", "tif"],
                },
            },
        )
    finally:
        plt.close(fig)

    assert report["raster_dpi"] == 1200
    assert set(report["output_hashes"]) == {"pdf", "tif"}
    assert stem.with_suffix(".pdf").is_file()
    assert stem.with_suffix(".tif").is_file()
    assert not stem.with_suffix(".svg").exists()
    assert not stem.with_suffix(".png").exists()
    with Image.open(stem.with_suffix(".tif")) as image_file:
        assert image_file.info["dpi"][0] >= 1190


def test_export_report_is_incomplete_when_pdf_font_checker_is_missing(monkeypatch, tmp_path: Path):
    script = tmp_path / "plot.py"
    script.write_text("# test plotting source\n", encoding="utf-8")
    monkeypatch.setattr(quality, "validate_figure", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        quality,
        "audit_pdf_fonts",
        lambda _: {
            "status": "NEEDS_EXTERNAL_CHECK",
            "tool": "pdffonts",
            "reason": "Poppler was not installed.",
            "fonts": [{
                "name": "ABCDEF+Arial",
                "type": "TrueType",
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }],
        },
    )
    fig, _ = plt.subplots(figsize=(89 / 25.4, 45 / 25.4), facecolor="white")
    stem = tmp_path / "Figure_2"

    try:
        report = quality.export_figure(
            fig,
            stem,
            "single_column",
            metadata={
                "source_artifact_ids": ["ART-test-002"],
                "source_hashes": ["b" * 64],
                "figure_spec": {"figure_id": "FIG-test-002"},
                "source_script": str(script),
            },
        )
    finally:
        plt.close(fig)

    assert report["status"] == "INCOMPLETE_EXTERNAL_CHECK"
    assert report["pdf_font_audit"]["status"] == "NEEDS_EXTERNAL_CHECK"


def test_figure_qc_cli_detects_export_tampering_after_qc(monkeypatch, tmp_path: Path, capsys):
    script = tmp_path / "plot.py"
    script.write_text("# test plotting source\n", encoding="utf-8")
    monkeypatch.setattr(quality, "validate_figure", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        quality,
        "audit_pdf_fonts",
        lambda _: {"status": "PASS", "tool": "pdffonts", "reason": "fixture", "fonts": [{
                "name": "ABCDEF+Arial",
                "type": "TrueType",
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }]},
    )
    fig, _ = plt.subplots(figsize=(89 / 25.4, 45 / 25.4), facecolor="white")
    stem = tmp_path / "Figure_3"
    try:
        report = quality.export_figure(
            fig,
            stem,
            "single_column",
            metadata={
                "source_artifact_ids": ["ART-test-003"],
                "source_hashes": ["c" * 64],
                "figure_spec": {"figure_id": "FIG-test-003"},
                "source_script": str(script),
            },
        )
    finally:
        plt.close(fig)

    Path(report["files"]["png"]).write_bytes(b"tampered after QC")
    monkeypatch.setattr(
        sys,
        "argv",
        ["smaf-figure-qc", "--report", str(stem.with_suffix(".qc.json"))],
    )

    assert quality.main() == 1
    assert "mismatched" in capsys.readouterr().out



def test_figure_qc_cli_accepts_policy_limited_pdf_tiff_bundle(
    monkeypatch, tmp_path: Path, capsys
):
    stem = tmp_path / "Figure_policy_formats"
    pdf_path = stem.with_suffix(".pdf")
    tif_path = stem.with_suffix(".tif")
    pdf_path.write_bytes(b"%PDF-1.4\\nminimal PDF fixture")
    Image.new("RGB", (120, 80), "white").save(tif_path, dpi=(600, 600))
    files = {"pdf": str(pdf_path), "tif": str(tif_path)}
    output_hashes = {
        extension: {
            "sha256": quality._sha256_file(Path(path)),
            "size_bytes": Path(path).stat().st_size,
        }
        for extension, path in files.items()
    }
    report = {
        "status": "PASS_WITH_VISUAL_REVIEW",
        "raster_dpi": 600,
        "files": files,
        "output_hashes": output_hashes,
        "pdf_font_audit": {
            "status": "PASS",
            "fonts": [{
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }],
        },
    }
    report_path = stem.with_suffix(".qc.json")
    report_path.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["smaf-figure-qc", "--report", str(report_path)])

    assert quality.main() == 0
    assert '"status": "PASS_WITH_VISUAL_REVIEW"' in capsys.readouterr().out


def test_figure_qc_cli_rejects_structured_spec_without_policy_snapshot(
    monkeypatch, tmp_path: Path, capsys
):
    stem = tmp_path / "Figure_structured_missing_policy"
    pdf_path = stem.with_suffix(".pdf")
    tif_path = stem.with_suffix(".tif")
    pdf_path.write_bytes(b"%PDF-1.4\\nminimal PDF fixture")
    Image.new("RGB", (120, 80), "white").save(tif_path, dpi=(600, 600))
    files = {"pdf": str(pdf_path), "tif": str(tif_path)}
    output_hashes = {
        extension: {
            "sha256": quality._sha256_file(Path(path)),
            "size_bytes": Path(path).stat().st_size,
        }
        for extension, path in files.items()
    }
    report = {
        "status": "PASS_WITH_VISUAL_REVIEW",
        "raster_dpi": 600,
        "files": files,
        "output_hashes": output_hashes,
        "figure_spec": {
            "schema_version": "1.0",
            "figure_id": "FIG-missing-policy",
        },
        "pdf_font_audit": {
            "status": "PASS",
            "fonts": [{
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }],
        },
    }
    report_path = stem.with_suffix(".qc.json")
    report_path.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["smaf-figure-qc", "--report", str(report_path)])

    assert quality.main() == 1
    assert "immutable effective policy ID/path/SHA-256" in capsys.readouterr().out


def test_figure_record_schema_accepts_policy_limited_pdf_tiff_bundle():
    schema_path = Path(__file__).resolve().parents[1] / "schemas" / "figure_record.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    file_ref = {
        "relative_path": "figures/Figure_1.pdf",
        "sha256": "a" * 64,
        "size_bytes": 100,
    }
    record = {
        "figure_id": "FIG-policy-subset",
        "figure_kind": "figure",
        "version": "1",
        "caption": "Policy-limited figure export.",
        "figure_spec": {"schema_version": "1.0"},
        "source_artifact_ids": ["ART-test-001"],
        "claim_ids": ["CLM-test-001"],
        "source_script": {
            "relative_path": "scripts/figures/Figure_1.py",
            "sha256": "b" * 64,
            "size_bytes": 100,
        },
        "outputs": {
            "pdf": file_ref,
            "tif": {
                **file_ref,
                "relative_path": "figures/Figure_1.tif",
            },
            "qc_json": {
                **file_ref,
                "relative_path": "figures/Figure_1.qc.json",
            },
        },
        "created_at": "2026-11-09T00:00:00Z",
        "figure_spec_source": {
            **file_ref,
            "relative_path": "plans/figures/specs/FIG-policy-subset.json",
        },
        "effective_policy": {
            "policy_id": "FPOL-0123456789abcdef",
            "record": {
                **file_ref,
                "relative_path": "plans/figure_policies/records/FPOL-0123456789abcdef.json",
            },
        },
        "semantic_assignments": [],
    }

    jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    ).validate(record)
