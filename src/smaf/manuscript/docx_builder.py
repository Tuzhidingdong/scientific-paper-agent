"""Pandoc-backed, journal-neutral DOCX publication builds.

Markdown parsing, mathematics conversion and citation processing are deliberately
delegated to Pandoc/citeproc. This module only creates a small reference template
and applies deterministic OOXML presentation normalisation.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Sequence
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_NS = "http://www.w3.org/XML/1998/namespace"

ET.register_namespace("w", W_NS)
ET.register_namespace("r", R_NS)
ET.register_namespace("m", M_NS)

def _w(local: str) -> str:
    return f"{{{W_NS}}}{local}"

def _xml_bytes(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)

def find_pandoc() -> str:
    """Locate Pandoc from PATH, then from pypandoc/pypandoc-binary."""
    executable = shutil.which("pandoc")
    if executable:
        return str(executable)
    try:
        import pypandoc  # type: ignore[import-not-found]
        candidate = pypandoc.get_pandoc_path()
        if candidate:
            return str(candidate)
    except Exception:
        pass
    raise RuntimeError(
        "Pandoc was not found on PATH and pypandoc could not locate a bundled "
        "binary. Install it with pip install pypandoc-binary or install Pandoc "
        "and make the pandoc executable available on PATH."
    )

def _style_xml(font_name: str) -> bytes:
    font = escape(font_name, {'"': "&quot;"})
    styles = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W_NS}">
  <w:docDefaults>
    <w:rPrDefault><w:rPr>
      <w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>
      <w:color w:val="000000"/><w:sz w:val="22"/><w:szCs w:val="22"/>
    </w:rPr></w:rPrDefault>
    <w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="360" w:lineRule="auto"/></w:pPr></w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/><w:qFormat/>
    <w:pPr><w:spacing w:after="0" w:line="360" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>
      <w:color w:val="000000"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Title">
    <w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
    <w:pPr><w:keepNext/><w:spacing w:after="240" w:line="360" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>
      <w:b/><w:color w:val="000000"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
    <w:pPr><w:keepNext/><w:outlineLvl w:val="0"/><w:spacing w:before="240" w:after="120" w:line="360" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>
      <w:b/><w:color w:val="000000"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
    <w:pPr><w:keepNext/><w:outlineLvl w:val="1"/><w:spacing w:before="180" w:after="90" w:line="360" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>
      <w:b/><w:color w:val="000000"/><w:sz w:val="19"/><w:szCs w:val="19"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading3">
    <w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
    <w:pPr><w:keepNext/><w:outlineLvl w:val="2"/><w:spacing w:before="120" w:after="60" w:line="360" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="{font}" w:cs="{font}"/>
      <w:b/><w:color w:val="000000"/><w:sz w:val="18"/><w:szCs w:val="18"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Footer">
    <w:name w:val="footer"/><w:basedOn w:val="Normal"/>
    <w:pPr><w:jc w:val="center"/></w:pPr>
  </w:style>
</w:styles>'''
    return styles.encode("utf-8")

def build_reference_docx(path: str | Path, *, font_name: str = "Arial") -> Path:
    """Create a minimal reference.docx with the editorial-gate default profile."""
    target = Path(path)
    if not str(font_name).strip():
        raise ValueError("font_name must be a non-empty font family name")
    target.parent.mkdir(parents=True, exist_ok=True)

    content_types = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="{CT_NS}">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>
  <Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
</Types>'''
    package_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{REL_NS}">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''
    document = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}">
  <w:body>
    <w:p/>
    <w:sectPr>
      <w:footerReference w:type="default" r:id="rId3"/>
      <w:pgSz w:w="12240" w:h="15840"/>
      <w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>
      <w:lnNumType w:countBy="1" w:restart="continuous" w:distance="360" w:pos="left"/>
    </w:sectPr>
  </w:body>
</w:document>'''
    document_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="{REL_NS}">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
</Relationships>'''
    settings = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:settings xmlns:w="{W_NS}">
  <w:zoom w:percent="100"/>
  <w:defaultTabStop w:val="720"/>
  <w:updateFields w:val="true"/>
</w:settings>'''
    footer = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:ftr xmlns:w="{W_NS}">
  <w:p>
    <w:pPr><w:pStyle w:val="Footer"/></w:pPr>
    <w:r><w:fldChar w:fldCharType="begin"/></w:r>
    <w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>
    <w:r><w:fldChar w:fldCharType="separate"/></w:r>
    <w:r><w:t>1</w:t></w:r>
    <w:r><w:fldChar w:fldCharType="end"/></w:r>
  </w:p>
</w:ftr>'''

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", package_rels)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", document_rels)
        archive.writestr("word/styles.xml", _style_xml(font_name))
        archive.writestr("word/settings.xml", settings)
        archive.writestr("word/footer1.xml", footer)
    return target

_MATH_BLOCK_RE = re.compile(
    rb"<(?P<qname>(?:[A-Za-z_][\w.-]*:)?oMath(?:Para)?)\b[^>]*/>|"
    rb"<(?P<qname2>(?:[A-Za-z_][\w.-]*:)?oMath(?:Para)?)\b[^>]*>.*?</(?P=qname2)\s*>",
    re.DOTALL,
)

def _protect_math(xml_data: bytes) -> tuple[bytes, list[tuple[bytes, bytes]]]:
    """Replace OMML roots with placeholders so ElementTree never rewrites them."""
    protected: list[tuple[bytes, bytes]] = []

    def replace(match: re.Match[bytes]) -> bytes:
        qname = match.group("qname") or match.group("qname2")
        original = match.group(0)
        prefix = qname.split(b":", 1)[0] if b":" in qname else b"m"
        try:
            ET.register_namespace(prefix.decode("ascii"), M_NS)
        except (UnicodeDecodeError, ValueError):
            prefix = b"m"
            ET.register_namespace("m", M_NS)
        index = len(protected)
        token = b"<" + prefix + b":SmafMathPlaceholder data-smaf-index=\"" + str(index).encode("ascii") + b"\"/>"
        protected.append((token, original))
        return token

    return _MATH_BLOCK_RE.sub(replace, xml_data), protected

def _restore_math(xml_data: bytes, protected: list[tuple[bytes, bytes]]) -> bytes:
    for token, original in protected:
        prefix = token.split(b":", 1)[0][1:]
        index = re.search(rb'data-smaf-index="(\d+)"', token)
        if index is None:
            raise ValueError("internal OMML placeholder is malformed")
        marker = re.compile(
            rb"<" + re.escape(prefix) + rb":SmafMathPlaceholder\b"
            rb"(?=[^>]*data-smaf-index=\"" + index.group(1) + rb"\")[^>]*/>"
        )
        xml_data, count = marker.subn(lambda _: original, xml_data, count=1)
        if count != 1:
            raise ValueError("OMML placeholder was not found after OOXML serialisation")
    return xml_data

def _ensure_child(parent: ET.Element, tag: str, *, first: bool = False) -> ET.Element:
    child = parent.find(tag)
    if child is None:
        child = ET.Element(tag)
        if first:
            parent.insert(0, child)
        else:
            parent.append(child)
    return child

def _set_border(parent: ET.Element, edge: str, *, size: int | None = None) -> None:
    node = ET.SubElement(parent, _w(edge))
    if size is None:
        node.set(_w("val"), "nil")
    else:
        node.set(_w("val"), "single")
        node.set(_w("sz"), str(size))
        node.set(_w("space"), "0")
        node.set(_w("color"), "000000")

def _normalise_colours(root: ET.Element) -> int:
    changed = 0
    for element in root.iter():
        if _w("themeColor") in element.attrib:
            del element.attrib[_w("themeColor")]
            changed += 1
        if element.tag == _w("color"):
            if element.get(_w("val")) != "000000":
                element.set(_w("val"), "000000")
                changed += 1
    return changed

def _normalise_typography(root: ET.Element) -> dict[str, int]:
    sizes_changed = 0
    spacing_changed = 0
    allowed_sizes = {18, 19, 22}
    allowed_lines = {240, 276, 360}
    for size in root.iter(_w("sz")):
        value = size.get(_w("val"))
        if value and value.isdigit() and int(value) not in allowed_sizes:
            size.set(_w("val"), "22")
            sizes_changed += 1
    for spacing in root.iter(_w("spacing")):
        value = spacing.get(_w("line"))
        if value and value.isdigit() and int(value) not in allowed_lines:
            spacing.set(_w("line"), "360")
            spacing_changed += 1
    return {"sizes_changed": sizes_changed, "spacing_changed": spacing_changed}

def _enforce_normal_style(styles_root: ET.Element) -> None:
    """Pin Normal to the editorial audit's 11 pt / 1.5-line profile."""
    normal = next(
        (style for style in styles_root.iter(_w("style"))
         if style.get(_w("styleId")) == "Normal"),
        None,
    )
    if normal is None:
        normal = ET.SubElement(styles_root, _w("style"), {
            _w("type"): "paragraph", _w("default"): "1", _w("styleId"): "Normal"
        })
        ET.SubElement(normal, _w("name"), {_w("val"): "Normal"})
    ppr = _ensure_child(normal, _w("pPr"))
    spacing = _ensure_child(ppr, _w("spacing"))
    spacing.set(_w("line"), "360")
    spacing.set(_w("lineRule"), "auto")
    rpr = _ensure_child(normal, _w("rPr"))
    color = _ensure_child(rpr, _w("color"))
    color.set(_w("val"), "000000")
    size = _ensure_child(rpr, _w("sz"))
    size.set(_w("val"), "22")
    size_cs = _ensure_child(rpr, _w("szCs"))
    size_cs.set(_w("val"), "22")


