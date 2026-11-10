"""Generate and audit the SMAF GENERAL_BASELINE Word manuscript template."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from functools import wraps
from threading import RLock
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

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
DEFAULT_STYLES: dict[str, tuple[Any, ...]] = {}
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
    "SMAF Figure Caption": (12, False, False, WD_ALIGN_PARAGRAPH.JUSTIFY, 6, 6, 0, 0),
    "SMAF Table Caption": (12, False, False, WD_ALIGN_PARAGRAPH.JUSTIFY, 6, 6, 0, 0),
    "SMAF References": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, -0.5, 0.5),
    "SMAF Table Text": (10, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0, 0),
    "SMAF Declarations": (12, False, False, WD_ALIGN_PARAGRAPH.LEFT, 0, 0, 0.5, 0),
}
ALLOWED = set(STYLES) | {"Header", "Footer", "Heading 1", "Heading 2", "Heading 3"}
DEFAULT_STYLES = copy.deepcopy(STYLES)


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


DEFAULT_FORMAT_PROFILE = {
    "profile_version": "1.0",
    "profile_id": "GENERAL_BASELINE",
    "source_url": None,
    "source_retrieved_at": None,
    "article_type": None,
    "columns": 1,
    "line_numbering": True,
    "page_numbering": True,
    "font_family": "Times New Roman",
    "page_size_mm": {"width": 210.0, "height": 297.0},
    "margins_inches": {"top": 1.0, "bottom": 1.0, "left": 1.0, "right": 1.0},
    "font_sizes_pt": {"body": 12, "title": 14, "caption": 12, "references": 12, "table": 10, "header_footer": 10},
    "line_spacing": {"body": 2.0, "caption": 1.0, "references": 1.0, "table": 1.0, "figure_image": 1.0, "header_footer": 1.0},
    "style_overrides": {},
}
PROFILE_ID = "GENERAL_BASELINE"
_PROFILE_LOCK = RLock()
PROFILE_COLUMNS = 1
PROFILE_PAGE_NUMBERING = True
PROFILE_LINE_NUMBERING = True
FONT_SIZES = DEFAULT_FORMAT_PROFILE["font_sizes_pt"].copy()
MARGINS_IN = DEFAULT_FORMAT_PROFILE["margins_inches"].copy()
PAGE_WIDTH_MM, PAGE_HEIGHT_MM = 210.0, 297.0
STYLE_LINE_SPACING = {}


def load_format_profile(profile_path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate a JSON format profile layered on GENERAL_BASELINE."""
    profile = copy.deepcopy(DEFAULT_FORMAT_PROFILE)
    if profile_path is None:
        return profile
    supplied = json.loads(Path(profile_path).expanduser().read_text(encoding="utf-8"))
    if not isinstance(supplied, dict):
        raise ValueError("format profile must be a JSON object")
    for key, value in supplied.items():
        if key not in profile:
            raise ValueError(f"unknown format profile key: {key}")
        if key in {"page_size_mm", "margins_inches", "font_sizes_pt", "line_spacing", "style_overrides"}:
            if not isinstance(value, dict):
                raise ValueError(f"{key} must be an object")
            profile[key].update(value)
        else:
            profile[key] = value
    if not isinstance(profile["profile_id"], str) or not profile["profile_id"].strip():
        raise ValueError("profile_id must be a non-empty string")
    if not isinstance(profile["font_family"], str) or not profile["font_family"].strip():
        raise ValueError("font_family must be a non-empty string")
    if profile["source_url"] is not None:
        if not isinstance(profile["source_url"], str):
            raise ValueError("source_url must be an HTTP(S) official-guide URL")
        parsed_source_url = urlsplit(profile["source_url"])
        if (
            parsed_source_url.scheme not in {"http", "https"}
            or not parsed_source_url.netloc
            or any(character.isspace() for character in profile["source_url"])
        ):
            raise ValueError("source_url must be an HTTP(S) official-guide URL")
    if profile["source_retrieved_at"] is not None:
        try:
            from datetime import date
            date.fromisoformat(str(profile["source_retrieved_at"]))
        except ValueError as exc:
            raise ValueError("source_retrieved_at must be a real YYYY-MM-DD date") from exc
    if profile["profile_id"] != "GENERAL_BASELINE":
        if (
            not profile["source_url"]
            or not profile["source_retrieved_at"]
            or not isinstance(profile["article_type"], str)
            or not profile["article_type"].strip()
        ):
            raise ValueError(
                "journal-specific profiles require source_url, source_retrieved_at and article_type"
            )
    if type(profile["columns"]) is not int or profile["columns"] not in {1, 2}:
        raise ValueError("columns must be 1 or 2")
    if not isinstance(profile["line_numbering"], bool) or not isinstance(profile["page_numbering"], bool):
        raise ValueError("line_numbering and page_numbering must be booleans")
    page = profile["page_size_mm"]
    if set(page) != {"width", "height"} or any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0
        for v in page.values()
    ):
        raise ValueError("page_size_mm requires positive width and height")
    margins = profile["margins_inches"]
    if set(margins) != {"top", "bottom", "left", "right"} or any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0
        for v in margins.values()
    ):
        raise ValueError("margins_inches requires non-negative top/bottom/left/right values")
    if margins["left"] + margins["right"] >= page["width"] / 25.4 or margins["top"] + margins["bottom"] >= page["height"] / 25.4:
        raise ValueError("page margins must be smaller than the selected page dimensions")
    size_keys = {"body", "title", "caption", "references", "table", "header_footer"}
    for key, value in profile["font_sizes_pt"].items():
        if (
            key not in size_keys or isinstance(value, bool)
            or not isinstance(value, (int, float)) or not 1 <= value <= 72
        ):
            raise ValueError(f"invalid font size setting: {key}")
    spacing_keys = {"body", "caption", "references", "table", "figure_image", "header_footer"}
    for key, value in profile["line_spacing"].items():
        if (
            key not in spacing_keys or isinstance(value, bool)
            or not isinstance(value, (int, float)) or not 0.8 <= value <= 4
        ):
            raise ValueError(f"invalid line spacing setting: {key}")

    allowed_override = {
        "size_pt", "bold", "italic", "alignment", "space_before_pt",
        "space_after_pt", "first_line_indent_in", "hanging_indent_in",
    }
    style_overrides = profile.get("style_overrides", {})
    if not isinstance(style_overrides, dict):
        raise ValueError("style_overrides must be an object")
    for style_name, overrides in style_overrides.items():
        if style_name not in DEFAULT_STYLES or not isinstance(overrides, dict):
            raise ValueError(f"invalid style override for {style_name}")
        if set(overrides) - allowed_override:
            raise ValueError(f"invalid style override for {style_name}")
        for key, value in overrides.items():
            if key in {"bold", "italic"}:
                valid = isinstance(value, bool)
            elif key == "alignment":
                valid = isinstance(value, str) and value in {
                    "LEFT", "CENTER", "RIGHT", "JUSTIFY"
                }
            else:
                valid = (
                    not isinstance(value, bool)
                    and isinstance(value, (int, float))
                )
                if valid and key == "size_pt":
                    valid = 1 <= value <= 72
                elif valid and key in {"space_before_pt", "space_after_pt"}:
                    valid = value >= 0
                elif valid and key == "first_line_indent_in":
                    valid = -2 <= value <= 2
                elif valid and key == "hanging_indent_in":
                    valid = 0 <= value <= 2
            if not valid:
                raise ValueError(f"invalid {key} in style override for {style_name}")
    return profile


