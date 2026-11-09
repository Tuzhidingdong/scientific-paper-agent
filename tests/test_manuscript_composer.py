from __future__ import annotations

import json
from pathlib import Path

import pytest
from docx import Document

from smaf.manuscript.composer import (
    TEMPLATE_ID, compose_manuscript, create_structured_template,
)


def _package(path: Path, components=None):
    package = {
        "schema_version": "1.0",
        "document": {
            "document_class": "manuscript_fragment",
            "article_type": "original_research",
            "template_id": TEMPLATE_ID,
            "components": components or [
                {"slot": "title", "text": "A test manuscript title"},
                {"slot": "abstract", "paragraphs": ["An abstract paragraph."]},
                {"slot": "introduction", "paragraphs": ["First paragraph.", "Second paragraph."]},
                {"slot": "results", "paragraphs": ["A result paragraph."]},
            ],
        },
    }
    path.write_text(json.dumps(package), encoding="utf-8")
    return package


def test_structured_template_has_stable_slot_bookmarks_and_styles(tmp_path: Path):
    template = create_structured_template(tmp_path / "template.docx")
    doc = Document(template)
    bookmarks = {
        node.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}name")
        for node in doc._element.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}bookmarkStart")
    }
    assert "smaf_slot_title" in bookmarks
    assert "smaf_slot_results" in bookmarks
    assert doc.styles["Title"].font.name == "Times New Roman"
    assert doc.sections[0].page_width.mm == pytest.approx(210, abs=0.2)


def test_composer_fills_template_slots_and_omits_unused_slots(tmp_path: Path):
    package = tmp_path / "draft.manuscript.json"
    _package(package)
    template = create_structured_template(tmp_path / "template.docx")
    output = compose_manuscript(package, template, tmp_path / "draft.docx")
    doc = Document(output)
    texts = [paragraph.text for paragraph in doc.paragraphs]
    assert "A test manuscript title" in texts
    assert "Abstract" in texts
    assert "Introduction" in texts
    assert "Results" in texts
    assert "Discussion" not in texts
    assert not any("smaf_slot_" in text for text in texts)
    assert doc.paragraphs[0].style.name == "Title"


def test_composer_rejects_duplicate_and_unknown_slots(tmp_path: Path):
    package = tmp_path / "bad.manuscript.json"
    components = [
        {"slot": "title", "text": "A title"},
        {"slot": "title", "text": "A second title"},
    ]
    _package(package, components)
    template = create_structured_template(tmp_path / "template.docx")
    with pytest.raises(ValueError, match="only once"):
        compose_manuscript(package, template, tmp_path / "bad.docx")


def test_composer_never_overwrites_existing_output_or_inputs(tmp_path: Path):
    package = tmp_path / "draft.manuscript.json"
    _package(package)
    template = create_structured_template(tmp_path / "template.docx")
    output = tmp_path / "draft.docx"
    output.write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        compose_manuscript(package, template, output)
    assert output.read_text(encoding="utf-8") == "keep"
    assert package.is_file() and template.is_file()


def test_bundled_word_template_is_available_and_passes_format_qc():
    from importlib.resources import files
    from smaf.manuscript.formatting import audit_document, audit_docx_typography

    template = files("smaf.manuscript").joinpath(
        "templates/general_original_research_v1.docx"
    )
    assert template.is_file()
    assert audit_docx_typography(template)["status"] == "PASS"
    report = audit_document(template, "manuscript_fragment", [])
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW", report



def test_bridge_accepts_structured_manuscript_only_after_full_format_qc(tmp_path: Path):
    from smaf.runtime.bridge import _validate_manuscript_content_outputs

    root = tmp_path / "project"
    template_path = root / "templates/manuscript_templates/general_original_research_v1.docx"
    template_path.parent.mkdir(parents=True)
    create_structured_template(template_path)
    package_path = root / "draft.manuscript.json"
    _package(package_path, [
        {"slot": "introduction", "paragraphs": ["A manuscript paragraph with verified scope."]}
    ])
    output = compose_manuscript(package_path, template_path, root / "draft.docx")

    verified = _validate_manuscript_content_outputs(
        root,
        [{"kind": "manuscript_content", "relative_path": "draft.docx"}],
        "worker_a",
        {
            "document_class": "manuscript_fragment",
            "requested_components": ["introduction"],
            "article_type": "original_research",
            "journal_profile": "GENERAL_BASELINE",
        },
    )

    assert verified == ["draft.docx"]


