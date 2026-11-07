"""Generate and audit the SMAF GENERAL_BASELINE Word manuscript template."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

try:
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        'Install manuscript tools with: python -m pip install -e ".[manuscript]"'
    ) from exc

FONT = "Times New Roman"
BLACK = RGBColor(0, 0, 0)
DOUBLE = 2.0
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
    "SMAF Author": (12, False, False, WD_ALIGN_PARAGRAPH.CENTER, 0, 0, 0, 0),
    "SMAF Affiliation": (12, False, False, WD_ALIGN_PARAGRAPH.CENTER, 0, 0, 0, 0),
    "SMAF Abstract": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0, 0),
    "SMAF Keywords": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0, 0),
    "SMAF Figure Caption": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 6, 6, 0, 0),
    "SMAF Table Caption": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 6, 6, 0, 0),
    "SMAF References": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, -0.5, 0.5),
    "SMAF Table Text": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0, 0),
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
        fmt.line_spacing = DOUBLE
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.alignment = align
        fmt.left_indent = Inches(hanging) if hanging else Inches(0)
        fmt.right_indent = Inches(0)
        fmt.first_line_indent = Inches(first) if first else None
        fmt.keep_with_next = name.startswith("Heading ") or name in {
            "SMAF Figure Caption", "SMAF Table Caption"
        }
        fmt.widow_control = True
    for name in ("Header", "Footer"):
        style = document.styles[name]
        _set_font(style, 10, False, False)
        style.paragraph_format.line_spacing = DOUBLE
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.space_after = Pt(0)
    _clear_theme_decoration(document)
    for name in ("Hyperlink", "FollowedHyperlink"):
        try:
            style = document.styles[name]
        except KeyError:
            continue
        style.font.name = FONT
        style.font.color.rgb = BLACK
        style.font.underline = True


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
    doc.add_paragraph("Figure captions (place near first citation or where the journal requires)", style="Heading 1")
    doc.add_paragraph("Figure 1. [Self-contained caption.]", style="SMAF Figure Caption")
    doc.add_paragraph("Table captions (place above editable tables)", style="Heading 1")
    doc.add_paragraph("Table 1. [Self-contained caption.]", style="SMAF Table Caption")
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
        if fmt.line_spacing != DOUBLE or fmt.alignment != align:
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
            expected_size = 14 if name == "Title" else 10 if name in {"Header", "Footer"} else 12
            if size is not None and abs(size - expected_size) > 0.01:
                content_errors.append(f"font size {size}: {run.text[:25]}")
        line = para.paragraph_format.line_spacing or para.style.paragraph_format.line_spacing
        if line != DOUBLE:
            content_errors.append(f"line spacing {line}: {para.text[:30]}")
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
