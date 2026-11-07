from pathlib import Path

from docx import Document
from docx.shared import RGBColor

from smaf.manuscript.formatting import audit_document, create_template


def test_generated_template_passes_baseline(tmp_path: Path) -> None:
    output = create_template(tmp_path / "baseline.docx")
    report = audit_document(output)
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW", report


def test_template_refuses_to_overwrite_without_force(tmp_path: Path) -> None:
    output = create_template(tmp_path / "baseline.docx")
    try:
        create_template(output)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Existing template was overwritten without --force")


def test_qc_detects_blue_text(tmp_path: Path) -> None:
    output = create_template(tmp_path / "blue.docx")
    document = Document(output)
    body = next(p for p in document.paragraphs if p.text.startswith("[Write the abstract"))
    body.runs[0].font.color.rgb = RGBColor(0, 0, 255)
    document.save(output)
    report = audit_document(output)
    assert report["status"] == "FAIL"
    assert any("colour" in item["detail"] for item in report["checks"])


def test_qc_detects_single_spacing_override(tmp_path: Path) -> None:
    output = create_template(tmp_path / "single.docx")
    document = Document(output)
    body = next(p for p in document.paragraphs if p.text.startswith("[Write the abstract"))
    body.paragraph_format.line_spacing = 1.0
    document.save(output)
    report = audit_document(output)
    assert report["status"] == "FAIL"
    assert any("line spacing" in item["detail"] for item in report["checks"])


def test_qc_detects_theme_blue_font(tmp_path: Path) -> None:
    from docx.enum.dml import MSO_THEME_COLOR_INDEX

    output = create_template(tmp_path / "theme_blue.docx")
    document = Document(output)
    body = next(p for p in document.paragraphs if p.text.startswith("[Write the abstract"))
    body.runs[0].font.color.theme_color = MSO_THEME_COLOR_INDEX.ACCENT_1
    document.save(output)
    report = audit_document(output)
    assert report["status"] == "FAIL"
    assert any("THEME:" in item["detail"] for item in report["checks"])


def test_qc_detects_heading_level_four(tmp_path: Path) -> None:
    output = create_template(tmp_path / "heading_four.docx")
    document = Document(output)
    document.add_paragraph("Too deep", style="Heading 4")
    document.save(output)
    report = audit_document(output)
    assert report["status"] == "FAIL"
    assert any("heading levels" in item["check"] for item in report["checks"])



def test_qc_accepts_native_list_paragraph_style(tmp_path: Path) -> None:
    output = create_template(tmp_path / "list.docx")
    document = Document(output)
    document.add_paragraph("Native list item", style="List Paragraph")
    document.save(output)
    report = audit_document(output)
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW", report
