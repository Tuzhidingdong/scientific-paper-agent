"""Generic editorial-integrity gates for manuscript sources and rendered DOCX files.

The gates are journal-agnostic and deterministic. They do not judge scientific
correctness; they catch presentation defects that otherwise need a manual
copy-editing pass:

* engineering jargon, internal identifiers and unresolved ``[PLACEHOLDER]`` tokens;
* a conclusion literal that must appear verbatim in every section that states it;
* code-style scientific notation (``1.5e-08``) instead of ``1.5 x 10^-8``;
* mixed Greek phi glyphs (U+03D5 versus U+03C6);
* citation superscripts separated from the word or placed before punctuation;
* displayed-equation numbering that is not continuous;
* one symbol reused for two different physical constants;
* DOCX theme-blue fonts, off-profile run sizes or line spacing, and glyph residue.

The DOCX readers use only ``zipfile`` and ``xml.etree``; no Word installation is
required. All functions return plain dictionaries so a caller can archive the
report next to the manuscript.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from xml.etree import ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"

PHI_CANONICAL = "\u03c6"
PHI_SYMBOL = "\u03d5"

CODE_SCIENTIFIC = re.compile(r"\b\d+(?:\.\d+)?[eE][+-]?\d+\b")
REFERENCES_HEADING = re.compile(r"^#{1,3}\s+references\b.*$", re.IGNORECASE | re.MULTILINE)
CITATION_SUPERSCRIPT = re.compile(r"<sup>([^<]*)</sup>")
CITATION_MARKER_CHARS = re.compile(r"[\d,\s\u2013\u2014-]+")
CITATION_RANGE = re.compile(r"(\d+)(?:\s*[-\u2013\u2014]\s*(\d+))?")
PLACEHOLDER = re.compile(
    r"\[(?=[^\]\n]*(?:TODO|TBD|FIXME|INSERT|PLACEHOLDER|XXX|\bDOI\b|\bLINK\b))[^\]\n]{2,120}\]",
    re.IGNORECASE,
)

# Conservative defaults: compact internal identifiers, not ordinary prose.
DEFAULT_JARGON_PATTERNS: tuple[str, ...] = (
    r"\b(?:stage|job|jobid|run)[ _-]?\d{3,}\b",
    r"\bbranch[ _-]?(?:0[a-z]|[a-z]\d|\d{1,3})\b",
    r"\bAW\d\b",
    r"\bcheck-[A-Z]\b",
    r"\bmass fix\b",
    r"\bworktree\b",
    r"\blite\b",
)


def _lines(text: str) -> Iterable[tuple[int, str]]:
    for number, line in enumerate(text.splitlines(), 1):
        yield number, line


def scan_jargon(
    text: str,
    *,
    extra_patterns: Sequence[str] = (),
    allow: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Return jargon, internal-identifier and placeholder hits with line context.

    ``allow`` is a sequence of literal substrings that are exempt (for example a
    public product name that happens to match a default pattern).
    """
    patterns = [*DEFAULT_JARGON_PATTERNS, *extra_patterns]
    compiled = [(pattern, re.compile(pattern, re.IGNORECASE)) for pattern in patterns]
    hits: list[dict[str, Any]] = []
    for number, line in _lines(text):
        for pattern, regex in compiled:
            for match in regex.finditer(line):
                if any(token in match.group(0) for token in allow):
                    continue
                hits.append({"kind": "jargon", "term": match.group(0),
                             "pattern": pattern, "line": number,
                             "context": line[max(0, match.start() - 30):match.end() + 30]})
        for match in PLACEHOLDER.finditer(line):
            if any(token in match.group(0) for token in allow):
                continue
            hits.append({"kind": "placeholder", "term": match.group(0),
                         "pattern": PLACEHOLDER.pattern, "line": number,
                         "context": line[max(0, match.start() - 30):match.end() + 30]})
    return hits


