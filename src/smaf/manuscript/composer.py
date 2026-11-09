"""Template-driven DOCX composition from structured scholarly content.

Worker A supplies semantic content. The DOCX template and its slot registry own
Word formatting; this module inserts content without re-defining typography.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from importlib.resources import files
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile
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

def _passage_bookmark_name(passage_id: str) -> str:
    return "smaf_passage_" + passage_id.removeprefix("TXT-").replace("-", "_").replace(".", "_")


def _reference_bookmark_name(reference_id: str) -> str:
    return "smaf_reference_" + reference_id.removeprefix("REF-").replace("-", "_").replace(".", "_")


def _bookmark_reference(paragraph: Any, reference_id: str, bookmark_id: int) -> None:
    _bookmark(paragraph, _reference_bookmark_name(reference_id), bookmark_id)


def _bookmark_passage(paragraph: Any, passage_id: str, bookmark_id: int) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bookmark_id))
    start.set(qn("w:name"), _passage_bookmark_name(passage_id))
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bookmark_id))
    paragraph._p.insert(1 if paragraph._p.pPr is not None else 0, start)
    paragraph._p.append(end)


def create_structured_template(output: str | Path, *, force: bool = False) -> Path:
    """Copy the checked-in DOCX template and its registry; never regenerate formatting in code."""
    target = Path(output).expanduser().resolve()
    if target.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite {target}; use --force.")
    target.parent.mkdir(parents=True, exist_ok=True)
    bundled_docx = files("smaf.manuscript").joinpath("templates/general_original_research_v1.docx")
    bundled_registry = files("smaf.manuscript").joinpath(REGISTRY_RESOURCE)
    if not bundled_docx.is_file() or not bundled_registry.is_file():
        raise FileNotFoundError("The bundled DOCX template or its slot registry is missing from the SMAF package.")
    with bundled_docx.open("rb") as source:
        target.write_bytes(source.read())
    paired_registry = target.with_suffix(".json")
    if force or not paired_registry.exists():
        with bundled_registry.open("r", encoding="utf-8") as source:
            paired_registry.write_text(source.read(), encoding="utf-8")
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
    if (
        not isinstance(package, dict)
        or set(package) - {"schema_version", "document", "passage_bindings", "references"}
        or not {"schema_version", "document"}.issubset(package)
        or package.get("schema_version") != "1.0"
    ):
        raise ValueError("Expected schema_version 1.0, one document object, and optional passage_bindings/references.")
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

    bindings = package.get("passage_bindings", [])
    if not isinstance(bindings, list):
        raise ValueError("passage_bindings must be an array.")
    component_by_slot = {item["slot"]: item for item in components}
    seen_ids: set[str] = set()
    seen_locations: set[tuple[str, int]] = set()
    for binding in bindings:
        if not isinstance(binding, dict):
            raise ValueError("Each passage binding must be an object.")
        required_binding = {"passage_id", "slot", "paragraph_index", "claim_ids", "figure_ids"}
        if not required_binding.issubset(binding) or set(binding) - (required_binding | {"citation_ids"}):
            raise ValueError("Passage binding fields must be passage_id, slot, paragraph_index, claim_ids, figure_ids, and optional citation_ids.")
        passage_id = binding["passage_id"]
        if not isinstance(passage_id, str) or not re.fullmatch(r"TXT-[A-Za-z0-9_]{1,24}", passage_id):
            raise ValueError("passage_id must match TXT- followed by 1-24 letters, digits or underscores.")
        if passage_id in seen_ids:
            raise ValueError(f"Duplicate passage_id: {passage_id}")
        seen_ids.add(passage_id)
        slot = binding["slot"]
        component = component_by_slot.get(slot)
        index = binding["paragraph_index"]
        if (
            component is None or "paragraphs" not in component
            or not isinstance(index, int) or isinstance(index, bool)
            or index < 0 or index >= len(component["paragraphs"])
            or not component["paragraphs"][index].strip()
        ):
            raise ValueError(f"Passage binding points to an unknown slot/paragraph: {slot}[{index}]")
        location = (slot, index)
        if location in seen_locations:
            raise ValueError(f"Multiple passage bindings target {slot}[{index}].")
        seen_locations.add(location)
        for key, prefix in (("claim_ids", "CLM-"), ("figure_ids", "FIG-")):
            values = binding[key]
            if (
                not isinstance(values, list)
                or any(not isinstance(value, str) or not re.fullmatch(rf"{prefix}[A-Za-z0-9._-]+", value) for value in values)
                or len(values) != len(set(values))
            ):
                raise ValueError(f"{key} must contain unique {prefix} identifiers.")
        if not binding["claim_ids"] and not binding["figure_ids"]:
            raise ValueError(f"{passage_id} must link at least one Claim or Figure/Table.")
        citations = binding.get("citation_ids", [])
        if (
            not isinstance(citations, list)
            or any(not isinstance(value, str) or not re.fullmatch(r"REF-[A-Za-z0-9_]{1,24}", value) for value in citations)
            or len(citations) != len(set(citations))
        ):
            raise ValueError("citation_ids must contain unique REF- reference identifiers.")

    reference_items = package.get("references", [])
    if not isinstance(reference_items, list):
        raise ValueError("references must be an array.")
    used_ids = {ref_id for binding in bindings for ref_id in binding.get("citation_ids", [])}
    reference_ids: set[str] = set()
    citation_keys: set[str] = set()
    reference_indices: set[int] = set()
    reference_component = component_by_slot.get("references")
    reference_paragraphs = reference_component.get("paragraphs", []) if reference_component else []
    for reference in reference_items:
        required_fields = {"reference_id","citation_key","in_text_forms","source_type","bibliography_text","bibliography_paragraph_index","verification_status"}
        optional_fields = {"authors","year","title","container_title","volume","issue","pages","doi","url","verification_note"}
        if not isinstance(reference, dict) or not required_fields.issubset(reference) or set(reference) - (required_fields | optional_fields):
            raise ValueError("Each reference must contain the canonical reference fields only.")
        rid, key = reference["reference_id"], reference["citation_key"]
        if not isinstance(rid,str) or not re.fullmatch(r"REF-[A-Za-z0-9_]{1,24}",rid) or rid in reference_ids:
            raise ValueError(f"Invalid or duplicate reference_id: {rid}")
        reference_ids.add(rid)
        if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}",key) or key.casefold() in citation_keys:
            raise ValueError(f"Invalid or duplicate citation_key: {key}")
        citation_keys.add(key.casefold())
        forms=reference["in_text_forms"]
        if not isinstance(forms,list) or not forms or any(not isinstance(x,str) or not x.strip() for x in forms) or len(forms)!=len(set(forms)):
            raise ValueError(f"{rid}.in_text_forms must be unique non-empty strings.")
        idx=reference["bibliography_paragraph_index"]
        if not isinstance(idx,int) or isinstance(idx,bool) or idx<0 or idx>=len(reference_paragraphs):
            raise ValueError(f"{rid} targets an unknown references paragraph.")
        if idx in reference_indices or reference_paragraphs[idx]!=reference["bibliography_text"]:
            raise ValueError(f"{rid} bibliography text/index does not match the references component.")
        reference_indices.add(idx)
        for binding in bindings:
            if rid in binding.get("citation_ids",[]):
                paragraph=component_by_slot[binding["slot"]]["paragraphs"][binding["paragraph_index"]]
                if not any(form in paragraph for form in forms):
                    raise ValueError(f"{rid} has no declared in-text citation form in {binding['slot']}[{binding['paragraph_index']}].")
    if reference_ids!=used_ids:
        raise ValueError("references must match every and only reference IDs used by passage_bindings; "
                         f"missing={sorted(used_ids-reference_ids)}, unused={sorted(reference_ids-used_ids)}")
    if reference_items and (not reference_component or reference_indices!=set(range(len(reference_paragraphs)))):
        raise ValueError("Every references paragraph must have exactly one persistent Reference binding.")
    if not reference_items and reference_component and reference_paragraphs:
        raise ValueError("A populated references slot requires persistent references records.")



def audit_docx_template_conformance(document_path: str | Path, template_path: str | Path) -> dict[str, Any]:
    """Verify that the output retains the template's styles and section layout."""
    document_path = Path(document_path)
    template_path = Path(template_path)
    errors: list[str] = []
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(document_path) as output_zip, zipfile.ZipFile(template_path) as template_zip:
            output_names = set(output_zip.namelist())
            template_names = set(template_zip.namelist())
            for part in ("word/styles.xml", "word/settings.xml", "word/numbering.xml", "word/fontTable.xml"):
                if part in template_names:
                    if part not in output_names:
                        errors.append(f"missing template part: {part}")
                        continue
                    left = ET.canonicalize(output_zip.read(part).decode("utf-8"))
                    right = ET.canonicalize(template_zip.read(part).decode("utf-8"))
                    if left != right:
                        errors.append(f"template part changed: {part}")

            output_document = ET.fromstring(output_zip.read("word/document.xml"))
            template_document = ET.fromstring(template_zip.read("word/document.xml"))
            output_sections = output_document.findall(f".//{w}sectPr")
            template_sections = template_document.findall(f".//{w}sectPr")
            if len(output_sections) != len(template_sections):
                errors.append("section count differs from template")
            else:
                for index, (actual, expected) in enumerate(zip(output_sections, template_sections)):
                    if ET.canonicalize(ET.tostring(actual, encoding="unicode")) != ET.canonicalize(ET.tostring(expected, encoding="unicode")):
                        errors.append(f"section {index + 1} layout differs from template")

            styles_root = ET.fromstring(output_zip.read("word/styles.xml"))
            defined_styles = {
                node.get(w + "styleId")
                for node in styles_root.findall(f"{w}style")
                if node.get(w + "styleId")
            }
            referenced_styles = set()
            for tag in ("pStyle", "rStyle"):
                referenced_styles.update(
                    node.get(w + "val")
                    for node in output_document.findall(f".//{w}{tag}")
                    if node.get(w + "val")
                )
            missing_styles = sorted(referenced_styles - defined_styles)
            if missing_styles:
                errors.append(f"output references styles absent from template: {missing_styles}")
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        errors.append(f"cannot compare DOCX with template: {exc}")
    return {"status": "PASS" if not errors else "FAIL", "errors": errors}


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
            binding_by_index = {
                item["paragraph_index"]: item
                for item in package.get("passage_bindings", [])
                if item["slot"] == slot
            }
            bookmark_ids = {
                item["passage_id"]: 10000 + index
                for index, item in enumerate(package.get("passage_bindings", []))
            }
            reference_by_index = {item["bibliography_paragraph_index"]: item for item in package.get("references", [])} if slot == "references" else {}
            reference_bookmark_ids = {item["reference_id"]: 20000 + index for index, item in enumerate(package.get("references", []))}
            for paragraph_index, value in enumerate(component["paragraphs"]):
                paragraph = _insert_from_anchor(body_anchor, value)
                binding = binding_by_index.get(paragraph_index)
                if binding:
                    _bookmark_passage(paragraph, binding["passage_id"], bookmark_ids[binding["passage_id"]])
                reference = reference_by_index.get(paragraph_index)
                if reference:
                    _bookmark_reference(paragraph, reference["reference_id"], reference_bookmark_ids[reference["reference_id"]])

    # Remove every prototype paragraph, including slots omitted from this document.
    for slot_anchors in anchors.values():
        for anchor in (slot_anchors["heading"], slot_anchors["body"], slot_anchors["affiliations"]):
            if anchor is not None and anchor._element.getparent() is not None:
                anchor._element.getparent().remove(anchor._element)

    target.parent.mkdir(parents=True, exist_ok=True)
    # Preserve style inheritance from the supplied template; do not rewrite run formatting.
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
    from smaf.manuscript.formatting import audit_document, audit_manuscript_content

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
        requested_components = [x["slot"] for x in meta["components"]]
        content_report = audit_manuscript_content(
            output, meta["document_class"], requested_components, meta["article_type"]
        )
        formatting_report = audit_document(
            output, meta["document_class"], requested_components
        )
        template_report = audit_docx_template_conformance(output, args.template)
        formatting_pass = formatting_report.get("status") == "PASS_WITH_VISUAL_REVIEW"
        if (
            content_report.get("status") != "PASS"
            or not formatting_pass
            or template_report.get("status") != "PASS"
        ):
            Path(output).unlink(missing_ok=True)
            details = (
                content_report.get("errors", [])
                + [
                    f"{item['check']}: {item['detail']}"
                    for item in formatting_report.get("checks", [])
                    if item.get("status") == "FAIL"
                ]
                + template_report.get("errors", [])
            )
            raise ValueError(
                "Composed manuscript failed deterministic QC: " + "; ".join(details)
            )
        report = {
            "status": "PASS_WITH_VISUAL_REVIEW",
            "content_audit": content_report,
            "formatting_audit": formatting_report,
            "template_conformance": template_report,
        }
        if args.qc_json:
            Path(args.qc_json).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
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
