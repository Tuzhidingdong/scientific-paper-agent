"""Pandoc-backed, journal-neutral DOCX publication builds.

Markdown parsing, mathematics conversion and citation processing are deliberately
delegated to Pandoc/citeproc. This module only creates a small reference template
and applies deterministic OOXML presentation normalisation.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Sequence
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_NS = "http://www.w3.org/XML/1998/namespace"

ET.register_namespace("w", W_NS)
ET.register_namespace("r", R_NS)
ET.register_namespace("m", M_NS)
ET.register_namespace("a", A_NS)

def _w(local: str) -> str:
    return f"{{{W_NS}}}{local}"

def _xml_bytes(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _normalise_theme_fonts(theme_bytes: bytes) -> tuple[bytes, int]:
    """Pin every declared DrawingML theme font to Arial."""
    root = ET.fromstring(theme_bytes)
    changed = 0
    for local_name in ("latin", "ea", "cs"):
        for node in root.iter(f"{{{A_NS}}}{local_name}"):
            typeface = node.get("typeface")
            if typeface and typeface.strip() and typeface != "Arial":
                node.set("typeface", "Arial")
                changed += 1
    return _xml_bytes(root), changed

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

def _style_xml(font_name: str = "Arial") -> bytes:
    font = escape(font_name, {'"': "&quot;"})
    rfonts = (
        f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" '
        f'w:eastAsia="{font}" w:cs="{font}"/>'
    )

    def paragraph_style(
        style_id: str,
        display_name: str,
        *,
        size: int = 22,
        based_on: bool = True,
        alignment: str = "both",
        line: int = 360,
        after: int = 120,
        before: int = 0,
        bold: bool = False,
        italic: bool = False,
        outline_level: int | None = None,
        keep_next: bool = False,
        default: bool = False,
    ) -> str:
        attrs = ' w:default="1"' if default else ""
        base = '<w:basedOn w:val="Normal"/>' if based_on else ""
        next_style = '<w:next w:val="Normal"/>' if style_id != "Normal" else ""
        qformat = "<w:qFormat/>" if style_id != "Footer" else ""
        ppr: list[str] = []
        if keep_next:
            ppr.append("<w:keepNext/>")
        spacing_attrs = f'w:after="{after}" w:line="{line}" w:lineRule="auto"'
        if before:
            spacing_attrs = f'w:before="{before}" ' + spacing_attrs
        ppr.append(f"<w:spacing {spacing_attrs}/>")
        if style_id in {
            "Normal", "BodyText", "FirstParagraph", "Compact", "Caption",
            "ImageCaption", "Title", "Author", "Affiliation",
            "Heading1", "Heading2", "Heading3", "Heading4",
        }:
            ppr.append('<w:ind w:left="0" w:right="0" w:firstLine="0"/>')
        if alignment:
            ppr.append(f'<w:jc w:val="{alignment}"/>')
        if outline_level is not None:
            ppr.append(f'<w:outlineLvl w:val="{outline_level}"/>')
        rpr = [rfonts]
        if bold:
            rpr.append("<w:b/>")
            rpr.append("<w:bCs/>")
        if italic:
            rpr.append("<w:i/>")
        rpr.append('<w:color w:val="000000"/>')
        rpr.extend((f'<w:sz w:val="{size}"/>', f'<w:szCs w:val="{size}"/>'))
        return (
            f'<w:style w:type="paragraph"{attrs} w:styleId="{style_id}">'
            f'<w:name w:val="{display_name}"/>{base}{next_style}{qformat}'
            f'<w:pPr>{"".join(ppr)}</w:pPr>'
            f'<w:rPr>{"".join(rpr)}</w:rPr></w:style>'
        )

    styles = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="{W_NS}">
  <w:docDefaults>
    <w:rPrDefault><w:rPr>{rfonts}<w:color w:val="000000"/><w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:rPrDefault>
    <w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="360" w:lineRule="auto"/><w:jc w:val="both"/></w:pPr></w:pPrDefault>
  </w:docDefaults>
  {paragraph_style("Normal", "Normal", based_on=False, default=True)}
  {paragraph_style("Title", "Title", size=28, alignment="center", line=360, after=240, bold=True, keep_next=True)}
  {paragraph_style("Author", "Author", size=22, alignment="center", line=276, after=80)}
  {paragraph_style("Affiliation", "Affiliation", size=20, alignment="center", line=240, after=80, italic=True)}
  {paragraph_style("Heading1", "heading 1", size=24, alignment="left", before=240, after=120, bold=True, outline_level=0, keep_next=True)}
  {paragraph_style("Heading2", "heading 2", size=22, alignment="left", before=180, after=90, bold=True, outline_level=1, keep_next=True)}
  {paragraph_style("Heading3", "heading 3", size=22, alignment="left", before=120, after=60, bold=True, italic=True, outline_level=2, keep_next=True)}
  {paragraph_style("Heading4", "heading 4", size=22, alignment="left", before=120, after=60, bold=True, outline_level=3, keep_next=True)}
  {paragraph_style("BodyText", "Body Text")}
  {paragraph_style("FirstParagraph", "First Paragraph")}
  {paragraph_style("Compact", "Compact")}
  {paragraph_style("Caption", "Caption", size=22, line=240, alignment="both", after=120)}
  {paragraph_style("ImageCaption", "Image Caption", size=22, line=240, alignment="both", after=120)}
  {paragraph_style("Bibliography", "Bibliography", size=20, line=240, alignment="left", after=0)}
  {paragraph_style("Footer", "footer", size=20, alignment="center", line=240, after=0)}
</w:styles>'''
    return styles.encode("utf-8")

def build_reference_docx(
    path: str | Path,
    *,
    font_name: str = "Arial",
    page_size: str = "a4",
    margin_mm: float | None = None,
) -> Path:
    """Create a minimal A4/Letter reference.docx with a configurable uniform margin."""
    target = Path(path)
    if not str(font_name).strip():
        raise ValueError("font_name must be a non-empty font family name")
    page_size_name = str(page_size).casefold()
    page_dimensions = {"a4": (11906, 16838), "letter": (12240, 15840)}
    if page_size_name not in page_dimensions:
        raise ValueError("page_size must be one of: a4, letter")
    if margin_mm is None:
        margin_twips = 1440
    else:
        if not math.isfinite(float(margin_mm)) or float(margin_mm) <= 0:
            raise ValueError("margin_mm must be a positive finite number")
        margin_twips = int(round(float(margin_mm) * 1440 / 25.4))
    page_width, page_height = page_dimensions[page_size_name]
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
      <w:pgSz w:w="{page_width}" w:h="{page_height}"/>
      <w:pgMar w:top="{margin_twips}" w:right="{margin_twips}" w:bottom="{margin_twips}" w:left="{margin_twips}" w:header="720" w:footer="720" w:gutter="0"/>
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

def _ensure_arial_rfonts(rpr: ET.Element) -> int:
    """Ensure an rPr has all four explicit Arial font slots."""
    changed = 0
    fonts = _ensure_child(rpr, _w("rFonts"), first=True)
    theme_attributes = {
        _w("asciiTheme"), _w("hAnsiTheme"), _w("eastAsiaTheme"),
        _w("cstheme"), _w("csTheme"),
    }
    for attribute in theme_attributes:
        if attribute in fonts.attrib:
            del fonts.attrib[attribute]
            changed += 1
    for attribute in (_w("ascii"), _w("hAnsi"), _w("eastAsia"), _w("cs")):
        if fonts.get(attribute) != "Arial":
            fonts.set(attribute, "Arial")
            changed += 1
    return changed


def _ensure_style_rpr(style: ET.Element) -> ET.Element:
    rpr = style.find(_w("rPr"))
    if rpr is not None:
        return rpr
    rpr = ET.Element(_w("rPr"))
    following_tags = {_w("tblPr"), _w("trPr"), _w("tcPr"), _w("tblStylePr")}
    index = next((i for i, child in enumerate(list(style)) if child.tag in following_tags), len(style))
    style.insert(index, rpr)
    return rpr


def _normalise_fonts(root: ET.Element) -> int:
    """Remove theme fallbacks, pin explicit runs, and complete style font defaults."""
    changed = 0
    theme_attributes = {
        _w("asciiTheme"), _w("hAnsiTheme"), _w("eastAsiaTheme"),
        _w("cstheme"), _w("csTheme"),
    }
    for fonts in root.iter(_w("rFonts")):
        for attribute in theme_attributes:
            if attribute in fonts.attrib:
                del fonts.attrib[attribute]
                changed += 1
        for attribute in (_w("ascii"), _w("hAnsi"), _w("eastAsia"), _w("cs")):
            if fonts.get(attribute) != "Arial":
                fonts.set(attribute, "Arial")
                changed += 1

    if root.tag == _w("styles"):
        doc_defaults = _ensure_child(root, _w("docDefaults"), first=True)
        rpr_default = _ensure_child(doc_defaults, _w("rPrDefault"), first=True)
        default_rpr = _ensure_child(rpr_default, _w("rPr"), first=True)
        changed += _ensure_arial_rfonts(default_rpr)
        for style in root.iter(_w("style")):
            if style.get(_w("type"), "paragraph") not in {"paragraph", "character"}:
                continue
            changed += _ensure_arial_rfonts(_ensure_style_rpr(style))
    return changed


def _set_paragraph_alignment(paragraph: ET.Element, value: str) -> bool:
    ppr = _ensure_child(paragraph, _w("pPr"), first=True)
    nodes = list(ppr.findall(_w("jc")))
    changed = len(nodes) != 1 or (bool(nodes) and nodes[0].get(_w("val")) != value)
    if nodes:
        nodes[0].set(_w("val"), value)
        for duplicate in nodes[1:]:
            ppr.remove(duplicate)
    else:
        ET.SubElement(ppr, _w("jc"), {_w("val"): value})
    return changed


def _set_paragraph_zero_indent(paragraph: ET.Element) -> bool:
    """Explicitly remove paragraph indentation while retaining unrelated properties."""
    ppr = _ensure_child(paragraph, _w("pPr"), first=True)
    nodes = list(ppr.findall(_w("ind")))
    changed = len(nodes) != 1
    if nodes:
        indent = nodes[0]
        for duplicate in nodes[1:]:
            ppr.remove(duplicate)
    else:
        indent = ET.SubElement(ppr, _w("ind"))

    for attribute in (_w("left"), _w("right"), _w("firstLine")):
        if indent.get(attribute) != "0":
            indent.set(attribute, "0")
            changed = True
    for attribute in (
        _w("hanging"), _w("firstLineChars"), _w("leftChars"), _w("rightChars")
    ):
        if attribute in indent.attrib:
            del indent.attrib[attribute]
            changed = True
    return changed


def _normalise_paragraph_alignments(
    document_root: ET.Element, styles_root: ET.Element
) -> dict[str, int]:
    """Normalise manuscript alignment and zero indentation without disturbing lists or references."""
    centered = 0
    justified = 0
    excluded = {
        "heading1", "heading2", "heading3", "heading4", "heading5", "heading6",
        "bibliography", "listparagraph", "smaftabletext", "author", "affiliation",
    }
    for style in styles_root.iter(_w("style")):
        if style.get(_w("type"), "paragraph") != "paragraph":
            continue
        raw_id = style.get(_w("styleId")) or ""
        style_id = re.sub(r"[^a-z0-9]", "", raw_id.casefold())
        if style_id not in {"bibliography", "listparagraph"}:
            _set_paragraph_zero_indent(style)
        if style_id in {"title", "smaffigureimage", "figure", "author", "affiliation"}:
            centered += int(_set_paragraph_alignment(style, "center"))
        elif style_id not in excluded and style_id not in {"header", "footer"}:
            justified += int(_set_paragraph_alignment(style, "both"))

    body = document_root.find(_w("body"))
    if body is None:
        return {"titles_centered": centered, "paragraphs_justified": justified}

    # Direct children of w:body are body-level paragraphs. Paragraphs inside
    # tables are deliberately excluded by this traversal.
    for paragraph in body.findall(_w("p")):
        ppr = paragraph.find(_w("pPr"))
        style_node = ppr.find(_w("pStyle")) if ppr is not None else None
        raw_id = (style_node.get(_w("val")) or "") if style_node is not None else ""
        style_id = re.sub(r"[^a-z0-9]", "", raw_id.casefold())
        is_image = (
            style_id in {"smaffigureimage", "figure"}
            or paragraph.find(f".//{_w('drawing')}") is not None
            or paragraph.find(f".//{_w('pict')}") is not None
        )
        if is_image:
            centered += int(_set_paragraph_alignment(paragraph, "center"))
            _set_paragraph_zero_indent(paragraph)
            continue

        is_list = ppr is not None and ppr.find(_w("numPr")) is not None
        if is_list or style_id == "bibliography":
            continue

        _set_paragraph_zero_indent(paragraph)
        if style_id in {"title", "author", "affiliation"}:
            centered += int(_set_paragraph_alignment(paragraph, "center"))
        elif style_id not in excluded:
            justified += int(_set_paragraph_alignment(paragraph, "both"))

    return {"titles_centered": centered, "paragraphs_justified": justified}

_FIGURE_CAPTION_START_RE = re.compile(r"^\s*Figure\s+(\d+[A-Za-z]?)\.\s*", re.IGNORECASE)


def _paragraph_text(paragraph: ET.Element) -> str:
    return "".join(node.text or "" for node in paragraph.iter(_w("t")))


def _is_section_heading(paragraph: ET.Element) -> bool:
    ppr = paragraph.find(_w("pPr"))
    style_node = ppr.find(_w("pStyle")) if ppr is not None else None
    style_id = (style_node.get(_w("val")) or "").casefold() if style_node is not None else ""
    text = _paragraph_text(paragraph).strip().casefold()
    return (
        re.sub(r"[^a-z0-9]", "", style_id) in {"heading1", "heading2", "heading3", "title"}
        or text in {"references", "bibliography", "supporting information"}
    )


def _replace_caption_text(paragraph: ET.Element, canonical_text: str) -> None:
    """Replace caption content while keeping its paragraph and run properties."""
    text_nodes = list(paragraph.iter(_w("t")))
    if not text_nodes:
        return
    label_match = _FIGURE_CAPTION_START_RE.match(canonical_text)
    if len(text_nodes) >= 2 and label_match is not None:
        text_nodes[0].text = canonical_text[:label_match.end()]
        text_nodes[1].text = canonical_text[label_match.end():]
        for node in text_nodes[2:]:
            node.text = ""
    else:
        text_nodes[0].text = canonical_text
        for node in text_nodes[1:]:
            node.text = ""
    for node in text_nodes:
        if node.text and (node.text.startswith(" ") or node.text.endswith(" ")):
            node.set(f"{{{XML_NS}}}space", "preserve")


def _deduplicate_docx_figure_caption_sections(document_root: ET.Element) -> dict[str, int]:
    """Prefer inline figure captions, upgrade Unicode from the duplicate section, and remove duplicates."""
    body = document_root.find(_w("body"))
    empty_report = {"inline_captions_upgraded": 0, "duplicate_captions_removed": 0, "sections_removed": 0}
    if body is None:
        return empty_report

    paragraphs = body.findall(_w("p"))
    inline_captions: dict[str, ET.Element] = {}
    for index, paragraph in enumerate(paragraphs[:-1]):
        if paragraph.find(f".//{_w('drawing')}") is None:
            continue
        following = paragraphs[index + 1]
        match = _FIGURE_CAPTION_START_RE.match(_paragraph_text(following).lstrip())
        if match is not None:
            inline_captions.setdefault(match.group(1).casefold(), following)

    if not inline_captions:
        return empty_report

    upgraded = removed = sections_removed = 0
    for heading in list(body.findall(_w("p"))):
        if _paragraph_text(heading).strip().casefold() != "figure captions":
            continue
        current_children = list(body)
        try:
            heading_index = current_children.index(heading)
        except ValueError:
            continue
        section_nodes: list[ET.Element] = []
        for child in current_children[heading_index + 1:]:
            if child.tag == _w("p") and _is_section_heading(child):
                break
            section_nodes.append(child)

        duplicate_nodes: list[ET.Element] = []
        nonduplicate_content = False
        for child in section_nodes:
            if child.tag != _w("p"):
                nonduplicate_content = True
                continue
            text = _paragraph_text(child).strip()
            if not text:
                continue
            match = _FIGURE_CAPTION_START_RE.match(text)
            if match is None:
                nonduplicate_content = True
                continue
            number = match.group(1).casefold()
            inline = inline_captions.get(number)
            if inline is None:
                nonduplicate_content = True
                continue
            inline_text = _paragraph_text(inline)
            canonical_symbols = set(re.findall(r"[\u0370-\u03FF\u1F00-\u1FFF\u2212]", text))
            inline_symbols = set(re.findall(r"[\u0370-\u03FF\u1F00-\u1FFF\u2212]", inline_text))
            canonical_has_omml = any(
                node.tag.rsplit("}", 1)[-1] == "SmafMathPlaceholder"
                for node in child.iter()
            )
            inline_has_omml = any(
                node.tag.rsplit("}", 1)[-1] == "SmafMathPlaceholder"
                for node in inline.iter()
            )
            ascii_math_downgrade = re.search(
                r"\b(?:beta[35]?|Delta|Kd\s+app)\b|10\s*-\s*\d+",
                inline_text,
                re.IGNORECASE,
            ) is not None
            canonical_math = bool(canonical_symbols) or canonical_has_omml
            if (
                canonical_symbols.difference(inline_symbols)
                or (canonical_has_omml and not inline_has_omml)
                or (ascii_math_downgrade and canonical_math)
            ):
                inline_ppr = inline.find(_w("pPr"))
                for inline_child in list(inline):
                    if inline_child is not inline_ppr:
                        inline.remove(inline_child)
                for canonical_child in list(child):
                    if canonical_child.tag == _w("pPr"):
                        continue
                    inline.append(deepcopy(canonical_child))
                upgraded += 1
            duplicate_nodes.append(child)

        for duplicate in duplicate_nodes:
            if duplicate in list(body):
                body.remove(duplicate)
                removed += 1
        if duplicate_nodes and not nonduplicate_content:
            if heading in list(body):
                body.remove(heading)
                sections_removed += 1
            for child in section_nodes:
                if child.tag == _w("p") and not _paragraph_text(child).strip() and child in list(body):
                    body.remove(child)

    return {
        "inline_captions_upgraded": upgraded,
        "duplicate_captions_removed": removed,
        "sections_removed": sections_removed,
    }


def _enforce_caption_and_bibliography_formatting(
    document_root: ET.Element,
) -> dict[str, int]:
    """Apply caption, bibliography, and ordinary-body paragraph spacing."""
    body = document_root.find(_w("body"))
    if body is None:
        return {"caption_paragraphs": 0, "caption_runs_sized": 0, "bibliography_paragraphs": 0}

    caption_pattern = re.compile(
        r"^(?:Figure|Fig\.|Table)\s+(?:S?\d+[A-Za-z]?)\s*[.:](?:\s|$)",
        re.IGNORECASE,
    )
    body_paragraph_ids = {id(paragraph) for paragraph in body.findall(_w("p"))}
    caption_paragraphs = caption_runs_sized = bibliography_paragraphs = 0

    def set_line_spacing(paragraph: ET.Element, line: str) -> None:
        ppr = _ensure_child(paragraph, _w("pPr"), first=True)
        nodes = list(ppr.findall(_w("spacing")))
        spacing = nodes[0] if nodes else ET.SubElement(ppr, _w("spacing"))
        for duplicate in nodes[1:]:
            ppr.remove(duplicate)
        spacing.set(_w("line"), line)
        spacing.set(_w("lineRule"), "auto")

    def set_run_size(run: ET.Element) -> None:
        rpr = _ensure_child(run, _w("rPr"), first=True)
        for tag in (_w("sz"), _w("szCs")):
            nodes = list(rpr.findall(tag))
            size = nodes[0] if nodes else ET.SubElement(rpr, tag)
            for duplicate in nodes[1:]:
                rpr.remove(duplicate)
            size.set(_w("val"), "22")

    heading_ids = {"heading1", "heading2", "heading3", "heading4", "heading5", "heading6"}
    for paragraph in document_root.iter(_w("p")):
        ppr = paragraph.find(_w("pPr"))
        style_node = ppr.find(_w("pStyle")) if ppr is not None else None
        raw_style_id = (style_node.get(_w("val")) or "") if style_node is not None else ""
        style_id = re.sub(r"[^a-z0-9]", "", raw_style_id.casefold())
        paragraph_text = "".join(node.text or "" for node in paragraph.iter(_w("t"))).lstrip()
        has_drawing = paragraph.find(f".//{_w('drawing')}") is not None
        is_pure_image = has_drawing and not paragraph_text

        is_caption = (
            style_id in {"caption", "imagecaption"}
            or (
                id(paragraph) in body_paragraph_ids
                and caption_pattern.match(paragraph_text) is not None
            )
        )
        if is_caption:
            _set_paragraph_alignment(paragraph, "both")
            set_line_spacing(paragraph, "240")
            caption_paragraphs += 1
            for run in paragraph.iter(_w("r")):
                set_run_size(run)
                caption_runs_sized += 1
        elif style_id == "bibliography":
            set_line_spacing(paragraph, "240")
            bibliography_paragraphs += 1
        elif (
            id(paragraph) in body_paragraph_ids
            and style_id != "title"
            and style_id not in heading_ids
            and not is_pure_image
        ):
            set_line_spacing(paragraph, "360")

    return {
        "caption_paragraphs": caption_paragraphs,
        "caption_runs_sized": caption_runs_sized,
        "bibliography_paragraphs": bibliography_paragraphs,
    }


def _normalise_typography(root: ET.Element) -> dict[str, int]:
    sizes_changed = 0
    spacing_changed = 0
    allowed_sizes = {18, 19, 20, 22, 24, 28}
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
    spacing.set(_w("after"), "120")
    rpr = _ensure_child(normal, _w("rPr"))
    fonts = _ensure_child(rpr, _w("rFonts"), first=True)
    for attribute in (_w("ascii"), _w("hAnsi"), _w("eastAsia"), _w("cs")):
        fonts.set(attribute, "Arial")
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

def _enforce_heading_bold(
    document_root: ET.Element, styles_root: ET.Element
) -> int:
    """Force Heading1–Heading6 styles bold and clear run-level bold overrides."""
    heading_ids = {f"heading{level}" for level in range(1, 7)}
    changes = 0

    for style in styles_root.iter(_w("style")):
        raw_style_id = style.get(_w("styleId")) or ""
        style_id = re.sub(r"[^a-z0-9]", "", raw_style_id.casefold())
        if style_id not in heading_ids:
            continue
        rpr = _ensure_child(style, _w("rPr"))
        for tag in (_w("b"), _w("bCs")):
            nodes = list(rpr.findall(tag))
            node = nodes[0] if nodes else ET.SubElement(rpr, tag)
            for duplicate in nodes[1:]:
                rpr.remove(duplicate)
                changes += 1
            if _w("val") in node.attrib:
                del node.attrib[_w("val")]
                changes += 1
            if len(nodes) == 0:
                changes += 1

    for paragraph in document_root.iter(_w("p")):
        ppr = paragraph.find(_w("pPr"))
        style_node = ppr.find(_w("pStyle")) if ppr is not None else None
        raw_style_id = (style_node.get(_w("val")) or "") if style_node is not None else ""
        style_id = re.sub(r"[^a-z0-9]", "", raw_style_id.casefold())
        if style_id not in heading_ids:
            continue
        for rpr in paragraph.iter(_w("rPr")):
            for tag in (_w("b"), _w("bCs")):
                for node in list(rpr.findall(tag)):
                    if node.get(_w("val")) == "0":
                        rpr.remove(node)
                        changes += 1
    return changes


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
        theme_bytes = (
            source.read("word/theme/theme1.xml")
            if "word/theme/theme1.xml" in source.namelist()
            else None
        )

    protected_document, protected_math = _protect_math(document_bytes)
    document_root = ET.fromstring(protected_document)
    styles_root = ET.fromstring(styles_bytes)
    section_geometry = [
        {name: deepcopy(section.find(_w(name))) for name in ("pgSz", "pgMar")}
        for section in document_root.iter(_w("sectPr"))
    ]
    figure_caption_report = _deduplicate_docx_figure_caption_sections(document_root)
    used_math_indices = {
        node.get("data-smaf-index")
        for node in document_root.iter()
        if node.tag.rsplit("}", 1)[-1] == "SmafMathPlaceholder"
    }
    protected_math = [
        (token, original)
        for token, original in protected_math
        if (
            (match := re.search(rb'data-smaf-index="(\d+)"', token)) is not None
            and match.group(1).decode("ascii") in used_math_indices
        )
    ]
    heading_bold_changes = _enforce_heading_bold(document_root, styles_root)
    theme_bytes_out, theme_fonts_rewritten = (
        _normalise_theme_fonts(theme_bytes) if theme_bytes is not None else (None, 0)
    )

    colour_changes = _normalise_colours(document_root) + _normalise_colours(styles_root)
    decoration_removals = _remove_heading_decoration(document_root) + _remove_heading_decoration(styles_root)
    document_typography = _normalise_typography(document_root)
    styles_typography = _normalise_typography(styles_root)
    _enforce_normal_style(styles_root)
    fonts_locked = _normalise_fonts(document_root) + _normalise_fonts(styles_root)
    alignment_report = _normalise_paragraph_alignments(document_root, styles_root)
    caption_bibliography_report = _enforce_caption_and_bibliography_formatting(document_root)

    tables = list(document_root.iter(_w("tbl")))
    table_reports = [_format_table(table) for table in tables]
    _restore_section_page_geometry(document_root, section_geometry)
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
                elif item.filename == "word/theme/theme1.xml" and theme_bytes_out is not None:
                    payload = theme_bytes_out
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
        "fonts_locked_to_arial": fonts_locked,
        "alignment": alignment_report,
        "caption_bibliography_formatting": caption_bibliography_report,
        "theme_fonts_rewritten": theme_fonts_rewritten,
        "figure_caption_deduplication": figure_caption_report,
        "heading_bold_changes": heading_bold_changes,
    }

def _restore_section_page_geometry(
    document_root: ET.Element,
    original_geometry: list[dict[str, ET.Element | None]],
) -> None:
    """Restore each source section's page size and margins without normalising them."""
    sections = list(document_root.iter(_w("sectPr")))
    for index, section in enumerate(sections):
        if index >= len(original_geometry):
            break
        for local_name in ("pgSz", "pgMar"):
            original = original_geometry[index].get(local_name)
            if original is None:
                continue
            replacement = deepcopy(original)
            current = section.find(_w(local_name))
            if current is not None:
                insert_at = list(section).index(current)
                section.remove(current)
                section.insert(insert_at, replacement)
            else:
                children = list(section)
                insert_at = len(children)
                if local_name == "pgSz":
                    margin = section.find(_w("pgMar"))
                    if margin is not None:
                        insert_at = children.index(margin)
                else:
                    page_size = section.find(_w("pgSz"))
                    if page_size is not None:
                        insert_at = children.index(page_size) + 1
                section.insert(insert_at, replacement)