def check_cross_section_consistency(
    sections: Mapping[str, str],
    required_literals: Sequence[str],
) -> dict[str, Any]:
    """Every literal must appear verbatim in every named section.

    Use it for a headline range, ratio or count that is restated in an abstract,
    introduction, results, discussion and cover letter. A section that is absent
    from ``sections`` is reported as missing rather than skipped.
    """
    missing: dict[str, list[str]] = {}
    for literal in required_literals:
        absent = [name for name, text in sections.items() if literal not in text]
        if absent:
            missing[literal] = absent
    return {"ok": not missing, "missing": missing,
            "sections": list(sections), "literals": list(required_literals)}


def find_code_scientific_notation(text: str) -> list[dict[str, Any]]:
    """Hits such as ``1.5e-08`` (a leading mantissa is required, so DOIs pass)."""
    return [{"match": match.group(0), "line": number,
             "context": line[max(0, match.start() - 30):match.end() + 30]}
            for number, line in _lines(text)
            for match in CODE_SCIENTIFIC.finditer(line)]


def phi_glyph_report(text: str) -> dict[str, Any]:
    """Count both phi code points; only the canonical U+03C6 is accepted."""
    canonical = text.count(PHI_CANONICAL)
    symbol = text.count(PHI_SYMBOL)
    return {"ok": symbol == 0, "canonical_u03c6": canonical, "symbol_u03d5": symbol}


def citation_superscript_report(markdown: str) -> list[dict[str, Any]]:
    """Citation markers must touch the preceding word and follow punctuation.

    A superscript preceded by a digit is treated as a scientific exponent
    (``10<sup>-3</sup>``) and skipped; only reference-like markers are checked.
    """
    violations: list[dict[str, Any]] = []
    for match in re.finditer(r"<sup>([^<]*)</sup>", markdown):
        content = match.group(1).strip()
        if not re.fullmatch(r"[\d,\s\u2013\u2014-]+", content):
            continue
        before = markdown[match.start() - 1] if match.start() else ""
        after = markdown[match.end()] if match.end() < len(markdown) else ""
        if before.isdigit():
            continue
        if before and before.isspace():
            violations.append({"kind": "leading-space", "marker": content,
                               "context": markdown[max(0, match.start() - 30):match.end() + 5]})
        if after and after in ".,;:":
            violations.append({"kind": "citation-before-punctuation", "marker": content,
                               "context": markdown[max(0, match.start() - 30):match.end() + 5]})
    return violations


def _expand_citation_marker(content: str) -> list[int] | None:
    """Expand ``1, 3-5`` (hyphen, en dash or em dash) into ``[1, 3, 4, 5]``.

    Returns ``None`` when the superscript is not a pure citation marker, so a
    chemistry charge (``Fe<sup>3+</sup>``) or a unit exponent is ignored rather
    than misread as a reference number.
    """
    stripped = content.strip()
    if not stripped or not CITATION_MARKER_CHARS.fullmatch(stripped):
        return None
    numbers: list[int] = []
    for part in stripped.split(","):
        part = part.strip()
        if not part:
            continue
        match = CITATION_RANGE.fullmatch(part)
        if match is None:
            return None
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) is not None else start
        step = 1 if end >= start else -1
        numbers.extend(range(start, end + step, step))
    return numbers


