from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PIL import Image

from smaf.manuscript.formatting import audit_document, build_standalone_figure_docx


def _image(path: Path) -> None:
    Image.new("RGB", (320, 180), "white").save(path)


def test_standalone_figure_builder_emits_only_one_image_and_justified_caption(
    tmp_path: Path,
) -> None:
    image = tmp_path / "figure4.png"
    output = tmp_path / "figure4.docx"
    _image(image)

    result = build_standalone_figure_docx(
        image, 4, "Electrochemical performance under the tested conditions.", output
    )

    assert result["qc"]["status"] == "PASS_WITH_VISUAL_REVIEW"
    checks = {item["check"]: item for item in result["qc"]["checks"]}
    assert checks["Standalone figure deliverable contains only one image and its caption"]["status"] == "PASS"
    doc = Document(output)
    assert len(doc.inline_shapes) == 1
    assert len([p for p in doc.paragraphs if p.text.strip()]) == 1
    assert doc.paragraphs[-1].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY


def test_standalone_scope_qc_rejects_header_and_footer_content(tmp_path: Path) -> None:
    image = tmp_path / "figure4.png"
    output = tmp_path / "figure4.docx"
    _image(image)
    build_standalone_figure_docx(image, 4, "Caption text.", output)

    doc = Document(output)
    doc.sections[0].header.paragraphs[0].text = "Unrequested manuscript title"
    doc.sections[0].footer.paragraphs[0].text = "Page 1"
    doc.save(output)

    report = audit_document(output)
    scope_check = next(
        item for item in report["checks"]
        if item["check"] == "Standalone figure deliverable contains only one image and its caption"
    )
    assert scope_check["status"] == "FAIL"
    assert "header content" in scope_check["detail"]
    assert "footer content" in scope_check["detail"]


def test_standalone_scope_qc_rejects_caption_alignment_override(tmp_path: Path) -> None:
    image = tmp_path / "figure4.png"
    output = tmp_path / "figure4.docx"
    _image(image)
    build_standalone_figure_docx(image, 4, "Caption text.", output)

    doc = Document(output)
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.LEFT
    doc.save(output)

    report = audit_document(output)
    scope_check = next(
        item for item in report["checks"]
        if item["check"] == "Standalone figure deliverable contains only one image and its caption"
    )
    assert scope_check["status"] == "FAIL"
    assert "must be justified" in scope_check["detail"]