def _remove_heading_decoration(root: ET.Element) -> int:
    heading_ids = {"title", "heading1", "heading2", "heading3"}
    removed = 0
    for style in root.iter(_w("style")):
        style_id = (style.get(_w("styleId")) or "").casefold()
        if style_id not in heading_ids:
            continue
        for property_tag in (_w("pPr"), _w("rPr")):
            props = style.find(property_tag)
            if props is None:
                continue
            for decoration in (_w("pBdr"), _w("shd")):
                for node in list(props.findall(decoration)):
                    props.remove(node)
                    removed += 1
    for paragraph in root.iter(_w("p")):
        ppr = paragraph.find(_w("pPr"))
        style_node = ppr.find(_w("pStyle")) if ppr is not None else None
        style_id = (style_node.get(_w("val")) or "").casefold() if style_node is not None else ""
        if style_id not in heading_ids or ppr is None:
            continue
        for decoration in (_w("pBdr"), _w("shd")):
            for node in list(ppr.findall(decoration)):
                ppr.remove(node)
                removed += 1
    return removed

def _format_table(table: ET.Element) -> dict[str, int]:
    tbl_pr = _ensure_child(table, _w("tblPr"), first=True)
    table_style = tbl_pr.find(_w("tblStyle"))
    if table_style is not None:
        tbl_pr.remove(table_style)
    borders = _ensure_child(tbl_pr, _w("tblBorders"))
    for child in list(borders):
        borders.remove(child)
    _set_border(borders, "top", size=12)      # 1.5 pt
    _set_border(borders, "left")
    _set_border(borders, "bottom", size=12)   # 1.5 pt
    _set_border(borders, "right")
    _set_border(borders, "insideH")
    _set_border(borders, "insideV")

    rows = list(table.findall(_w("tr")))
    sized_runs = 0
    if not rows:
        return {"rows": 0, "header_rows": 0, "cant_split_rows": 0, "cell_runs_sized": 0}
    for index, row in enumerate(rows):
        tr_pr = _ensure_child(row, _w("trPr"), first=True)
        cant_split = _ensure_child(tr_pr, _w("cantSplit"))
        cant_split.set(_w("val"), "true")
        if index == 0:
            header = _ensure_child(tr_pr, _w("tblHeader"))
            header.set(_w("val"), "true")
        for cell in row.findall(_w("tc")):
            tc_pr = _ensure_child(cell, _w("tcPr"), first=True)
            old_borders = tc_pr.find(_w("tcBorders"))
            if old_borders is not None:
                tc_pr.remove(old_borders)
            if index == 0:
                cell_borders = ET.SubElement(tc_pr, _w("tcBorders"))
                _set_border(cell_borders, "bottom", size=6)  # 0.75 pt header rule
            for run in cell.iter(_w("r")):
                rpr = _ensure_child(run, _w("rPr"), first=True)
                size = _ensure_child(rpr, _w("sz"))
                size.set(_w("val"), "18")
                size_cs = _ensure_child(rpr, _w("szCs"))
                size_cs.set(_w("val"), "18")
                sized_runs += 1
    return {
        "rows": len(rows), "header_rows": 1,
        "cant_split_rows": len(rows), "cell_runs_sized": sized_runs,
    }