def _serialised_profile_operation(function: Any) -> Any:
    """Serialise operations because python-docx formatting profiles use module state."""
    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        with _PROFILE_LOCK:
            return function(*args, **kwargs)
    return wrapper


def _activate_format_profile(profile_path: str | Path | None = None) -> dict[str, Any]:
    """Activate a profile for one formatter operation (CLI processes are single-task)."""
    global FONT, STYLES, A4_WIDTH, A4_HEIGHT, MARGIN_IN
    global PROFILE_ID, FONT_SIZES, MARGINS_IN, PAGE_WIDTH_MM, PAGE_HEIGHT_MM, STYLE_LINE_SPACING
    global PROFILE_COLUMNS, PROFILE_PAGE_NUMBERING, PROFILE_LINE_NUMBERING
    profile = load_format_profile(profile_path)
    FONT = profile["font_family"]
    PROFILE_ID = profile["profile_id"]
    PROFILE_COLUMNS = profile["columns"]
    PROFILE_PAGE_NUMBERING = profile["page_numbering"]
    PROFILE_LINE_NUMBERING = profile["line_numbering"]
    FONT_SIZES = profile["font_sizes_pt"]
    MARGINS_IN = profile["margins_inches"]
    PAGE_WIDTH_MM = profile["page_size_mm"]["width"]
    PAGE_HEIGHT_MM = profile["page_size_mm"]["height"]
    A4_WIDTH, A4_HEIGHT = PAGE_WIDTH_MM, PAGE_HEIGHT_MM
    MARGIN_IN = MARGINS_IN["left"]
    styles = {name: list(values) for name, values in DEFAULT_STYLES.items()}
    for name, values in styles.items():
        category = (
            "title" if name == "Title"
            else "caption" if name in {"SMAF Figure Caption", "SMAF Table Caption"}
            else "references" if name == "SMAF References"
            else "table" if name == "SMAF Table Text"
            else "body"
        )
        values[0] = FONT_SIZES[category]
    alignments = {
        "LEFT": WD_ALIGN_PARAGRAPH.LEFT,
        "CENTER": WD_ALIGN_PARAGRAPH.CENTER,
        "RIGHT": WD_ALIGN_PARAGRAPH.RIGHT,
        "JUSTIFY": WD_ALIGN_PARAGRAPH.JUSTIFY,
    }
    allowed_override = {"size_pt", "bold", "italic", "alignment", "space_before_pt", "space_after_pt", "first_line_indent_in", "hanging_indent_in"}
    indexes = {"size_pt": 0, "bold": 1, "italic": 2, "alignment": 3, "space_before_pt": 4, "space_after_pt": 5, "first_line_indent_in": 6, "hanging_indent_in": 7}
    for name, overrides in profile.get("style_overrides", {}).items():
        if name not in styles or not isinstance(overrides, dict) or set(overrides) - allowed_override:
            raise ValueError(f"invalid style override for {name}")
        for key, value in overrides.items():
            if key == "alignment":
                if value not in alignments:
                    raise ValueError(f"invalid alignment in style override: {name}")
                value = alignments[value]
            styles[name][indexes[key]] = value
    STYLES = {name: tuple(values) for name, values in styles.items()}
    STYLE_LINE_SPACING = {}
    for name in STYLES:
        category = (
            "caption" if name in {"SMAF Figure Caption", "SMAF Table Caption"}
            else "references" if name == "SMAF References"
            else "table" if name == "SMAF Table Text"
            else "figure_image" if name == "SMAF Figure Image"
            else "body"
        )
        STYLE_LINE_SPACING[name] = profile["line_spacing"][category]
    STYLE_LINE_SPACING["Header"] = profile["line_spacing"]["header_footer"]
    STYLE_LINE_SPACING["Footer"] = profile["line_spacing"]["header_footer"]
    return profile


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
        fmt.line_spacing = STYLE_LINE_SPACING.get(name, DOUBLE)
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
        _set_font(style, int(FONT_SIZES["header_footer"]), False, False)
        style.paragraph_format.line_spacing = STYLE_LINE_SPACING.get(name, DOUBLE)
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
    run.font.name, run.font.size, run.font.color.rgb = FONT, Pt(FONT_SIZES["header_footer"]), BLACK


