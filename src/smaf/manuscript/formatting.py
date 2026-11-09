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
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor
    from docx.text.paragraph import Paragraph

from smaf.manuscript.table_quality import audit_table_layout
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


def _document_xml_roots(document: Any):
    """Yield each XML part once, including hyperlink, header, footer and text-box stories."""
    seen: set[int] = set()
    for part in document.part.package.parts:
        root = getattr(part, "_element", None)
        if root is not None and id(root) not in seen:
            seen.add(id(root))
            yield root


def _set_explicit_run_properties(r_pr: Any, size_pt: float | None = None) -> None:
    """Remove theme-dependent typography and write explicit black/TNR properties."""
    fonts = r_pr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, fonts)
    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{key}"), FONT)
    for key in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fonts.attrib.pop(qn(f"w:{key}"), None)

    colour = r_pr.find(qn("w:color"))
    if colour is None:
        colour = OxmlElement("w:color")
        r_pr.append(colour)
    colour.attrib.clear()
    colour.set(qn("w:val"), "000000")

    for tag in ("w:highlight", "w:shd", "w:effect", "w:shadow"):
        node = r_pr.find(qn(tag))
        if node is not None:
            r_pr.remove(node)

    if size_pt is not None:
        half_points = str(round(float(size_pt) * 2))
        for tag in ("w:sz", "w:szCs"):
            node = r_pr.find(qn(tag))
            if node is None:
                node = OxmlElement(tag)
                r_pr.append(node)
            node.set(qn("w:val"), half_points)


def _style_name_by_id(document: Any) -> dict[str, str]:
    return {style.style_id: style.name for style in document.styles}


def _paragraph_style_name(paragraph_node: Any, style_names: dict[str, str]) -> str:
    p_pr = paragraph_node.find(qn("w:pPr"))
    p_style = p_pr.find(qn("w:pStyle")) if p_pr is not None else None
    style_id = p_style.get(qn("w:val")) if p_style is not None else None
    return style_names.get(style_id, "Normal")


def _expected_size_for_style(style_name: str) -> int:
    if style_name == "Title":
        return 14
    if style_name in {"Header", "Footer"}:
        return 10
    return 12


def _normalise_document_xml(document: Any) -> None:
    """Apply deterministic typography to every text run, including hyperlink runs.

    python-docx's Paragraph.runs omits runs nested inside w:hyperlink. This XML-level
    pass deliberately covers every WordprocessingML story part instead.
    """
    for style in document.styles:
        r_pr = style._element.rPr
        if r_pr is not None:
            _set_explicit_run_properties(r_pr)

    style_names = _style_name_by_id(document)
    for root in _document_xml_roots(document):
        for paragraph_node in root.iter(qn("w:p")):
            p_pr = paragraph_node.find(qn("w:pPr"))
            if p_pr is not None:
                for tag in ("w:pBdr", "w:shd"):
                    node = p_pr.find(qn(tag))
                    if node is not None:
                        p_pr.remove(node)
            style_name = _paragraph_style_name(paragraph_node, style_names)
            size = _expected_size_for_style(style_name)
            for run_node in paragraph_node.iter(qn("w:r")):
                r_pr = run_node.find(qn("w:rPr"))
                if r_pr is None:
                    r_pr = OxmlElement("w:rPr")
                    run_node.insert(0, r_pr)
                _set_explicit_run_properties(r_pr, size)


