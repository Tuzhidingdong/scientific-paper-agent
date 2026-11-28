from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

docx = pytest.importorskip("docx")
Image = pytest.importorskip("PIL.Image")
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import RGBColor

from smaf.manuscript.formatting import (
    audit_document,
    build_manuscript_docx,
    build_standalone_figure_docx,
    create_template,
    format_table,
    insert_figure_after_first_citation,
)


def _image(path: Path) -> str:
    Image.new("RGB", (64, 48), "white").save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_general_baseline_template_passes_mechanical_audit(tmp_path: Path) -> None:
    target = create_template(tmp_path / "manuscript.docx")
    report = audit_document(target)
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["summary"]["failed"] == 0
    assert any("visual" in item.lower() for item in report["limitations"])


def test_template_refuses_overwrite_without_force(tmp_path: Path) -> None:
    target = create_template(tmp_path / "manuscript.docx")
    with pytest.raises(FileExistsError):
        create_template(target)


def test_docx_qc_detects_blue_caption_text(tmp_path: Path) -> None:
    target = create_template(tmp_path / "manuscript.docx")
    document = Document(target)
    caption = document.add_paragraph("Figure 1. A test caption.", style="SMAF Figure Caption")
    caption.runs[0].font.color.rgb = RGBColor(0, 0, 255)
    document.save(target)

    report = audit_document(target)
    assert report["status"] == "FAIL"
    assert any(
        item["status"] == "FAIL" and "colour" in item["detail"].lower()
        for item in report["checks"]
    )


def test_docx_qc_detects_caption_style_emphasis_mismatch(tmp_path: Path) -> None:
    target = create_template(tmp_path / "manuscript.docx")
    document = Document(target)
    document.styles["SMAF Figure Caption"].font.bold = True
    document.save(target)

    report = audit_document(target)
    assert report["status"] == "FAIL"
    assert any(
        item["status"] == "FAIL" and "bold=False" in item["detail"]
        for item in report["checks"]
    )


def test_user_supplied_figure_is_inserted_without_modifying_source_image(tmp_path: Path) -> None:
    source = create_template(tmp_path / "source.docx")
    document = Document(source)
    document.add_paragraph("The result is presented in Figure 1.")
    document.add_paragraph("A later paragraph follows the citation.")
    document.save(source)

    image_path = tmp_path / "author-figure.png"
    original_hash = _image(image_path)
    output = tmp_path / "output.docx"
    result = insert_figure_after_first_citation(
        source, image_path, 1, "Author-supplied experimental result.", output
    )
    assert result == output
    assert hashlib.sha256(image_path.read_bytes()).hexdigest() == original_hash

    result_doc = Document(output)
    paragraphs = result_doc.paragraphs
    citation_index = next(i for i, item in enumerate(paragraphs) if "Figure 1" in item.text)
    assert paragraphs[citation_index + 1]._p.xpath(".//w:drawing")
    assert paragraphs[citation_index + 2].text.startswith("Figure 1.")
    assert paragraphs.index(next(p for p in paragraphs if p.text == "A later paragraph follows the citation.")) > citation_index + 2
    assert audit_document(output)["status"] == "PASS_WITH_VISUAL_REVIEW"


def test_figure_insertion_requires_existing_citation_and_new_output_path(tmp_path: Path) -> None:
    source = create_template(tmp_path / "source.docx")
    image_path = tmp_path / "figure.png"
    _image(image_path)

    with pytest.raises(ValueError, match="No in-text citation"):
        insert_figure_after_first_citation(source, image_path, 2, "Caption", tmp_path / "out.docx")
    with pytest.raises(ValueError, match="overwrite the source manuscript"):
        insert_figure_after_first_citation(source, image_path, 2, "Caption", source)
    existing = tmp_path / "existing.docx"
    existing.write_bytes(b"do not replace")
    with pytest.raises(FileExistsError):
        insert_figure_after_first_citation(source, image_path, 2, "Caption", existing)


