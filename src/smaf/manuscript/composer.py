"""Template-driven DOCX composition from structured scholarly content.

Worker A supplies semantic content. The DOCX template and its slot registry own
Word formatting; this module inserts content without re-defining typography.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from importlib.resources import files
from pathlib import Path
from typing import Any

try:
    from docx import Document
except ImportError as exc:  # pragma: no cover
    raise ImportError('Install manuscript tools with: pip install -e ".[manuscript]"') from exc

TEMPLATE_ID = "general_original_research_v1"
TEMPLATE_VERSION = "1.0.0"
REGISTRY_RESOURCE = "templates/general_original_research_v1.json"


def _read_registry(template_path: Path) -> dict[str, Any]:
    """Read the registry paired with a DOCX, falling back to the packaged registry."""
    candidates = [
        template_path.with_suffix(".json"),
        Path(str(files("smaf.manuscript").joinpath(REGISTRY_RESOURCE))),
    ]
    for candidate in candidates:
        if candidate.is_file():
            registry = json.loads(candidate.read_text(encoding="utf-8"))
            if registry.get("template_id") != TEMPLATE_ID:
                raise ValueError(f"Unsupported template registry: {candidate}")
            return registry
    raise FileNotFoundError("No machine-readable registry found beside or bundled with the DOCX template.")


def _bookmark(paragraph: Any, name: str, bookmark_id: int) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.append(start)
    paragraph._p.append(end)


def create_structured_template(output: str | Path, *, force: bool = False) -> Path:
    """Create a structured template from the bundled style seed and slot registry."""
    from smaf.manuscript.formatting import create_template

    target = Path(output).expanduser().resolve()
    if target.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite {target}; use --force.")
    target.parent.mkdir(parents=True, exist_ok=True)
    registry_path = Path(str(files("smaf.manuscript").joinpath(REGISTRY_RESOURCE)))
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    seed = target.with_name(target.stem + ".seed.docx")
    create_template(seed, force=True)
    doc = Document(seed)
    seed.unlink(missing_ok=True)
    body = doc._element.body
    from docx.oxml.ns import qn
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)

    bookmark_id = 1
    for slot, definition in registry["slot_registry"].items():
        heading_style = definition.get("heading_style")
        body_style = definition.get("body_style")
        if heading_style:
            heading = doc.add_paragraph(style=heading_style)
            _bookmark(heading, definition["heading_bookmark"], bookmark_id)
            bookmark_id += 1
        if body_style:
            body_anchor = doc.add_paragraph(style=body_style)
            _bookmark(body_anchor, definition["bookmark"], bookmark_id)
            bookmark_id += 1
        if definition.get("affiliations_bookmark"):
            affiliation_style = definition.get("affiliation_style", body_style)
            affiliation_anchor = doc.add_paragraph(style=affiliation_style)
            _bookmark(affiliation_anchor, definition["affiliations_bookmark"], bookmark_id)
            bookmark_id += 1
        affiliation_style = definition.get("affiliation_style")
        if affiliation_style:
            affiliation_anchor = doc.add_paragraph(style=affiliation_style)
            _bookmark(affiliation_anchor, definition["affiliation_bookmark"], bookmark_id)
            bookmark_id += 1
    doc.core_properties.title = f"SMAF {TEMPLATE_ID} Word Template"
    doc.core_properties.subject = f"{TEMPLATE_ID} / {registry['version']}"
    doc.save(target)
    # Keep the registry adjacent to the generated template so it can be customised/versioned with it.
    paired_registry = target.with_suffix(".json")
    if not paired_registry.exists():
        paired_registry.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _find_anchor(document: Any, bookmark_name: str):
    from docx.oxml.ns import qn

    for paragraph in document.paragraphs:
        names = [node.get(qn("w:name")) for node in paragraph._p.iter(qn("w:bookmarkStart"))]
        if bookmark_name in names:
            return paragraph
    raise ValueError(f"Template is missing required slot bookmark: {bookmark_name}")


def _insert_from_anchor(anchor: Any, text: str):
    """Insert a paragraph using the actual style attached to the template prototype."""
    paragraph = anchor.insert_paragraph_before()
    paragraph.style = anchor.style
    if text:
        paragraph.add_run(text)
    return paragraph


def _validate_package(package: dict[str, Any], registry: dict[str, Any]) -> None:
    if not isinstance(package, dict) or set(package) != {"schema_version", "document"} or package.get("schema_version") != "1.0":
        raise ValueError("Expected schema_version 1.0 and one document object.")
    document = package.get("document")
    required = {"document_class", "article_type", "template_id", "components"}
    if not isinstance(document, dict) or set(document) != required:
        raise ValueError("document must contain only document_class, article_type, template_id and components.")
    if document["template_id"] != registry["template_id"]:
        raise ValueError(f"Content package template_id {document['template_id']!r} does not match the DOCX template.")
    if document["article_type"] not in registry.get("supported_article_types", []):
        raise ValueError(f"Article type {document['article_type']!r} is not supported by this template.")
    if document["document_class"] not in {"full_manuscript", "manuscript_fragment", "academic_section"}:
        raise ValueError("This Composer supports full_manuscript, manuscript_fragment and academic_section.")
    components = document["components"]
    if not isinstance(components, list) or not components:
        raise ValueError("document.components must be a non-empty array.")
    slots = [item.get("slot") if isinstance(item, dict) else None for item in components]
    if any(not isinstance(slot, str) for slot in slots):
        raise ValueError("Every component must be an object with a string slot.")
    if len(slots) != len(set(slots)):
        raise ValueError("Each slot may occur only once in this Composer version.")
    unknown = set(slots) - set(registry["slot_registry"])
    if unknown:
        raise ValueError(f"Unknown template slots: {sorted(unknown)}")
    slot_order = list(registry["slot_registry"])
    positions = [slot_order.index(slot) for slot in slots]
    if positions != sorted(positions):
        raise ValueError("Components must follow the slot order defined by the paired template registry.")

    for item in components:
        slot = item["slot"]
        definition = registry["slot_registry"][slot]
        content_type = definition["content_type"]
        allowed = {
            "text": {"slot", "text"},
            "author_metadata": {"slot", "authors", "affiliations"},
            "string_array": {"slot", "label", "items"},
            "paragraphs": {"slot", "heading", "paragraphs"},
            "reference_strings": {"slot", "heading", "paragraphs"},
            "heading_and_paragraphs": {"slot", "heading", "paragraphs"},
        }[content_type]
        if set(item) - allowed:
            raise ValueError(f"{slot} contains fields not allowed by registry type {content_type}.")
        if content_type == "text":
            if not isinstance(item.get("text"), str) or not item["text"].strip():
                raise ValueError(f"{slot} requires non-empty text.")
        elif content_type == "author_metadata":
            for key in ("authors", "affiliations"):
                values = item.get(key, [])
                if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                    raise ValueError(f"{slot}.{key} must be an array of strings.")
        elif content_type == "string_array":
            if not isinstance(item.get("items"), list) or any(not isinstance(value, str) for value in item["items"]):
                raise ValueError(f"{slot}.items must be an array of strings.")
        else:
            if content_type == "heading_and_paragraphs" and (not isinstance(item.get("heading"), str) or not item["heading"].strip()):
                raise ValueError(f"{slot} requires an explicit non-empty heading.")
            if "heading" in item and not isinstance(item["heading"], str):
                raise ValueError(f"{slot}.heading must be a string.")
            if not isinstance(item.get("paragraphs"), list) or any(not isinstance(value, str) for value in item["paragraphs"]):
                raise ValueError(f"{slot}.paragraphs must be an array of strings.")



def _materialize_template_run_properties(document: Any) -> None:
    """Copy run typography from the DOCX paragraph styles, never from hard-coded rules."""
    style_by_id = {style.style_id: style._element for style in document.styles}
    seen: set[int] = set()
    for part in document.part.package.parts:
        root = getattr(part, "_element", None)
        if root is None or id(root) in seen:
            continue
        seen.add(id(root))
        for paragraph_node in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
            p_pr = paragraph_node.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pPr")
            p_style = p_pr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pStyle") if p_pr is not None else None
            style_id = p_style.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val") if p_style is not None else "Normal"
            style_element = style_by_id.get(style_id, style_by_id.get("Normal"))
            style_rpr = style_element.rPr if style_element is not None else None
            if style_rpr is None:
                continue
            for run_node in paragraph_node.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r"):
                direct = run_node.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr")
                emphasis = []
                if direct is not None:
                    for tag in ("w:b", "w:i", "w:u", "w:vertAlign"):
                        node = direct.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" + tag.split(":")[1])
                        if node is not None:
                            emphasis.append(copy.deepcopy(node))
                replacement = copy.deepcopy(style_rpr)
                for node in emphasis:
                    old = replacement.find(node.tag)
                    if old is not None:
                        replacement.remove(old)
                    replacement.append(node)
                if direct is not None:
                    run_node.remove(direct)
                run_node.insert(0, replacement)


def compose_manuscript(package_path: str | Path, template_path: str | Path, output_path: str | Path) -> Path:
    """Fill semantic slots using template paragraph prototypes; never overwrite inputs."""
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
    registry = _read_registry(template)
    _validate_package(package, registry)
    doc = Document(template)

    # Verify every declared anchor before changing the document.
    anchors: dict[str, dict[str, Any]] = {}
    for slot, definition in registry["slot_registry"].items():
        body_anchor = _find_anchor(doc, definition["bookmark"]) if definition.get("bookmark") else None
        heading_anchor = None
        if definition.get("heading_bookmark"):
            try:
                heading_anchor = _find_anchor(doc, definition["heading_bookmark"])
            except ValueError:
                # Backward compatibility for v1 templates: derive a prototype paragraph
                # from the named style stored in the DOCX itself, never from LLM formatting.
                if not definition.get("heading_style") or body_anchor is None:
                    raise
                heading_anchor = body_anchor.insert_paragraph_before()
                heading_anchor.style = doc.styles[definition["heading_style"]]
                _bookmark(heading_anchor, definition["heading_bookmark"], 9000 + len(anchors))
        if body_anchor is not None and definition.get("body_style"):
            # Style definitions are read from the DOCX package; the registry only
            # maps semantic slots to named template styles.
            body_anchor.style = doc.styles[definition["body_style"]]
        affiliation_anchor = None
        if definition.get("affiliations_bookmark"):
            try:
                affiliation_anchor = _find_anchor(doc, definition["affiliations_bookmark"])
            except ValueError:
                affiliation_anchor = body_anchor.insert_paragraph_before()
                affiliation_anchor.style = doc.styles[definition.get("affiliation_style", definition["body_style"])]
                body_anchor._p.addnext(affiliation_anchor._p)
                _bookmark(affiliation_anchor, definition["affiliations_bookmark"], 9500 + len(anchors))
        anchors[slot] = {"body": body_anchor, "heading": heading_anchor, "affiliations": affiliation_anchor}

    registry_order = {slot: index for index, slot in enumerate(registry["slot_registry"])}
    ordered_components = sorted(
        package["document"]["components"],
        key=lambda component: registry_order[component["slot"]],
    )
    for component in ordered_components:
        slot = component["slot"]
        definition = registry["slot_registry"][slot]
        anchor = anchors[slot]
        heading_anchor = anchor["heading"]
        body_anchor = anchor["body"]
        heading = component.get("heading", definition.get("default_heading"))
        if heading_anchor is not None and heading:
            _insert_from_anchor(heading_anchor, heading)
        content_type = definition["content_type"]
        if content_type == "text":
            _insert_from_anchor(body_anchor, component["text"])
        elif content_type == "author_metadata":
            for value in component.get("authors", []):
                _insert_from_anchor(body_anchor, value)
            affiliation_anchor = anchor["affiliations"] or body_anchor
            for value in component.get("affiliations", []):
                _insert_from_anchor(affiliation_anchor, value)
        elif content_type == "string_array":
            label = component.get("label", definition.get("default_label", ""))
            paragraph = body_anchor.insert_paragraph_before()
            paragraph.style = body_anchor.style
            paragraph.add_run(label + "; ".join(component["items"]))
        else:
            for value in component["paragraphs"]:
                _insert_from_anchor(body_anchor, value)

    # Remove every prototype paragraph, including slots omitted from this document.
    for slot_anchors in anchors.values():
        for anchor in (slot_anchors["heading"], slot_anchors["body"], slot_anchors["affiliations"]):
            if anchor is not None and anchor._element.getparent() is not None:
                anchor._element.getparent().remove(anchor._element)

    target.parent.mkdir(parents=True, exist_ok=True)
    # Materialise effective run properties from the actual template styles.
    _materialize_template_run_properties(doc)
    doc.save(target)
    # Verify no unresolved slot bookmarks remain; no global style normalisation is applied here.
    checked = Document(target)
    from docx.oxml.ns import qn
    remaining = [
        node.get(qn("w:name")) for node in checked._element.iter(qn("w:bookmarkStart"))
        if (node.get(qn("w:name")) or "").startswith("smaf_slot_")
    ]
    if remaining:
        target.unlink(missing_ok=True)
        raise ValueError(f"Composer left unresolved template anchors: {remaining}")
    return target


def compose_main() -> int:
    from smaf.manuscript.formatting import audit_manuscript_content

    parser = argparse.ArgumentParser(description="Compose a Word manuscript from structured scholarly content.")
    parser.add_argument("content_package")
    parser.add_argument("--template", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--qc-json")
    args = parser.parse_args()
    try:
        output = compose_manuscript(args.content_package, args.template, args.output)
        package = json.loads(Path(args.content_package).read_text(encoding="utf-8"))
        meta = package["document"]
        report = audit_manuscript_content(output, meta["document_class"], [x["slot"] for x in meta["components"]], meta["article_type"])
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