def _xml_run_format_errors(document: Any) -> list[str]:
    """Inspect actual XML runs, including hyperlinks that python-docx omits from .runs."""
    errors: list[str] = []
    style_names = _style_name_by_id(document)
    for root in _document_xml_roots(document):
        for paragraph_node in root.iter(qn("w:p")):
            style_name = _paragraph_style_name(paragraph_node, style_names)
            expected_size = _expected_size_for_style(style_name) * 2
            for run_node in paragraph_node.iter(qn("w:r")):
                r_pr = run_node.find(qn("w:rPr"))
                text_value = "".join(node.text or "" for node in run_node.iter(qn("w:t")))
                excerpt = text_value[:25] or "[field/non-text run]"
                if r_pr is None:
                    errors.append(f"run has no explicit rPr: {excerpt}")
                    continue
                fonts = r_pr.find(qn("w:rFonts"))
                if fonts is None:
                    errors.append(f"run has no explicit font family: {excerpt}")
                else:
                    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
                        if fonts.get(qn(f"w:{key}")) != FONT:
                            errors.append(f"run {key} font is not {FONT}: {excerpt}")
                    if any(fonts.get(qn(f"w:{key}")) for key in (
                        "asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"
                    )):
                        errors.append(f"run still uses a theme font: {excerpt}")
                colour = r_pr.find(qn("w:color"))
                if (
                    colour is None
                    or colour.get(qn("w:val"), "").upper() != "000000"
                    or any(colour.get(qn(f"w:{key}")) for key in ("themeColor", "themeTint", "themeShade"))
                ):
                    errors.append(f"run is not explicitly pure black: {excerpt}")
                size = r_pr.find(qn("w:sz"))
                size_cs = r_pr.find(qn("w:szCs"))
                if (
                    size is None or size.get(qn("w:val")) != str(expected_size)
                    or size_cs is None or size_cs.get(qn("w:val")) != str(expected_size)
                ):
                    errors.append(f"run size is not {expected_size / 2:g} pt: {excerpt}")
                if any(r_pr.find(qn(tag)) is not None for tag in ("w:highlight", "w:shd")):
                    errors.append(f"run has text highlight/shading: {excerpt}")
    return errors


def _xml_hyperlink_format_errors(document: Any) -> list[str]:
    """Inspect nested hyperlink runs omitted by python-docx Paragraph.runs."""
    errors: list[str] = []
    for root in _document_xml_roots(document):
        for hyperlink in root.iter(qn("w:hyperlink")):
            for run_node in hyperlink.iter(qn("w:r")):
                r_pr = run_node.find(qn("w:rPr"))
                if r_pr is None:
                    continue
                text_value = "".join(node.text or "" for node in run_node.iter(qn("w:t")))
                excerpt = text_value[:25] or "[hyperlink]"
                fonts = r_pr.find(qn("w:rFonts"))
                if fonts is not None:
                    if any(fonts.get(qn(f"w:{key}")) for key in (
                        "asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"
                    )):
                        errors.append(f"hyperlink run uses a theme font: {excerpt}")
                    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
                        value = fonts.get(qn(f"w:{key}"))
                        if value is not None and value != FONT:
                            errors.append(f"hyperlink run font is {value}, expected {FONT}: {excerpt}")
                colour = r_pr.find(qn("w:color"))
                if colour is not None:
                    if (
                        colour.get(qn("w:themeColor")) is not None
                        or colour.get(qn("w:themeTint")) is not None
                        or colour.get(qn("w:themeShade")) is not None
                        or colour.get(qn("w:val"), "").upper() != "000000"
                    ):
                        errors.append(f"hyperlink run is not explicitly black: {excerpt}")
                size = r_pr.find(qn("w:sz"))
                if size is not None and size.get(qn("w:val")) != "24":
                    errors.append(f"hyperlink run size is not 12 pt: {excerpt}")
                if any(r_pr.find(qn(tag)) is not None for tag in ("w:highlight", "w:shd")):
                    errors.append(f"hyperlink run has text highlighting/shading: {excerpt}")
    return errors


