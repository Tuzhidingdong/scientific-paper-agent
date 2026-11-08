import hashlib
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
        "pdf_font_audit": {"status": "PASS", "tool": "pdffonts", "fonts": [{
                "name": "ABCDEF+Arial",
                "type": "TrueType",
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }]},
        "files": {"png": str(image_path), "tif": str(tmp_path / "Figure_1.tif")},
        "output_hashes": {
            "png": {
                "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
                "size_bytes": image_path.stat().st_size,
            }
        },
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


def test_insert_figure_rejects_image_modified_after_qc(tmp_path: Path) -> None:
    import json
    import pytest
    from PIL import Image
    from smaf.manuscript.formatting import insert_figure_after_first_citation

    source = create_template(tmp_path / "source.docx")
    document = Document(source)
    document.add_paragraph("See Figure 1.")
    document.save(source)
    image_path = tmp_path / "Figure_1.png"
    Image.new("RGB", (120, 80), "white").save(image_path)
    qc_path = tmp_path / "Figure_1.qc.json"
    qc_path.write_text(json.dumps({
        "status": "PASS_WITH_VISUAL_REVIEW",
        "pdf_font_audit": {"status": "PASS", "tool": "pdffonts", "fonts": [{
                "name": "ABCDEF+Arial",
                "type": "TrueType",
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }]},
        "files": {"png": str(image_path)},
        "output_hashes": {
            "png": {
                "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
                "size_bytes": image_path.stat().st_size,
            }
        },
    }), encoding="utf-8")
    image_path.write_bytes(b"modified after quality control")

    with pytest.raises(ValueError, match="bytes do not match the QC report"):
        insert_figure_after_first_citation(
            source, image_path, 1, "Caption.", qc_path, tmp_path / "must_not_exist.docx"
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
            "pdf_font_audit": {"status": "PASS", "tool": "pdffonts", "fonts": [{
                "name": "ABCDEF+Arial",
                "type": "TrueType",
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }]},
            "files": {"png": str(image_path)},
            "output_hashes": {
                "png": {
                    "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
                    "size_bytes": image_path.stat().st_size,
                }
            },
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



def test_xml_qc_sees_blue_hyperlink_run_and_normaliser_repairs_it(tmp_path: Path) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from smaf.manuscript.formatting import normalise_document_file

    source = create_template(tmp_path / "hyperlink_source.docx")
    document = Document(source)
    paragraph = next(p for p in document.paragraphs if p.text.startswith("[Write the abstract"))
    relationship_id = document.part.relate_to(
        "https://example.com", RT.HYPERLINK, is_external=True
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship_id)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    fonts.set(qn("w:ascii"), "Arial")
    fonts.set(qn("w:hAnsi"), "Arial")
    properties.append(fonts)
    colour = OxmlElement("w:color")
    colour.set(qn("w:val"), "0563C1")
    colour.set(qn("w:themeColor"), "hyperlink")
    properties.append(colour)
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), "30")
    properties.append(size)
    run.append(properties)
    text = OxmlElement("w:t")
    text.text = "blue hyperlink"
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    document.save(source)

    original_report = audit_document(source)
    assert original_report["status"] == "FAIL"
    assert any("Nested hyperlink runs" in item["check"] for item in original_report["checks"])

    normalised = normalise_document_file(source, tmp_path / "hyperlink_fixed.docx")
    fixed_report = audit_document(normalised)
    assert fixed_report["status"] == "PASS_WITH_VISUAL_REVIEW", fixed_report
    assert "blue hyperlink" in "".join(
        node.text or "" for part in Document(normalised).part.package.parts
        if getattr(part, "_element", None) is not None
        for node in part._element.iter(qn("w:t"))
    )


def test_manuscript_content_qc_rejects_internal_figure_certificate(tmp_path: Path) -> None:
    from smaf.manuscript.formatting import audit_manuscript_content

    output = tmp_path / "internal_report_in_manuscript.docx"
    document = Document()
    document.add_paragraph("SMAF Figure Quality Control & Provenance Certificate")
    document.add_paragraph("QC Compliance Status PASS_WITH_VISUAL_REVIEW")
    document.add_paragraph("Source Artifact IDs ART-9213b04efdf5bc87")
    document.save(output)

    report = audit_manuscript_content(output)
    assert report["status"] == "FAIL"
    assert len(report["errors"]) >= 3