def _find_journal_reference_docx(
    journal: str, repository_root: str | Path | None = None
) -> Path | None:
    """Find an existing journal reference template in the documented priority order."""
    root = Path(repository_root) if repository_root is not None else Path(__file__).resolve().parents[3]
    candidates = (
        root / "templates" / "docx" / f"{journal.casefold()}.docx",
        root / "publisher_guides" / "journals" / journal.casefold() / "template.docx",
    )
    return next((candidate for candidate in candidates if candidate.is_file()), None)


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



def _protect_inline_markdown_literals(
    line: str, protected: list[str]
) -> str:
    """Mask inline code and math so citation rewrites cannot touch their contents."""
    patterns = (
        re.compile(r"(?P<ticks>\x60+).*?(?P=ticks)"),
        re.compile(
            r"(?<!\\)(?P<dollar>" + re.escape("$") + r"{1,2})(?!\$).*?"
            r"(?<!\\)(?P=dollar)(?!\$)"
        ),
        re.compile(r"\\\([^\n]*?\\\)|\\\[.*?\\\]"),
    )

    def mask(match: re.Match[str]) -> str:
        token = f"\x00SMAF-PROTECTED-{len(protected)}\x00"
        protected.append(match.group(0))
        return token

    for pattern in patterns:
        line = pattern.sub(mask, line)
    return line