def audit_docx_typography(path: str | Path) -> dict[str, Any]:
    """Audit every Word text run and style for explicit GENERAL_BASELINE typography."""
    try:
        document = Document(path)
    except Exception as exc:
        return {"file": str(path), "status": "FAIL", "errors": [f"DOCX is not readable: {exc}"]}
    errors = _xml_run_format_errors(document)
    for style in document.styles:
        if style.type in {WD_STYLE_TYPE.PARAGRAPH, WD_STYLE_TYPE.CHARACTER}:
            font, _, colour = _style_font(style)
            if font != FONT or colour != "000000":
                errors.append(f"style {style.name} is not explicitly Times New Roman/black")
    return {
        "file": str(path),
        "status": "FAIL" if errors else "PASS",
        "errors": errors,
        "scope": "all text runs in all Word story parts, including hyperlinks",
    }


def _clear_theme_decoration(document: Any) -> None:
    # Theme decorations can live in styles, direct paragraph properties or story parts.
    for root in _document_xml_roots(document):
        for paragraph_properties in root.iter(qn("w:pPr")):
            for tag in ("w:pBdr", "w:shd", "w:contextualSpacing"):
                element = paragraph_properties.find(qn(tag))
                if element is not None:
                    paragraph_properties.remove(element)
        for run_properties in root.iter(qn("w:rPr")):
            for tag in ("w:highlight", "w:shd", "w:effect", "w:shadow"):
                element = run_properties.find(qn(tag))
                if element is not None:
                    run_properties.remove(element)


def _configure_styles(document: Any) -> None:
    for name, values in STYLES.items():
        try:
            style = document.styles[name]
        except KeyError:
            style = document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        size, bold, italic, align, before, after, first, hanging = values
        _set_font(style, size, bold, italic)
        fmt = style.paragraph_format
        fmt.line_spacing = SINGLE if name in SINGLE_SPACED_STYLES or name == "SMAF Figure Image" else DOUBLE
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
    # Neutralise Word theme colours/decorations in built-in styles too.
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
            style = document.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
        style.font.name = FONT
        style.font.color.rgb = BLACK
        style.font.underline = True
        r_pr = style._element.get_or_add_rPr()
        fonts = r_pr.rFonts
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            r_pr.insert(0, fonts)
        for key in ("ascii", "hAnsi", "eastAsia", "cs"):
            fonts.set(qn(f"w:{key}"), FONT)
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
    _normalise_document_xml(doc)
    doc.save(target)
    return target


def normalise_document_file(source: str | Path, output: str | Path) -> Path:
    """Create a new DOCX with deterministic GENERAL_BASELINE text typography."""
    source_path = Path(source).expanduser().resolve()
    target = Path(output).expanduser().resolve()
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    if source_path == target:
        raise ValueError("Normalisation must write a new DOCX; the source file is never overwritten.")
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}. Choose a new output path.")
    target.parent.mkdir(parents=True, exist_ok=True)
    document = Document(source_path)
    _configure_styles(document)
    _normalise_document_xml(document)
    document.save(target)
    checked = Document(target)
    errors = _xml_run_format_errors(checked)
    if errors:
        target.unlink(missing_ok=True)
        raise ValueError("DOCX typography normalisation failed: " + "; ".join(errors[:10]))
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


INTERNAL_MANUSCRIPT_LEAK_PATTERNS = (
    re.compile(r"\bPASS_WITH_VISUAL_REVIEW\b", re.IGNORECASE),
    re.compile(r"\bQC\s+Compliance\s+Status\b", re.IGNORECASE),
    re.compile(r"\bDeliverable\s+Assets\s+Exported\b", re.IGNORECASE),
    re.compile(r"\bSource\s+Artifact\s+IDs\b", re.IGNORECASE),
    re.compile(r"\bSource\s+Script\s*&\s*Checksum\b", re.IGNORECASE),
    re.compile(r"\bSMAF\s+(?:Scientific\s+)?Figure\s+(?:Quality\s+Control|QC|Standard)\b", re.IGNORECASE),
    re.compile(r"\b(?:Figure\s+)?Provenance\s+Certificate\b", re.IGNORECASE),
    re.compile(r"\b(?:QC|Formatting|Typography)\s+Compliance\s+Status\b", re.IGNORECASE),
    re.compile(r"\bAudit-bound\b", re.IGNORECASE),
    re.compile(r"\bART-[0-9a-f]{12,}\b", re.IGNORECASE),
    re.compile(r"\bNature\s+Portfolio\s+House\s+Style\b", re.IGNORECASE),
)

