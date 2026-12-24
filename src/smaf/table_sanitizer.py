"""Publication-grade SI table sanitation using only the Python standard library."""
from __future__ import annotations

from collections import OrderedDict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from typing import Any, Mapping, Sequence


def round_numeric(value: Any, places: int = 6) -> Any:
    """Single shared numeric-rounding primitive (decimal half-up, max six places)."""
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return value
    if isinstance(places, bool) or not isinstance(places, int) or not 0 <= places <= 6:
        raise ValueError("places must be an integer between 0 and 6")
    try:
        number = Decimal(str(value))
        if not number.is_finite():
            return value
        rounded = number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return value
    return int(rounded) if isinstance(value, int) else float(rounded)


def _numeric_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        return None
    return number if number.is_finite() else None


def _is_empty_cell(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _is_count_column(column: str) -> bool:
    return bool(re.search(
        r"(?:^|[_\s-])(?:n|count|counts|number|num|total|atoms|molecules|"
        r"samples|observations|replicates)(?:$|[_\s-])",
        column, re.I,
    ))


def _is_p_value_column(column: str, label: str) -> bool:
    pattern = r"(?:^|[_\s-])p(?:[_\s-]?values?)?$"
    return bool(re.search(pattern, column.strip(), re.I)
                or re.search(pattern, label.strip(), re.I))


def _scientific_decimal(value: Decimal) -> str:
    rendered = format(value.normalize(), "E")
    return rendered.replace("E+", "E")


def _check_debug_leak(value: Any, *, column: str) -> None:
    if value is None:
        return
    text = str(value)
    if re.search(r"\braw\s+rows\s*;\s*retained\s+per\b", text, re.I):
        raise ValueError(f"Debug metadata leaked into cell {column!r}")
    if re.search(r"=\s*NaN\b", text, re.I):
        raise ValueError(f"NaN key/value debug metadata leaked into cell {column!r}")
    pairs = re.findall(
        r"(?:^|[;\s])([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*[^;\s,]+",
        text,
    )
    if len(pairs) >= 2 and ";" in text:
        raise ValueError(f"Multiple key/value debug pairs leaked into cell {column!r}")


def _display_entry(raw_name: str, entry: Any) -> tuple[str, str]:
    if isinstance(entry, str):
        label, group = entry.strip(), "other"
    elif isinstance(entry, Mapping):
        label = str(entry.get("label") or entry.get("display") or "").strip()
        group = str(entry.get("group") or "other").strip() or "other"
    else:
        raise ValueError(f"Invalid display mapping for column {raw_name!r}")
    if not label:
        raise ValueError(f"Column {raw_name!r} needs a non-empty display label")
    if label == raw_name and "_" in raw_name:
        raise ValueError(f"Programmatic underscore field {raw_name!r} needs a publication label")
    return label, group


def _precision_for(column: str, rules: Mapping[str, Any] | None) -> int:
    value = (rules or {}).get(column, 6)
    if isinstance(value, Mapping):
        value = value.get("places", value.get("decimals", 6))
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 6:
        raise ValueError(f"Invalid rounding rule for {column!r}; expected 0..6 decimal places")
    return min(value, 6) if column == "energy_ha" else value


def _truncation_length(column: str, policy: Mapping[str, Any] | None) -> int | None:
    if not policy or column not in policy:
        return None
    value = policy[column]
    if isinstance(value, Mapping):
        declared = value.get("length", value.get("max_length"))
        note = str(value.get("note") or "")
        found = re.search(r"(?:truncate|truncated|length|characters?)\D{0,12}(\d+)", note, re.I)
        if found and declared is not None and int(found.group(1)) != int(declared):
            raise ValueError(f"Truncation note for {column!r} conflicts with declared length")
    else:
        declared = value
    if isinstance(declared, bool) or not isinstance(declared, int) or declared < 1:
        raise ValueError(f"Truncation length for {column!r} must be a positive integer")
    return declared


def _column_blocks(columns: list[str], groups: Mapping[str, str], limit: int) -> list[list[str]]:
    grouped: OrderedDict[str, list[str]] = OrderedDict()
    for column in columns:
        grouped.setdefault(groups[column], []).append(column)
    blocks: list[list[str]] = []
    current: list[str] = []
    for members in grouped.values():
        for offset in range(0, len(members), limit):
            chunk = members[offset:offset + limit]
            if current and len(current) + len(chunk) > limit:
                blocks.append(current)
                current = []
            current.extend(chunk)
    if current:
        blocks.append(current)
    return blocks


def _empty_numeric_rows(
    rows: list[dict[str, Any]], columns: list[str], min_non_empty_ratio: float,
) -> tuple[list[int], float, bool]:
    if not rows or not columns:
        return [], 0.0, False
    candidate_columns = columns[2:] if len(columns) > 2 else columns[1:] if len(columns) > 1 else columns
    numeric_columns = [
        column for column in candidate_columns
        if any(_numeric_decimal(row.get(column)) is not None for row in rows)
    ]
    if not numeric_columns:
        numeric_columns = [
            column for column in columns[1:]
            if any(_numeric_decimal(row.get(column)) is not None for row in rows)
        ]
    if not numeric_columns:
        return [], 0.0, False

    empty_flags = [
        all(_is_empty_cell(row.get(column)) for column in numeric_columns)
        for row in rows
    ]
    empty_rows = [index + 1 for index, empty in enumerate(empty_flags) if empty]
    empty_ratio = len(empty_rows) / len(rows)
    non_empty_ratio = 1.0 - empty_ratio

    longest_run = current_run = 0
    for is_empty in empty_flags:
        current_run = current_run + 1 if is_empty else 0
        longest_run = max(longest_run, current_run)
    failed = non_empty_ratio < min_non_empty_ratio or longest_run > 3
    return empty_rows, empty_ratio, failed


def sanitize_table(
    rows: Sequence[Mapping[str, Any]],
    *,
    column_display_map: Mapping[str, Any],
    rounding_rules: Mapping[str, Any] | None = None,
    orientation: str = "portrait",
    max_cols_portrait: int = 8,
    max_cols_landscape: int = 11,
    truncation_policy: Mapping[str, Any] | None = None,
    title: str | None = None,
    min_non_empty_ratio: float = 0.5,
) -> dict[str, Any]:
    """Label, clean, validate and paginate rows into publication-ready SI tables."""
    if column_display_map is None or not isinstance(column_display_map, Mapping):
        raise ValueError("column_display_map is required")
    if orientation not in {"portrait", "landscape"}:
        raise ValueError("orientation must be 'portrait' or 'landscape'")
    if (
        isinstance(min_non_empty_ratio, bool)
        or not isinstance(min_non_empty_ratio, (int, float))
        or not 0 <= min_non_empty_ratio <= 1
    ):
        raise ValueError("min_non_empty_ratio must be between 0 and 1")
    base_title = "Table Sx" if title is None else str(title).strip()
    if not base_title:
        raise ValueError("Table title must be non-empty")
    normalized_title = re.sub(r"[\s_-]+", " ", base_title).strip().casefold()
    if normalized_title in {
        "standardised audit data", "standardized audit data", "table data",
    } or re.fullmatch(r"table data(?: \d+)?", normalized_title):
        raise ValueError("Generic placeholder table titles are not publication-ready")

    limit = max_cols_portrait if orientation == "portrait" else max_cols_landscape
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("column limits must be positive integers")
    material = [dict(row) for row in rows]
    columns: list[str] = []
    for row in material:
        for key in row:
            if key not in columns:
                columns.append(key)
    if not columns:
        return {
            "status": "PASS", "orientation": orientation, "split": False,
            "tables": [], "empty_data_rows": [], "empty_data_row_ratio": 0.0,
        }
    unmapped = [column for column in columns if column not in column_display_map]
    if unmapped:
        raise ValueError("Unmapped table columns: " + ", ".join(unmapped))
    labels: dict[str, str] = {}
    groups: dict[str, str] = {}
    for column in columns:
        labels[column], groups[column] = _display_entry(column, column_display_map[column])

    for row in material:
        for column, value in row.items():
            _check_debug_leak(value, column=column)

    empty_rows, empty_ratio, empty_rows_failed = _empty_numeric_rows(
        material, columns, float(min_non_empty_ratio),
    )
    cleaned: list[dict[str, Any]] = []
    notes: dict[str, str] = {}
    lengths: dict[str, int] = {}
    integer_columns: set[str] = set()
    for column in columns:
        values = [_numeric_decimal(row.get(column)) for row in material]
        finite_values = [value for value in values if value is not None]
        if finite_values and all(value == value.to_integral_value() for value in finite_values):
            integer_columns.add(column)

    p_columns = {
        column for column in columns if _is_p_value_column(column, labels[column])
    }
    for row in material:
        output: dict[str, Any] = {}
        for column in columns:
            value = row.get(column)
            numeric = _numeric_decimal(value)
            if column in p_columns and numeric is not None and numeric == 0:
                raise ValueError(
                    f"Zero p value in {column!r} is not publishable; provide a justified "
                    "upper bound or non-zero scientific-notation value"
                )
            length = _truncation_length(column, truncation_policy)
            if length is not None and value is not None:
                value = str(value)[:length]
                lengths[column] = length
                notes[column] = f"{labels[column]} truncated to {length} characters."
            elif numeric is not None and column in p_columns:
                rounded = round_numeric(value, _precision_for(column, rounding_rules))
                if _numeric_decimal(rounded) == 0 and numeric != 0:
                    value = _scientific_decimal(numeric)
                else:
                    value = rounded
            elif numeric is not None and (
                column in integer_columns or _is_count_column(column)
            ) and numeric == numeric.to_integral_value():
                value = int(numeric)
            elif value is not None and column != "hash":
                value = round_numeric(value, _precision_for(column, rounding_rules))
            output[column] = value
        cleaned.append(output)

    blocks = _column_blocks(columns, groups, limit) if len(columns) > limit else [columns]
    split = len(blocks) > 1
    tables = []
    for index, block in enumerate(blocks):
        suffix = chr(ord("a") + index) if split else ""
        table_title = f"{base_title} ({suffix})" if split else base_title
        if title is None and split:
            table_title = f"Table Sx{suffix}"
        tables.append({
            "title": table_title,
            "columns": block,
            "column_labels": {key: labels[key] for key in block},
            "rows": [{key: row.get(key) for key in block} for row in cleaned],
            "footnotes": [notes[key] for key in block if key in notes],
            "orientation": orientation,
        })
    for column, length in lengths.items():
        for table in tables:
            for row in table["rows"]:
                if column in row and row[column] is not None and len(str(row[column])) > length:
                    raise ValueError(f"Truncation output for {column!r} exceeds declared length")
        if not re.search(rf"\b{length}\s+characters\b", notes[column]):
            raise ValueError(f"Truncation footnote for {column!r} conflicts with output length")
    return {
        "status": "FAIL" if empty_rows_failed else "PASS",
        "orientation": orientation, "split": split,
        "column_count": len(columns), "max_columns": limit, "tables": tables,
        "empty_data_rows": empty_rows, "empty_data_row_ratio": empty_ratio,
    }