def _protect_markdown_literals(markdown_text: str) -> tuple[str, list[str]]:
    """Mask fenced/indented code and display math while preserving line boundaries."""
    protected: list[str] = []
    output: list[str] = []
    fence_char: str | None = None
    fence_size = 0
    math_close: str | None = None

    for raw_line in markdown_text.splitlines(keepends=True):
        if raw_line.endswith("\r\n"):
            line, ending = raw_line[:-2], "\r\n"
        elif raw_line.endswith("\n") or raw_line.endswith("\r"):
            line, ending = raw_line[:-1], raw_line[-1:]
        else:
            line, ending = raw_line, ""

        fence_match = re.match(r" {0,3}(\x60{3,}|~{3,})", line)
        if fence_char is not None:
            token = f"\x00SMAF-PROTECTED-{len(protected)}\x00"
            protected.append(line)
            output.append(token + ending)
            if re.match(
                rf" {{0,3}}{re.escape(fence_char)}{{{fence_size},}}[ \t]*$",
                line,
            ):
                fence_char = None
                fence_size = 0
            continue
        if fence_match is not None:
            marker = fence_match.group(1)
            fence_char, fence_size = marker[0], len(marker)
            token = f"\x00SMAF-PROTECTED-{len(protected)}\x00"
            protected.append(line)
            output.append(token + ending)
            continue

        if math_close is not None:
            token = f"\x00SMAF-PROTECTED-{len(protected)}\x00"
            protected.append(line)
            output.append(token + ending)
            if math_close in line:
                math_close = None
            continue

        math_open = re.match(r" {0,3}(\$\$|\\\[)", line)
        if math_open is not None:
            opener = math_open.group(1)
            closer = "$$" if opener == "$$" else r"\]"
            if closer not in line[len(opener):]:
                math_close = closer
            token = f"\x00SMAF-PROTECTED-{len(protected)}\x00"
            protected.append(line)
            output.append(token + ending)
            continue

        if line.startswith("    ") or line.startswith("\t"):
            token = f"\x00SMAF-PROTECTED-{len(protected)}\x00"
            protected.append(line)
            output.append(token + ending)
            continue

        output.append(_protect_inline_markdown_literals(line, protected) + ending)

    return "".join(output), protected