MANUSCRIPT_DOCUMENT_CLASSES = {
    "full_manuscript", "manuscript_fragment", "academic_section",
    "figure_and_caption", "table_and_caption", "supporting_information",
}


SECTION_COMPONENT_ALIASES = (
    ("results_and_discussion", re.compile(r"^(?:results?\s+and\s+discussion|results?\s*&\s*discussion)$", re.IGNORECASE)),
    ("introduction", re.compile(r"^(?:introduction|background|introduction\s+and\s+background)$", re.IGNORECASE)),
    ("materials_and_methods", re.compile(r"^(?:materials?\s+and\s+methods?|methods?|experimental\s+section|computational\s+methods?|methodology)$", re.IGNORECASE)),
    ("results", re.compile(r"^results?$", re.IGNORECASE)),
    ("discussion", re.compile(r"^discussion$", re.IGNORECASE)),
    ("conclusions", re.compile(r"^conclusions?$", re.IGNORECASE)),
    ("abstract", re.compile(r"^abstract$", re.IGNORECASE)),
    ("keywords", re.compile(r"^keywords?$", re.IGNORECASE)),
    ("references", re.compile(r"^(?:references|bibliography)$", re.IGNORECASE)),
    ("declarations", re.compile(r"^(?:declarations?|competing\s+interests?|conflict\s+of\s+interest|funding|author\s+contributions?|data\s+availability|code\s+availability|data\s+and\s+code\s+availability|ethics\s+statement|acknowledgements?|acknowledgments?|author\s+contribution\s+statement)$", re.IGNORECASE)),
    ("supporting_information", re.compile(r"^(?:supporting\s+information|supplementary\s+information|supplementary\s+materials?)$", re.IGNORECASE)),
    ("appendix", re.compile(r"^(?:appendix|appendices)$", re.IGNORECASE)),
)


def _section_component(heading: str) -> str | None:
    value = re.sub(r"^\s*\d+(?:\.[A-Za-z0-9]+)*[.)]?\s*", "", heading).strip()
    value = re.sub(r"\s*[:：].*$", "", value).strip()
    for component, pattern in SECTION_COMPONENT_ALIASES:
        if pattern.fullmatch(value):
            return component
    return None


