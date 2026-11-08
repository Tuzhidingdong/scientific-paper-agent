"""Structured manuscript composition from a versioned DOCX template.

The model supplies scholarly content as JSON. This module owns Word structure,
style inheritance and final DOCX generation; it does not assess scientific validity.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

try:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
except ImportError as exc:  # pragma: no cover
    raise ImportError('Install manuscript tools with: pip install -e ".[manuscript]"') from exc

from smaf.manuscript.formatting import (
    _normalise_document_xml, audit_document, audit_docx_typography, audit_manuscript_content, create_template,
)

TEMPLATE_ID = "general_original_research_v1"
TEMPLATE_VERSION = "1.0.0"
SLOT_STYLES = {
    "title": ("Title", None),
    "author_block": ("SMAF Author", "SMAF Affiliation"),
    "abstract": ("Heading 1", "SMAF Abstract"),
    "keywords": (None, "SMAF Keywords"),
    "introduction": ("Heading 1", "Normal"),
    "materials_and_methods": ("Heading 1", "Normal"),
    "results": ("Heading 1", "Normal"),
    "discussion": ("Heading 1", "Normal"),
    "conclusions": ("Heading 1", "Normal"),
    "appendix": ("Heading 1", "Normal"),
    "supporting_information": ("Heading 1", "Normal"),
    "other_academic_component": ("Heading 1", "Normal"),
    "declarations": ("Heading 1", "SMAF Declarations"),
    "references": ("Heading 1", "SMAF References"),
}
SLOT_TITLES = {
    "abstract": "Abstract", "introduction": "Introduction",
    "materials_and_methods": "Materials and Methods", "results": "Results",
    "discussion": "Discussion", "conclusions": "Conclusions",
    "appendix": "Appendix", "supporting_information": "Supporting Information",
    "declarations": "Declarations", "references": "References",
}
SLOT_ORDER = list(SLOT_STYLES)


def _bookmark(paragraph: Any, name: str, bookmark_id: int) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.append(start)
    paragraph._p.append(end)


def create_structured_template(output: str | Path, *, force: bool = False) -> Path:
    """Build a DOCX template containing stable machine-readable slot bookmarks."""
    target = Path(output).expanduser().resolve()
    if target.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite {target}; use --force.")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Reuse the existing, tested GENERAL_BASELINE style and section definitions.
    seed = target.with_name(target.stem + ".seed.docx")
    create_template(seed, force=True)
    doc = Document(seed)
    seed.unlink(missing_ok=True)
    body = doc._element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)
    for index, slot in enumerate(SLOT_ORDER, start=1):
        paragraph = doc.add_paragraph()
        paragraph.style = SLOT_STYLES[slot][0] or "Normal"
        _bookmark(paragraph, f"smaf_slot_{slot}", index)
    doc.core_properties.title = "SMAF Structured Manuscript Template"
    doc.core_properties.subject = f"{TEMPLATE_ID} / {TEMPLATE_VERSION}"
    _normalise_document_xml(doc)
    doc.save(target)
    return target


def _slot_paragraph(document: Any, slot: str):
    bookmark_name = f"smaf_slot_{slot}"
    for paragraph in document.paragraphs:
        names = [node.get(qn("w:name")) for node in paragraph._p.iter(qn("w:bookmarkStart"))]
        if bookmark_name in names:
            return paragraph
    raise ValueError(f"Template is missing required slot bookmark: {bookmark_name}")


def _insert_paragraph_before(anchor: Any, text: str, style: str):
    paragraph = anchor.insert_paragraph_before()
    paragraph.style = style
    if text:
        paragraph.add_run(text)
    return paragraph


def _insert_component(document: Any, component: dict[str, Any]) -> None:
    slot = component["slot"]
    if slot not in SLOT_STYLES:
        raise ValueError(f"Unsupported manuscript slot: {slot}")
    anchor = _slot_paragraph(document, slot)
    heading_style, body_style = SLOT_STYLES[slot]
    heading = component.get("heading", SLOT_TITLES.get(slot))
    if heading_style and heading:
        _insert_paragraph_before(anchor, heading, heading_style)

    if slot == "title":
        _insert_paragraph_before(anchor, component["text"], "Title")
    elif slot == "author_block":
        for author in component.get("authors", []):
            _insert_paragraph_before(anchor, author, "SMAF Author")
        for affiliation in component.get("affiliations", []):
            _insert_paragraph_before(anchor, affiliation, "SMAF Affiliation")
    elif slot == "keywords":
        paragraph = _insert_paragraph_before(anchor, "", "SMAF Keywords")
        label = component.get("label", "Keywords: ")
        paragraph.add_run(label).bold = True
        paragraph.add_run("; ".join(component["items"]))
    else:
        paragraphs = component.get("paragraphs", [])
        if slot == "references":
            for item in paragraphs:
                _insert_paragraph_before(anchor, item, "SMAF References")
        else:
            for item in paragraphs:
                _insert_paragraph_before(anchor, item, body_style or "Normal")

    anchor._element.getparent().remove(anchor._element)


def _validate_package(package: dict[str, Any]) -> None:
    if not isinstance(package, dict) or set(package) != {"schema_version", "document"} or package.get("schema_version") != "1.0":
        raise ValueError("Unsupported content package; expected only schema_version and document (schema 1.0).")
    document = package.get("document")
    if not isinstance(document, dict) or set(document) != {"document_class", "article_type", "template_id", "components"}:
        raise ValueError("Content package document must contain only document_class, article_type, template_id and components.")
    if document.get("template_id") != TEMPLATE_ID:
        raise ValueError(f"Unsupported template_id: {document.get('template_id')!r}")
    if document.get("document_class") not in {"full_manuscript", "manuscript_fragment", "academic_section"}:
        raise ValueError("Structured Composer v1 supports full_manuscript, manuscript_fragment and academic_section.")
    article_types = {
        "original_research", "review", "systematic_review_meta_analysis",
        "methods_protocol_resource", "short_communication", "perspective_commentary",
        "case_report", "other", "unknown",
    }
    if document.get("article_type") != "original_research":
        raise ValueError("Template general_original_research_v1 currently supports original_research only.")
    components = document.get("components")
    if not isinstance(components, list) or not components:
        raise ValueError("document.components must be a non-empty array.")
    if any(not isinstance(item, dict) for item in components):
        raise ValueError("Every document component must be an object.")
    slots = [item.get("slot") for item in components]
    if any(not isinstance(slot, str) for slot in slots):
        raise ValueError("Every document component must declare a string slot.")
    if len(slots) != len(set(slots)):
        raise ValueError("Each manuscript slot may occur only once in Composer v1.")
    unknown = set(slots) - set(SLOT_STYLES)
    if unknown:
        raise ValueError(f"Unknown manuscript slots: {sorted(unknown)}")
    for item in components:
        slot = item["slot"]
        allowed = ({"slot", "text"} if slot == "title" else
                   {"slot", "authors", "affiliations"} if slot == "author_block" else
                   {"slot", "label", "items"} if slot == "keywords" else
                   {"slot", "heading", "paragraphs"} if slot == "other_academic_component" else
                   {"slot", "heading", "paragraphs"})
        if set(item) - allowed:
            raise ValueError(f"{slot} component has unsupported fields: {sorted(set(item) - allowed)}")
        if slot == "title":
            if not isinstance(item.get("text"), str) or not item["text"].strip():
                raise ValueError("title component requires non-empty text.")
        elif slot == "author_block":
            if not isinstance(item.get("authors", []), list) or not isinstance(item.get("affiliations", []), list):
                raise ValueError("author_block authors and affiliations must be arrays.")
            if any(not isinstance(value, str) for value in item.get("authors", []) + item.get("affiliations", [])):
                raise ValueError("author_block values must be strings.")
        elif slot == "keywords":
            if not isinstance(item.get("items"), list) or any(not isinstance(value, str) for value in item["items"]):
                raise ValueError("keywords component requires a string items array.")
            if "label" in item and not isinstance(item["label"], str):
                raise ValueError("keywords label must be a string.")
        else:
            if slot == "other_academic_component" and (not isinstance(item.get("heading"), str) or not item["heading"].strip()):
                raise ValueError("other_academic_component requires an explicit non-empty heading.")
            if "heading" in item and not isinstance(item["heading"], str):
                raise ValueError(f"{slot} heading must be a string.")
            if not isinstance(item.get("paragraphs"), list):
                raise ValueError(f"{slot} component requires a paragraphs array.")
            if any(not isinstance(value, str) for value in item["paragraphs"]):
                raise ValueError(f"{slot} paragraphs must contain strings.")


def compose_manuscript(
    package_path: str | Path,
    template_path: str | Path,
    output_path: str | Path,
) -> Path:
    """Compose a DOCX by filling semantic slots in a template; never overwrite inputs."""
    source = Path(package_path).expanduser().resolve()
    template = Path(template_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if not source.is_file() or not template.is_file():
        raise FileNotFoundError(source if not source.is_file() else template)
    if target in {source, template}:
        raise ValueError("Output must be distinct from both the content package and template.")
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}.")
    package = json.loads(source.read_text(encoding="utf-8"))
    _validate_package(package)
    doc = Document(template)
    for component in sorted(package["document"]["components"], key=lambda item: SLOT_ORDER.index(item["slot"])):
        _insert_component(doc, component)
    # Remove unused anchors: absent components are genuinely absent, not empty headings.
    for slot in SLOT_ORDER:
        try:
            anchor = _slot_paragraph(doc, slot)
        except ValueError:
            continue
        anchor._element.getparent().remove(anchor._element)
    _normalise_document_xml(doc)
    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(target)
    # Re-open to catch malformed output before it is accepted.
    checked = Document(target)
    if any(f"smaf_slot_{slot}" in str(checked._element.xml) for slot in SLOT_ORDER):
        target.unlink(missing_ok=True)
        raise ValueError("Composer left unresolved template slot bookmarks.")
    return target


def compose_main() -> int:
    parser = argparse.ArgumentParser(description="Compose a Word manuscript from structured scholarly content.")
    parser.add_argument("content_package")
    parser.add_argument("--template", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--qc-json")
    args = parser.parse_args()
    try:
        output = compose_manuscript(args.content_package, args.template, args.output)
        package = json.loads(Path(args.content_package).read_text(encoding="utf-8"))
        doc_meta = package["document"]
        report = audit_manuscript_content(
            output, doc_meta["document_class"],
            [item["slot"] for item in doc_meta["components"]],
            doc_meta.get("article_type", "unknown"),
        )
        if report["status"] != "PASS":
            Path(output).unlink(missing_ok=True)
            raise ValueError("Composed manuscript failed content QC: " + "; ".join(report["errors"]))
        if args.qc_json:
            Path(args.qc_json).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Created: {output}")
        return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def template_main() -> int:
    parser = argparse.ArgumentParser(description="Generate a structured SMAF Word template.")
    parser.add_argument("output", nargs="?", default="SMAF_General_Original_Research.docx")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        print(f"Created: {create_structured_template(args.output, force=args.force)}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