def test_figure_and_caption_document_class_rejects_unrequested_sections(tmp_path: Path) -> None:
    from PIL import Image
    from smaf.manuscript.formatting import audit_manuscript_content

    output = tmp_path / "figure_with_extra_section.docx"
    image_path = tmp_path / "figure.png"
    Image.new("RGB", (80, 60), "white").save(image_path)
    document = Document()
    document.add_paragraph().add_run().add_picture(str(image_path))
    document.add_paragraph("Figure 4. Machine-learning validation and metadynamics results.")
    document.add_paragraph("2.4 Atomistic Insights into Phase Transition Dynamics")
    document.save(output)

    report = audit_manuscript_content(output, "figure_and_caption")
    assert report["status"] == "FAIL"
    assert any("non-caption body text" in item for item in report["errors"])


def test_figure_and_caption_document_class_accepts_only_figure_and_caption(tmp_path: Path) -> None:
    from PIL import Image
    from smaf.manuscript.formatting import audit_manuscript_content

    output = tmp_path / "figure_caption_only.docx"
    image_path = tmp_path / "figure.png"
    Image.new("RGB", (80, 60), "white").save(image_path)
    document = Document()
    document.add_paragraph().add_run().add_picture(str(image_path))
    document.add_paragraph("Figure 4. Machine-learning validation and metadynamics results.")
    document.save(output)

    report = audit_manuscript_content(output, "figure_and_caption")
    assert report["status"] == "PASS", report



def test_content_qc_rejects_unrequested_top_level_paper_section(tmp_path: Path) -> None:
    from smaf.manuscript.formatting import audit_manuscript_content

    output = tmp_path / "unrequested_section.docx"
    document = Document()
    document.add_paragraph("Results", style="Heading 1")
    document.add_paragraph("Evidence-based results.")
    document.add_paragraph("Computational Methods", style="Heading 1")
    document.add_paragraph("Unrequested methods prose.")
    document.save(output)

    report = audit_manuscript_content(
        output, "manuscript_fragment", ["results"], "original_research"
    )
    assert report["status"] == "FAIL"
    assert any("Unrequested manuscript section heading" in item for item in report["errors"])


def test_content_qc_accepts_requested_section_and_its_subsection(tmp_path: Path) -> None:
    from smaf.manuscript.formatting import audit_manuscript_content

    output = tmp_path / "requested_section.docx"
    document = Document()
    document.add_paragraph("Results", style="Heading 1")
    document.add_paragraph("Atomistic transition analysis", style="Heading 2")
    document.add_paragraph("Evidence-based results.")
    document.save(output)

    report = audit_manuscript_content(
        output, "academic_section", ["results"], "original_research"
    )
    assert report["status"] == "PASS", report


def test_table_and_caption_content_class_requires_editable_table(tmp_path: Path) -> None:
    from smaf.manuscript.formatting import audit_manuscript_content

    output = tmp_path / "table_caption.docx"
    document = Document()
    document.add_paragraph("Table 1. Summary of test conditions.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Condition"
    table.cell(0, 1).text = "Value"
    document.add_paragraph("Note: Values are representative.")
    document.save(output)

    report = audit_manuscript_content(output, "table_and_caption", ["table_and_caption"])
    assert report["status"] == "PASS", report



def test_docx_qc_clis_accept_declared_document_class_and_components(
    tmp_path: Path, monkeypatch
) -> None:
    import sys
    import smaf.manuscript.formatting as formatting

    observed = {}

    def fake_audit_document(path, document_class, requested_components):
        observed["formatting"] = (path, document_class, requested_components)
        return {"status": "PASS_WITH_VISUAL_REVIEW", "checks": []}

    def fake_audit_content(path, document_class, requested_components, article_type):
        observed["content"] = (path, document_class, requested_components, article_type)
        return {"status": "PASS", "errors": []}

    monkeypatch.setattr(formatting, "audit_document", fake_audit_document)
    monkeypatch.setattr(formatting, "audit_manuscript_content", fake_audit_content)
    monkeypatch.setattr(sys, "argv", [
        "smaf-manuscript-qc", str(tmp_path / "Figure_4.docx"),
        "--document-class", "figure_and_caption",
        "--component", "figure_and_caption",
    ])
    assert formatting.qc_main() == 0

    monkeypatch.setattr(sys, "argv", [
        "smaf-manuscript-content-qc", str(tmp_path / "Figure_4.docx"),
        "--document-class", "figure_and_caption",
        "--component", "figure_and_caption",
        "--article-type", "original_research",
    ])
    assert formatting.manuscript_content_qc_main() == 0

    assert observed["formatting"] == (
        str(tmp_path / "Figure_4.docx"), "figure_and_caption", ["figure_and_caption"]
    )
    assert observed["content"] == (
        str(tmp_path / "Figure_4.docx"), "figure_and_caption",
        ["figure_and_caption"], "original_research"
    )