def _restore_markdown_literals(markdown_text: str, protected: list[str]) -> str:
    for index, original in enumerate(protected):
        token = f"\x00SMAF-PROTECTED-{index}\x00"
        markdown_text = markdown_text.replace(token, original)
    return markdown_text


def _normalise_title_value(value: str) -> str:
    """Normalize title text for duplicate detection, ignoring a terminal period."""
    normalized = " ".join(value.split()).casefold()
    return re.sub(r"[.。]+$", "", normalized).strip()


def _remove_duplicate_front_matter_title(markdown_text: str) -> str:
    """Remove a duplicate first-body H1 or standalone bold paragraph."""
    lines = markdown_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return markdown_text

    closing = next(
        (index for index in range(1, len(lines))
         if lines[index].strip() in {"---", "..."}),
        None,
    )
    if closing is None:
        return markdown_text

    title_value: str | None = None
    for line in lines[1:closing]:
        match = re.match(r"^\s*title\s*:\s*(.*?)\s*$", line, re.IGNORECASE)
        if match is None:
            continue
        title_value = match.group(1).strip()
        if len(title_value) >= 2 and title_value[0] == title_value[-1] == '"':
            try:
                title_value = str(json.loads(title_value))
            except (json.JSONDecodeError, TypeError):
                title_value = title_value[1:-1]
        elif len(title_value) >= 2 and title_value[0] == title_value[-1] == "'":
            title_value = title_value[1:-1].replace("''", "'")
        else:
            title_value = re.split(r"\s+#", title_value, maxsplit=1)[0].strip()
        break

    if not title_value:
        return markdown_text

    first_body = next(
        (index for index in range(closing + 1, len(lines)) if lines[index].strip()),
        None,
    )
    if first_body is None:
        return markdown_text

    first_line = lines[first_body]
    heading = re.fullmatch(r" {0,3}#\s+(.+?)\s*#*\s*", first_line)
    if heading is not None:
        duplicate_title = heading.group(1).strip()
    else:
        bold = re.fullmatch(r" {0,3}\*\*(.+?)\*\*[ \t]*", first_line)
        if bold is None:
            return markdown_text
        duplicate_title = bold.group(1).strip()

    if _normalise_title_value(duplicate_title) != _normalise_title_value(title_value):
        return markdown_text

    del lines[first_body]
    result = "\n".join(lines)
    return result + ("\n" if markdown_text.endswith(("\n", "\r")) else "")