def audit_manuscript_content(
    path: str | Path, document_class: str = "manuscript_fragment",
    requested_components: list[str] | None = None, article_type: str = "unknown",
) -> dict[str, Any]:
    """Reject internal production material and enforce declared manuscript component boundaries."""
    if document_class not in MANUSCRIPT_DOCUMENT_CLASSES:
        raise ValueError(f"Unsupported manuscript document class: {document_class}")
    if requested_components is not None and (
        not isinstance(requested_components, list)
        or any(not isinstance(item, str) or not item for item in requested_components)
    ):
        raise ValueError("requested_components must be a list of non-empty strings")
    requested_set = set(requested_components or [])
    try:
        document = Document(path)
    except Exception as exc:
        return {
            "file": str(path), "document_class": document_class,
            "status": "FAIL", "errors": [f"DOCX is not readable: {exc}"],
        }

    errors: list[str] = []
    all_text: list[str] = []
    for root in _document_xml_roots(document):
        all_text.extend(node.text or "" for node in root.iter(qn("w:t")))
    complete_text = "\n".join(all_text)
    for pattern in INTERNAL_MANUSCRIPT_LEAK_PATTERNS:
        match = pattern.search(complete_text)
        if match:
            errors.append(
                f"Internal production/audit material is not manuscript content: {match.group(0)}"
            )

    # When the Change Request names its components, reject extra semantic top-level sections.
    if requested_components:
        current_component: str | None = None
        for paragraph in document.paragraphs:
            if not paragraph.text.strip() or not paragraph.style.name.startswith("Heading "):
                continue
            level = paragraph.style.name
            component = _section_component(paragraph.text)
            if level == "Heading 1":
                current_component = component
                if component is None:
                    if "other_academic_component" in requested_set:
                        current_component = "other_academic_component"
                    else:
                        errors.append(
                            "Unclassified top-level manuscript heading; verify it belongs to a requested "
                            f"academic component: {paragraph.text[:80]}"
                        )
                elif component == "results_and_discussion":
                    if not {"results", "discussion"}.issubset(requested_set):
                        errors.append(
                            "Results and Discussion heading exceeds the requested manuscript components"
                        )
                elif component not in requested_set:
                    errors.append(
                        f"Unrequested manuscript section heading ({component}): {paragraph.text[:80]}"
                    )
            elif component is not None:
                required = (
                    {"results", "discussion"}
                    if component == "results_and_discussion" else {component}
                )
                if not required.issubset(requested_set):
                    errors.append(
                        f"Unrequested manuscript subsection heading ({component}): {paragraph.text[:80]}"
                    )
                if current_component is None:
                    errors.append(
                        "Subsection heading has no recognised requested parent section: "
                        + paragraph.text[:80]
                    )

    if document_class == "figure_and_caption":
        body_items: list[tuple[str, str]] = []
        image_count = 0
        caption_count = 0
        if document.tables:
            errors.append("figure_and_caption DOCX must not contain additional Word tables")
        for paragraph in document.paragraphs:
            has_image = bool(paragraph._p.xpath(".//w:drawing"))
            text_value = paragraph.text.strip()
            if has_image:
                image_count += 1
                body_items.append(("image", text_value))
            elif text_value:
                if re.match(r"^Figure\s+\d+\.", text_value, re.IGNORECASE):
                    caption_count += 1
                    body_items.append(("caption", text_value))
                else:
                    errors.append(
                        "figure_and_caption DOCX contains non-caption body text: "
                        + text_value[:80]
                    )
        if image_count < 1:
            errors.append("figure_and_caption DOCX must contain at least one figure image; found none")
        if caption_count != 1:
            errors.append(
                "figure_and_caption DOCX must contain exactly one editable Figure caption; "
                f"found {caption_count}"
            )
        kinds = [kind for kind, _ in body_items]
        if not kinds or kinds[-1] != "caption" or any(kind != "image" for kind in kinds[:-1]):
            errors.append(
                "figure_and_caption DOCX must place its figure image(s) immediately before one caption"
            )

    if document_class == "table_and_caption":
        body_items: list[tuple[str, str]] = []
        caption_count = 0
        table_count = 0
        for child in document._element.body:
            if child.tag == qn("w:p"):
                paragraph_text = "".join(
                    node.text or "" for node in child.iter(qn("w:t"))
                ).strip()
                if not paragraph_text:
                    continue
                if re.match(r"^Table\s+\d+\.", paragraph_text, re.IGNORECASE):
                    caption_count += 1
                    body_items.append(("caption", paragraph_text))
                elif table_count > 0 and re.match(
                    r"^(?:Notes?|Abbreviations?|[a-z]\)|[*†‡])",
                    paragraph_text, re.IGNORECASE
                ):
                    body_items.append(("footnote", paragraph_text))
                else:
                    errors.append(
                        "table_and_caption DOCX contains unrequested body text: "
                        + paragraph_text[:80]
                    )
            elif child.tag == qn("w:tbl"):
                table_count += 1
                body_items.append(("table", ""))
        if table_count < 1:
            errors.append("table_and_caption DOCX must contain at least one editable Word table")
        if caption_count != 1:
            errors.append(
                f"table_and_caption DOCX must contain exactly one editable Table caption; found {caption_count}"
            )
        kinds = [kind for kind, _ in body_items]
        if (
            "caption" not in kinds or "table" not in kinds
            or kinds.index("caption") > kinds.index("table")
        ):
            errors.append("table_and_caption DOCX must place its caption before the editable table")

    return {
        "file": str(path),
        "document_class": document_class,
        "article_type": article_type,
        "requested_components": requested_components or [],
        "status": "FAIL" if errors else "PASS",
        "errors": errors,
        "limitations": [
            "Deterministic checks enforce known internal-report exclusions and declared semantic section scope.",
            "The Figure-and-caption and Table-and-caption classes enforce a narrow document structure.",
            "This checker cannot determine whether arbitrary prose is scientifically valid or evidence-supported."
        ],
    }