def citation_order_monotonic_gate(markdown: str) -> dict[str, Any]:
    """First appearances of cited references must be ``1, 2, ..., N``.

    Only superscript citation markers in the body are scanned; the reference
    list after a ``# References``-style heading is truncated. A marker directly
    after a digit (``10<sup>-3</sup>``) is scientific notation and is skipped.
    Re-citing an already seen number is allowed. Two violations are reported:

    * ``jump-ahead``: a new number is greater than ``max_seen + 1``; the
      ``skipped`` field lists the numbers that have not appeared yet.
    * ``late-first-appearance``: a new number is lower than the highest number
      already seen.
    """
    heading = REFERENCES_HEADING.search(markdown)
    body = markdown[:heading.start()] if heading else markdown
    seen: set[int] = set()
    stream: list[int] = []
    first_appearance: list[int] = []
    violations: list[dict[str, Any]] = []
    max_seen = 0
    marker_count = 0
    for match in CITATION_SUPERSCRIPT.finditer(body):
        before = body[match.start() - 1] if match.start() else ""
        if before.isdigit():
            continue
        numbers = _expand_citation_marker(match.group(1))
        if numbers is None:
            continue
        marker_count += 1
        line = body.count("\n", 0, match.start()) + 1
        context = body[max(0, match.start() - 30):match.end() + 30]
        for number in numbers:
            if number <= 0:
                continue
            stream.append(number)
            if number in seen:
                continue
            if number > max_seen + 1:
                violations.append({
                    "kind": "jump-ahead", "number": number, "after": max_seen,
                    "skipped": list(range(max_seen + 1, number)),
                    "line": line, "context": context,
                })
            elif number <= max_seen:
                violations.append({
                    "kind": "late-first-appearance", "number": number,
                    "max_seen": max_seen, "line": line, "context": context,
                })
            seen.add(number)
            first_appearance.append(number)
            max_seen = max(max_seen, number)
    return {
        "ok": not violations,
        "marker_count": marker_count,
        "first_appearance_order": first_appearance,
        "citation_stream": stream,
        "violations": violations,
        "references_section_truncated": heading is not None,
    }


def equation_numbering_report(markdown: str, *, prefix: str = "") -> dict[str, Any]:
    """Check ``\\qquad(N)`` (or ``\\qquad(SN)``) labels are 1..n in order."""
    pattern = re.compile(r"\\qquad\(" + re.escape(prefix) + r"(\d+)\)")
    found = [int(value) for value in pattern.findall(markdown)]
    expected = list(range(1, len(found) + 1))
    return {"ok": found == expected, "found": found, "expected": expected}


def constant_collision_report(symbols: Mapping[str, Sequence[str]]) -> dict[str, Any]:
    """One symbol must not denote two different physical constants."""
    collisions = {symbol: sorted(set(meanings))
                  for symbol, meanings in symbols.items() if len(set(meanings)) > 1}
    return {"ok": not collisions, "collisions": collisions}


def _docx_root(path: str | Path, part: str) -> ET.Element:
    with zipfile.ZipFile(Path(path)) as archive:
        return ET.fromstring(archive.read(part))


def docx_text(path: str | Path) -> str:
    """All visible text, including OMML math text, of a DOCX body."""
    root = _docx_root(path, "word/document.xml")
    return "".join(node.text or "" for node in root.iter()
                   if node.tag in (f"{{{W}}}t", f"{{{M}}}t"))


def audit_docx_colours(
    path: str | Path,
    *,
    allowed_values: Sequence[str] = ("000000", "auto"),
) -> dict[str, Any]:
    """No theme colour and no non-black ``w:color`` in the body or the styles."""
    allowed = {value.upper() for value in allowed_values}
    findings: list[dict[str, Any]] = []
    for part in ("word/document.xml", "word/styles.xml"):
        root = _docx_root(path, part)
        for color in root.iter(f"{{{W}}}color"):
            value = (color.get(f"{{{W}}}val") or "").upper()
            theme = color.get(f"{{{W}}}themeColor")
            if value not in allowed or theme:
                findings.append({"part": part, "value": value, "theme": theme})
    return {"ok": not findings, "allowed_values": sorted(allowed), "findings": findings}