def _load_csl_reference_ids(csl_json_path: str | Path) -> list[str]:
    """Read bibliography IDs in their serialized order."""
    data = json.loads(Path(csl_json_path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("references")
    if not isinstance(data, list):
        raise ValueError("CSL-JSON must contain an ordered list of reference objects")
    identifiers: list[str] = []
    for reference in data:
        if not isinstance(reference, dict) or reference.get("id") is None:
            raise ValueError("Each CSL-JSON reference must contain an id")
        identifiers.append(str(reference["id"]))
    return identifiers


_NUMERIC_CITATION_RE = re.compile(
    r"\[\s*(\d+(?:\s*(?:[,;]\s*\d+|[-–—]\s*\d+))*)\s*\]"
)


def _numeric_citation_indices(value: str) -> list[int] | None:
    indices: list[int] = []
    for part in re.split(r"\s*[,;]\s*", value.strip()):
        range_match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", part)
        if range_match is not None:
            start, end = map(int, range_match.groups())
            if end < start or end - start > 1000:
                return None
            indices.extend(range(start, end + 1))
            continue
        if not part.isdigit():
            return None
        indices.append(int(part))
    return indices or None


_MIXED_NUMERIC_CITATION_CHAIN_RE = re.compile(
    r"\[\d+\](?:\d+|\[\d+\])+"
)


def _convert_mixed_numeric_citation_chains(
    markdown_text: str, reference_ids: list[str]
) -> str:
    """Repair citation chains with bracketed and concatenated superscript digits."""
    def replace(match: re.Match[str]) -> str:
        parts = re.findall(r"\[(\d+)\]|(\d+)", match.group(0))
        indices: list[int] = []
        for bracketed, compact in parts:
            if bracketed:
                indices.append(int(bracketed))
            else:
                indices.extend(int(digit) for digit in compact)
        if not indices or any(index < 1 or index > len(reference_ids) for index in indices):
            return match.group(0)
        return "[" + "; ".join(
            f"@{reference_ids[index - 1]}" for index in indices
        ) + "]"

    return _MIXED_NUMERIC_CITATION_CHAIN_RE.sub(replace, markdown_text)


def _convert_numeric_citations(markdown_text: str, reference_ids: list[str]) -> str:
    def replace(match: re.Match[str]) -> str:
        indices = _numeric_citation_indices(match.group(1))
        if indices is None or any(index < 1 or index > len(reference_ids) for index in indices):
            return match.group(0)
        return "[" + "; ".join(f"@{reference_ids[index - 1]}" for index in indices) + "]"

    return _NUMERIC_CITATION_RE.sub(replace, markdown_text)


_ADJACENT_CITATION_RE = re.compile(
    r"\[\s*@[^]\r\n]+?\](?:[ \t]*(?:,[ \t]*)?\[\s*@[^]\r\n]+?\])+"
)


def _merge_adjacent_pandoc_citations(markdown_text: str) -> str:
    """Merge adjacent bracketed citations separated by spaces or commas."""
    def replace(match: re.Match[str]) -> str:
        citations = re.findall(r"\[\s*(@[^]\r\n]+?)\s*\]", match.group(0))
        return "[" + "; ".join(citation.strip() for citation in citations) + "]"

    return _ADJACENT_CITATION_RE.sub(replace, markdown_text)


def _merge_adjacent_bare_pandoc_citations(
    markdown_text: str, reference_ids: list[str]
) -> str:
    """Wrap whitespace/comma-linked bare @IDs only when every ID is canonical."""
    identifiers = sorted(
        {str(identifier) for identifier in reference_ids if str(identifier)},
        key=len,
        reverse=True,
    )
    if len(identifiers) < 2:
        return markdown_text

    alternatives = "|".join(re.escape(identifier) for identifier in identifiers)
    # Only accept a token boundary after an exact CSL ID. A final sentence
    # period is allowed, but a period followed by a letter remains part of an ID.
    token = (
        rf"@(?:{alternatives})"
        r"(?=$|[\s,;)\]}!?]|\.(?![A-Za-z0-9]))"
    )
    separator = r"(?:[ \t]+|[ \t]*,[ \t]*)"
    chain_re = re.compile(
        rf"(?<![A-Za-z0-9_@])({token}(?:{separator}{token})+)"
    )

    def replace(match: re.Match[str]) -> str:
        original = match.group(1)
        prefix = markdown_text[:match.start()]
        suffix = markdown_text[match.end():]

        # Do not rewrite content inside a Markdown bracket expression, and do
        # not partially consume a longer adjacent chain containing an unknown ID.
        if prefix.rfind("[") > prefix.rfind("]"):
            return original
        if re.search(
            r"@[^\s,;()\[\]{}<>]+(?:[ \t]+|[ \t]*,[ \t]*)$",
            prefix,
        ):
            return original
        if re.match(separator + r"@", suffix):
            return original

        citations = re.findall(r"@(?:" + alternatives + r")", original)
        return "[" + "; ".join(citations) + "]"

    return chain_re.sub(replace, markdown_text)


def _anchor_references_and_remove_empty_tail_headings(
    markdown_text: str, *, add_missing_heading: bool = False
) -> str:
    """Place the bibliography anchor and remove stale bibliography placeholders."""
    lines = markdown_text.splitlines()
    placeholder_re = re.compile(
        r"^\s*\[AUTHOR INPUT REQUIRED:\s*bibliography\b.*\]\s*$",
        re.IGNORECASE,
    )
    # A stale placeholder is not useful author-facing content, regardless of
    # whether it appears under References or elsewhere in the source document.
    lines = [line for line in lines if placeholder_re.fullmatch(line) is None]

    references_heading_re = re.compile(
        r" {0,3}(#{1,2})[ \t]+References[ \t]*#*[ \t]*",
        re.IGNORECASE,
    )
    reference_index = next(
        (
            index for index, line in enumerate(lines)
            if references_heading_re.fullmatch(line)
        ),
        None,
    )

    if reference_index is not None:
        heading = references_heading_re.fullmatch(lines[reference_index])
        assert heading is not None
        level = len(heading.group(1))
        section_end = len(lines)
        for candidate in range(reference_index + 1, len(lines)):
            next_heading = re.match(r"^ {0,3}(#{1,6})[ \t]+", lines[candidate])
            if next_heading is not None and len(next_heading.group(1)) <= level:
                section_end = candidate
                break
        has_anchor = any(
            re.fullmatch(r" {0,3}:::\s*\{#refs\}\s*", lines[candidate])
            for candidate in range(reference_index + 1, section_end)
        )
        if not has_anchor:
            first_content = reference_index + 1
            while first_content < section_end and not lines[first_content].strip():
                first_content += 1
            lines[reference_index + 1:first_content] = ["", "::: {#refs}", ":::", ""]
    elif add_missing_heading:
        # Move any orphan anchor to the proper References location rather than
        # leaving it after declarations or creating a second bibliography div.
        lines = [
            line for line in lines
            if re.fullmatch(r" {0,3}:::\s*\{#refs\}\s*", line) is None
        ]
        tail_declaration_re = re.compile(
            r" {0,3}#{1,2}[ \t]+"
            r"(?:Acknowledgements|Author Contributions|Competing Interests)"
            r"[ \t]*#*[ \t]*",
            re.IGNORECASE,
        )
        insertion_index = next(
            (
                index for index, line in enumerate(lines)
                if tail_declaration_re.fullmatch(line)
            ),
            None,
        )
        if insertion_index is None:
            # Retain the previous cleanup of empty terminal headings, then put
            # References at the true end of the manuscript/SI.
            while lines and not lines[-1].strip():
                lines.pop()
            while lines and re.fullmatch(
                r" {0,3}#{1,6}[ \t]+.*?[ \t]*#*[ \t]*", lines[-1]
            ):
                lines.pop()
                while lines and not lines[-1].strip():
                    lines.pop()
            insertion_index = len(lines)

        before = lines[:insertion_index]
        after = lines[insertion_index:]
        while before and not before[-1].strip():
            before.pop()
        while after and not after[0].strip():
            after.pop()

        block = ["## References", "", "::: {#refs}", ":::"]
        if before:
            before.append("")
        if after:
            block.append("")
        lines = before + block + after

    # Preserve the established behavior of dropping empty trailing headings.
    while lines and not lines[-1].strip():
        lines.pop()
    while lines and re.fullmatch(
        r" {0,3}#{1,6}[ \t]+.*?[ \t]*#*[ \t]*", lines[-1]
    ):
        lines.pop()
        while lines and not lines[-1].strip():
            lines.pop()

    result = "\n".join(lines)
    return result + ("\n" if markdown_text.endswith(("\n", "\r")) and result else "")


def _contains_pandoc_citation(markdown_text: str) -> bool:
    """Return true for a Pandoc citation token outside protected Markdown regions."""
    return re.search(
        r"(?<![A-Za-z0-9_])(?:-?@)[A-Za-z0-9_][A-Za-z0-9_.:/#-]*",
        markdown_text,
    ) is not None

def _split_pipe_table_row(line: str) -> list[str] | None:
    lines = markdown_text.splitlines()
    for index, line in enumerate(lines):
        heading = re.fullmatch(
            r" {0,3}(#{1,2})[ \t]+References[ \t]*#*[ \t]*",
            line,
            re.IGNORECASE,
        )
        if heading is None:
            continue
        level = len(heading.group(1))
        section_end = len(lines)
        for candidate in range(index + 1, len(lines)):
            next_heading = re.match(r"^ {0,3}(#{1,6})[ \t]+", lines[candidate])
            if next_heading is not None and len(next_heading.group(1)) <= level:
                section_end = candidate
                break
        has_anchor = any(
            re.fullmatch(r" {0,3}:::\s*\{#refs\}\s*", lines[candidate])
            for candidate in range(index + 1, section_end)
        )
        if has_anchor:
            break

        first_content = index + 1
        while first_content < section_end and not lines[first_content].strip():
            first_content += 1
        if (
            first_content < section_end
            and re.match(
                r"^\s*\[AUTHOR INPUT REQUIRED:\s*bibliography\b.*\]\s*$",
                lines[first_content],
                re.IGNORECASE,
            )
        ):
            first_content += 1
            while first_content < section_end and not lines[first_content].strip():
                first_content += 1

        lines[index + 1:first_content] = ["", "::: {#refs}", ":::", ""]
        break

    while lines and not lines[-1].strip():
        lines.pop()
    while lines and re.fullmatch(r" {0,3}#{1,6}[ \t]+.*?[ \t]*#*[ \t]*", lines[-1]):
        lines.pop()
        while lines and not lines[-1].strip():
            lines.pop()

    result = "\n".join(lines)
    return result + ("\n" if markdown_text.endswith(("\n", "\r")) and result else "")


def _split_pipe_table_row(line: str) -> list[str] | None:
    stripped = line.strip()
    if "|" not in stripped:
        return None
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    cells = re.split(r"(?<!\\)\|", stripped)
    return cells if len(cells) > 1 else None


def _is_pipe_table_separator(cells: list[str]) -> bool:
    return bool(cells) and all(
        re.fullmatch(r"\s*:?-{3,}:?\s*", cell) is not None for cell in cells
    )


def _normalise_pipe_tables(markdown_text: str) -> str:
    lines = markdown_text.splitlines()
    index = 0
    while index + 1 < len(lines):
        header_cells = _split_pipe_table_row(lines[index])
        separator_cells = _split_pipe_table_row(lines[index + 1])
        if (
            header_cells is None
            or separator_cells is None
            or len(header_cells) != len(separator_cells)
            or not _is_pipe_table_separator(separator_cells)
        ):
            index += 1
            continue

        column_count = len(header_cells)
        row_indexes: list[int] = []
        parsed_rows: list[list[str]] = []
        cursor = index + 2
        while cursor < len(lines):
            cells = _split_pipe_table_row(lines[cursor])
            if cells is None or len(cells) != column_count:
                break
            row_indexes.append(cursor)
            parsed_rows.append(cells)
            cursor += 1

        integer_columns: set[int] = set()
        integer_cell = re.compile(r"[+-]?\d+(?:\.0+)?")
        decimal_integer_cell = re.compile(r"[+-]?\d+\.0+")
        for column in range(column_count):
            values = [row[column].strip() for row in parsed_rows if row[column].strip()]
            if (
                values
                and any(decimal_integer_cell.fullmatch(value) for value in values)
                and all(integer_cell.fullmatch(value) for value in values)
            ):
                integer_columns.add(column)

        rows_to_remove: set[int] = set()
        for row_offset in range(len(parsed_rows) - 1, -1, -1):
            cells = parsed_rows[row_offset]
            if column_count > 2 and all(not cell.strip() for cell in cells[2:]):
                rows_to_remove.add(row_indexes[row_offset])
            else:
                break

        for row_offset, cells in enumerate(parsed_rows):
            if row_indexes[row_offset] in rows_to_remove:
                continue
            for column in integer_columns:
                cell = cells[column]
                match = re.fullmatch(r"(\s*)[+-]?\d+\.0+(\s*)", cell)
                if match is not None:
                    number = re.search(r"[+-]?\d+", cell)
                    if number is not None:
                        cells[column] = match.group(1) + number.group(0) + match.group(2)

        for row_offset, row_index in enumerate(row_indexes):
            if row_index not in rows_to_remove:
                original = lines[row_index]
                leading = "|" if original.lstrip().startswith("|") else ""
                trailing = "|" if original.rstrip().endswith("|") else ""
                lines[row_index] = leading + "|".join(parsed_rows[row_offset]) + trailing
        for row_index in sorted(rows_to_remove, reverse=True):
            del lines[row_index]
        index = cursor - len(rows_to_remove)

    result = "\n".join(lines)
    return result + ("\n" if markdown_text.endswith(("\n", "\r")) and result else "")


def _remove_duplicate_figure_captions_section(markdown_text: str) -> str:
    """Remove a duplicate caption section when inline figures already carry its figure numbers."""
    lines = markdown_text.splitlines()
    heading_pattern = re.compile(r"^ {0,3}##[ \t]+Figure Captions[ \t]*#*[ \t]*$", re.IGNORECASE)
    heading_indexes = [
        index for index, line in enumerate(lines)
        if heading_pattern.fullmatch(line)
    ]
    if not heading_indexes:
        return markdown_text

    heading_index = heading_indexes[-1]
    section_end = next(
        (
            index for index in range(heading_index + 1, len(lines))
            if re.match(r"^ {0,3}#{1,2}[ \t]+", lines[index])
        ),
        len(lines),
    )
    body_lines = lines[:heading_index]
    section_lines = lines[heading_index + 1:section_end]
    body_text = "\n".join(body_lines)
    if not re.search(r"!\[[^\]]*\]\s*(?:\([^)]*\)|\[[^]]*\])", body_text):
        return markdown_text

    caption_start = re.compile(
        r"^(?:[-*+]\s+|\d+[.)]\s+)?\*{0,2}Figure\s+(?P<number>\d+)\.\*{0,2}\s*(?P<text>.*?)\s*$",
        re.IGNORECASE,
    )

    def parse_captions(caption_lines: list[str]) -> dict[str, list[dict[str, Any]]]:
        found: dict[str, list[dict[str, Any]]] = {}
        active: dict[str, Any] | None = None

        def flush() -> None:
            nonlocal active
            if active is not None:
                active["text"] = re.sub(r"[*_\x60]", "", " ".join(active["parts"])).strip()
                found.setdefault(active["number"], []).append(active)
            active = None

        for line_index, raw_line in enumerate(caption_lines):
            stripped = raw_line.strip()
            if not stripped:
                flush()
                continue
            match = caption_start.match(stripped)
            if match is not None:
                flush()
                leading = raw_line[:len(raw_line) - len(raw_line.lstrip())]
                active = {
                    "number": match.group("number"),
                    "start": line_index,
                    "end": line_index,
                    "prefix": leading + stripped[:match.start("text")],
                    "first_text": match.group("text"),
                    "continuations": [],
                    "parts": [match.group("text")],
                }
            elif active is not None:
                active["end"] = line_index
                active["continuations"].append(raw_line)
                active["parts"].append(stripped)
        flush()
        return found

    def section_contains_only_captions(caption_lines: list[str]) -> bool:
        active = False
        found_any = False
        for line in caption_lines:
            stripped = line.strip()
            if not stripped:
                active = False
                continue
            if caption_start.match(stripped):
                active = True
                found_any = True
            elif not active:
                return False
        return found_any

    inline_captions = parse_captions(body_lines)
    listed_captions = parse_captions(section_lines)
    if not inline_captions or not listed_captions:
        return markdown_text
    if not section_contains_only_captions(section_lines):
        return markdown_text

    inline_numbers = {int(number) for number in inline_captions}
    listed_numbers = {int(number) for number in listed_captions}

    def is_one_to_k(numbers: set[int]) -> bool:
        return bool(numbers) and min(numbers) == 1 and max(numbers) == len(numbers)

    if (
        inline_numbers != listed_numbers
        or not is_one_to_k(inline_numbers)
        or not is_one_to_k(listed_numbers)
    ):
        return markdown_text

    greek_names = {
        "α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta",
        "ε": "epsilon", "ζ": "zeta", "η": "eta", "θ": "theta",
        "ι": "iota", "κ": "kappa", "λ": "lambda", "μ": "mu",
        "ν": "nu", "ξ": "xi", "ο": "omicron", "π": "pi",
        "ρ": "rho", "σ": "sigma", "ς": "sigma", "τ": "tau",
        "υ": "upsilon", "φ": "phi", "χ": "chi", "ψ": "psi",
        "ω": "omega",
        "Α": "alpha", "Β": "beta", "Γ": "gamma", "Δ": "delta",
        "Ε": "epsilon", "Ζ": "zeta", "Η": "eta", "Θ": "theta",
        "Ι": "iota", "Κ": "kappa", "Λ": "lambda", "Μ": "mu",
        "Ν": "nu", "Ξ": "xi", "Ο": "omicron", "Π": "pi",
        "Ρ": "rho", "Σ": "sigma", "Τ": "tau", "Υ": "upsilon",
        "Φ": "phi", "Χ": "chi", "Ψ": "psi", "Ω": "omega",
    }
    symbol_translation = str.maketrans({**greek_names, "−": "-"})

    def comparable_caption(value: str) -> str:
        plain = re.sub(r"[*_\x60]", "", value)
        normalised = plain.translate(symbol_translation).casefold()
        return re.sub(r"\s+", " ", normalised).strip()

    preferred_symbol = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff\u2212]")
    replacements: list[tuple[int, int, list[str]]] = []
    for number in sorted(inline_captions, key=int):
        inline_items, listed_items = inline_captions[number], listed_captions[number]
        if len(inline_items) != 1 or len(listed_items) != 1:
            continue
        inline_item, listed_item = inline_items[0], listed_items[0]
        listed_text, inline_text = listed_item["text"], inline_item["text"]
        if (
            set(preferred_symbol.findall(listed_text))
            - set(preferred_symbol.findall(inline_text))
            and comparable_caption(listed_text) == comparable_caption(inline_text)
        ):
            replacements.append((
                inline_item["start"], inline_item["end"],
                [inline_item["prefix"] + listed_item["first_text"], *listed_item["continuations"]],
            ))

    for start, end, replacement_lines in sorted(replacements, reverse=True):
        body_lines[start:end + 1] = replacement_lines
    return "\n".join(body_lines + lines[section_end:])




_SUBSCRIPT_TRANSLATION = str.maketrans({
    **dict(zip("₀₁₂₃₄₅₆₇₈₉", "0123456789")),
    "₊": "+", "₋": "-", "₌": "=", "₍": "(", "₎": ")",
    "ₐ": "a", "ₑ": "e", "ₕ": "h", "ᵢ": "i", "ⱼ": "j",
    "ₖ": "k", "ₗ": "l", "ₘ": "m", "ₙ": "n", "ₒ": "o",
    "ₚ": "p", "ᵣ": "r", "ₛ": "s", "ₜ": "t", "ᵤ": "u",
    "ᵥ": "v", "ₓ": "x",
})
_SUPERSCRIPT_TRANSLATION = str.maketrans({
    **dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")),
    "⁺": "+", "⁻": "-", "⁼": "=", "⁽": "(", "⁾": ")",
    "ᵃ": "a", "ᵇ": "b", "ᶜ": "c", "ᵈ": "d", "ᵉ": "e",
    "ᶠ": "f", "ᵍ": "g", "ʰ": "h", "ⁱ": "i", "ʲ": "j",
    "ᵏ": "k", "ˡ": "l", "ᵐ": "m", "ⁿ": "n", "ᵒ": "o",
    "ᵖ": "p", "ʳ": "r", "ˢ": "s", "ᵗ": "t", "ᵘ": "u",
    "ᵛ": "v", "ʷ": "w", "ˣ": "x", "ʸ": "y", "ᶻ": "z",
    "ᴬ": "A", "ᴮ": "B", "ᴰ": "D", "ᴱ": "E", "ᴳ": "G",
    "ᴴ": "H", "ᴵ": "I", "ᴶ": "J", "ᴷ": "K", "ᴸ": "L",
    "ᴹ": "M", "ᴺ": "N", "ᴼ": "O", "ᴾ": "P", "ᴿ": "R",
    "ᵀ": "T", "ᵁ": "U", "ⱽ": "V", "ᵂ": "W",
})
_SUBSCRIPT_CHARS = "".join(chr(codepoint) for codepoint in _SUBSCRIPT_TRANSLATION)
_SUPERSCRIPT_CHARS = "".join(chr(codepoint) for codepoint in _SUPERSCRIPT_TRANSLATION)
_SUBSCRIPT_RE = re.compile("([" + re.escape(_SUBSCRIPT_CHARS) + "]+)")
_SUPERSCRIPT_RE = re.compile(
    "([" + re.escape(_SUPERSCRIPT_CHARS) + "](?: *[" +
    re.escape(_SUPERSCRIPT_CHARS) + "])*)"
)
_FRONT_MATTER_AUTHOR_KEYS = {
    "author", "authors", "affiliation", "affiliations",
    "correspondence", "corresponding_author",
}


def _convert_unicode_scripts_to_pandoc(text: str) -> str:
    """Convert Unicode script runs to Pandoc's native inline sub/superscript syntax."""
    def subscript(match: re.Match[str]) -> str:
        return "~" + match.group(1).translate(_SUBSCRIPT_TRANSLATION) + "~"

    def superscript(match: re.Match[str]) -> str:
        value = match.group(1).translate(_SUPERSCRIPT_TRANSLATION)
        return "^" + value.replace(" ", r"\ ") + "^"

    return _SUPERSCRIPT_RE.sub(superscript, _SUBSCRIPT_RE.sub(subscript, text))


def _convert_unicode_scripts_in_markdown(markdown_text: str) -> str:
    """Convert script characters outside YAML front matter and protected literals."""
    lines = markdown_text.splitlines(keepends=True)
    if not lines:
        return markdown_text
    start = 0
    if lines[0].strip() == "---":
        closing = next(
            (index for index in range(1, len(lines)) if lines[index].strip() in {"---", "..."}),
            None,
        )
        if closing is not None:
            start = closing + 1
    for index in range(start, len(lines)):
        lines[index] = _convert_unicode_scripts_to_pandoc(lines[index])
    return "".join(lines)


def _split_yaml_flow_items(value: str) -> list[str]:
    items: list[str] = []
    start = 0
    quote: str | None = None
    depth = 0
    escaped = False
    for index, character in enumerate(value):
        if escaped:
            escaped = False
            continue
        if character == "\\" and quote == '"':
            escaped = True
            continue
        if quote is not None:
            if character == quote:
                quote = None
            continue
        if character in {"'", '"'}:
            quote = character
        elif character in "[{":
            depth += 1
        elif character in "]}":
            depth -= 1
        elif character == "," and depth == 0:
            items.append(value[start:index].strip())
            start = index + 1
    tail = value[start:].strip()
    if tail:
        items.append(tail)
    return items


def _yaml_scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        return [_yaml_scalar(item) for item in _split_yaml_flow_items(inner)] if inner else []
    if value.startswith("{") and value.endswith("}"):
        result: dict[str, Any] = {}
        for item in _split_yaml_flow_items(value[1:-1]):
            key, separator, raw = item.partition(":")
            if separator:
                result[str(_yaml_scalar(key))] = _yaml_scalar(raw)
        return result
    if value.startswith('"') and value.endswith('"'):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value[1:-1]
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    value = re.sub(r"\s+#.*$", "", value).strip()
    lowered = value.casefold()
    if lowered in {"null", "~"}:
        return None
    if lowered in {"true", "false"}:
        return lowered == "true"
    if re.fullmatch(r"[+-]?\d+", value):
        try:
            return int(value)
        except ValueError:
            pass
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+)", value):
        try:
            return float(value)
        except ValueError:
            pass
    return value


