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


def test_captions_and_references_are_single_spaced() -> None:
    from smaf.manuscript.formatting import SINGLE, SINGLE_SPACED_STYLES

    assert {"SMAF Figure Caption", "SMAF Table Caption", "SMAF References"} <= SINGLE_SPACED_STYLES
    # Style-level assertions are independent of renderer-specific pagination.
    from docx import Document
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as tmp:
        output = create_template(Path(tmp) / "spacing.docx")
        document = Document(output)
        for name in SINGLE_SPACED_STYLES:
            assert document.styles[name].paragraph_format.line_spacing == SINGLE


def test_template_does_not_append_detached_figure_caption_section(tmp_path: Path) -> None:
    output = create_template(tmp_path / "no_end_figure_block.docx")
    document = Document(output)
    assert not any("Figure captions" in paragraph.text for paragraph in document.paragraphs)
    assert not any("Table captions" in paragraph.text for paragraph in document.paragraphs)


def test_insert_figure_after_first_citation_and_keep_caption_together(tmp_path: Path) -> None:
    import json
    from PIL import Image
    from smaf.manuscript.formatting import insert_figure_after_first_citation

    source = create_template(tmp_path / "source.docx")
    document = Document(source)
    document.add_paragraph("The phase assignment is summarised in Figure 1.")
    document.add_paragraph("The following paragraph discusses the result.")
    document.save(source)

    image_path = tmp_path / "Figure_1.png"
    Image.new("RGB", (120, 80), "white").save(image_path)
    qc_path = tmp_path / "Figure_1.qc.json"
    qc_path.write_text(json.dumps({
        "status": "PASS_WITH_VISUAL_REVIEW",
        "files": {"png": str(image_path), "tif": str(tmp_path / "Figure_1.tif")}
    }), encoding="utf-8")

    output = insert_figure_after_first_citation(
        source, image_path, 1, "Phase assignment from XRD.", qc_path,
        tmp_path / "with_figure.docx",
    )
    result = Document(output)
    paras = result.paragraphs
    citation_index = next(i for i, p in enumerate(paras) if "Figure 1" in p.text)
    assert paras[citation_index + 1]._p.xpath(".//w:drawing")
    caption = paras[citation_index + 2]
    assert caption.style.name == "SMAF Figure Caption"
    assert caption.text.startswith("Figure 1. Phase assignment")
    assert paras[citation_index + 1].paragraph_format.keep_with_next is True
    assert caption.paragraph_format.keep_together is True
    assert caption.paragraph_format.line_spacing == 1.0


def test_insert_figure_requires_passing_qc_report(tmp_path: Path) -> None:
    import json
    from PIL import Image
    import pytest
    from smaf.manuscript.formatting import insert_figure_after_first_citation

    source = create_template(tmp_path / "source.docx")
    document = Document(source)
    document.add_paragraph("See Figure 1.")
    document.save(source)
    image_path = tmp_path / "Figure_1.png"
    Image.new("RGB", (20, 20), "white").save(image_path)
    qc_path = tmp_path / "Figure_1.qc.json"
    qc_path.write_text(json.dumps({"status": "FAIL", "files": {"png": str(image_path)}}), encoding="utf-8")
    with pytest.raises(ValueError, match="QC report"):
        insert_figure_after_first_citation(
            source, image_path, 1, "Caption.", qc_path, tmp_path / "should_not_exist.docx"
        )


def test_multiple_figures_cited_in_one_paragraph_keep_order_and_pass_qc(tmp_path: Path) -> None:
    import json
    from PIL import Image
    from smaf.manuscript.formatting import insert_figure_after_first_citation

    source = create_template(tmp_path / "source.docx")
    document = Document(source)
    document.add_paragraph("The two complementary datasets are shown in Figure 1 and Figure 2.")
    document.save(source)

    outputs = []
    for number in (1, 2):
        image_path = tmp_path / f"Figure_{number}.png"
        Image.new("RGB", (600, 350), "white").save(image_path)
        qc_path = tmp_path / f"Figure_{number}.qc.json"
        qc_path.write_text(json.dumps({
            "status": "PASS_WITH_VISUAL_REVIEW",
            "files": {"png": str(image_path)}
        }), encoding="utf-8")
        next_doc = tmp_path / f"with_figure_{number}.docx"
        outputs.append(insert_figure_after_first_citation(
            source if number == 1 else outputs[-1],
            image_path, number, f"Description for Figure {number}.",
            qc_path, next_doc,
        ))

    result = Document(outputs[-1])
    paras = result.paragraphs
    citation_index = next(i for i, p in enumerate(paras) if "Figure 1 and Figure 2" in p.text)
    assert paras[citation_index + 1].style.name == "SMAF Figure Image"
    assert paras[citation_index + 2].text.startswith("Figure 1.")
    assert paras[citation_index + 3].style.name == "SMAF Figure Image"
    assert paras[citation_index + 4].text.startswith("Figure 2.")
    report = audit_document(outputs[-1])
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW", report


def test_template_title_and_hyperlinks_have_no_blue_theme_decoration(tmp_path: Path) -> None:
    from docx.oxml.ns import qn

    output = create_template(tmp_path / "plain_title.docx")
    document = Document(output)
    title_style = document.styles["Title"]
    assert str(title_style.font.color.rgb).upper() == "000000"
    assert title_style._element.pPr is None or title_style._element.pPr.find(qn("w:pBdr")) is None
    assert title_style._element.pPr is None or title_style._element.pPr.find(qn("w:shd")) is None
    hyperlink_style = document.styles["Hyperlink"]
    assert str(hyperlink_style.font.color.rgb).upper() == "000000"


def test_qc_rejects_title_style_theme_border(tmp_path: Path) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    output = create_template(tmp_path / "blue_title_border.docx")
    document = Document(output)
    p_pr = document.styles["Title"]._element.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:color"), "4472C4")
    borders.append(bottom)
    p_pr.append(borders)
    document.save(output)
    report = audit_document(output)
    assert report["status"] == "FAIL"
    assert any("paragraph borders" in item["check"] for item in report["checks"])


def test_qc_rejects_theme_blue_hyperlink_style(tmp_path: Path) -> None:
    from docx.enum.dml import MSO_THEME_COLOR_INDEX

    output = create_template(tmp_path / "blue_hyperlink_style.docx")
    document = Document(output)
    document.styles["Hyperlink"].font.color.theme_color = MSO_THEME_COLOR_INDEX.ACCENT_1
    document.save(output)
    report = audit_document(output)
    assert report["status"] == "FAIL"
    assert any("Hyperlink styles" in item["check"] for item in report["checks"])