def postprocess_docx(path: str | Path) -> dict[str, Any]:
    """Enforce pure-black typography and academic three-line tables.

    OMML roots are treated as opaque byte slices and restored verbatim after
    surrounding document XML is normalised.
    """
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"DOCX does not exist: {target}")
    with zipfile.ZipFile(target, "r") as source:
        document_bytes = source.read("word/document.xml")
        styles_bytes = source.read("word/styles.xml")

    protected_document, protected_math = _protect_math(document_bytes)
    document_root = ET.fromstring(protected_document)
    styles_root = ET.fromstring(styles_bytes)

    colour_changes = _normalise_colours(document_root) + _normalise_colours(styles_root)
    decoration_removals = _remove_heading_decoration(document_root) + _remove_heading_decoration(styles_root)
    document_typography = _normalise_typography(document_root)
    styles_typography = _normalise_typography(styles_root)
    _enforce_normal_style(styles_root)

    tables = list(document_root.iter(_w("tbl")))
    table_reports = [_format_table(table) for table in tables]
    document_bytes_out = _restore_math(_xml_bytes(document_root), protected_math)
    styles_bytes_out = _xml_bytes(styles_root)

    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{target.stem}.", suffix=".docx", dir=str(target.parent), delete=False
        ) as temporary:
            temp_name = temporary.name
        with zipfile.ZipFile(target, "r") as source, zipfile.ZipFile(
            temp_name, "w", compression=zipfile.ZIP_DEFLATED
        ) as destination:
            destination.comment = source.comment
            for item in source.infolist():
                if item.filename == "word/document.xml":
                    payload = document_bytes_out
                elif item.filename == "word/styles.xml":
                    payload = styles_bytes_out
                else:
                    payload = source.read(item.filename)
                destination.writestr(item, payload)
        os.replace(temp_name, target)
        temp_name = None
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)

    return {
        "file": str(target),
        "colors_normalized": colour_changes,
        "heading_decorations_removed": decoration_removals,
        "tables_processed": len(tables),
        "table_details": table_reports,
        "math_blocks_preserved_verbatim": len(protected_math),
        "document_typography": document_typography,
        "styles_typography": styles_typography,
    }