def _parse_simple_yaml(yaml_text: str) -> dict[str, Any]:
    """Parse the nested mapping/list YAML subset used by metadata, with stdlib only."""
    records: list[tuple[int, str]] = []
    for raw_line in yaml_text.splitlines():
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        content = raw_line[indent:].rstrip()
        if content in {"---", "..."}:
            continue
        records.append((indent, content))

    def parse_mapping(
        index: int, indent: int, initial: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any], int]:
        result = {} if initial is None else initial
        while index < len(records):
            current_indent, content = records[index]
            if current_indent != indent or content.startswith("-"):
                break
            key, separator, raw_value = content.partition(":")
            if not separator:
                index += 1
                continue
            key = key.strip().strip('"').strip("'")
            raw_value = raw_value.strip()
            index += 1
            if raw_value:
                result[key] = _yaml_scalar(raw_value)
            elif index < len(records) and records[index][0] > indent:
                result[key], index = parse_block(index, records[index][0])
            else:
                result[key] = None
        return result, index

    def parse_sequence(index: int, indent: int) -> tuple[list[Any], int]:
        result: list[Any] = []
        while index < len(records):
            current_indent, content = records[index]
            if current_indent != indent or not content.startswith("-"):
                break
            raw_item = content[1:].strip()
            index += 1
            if not raw_item:
                if index < len(records) and records[index][0] > indent:
                    item, index = parse_block(index, records[index][0])
                    result.append(item)
                else:
                    result.append(None)
                continue
            key, separator, raw_value = raw_item.partition(":")
            if not separator:
                result.append(_yaml_scalar(raw_item))
                continue
            item: dict[str, Any] = {}
            key = key.strip().strip('"').strip("'")
            raw_value = raw_value.strip()
            if raw_value:
                item[key] = _yaml_scalar(raw_value)
            elif index < len(records) and records[index][0] > indent:
                item[key], index = parse_block(index, records[index][0])
            else:
                item[key] = None
            while index < len(records) and records[index][0] > indent:
                child_indent = records[index][0]
                if records[index][1].startswith("-"):
                    break
                item, index = parse_mapping(index, child_indent, item)
            result.append(item)
        return result, index

    def parse_block(index: int, indent: int) -> tuple[Any, int]:
        if records[index][1].startswith("-"):
            return parse_sequence(index, indent)
        return parse_mapping(index, indent)

    parsed, _ = parse_mapping(0, 0)
    return parsed


