from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

docx = pytest.importorskip("docx")
Image = pytest.importorskip("PIL.Image")
from docx import Document
from docx.shared import RGBColor

from smaf.manuscript.formatting import (
    audit_document,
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