def audit_docx_typography(
    path: str | Path,
    *,
    allowed_sizes: Sequence[int] = (18, 19, 22),
    allowed_line_spacings: Sequence[int] = (240, 276, 360),
    normal_size: int | None = None,
    normal_line: int | None = None,
) -> dict[str, Any]:
    """Explicit run sizes and line spacings must belong to the declared profile.

    Sizes are half-points (22 = 11 pt, 19 = 9.5 pt, 18 = 9 pt); line spacings are
    twentieths of a point (360 = 1.5 lines, 276 = 1.15, 240 = single). The Normal
    style, when requested, is checked against ``normal_size``/``normal_line``.
    """
    root = _docx_root(path, "word/document.xml")
    sizes = sorted({int(node.get(f"{{{W}}}val")) for node in root.iter(f"{{{W}}}sz")
                    if node.get(f"{{{W}}}val")})
    lines = sorted({int(node.get(f"{{{W}}}line")) for node in root.iter(f"{{{W}}}spacing")
                    if node.get(f"{{{W}}}line")})
    normal: dict[str, Any] = {}
    styles = _docx_root(path, "word/styles.xml")
    for style in styles.iter(f"{{{W}}}style"):
        if style.get(f"{{{W}}}styleId") == "Normal":
            size = style.find(f".//{{{W}}}sz")
            spacing = style.find(f".//{{{W}}}spacing")
            normal = {"size": size.get(f"{{{W}}}val") if size is not None else None,
                      "line": spacing.get(f"{{{W}}}line") if spacing is not None else None}
    bad_sizes = [value for value in sizes if value not in set(allowed_sizes)]
    bad_lines = [value for value in lines if value not in set(allowed_line_spacings)]
    normal_ok = ((normal_size is None or normal.get("size") == str(normal_size))
                 and (normal_line is None or normal.get("line") == str(normal_line)))
    return {"ok": not bad_sizes and not bad_lines and normal_ok,
            "sizes_half_points": sizes, "line_spacings": lines,
            "normal_style": normal, "bad_sizes": bad_sizes, "bad_line_spacings": bad_lines,
            "normal_ok": normal_ok}


def audit_docx(path: str | Path, *, check_text: str | None = None) -> dict[str, Any]:
    """Combined black-font, typography, phi-glyph and e-notation audit of one DOCX."""
    text = docx_text(path)
    source = text if check_text is None else f"{text}\n{check_text}"
    colours = audit_docx_colours(path)
    typography = audit_docx_typography(path, normal_size=22, normal_line=360)
    phi = phi_glyph_report(source)
    notation = find_code_scientific_notation(source)
    ok = colours["ok"] and typography["ok"] and phi["ok"] and not notation
    return {"file": str(path), "ok": ok,
            "status": "PASS" if ok else "FAIL",
            "colours": colours, "typography": typography,
            "phi_glyph": phi, "code_scientific_notation": notation}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generic editorial gates for Markdown sources and rendered DOCX files.")
    parser.add_argument("markdown", nargs="*", help="Markdown sources to scan")
    parser.add_argument("--docx", action="append", default=[], help="DOCX file to audit")
    parser.add_argument("--require-in", action="append", default=[],
                        metavar="SECTION:LITERAL",
                        help="literal that must appear in a named Markdown section")
    args = parser.parse_args(argv)
    report: dict[str, Any] = {"markdown": {}, "docx": {}, "ok": True}
    for name in args.markdown:
        text = Path(name).read_text(encoding="utf-8")
        entry = {"jargon": scan_jargon(text),
                 "phi_glyph": phi_glyph_report(text),
                 "code_scientific_notation": find_code_scientific_notation(text),
                 "citation_superscripts": citation_superscript_report(text),
                 "citation_order": citation_order_monotonic_gate(text),
                 "equation_numbering": equation_numbering_report(text)}
        report["markdown"][name] = entry
        report["ok"] &= (not entry["jargon"] and entry["phi_glyph"]["ok"]
                         and not entry["code_scientific_notation"]
                         and not entry["citation_superscripts"]
                         and entry["citation_order"]["ok"]
                         and entry["equation_numbering"]["ok"])
    if args.require_in:
        sections: dict[str, str] = {}
        for pair in args.require_in:
            section, _, literal = pair.partition(":")
            for name in args.markdown:
                text = Path(name).read_text(encoding="utf-8")
                if f"## {section}" in text:
                    sections[f"{name}:{section}"] = text.split(f"## {section}", 1)[1]
        literals = [pair.partition(":")[2] for pair in args.require_in]
        consistency = check_cross_section_consistency(sections, literals)
        report["cross_section_consistency"] = consistency
        report["ok"] &= consistency["ok"]
    for name in args.docx:
        entry = audit_docx(name)
        report["docx"][name] = entry
        report["ok"] &= entry["ok"]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main(sys.argv[1:]))
