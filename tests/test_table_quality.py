from __future__ import annotations

from pathlib import Path

from docx import Document

from smaf.manuscript.formatting import audit_document, create_template
from smaf.manuscript.table_quality import audit_table_layout, configure_editable_table


def _table_document(tmp_path: Path, *, width_delta: int = 0) -> Path:
    output = create_template(tmp_path / "table_baseline.docx")
    document = Document(output)
    caption = document.add_paragraph(
        "Table 1. Summary of experimental conditions.", style="SMAF Table Caption"
    )
    caption.paragraph_format.keep_with_next = True
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Condition"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Temperature"
    table.cell(1, 1).text = "298 K"
    section = document.sections[0]
    available = round(
        (section.page_width.emu - section.left_margin.emu - section.right_margin.emu) / 635
    )
    widths = [available // 2, available - available // 2]
    if width_delta:
        widths[-1] += width_delta
    configure_editable_table(
        table,
        available + max(width_delta, 0),
        column_widths_twips=widths,
    )
    document.save(output)
    return output


def test_configured_editable_table_passes_structural_and_manuscript_qc(tmp_path: Path) -> None:
    output = _table_document(tmp_path)
    report = audit_table_layout(Document(output))
    assert report["status"] == "PASS", report
    assert report["table_count"] == 1
    assert Document(output).tables[0].cell(0, 0).paragraphs[0].style.name == "SMAF Table Text"

    manuscript_report = audit_document(output)
    assert manuscript_report["status"] == "PASS_WITH_VISUAL_REVIEW", manuscript_report
    table_check = next(
        item for item in manuscript_report["checks"]
        if item["check"] == "Editable table dimensions, captions and pagination structure"
    )
    assert table_check["status"] == "PASS"


def test_table_qc_rejects_missing_repeating_header_and_splittable_row(tmp_path: Path) -> None:
    output = _table_document(tmp_path)
    document = Document(output)
    table = document.tables[0]
    header = table.rows[0]._tr.get_or_add_trPr().find(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tblHeader"
    )
    assert header is not None
    header.getparent().remove(header)
    row_properties = table.rows[1]._tr.get_or_add_trPr()
    cant_split = row_properties.find(
        "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}cantSplit"
    )
    assert cant_split is not None
    cant_split.getparent().remove(cant_split)
    document.save(output)

    report = audit_table_layout(Document(output))
    assert report["status"] == "FAIL"
    assert any("repeating header" in error for error in report["errors"])
    assert any("row splitting must be disabled" in error for error in report["errors"])


def test_table_qc_rejects_width_overflow_and_orphan_caption(tmp_path: Path) -> None:
    output = _table_document(tmp_path, width_delta=120)
    report = audit_table_layout(Document(output))
    assert report["status"] == "FAIL"
    assert any("exceeds printable width" in error for error in report["errors"])

    orphan = create_template(tmp_path / "orphan_caption.docx")
    doc = Document(orphan)
    caption = doc.add_paragraph(
        "Table 2. This caption has no table.", style="SMAF Table Caption"
    )
    caption.paragraph_format.keep_with_next = True
    doc.save(orphan)
    orphan_report = audit_table_layout(Document(orphan))
    assert orphan_report["status"] == "FAIL"
    assert any("orphaned SMAF Table Caption" in error for error in orphan_report["errors"])


def test_table_qc_rejects_cell_paragraphs_with_normal_body_indent(tmp_path: Path) -> None:
    output = _table_document(tmp_path)
    document = Document(output)
    document.tables[0].cell(1, 0).paragraphs[0].style = document.styles["Normal"]
    document.save(output)

    report = audit_table_layout(Document(output))
    assert report["status"] == "FAIL"
    assert any("SMAF Table Text" in error for error in report["errors"])


def test_table_formatter_rejects_invalid_margin_and_overwide_columns() -> None:
    document = Document()
    table = document.add_table(rows=1, cols=2)
    try:
        configure_editable_table(table, 9000, cell_margin_twips=10)
    except ValueError as exc:
        assert "cell_margin_twips" in str(exc)
    else:
        raise AssertionError("Invalid cell margin was accepted")

    try:
        configure_editable_table(table, 9000, column_widths_twips=[5000, 5000])
    except ValueError as exc:
        assert "exceed" in str(exc)
    else:
        raise AssertionError("Overwide table columns were accepted")