def test_table_formatter_applies_repeatable_header_and_compact_cell_style(tmp_path: Path) -> None:
    target = create_template(tmp_path / "with-table.docx")
    document = Document(target)
    document.add_paragraph("The parameters are summarized in Table 1.")
    document.add_paragraph("Table 1. Summary of experimental conditions.", style="SMAF Table Caption")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Parameter"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Temperature"
    table.cell(1, 1).text = "25 °C"
    format_table(table)
    document.save(target)

    report = audit_document(target)
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["summary"]["failed"] == 0
    assert table.style.name == "Table Grid"


def test_docx_qc_detects_table_caption_detached_from_table(tmp_path: Path) -> None:
    target = create_template(tmp_path / "detached-table-caption.docx")
    document = Document(target)
    document.add_paragraph("The conditions are shown in Table 1.")
    caption = document.add_paragraph(
        "Table 1. Experimental conditions.", style="SMAF Table Caption"
    )
    caption.paragraph_format.keep_with_next = False
    table = document.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "Parameter"
    table.cell(1, 0).text = "Temperature"
    format_table(table)
    document.save(target)

    report = audit_document(target)
    assert report["status"] == "FAIL"
    assert any(
        item["status"] == "FAIL" and "kept with the following table" in item["detail"]
        for item in report["checks"]
    )


def test_docx_qc_rejects_table_without_cited_caption(tmp_path: Path) -> None:
    target = create_template(tmp_path / "uncaptioned-table.docx")
    document = Document(target)
    table = document.add_table(rows=2, cols=1)
    table.cell(0, 0).text = "Parameter"
    table.cell(1, 0).text = "Temperature"
    format_table(table)
    document.save(target)

    report = audit_document(target)
    assert report["status"] == "FAIL"
    assert any(
        item["status"] == "FAIL" and "caption" in item["detail"].lower()
        for item in report["checks"]
    )



def test_custom_format_profile_controls_template_and_quality_audit(tmp_path: Path) -> None:
    import json

    profile = {
        "profile_version": "1.0",
        "profile_id": "TEST_JOURNAL_PROFILE",
        "source_url": "https://journal.example/author-guidelines",
        "source_retrieved_at": "2026-11-09",
        "article_type": "Research Article",
        "font_family": "Arial",
        "page_size_mm": {"width": 215.9, "height": 279.4},
        "margins_inches": {"top": 0.8, "bottom": 0.8, "left": 0.9, "right": 0.9},
        "font_sizes_pt": {
            "body": 11, "title": 15, "caption": 9, "references": 9,
            "table": 8, "header_footer": 9
        },
        "line_spacing": {
            "body": 1.5, "caption": 1, "references": 1,
            "table": 1, "figure_image": 1, "header_footer": 1
        },
        "columns": 1,
        "line_numbering": False,
        "page_numbering": True,
        "style_overrides": {
            "Normal": {"alignment": "JUSTIFY", "first_line_indent_in": 0.25}
        }
    }
    profile_path = tmp_path / "test-journal.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    target = create_template(tmp_path / "journal.docx", profile_path=profile_path)

    report = audit_document(target, profile_path=profile_path)
    assert report["profile_id"] == "TEST_JOURNAL_PROFILE"
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["summary"]["failed"] == 0
    assert audit_document(target)["status"] == "FAIL"