def _extract_front_matter_metadata(
    markdown_text: str,
) -> tuple[str, dict[str, Any]]:
    """Parse author-related front matter and remove those keys before Pandoc reads it."""
    lines = markdown_text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return markdown_text, {}
    closing = next(
        (index for index in range(1, len(lines)) if lines[index].strip() in {"---", "..."}),
        None,
    )
    if closing is None:
        return markdown_text, {}
    metadata = _parse_simple_yaml("".join(lines[1:closing]))
    retained = [lines[0]]
    skipping = False
    for line in lines[1:closing]:
        if not line.strip():
            if not skipping:
                retained.append(line)
            continue
        indent = len(line) - len(line.lstrip(" "))
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:", line.strip())
        if indent == 0 and match:
            skipping = match.group(1).casefold() in _FRONT_MATTER_AUTHOR_KEYS
        if not skipping:
            retained.append(line)
    retained.append(lines[closing])
    retained.extend(lines[closing + 1:])
    return "".join(retained), metadata


def _load_metadata_file(metadata_path: str | Path | None) -> dict[str, Any]:
    if metadata_path is None:
        return {}
    path = Path(metadata_path)
    if not path.is_file():
        raise FileNotFoundError(f"Author metadata file does not exist: {path}")
    content = path.read_text(encoding="utf-8-sig")
    data = json.loads(content) if path.suffix.casefold() == ".json" else _parse_simple_yaml(content)
    if not isinstance(data, dict):
        raise ValueError("Metadata must be a JSON object or a simple YAML mapping")
    return data


def _metadata_value(metadata: dict[str, Any], *keys: str) -> Any:
    lowered = {str(key).casefold(): value for key, value in metadata.items()}
    for key in keys:
        value = lowered.get(key.casefold())
        if value is not None and value != "" and value != []:
            return value
    return None