def test_bridge_rejects_bad_typography_even_when_docx_matches_registered_template(tmp_path: Path):
    from docx.shared import Pt

    from smaf.runtime.bridge import _validate_manuscript_content_outputs

    root = tmp_path / "project"
    template_path = root / "templates/manuscript_templates/general_original_research_v1.docx"
    template_path.parent.mkdir(parents=True)
    create_structured_template(template_path)
    template = Document(template_path)
    template.styles["Normal"].font.size = Pt(15)
    template.save(template_path)

    package_path = root / "draft.manuscript.json"
    _package(package_path, [
        {"slot": "introduction", "paragraphs": ["A manuscript paragraph with verified scope."]}
    ])
    compose_manuscript(package_path, template_path, root / "draft.docx")

    with pytest.raises(PermissionError, match="DOCX_FORMAT_GATE"):
        _validate_manuscript_content_outputs(
            root,
            [{"kind": "manuscript_content", "relative_path": "draft.docx"}],
            "worker_a",
            {
                "document_class": "manuscript_fragment",
                "requested_components": ["introduction"],
                "article_type": "original_research",
                "journal_profile": "GENERAL_BASELINE",
            },
        )


def test_compose_cli_blocks_publication_when_full_format_qc_fails(
    tmp_path: Path, monkeypatch, capsys
):
    import sys

    from docx.shared import Pt
    from smaf.manuscript.composer import compose_main

    template = create_structured_template(tmp_path / "template.docx")
    template_doc = Document(template)
    template_doc.styles["Normal"].font.size = Pt(15)
    template_doc.save(template)

    package = tmp_path / "draft.manuscript.json"
    _package(package)
    output = tmp_path / "draft.docx"
    qc_report = tmp_path / "draft.qc.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smaf-manuscript-compose",
            str(package),
            "--template",
            str(template),
            "--output",
            str(output),
            "--qc-json",
            str(qc_report),
        ],
    )

    assert compose_main() == 2
    assert not output.exists()
    assert not qc_report.exists()
    assert "Normal: expected Times New Roman/12 pt/black" in capsys.readouterr().err