def _field_char(kind: str) -> Any:
    element = OxmlElement("w:fldChar")
    element.set(qn("w:fldCharType"), kind)
    return element


def _instruction(value: str) -> Any:
    element = OxmlElement("w:instrText")
    element.set(qn("xml:space"), "preserve")
    element.text = f" {value} "
    return element


def _configure_section(section: Any, *, standalone_figure: bool = False) -> None:
    section.page_width, section.page_height = Mm(PAGE_WIDTH_MM), Mm(PAGE_HEIGHT_MM)
    section.top_margin = Inches(MARGINS_IN["top"])
    section.bottom_margin = Inches(MARGINS_IN["bottom"])
    section.left_margin = Inches(MARGINS_IN["left"])
    section.right_margin = Inches(MARGINS_IN["right"])
    sect_pr = section._sectPr
    numbering = sect_pr.find(qn("w:lnNumType"))
    if PROFILE_LINE_NUMBERING and not standalone_figure:
        if numbering is None:
            numbering = OxmlElement("w:lnNumType")
            sect_pr.append(numbering)
        numbering.set(qn("w:countBy"), "1")
        numbering.set(qn("w:distance"), "360")
        numbering.set(qn("w:restart"), "continuous")
        numbering.set(qn("w:fmt"), "decimal")
    elif numbering is not None:
        sect_pr.remove(numbering)
    columns = sect_pr.find(qn("w:cols"))
    if columns is None:
        columns = OxmlElement("w:cols")
        sect_pr.append(columns)
    columns.set(qn("w:num"), str(PROFILE_COLUMNS))
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.style = "Footer"
    if PROFILE_PAGE_NUMBERING and not standalone_figure:
        footer.add_run("Page ")
        _field(footer, "PAGE")
    else:
        footer.clear()


@_serialised_profile_operation
def create_template(output: str | Path, force: bool = False, profile_path: str | Path | None = None) -> Path:
    """Create an editable DOCX using the selected JSON format profile."""
    _activate_format_profile(profile_path)
    target = Path(output).expanduser().resolve()
    if target.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite {target}; use --force to replace it.")
    target.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    _configure_styles(doc)
    for section in doc.sections:
        _configure_section(section)
    doc.core_properties.title = f"SMAF {PROFILE_ID} Manuscript Template"
    doc.core_properties.subject = f"Editable {PROFILE_ID} manuscript template"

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



def _add_inline_runs(paragraph: Any, text: str) -> None:
    pattern = re.compile(r"(\*\*.+?\*\*|\*[^*]+\*|<sub>.*?</sub>|<sup>.*?</sup>)", re.I)
    pos = 0
    for match in pattern.finditer(text):
        if match.start() > pos:
            paragraph.add_run(text[pos:match.start()])
        token = match.group(0)
        run = paragraph.add_run(token[2:-2] if token.startswith("**") else token[1:-1])
        run.bold = token.startswith("**")
        run.italic = token.startswith("*") and not token.startswith("**")
        if token.lower().startswith("<sub>"):
            run.text = token[5:-6]
            run.font.subscript = True
        elif token.lower().startswith("<sup>"):
            run.text = token[5:-6]
            run.font.superscript = True
        pos = match.end()
    if pos < len(text):
        paragraph.add_run(text[pos:])