def _as_records(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if any(key in value for key in (
            "name", "full_name", "display_name", "given", "given_name",
            "family", "family_name", "email", "institution",
        )):
            return [value]
        return [{"id": key, "name": item} for key, item in value.items()]
    return [value]


def _author_display_name(author: Any) -> str:
    if isinstance(author, dict):
        name = author.get("name") or author.get("full_name") or author.get("display_name")
        if not name:
            given = author.get("given") or author.get("given_name") or ""
            family = author.get("family") or author.get("family_name") or ""
            name = " ".join(part for part in (str(given).strip(), str(family).strip()) if part)
        return str(name).strip()
    return str(author).strip()


def _record_affiliation_ids(author: Any) -> list[str]:
    if not isinstance(author, dict):
        return []
    value = (
        author.get("affiliations") or author.get("affiliation_ids")
        or author.get("affiliation") or author.get("institution_ids")
    )
    values = value if isinstance(value, list) else ([value] if value is not None else [])
    result: list[str] = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("id") or item.get("number") or item.get("name")
        if item is not None and str(item).strip():
            result.append(str(item).strip())
    return result


def _metadata_authorship_block(
    metadata: dict[str, Any],
) -> tuple[list[str], list[str], str | None]:
    authors = _as_records(_metadata_value(metadata, "authors", "author"))
    affiliations_raw = _as_records(_metadata_value(metadata, "affiliations", "affiliation"))
    affiliations: list[tuple[str, str]] = []
    for index, record in enumerate(affiliations_raw, start=1):
        if isinstance(record, dict):
            identifier = str(record.get("id") or record.get("number") or record.get("index") or index)
            name = record.get("name") or record.get("institution") or record.get("department") or record.get("text")
        else:
            identifier, name = str(index), record
        if name is not None and str(name).strip():
            affiliations.append((identifier, str(name).strip()))

    known_ids = [identifier for identifier, _ in affiliations]
    author_parts: list[str] = []
    for author in authors:
        name = _author_display_name(author)
        if not name:
            continue
        identifiers = _record_affiliation_ids(author)
        if affiliations and not identifiers:
            identifiers = known_ids
        matched = [identifier for identifier in identifiers if identifier in known_ids]
        suffix = "^" + ",".join(matched) + "^" if matched else ""
        author_parts.append(name + suffix)
    author_lines = [", ".join(author_parts)] if author_parts else []
    affiliation_lines = [f"^{identifier}^ {name}" for identifier, name in affiliations]

    correspondence = _metadata_value(metadata, "correspondence", "corresponding_author")
    correspondence_text: str | None = None
    if isinstance(correspondence, dict):
        email = correspondence.get("email") or correspondence.get("e_mail")
        name = correspondence.get("name") or correspondence.get("author")
        if email:
            correspondence_text = (
                f"Correspondence: {name} ({email})" if name else f"Correspondence: {email}"
            )
    elif correspondence is not None:
        raw = str(correspondence).strip()
        if re.search(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", raw, re.IGNORECASE):
            correspondence_text = "Correspondence: " + raw
    return author_lines, affiliation_lines, correspondence_text


def _inject_authorship_block(markdown_text: str, metadata: dict[str, Any]) -> str:
    author_lines, affiliation_lines, correspondence_line = _metadata_authorship_block(metadata)
    if not author_lines and not affiliation_lines and not correspondence_line:
        return markdown_text
    author_names = [
        _author_display_name(author)
        for author in _as_records(_metadata_value(metadata, "authors", "author"))
    ]
    author_names = [name for name in author_names if name]
    lines = markdown_text.splitlines()
    frontmatter_end = None
    if lines and lines[0].strip() == "---":
        frontmatter_end = next(
            (index for index in range(1, len(lines)) if lines[index].strip() in {"---", "..."}),
            None,
        )
    body_lines = lines[frontmatter_end + 1:] if frontmatter_end is not None else lines
    top_text = "\n".join(line for line in body_lines if line.strip())[:3000].casefold()
    if author_names and all(name.casefold() in top_text for name in author_names):
        return markdown_text

    block: list[str] = []
    if author_lines:
        block.extend(['::: {custom-style="Author"}', *author_lines, ":::"])
    if affiliation_lines:
        if block:
            block.append("")
        block.extend(['::: {custom-style="Affiliation"}', *affiliation_lines, ":::"])
    if correspondence_line:
        if block:
            block.append("")
        block.extend(['::: {custom-style="Affiliation"}', correspondence_line, ":::"])
    if not block:
        return markdown_text

    if frontmatter_end is not None:
        prefix = lines[:frontmatter_end + 1]
        body = lines[frontmatter_end + 1:]
        while body and not body[0].strip():
            body.pop(0)
        output = prefix + [""] + block + ([""] if body else []) + body
    else:
        body = lines
        while body and not body[0].strip():
            body.pop(0)
        output = block + ([""] if body else []) + body
    return "\n".join(output) + ("\n" if markdown_text.endswith(("\n", "\r")) else "")


def prepare_markdown_for_pandoc(
    markdown_text: str,
    *,
    csl_json_path: str | Path | None = None,
    metadata_path: str | Path | None = None,
) -> str:
    """Apply deterministic, transparent Markdown normalisation before Pandoc.

    The source string and source Markdown file are never modified. Code and math
    regions are protected from citation rewriting.
    """
    markdown_without_author_front_matter, front_matter_metadata = _extract_front_matter_metadata(markdown_text)
    metadata = dict(front_matter_metadata)
    metadata.update(_load_metadata_file(metadata_path))
    protected_text, protected = _protect_markdown_literals(markdown_without_author_front_matter)
    prepared = _remove_duplicate_figure_captions_section(protected_text)
    prepared = _remove_duplicate_front_matter_title(prepared)
    prepared = _inject_authorship_block(prepared, metadata)
    prepared = _convert_unicode_scripts_in_markdown(prepared)
    reference_ids: list[str] = []
    if csl_json_path is not None:
        reference_ids = _load_csl_reference_ids(csl_json_path)
        prepared = _convert_mixed_numeric_citation_chains(prepared, reference_ids)
        prepared = _convert_numeric_citations(prepared, reference_ids)
    prepared = _merge_adjacent_pandoc_citations(prepared)
    if reference_ids:
        prepared = _merge_adjacent_bare_pandoc_citations(prepared, reference_ids)
    prepared = _anchor_references_and_remove_empty_tail_headings(
        prepared,
        add_missing_heading=bool(reference_ids) and _contains_pandoc_citation(prepared),
    )
    prepared = _normalise_pipe_tables(prepared)
    return _restore_markdown_literals(prepared, protected)


def build_docx(
    manuscript_path: str | Path,
    output_path: str | Path,
    *,
    csl_json_path: str | Path | None = None,
    journal: str = "nature",
    csl_path: str | Path | None = None,
    reference_doc: str | Path | None = None,
    metadata_path: str | Path | None = None,
    page_size: str = "a4",
    margin_mm: float | None = None,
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
    if metadata_path is not None and not Path(metadata_path).is_file():
        raise FileNotFoundError(f"Author metadata file does not exist: {metadata_path}")
    if page_size.casefold() not in {"a4", "letter"}:
        raise ValueError("page_size must be one of: a4, letter")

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
    command: list[str]
    prepared_markdown: Path | None = None
    temporary_reference: tempfile.TemporaryDirectory[str] | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{manuscript.stem}.",
            suffix=manuscript.suffix or ".md",
            dir=str(manuscript.parent),
            mode="w",
            encoding="utf-8",
            delete=False,
        ) as markdown_temp:
            prepared_markdown = Path(markdown_temp.name)
            markdown_temp.write(
                prepare_markdown_for_pandoc(
                    manuscript.read_text(encoding="utf-8"),
                    csl_json_path=csl_json_path,
                    metadata_path=metadata_path,
                )
            )

        automatic_reference = (
            _find_journal_reference_docx(journal_name) if reference_doc is None else None
        )
        if reference_doc is not None:
            reference = Path(reference_doc)
        elif automatic_reference is not None:
            reference = automatic_reference
        else:
            temporary_reference = tempfile.TemporaryDirectory(prefix="smaf-reference-")
            reference = build_reference_docx(
                Path(temporary_reference.name) / "reference.docx",
                page_size=page_size,
                margin_mm=margin_mm,
            )

        command = [
            pandoc,
            "--from=markdown+yaml_metadata_block+tex_math_dollars+pipe_tables+subscript+superscript",
            "--to=docx",
            f"--reference-doc={reference}",
            f"--output={output}",
            str(prepared_markdown),
        ]
        if csl_json_path is not None or csl_path is not None:
            command.append("--citeproc")
            if csl_json_path is not None:
                command.append(f"--bibliography={Path(csl_json_path)}")
            if custom_csl is not None:
                command.append(f"--csl={custom_csl}")

        completed = subprocess.run(
            command, check=True, capture_output=True, text=True
        )
    finally:
        if prepared_markdown is not None:
            prepared_markdown.unlink(missing_ok=True)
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
        "reference_doc": str(reference),
        "reference_doc_source": (
            "EXPLICIT" if reference_doc is not None
            else "JOURNAL_TEMPLATE" if automatic_reference is not None
            else "GENERATED_DEFAULT"
        ),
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
    parser.add_argument("--metadata", dest="metadata_path", help="JSON or simple YAML author/affiliation metadata")
    parser.add_argument("--page-size", choices=("a4", "letter"), default="a4", help="Built-in reference template paper size")
    parser.add_argument("--margin-mm", type=float, help="Uniform built-in reference template margin in millimetres")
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
            metadata_path=args.metadata_path,
            page_size=args.page_size,
            margin_mm=args.margin_mm,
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