def test_compose_cli_writes_combined_content_layout_and_template_qc(
    tmp_path: Path, monkeypatch
):
    import sys

    from smaf.manuscript.composer import compose_main

    template = create_structured_template(tmp_path / "template.docx")
    package = tmp_path / "draft.manuscript.json"
    _package(package)
    output = tmp_path / "draft.docx"
    qc_report = tmp_path / "draft.qc.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smaf-manuscript-compose",
            str(package),
            "--template",
            str(template),
            "--output",
            str(output),
            "--qc-json",
            str(qc_report),
        ],
    )

    assert compose_main() == 0
    assert output.is_file()
    report = json.loads(qc_report.read_text(encoding="utf-8"))
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["content_audit"]["status"] == "PASS"
    assert report["formatting_audit"]["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["template_conformance"]["status"] == "PASS"


def test_composer_inherits_styles_from_the_supplied_template(tmp_path: Path):
    from docx.shared import Pt

    package = tmp_path / "draft.manuscript.json"
    _package(package, [
        {"slot": "introduction", "paragraphs": ["Template-controlled paragraph."]}
    ])
    template = create_structured_template(tmp_path / "template.docx")
    doc = Document(template)
    doc.styles["Normal"].font.size = Pt(15)
    doc.save(template)

    output = compose_manuscript(package, template, tmp_path / "styled.docx")
    composed = Document(output)
    paragraph = next(p for p in composed.paragraphs if p.text == "Template-controlled paragraph.")
    assert paragraph.style.name == "Normal"
    assert paragraph.style.font.size.pt == pytest.approx(15)


def test_structured_template_writes_a_paired_machine_readable_registry(tmp_path: Path):
    template = create_structured_template(tmp_path / "template.docx")
    registry = json.loads(template.with_suffix(".json").read_text(encoding="utf-8"))
    assert registry["template_id"] == TEMPLATE_ID
    assert registry["slot_registry"]["introduction"]["body_style"] == "Normal"
    assert registry["slot_registry"]["introduction"]["heading_bookmark"] == "smaf_slot_introduction_heading"



def test_component_order_comes_from_template_registry_not_worker_array_order(tmp_path: Path):
    package = tmp_path / "unordered.manuscript.json"
    _package(package, [
        {"slot": "results", "paragraphs": ["Result paragraph."]},
        {"slot": "introduction", "paragraphs": ["Introduction paragraph."]},
        {"slot": "title", "text": "Ordered title"},
    ])
    template = create_structured_template(tmp_path / "template.docx")
    output = compose_manuscript(package, template, tmp_path / "ordered.docx")
    paragraphs = [p.text for p in Document(output).paragraphs if p.text]
    assert paragraphs.index("Ordered title") < paragraphs.index("Introduction")
    assert paragraphs.index("Introduction") < paragraphs.index("Results")



def test_template_conformance_accepts_template_owned_style_changes(tmp_path: Path):
    from docx.shared import Pt
    from smaf.manuscript.composer import audit_docx_template_conformance

    package = tmp_path / "draft.manuscript.json"
    _package(package, [{"slot": "introduction", "paragraphs": ["Paragraph."]}])
    template = create_structured_template(tmp_path / "template.docx")
    doc = Document(template)
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(11)
    doc.save(template)

    output = compose_manuscript(package, template, tmp_path / "output.docx")
    report = audit_docx_template_conformance(output, template)
    assert report["status"] == "PASS", report


def test_template_conformance_detects_a_changed_style_definition(tmp_path: Path):
    from docx.shared import Pt
    from smaf.manuscript.composer import audit_docx_template_conformance

    package = tmp_path / "draft.manuscript.json"
    _package(package, [{"slot": "introduction", "paragraphs": ["Paragraph."]}])
    template = create_structured_template(tmp_path / "template.docx")
    output = compose_manuscript(package, template, tmp_path / "output.docx")
    changed = Document(output)
    changed.styles["Normal"].font.size = Pt(17)
    changed.save(output)

    report = audit_docx_template_conformance(output, template)
    assert report["status"] == "FAIL"
    assert any("word/styles.xml" in error for error in report["errors"])



def test_composer_adds_stable_bookmarks_for_bound_passages(tmp_path: Path):
    package_path = tmp_path / "bound.manuscript.json"
    package = _package(package_path, [
        {"slot": "introduction", "paragraphs": ["A paragraph tied to a Claim and Figure."]}
    ])
    package["passage_bindings"] = [{
        "passage_id": "TXT-intro_01",
        "slot": "introduction",
        "paragraph_index": 0,
        "claim_ids": ["CLM-test-001"],
        "figure_ids": ["FIG-test-001"],
    }]
    package_path.write_text(json.dumps(package), encoding="utf-8")
    template = create_structured_template(tmp_path / "template.docx")
    output = compose_manuscript(package_path, template, tmp_path / "bound.docx")
    document = Document(output)
    bookmark_name = "smaf_passage_intro_01"
    matches = [
        paragraph for paragraph in document.paragraphs
        if any(
            node.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}name") == bookmark_name
            for node in paragraph._p.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}bookmarkStart")
        )
    ]
    assert len(matches) == 1
    assert matches[0].text == "A paragraph tied to a Claim and Figure."


def test_composer_rejects_passage_binding_outside_component_paragraphs(tmp_path: Path):
    package_path = tmp_path / "bad-binding.manuscript.json"
    package = _package(package_path, [
        {"slot": "introduction", "paragraphs": ["Only paragraph."]}
    ])
    package["passage_bindings"] = [{
        "passage_id": "TXT-invalid",
        "slot": "introduction",
        "paragraph_index": 3,
        "claim_ids": ["CLM-test-001"],
        "figure_ids": [],
    }]
    package_path.write_text(json.dumps(package), encoding="utf-8")
    template = create_structured_template(tmp_path / "template.docx")
    with pytest.raises(ValueError, match="unknown slot/paragraph"):
        compose_manuscript(package_path, template, tmp_path / "bad-binding.docx")
