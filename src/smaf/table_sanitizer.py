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


def sanitize_table(
    rows: Sequence[Mapping[str, Any]],
    *,
    column_display_map: Mapping[str, Any],
    rounding_rules: Mapping[str, Any] | None = None,
    orientation: str = "portrait",
    max_cols_portrait: int = 8,
    max_cols_landscape: int = 11,
    truncation_policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Label, round and paginate rows into publication-ready SI table records."""
    if column_display_map is None or not isinstance(column_display_map, Mapping):
        raise ValueError("column_display_map is required")
    if orientation not in {"portrait", "landscape"}:
        raise ValueError("orientation must be 'portrait' or 'landscape'")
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
        return {"status": "PASS", "orientation": orientation, "split": False, "tables": []}
    unmapped = [column for column in columns if column not in column_display_map]
    if unmapped:
        raise ValueError("Unmapped table columns: " + ", ".join(unmapped))
    labels: dict[str, str] = {}
    groups: dict[str, str] = {}
    for column in columns:
        labels[column], groups[column] = _display_entry(column, column_display_map[column])

    cleaned: list[dict[str, Any]] = []
    notes: dict[str, str] = {}
    lengths: dict[str, int] = {}
    for row in material:
        output: dict[str, Any] = {}
        for column in columns:
            value = row.get(column)
            length = _truncation_length(column, truncation_policy)
            if length is not None and value is not None:
                value = str(value)[:length]
                lengths[column] = length
                notes[column] = f"{labels[column]} truncated to {length} characters."
            elif value is not None and column != "hash":
                value = round_numeric(value, _precision_for(column, rounding_rules))
            output[column] = value
        cleaned.append(output)

    blocks = _column_blocks(columns, groups, limit) if len(columns) > limit else [columns]
    split = len(blocks) > 1
    tables = []
    for index, block in enumerate(blocks):
        suffix = chr(ord("a") + index) if split else ""
        tables.append({
            "title": f"Table Sx{suffix}" if split else "Table Sx",
            "columns": block,
            "column_labels": {key: labels[key] for key in block},
            "rows": [{key: row.get(key) for key in block} for row in cleaned],
            "footnotes": [notes[key] for key in block if key in notes],
            "orientation": orientation,
        })
    for column, length in lengths.items():
        for table in tables:
            for row in table["rows"]:
                if column in row and row[column] is not None and len(str(row[column])) != min(length, len(str(next((r.get(column) for r in material if r.get(column) is not None), "")))):
                    raise ValueError(f"Truncation output for {column!r} does not match declared length")
        if not re.search(rf"\b{length}\s+characters\b", notes[column]):
            raise ValueError(f"Truncation footnote for {column!r} conflicts with output length")
    return {
        "status": "PASS", "orientation": orientation, "split": split,
        "column_count": len(columns), "max_columns": limit, "tables": tables,
    }
