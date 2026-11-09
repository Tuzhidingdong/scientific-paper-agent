"""Deterministic structural QC for editable manuscript tables.

The checks deliberately cover Word structure and geometry only. Actual page
splits, line wrapping and visual readability still require rendered-page review.
"""
from __future__ import annotations

from typing import Any

from docx.oxml import OxmlElement
from docx.oxml.ns import qn


_MIN_CELL_MARGIN_TWIPS = 40
_MAX_CELL_MARGIN_TWIPS = 240
_WIDTH_TOLERANCE_TWIPS = 20


def _get_or_add(parent: Any, tag: str) -> Any:
    node = parent.find(qn(tag))
    if node is None:
        node = OxmlElement(tag)
        parent.append(node)
    return node


def _set_twips(node: Any, value: int) -> None:
    node.set(qn("w:w"), str(value))
    node.set(qn("w:type"), "dxa")


def configure_editable_table(
    table: Any,
    available_width_twips: int,
    *,
    column_widths_twips: list[int] | None = None,
    cell_margin_twips: int = 100,
) -> None:
    """Apply the SMAF deterministic layout contract to an editable Word table.

    The first row is marked as the repeating header. Every row is prevented
    from splitting across pages. Widths are expressed in twentieths of a point
    (twips), and the supplied column widths must fit the printable page width.
    """
    if not isinstance(available_width_twips, int) or available_width_twips <= 0:
        raise ValueError("available_width_twips must be a positive integer")
    if (
        not isinstance(cell_margin_twips, int)
        or not _MIN_CELL_MARGIN_TWIPS <= cell_margin_twips <= _MAX_CELL_MARGIN_TWIPS
    ):
        raise ValueError(
            f"cell_margin_twips must be between {_MIN_CELL_MARGIN_TWIPS} "
            f"and {_MAX_CELL_MARGIN_TWIPS}"
        )
    column_count = len(table.columns)
    if column_count < 1 or len(table.rows) < 1:
        raise ValueError("table must contain at least one row and one column")

    if column_widths_twips is None:
        base, remainder = divmod(available_width_twips, column_count)
        column_widths_twips = [
            base + (1 if index < remainder else 0) for index in range(column_count)
        ]
    if (
        len(column_widths_twips) != column_count
        or any(not isinstance(value, int) or value <= 0 for value in column_widths_twips)
    ):
        raise ValueError("column_widths_twips must contain one positive integer per column")
    table_width_twips = sum(column_widths_twips)
    document = table.part.document
    if "SMAF Table Text" not in document.styles:
        raise ValueError("document must contain the SMAF Table Text paragraph style")
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.style = document.styles["SMAF Table Text"]
    if table_width_twips > available_width_twips:
        raise ValueError("column widths exceed the available printable table width")

    tbl = table._tbl
    tbl_pr = tbl.tblPr
    table_width = _get_or_add(tbl_pr, "w:tblW")
    _set_twips(table_width, table_width_twips)

    layout = _get_or_add(tbl_pr, "w:tblLayout")
    layout.set(qn("w:type"), "fixed")

    margins = _get_or_add(tbl_pr, "w:tblCellMar")
    for side in ("top", "start", "bottom", "end"):
        _set_twips(_get_or_add(margins, f"w:{side}"), cell_margin_twips)

    grid = tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in column_widths_twips:
        column = OxmlElement("w:gridCol")
        column.set(qn("w:w"), str(width))
        grid.append(column)

    table.autofit = False
    for row_index, row in enumerate(tbl.tr_lst):
        tr_pr = row.get_or_add_trPr()
        if row_index == 0:
            header = _get_or_add(tr_pr, "w:tblHeader")
            header.set(qn("w:val"), "true")
        no_split = _get_or_add(tr_pr, "w:cantSplit")
        no_split.set(qn("w:val"), "true")

        cursor = 0
        for cell in row.tc_lst:
            tc_pr = cell.get_or_add_tcPr()
            span_node = tc_pr.find(qn("w:gridSpan"))
            span = int(span_node.get(qn("w:val"), "1")) if span_node is not None else 1
            if span < 1 or cursor + span > column_count:
                raise ValueError("table contains an invalid horizontal cell merge")
            cell_width = sum(column_widths_twips[cursor:cursor + span])
            _set_twips(_get_or_add(tc_pr, "w:tcW"), cell_width)
            cursor += span
        if cursor != column_count:
            raise ValueError(
                f"table row {row_index + 1} spans {cursor} grid columns; expected {column_count}"
            )