def manuscript_content_qc_main() -> int:
    parser = argparse.ArgumentParser(
        description="Check that a manuscript DOCX contains academic content, not internal production reports."
    )
    parser.add_argument("document")
    parser.add_argument(
        "--document-class", choices=sorted(MANUSCRIPT_DOCUMENT_CLASSES),
        default="manuscript_fragment",
    )
    parser.add_argument("--component", action="append", default=[])
    parser.add_argument("--article-type", choices=sorted({
        "original_research", "review", "systematic_review_meta_analysis",
        "methods_protocol_resource", "short_communication", "perspective_commentary",
        "case_report", "other", "unknown",
    }), default="unknown")
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    report = audit_manuscript_content(
        args.document, args.document_class, args.component, args.article_type
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.json_path:
        Path(args.json_path).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["status"] == "PASS" else 1


def audit_document(
    path: str | Path, document_class: str = "manuscript_fragment",
    requested_components: list[str] | None = None,
) -> dict[str, Any]:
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
        expected_line_spacing = SINGLE if name in SINGLE_SPACED_STYLES or name == "SMAF Figure Image" else DOUBLE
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

    hyperlink_errors = []
    for name in ("Hyperlink", "FollowedHyperlink"):
        if name not in doc.styles:
            hyperlink_errors.append(f"missing character style: {name}")
            continue
        link_font, _, link_colour = _style_font(doc.styles[name])
        if link_font != FONT or link_colour != "000000":
            hyperlink_errors.append(f"{name}: expected Times New Roman and black")
    add("Hyperlink styles are Times New Roman and black", not hyperlink_errors,
        "; ".join(hyperlink_errors) or "Hyperlink and followed-hyperlink styles are explicitly black.")

    hyperlink_errors = _xml_hyperlink_format_errors(doc)
    add("Nested hyperlink runs are not blue, theme-coloured or incorrectly formatted",
        not hyperlink_errors,
        "; ".join(hyperlink_errors[:30]) or "Nested hyperlink runs follow the black manuscript typography.")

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
        expected_line_spacing = SINGLE if name in SINGLE_SPACED_STYLES or name == "SMAF Figure Image" else DOUBLE
        if line != expected_line_spacing:
            content_errors.append(f"line spacing {line}: {para.text[:30]} ({name})")
    add("All manuscript text is approved, black and correctly sized", not content_errors,
        "; ".join(content_errors[:30]) or "All non-empty paragraphs and runs pass.")
    add("Maximum of three heading levels, no skipped levels", not heading_depth_errors,
        "; ".join(heading_depth_errors) or "Heading hierarchy passes.")

    manuscript_content = audit_manuscript_content(
        path, document_class, requested_components
    )
    add("No internal QC, provenance certificate or execution report in manuscript DOCX",
        manuscript_content["status"] == "PASS",
        "; ".join(manuscript_content["errors"]) or "No known internal-only production text detected.")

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

    table_layout_report = audit_table_layout(doc)
    add(
        "Editable table dimensions, captions and pagination structure",
        table_layout_report["status"] == "PASS",
        "; ".join(table_layout_report["errors"][:30])
        or f"{table_layout_report['table_count']} editable table(s) pass structural QC.",
    )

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
            figure_layout_errors.append(f"Figure caption at paragraph {index + 2} can split across pages")
        caption_match = re.match(r"Figure\s+(\d+)\.", caption.text.strip(), re.IGNORECASE)
        if caption_match and document_class != "figure_and_caption":
            number = int(caption_match.group(1))
            pattern = _figure_citation_pattern(number)
            citations = [p for p in body_paragraphs[:index] if pattern.search(p.text)]
            if not citations:
                figure_layout_errors.append(f"Figure {number} has no preceding in-text citation")
            else:
                first_citation_index = body_paragraphs.index(citations[0])
                cursor = first_citation_index + 1
                in_first_citation_block = False
                while cursor + 1 < len(body_paragraphs):
                    candidate = body_paragraphs[cursor]
                    candidate_caption = body_paragraphs[cursor + 1]
                    if candidate._p.xpath(".//w:drawing") and candidate_caption.style.name == "SMAF Figure Caption":
                        if cursor == index:
                            in_first_citation_block = True
                            break
                        cursor += 2
                    else:
                        break
                if not in_first_citation_block:
                    figure_layout_errors.append(
                        f"Figure {number} is not in the figure block immediately after its first citation paragraph"
                    )
    add("Embedded figures are placed after first citation and kept with captions", not figure_layout_errors,
        "; ".join(figure_layout_errors[:20]) or "Figure blocks are placed after first citation and paired for pagination.")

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
    document_path: str | Path, image_path: str | Path, figure_number: int,
    caption: str, qc_report_path: str | Path, output_path: str | Path,
    *, width_inches: float | None = None,
) -> Path:
    """Insert a QC-passed figure after its first in-text citation; never overwrite source DOCX."""
    source = Path(document_path).expanduser().resolve()
    image = Path(image_path).expanduser().resolve()
    report_path = Path(qc_report_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if figure_number < 1:
        raise ValueError("Figure number must be a positive integer.")
    if not caption or not caption.strip():
        raise ValueError("Figure caption must not be empty.")
    for path in (source, image, report_path):
        if not path.is_file():
            raise FileNotFoundError(path)
    if image.suffix.lower() not in {".png", ".tif", ".tiff"}:
        raise ValueError("Use the QC-exported PNG or TIFF for an embedded manuscript figure.")
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}. Choose a new output path.")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("status") != "PASS_WITH_VISUAL_REVIEW":
        raise ValueError("Figure insertion blocked: figure QC report is not PASS_WITH_VISUAL_REVIEW.")
    font_audit = report.get("pdf_font_audit")
    audited_fonts = font_audit.get("fonts") if isinstance(font_audit, dict) else None
    if (
        not isinstance(font_audit, dict)
        or font_audit.get("status") != "PASS"
        or not isinstance(audited_fonts, list)
        or not audited_fonts
        or any(
            not isinstance(font, dict)
            or font.get("embedded") is not True
            or font.get("is_arial") is not True
            or font.get("is_truetype") is not True
            for font in audited_fonts
        )
    ):
        raise ValueError("Figure insertion blocked: embedded Arial TrueType PDF font audit is not confirmed.")
    files = report.get("files", {})
    output_hashes = report.get("output_hashes", {})
    def report_path_matches(value: str) -> bool:
        reported = Path(value).expanduser()
        if reported.is_absolute():
            candidates = [reported.resolve()]
        else:
            candidates = [
                (Path.cwd() / reported).resolve(),
                (report_path.parent / reported).resolve(),
                (report_path.parent.parent / reported).resolve(),
            ]
        return any(candidate == image for candidate in candidates)
    selected_format = next(
        (
            key for key in ("png", "tif")
            if isinstance(files.get(key), str) and report_path_matches(files[key])
        ),
        None,
    )
    if selected_format is None:
        raise ValueError("Selected image is not listed as a PNG/TIFF output in the supplied QC report.")
    declared_hash = output_hashes.get(selected_format) if isinstance(output_hashes, dict) else None
    image_digest = hashlib.sha256()
    with image.open("rb") as image_stream:
        for chunk in iter(lambda: image_stream.read(1024 * 1024), b""):
            image_digest.update(chunk)
    image_hash = image_digest.hexdigest()
    if (
        not isinstance(declared_hash, dict)
        or declared_hash.get("sha256") != image_hash
        or declared_hash.get("size_bytes") != image.stat().st_size
    ):
        raise ValueError("Figure insertion blocked: selected image bytes do not match the QC report.")

    doc = Document(source)
    paragraphs = list(doc.paragraphs)
    pattern = _figure_citation_pattern(figure_number)
    citation_index = next((i for i, para in enumerate(paragraphs) if pattern.search(para.text)), None)
    if citation_index is None:
        raise ValueError(f"No in-text citation for Figure {figure_number} found; add its citation before insertion.")

    insert_after = paragraphs[citation_index]._p
    cursor = citation_index + 1
    while cursor + 1 < len(paragraphs):
        current, following = paragraphs[cursor], paragraphs[cursor + 1]
        if current._p.xpath(".//w:drawing") and following.style.name == "SMAF Figure Caption":
            insert_after = following._p
            cursor += 2
        else:
            break

    max_width = (A4_WIDTH - 2 * MARGIN_IN * 25.4) / 25.4
    width = min(width_inches if width_inches is not None else max_width, max_width)
    if width <= 0:
        raise ValueError("Figure width must be positive.")

    image_p = OxmlElement("w:p")
    insert_after.addnext(image_p)
    image_para = Paragraph(image_p, doc._body)
    image_para.style = doc.styles["SMAF Figure Image"]
    image_para.paragraph_format.keep_with_next = True
    image_para.paragraph_format.keep_together = True
    image_para.paragraph_format.line_spacing = SINGLE
    image_para.add_run().add_picture(str(image), width=Inches(width))

    caption_p = OxmlElement("w:p")
    image_p.addnext(caption_p)
    caption_para = Paragraph(caption_p, doc._body)
    caption_para.style = doc.styles["SMAF Figure Caption"]
    caption_para.paragraph_format.keep_together = True
    caption_para.paragraph_format.keep_with_next = False
    caption_para.paragraph_format.line_spacing = SINGLE
    caption_para.add_run(f"Figure {figure_number}. ").bold = True
    caption_para.add_run(caption.strip())

    target.parent.mkdir(parents=True, exist_ok=True)
    _normalise_document_xml(doc)
    doc.save(target)
    return target


def normalise_main() -> int:
    parser = argparse.ArgumentParser(
        description="Apply deterministic GENERAL_BASELINE typography to a new DOCX copy."
    )
    parser.add_argument("document")
    parser.add_argument("--output", required=True, help="New DOCX path; the source is never overwritten.")
    args = parser.parse_args()
    try:
        print(f"Created: {normalise_document_file(args.document, args.output)}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def insert_figure_main() -> int:
    parser = argparse.ArgumentParser(description="Insert a QC-passed figure after its first in-text citation.")
    parser.add_argument("document")
    parser.add_argument("image")
    parser.add_argument("figure_number", type=int)
    parser.add_argument("caption")
    parser.add_argument("--qc-report", required=True)
    parser.add_argument("--output", required=True, help="New DOCX path; source is never overwritten.")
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
    parser.add_argument(
        "--document-class", choices=sorted(MANUSCRIPT_DOCUMENT_CLASSES),
        default="manuscript_fragment",
    )
    parser.add_argument("--component", action="append", default=[])
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    report = audit_document(
        args.document, args.document_class, args.component
    )
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.json_path:
        Path(args.json_path).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["status"] == "PASS_WITH_VISUAL_REVIEW" else 1