@_serialised_profile_operation
def build_manuscript_docx(
    markdown_path: str | Path,
    output_path: str | Path,
    *,
    figures_manifest: str | Path | None = None,
    profile_path: str | Path | None = None,
    overwrite: bool = False,
    figure_only: bool = False,
) -> dict[str, Any]:
    """Assemble an editable DOCX; optionally include only supplied figures and captions."""
    profile = _activate_format_profile(profile_path)
    source = Path(markdown_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if source == target:
        raise ValueError("DOCX output must not overwrite the Markdown source")
    if target.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite {target}; use overwrite=True explicitly")
    figure_entries = []
    if figures_manifest:
        manifest_path = Path(figures_manifest).expanduser().resolve()
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        figure_entries = raw.get("figures", []) if isinstance(raw, dict) else raw
        if not isinstance(figure_entries, list):
            raise ValueError("figure manifest must be an array or an object with a figures array")
    if figure_only and len(figure_entries) != 1:
        raise ValueError("figure_only mode requires exactly one figure manifest entry")
    figures: dict[str, dict[str, Any]] = {}
    numbers: set[int] = set()
    for item in figure_entries:
        figure_id, number = str(item.get("id") or "").strip(), item.get("number")
        image_value, caption = item.get("path"), str(item.get("caption") or "").strip()
        if not figure_id or figure_id in figures or not isinstance(number, int) or number < 1 or number in numbers:
            raise ValueError("figure IDs and positive figure numbers must be unique")
        if not isinstance(image_value, str) or not image_value.strip() or not caption:
            raise ValueError(f"{figure_id}: image path and author-provided caption are required")
        image = Path(image_value).expanduser()
        if not image.is_absolute():
            image = (manifest_path.parent / image).resolve()
        if not image.is_file() or image.suffix.lower() not in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
            raise FileNotFoundError(f"{figure_id}: unsupported or missing author image {image}")
        figures[figure_id] = {
            "number": number, "path": image, "caption": caption,
            "sha256": _sha256_file(image),
        }
        numbers.add(number)

    doc = Document()
    _configure_styles(doc)
    for section in doc.sections:
        _configure_section(section, standalone_figure=figure_only)
    doc.core_properties.title = f"SMAF figure deliverable - {source.stem}" if figure_only else f"SMAF manuscript - {source.stem}"
    doc.core_properties.subject = f"Standalone figure and caption ({profile['profile_id']})" if figure_only else f"Editable manuscript ({profile['profile_id']})"
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    if figure_only:
        nonempty_lines = [line.strip() for line in lines if line.strip()]
        if not nonempty_lines or any(not re.fullmatch(r"\[\[FIGURE:[A-Za-z0-9_.-]+\]\]", line) for line in nonempty_lines):
            raise ValueError("figure_only source must contain only [[FIGURE:id]] placeholders; manuscript text and template scaffolding are not allowed")
    title_seen = False
    in_references = in_abstract = in_declarations = False
    used_figures: set[str] = set()
    figure_count = table_count = 0
    i = 0

    while i < len(lines):
        line = lines[i].strip()
        if not line or line in {"---", "***", "___"}:
            i += 1
            continue
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            level, label = len(heading.group(1)), heading.group(2).strip().strip("#").strip()
            lower = label.casefold()
            if level == 1 and not title_seen and lower not in {
                "abstract", "introduction", "methods", "materials and methods",
                "results", "discussion", "conclusions", "references",
            }:
                doc.add_paragraph(label, style="Title")
                title_seen = True
                in_references = in_abstract = in_declarations = False
            else:
                doc.add_paragraph(label, style=f"Heading {level}")
                in_references = lower in {"references", "bibliography"}
                in_abstract = lower == "abstract"
                in_declarations = lower in {"declarations", "author contributions", "acknowledgements", "acknowledgments"}
            i += 1
            continue

        figure_token = re.fullmatch(r"\[\[FIGURE:([A-Za-z0-9_.-]+)\]\]", line)
        if figure_token:
            figure_id = figure_token.group(1)
            if figure_id not in figures or figure_id in used_figures:
                raise ValueError(f"missing or repeated figure manifest entry: {figure_id}")
            entry = figures[figure_id]
            number = entry["number"]
            citations = [p for p in doc.paragraphs if _figure_citation_pattern(number).search(p.text)]
            if not figure_only and not citations:
                raise ValueError(f"Figure {number} has no preceding in-text citation")
            image_p = doc.add_paragraph(style="SMAF Figure Image")
            image_p.paragraph_format.keep_with_next = True
            image_p.paragraph_format.keep_together = True
            width = (doc.sections[0].page_width - doc.sections[0].left_margin - doc.sections[0].right_margin) / 914400
            image_p.add_run().add_picture(str(entry["path"]), width=Inches(width))
            image_p._p.getparent().remove(image_p._p)
            if citations:
                citations[0]._p.addnext(image_p._p)
            else:
                doc._body._body.append(image_p._p)
            caption_p = doc.add_paragraph(style="SMAF Figure Caption")
            caption_p.paragraph_format.keep_together = True
            caption_p.add_run(f"Figure {number}. ").bold = True
            caption_p.add_run(re.sub(rf"^Figure\s+{number}\.\s*", "", entry["caption"], flags=re.I))
            image_p._p.addnext(caption_p._p)
            used_figures.add(figure_id)
            figure_count += 1
            i += 1
            continue

        if line.startswith("|") and i + 1 < len(lines) and re.match(
            r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$", lines[i + 1]
        ):
            preceding = next((p for p in reversed(doc.paragraphs) if p.text.strip()), None)
            if preceding is None or not re.match(r"^Table\s+\d+\.", preceding.text, re.I):
                raise ValueError("each Markdown table requires a preceding 'Table N.' caption")
            preceding.style = "SMAF Table Caption"
            table_no = int(re.match(r"^Table\s+(\d+)\.", preceding.text, re.I).group(1))
            cited = re.compile(rf"\b(?:Table|Tables)\s*{table_no}\b", re.I)
            if not any(cited.search(p.text) for p in doc.paragraphs if p is not preceding):
                raise ValueError(f"Table {table_no} has no preceding in-text citation")
            cells = lambda value: [x.strip() for x in value.strip().strip("|").split("|")]
            headers = cells(line)
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(cells(lines[i]))
                i += 1
            if any(len(row) != len(headers) for row in rows):
                raise ValueError(f"Table {table_no} has inconsistent column counts")
            table = doc.add_table(rows=len(rows) + 1, cols=len(headers))
            for col, value in enumerate(headers):
                table.cell(0, col).text = value
            for r_index, row in enumerate(rows, 1):
                for col, value in enumerate(row):
                    table.cell(r_index, col).text = value
            format_table(table, profile_path)
            table_count += 1
            continue

        list_match = re.match(r"^([-*+]|\d+[.)])\s+(.+)$", line)
        if list_match:
            marker, value = list_match.groups()
            style = "SMAF References" if in_references else "List Paragraph"
            p = doc.add_paragraph(style=style)
            _add_inline_runs(p, ("• " if marker in {"-", "*", "+"} else marker + " ") + value)
            i += 1
            continue
        if re.match(r"^Table\s+\d+\.", line, re.I):
            style = "SMAF Table Caption"
        elif re.match(r"^Figure\s+\d+\.", line, re.I):
            style = "SMAF Figure Caption"
        elif in_references:
            style = "SMAF References"
        elif in_abstract:
            style = "SMAF Abstract"
        elif in_declarations:
            style = "SMAF Declarations"
        else:
            style = "Normal"
        paragraph_text = line
        can_join = style not in {"SMAF Figure Caption", "SMAF Table Caption"}
        i += 1
        while can_join and i < len(lines):
            next_line = lines[i].strip()
            if (
                not next_line
                or re.match(r"^#{1,3}\s+", next_line)
                or re.fullmatch(r"\[\[FIGURE:[A-Za-z0-9_.-]+\]\]", next_line)
                or next_line.startswith("|")
                or re.match(r"^([-*+]|\d+[.)])\s+", next_line)
                or re.match(r"^\[\d+\]", next_line)
                or re.match(r"^(?:Figure|Table)\s+\d+\.", next_line, re.I)
                or next_line in {"---", "***", "___"}
            ):
                break
            paragraph_text += " " + next_line
            i += 1
        p = doc.add_paragraph(style=style)
        _add_inline_runs(p, paragraph_text)

    if not title_seen and not figure_only:
        first = next((p for p in doc.paragraphs if p.style.name.startswith("Heading ") and p.text), None)
        if first is None:
            raise ValueError("manuscript Markdown requires a '# Title' heading")
        first.style = "Title"
    if figure_only and not figure_count:
        raise ValueError("figure_only source did not insert any figures")
    if set(figures) != used_figures:
        raise ValueError(f"unused figure manifest entries: {sorted(set(figures) - used_figures)}")
    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(target)
    for figure_id, item in figures.items():
        if _sha256_file(item["path"]) != item["sha256"]:
            raise IOError(f"author-supplied figure changed during DOCX generation: {figure_id}")
    qc = audit_document(target, profile_path)
    return {
        "file": str(target), "profile_id": profile["profile_id"],
        "sha256": _sha256_file(target), "figures_inserted": figure_count,
        "tables_inserted": table_count, "qc": qc,
    }


def build_main() -> int:
    parser = argparse.ArgumentParser(description="Build an editable DOCX from Markdown and author-supplied figures.")
    parser.add_argument("markdown")
    parser.add_argument("--output", required=True)
    parser.add_argument("--figures")
    parser.add_argument("--profile")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--figure-only", action="store_true", help="Build a standalone document containing only supplied figure images and captions.")
    parser.add_argument("--qc-json")
    args = parser.parse_args()
    try:
        result = build_manuscript_docx(
            args.markdown, args.output, figures_manifest=args.figures,
            profile_path=args.profile, overwrite=args.force, figure_only=args.figure_only,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.qc_json:
            Path(args.qc_json).write_text(json.dumps(result["qc"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 0 if result["qc"]["status"] == "PASS_WITH_VISUAL_REVIEW" else 1
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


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


def _effective_paragraph_flag(paragraph: Any, name: str) -> bool | None:
    """Read a paragraph property, falling back to the applied style when inherited."""
    direct_value = getattr(paragraph.paragraph_format, name)
    if direct_value is not None:
        return direct_value
    return getattr(paragraph.style.paragraph_format, name)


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



@_serialised_profile_operation
def format_table(table: Any, profile_path: str | Path | None = None) -> Any:
    """Apply a neutral table layout without changing cell values."""
    _activate_format_profile(profile_path)
    table.style = "Table Grid"
    for row_index, row in enumerate(table.rows):
        for cell in row.cells:
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for paragraph in cell.paragraphs:
                paragraph.style = "SMAF Table Text"
                for run in paragraph.runs:
                    run.bold = run.bold or row_index == 0
                    run.font.name = FONT
                    run.font.size = Pt(FONT_SIZES["table"])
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



@_serialised_profile_operation
def audit_document(path: str | Path, profile_path: str | Path | None = None) -> dict[str, Any]:
    """Mechanically audit a DOCX against the selected profile."""
    _activate_format_profile(profile_path)
    checks: list[dict[str, str]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    try:
        doc = Document(path)
    except Exception as exc:
        return {"file": str(path), "status": "FAIL", "checks": [
            {"check": "DOCX readable", "status": "FAIL", "detail": str(exc)}
        ]}

    standalone_figure_doc = (doc.core_properties.subject or "").startswith("Standalone figure and caption")
    geometry = True
    geometry_errors: list[str] = []
    for index, sec in enumerate(doc.sections, 1):
        expected = {
            "page_width": Mm(PAGE_WIDTH_MM).emu, "page_height": Mm(PAGE_HEIGHT_MM).emu,
            "top_margin": Inches(MARGINS_IN["top"]).emu, "bottom_margin": Inches(MARGINS_IN["bottom"]).emu,
            "left_margin": Inches(MARGINS_IN["left"]).emu, "right_margin": Inches(MARGINS_IN["right"]).emu,
        }
        for key, value in expected.items():
            if abs(getattr(sec, key).emu - value) > 1000:
                geometry = False
                geometry_errors.append(f"section {index}: {key} differs from the profile")
        cols = sec._sectPr.find(qn("w:cols"))
        actual_columns = int(cols.get(qn("w:num"), "1")) if cols is not None else 1
        if actual_columns != PROFILE_COLUMNS:
            geometry = False
            geometry_errors.append(f"section {index}: expected {PROFILE_COLUMNS} columns, found {actual_columns}")
    add(f"Page geometry and column count for {PROFILE_ID}", geometry,
        "; ".join(geometry_errors) or "All sections match the baseline.")

    line_ok, line_errors = True, []
    for index, sec in enumerate(doc.sections, 1):
        node = sec._sectPr.find(qn("w:lnNumType"))
        expected_line_numbering = PROFILE_LINE_NUMBERING and not standalone_figure_doc
        if expected_line_numbering and (node is None or node.get(qn("w:restart")) != "continuous" or node.get(qn("w:countBy")) != "1"):
            line_ok = False
            line_errors.append(f"section {index}: line numbers missing or not continuous")
        if not expected_line_numbering and node is not None:
            line_ok = False
            line_errors.append(f"section {index}: line numbering is enabled but profile disables it")
    add("Line numbering matches selected profile", line_ok,
        "; ".join(line_errors) or "Continuous line numbering is enabled in every section.")
    page_number = any(
        "PAGE" in (node.text or "")
        for sec in doc.sections for para in sec.footer.paragraphs
        for node in para._p.iter(qn("w:instrText"))
    )
    expected_page_numbering = PROFILE_PAGE_NUMBERING and not standalone_figure_doc
    add("Page numbering matches selected profile", page_number == expected_page_numbering, "PAGE field presence must match the selected profile, with numbering omitted for standalone figure deliverables.")

    style_ok, style_errors = True, []
    for name, values in STYLES.items():
        if name not in doc.styles:
            style_ok = False
            style_errors.append(f"missing style: {name}")
            continue
        style = doc.styles[name]
        size, expected_bold, expected_italic, align, before, after, first, hanging = values
        font, actual_size, colour = _style_font(style)
        fmt = style.paragraph_format
        if (
            (font, actual_size, colour) != (FONT, size, "000000")
            or style.font.bold is not expected_bold
            or style.font.italic is not expected_italic
        ):
            style_ok = False
            style_errors.append(
                f"{name}: expected {FONT}/{size} pt/black, "
                f"bold={expected_bold}, italic={expected_italic}"
            )
        expected_line_spacing = STYLE_LINE_SPACING.get(name, DOUBLE)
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
            expected_size = STYLES[name][0] if name in STYLES else FONT_SIZES["header_footer"]
            if size is not None and abs(size - expected_size) > 0.01:
                content_errors.append(f"font size {size}: {run.text[:25]}")
        line = para.paragraph_format.line_spacing or para.style.paragraph_format.line_spacing
        expected_line_spacing = STYLE_LINE_SPACING.get(name, DOUBLE)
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
        if not _effective_paragraph_flag(para, "keep_with_next"):
            figure_layout_errors.append(f"image at paragraph {index + 1} is not kept with its caption")
        if not _effective_paragraph_flag(caption, "keep_together"):
            figure_layout_errors.append(f"Figure caption at paragraph {index + 2} is allowed to split across pages")
        caption_match = re.match(r"Figure\s+(\d+)\.", caption.text.strip(), re.IGNORECASE)
        if caption_match:
            n = int(caption_match.group(1))
            if not standalone_figure_doc:
                pat = _figure_citation_pattern(n)
                earlier = [p for p in body_paragraphs[:index] if pat.search(p.text)]
                if not earlier:
                    figure_layout_errors.append(f"Figure {n} has no preceding in-text citation")
                elif body_paragraphs.index(earlier[0]) != index - 1:
                    figure_layout_errors.append(f"Figure {n} is not positioned directly after its first citation paragraph")
    add("Embedded figures are placed after first citation and kept with captions", not figure_layout_errors,
        "; ".join(figure_layout_errors[:20]) or "Embedded figure blocks are structurally placed and page-paired.")

    if standalone_figure_doc:
        standalone_errors = []
        visible_body_items = [
            para for para in body_paragraphs
            if para.text.strip() or para._p.xpath(".//w:drawing")
        ]
        if len(visible_body_items) != 2:
            standalone_errors.append(
                f"expected exactly an image paragraph and a caption paragraph, found {len(visible_body_items)} visible body paragraphs"
            )
        if len(doc.inline_shapes) != 1:
            standalone_errors.append(f"expected exactly one embedded image, found {len(doc.inline_shapes)}")
        if doc.tables:
            standalone_errors.append(f"expected no tables, found {len(doc.tables)}")
        if len(visible_body_items) >= 2:
            image_para, caption_para = visible_body_items[:2]
            if not image_para._p.xpath(".//w:drawing"):
                standalone_errors.append("the first body item is not the figure image")
            if image_para.style.name != "SMAF Figure Image":
                standalone_errors.append("the image paragraph must use SMAF Figure Image")
            if caption_para.style.name != "SMAF Figure Caption" or not re.match(
                r"^Figure\s+\d+\.", caption_para.text.strip(), re.I
            ):
                standalone_errors.append("the second body item is not a numbered Figure caption")
            if caption_para.alignment != WD_ALIGN_PARAGRAPH.JUSTIFY:
                standalone_errors.append("the figure caption must be justified")
        if len(doc.sections) != 1:
            standalone_errors.append(f"expected one section, found {len(doc.sections)}")
        for section_index, section in enumerate(doc.sections, 1):
            for area_name, area in (("header", section.header), ("footer", section.footer)):
                visible_items = [p.text.strip() for p in area.paragraphs if p.text.strip()]
                if visible_items or area.tables:
                    standalone_errors.append(
                        f"section {section_index} contains unexpected {area_name} content"
                    )
        if len(doc.inline_shapes) != 1:
            standalone_errors.append(
                f"expected exactly one inline image relationship, found {len(doc.inline_shapes)}"
            )
        add("Standalone figure deliverable contains only one image and its caption",
            not standalone_errors,
            "; ".join(standalone_errors) or
            "One image paragraph + one justified caption; no extra body, header, footer or table content.")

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
                if not _effective_paragraph_flag(caption, "keep_with_next"):
                    table_errors.append(
                        f"table {table_index}: caption is not kept with the following table"
                    )
                number = int(match.group(1))
                citation = re.compile(rf"\b(?:Table|Tables)\s*{number}\b", re.IGNORECASE)
                earlier_paragraphs = [item for item in body_items[:body_index - 1] if isinstance(item, Paragraph)]
                if not any(citation.search(item.text) for item in earlier_paragraphs):
                    table_errors.append(f"table {table_index}: Table {number} has no preceding in-text citation")
    add("Tables use neutral grid, repeatable header and compact cell style", not table_errors,
        "; ".join(table_errors[:20]) or f"All tables match the {PROFILE_ID} table profile.")

    failures = sum(item["status"] == "FAIL" for item in checks)
    return {
        "file": str(path),
        "profile_id": PROFILE_ID,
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


@_serialised_profile_operation
def insert_figure_after_first_citation(
    document_path: str | Path,
    image_path: str | Path,
    figure_number: int,
    caption: str,
    output_path: str | Path,
    *,
    width_inches: float | None = None,
    profile_path: str | Path | None = None,
) -> Path:
    """Place an author-supplied image after its first in-text citation.

    This function embeds the supplied image without editing its source bytes.
    It never overwrites the input manuscript or image. Figure creation, plotting,
    panel composition and image editing are intentionally outside SMAF scope.
    """
    _activate_format_profile(profile_path)
    source = Path(document_path).expanduser().resolve()
    image = Path(image_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if not image.is_file():
        raise FileNotFoundError(image)
    if image.suffix.lower() not in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
        raise ValueError("Use an author-supplied PNG, JPEG, TIFF or BMP figure file.")
    if target == source:
        raise ValueError("Refusing to overwrite the source manuscript; choose a new output path.")
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}. Choose a new output path.")
    if figure_number < 1:
        raise ValueError("figure_number must be a positive integer.")
    if not caption or not caption.strip():
        raise ValueError("caption must not be empty.")

    original_image_hash = _sha256_file(image)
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
            "Add the citation in the scientific argument before inserting the image."
        )

    # Keep consecutive existing figure/caption blocks attached to the same citation.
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

    section = doc.sections[0]
    available_emu = section.page_width - section.left_margin - section.right_margin
    available_inches = available_emu / 914400
    requested_width = min(
        width_inches if width_inches is not None else available_inches,
        available_inches,
    )
    if requested_width <= 0:
        raise ValueError("Figure width must be positive.")

    image_p = OxmlElement("w:p")
    insert_after.addnext(image_p)
    image_para = Paragraph(image_p, doc._body)
    image_para.style = doc.styles["SMAF Figure Image"]
    image_para.paragraph_format.keep_with_next = True
    image_para.paragraph_format.keep_together = True
    image_para.paragraph_format.line_spacing = STYLE_LINE_SPACING.get("SMAF Figure Image", SINGLE)
    image_para.add_run().add_picture(str(image), width=Inches(requested_width))

    caption_p = OxmlElement("w:p")
    image_p.addnext(caption_p)
    caption_para = Paragraph(caption_p, doc._body)
    caption_para.style = doc.styles["SMAF Figure Caption"]
    caption_para.paragraph_format.keep_together = True
    caption_para.paragraph_format.keep_with_next = False
    caption_para.paragraph_format.line_spacing = STYLE_LINE_SPACING.get("SMAF Figure Caption", SINGLE)
    label = caption_para.add_run(f"Figure {figure_number}. ")
    label.bold = True
    caption_para.add_run(caption.strip())

    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(target)
    if _sha256_file(image) != original_image_hash:
        raise IOError("Author-supplied figure source bytes changed unexpectedly during insertion.")
    return target



@_serialised_profile_operation
def build_standalone_figure_docx(
    image_path: str | Path,
    figure_number: int,
    caption: str,
    output_path: str | Path,
    *,
    profile_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create a new DOCX containing exactly one author image and its caption.

    Unlike the manuscript builder, this entry point never reads or copies a
    manuscript, template, Markdown file, or figure manifest.
    """
    profile = _activate_format_profile(profile_path)
    image = Path(image_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if not image.is_file():
        raise FileNotFoundError(image)
    if image.suffix.lower() not in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
        raise ValueError("Use an author-supplied PNG, JPEG, TIFF or BMP figure file.")
    if target == image:
        raise ValueError("DOCX output must not overwrite the original figure.")
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}; choose a new output path.")
    if isinstance(figure_number, bool) or not isinstance(figure_number, int) or figure_number < 1:
        raise ValueError("figure_number must be a positive integer.")
    if not isinstance(caption, str) or not caption.strip():
        raise ValueError("caption must not be empty.")
    caption_text = caption.strip()
    supplied_label = re.match(r"^Figure\s+(\d+)\.\s*", caption_text, re.I)
    if supplied_label:
        if int(supplied_label.group(1)) != figure_number:
            raise ValueError(
                f"Caption identifies Figure {supplied_label.group(1)}, not Figure {figure_number}."
            )
        caption_text = caption_text[supplied_label.end():].strip()
    if not caption_text:
        raise ValueError("caption must contain descriptive text after its Figure label.")

    image_hash = _sha256_file(image)
    doc = Document()
    _configure_styles(doc)
    for section in doc.sections:
        _configure_section(section, standalone_figure=True)
    doc.core_properties.title = f"Figure {figure_number} with caption"
    doc.core_properties.subject = f"Standalone figure and caption ({profile['profile_id']})"

    section = doc.sections[0]
    available_width = (
        section.page_width - section.left_margin - section.right_margin
    ) / 914400
    available_height = (
        section.page_height - section.top_margin - section.bottom_margin
    ) / 914400 - 2.2
    if available_width <= 0 or available_height <= 0:
        raise ValueError("Selected page profile leaves no usable area for a figure and caption.")

    image_paragraph = doc.add_paragraph(style="SMAF Figure Image")
    image_paragraph.paragraph_format.keep_with_next = True
    image_paragraph.paragraph_format.keep_together = True
    picture = image_paragraph.add_run().add_picture(str(image), width=Inches(available_width))
    image_height = picture.height / 914400
    if image_height > available_height:
        original_width, original_height = picture.width, picture.height
        picture.height = Inches(available_height)
        picture.width = int(original_width * picture.height / original_height)

    caption_paragraph = doc.add_paragraph(style="SMAF Figure Caption")
    caption_paragraph.paragraph_format.keep_together = True
    caption_paragraph.paragraph_format.keep_with_next = False
    caption_paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    label = caption_paragraph.add_run(f"Figure {figure_number}. ")
    label.bold = True
    caption_paragraph.add_run(caption_text)

    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(target)
    if _sha256_file(image) != image_hash:
        raise IOError("Author-supplied figure source bytes changed during DOCX generation.")

    qc = audit_document(target, profile_path)
    return {
        "file": str(target),
        "figure_number": figure_number,
        "image_sha256": image_hash,
        "profile_id": profile["profile_id"],
        "qc": qc,
    }


def figure_docx_main() -> int:
    parser = argparse.ArgumentParser(
        description="Create a standalone DOCX containing only one author-supplied figure and caption."
    )
    parser.add_argument("image", help="Path to the original author-supplied figure image.")
    parser.add_argument("figure_number", type=int)
    caption_group = parser.add_mutually_exclusive_group(required=True)
    caption_group.add_argument("--caption", help="Complete caption text, with or without the Figure N. prefix.")
    caption_group.add_argument("--caption-file", help="UTF-8 text file containing only the caption.")
    parser.add_argument("--output", required=True, help="New DOCX output path.")
    parser.add_argument("--profile", help="Optional JSON manuscript format profile.")
    args = parser.parse_args()
    try:
        caption = args.caption
        if args.caption_file:
            caption = Path(args.caption_file).expanduser().read_text(encoding="utf-8-sig")
        result = build_standalone_figure_docx(
            args.image, args.figure_number, caption, args.output, profile_path=args.profile
        )
        qc = result["qc"]
        failed = [item for item in qc["checks"] if item["status"] == "FAIL"]
        if failed:
            print(f"Created {result['file']}, but QC found {len(failed)} failure(s):")
            for item in failed[:5]:
                print(f"- {item['check']}: {item['detail']}")
            return 1
        print(
            f"Created {result['file']} | Figure {result['figure_number']} | "
            "1 original image + 1 justified caption | DOCX QC passed."
        )
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

def insert_figure_main() -> int:
    parser = argparse.ArgumentParser(
        description="Insert an author-supplied figure after its first in-text citation."
    )
    parser.add_argument("document")
    parser.add_argument("image")
    parser.add_argument("figure_number", type=int)
    parser.add_argument("caption")
    parser.add_argument("--output", required=True, help="New DOCX path; source document is never overwritten.")
    parser.add_argument("--width-inches", type=float)
    parser.add_argument("--profile", help="JSON format profile used by the target manuscript.")
    args = parser.parse_args()
    try:
        result = insert_figure_after_first_citation(
            args.document, args.image, args.figure_number, args.caption,
            args.output, width_inches=args.width_inches, profile_path=args.profile,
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
    parser.add_argument("--profile", help="JSON format profile; defaults to GENERAL_BASELINE.")
    args = parser.parse_args()
    try:
        print(f"Created: {create_template(args.output, args.force, args.profile)}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def qc_main() -> int:
    parser = argparse.ArgumentParser(description="Audit a DOCX against the SMAF formatting baseline.")
    parser.add_argument("document")
    parser.add_argument("--json", dest="json_path")
    parser.add_argument("--profile", help="JSON format profile; defaults to GENERAL_BASELINE.")
    args = parser.parse_args()
    report = audit_document(args.document, args.profile)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.json_path:
        Path(args.json_path).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["status"] == "PASS_WITH_VISUAL_REVIEW" else 1