def _twips(node: Any, attribute: str = "w:w") -> int | None:
    value = node.get(qn(attribute))
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _is_enabled(node: Any) -> bool:
    if node is None:
        return False
    return node.get(qn("w:val"), "true").lower() not in {"0", "false", "off", "no"}


def audit_table_layout(document: Any) -> dict[str, Any]:
    """Audit table caption association, width grid, margins and row pagination flags."""
    import re

    from docx.text.paragraph import Paragraph
    from docx.table import Table

    errors: list[str] = []
    body_blocks = list(document._element.body.iterchildren())
    table_blocks = [
        (index, block) for index, block in enumerate(body_blocks)
        if block.tag == qn("w:tbl")
    ]

    if document.sections:
        available_widths = [
            round(
                (section.page_width.emu - section.left_margin.emu - section.right_margin.emu)
                / 635
            )
            for section in document.sections
        ]
        available_width = min(available_widths)
    else:
        available_width = 0

    all_table_count = sum(1 for _ in document._element.body.iter(qn("w:tbl")))
    if all_table_count != len(table_blocks):
        errors.append("nested Word tables are not supported; use a flat editable table structure")

    table_caption_indices: set[int] = set()
    for table_number, (block_index, table_xml) in enumerate(table_blocks, 1):
        if block_index == 0 or body_blocks[block_index - 1].tag != qn("w:p"):
            errors.append(f"table {table_number}: missing immediately preceding Table caption")
        else:
            caption_index = block_index - 1
            caption = Paragraph(body_blocks[caption_index], document)
            table_caption_indices.add(caption_index)
            if caption.style.name != "SMAF Table Caption":
                errors.append(
                    f"table {table_number}: preceding paragraph must use SMAF Table Caption"
                )
            if not re.match(r"^Table\s+\d+[A-Za-z]?\.", caption.text.strip(), re.IGNORECASE):
                errors.append(f"table {table_number}: caption must begin with 'Table N.'")
            if not caption.paragraph_format.keep_with_next:
                errors.append(f"table {table_number}: caption must be kept with its table")

        tbl_pr = table_xml.find(qn("w:tblPr"))
        if tbl_pr is None:
            errors.append(f"table {table_number}: missing table properties")
            continue

        width_node = tbl_pr.find(qn("w:tblW"))
        width_type = width_node.get(qn("w:type")) if width_node is not None else None
        table_width = _twips(width_node) if width_node is not None else None
        if width_type != "dxa" or not table_width or table_width <= 0:
            errors.append(f"table {table_number}: table width must be explicit fixed twips (dxa)")
        layout = tbl_pr.find(qn("w:tblLayout"))
        if layout is None or layout.get(qn("w:type")) != "fixed":
            errors.append(f"table {table_number}: fixed table layout is required")

        grid = table_xml.find(qn("w:tblGrid"))
        columns = list(grid.findall(qn("w:gridCol"))) if grid is not None else []
        column_widths = [_twips(column) for column in columns]
        if not columns or any(value is None or value <= 0 for value in column_widths):
            errors.append(f"table {table_number}: every grid column needs a positive explicit width")
            column_widths = []
        else:
            grid_width = sum(column_widths)
            if table_width is not None and abs(grid_width - table_width) > _WIDTH_TOLERANCE_TWIPS:
                errors.append(
                    f"table {table_number}: grid width {grid_width} twips differs from "
                    f"declared table width {table_width} twips"
                )
            indent_node = tbl_pr.find(qn("w:tblInd"))
            indent = _twips(indent_node) if indent_node is not None else 0
            indent = indent or 0
            if indent < 0 or (available_width and indent + grid_width > available_width):
                errors.append(
                    f"table {table_number}: table width plus indentation exceeds printable width "
                    f"({available_width} twips)"
                )

        margins = tbl_pr.find(qn("w:tblCellMar"))
        if margins is None:
            errors.append(f"table {table_number}: explicit cell margins are required")
        else:
            for side, alternatives in (
                ("top", ("top",)), ("bottom", ("bottom",)),
                ("start", ("start", "left")), ("end", ("end", "right")),
            ):
                margin_node = next(
                    (margins.find(qn(f"w:{name}")) for name in alternatives
                     if margins.find(qn(f"w:{name}")) is not None),
                    None,
                )
                margin = _twips(margin_node) if margin_node is not None else None
                if (
                    margin is None
                    or not _MIN_CELL_MARGIN_TWIPS <= margin <= _MAX_CELL_MARGIN_TWIPS
                ):
                    errors.append(
                        f"table {table_number}: {side} cell margin must be explicitly set "
                        f"between {_MIN_CELL_MARGIN_TWIPS} and {_MAX_CELL_MARGIN_TWIPS} twips"
                    )

        table_object = Table(table_xml, document)
        for row_index, row_object in enumerate(table_object.rows, 1):
            for cell_index, cell_object in enumerate(row_object.cells, 1):
                for paragraph in cell_object.paragraphs:
                    if paragraph.style.name != "SMAF Table Text":
                        errors.append(
                            f"table {table_number}, row {row_index}, cell {cell_index}: "
                            "table paragraphs must use SMAF Table Text (no first-line indent)"
                        )

        rows = list(table_xml.findall(qn("w:tr")))
        if not rows:
            errors.append(f"table {table_number}: table must contain at least one row")
            continue
        first_tr_pr = rows[0].find(qn("w:trPr"))
        header = first_tr_pr.find(qn("w:tblHeader")) if first_tr_pr is not None else None
        if not _is_enabled(header):
            errors.append(f"table {table_number}: first row must be a repeating header")

        for row_index, row in enumerate(rows, 1):
            tr_pr = row.find(qn("w:trPr"))
            cant_split = tr_pr.find(qn("w:cantSplit")) if tr_pr is not None else None
            if not _is_enabled(cant_split):
                errors.append(f"table {table_number}, row {row_index}: row splitting must be disabled")
            cells = list(row.findall(qn("w:tc")))
            if column_widths:
                cursor = 0
                for cell in cells:
                    tc_pr = cell.find(qn("w:tcPr"))
                    span_node = tc_pr.find(qn("w:gridSpan")) if tc_pr is not None else None
                    span = int(span_node.get(qn("w:val"), "1")) if span_node is not None else 1
                    if span < 1 or cursor + span > len(column_widths):
                        errors.append(
                            f"table {table_number}, row {row_index}: invalid cell grid span"
                        )
                        break
                    cell_width_node = tc_pr.find(qn("w:tcW")) if tc_pr is not None else None
                    cell_width = _twips(cell_width_node) if cell_width_node is not None else None
                    expected_width = sum(column_widths[cursor:cursor + span])
                    if (
                        cell_width_node is None
                        or cell_width_node.get(qn("w:type")) != "dxa"
                        or cell_width is None
                        or abs(cell_width - expected_width) > _WIDTH_TOLERANCE_TWIPS
                    ):
                        errors.append(
                            f"table {table_number}, row {row_index}: cell width does not match "
                            f"its {span}-column grid span"
                        )
                    cursor += span
                if cursor != len(column_widths):
                    errors.append(
                        f"table {table_number}, row {row_index}: cells span {cursor} grid columns; "
                        f"expected {len(column_widths)}"
                    )

    for index, block in enumerate(body_blocks):
        if block.tag != qn("w:p"):
            continue
        paragraph = Paragraph(block, document)
        if paragraph.style.name == "SMAF Table Caption":
            if index not in table_caption_indices:
                errors.append(
                    f"orphaned SMAF Table Caption at body paragraph {index + 1}: "
                    "a table must follow immediately"
                )

    return {
        "status": "FAIL" if errors else "PASS",
        "table_count": len(table_blocks),
        "available_width_twips": available_width,
        "errors": errors,
        "limitations": [
            "This audit checks editable Word table structure, not rendered page splits or visual readability.",
            "Inspect rendered pages for clipping, awkward wrapping, row height and cross-page table flow.",
            "A table row taller than the printable page may still be impossible to keep intact.",
        ],
    }