def test_invalid_format_profile_is_rejected(tmp_path: Path) -> None:
    import json

    profile_path = tmp_path / "invalid.json"
    profile_path.write_text(json.dumps({
        "profile_id": "BROKEN",
        "unexpected_property": True
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown format profile key"):
        create_template(tmp_path / "broken.docx", profile_path=profile_path)


def test_format_profile_rejects_invalid_style_override_types(tmp_path: Path) -> None:
    import json

    profile_path = tmp_path / "invalid-style.json"
    profile_path.write_text(json.dumps({
        "profile_id": "INVALID_STYLE_PROFILE",
        "source_url": "https://journal.example/author-guidelines",
        "source_retrieved_at": "2026-11-10",
        "article_type": "Research Article",
        "style_overrides": {
            "Normal": {"size_pt": "11"}
        }
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid size_pt"):
        create_template(tmp_path / "invalid.docx", profile_path=profile_path)

    invalid_alignment = {
        "profile_id": "INVALID_ALIGNMENT_PROFILE",
        "source_url": "https://journal.example/author-guidelines",
        "source_retrieved_at": "2026-11-10",
        "article_type": "Research Article",
        "style_overrides": {"Normal": {"alignment": ["JUSTIFY"]}},
    }
    alignment_path = tmp_path / "invalid-alignment.json"
    alignment_path.write_text(json.dumps(invalid_alignment), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid alignment"):
        create_template(tmp_path / "invalid-alignment.docx", profile_path=alignment_path)


def test_author_figure_insertion_honours_selected_profile(tmp_path: Path) -> None:
    import json

    profile = {
        "profile_id": "FIGURE_TEST_PROFILE",
        "source_url": "https://journal.example/author-guidelines",
        "source_retrieved_at": "2026-11-09",
        "article_type": "Research Article",
        "font_family": "Arial",
        "page_size_mm": {"width": 210, "height": 297},
        "margins_inches": {"top": 1, "bottom": 1, "left": 1, "right": 1},
        "font_sizes_pt": {"body": 11, "title": 14, "caption": 9, "references": 9, "table": 8, "header_footer": 9},
        "line_spacing": {"body": 1.5, "caption": 1, "references": 1, "table": 1, "figure_image": 1, "header_footer": 1},
        "columns": 1,
        "line_numbering": False,
        "page_numbering": False,
        "style_overrides": {},
    }
    profile_path = tmp_path / "journal.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    source = create_template(tmp_path / "source.docx", profile_path=profile_path)
    document = Document(source)
    document.add_paragraph("See Figure 2 for the measured result.")
    document.save(source)
    image_path = tmp_path / "author-figure.png"
    _image(image_path)
    output = tmp_path / "with-figure.docx"

    insert_figure_after_first_citation(
        source, image_path, 2, "Author supplied caption.",
        output, profile_path=profile_path,
    )
    report = audit_document(output, profile_path=profile_path)
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["profile_id"] == "FIGURE_TEST_PROFILE"


def test_journal_profile_requires_official_source_provenance(tmp_path: Path) -> None:
    import json

    profile = {
        "profile_id": "JOURNAL_PROFILE_WITHOUT_SOURCE",
    }
    path = tmp_path / "missing-provenance.json"
    path.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="require source_url"):
        create_template(tmp_path / "invalid.docx", profile_path=path)


def test_full_markdown_to_docx_build_with_supplied_figure_and_table(tmp_path: Path) -> None:
    import json

    markdown = tmp_path / "manuscript.md"
    markdown.write_text(
        "# A Test Manuscript\n\n"
        "## Abstract\n\n"
        "A concise abstract.\n\n"
        "## Introduction\n\n"
        "The result is shown in Figure 1.\n\n"
        "[[FIGURE:fig1]]\n\n"
        "## Results\n\n"
        "The conditions are summarized in Table 1.\n\n"
        "Table 1. Experimental conditions.\n\n"
        "| Parameter | Value |\n"
        "| --- | --- |\n"
        "| Temperature | 25 °C |\n\n"
        "## References\n\n"
        "[1] A verified reference.\n",
        encoding="utf-8",
    )
    image = tmp_path / "author-figure.png"
    source_hash = _image(image)
    manifest = tmp_path / "figures.json"
    manifest.write_text(json.dumps({
        "figures": [{
            "id": "fig1", "number": 1, "path": str(image),
            "caption": "Figure 1. Author-supplied experimental result."
        }]
    }), encoding="utf-8")
    output = tmp_path / "manuscript.docx"

    result = build_manuscript_docx(
        markdown, output, figures_manifest=manifest
    )
    assert result["figures_inserted"] == 1
    assert result["tables_inserted"] == 1
    assert result["qc"]["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert result["qc"]["summary"]["failed"] == 0
    assert hashlib.sha256(image.read_bytes()).hexdigest() == source_hash
    document = Document(output)
    assert any(p.text.startswith("A Test Manuscript") for p in document.paragraphs)
    assert any(p.text.startswith("Figure 1.") for p in document.paragraphs)
    assert any(p.text.startswith("Table 1.") for p in document.paragraphs)
    assert len(document.tables) == 1


def test_full_docx_builder_rejects_missing_figure_citation_and_overwrite(tmp_path: Path) -> None:
    import json

    markdown = tmp_path / "manuscript.md"
    markdown.write_text(
        "# Manuscript\n\n## Results\n\n[[FIGURE:fig1]]\n",
        encoding="utf-8",
    )
    image = tmp_path / "author-figure.png"
    _image(image)
    manifest = tmp_path / "figures.json"
    manifest.write_text(json.dumps({
        "figures": [{
            "id": "fig1", "number": 1, "path": str(image),
            "caption": "Author-provided caption."
        }]
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="no preceding in-text citation"):
        build_manuscript_docx(markdown, tmp_path / "out.docx", figures_manifest=manifest)

    clean = tmp_path / "clean.md"
    clean.write_text("# Manuscript\n\nA paragraph.\n", encoding="utf-8")
    output = tmp_path / "existing.docx"
    output.write_bytes(b"do not overwrite")
    with pytest.raises(FileExistsError):
        build_manuscript_docx(clean, output)


def test_full_docx_builder_requires_caption_for_each_table(tmp_path: Path) -> None:
    markdown = tmp_path / "table.md"
    markdown.write_text(
        "# Manuscript\n\n## Results\n\n"
        "The values are shown in Table 1.\n\n"
        "| A | B |\n| --- | --- |\n| 1 | 2 |\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="preceding 'Table N.' caption"):
        build_manuscript_docx(markdown, tmp_path / "table.docx")


def test_full_docx_builder_joins_wrapped_paragraphs_and_preserves_sub_super_scripts(tmp_path: Path) -> None:
    markdown = tmp_path / "chemistry.md"
    markdown.write_text(
        "# Manuscript\n\n## Introduction\n\n"
        "The interfacial water structure changes\n"
        "under different electrolyte conditions.\n\n"
        "The molecular formula is H<sub>2</sub>O and the oxidation state is Fe<sup>3+</sup>.\n",
        encoding="utf-8",
    )
    output = tmp_path / "chemistry.docx"
    result = build_manuscript_docx(markdown, output)
    assert result["qc"]["status"] == "PASS_WITH_VISUAL_REVIEW"
    document = Document(output)
    body = next(p for p in document.paragraphs if p.text.startswith("The interfacial"))
    assert body.text == "The interfacial water structure changes under different electrolyte conditions."
    chemistry = next(p for p in document.paragraphs if p.text.startswith("The molecular"))
    assert chemistry.text == "The molecular formula is H2O and the oxidation state is Fe3+."
    assert any(run.font.subscript for run in chemistry.runs)
    assert any(run.font.superscript for run in chemistry.runs)




@pytest.mark.parametrize("figure_number", [3, 4])
def test_figure_only_docx_is_number_agnostic_and_contains_only_figure_and_caption(
    tmp_path: Path, figure_number: int
) -> None:
    import json

    figure_id = f"fig{figure_number}"
    markdown = tmp_path / f"figure{figure_number}_only.md"
    markdown.write_text(f"[[FIGURE:{figure_id}]]\n", encoding="utf-8")
    image = tmp_path / f"figure{figure_number}.png"
    source_hash = _image(image)
    manifest = tmp_path / f"figures{figure_number}.json"
    caption = f"Figure {figure_number}. Machine learning interatomic potential validation."
    manifest.write_text(json.dumps({
        "figures": [{
            "id": figure_id, "number": figure_number, "path": str(image), "caption": caption
        }]
    }), encoding="utf-8")
    output = tmp_path / f"Figure_{figure_number}_with_caption.docx"

    result = build_manuscript_docx(
        markdown, output, figures_manifest=manifest, figure_only=True
    )

    document = Document(output)
    visible_body_paragraphs = [
        p for p in document.paragraphs
        if p.text.strip() or p._p.xpath(".//w:drawing")
    ]
    assert len(visible_body_paragraphs) == 2
    assert visible_body_paragraphs[0]._p.xpath(".//w:drawing")
    assert visible_body_paragraphs[1].text == caption
    assert len(document.inline_shapes) == 1
    assert visible_body_paragraphs[1].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert result["figures_inserted"] == 1
    assert result["qc"]["summary"]["failed"] == 0
    assert hashlib.sha256(image.read_bytes()).hexdigest() == source_hash
    assert not any(
        "PAGE" in (node.text or "")
        for section in document.sections
        for paragraph in section.footer.paragraphs
        for node in paragraph._p.iter()
    )


def test_figure_only_docx_requires_exactly_one_figure(tmp_path: Path) -> None:
    import json

    markdown = tmp_path / "two_figures.md"
    markdown.write_text("[[FIGURE:fig3]]\n[[FIGURE:fig4]]\n", encoding="utf-8")
    manifest = tmp_path / "two_figures.json"
    manifest.write_text(json.dumps({"figures": [
        {"id": "fig3", "number": 3, "path": "not-read.png", "caption": "Figure 3. Caption."},
        {"id": "fig4", "number": 4, "path": "not-read.png", "caption": "Figure 4. Caption."},
    ]}), encoding="utf-8")

    with pytest.raises(ValueError, match="exactly one figure manifest entry"):
        build_manuscript_docx(
            markdown, tmp_path / "two_figures.docx",
            figures_manifest=manifest, figure_only=True
        )


def test_figure_only_docx_rejects_manuscript_template_scaffolding(tmp_path: Path) -> None:
    import json

    markdown = tmp_path / "bad_figure_only.md"
    markdown.write_text(
        "# Abstract\n\n[Write the abstract here.]\n\n[[FIGURE:fig3]]\n",
        encoding="utf-8",
    )
    image = tmp_path / "figure3.png"
    _image(image)
    manifest = tmp_path / "figures.json"
    manifest.write_text(json.dumps({
        "figures": [{
            "id": "fig3", "number": 3, "path": str(image), "caption": "Figure 3. Caption."
        }]
    }), encoding="utf-8")

    with pytest.raises(ValueError, match="figure_only source must contain only"):
        build_manuscript_docx(
            markdown, tmp_path / "bad.docx", figures_manifest=manifest, figure_only=True
        )



@pytest.mark.parametrize("figure_number", [3, 4, 12])
def test_direct_standalone_figure_builder_creates_only_image_and_justified_caption(
    tmp_path: Path, figure_number: int
) -> None:
    image = tmp_path / f"source-figure-{figure_number}.png"
    image_hash = _image(image)
    caption = (
        f"Figure {figure_number}. Original author-supplied result with panel descriptions "
        "and experimental details grounded in the manuscript."
    )
    output = tmp_path / f"Figure_{figure_number}_with_caption.docx"

    result = build_standalone_figure_docx(image, figure_number, caption, output)

    document = Document(output)
    visible = [
        paragraph for paragraph in document.paragraphs
        if paragraph.text.strip() or paragraph._p.xpath(".//w:drawing")
    ]
    assert len(visible) == 2
    assert visible[0]._p.xpath(".//w:drawing")
    assert visible[1].text == caption
    assert visible[1].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert len(document.inline_shapes) == 1
    assert not document.tables
    assert result["qc"]["summary"]["failed"] == 0
    assert result["qc"]["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert hashlib.sha256(image.read_bytes()).hexdigest() == image_hash
    assert not any(
        "PAGE" in (node.text or "")
        for section in document.sections
        for paragraph in section.footer.paragraphs
        for node in paragraph._p.iter()
    )


def test_direct_standalone_figure_builder_rejects_mismatched_caption_number(
    tmp_path: Path,
) -> None:
    image = tmp_path / "figure.png"
    _image(image)
    with pytest.raises(ValueError, match="not Figure 4"):
        build_standalone_figure_docx(
            image, 4, "Figure 3. Wrong figure number.", tmp_path / "wrong.docx"
        )


def test_direct_standalone_figure_builder_does_not_overwrite_output(tmp_path: Path) -> None:
    image = tmp_path / "figure.png"
    _image(image)
    output = tmp_path / "existing.docx"
    output.write_bytes(b"keep existing")
    with pytest.raises(FileExistsError):
        build_standalone_figure_docx(image, 4, "Caption text.", output)
