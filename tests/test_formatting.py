from __future__ import annotations

import hashlib
import json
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


def _qc_report(image_path: Path, report_path: Path, status: str = "PASS_WITH_VISUAL_REVIEW") -> None:
    digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
    report_path.write_text(
        json.dumps({
            "schema_version": "1.0",
            "status": status,
            "files": {"png": str(image_path.resolve())},
            "metadata": {"png": {"sha256": digest}},
            "summary": {"failed": 0 if status == "PASS_WITH_VISUAL_REVIEW" else 1},
        }),
        encoding="utf-8",
    )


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


def test_figure_insertion_requires_matching_qc_report(tmp_path: Path) -> None:
    source = create_template(tmp_path / "source.docx")
    document = Document(source)
    document.add_paragraph("The result is presented in Figure 1.")
    document.save(source)

    image_path = tmp_path / "figure.png"
    Image.new("RGB", (32, 32), "white").save(image_path)
    report_path = tmp_path / "figure-qc.json"
    _qc_report(image_path, report_path, status="FAIL")

    with pytest.raises(ValueError, match="insertion blocked"):
        insert_figure_after_first_citation(
            source, image_path, 1, "Test caption", report_path, tmp_path / "out.docx"
        )


def test_figure_insertion_places_image_after_first_citation_and_audits(tmp_path: Path) -> None:
    source = create_template(tmp_path / "source.docx")
    document = Document(source)
    document.add_paragraph("The result is presented in Figure 1.")
    document.add_paragraph("A later paragraph follows the citation.")
    document.save(source)

    image_path = tmp_path / "figure.png"
    Image.new("RGB", (32, 32), "white").save(image_path)
    report_path = tmp_path / "figure-qc.json"
    _qc_report(image_path, report_path)

    output = insert_figure_after_first_citation(
        source, image_path, 1, "A test caption", report_path, tmp_path / "output.docx"
    )
    result = Document(output)
    texts = [paragraph.text for paragraph in result.paragraphs]
    citation_index = next(i for i, value in enumerate(texts) if "Figure 1" in value)
    assert result.paragraphs[citation_index + 1]._p.xpath(".//w:drawing")
    assert result.paragraphs[citation_index + 2].text.startswith("Figure 1.")
    assert texts.index("A later paragraph follows the citation.") > citation_index + 2
    assert audit_document(output)["status"] == "PASS_WITH_VISUAL_REVIEW"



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

    audited = audit_document(target)
    assert audited["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert audited["summary"]["failed"] == 0
    assert table.style.name == "Table Grid"



def test_figure_insertion_rejects_stale_qc_hash(tmp_path: Path) -> None:
    source = create_template(tmp_path / "source.docx")
    document = Document(source)
    document.add_paragraph("The result is presented in Figure 1.")
    document.save(source)

    image_path = tmp_path / "figure.png"
    Image.new("RGB", (32, 32), "white").save(image_path)
    report_path = tmp_path / "figure-qc.json"
    _qc_report(image_path, report_path)
    Image.new("RGB", (32, 32), "black").save(image_path)

    with pytest.raises(ValueError, match="SHA-256"):
        insert_figure_after_first_citation(
            source, image_path, 1, "Test caption", report_path, tmp_path / "out.docx"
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
