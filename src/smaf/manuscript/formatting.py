"""Generate and audit the SMAF GENERAL_BASELINE Word manuscript template."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor
    from docx.text.paragraph import Paragraph
    from docx.table import Table as DocxTable
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        'Install manuscript tools with: python -m pip install -e ".[manuscript]"'
    ) from exc

FONT = "Times New Roman"
BLACK = RGBColor(0, 0, 0)
DOUBLE = 2.0
SINGLE = 1.0
SINGLE_SPACED_STYLES = {"SMAF Figure Caption", "SMAF Table Caption", "SMAF References"}
A4_WIDTH, A4_HEIGHT = 210.0, 297.0
MARGIN_IN = 1.0

# size, bold, italic, alignment, before, after, first-line indent, hanging indent
STYLES: dict[str, tuple[Any, ...]] = {
    "Normal": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0.5, 0),
    "Title": (14, True, False, WD_ALIGN_PARAGRAPH.CENTER, 0, 12, 0, 0),
    "Subtitle": (12, False, False, WD_ALIGN_PARAGRAPH.CENTER, 0, 6, 0, 0),
    "Heading 1": (12, True, False, WD_ALIGN_PARAGRAPH.LEFT, 18, 6, 0, 0),
    "Heading 2": (12, True, False, WD_ALIGN_PARAGRAPH.LEFT, 12, 6, 0, 0),
    "Heading 3": (12, True, True, WD_ALIGN_PARAGRAPH.LEFT, 6, 3, 0, 0),
    "List Paragraph": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0, 0),
    "SMAF Figure Image": (12, False, False, WD_ALIGN_PARAGRAPH.CENTER, 0, 0, 0, 0),
    "SMAF Author": (12, False, False, WD_ALIGN_PARAGRAPH.CENTER, 0, 0, 0, 0),
    "SMAF Affiliation": (12, False, False, WD_ALIGN_PARAGRAPH.CENTER, 0, 0, 0, 0),
    "SMAF Abstract": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0, 0),
    "SMAF Keywords": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0, 0),
    "SMAF Figure Caption": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 6, 6, 0, 0),
    "SMAF Table Caption": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 6, 6, 0, 0),
    "SMAF References": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, -0.5, 0.5),
    "SMAF Table Text": (10, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0, 0),
    "SMAF Declarations": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0.5, 0),
}
ALLOWED = set(STYLES) | {"Header", "Footer", "Heading 1", "Heading 2", "Heading 3"}


def _set_font(style: Any, size: int, bold: bool, italic: bool) -> None:
    style.font.name = FONT
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.italic = italic
    style.font.color.rgb = BLACK
    r_pr = style._element.get_or_add_rPr()
    fonts = r_pr.rFonts
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, fonts)
    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{key}"), FONT)


def _clear_theme_decoration(document: Any) -> None:
    # Word's built-in Title/Intense Quote styles may carry theme-coloured borders.
    for style in document.styles:
        p_pr = style._element.pPr
        if p_pr is not None:
            for tag in ("w:pBdr", "w:shd", "w:contextualSpacing"):
                element = p_pr.find(qn(tag))
                if element is not None:
                    p_pr.remove(element)


def _configure_styles(document: Any) -> None:
    for name, values in STYLES.items():
        try:
            style = document.styles[name]
        except KeyError:
            style = document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        size, bold, italic, align, before, after, first, hanging = values
        _set_font(style, size, bold, italic)
        fmt = style.paragraph_format
        fmt.line_spacing = SINGLE if name in SINGLE_SPACED_STYLES or name in {"SMAF Figure Image", "SMAF Table Text"} else DOUBLE
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.alignment = align
        fmt.left_indent = Inches(hanging) if hanging else Inches(0)
        fmt.right_indent = Inches(0)
        fmt.first_line_indent = Inches(first) if first else None
        fmt.keep_with_next = (
            name.startswith("Heading ")
            or name == "SMAF Table Caption"
            or name == "SMAF Figure Image"
        )
        fmt.keep_together = name in {
            "SMAF Figure Caption", "SMAF Table Caption", "SMAF Figure Image"
        }
        fmt.widow_control = True
    for name in ("Header", "Footer"):
        style = document.styles[name]
        _set_font(style, 10, False, False)
        style.paragraph_format.line_spacing = DOUBLE
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.space_after = Pt(0)
    # Neutralise Word theme colours/decorations in built-in styles as well,
    # not only the custom SMAF styles. This prevents inherited blue Title rules.
    for style in document.styles:
        if style.type in {WD_STYLE_TYPE.PARAGRAPH, WD_STYLE_TYPE.CHARACTER}:
            style.font.name = FONT
            style.font.color.rgb = BLACK
            r_pr = style._element.get_or_add_rPr()
            fonts = r_pr.rFonts
            if fonts is None:
                fonts = OxmlElement("w:rFonts")
                r_pr.insert(0, fonts)
            for key in ("ascii", "hAnsi", "eastAsia", "cs"):
                fonts.set(qn(f"w:{key}"), FONT)
    for name in ("Hyperlink", "FollowedHyperlink"):
        try:
            style = document.styles[name]
        except KeyError:
            continue
        style.font.name = FONT
        style.font.color.rgb = BLACK
        style.font.underline = True
    _clear_theme_decoration(document)


def _field(paragraph: Any, instruction: str) -> None:
    run = paragraph.add_run()
    for element in (
        _field_char("begin"),
        _instruction(instruction),
        _field_char("separate"),
    ):
        run._r.append(element)
    shown = OxmlElement("w:t")
    shown.text = "1"
    run._r.append(shown)
    run._r.append(_field_char("end"))
    run.font.name, run.font.size, run.font.color.rgb = FONT, Pt(10), BLACK


def _field_char(kind: str) -> Any:
    element = OxmlElement("w:fldChar")
    element.set(qn("w:fldCharType"), kind)
    return element


def _instruction(value: str) -> Any:
    element = OxmlElement("w:instrText")
    element.set(qn("xml:space"), "preserve")
    element.text = f" {value} "
    return element


def _configure_section(section: Any) -> None:
    section.page_width, section.page_height = Mm(A4_WIDTH), Mm(A4_HEIGHT)
    section.top_margin = section.bottom_margin = Inches(MARGIN_IN)
    section.left_margin = section.right_margin = Inches(MARGIN_IN)
    sect_pr = section._sectPr
    numbering = sect_pr.find(qn("w:lnNumType"))
    if numbering is None:
        numbering = OxmlElement("w:lnNumType")
        sect_pr.append(numbering)
    numbering.set(qn("w:countBy"), "1")
    numbering.set(qn("w:distance"), "360")
    numbering.set(qn("w:restart"), "continuous")
    numbering.set(qn("w:fmt"), "decimal")
    columns = sect_pr.find(qn("w:cols"))
    if columns is None:
        columns = OxmlElement("w:cols")
        sect_pr.append(columns)
    columns.set(qn("w:num"), "1")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.style = "Footer"
    footer.add_run("Page ")
    _field(footer, "PAGE")


def create_template(output: str | Path, force: bool = False) -> Path:
    """Create a clean, editable DOCX using the strict GENERAL_BASELINE profile."""
    target = Path(output).expanduser().resolve()
    if target.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite {target}; use --force to replace it.")
    target.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    _configure_styles(doc)
    for section in doc.sections:
        _configure_section(section)
    doc.core_properties.title = "SMAF General-Baseline Manuscript Template"
    doc.core_properties.subject = "Editable GENERAL_BASELINE manuscript template"

    doc.add_paragraph("[MANUSCRIPT TITLE]", style="Title")
    doc.add_paragraph("[Author names in author-confirmed order]", style="SMAF Author")
    doc.add_paragraph("[Author affiliations linked to confirmed author metadata]", style="SMAF Affiliation")
    doc.add_paragraph("Abstract", style="Heading 1")
    doc.add_paragraph("[Write the abstract here.]", style="SMAF Abstract")
    keywords = doc.add_paragraph(style="SMAF Keywords")
    keywords.add_run("Keywords: ").bold = True
    keywords.add_run("[4–6 keywords unless a journal specifies otherwise]")

    for heading in ("Introduction", "Materials and Methods", "Results", "Discussion", "Conclusions"):
        doc.add_paragraph(heading, style="Heading 1")
        doc.add_paragraph("[Draft this section using verified evidence.]", style="Normal")
    doc.add_paragraph("Declarations", style="Heading 1")
    doc.add_paragraph("[Include only applicable, author-confirmed statements.]", style="SMAF Declarations")
    doc.add_paragraph("References", style="Heading 1")
    doc.add_paragraph("[Insert verified references using stable citation records.]", style="SMAF References")
    # Figures and tables are inserted next to their first in-text citation,
    # never collected as a detached caption-only block at the document end.
    doc.save(target)
    return target


def _colour(font: Any) -> str | None:
    try:
        colour = font.color
        if colour.theme_color is not None:
            return f"THEME:{colour.theme_color}"
        if colour.rgb is not None:
            return str(colour.rgb).upper()
        if colour.type is not None:
            return f"TYPE:{colour.type}"
    except (AttributeError, TypeError):
        pass
    return None


def _style_font(style: Any) -> tuple[str | None, float | None, str | None]:
    size = style.font.size.pt if style.font.size is not None else None
    return style.font.name, size, _colour(style.font)


def _run_font(run: Any, paragraph: Any) -> tuple[str | None, float | None, str | None]:
    p_name, p_size, p_colour = _style_font(paragraph.style)
    char = run.style
    c_name = c_size = c_colour = None
    if char is not None and char.name != "Default Paragraph Font":
        c_name, c_size, c_colour = _style_font(char)
    name = run.font.name or c_name or p_name
    size = run.font.size.pt if run.font.size is not None else (c_size or p_size)
    colour = _colour(run.font) or c_colour or p_colour
    return name, size, colour


def _paragraphs(doc: Any):
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs
    for section in doc.sections:
        for container in (section.header, section.footer):
            yield from container.paragraphs
            for table in container.tables:
                for row in table.rows:
                    for cell in row.cells:
                        yield from cell.paragraphs



def format_table(table: Any) -> Any:
    """Apply the neutral GENERAL_BASELINE table layout without changing cell values."""
    table.style = "Table Grid"
    for row_index, row in enumerate(table.rows):
        for cell in row.cells:
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for paragraph in cell.paragraphs:
                paragraph.style = "SMAF Table Text"
                for run in paragraph.runs:
                    run.bold = run.bold or row_index == 0
                    run.font.name = FONT
                    run.font.size = Pt(10)
                    run.font.color.rgb = BLACK
                    r_pr = run._element.get_or_add_rPr()
                    fonts = r_pr.rFonts
                    if fonts is None:
                        fonts = OxmlElement("w:rFonts")
                        r_pr.insert(0, fonts)
                    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
                        fonts.set(qn(f"w:{key}"), FONT)
    for row in table.rows:
        tr_pr = row._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:cantSplit")) is None:
            tr_pr.append(OxmlElement("w:cantSplit"))
    if table.rows:
        tr_pr = table.rows[0]._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:tblHeader")) is None:
            header = OxmlElement("w:tblHeader")
            header.set(qn("w:val"), "true")
            tr_pr.append(header)
    return table



def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()



def audit_document(path: str | Path) -> dict[str, Any]:
    """Mechanically audit a DOCX; visual and scientific review remain separate."""
    checks: list[dict[str, str]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    try:
        doc = Document(path)
    except Exception as exc:
        return {"file": str(path), "status": "FAIL", "checks": [
            {"check": "DOCX readable", "status": "FAIL", "detail": str(exc)}
        ]}

    geometry = True
    geometry_errors: list[str] = []
    for index, sec in enumerate(doc.sections, 1):
        expected = {
            "page_width": Mm(A4_WIDTH).emu, "page_height": Mm(A4_HEIGHT).emu,
            "top_margin": Inches(MARGIN_IN).emu, "bottom_margin": Inches(MARGIN_IN).emu,
            "left_margin": Inches(MARGIN_IN).emu, "right_margin": Inches(MARGIN_IN).emu,
        }
        for key, value in expected.items():
            if abs(getattr(sec, key).emu - value) > 1000:
                geometry = False
                geometry_errors.append(f"section {index}: {key} differs from the profile")
        cols = sec._sectPr.find(qn("w:cols"))
        if cols is not None and cols.get(qn("w:num")) not in (None, "1"):
            geometry = False
            geometry_errors.append(f"section {index}: not one-column")
    add("A4 page, 1-inch margins, single column", geometry,
        "; ".join(geometry_errors) or "All sections match the baseline.")

    line_ok, line_errors = True, []
    for index, sec in enumerate(doc.sections, 1):
        node = sec._sectPr.find(qn("w:lnNumType"))
        if node is None or node.get(qn("w:restart")) != "continuous" or node.get(qn("w:countBy")) != "1":
            line_ok = False
            line_errors.append(f"section {index}: line numbers missing or not continuous")
    add("Continuous line numbering", line_ok,
        "; ".join(line_errors) or "Continuous line numbering is enabled in every section.")
    page_number = any(
        "PAGE" in (node.text or "")
        for sec in doc.sections for para in sec.footer.paragraphs
        for node in para._p.iter(qn("w:instrText"))
    )
    add("Automatic page numbering", page_number, "A PAGE field must appear in the footer.")

    style_ok, style_errors = True, []
    for name, values in STYLES.items():
        if name not in doc.styles:
            style_ok = False
            style_errors.append(f"missing style: {name}")
            continue
        style = doc.styles[name]
        size, _, _, align, before, after, first, hanging = values
        font, actual_size, colour = _style_font(style)
        fmt = style.paragraph_format
        if (font, actual_size, colour) != (FONT, size, "000000"):
            style_ok = False
            style_errors.append(f"{name}: expected {FONT}/{size} pt/black")
        expected_line_spacing = SINGLE if name in SINGLE_SPACED_STYLES or name in {"SMAF Figure Image", "SMAF Table Text"} else DOUBLE
        if fmt.line_spacing != expected_line_spacing or fmt.alignment != align:
            style_ok = False
            style_errors.append(f"{name}: incorrect line spacing or alignment")
        if fmt.space_before is None or abs(fmt.space_before.pt - before) > 0.01:
            style_ok = False
            style_errors.append(f"{name}: incorrect paragraph space before")
        if fmt.space_after is None or abs(fmt.space_after.pt - after) > 0.01:
            style_ok = False
            style_errors.append(f"{name}: incorrect paragraph space after")
        left = fmt.left_indent.inches if fmt.left_indent is not None else 0
        first_actual = fmt.first_line_indent.inches if fmt.first_line_indent is not None else 0
        if abs(left - hanging) > 0.01 or abs(first_actual - first) > 0.01:
            style_ok = False
            style_errors.append(f"{name}: incorrect first-line or hanging indent")
    add("Named styles: Times New Roman, sizes, black and exact spacing", style_ok,
        "; ".join(style_errors) or "All required styles match the profile.")

    decorations = []
    for style in doc.styles:
        p_pr = style._element.pPr
        if p_pr is not None and any(p_pr.find(qn(tag)) is not None for tag in ("w:pBdr", "w:shd")):
            decorations.append(f"style {style.name}")
    for para in _paragraphs(doc):
        if para._p.pPr is not None and any(
            para._p.pPr.find(qn(tag)) is not None for tag in ("w:pBdr", "w:shd")
        ):
            decorations.append(f"paragraph: {para.text[:40]}")
    add("No coloured paragraph borders or shading", not decorations,
        "; ".join(decorations[:20]) or "No paragraph borders or shading found.")

    content_errors, heading_depth_errors = [], []
    prior_level = 0
    for para in _paragraphs(doc):
        if not para.text.strip():
            continue
        name = para.style.name
        if name not in ALLOWED:
            content_errors.append(f"unapproved style {name}: {para.text[:30]}")
        if name.startswith("Heading "):
            try:
                level = int(name.split()[-1])
            except ValueError:
                level = 99
            if level > 3:
                heading_depth_errors.append(f"heading level {level}")
            if level > prior_level + 1:
                heading_depth_errors.append(f"skipped level before {name}")
            prior_level = level
        p_pr = para._p.pPr
        if p_pr is not None and any(p_pr.find(qn(tag)) is not None for tag in ("w:pBdr", "w:shd")):
            content_errors.append(f"paragraph border/shading: {para.text[:30]}")
        for run in para.runs:
            if not run.text:
                continue
            font, size, colour = _run_font(run, para)
            if font != FONT:
                content_errors.append(f"font {font}: {run.text[:25]}")
            if colour != "000000":
                content_errors.append(f"colour {colour}: {run.text[:25]}")
            if run.font.highlight_color is not None:
                content_errors.append(f"highlight: {run.text[:25]}")
            expected_size = 14 if name == "Title" else 10 if name in {"Header", "Footer", "SMAF Table Text"} else 12
            if size is not None and abs(size - expected_size) > 0.01:
                content_errors.append(f"font size {size}: {run.text[:25]}")
        line = para.paragraph_format.line_spacing or para.style.paragraph_format.line_spacing
        expected_line_spacing = SINGLE if name in SINGLE_SPACED_STYLES or name in {"SMAF Figure Image", "SMAF Table Text"} else DOUBLE
        if line != expected_line_spacing:
            content_errors.append(f"line spacing {line}: {para.text[:30]} ({name})")
    add("All manuscript text is approved, black and correctly sized", not content_errors,
        "; ".join(content_errors[:30]) or "All non-empty paragraphs and runs pass.")
    add("Maximum of three heading levels, no skipped levels", not heading_depth_errors,
        "; ".join(heading_depth_errors) or "Heading hierarchy passes.")

    spacing_errors = []
    for para in _paragraphs(doc):
        if not para.text.strip() or para.style.name not in STYLES:
            continue
        values = STYLES[para.style.name]
        direct = para.paragraph_format
        if direct.space_before is not None and abs(direct.space_before.pt - values[4]) > 0.01:
            spacing_errors.append(f"{para.style.name}: direct before spacing override")
        if direct.space_after is not None and abs(direct.space_after.pt - values[5]) > 0.01:
            spacing_errors.append(f"{para.style.name}: direct after spacing override")
        if direct.alignment is not None and direct.alignment != values[3]:
            spacing_errors.append(f"{para.style.name}: direct alignment override")
        left = direct.left_indent.inches if direct.left_indent is not None else None
        first = direct.first_line_indent.inches if direct.first_line_indent is not None else None
        if left is not None and abs(left - values[7]) > 0.01:
            spacing_errors.append(f"{para.style.name}: direct left-indent override")
        if first is not None and abs(first - values[6]) > 0.01:
            spacing_errors.append(f"{para.style.name}: direct first-line-indent override")
    add("No paragraph spacing or indentation overrides", not spacing_errors,
        "; ".join(spacing_errors[:20]) or "Named paragraph styles control spacing and indents.")

    # Every embedded figure must immediately precede its caption; the image
    # paragraph must be kept with that caption for Word pagination.
    figure_layout_errors = []
    body_paragraphs = list(doc.paragraphs)
    for index, para in enumerate(body_paragraphs):
        if not para._p.xpath(".//w:drawing"):
            continue
        if index + 1 >= len(body_paragraphs):
            figure_layout_errors.append("embedded image has no following caption")
            continue
        caption = body_paragraphs[index + 1]
        if caption.style.name != "SMAF Figure Caption" or not caption.text.strip().lower().startswith("figure "):
            figure_layout_errors.append(f"image at paragraph {index + 1} is not immediately followed by a Figure caption")
            continue
        if not para.paragraph_format.keep_with_next:
            figure_layout_errors.append(f"image at paragraph {index + 1} is not kept with its caption")
        if not caption.paragraph_format.keep_together:
            figure_layout_errors.append(f"Figure caption at paragraph {index + 2} is allowed to split across pages")
        caption_match = re.match(r"Figure\s+(\d+)\.", caption.text.strip(), re.IGNORECASE)
        if caption_match:
            n = int(caption_match.group(1))
            pat = _figure_citation_pattern(n)
            earlier = [p for p in body_paragraphs[:index] if pat.search(p.text)]
            if not earlier:
                figure_layout_errors.append(f"Figure {n} has no preceding in-text citation")
            elif body_paragraphs.index(earlier[0]) != index - 1:
                figure_layout_errors.append(f"Figure {n} is not positioned directly after its first citation paragraph")
    add("Embedded figures are placed after first citation and kept with captions", not figure_layout_errors,
        "; ".join(figure_layout_errors[:20]) or "Embedded figure blocks are structurally placed and page-paired.")

    table_errors = []
    body_items = []
    for child in doc._body._element.iterchildren():
        if child.tag == qn("w:p"):
            body_items.append(Paragraph(child, doc._body))
        elif child.tag == qn("w:tbl"):
            body_items.append(DocxTable(child, doc._body))
    for table_index, table in enumerate(doc.tables, 1):
        if table.style is None or table.style.name != "Table Grid":
            table_errors.append(f"table {table_index}: expected neutral Table Grid style")
        if not table.rows or not all(cell.text.strip() for cell in table.rows[0].cells):
            table_errors.append(f"table {table_index}: every header cell must be non-empty")
        elif table.rows[0]._tr.trPr is None or table.rows[0]._tr.trPr.find(qn("w:tblHeader")) is None:
            table_errors.append(f"table {table_index}: header row is not marked to repeat across pages")
        for row_index, row in enumerate(table.rows, 1):
            if row._tr.trPr is None or row._tr.trPr.find(qn("w:cantSplit")) is None:
                table_errors.append(f"table {table_index}, row {row_index}: row may split across pages")
            for cell in row.cells:
                if cell.vertical_alignment != WD_CELL_VERTICAL_ALIGNMENT.CENTER:
                    table_errors.append(f"table {table_index}: cell vertical alignment is not centred")
                for paragraph in cell.paragraphs:
                    if paragraph.text.strip() and paragraph.style.name != "SMAF Table Text":
                        table_errors.append(f"table {table_index}: cell text must use SMAF Table Text")
        body_index = next((i for i, item in enumerate(body_items) if isinstance(item, DocxTable) and item._tbl is table._tbl), -1)
        if body_index <= 0 or not isinstance(body_items[body_index - 1], Paragraph):
            table_errors.append(f"table {table_index}: missing immediately preceding table caption")
        else:
            caption = body_items[body_index - 1]
            match = re.match(r"Table\s+(\d+)\.", caption.text.strip(), re.IGNORECASE)
            if caption.style.name != "SMAF Table Caption" or not match:
                table_errors.append(f"table {table_index}: preceding paragraph must be a 'Table N.' caption using SMAF Table Caption")
            else:
                number = int(match.group(1))
                citation = re.compile(rf"\b(?:Table|Tables)\s*{number}\b", re.IGNORECASE)
                earlier_paragraphs = [item for item in body_items[:body_index - 1] if isinstance(item, Paragraph)]
                if not any(citation.search(item.text) for item in earlier_paragraphs):
                    table_errors.append(f"table {table_index}: Table {number} has no preceding in-text citation")
    add("Tables use neutral grid, repeatable header and compact cell style", not table_errors,
        "; ".join(table_errors[:20]) or "All tables match the GENERAL_BASELINE table profile.")

    failures = sum(item["status"] == "FAIL" for item in checks)
    return {
        "file": str(path),
        "status": "FAIL" if failures else "PASS_WITH_VISUAL_REVIEW",
        "checks": checks,
        "summary": {"passed": len(checks) - failures, "failed": failures},
        "limitations": [
            "Mechanical DOCX check only; inspect page breaks, wrapping, tables and equations visually.",
            "Line-number presence is checked structurally, not against every rendered page.",
            "A named journal's official template overrides GENERAL_BASELINE formatting.",
        ],
    }



def _figure_citation_pattern(number: int) -> re.Pattern[str]:
    return re.compile(rf"\b(?:Figure|Figures|Fig\.?)\s*{number}[a-z]?\b", re.IGNORECASE)


def insert_figure_after_first_citation(
    document_path: str | Path,
    image_path: str | Path,
    figure_number: int,
    caption: str,
    qc_report_path: str | Path,
    output_path: str | Path,
    *,
    width_inches: float | None = None,
) -> Path:
    """Insert a QC-passed figure immediately after its first in-text citation.

    The picture paragraph is kept with its following caption. The input DOCX is
    never overwritten; output_path must be a new path.
    """
    source = Path(document_path).expanduser().resolve()
    image = Path(image_path).expanduser().resolve()
    report_path = Path(qc_report_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if not image.is_file():
        raise FileNotFoundError(image)
    if image.suffix.lower() not in {".png", ".tif", ".tiff"}:
        raise ValueError("Use the QC-exported PNG or TIFF for an embedded manuscript figure.")
    if not report_path.is_file():
        raise FileNotFoundError(report_path)
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}. Choose a new output path.")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    if not isinstance(report, dict) or report.get("schema_version") != "1.0":
        raise ValueError("Figure insertion blocked: unsupported or malformed figure QC report.")
    if report.get("status") != "PASS_WITH_VISUAL_REVIEW":
        raise ValueError("Figure insertion blocked: the companion figure QC report is not PASS_WITH_VISUAL_REVIEW.")
    summary = report.get("summary")
    reported_files = report.get("files")
    metadata = report.get("metadata")
    if not isinstance(summary, dict) or summary.get("failed") != 0:
        raise ValueError("Figure insertion blocked: the companion figure QC report contains failed or malformed checks.")
    if not isinstance(reported_files, dict) or not isinstance(metadata, dict):
        raise ValueError("Figure insertion blocked: the companion figure QC report has malformed file metadata.")
    matching_export = False
    for key in ("png", "tif"):
        value = reported_files.get(key)
        record = metadata.get(key)
        if value and isinstance(value, str) and Path(value).expanduser().resolve() == image:
            if not isinstance(record, dict) or not isinstance(record.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"]):
                raise ValueError(f"Figure insertion blocked: QC report has no valid SHA-256 for its {key.upper()} export.")
            digest = _sha256_file(image)
            if digest != record["sha256"]:
                raise ValueError(f"Figure insertion blocked: selected {key.upper()} export does not match the QC report SHA-256.")
            matching_export = True
    if not matching_export:
        raise ValueError("The selected image is not listed as a PNG/TIFF output in the supplied QC report.")

    doc = Document(source)
    paragraphs = list(doc.paragraphs)
    pattern = _figure_citation_pattern(figure_number)
    citation_index = next(
        (i for i, para in enumerate(paragraphs) if pattern.search(para.text)),
        None,
    )
    if citation_index is None:
        raise ValueError(
            f"No in-text citation for Figure {figure_number} was found. "
            "Add the citation in the scientific argument before inserting the figure."
        )

    # Insert after existing figure blocks that follow this same citation paragraph.
    insert_after = paragraphs[citation_index]._p
    cursor = citation_index + 1
    while cursor + 1 < len(paragraphs):
        current = paragraphs[cursor]
        following = paragraphs[cursor + 1]
        has_drawing = bool(current._p.xpath(".//w:drawing"))
        if has_drawing and following.style.name == "SMAF Figure Caption":
            insert_after = following._p
            cursor += 2
            continue
        break

    available_width = (A4_WIDTH - 2 * MARGIN_IN * 25.4) / 25.4
    requested_width = min(width_inches if width_inches is not None else available_width, available_width)
    if requested_width <= 0:
        raise ValueError("Figure width must be positive.")

    image_p = OxmlElement("w:p")
    insert_after.addnext(image_p)
    image_para = Paragraph(image_p, doc._body)
    image_para.style = doc.styles["SMAF Figure Image"]
    image_para.paragraph_format.keep_with_next = True
    image_para.paragraph_format.keep_together = True
    image_para.paragraph_format.line_spacing = SINGLE
    image_para.add_run().add_picture(str(image), width=Inches(requested_width))

    caption_p = OxmlElement("w:p")
    image_p.addnext(caption_p)
    caption_para = Paragraph(caption_p, doc._body)
    caption_para.style = doc.styles["SMAF Figure Caption"]
    caption_para.paragraph_format.keep_together = True
    caption_para.paragraph_format.keep_with_next = False
    caption_para.paragraph_format.line_spacing = SINGLE
    label = caption_para.add_run(f"Figure {figure_number}. ")
    label.bold = True
    caption_para.add_run(caption.strip())

    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(target)
    return target


def insert_figure_main() -> int:
    parser = argparse.ArgumentParser(
        description="Insert a QC-passed figure after its first in-text citation and keep it with its caption."
    )
    parser.add_argument("document")
    parser.add_argument("image")
    parser.add_argument("figure_number", type=int)
    parser.add_argument("caption")
    parser.add_argument("--qc-report", required=True)
    parser.add_argument("--output", required=True, help="New DOCX path; source document is never overwritten.")
    parser.add_argument("--width-inches", type=float)
    args = parser.parse_args()
    try:
        result = insert_figure_after_first_citation(
            args.document, args.image, args.figure_number, args.caption,
            args.qc_report, args.output, width_inches=args.width_inches,
        )
        print(f"Created: {result}")
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def template_main() -> int:
    parser = argparse.ArgumentParser(description="Generate the SMAF GENERAL_BASELINE DOCX template.")
    parser.add_argument("output", nargs="?", default="Manuscript_General_Baseline.docx")
    parser.add_argument("--force", action="store_true", help="Allow overwriting an existing file.")
    args = parser.parse_args()
    try:
        print(f"Created: {create_template(args.output, args.force)}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def qc_main() -> int:
    parser = argparse.ArgumentParser(description="Audit a DOCX against the SMAF formatting baseline.")
    parser.add_argument("document")
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    report = audit_document(args.document)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.json_path:
        Path(args.json_path).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["status"] == "PASS_WITH_VISUAL_REVIEW" else 1