def _builtin_csl_path(journal: str) -> Path:
    name = journal.casefold()
    if name not in {"nature", "angew", "jacs"}:
        raise ValueError("journal must be one of: nature, angew, jacs")
    candidates = (
        Path(__file__).resolve().parents[3] / "templates" / "csl" / f"{name}.csl",
        Path(__file__).resolve().parents[1] / "csl" / f"{name}.csl",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"Built-in CSL style is missing: {name}.csl")

def build_docx(
    manuscript_path: str | Path,
    output_path: str | Path,
    *,
    csl_json_path: str | Path | None = None,
    journal: str = "nature",
    csl_path: str | Path | None = None,
    reference_doc: str | Path | None = None,
    run_audit: bool = True,
    preview_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Compile Markdown to DOCX with Pandoc/citeproc and post-process OOXML."""
    manuscript = Path(manuscript_path)
    output = Path(output_path)
    if not manuscript.is_file():
        raise FileNotFoundError(f"Manuscript Markdown does not exist: {manuscript}")
    if csl_json_path is not None and not Path(csl_json_path).is_file():
        raise FileNotFoundError(f"CSL-JSON bibliography does not exist: {csl_json_path}")
    if reference_doc is not None and not Path(reference_doc).is_file():
        raise FileNotFoundError(f"Reference DOCX does not exist: {reference_doc}")

    journal_name = journal.casefold()
    if journal_name not in {"nature", "angew", "jacs"}:
        raise ValueError("journal must be one of: nature, angew, jacs")
    custom_csl: Path | None = None
    if csl_path is not None:
        custom_csl = Path(csl_path)
        if not custom_csl.is_file() or custom_csl.suffix.casefold() != ".csl":
            raise FileNotFoundError(f"CSL style must be an existing .csl file: {csl_path}")
    elif csl_json_path is not None:
        custom_csl = _builtin_csl_path(journal_name)

    pandoc = find_pandoc()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_reference: tempfile.TemporaryDirectory[str] | None = None
    if reference_doc is None:
        temporary_reference = tempfile.TemporaryDirectory(prefix="smaf-reference-")
        reference = build_reference_docx(Path(temporary_reference.name) / "reference.docx")
    else:
        reference = Path(reference_doc)

    command = [
        pandoc,
        "--from=markdown+yaml_metadata_block+tex_math_dollars+pipe_tables",
        "--to=docx",
        f"--reference-doc={reference}",
        f"--output={output}",
        str(manuscript),
    ]
    if csl_json_path is not None or csl_path is not None:
        command.append("--citeproc")
        if csl_json_path is not None:
            command.append(f"--bibliography={Path(csl_json_path)}")
        if custom_csl is not None:
            command.append(f"--csl={custom_csl}")

    try:
        completed = subprocess.run(command, check=True, capture_output=True, text=True)
    finally:
        if temporary_reference is not None:
            temporary_reference.cleanup()

    postprocess_report = postprocess_docx(output)
    report: dict[str, Any] = {
        "status": "PASS",
        "output": str(output),
        "pandoc": pandoc,
        "command": command,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "reference_doc": str(reference_doc) if reference_doc is not None else "GENERATED_DEFAULT",
        "postprocess": postprocess_report,
    }
    if run_audit:
        from ..editorial_gates import audit_docx
        audit_report = audit_docx(output)
        report["audit"] = audit_report
        if not audit_report.get("ok", False):
            report["status"] = "FAIL"
    if preview_dir is not None:
        renderer = shutil.which("soffice")
        if renderer is None:
            report["preview"] = "SKIPPED_NO_RENDERER"
        else:
            preview = Path(preview_dir)
            preview.mkdir(parents=True, exist_ok=True)
            rendered = subprocess.run(
                [renderer, "--headless", "--convert-to", "pdf", "--outdir", str(preview), str(output)],
                check=True, capture_output=True, text=True,
            )
            pdf_path = preview / f"{output.stem}.pdf"
            report["preview"] = {
                "status": "CREATED" if pdf_path.is_file() else "COMMAND_COMPLETED",
                "path": str(pdf_path) if pdf_path.is_file() else None,
                "stdout": rendered.stdout,
                "stderr": rendered.stderr,
            }
    return report

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build an editorially normalised Word manuscript with Pandoc and citeproc."
    )
    parser.add_argument("manuscript", help="Markdown source with optional YAML front matter")
    parser.add_argument("output", help="Output DOCX path")
    parser.add_argument("--bibliography", dest="csl_json_path", help="Canonical CSL-JSON from smaf-ref-render")
    parser.add_argument("--journal", choices=("nature", "angew", "jacs"), default="nature")
    parser.add_argument("--csl", dest="csl_path", help="User-provided official CSL 1.0.2 style file")
    parser.add_argument("--reference-doc", help="Existing Pandoc reference.docx")
    parser.add_argument("--no-audit", action="store_true", help="Skip the post-build editorial audit")
    parser.add_argument("--preview-dir", help="Write an optional PDF preview when soffice is available")
    args = parser.parse_args(argv)
    try:
        report = build_docx(
            args.manuscript,
            args.output,
            csl_json_path=args.csl_json_path,
            journal=args.journal,
            csl_path=args.csl_path,
            reference_doc=args.reference_doc,
            run_audit=not args.no_audit,
            preview_dir=args.preview_dir,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        return 0 if report["status"] == "PASS" else 1
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
