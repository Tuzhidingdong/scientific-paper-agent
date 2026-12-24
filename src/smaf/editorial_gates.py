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
    allowed_sizes: Sequence[int] = (18, 19, 20, 22, 24, 28),
    allowed_line_spacings: Sequence[int] = (240, 276, 360),
    normal_size: int | None = None,
    normal_line: int | None = None,
) -> dict[str, Any]:
    """Explicit run sizes and line spacings must belong to the declared profile.

    Sizes are half-points (28 = 14 pt, 24 = 12 pt, 22 = 11 pt, 20 = 10 pt,
    19 = 9.5 pt, 18 = 9 pt); line spacings are twentieths of a point
    (360 = 1.5 lines, 276 = 1.15, 240 = single). The Normal style, when requested,
    is checked against ``normal_size``/``normal_line``.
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

# Wave 2: domain-neutral editorial integrity gates.

DEFAULT_METHODS_KEYWORDS: tuple[str, ...] = (
    "CP2K", "VASP", "ORCA", "Gaussian", "Quantum ESPRESSO", "LAMMPS",
    "PLUMED", "MACE", "ASE", "Multiwfn", "VMD", "VESTA", "COMSOL",
    "Materials Studio", "GSAS-II", "PBE", "RPBE", "B3LYP", "HSE06",
    "D3", "D4", "PAW", "MOLOPT", "GTH", "Hirshfeld", "Bader", "AIMD",
    "NEB", "Rietveld", "SciPy", "NumPy", "scikit-learn", "PyMC", "ArviZ",
    "Sobol", "Saltelli", "Davies", "Bruggeman", "DFT", "TD-DFT", "MP2",
    "CCSD", "CCSD(T)", "PBEsol", "SCAN", "optB88", "optB86b", "Grimme",
    "Becke", "Lee-Yang-Parr", "6-31G", "def2-SVP", "def2-TZVP",
    "cc-pVDZ", "cc-pVTZ", "LANL2DZ", "pseudopotential", "GPAW",
    "QuantumATK", "OpenMM", "GROMACS", "AMBER", "CHARMM", "HOOMD-blue",
    "xTB", "GFN2-xTB", "SIESTA", "WIEN2k", "CASTEP", "ABINIT", "FHI-aims",
    "CRYSTAL", "Phonopy", "Phono3py", "BoltzTraP", "OriginPro", "ImageJ",
    "Fiji", "Avogadro", "Matplotlib", "pandas", "statsmodels", "RStudio", "R software", "Stan",
    "JAGS", "MCMC", "bootstrap", "ANOVA", "PCA", "PLS", "XPS", "XRD",
    "XAS", "XANES", "EXAFS", "FTIR", "Raman", "SEM", "TEM", "AFM",
    "BET", "GC-MS", "HPLC", "ICP-MS", "UV-Vis", "EIS", "CV", "TGA", "DSC",
    # Force fields and explicit solvent models.
    "UFF", "OPLS", "GAFF", "ReaxFF", "DREIDING", "TIP3P", "TIP4P", "SPC/E",
    "OPC", "CL&P",
    # Thermostats, barostats, electrostatics, sampling, convergence and solvation.
    "Nosé-Hoover", "Nose-Hoover", "Berendsen", "Parrinello-Rahman", "CSVR",
    "Langevin", "SHAKE", "RATTLE", "PME", "Ewald", "Monkhorst-Pack",
    "Hubbard U", "DFT+U", "PCM", "SMD", "VASPsol", "SCCS", "WHAM", "MBAR",
    "metadynamics", "umbrella sampling",
    # Experimental preparation, data treatment and spectral fitting.
    "Hummers", "Stöber", "Stober", "Savitzky-Golay", "Shirley", "Voigt",
    "pseudo-Voigt", "Scherrer", "Williamson-Hall", "Tauc", "Kubelka-Munk",
    "Kramers-Kronig", "Randles", "DRT",
)
_METHODS_HEADING_PATTERN = re.compile(
    r"\b(?:methods?|materials\s+and\s+methods|experimental|computational|simulation|methodology|theoretical)\b",
    re.IGNORECASE,
)
_CODE_IDENTIFIER_PATTERN = r"\b[a-z]+_[a-z0-9_]+\b"
DEFAULT_JARGON_PATTERNS = tuple(DEFAULT_JARGON_PATTERNS) + (
    r"\bsealed\b", r"\bpatched\b", r"\bsmoke\s+test\b",
    r"\bTO\s+BE\s+COMPLETED\b", r"\bVerified\s+against\b",
    r"\bin\s+the\s+Markdown\s+view\b", r"^\s*-\s*none\s*$",
    _CODE_IDENTIFIER_PATTERN,
)
_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")
_RAW_FLOAT_PATTERN = re.compile(r"(?<![\w.])[+-]?\d+\.(\d+)(?:[eE][+-]?\d+)?(?![\w.])")
_MARKDOWN_HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_INLINE_CITATION_PATTERN = re.compile(r"<sup>([^<]*)</sup>|\[([^\[\]]+)\]")
_METHOD_CITATION_PATTERN = re.compile(
    r"<sup>[^<]+</sup>|\[(?:S?\d+(?:\s*[,;]\s*S?\d+|\s*[-\u2013\u2014]\s*S?\d+)*)\]"
)
_DOCX_URL_DOI_PATTERN = re.compile(
    r"(?:https?://|www\.)\S+|\b10\.\d{4,9}/[^\s<>()]+|\bdoi:\s*\S+", re.IGNORECASE
)
_DOCX_UNIT_PATTERN = re.compile(r"(?<![A-Za-z])(?:um|xi)(?![A-Za-z])")
_DOCX_ASCII_ANGSTROM_PATTERN = re.compile(r"\(\s*A\s*\)")

def _heading_parts(line: str) -> tuple[int, str] | None:
    match = _MARKDOWN_HEADING_PATTERN.match(line.strip())
    if not match:
        return None
    return len(match.group(1)), match.group(2).strip().rstrip("#").strip()

def _is_methods_heading(title: str) -> bool:
    normalized = re.sub(r"^\s*\d+(?:\.\d+)*[.)]?\s*", "", title).strip()
    return bool(_METHODS_HEADING_PATTERN.search(normalized))

def _masked_line_for_identifiers(line: str) -> str:
    masked = list(line)
    patterns = (
        re.compile(r"\$\$.*?\$\$|(?<!\$)\$(?!\$)[^$\n]*\$(?!\$)"),
        re.compile(r"(?:https?://|www\.)\S+|\b10\.\d{4,9}/[^\s<>()]+", re.IGNORECASE),
    )
    for pattern in patterns:
        for match in pattern.finditer(line):
            for index in range(match.start(), match.end()):
                if masked[index] != "\n":
                    masked[index] = " "
    return "".join(masked)

def scan_jargon(
    text: str, *, extra_patterns: Sequence[str] = (),
    allow: Sequence[str] = (), methods_allow: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Scan editorial residue; methods_allow exemptions apply only in Methods sections."""
    compiled = [(p, re.compile(p, re.IGNORECASE))
                for p in (*DEFAULT_JARGON_PATTERNS, *extra_patterns)]
    global_allow = {str(x).casefold() for x in allow}
    method_allow = {str(x).casefold() for x in methods_allow}
    hits: list[dict[str, Any]] = []
    methods_level: int | None = None
    in_display_math = False
    for number, line in _lines(text):
        heading = _heading_parts(line)
        if heading:
            level, title = heading
            if _is_methods_heading(title):
                methods_level = level
            elif methods_level is not None and level <= methods_level:
                methods_level = None
        in_methods = methods_level is not None
        display_delimiters = line.count(chr(36) * 2)
        if in_display_math or display_delimiters % 2:
            identifier_line = " " * len(line)
        else:
            identifier_line = _masked_line_for_identifiers(line)
        if display_delimiters % 2:
            in_display_math = not in_display_math
        for pattern, regex in compiled:
            candidate = identifier_line if pattern == _CODE_IDENTIFIER_PATTERN else line
            for match in regex.finditer(candidate):
                term = match.group(0)
                folded = term.casefold()
                if folded in global_allow or (in_methods and folded in method_allow):
                    continue
                hits.append({
                    "kind": "jargon", "term": term, "pattern": pattern, "line": number,
                    "context": line[max(0, match.start()-30):min(len(line), match.end()+30)],
                })
        for match in PLACEHOLDER.finditer(line):
            if match.group(0).casefold() not in global_allow:
                hits.append({
                    "kind": "placeholder", "term": match.group(0),
                    "pattern": PLACEHOLDER.pattern, "line": number,
                    "context": line[max(0, match.start()-30):min(len(line), match.end()+30)],
                })
    return hits

def cjk_character_gate(text: str) -> dict[str, Any]:
    """Require zero CJK Unified Ideographs and report line-context for all hits."""
    hits = []
    for number, line in _lines(text):
        for match in _CJK_PATTERN.finditer(line):
            hits.append({
                "character": match.group(0), "codepoint": f"U+{ord(match.group(0)):04X}",
                "line": number,
                "context": line[max(0, match.start()-24):min(len(line), match.end()+24)],
            })
    return {"ok": not hits, "count": len(hits), "hits": hits}

def raw_float_precision_gate(text: str, *, max_decimals: int = 6) -> dict[str, Any]:
    """Reject raw decimal literals beyond the limit, except Ha/Hartree energies and hashes."""
    hits = []
    for number, line in _lines(text):
        hash_spans = [
            m.span() for m in re.finditer(r"\b0x[0-9a-f]{8,}\b|\b[0-9a-f]{24,}\b", line, re.I)
        ]
        for match in _RAW_FLOAT_PATTERN.finditer(line):
            decimals = len(match.group(1))
            if decimals <= max_decimals or any(a <= match.start() < b for a, b in hash_spans):
                continue
            context = line[max(0, match.start()-24):min(len(line), match.end()+24)]
            if re.search(r"\b(?:Ha|Hartree)\b", context, re.IGNORECASE):
                continue
            hits.append({
                "value": match.group(0), "decimal_places": decimals,
                "line": number, "context": context,
            })
    return {"ok": not hits, "max_decimals": max_decimals, "count": len(hits), "hits": hits}

def html_markup_leak_gate(text: str) -> dict[str, Any]:
    """Reject residual formatting tags and undecoded HTML entities in prose.

    The sup tag remains allowed because existing manuscripts use it as a
    semantic citation/exponent marker rather than presentation markup.
    """
    pattern = re.compile(
        r"</?(?!sup\b)[A-Za-z][A-Za-z0-9:-]*(?:\s+[^<>]*?)?/?>"
        r"|&(?:amp|lt|gt);",
        re.IGNORECASE,
    )
    findings = []
    lines = str(text).splitlines()
    source = str(text)
    for match in pattern.finditer(source):
        line_number = source.count("\n", 0, match.start()) + 1
        line = lines[line_number - 1] if line_number <= len(lines) else ""
        findings.append({
            "kind": "html-entity" if match.group(0).startswith("&") else "html-tag",
            "term": match.group(0),
            "line": line_number,
            "context": line[:160],
        })
    return {"ok": not findings, "count": len(findings), "findings": findings}


def heading_structure_gate(markdown: str) -> dict[str, Any]:
    """Reject empty/orphaned headings and duplicate titles ignoring case."""
    lines = markdown.splitlines()
    headings, empty_sections, duplicates = [], [], []
    seen: dict[str, dict[str, Any]] = {}
    blank_heading = re.compile(r"^\s*(#{1,6})\s*#*\s*$")
    for index, line in enumerate(lines):
        parsed = _heading_parts(line)
        if parsed is None:
            blank = blank_heading.match(line)
            if not blank:
                continue
            level, title = len(blank.group(1)), ""
            empty_sections.append({
                "title": title, "level": level, "line": index + 1,
                "kind": "empty-heading",
            })
            headings.append({"title": title, "level": level, "line": index + 1})
            continue
        level, title = parsed
        current = {"title": title, "level": level, "line": index+1}
        headings.append(current)
        key = title.casefold()
        if key in seen:
            duplicates.append({
                "title": title, "line": index+1,
                "first_line": seen[key]["line"], "first_title": seen[key]["title"],
            })
        else:
            seen[key] = current
        next_index = index+1
        while next_index < len(lines) and not lines[next_index].strip():
            next_index += 1
        if next_index >= len(lines) or _heading_parts(lines[next_index]) or blank_heading.match(lines[next_index]):
            empty_sections.append({
                "title": title, "line": index+1,
                "kind": "empty-at-end" if next_index >= len(lines) else "consecutive-empty-heading",
            })
    return {
        "ok": not empty_sections and not duplicates,
        "headings": headings, "empty_sections": empty_sections, "duplicates": duplicates,
    }

def _citation_numbers(content: str, prefix: str) -> list[int] | None:
    escaped = re.escape(prefix)
    range_pattern = (
        rf"{escaped}(\d+)(?:\s*[-\u2013\u2014]\s*{escaped}(\d+))?"
        if prefix else r"(\d+)(?:\s*[-\u2013\u2014]\s*(\d+))?"
    )
    result: list[int] = []
    for part in re.split(r"\s*,\s*", content.strip()):
        match = re.fullmatch(range_pattern, part)
        if not match:
            return None
        first = int(match.group(1))
        last = int(match.group(2)) if match.group(2) else first
        step = 1 if last >= first else -1
        result.extend(range(first, last+step, step))
    return result

def citation_order_monotonic_gate(
    markdown: str, *, prefix: str = "", require_cross_doc_note: bool = False,
) -> dict[str, Any]:
    """Check sequential first appearances for plain or prefixed citations."""
    heading = REFERENCES_HEADING.search(markdown)
    body = markdown[:heading.start()] if heading else markdown
    reference_text = markdown[heading.end():] if heading else ""
    seen: set[int] = set()
    stream: list[Any] = []
    first: list[Any] = []
    violations: list[dict[str, Any]] = []
    max_seen = marker_count = 0
    saw_main_reference = False
    for match in _INLINE_CITATION_PATTERN.finditer(body):
        content = match.group(1) if match.group(1) is not None else match.group(2)
        numbers = _citation_numbers(content, prefix)
        if numbers is None:
            if prefix == "S" and re.fullmatch(r"\s*\d+(?:\s*[,;\-–—]\s*\d+)*\s*", content):
                saw_main_reference = True
            continue
        marker_count += 1
        line = body.count("\n", 0, match.start()) + 1
        context = body[max(0, match.start()-30):min(len(body), match.end()+30)]
        for number in numbers:
            if number <= 0:
                continue
            label: Any = f"{prefix}{number}" if prefix else number
            stream.append(label)
            if number in seen:
                continue
            if number > max_seen+1:
                violations.append({
                    "kind": "jump-ahead", "number": number, "label": label, "after": max_seen,
                    "skipped": [f"{prefix}{v}" if prefix else v
                                for v in range(max_seen+1, number)],
                    "line": line, "context": context,
                })
            elif number <= max_seen:
                violations.append({
                    "kind": "late-first-appearance", "number": number, "label": label,
                    "max_seen": max_seen, "line": line, "context": context,
                })
            seen.add(number)
            first.append(label)
            max_seen = max(max_seen, number)
    note_found = False
    if prefix == "S" and saw_main_reference and require_cross_doc_note:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", reference_text) if p.strip()]
        note_rx = re.compile(
            r"\b(?:main(?:[- ]text)?|manuscript)\b.*\b(?:supporting information|supplementary information|\bSI\b)\b.*\b(?:references?|citations?|number(?:ed|ing)?)\b"
            r"|\b(?:supporting information|supplementary information|\bSI\b)\b.*\b(?:main(?:[- ]text)?|manuscript)\b.*\b(?:references?|citations?|number(?:ed|ing)?)\b",
            re.I | re.S,
        )
        note_found = any(note_rx.search(p) for p in paragraphs)
        if not note_found:
            violations.append({
                "kind": "missing_cross_doc_note", "line": None,
                "context": "References must explain separate main-text and SI numbering.",
            })
    return {
        "ok": not violations, "prefix": prefix, "marker_count": marker_count,
        "first_appearance_order": first, "citation_stream": stream, "violations": violations,
        "references_section_truncated": heading is not None,
        "saw_unprefixed_main_reference": saw_main_reference, "cross_doc_note_found": note_found,
    }

def methods_citation_completeness_gate(
    markdown: str, *, keywords: Sequence[str] = DEFAULT_METHODS_KEYWORDS,
) -> dict[str, Any]:
    """Require an inline citation in the same sentence as every Methods protocol."""
    lines = markdown.splitlines()
    blocks: list[list[tuple[int, str]]] = []
    active_level: int | None = None
    active: list[tuple[int, str]] = []
    for number, line in enumerate(lines, 1):
        heading = _heading_parts(line)
        if heading:
            level, title = heading
            if active_level is not None and level <= active_level:
                if active:
                    blocks.append(active)
                active, active_level = [], None
            if _is_methods_heading(title):
                active_level, active = level, []
            if active_level is None:
                continue
        if active_level is not None:
            active.append((number, line))
    if active:
        blocks.append(active)
    if not blocks:
        return {
            "ok": True, "methods_section_found": False, "citation_count": 0,
            "keyword_hits": [], "protocol_hits": [], "violations": [], "warnings": [],
        }

    citations = 0
    keyword_hits: list[dict[str, Any]] = []
    protocol_hits: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    protocol_phrases = (
        "adapted from", "modified from", "according to",
        "following the procedure", "previously reported",
    )

    for block in blocks:
        paragraphs: list[list[tuple[int, str]]] = []
        paragraph: list[tuple[int, str]] = []
        for item in block:
            if not item[1].strip() or _heading_parts(item[1]):
                if paragraph:
                    paragraphs.append(paragraph)
                    paragraph = []
            else:
                paragraph.append(item)
        if paragraph:
            paragraphs.append(paragraph)

        for para_lines in paragraphs:
            para_text = "\n".join(value for _, value in para_lines)
            citation_matches = list(_METHOD_CITATION_PATTERN.finditer(para_text))
            citations += len(citation_matches)
            sentences: list[tuple[int, int]] = []
            for sentence_match in re.finditer(r"[^.!?]+(?:[.!?]+|$)", para_text):
                start, end = sentence_match.span()
                # A citation immediately after terminal punctuation still belongs
                # to that sentence (e.g. "The method was used. [1]").
                while end < len(para_text):
                    trailing = re.match(r"\s*(?:\[[^\[\]]+\]|<sup>[^<]+</sup>)", para_text[end:])
                    if not trailing:
                        break
                    end += trailing.end()
                if para_text[start:end].strip():
                    sentences.append((start, end))

            for start, end in sentences:
                sentence_citations = [
                    match for match in citation_matches
                    if start <= match.start() < end
                ]
                sentence_keywords: dict[str, str] = {}
                for keyword in keywords:
                    if not keyword:
                        continue
                    for match in re.finditer(
                        r"(?<!\w)" + re.escape(str(keyword)) + r"(?!\w)",
                        para_text[start:end], re.IGNORECASE,
                    ):
                        sentence_keywords.setdefault(str(keyword).casefold(), match.group(0))
                        absolute_start = start + match.start()
                        line_no = para_lines[0][0] + para_text.count("\n", 0, absolute_start)
                        context = para_text[max(0, absolute_start-45):min(len(para_text), absolute_start+len(match.group(0))+65)]
                        keyword_hits.append({
                            "keyword": str(keyword), "line": line_no, "context": context,
                            "has_inline_citation": bool(sentence_citations),
                        })
                        if not sentence_citations:
                            violations.append({
                                "kind": "uncited-method-keyword", "keyword": str(keyword),
                                "line": line_no, "context": context,
                            })

                for phrase in protocol_phrases:
                    phrase_match = re.search(re.escape(phrase), para_text[start:end], re.I)
                    if not phrase_match:
                        continue
                    absolute_start = start + phrase_match.start()
                    line_no = para_lines[0][0] + para_text.count("\n", 0, absolute_start)
                    context = para_text[max(0, absolute_start-45):min(len(para_text), absolute_start+len(phrase)+65)]
                    hit = {
                        "phrase": phrase, "line": line_no, "context": context,
                        "has_inline_citation": bool(sentence_citations),
                    }
                    protocol_hits.append(hit)
                    if not sentence_citations:
                        violations.append({
                            "kind": "uncited-adapted-protocol", "phrase": phrase,
                            "line": line_no, "context": context,
                        })

                if len(sentence_keywords) >= 3 and len(sentence_citations) == 1:
                    warnings.append({
                        "kind": "under_cited_method_sentence",
                        "keywords": list(sentence_keywords.values()),
                        "keyword_count": len(sentence_keywords),
                        "citation_count": 1,
                        "line": para_lines[0][0] + para_text.count("\n", 0, start),
                        "context": para_text[start:end].strip()[:240],
                    })

    if citations == 0:
        violations.insert(0, {
            "kind": "missing_methods_citations", "line": None,
            "context": "A Methods section exists but contains no inline citations.",
        })
    return {
        "ok": not violations, "methods_section_found": True, "citation_count": citations,
        "keyword_hits": keyword_hits, "protocol_hits": protocol_hits,
        "violations": violations, "warnings": warnings,
    }



def _unique_numeric_citations(text: str) -> set[int]:
    refs: set[int] = set()
    for marker in _INLINE_CITATION_PATTERN.finditer(text):
        content = marker.group(1) if marker.group(1) is not None else marker.group(2)
        if not re.fullmatch(r"\s*S?\d+(?:\s*[,;]\s*S?\d+|\s*[-–—]\s*S?\d+)*\s*", content, re.I):
            continue
        for item in re.finditer(r"S?(\d+)(?:\s*[-–—]\s*S?(\d+))?", content, re.I):
            first = int(item.group(1))
            last = int(item.group(2)) if item.group(2) else first
            step = 1 if last >= first else -1
            refs.update(range(first, last + step, step))
    return refs


def _coverage_sections(markdown: str) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in markdown.splitlines():
        heading = _heading_parts(line)
        if heading:
            current = {"level": heading[0], "title": heading[1], "lines": []}
            sections.append(current)
        elif current is not None:
            current["lines"].append(line)
    return sections


def _coverage_subtree(sections: list[dict[str, Any]], index: int) -> str:
    current = sections[index]
    parts = ["\n".join(current["lines"])]
    for child in sections[index + 1:]:
        if child["level"] <= current["level"]:
            break
        parts.append("\n".join(child["lines"]))
    return "\n".join(parts)


def bibliography_closure_gate(markdown: str) -> dict[str, Any]:
    """Require a one-to-one, gap-free closure between body citations and bibliography entries."""
    heading = REFERENCES_HEADING.search(markdown)
    findings: list[dict[str, Any]] = []
    if heading is None:
        return {
            "ok": False, "status": "FAIL", "bib_numbers": [], "cited_numbers": [],
            "missing_bibliography_numbers": [], "uncited_bibliography_numbers": [],
            "duplicate_bibliography_numbers": [], "numbering_gaps": [],
            "counts": {"cited_unique": 0, "bibliography_entries": 0, "bibliography_unique": 0},
            "findings": [{"code": "MALFORMED_BIBLIOGRAPHY_NUMBERING",
                          "reason": "A References section is required."}],
        }

    body = markdown[:heading.start()]
    reference_text = markdown[heading.end():]
    next_heading = re.search(r"(?m)^#{1,6}\s+\S", reference_text)
    if next_heading:
        reference_text = reference_text[:next_heading.start()]

    entry_matches = list(re.finditer(
        r"(?m)^\s*(?:\[(\d+)\]|(\d+)[.)])\s+",
        reference_text,
    ))
    bib_numbers = [int(match.group(1) or match.group(2)) for match in entry_matches]
    bib_set = set(bib_numbers)
    cited_set = _unique_numeric_citations(body)
    missing = sorted(cited_set - bib_set)
    uncited = sorted(bib_set - cited_set)
    seen: set[int] = set()
    duplicates: list[int] = []
    for number in bib_numbers:
        if number in seen and number not in duplicates:
            duplicates.append(number)
        seen.add(number)
    gaps = sorted(set(range(1, max(bib_set) + 1)) - bib_set) if bib_set else []
    expected_order = list(range(1, len(bib_numbers) + 1))
    out_of_order = bib_numbers != expected_order

    if missing:
        findings.append({"code": "MISSING_BIBLIOGRAPHY_ENTRY", "numbers": missing})
    if uncited:
        findings.append({"code": "UNCITED_BIBLIOGRAPHY_ENTRY", "numbers": uncited})
    if duplicates or gaps or out_of_order or not entry_matches:
        findings.append({
            "code": "MALFORMED_BIBLIOGRAPHY_NUMBERING",
            "duplicate_numbers": duplicates, "missing_numbers": gaps,
            "out_of_order": out_of_order,
            "expected_sequence": expected_order,
            "actual_sequence": bib_numbers,
            "reason": "duplicate numbering, numbering gaps, out-of-order numbering, or no numbered entries",
        })

    return {
        "ok": not findings, "status": "PASS" if not findings else "FAIL",
        "bib_numbers": bib_numbers, "cited_numbers": sorted(cited_set),
        "missing_bibliography_numbers": missing,
        "uncited_bibliography_numbers": uncited,
        "duplicate_bibliography_numbers": duplicates, "numbering_gaps": gaps,
        "numbering_out_of_order": out_of_order,
        "counts": {
            "cited_unique": len(cited_set), "bibliography_entries": len(bib_numbers),
            "bibliography_unique": len(bib_set),
        },
        "findings": findings,
    }


def citation_coverage_gate(
    markdown: str, *, article_type: str = "full_article",
    min_total_refs: int | None = None, min_intro_refs: int = 8,
    min_methods_refs: int | None = None,
) -> dict[str, Any]:
    """Count unique numeric references in body, Introduction and Methods."""
    defaults = {"full_article": 30, "communication": 15, "review": 60}
    if article_type not in defaults:
        raise ValueError("article_type must be full_article, communication, or review")
    total_min = defaults[article_type] if min_total_refs is None else int(min_total_refs)
    methods_min = (3 if article_type == "communication" else 6) if min_methods_refs is None else int(min_methods_refs)
    sections = _coverage_sections(markdown)
    body_parts: list[str] = []
    intro_parts: list[str] = []
    methods_parts: list[str] = []
    if sections:
        in_body = True
        for index, section in enumerate(sections):
            title = str(section["title"])
            folded = title.casefold()
            if re.match(r"^(?:references|bibliography)\b", folded):
                in_body = False
            if not in_body or re.match(r"^(?:abstract|keywords?)\b", folded):
                continue
            content = "\n".join(section["lines"])
            body_parts.append(content)
            if "introduction" in folded:
                intro_parts.append(_coverage_subtree(sections, index))
            if _is_methods_heading(title):
                methods_parts.append(_coverage_subtree(sections, index))
        body_text = "\n".join(body_parts)
    else:
        body_text = re.split(r"(?im)^\s*#{1,6}\s*(?:references|bibliography)\s*$", markdown)[0]
    total = _unique_numeric_citations(body_text)
    intro = _unique_numeric_citations("\n".join(intro_parts))
    methods_refs = _unique_numeric_citations("\n".join(methods_parts))
    findings = []
    for actual, minimum, code in (
        (len(total), total_min, "INSUFFICIENT_TOTAL_CITATIONS"),
        (len(intro), int(min_intro_refs), "INSUFFICIENT_INTRO_CITATIONS"),
        (len(methods_refs), methods_min, "INSUFFICIENT_METHODS_CITATIONS"),
    ):
        if actual < minimum:
            findings.append({"code": code, "actual": actual, "minimum": minimum})
    return {
        "status": "FAIL" if findings else "PASS", "ok": not findings,
        "article_type": article_type, "counts": {
            "total": len(total), "introduction": len(intro), "methods": len(methods_refs)},
        "unique_total_refs": sorted(total), "unique_intro_refs": sorted(intro),
        "unique_methods_refs": sorted(methods_refs),
        "minimums": {"total": total_min, "introduction": int(min_intro_refs),
                     "methods": methods_min},
        "findings": findings,
    }


def load_deprecated_registry(path: str | Path) -> dict[str, list[str]]:
    """Load JSON arrays for deprecated values and modules."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Deprecated registry must be a JSON object.")
    values = payload.get("deprecated_values", payload.get("values", []))
    modules = payload.get("deprecated_modules", payload.get("modules", []))
    if isinstance(values, str):
        values = [values]
    if isinstance(modules, str):
        modules = [modules]
    if not isinstance(values, list) or not isinstance(modules, list):
        raise ValueError("Deprecated registry entries must be arrays or strings.")
    return {
        "deprecated_values": [str(v) for v in values if str(v)],
        "deprecated_modules": [str(v) for v in modules if str(v)],
    }

def deprecated_registry_gate(
    texts_by_file: Mapping[str, str], *,
    deprecated_values: Sequence[str] = (), deprecated_modules: Sequence[str] = (),
) -> dict[str, Any]:
    """Fail on retired literals/modules in content or module filenames."""
    hits: list[dict[str, Any]] = []
    tokens = [(str(v), "deprecated-value") for v in deprecated_values if str(v)]
    tokens += [(str(v), "deprecated-module") for v in deprecated_modules if str(v)]
    for filename, source in texts_by_file.items():
        content = str(source)
        lines = content.splitlines()
        for token, kind in tokens:
            for match in re.finditer(re.escape(token), content, re.IGNORECASE):
                line_no = content.count("\n", 0, match.start()) + 1
                line_start = content.rfind("\n", 0, match.start()) + 1
                line_text = lines[line_no-1] if line_no <= len(lines) else ""
                offset = match.start() - line_start
                hits.append({
                    "kind": kind, "term": token, "file": str(filename), "line": line_no,
                    "context": line_text[max(0, offset-24):min(len(line_text), offset+len(token)+24)],
                })
            if kind == "deprecated-module" and re.search(re.escape(token), str(filename), re.I):
                hits.append({
                    "kind": "deprecated-module-filename", "term": token,
                    "file": str(filename), "line": 0, "context": str(filename),
                })
    return {"ok": not hits, "status": "PASS" if not hits else "FAIL",
            "count": len(hits), "hits": hits, "files_scanned": list(texts_by_file)}

def _docx_visible_parts_text(path: str | Path) -> str:
    paragraphs: list[str] = []
    with zipfile.ZipFile(Path(path)) as archive:
        names = [
            name for name in archive.namelist()
            if name == "word/document.xml"
            or re.fullmatch(r"word/(?:header|footer)\d+\.xml", name)
        ]
        for name in names:
            root = ET.fromstring(archive.read(name))
            for paragraph in root.iter(f"{{{W}}}p"):
                value = "".join(
                    node.text or "" for node in paragraph.iter()
                    if node.tag in (f"{{{W}}}t", f"{{{M}}}t")
                )
                if value:
                    paragraphs.append(value)
    return "\n".join(paragraphs)

def docx_markup_leak_gate(path: str | Path, *, allow: Sequence[str] = ()) -> dict[str, Any]:
    """Scan body, tables, headers and footers for raw markup and unit residue."""
    text = _docx_visible_parts_text(path)
    masked = [False] * len(text)
    for match in _DOCX_URL_DOI_PATTERN.finditer(text):
        for index in range(match.start(), match.end()):
            masked[index] = True
    for token in allow:
        if token:
            for match in re.finditer(re.escape(str(token)), text, re.IGNORECASE):
                for index in range(match.start(), match.end()):
                    masked[index] = True
    findings: list[dict[str, Any]] = []
    lines = text.splitlines()
    def record(kind: str, match: re.Match[str]) -> None:
        if any(masked[pos] for pos in range(match.start(), match.end())):
            return
        line_no = text.count("\n", 0, match.start()) + 1
        line_text = lines[line_no-1] if line_no <= len(lines) else ""
        findings.append({
            "kind": kind, "term": match.group(0), "line": line_no, "context": line_text[:160],
        })
    for match in re.finditer(r"_", text):
        if not masked[match.start()]:
            record("underscore", match)
    for match in re.finditer(r"\^", text):
        record("caret", match)
    for match in _DOCX_UNIT_PATTERN.finditer(text):
        record("unit-residue", match)
    for match in _DOCX_ASCII_ANGSTROM_PATTERN.finditer(text):
        record("ascii-unit", match)
    return {"ok": not findings, "count": len(findings), "findings": findings, "allow": list(allow)}


def docx_heading_structure_gate(path: str | Path) -> dict[str, Any]:
    """Reject empty heading paragraphs and a final heading without body content."""
    root = _docx_root(path, "word/document.xml")
    paragraphs = []
    for index, node in enumerate(root.iter(f"{{{W}}}p")):
        value = "".join(
            item.text or "" for item in node.iter()
            if item.tag in (f"{{{W}}}t", f"{{{M}}}t")
        ).strip()
        style_node = node.find(f"./{{{W}}}pPr/{{{W}}}pStyle")
        style = style_node.get(f"{{{W}}}val", "") if style_node is not None else ""
        is_heading = bool(re.match(r"^heading\s*\d+$", style, re.I))
        paragraphs.append({
            "index": index, "text": value, "style": style,
            "is_heading": is_heading,
        })

    findings = []
    for position, paragraph in enumerate(paragraphs):
        if not paragraph["is_heading"]:
            continue
        if not paragraph["text"]:
            findings.append({
                "code": "EMPTY_HEADING", "paragraph": paragraph["index"],
                "style": paragraph["style"],
            })
            continue
        following = next(
            (item for item in paragraphs[position + 1:] if item["text"]),
            None,
        )
        if following is None or following["is_heading"]:
            findings.append({
                "code": "ORPHANED_EMPTY_HEADING", "paragraph": paragraph["index"],
                "title": paragraph["text"],
                "next_heading": following["text"] if following else None,
            })
    return {
        "ok": not findings, "status": "PASS" if not findings else "FAIL",
        "paragraph_count": len(paragraphs), "findings": findings,
    }


def _normalise_figure_id(value: Any) -> str:
    """Normalise ``S01``/``s1``/``1a`` so caption and mention ids compare equally."""
    match = re.fullmatch(r"\s*(S?)(\d+)([A-Za-z]?)\s*", str(value or ""), re.I)
    if not match:
        return str(value or "").strip()
    prefix, number, suffix = match.groups()
    return f"{prefix.upper()}{int(number)}{suffix.upper()}"


def _figure_mention_pattern(figure: Any) -> str:
    """Regex body matching a figure id while tolerating leading zeros."""
    normalised = _normalise_figure_id(figure)
    match = re.fullmatch(r"(S?)(\d+)([A-Za-z]?)", normalised)
    if not match:
        return re.escape(normalised)
    prefix, number, suffix = match.groups()
    return re.escape(prefix) + r"0*" + re.escape(number) + re.escape(suffix)


def docx_figure_placement_gate(
    path: str | Path, *, figures_at_end: bool = False, max_paragraph_lag: int = 2,
) -> dict[str, Any]:
    """Audit drawing, caption and first-citation placement from word/document.xml."""
    if isinstance(max_paragraph_lag, bool) or not isinstance(max_paragraph_lag, int) or max_paragraph_lag < 0:
        raise ValueError("max_paragraph_lag must be a non-negative integer")
    root = _docx_root(path, "word/document.xml")
    paragraphs: list[dict[str, Any]] = []
    for index, node in enumerate(root.iter(f"{{{W}}}p")):
        text_value = "".join(
            item.text or "" for item in node.iter()
            if item.tag in (f"{{{W}}}t", f"{{{M}}}t")
        )
        drawing_count = sum(1 for _ in node.iter(f"{{{W}}}drawing"))
        style_node = node.find(f"./{{{W}}}pPr/{{{W}}}pStyle")
        style = style_node.get(f"{{{W}}}val", "") if style_node is not None else ""
        paragraphs.append({"index": index, "text": text_value,
                           "drawings": drawing_count, "style": style})
    drawings = [p["index"] for p in paragraphs if p["drawings"]]
    refs_index = next((p["index"] for p in paragraphs
        if re.match(r"^\s*(?:references|bibliography)\s*$", p["text"], re.I)
        or (p["style"].casefold().startswith("heading")
            and re.match(r"^\s*(?:references|bibliography)\b", p["text"], re.I))), None)
    findings: list[dict[str, Any]] = []
    for paragraph in paragraphs:
        if not paragraph["drawings"]:
            continue
        idx = paragraph["index"]
        following = paragraphs[idx + 1] if idx + 1 < len(paragraphs) else None
        # Accept both main-text "Figure 1." and SI "Figure S01." captions;
        # --si-mode explicitly mandates S-prefixed SI figure numbering.
        caption = re.match(r"^\s*(?:Figure|Fig\.?)\s*(S?\d+[A-Za-z]?)\s*[.:)]",
                           (following or {}).get("text", ""), re.I)
        if not caption:
            findings.append({"code": "FIGURE_CAPTION_DETACHED", "paragraph": idx,
                             "next_paragraph": (following or {}).get("text", "")[:160]})
            figure = None
        else:
            figure = _normalise_figure_id(caption.group(1))
        if refs_index is not None and idx > refs_index and not figures_at_end:
            findings.append({"code": "FIGURE_AFTER_REFERENCES", "paragraph": idx,
                             "references_paragraph": refs_index, "figure": figure})
        if not figure:
            continue
        mention_rx = re.compile(
            r"\b(?:Figure|Fig\.?)\s*" + _figure_mention_pattern(figure) + r"\b", re.I)
        mentions = [p["index"] for p in paragraphs
                    if p["index"] not in {idx, idx + 1} and mention_rx.search(p["text"])]
        if not mentions or idx < mentions[0]:
            findings.append({"code": "FIGURE_BEFORE_FIRST_CITATION", "paragraph": idx,
                             "figure": figure,
                             "first_citation_paragraph": mentions[0] if mentions else None})
            continue
        if not figures_at_end:
            lag = idx - mentions[0]
            crossed = any(mentions[0] < p["index"] < idx and (
                p["style"].casefold().startswith("heading")
                or re.match(r"^\s*(?:introduction|results?|discussion|methods?|conclusions?)\s*$",
                            p["text"], re.I)) for p in paragraphs)
            if lag > max_paragraph_lag or crossed:
                findings.append({"code": "FIGURE_PLACEMENT_LAG", "paragraph": idx,
                                 "figure": figure, "first_citation_paragraph": mentions[0],
                                 "paragraph_lag": lag, "crossed_section_heading": crossed,
                                 "maximum": max_paragraph_lag})
    if not figures_at_end and len(drawings) >= 2:
        body_end = refs_index if refs_index is not None else len(paragraphs)
        last_caption_idx = drawings[-1] + 1
        substantive_after = any(
            p["index"] > last_caption_idx and p["index"] < body_end
            and p["text"].strip()
            and not re.match(r"^\s*(?:Figure|Fig\.?)\s*S?\d+[A-Za-z]?\s*[.:)]", p["text"], re.I)
            for p in paragraphs
        )
        compact = all((b - a) <= 3 for a, b in zip(drawings, drawings[1:]))
        if compact and not substantive_after:
            findings.append({"code": "FIGURES_CLUSTERED_AT_END", "paragraphs": drawings,
                             "body_end": body_end})
    return {"status": "FAIL" if findings else "PASS", "ok": not findings,
            "file": str(path), "figure_count": len(drawings),
            "paragraph_count": len(paragraphs), "references_paragraph": refs_index,
            "findings": findings, "figures_at_end": figures_at_end,
            "max_paragraph_lag": max_paragraph_lag}


def audit_docx(
    path: str | Path, *, check_text: str | None = None,
    english_only: bool = True, max_decimals: int = 6, allow: Sequence[str] = (),
    figures_at_end: bool = False, max_paragraph_lag: int = 2,
) -> dict[str, Any]:
    """Combined DOCX audit with language, precision and rich-text fallback gates."""
    text = _docx_visible_parts_text(path)
    source = text if check_text is None else f"{text}\n{check_text}"
    colours = audit_docx_colours(path)
    typography = audit_docx_typography(path, normal_size=22, normal_line=360)
    phi = phi_glyph_report(source)
    notation = find_code_scientific_notation(source)
    cjk = cjk_character_gate(source)
    cjk = {**cjk, "ok": cjk["ok"] if english_only else True, "enforced": english_only}
    precision = raw_float_precision_gate(source, max_decimals=max_decimals)
    markup = docx_markup_leak_gate(path, allow=allow)
    html_markup = html_markup_leak_gate(source)
    headings = docx_heading_structure_gate(path)
    placement = docx_figure_placement_gate(
        path, figures_at_end=figures_at_end, max_paragraph_lag=max_paragraph_lag,
    )
    ok = (colours["ok"] and typography["ok"] and phi["ok"] and not notation
          and cjk["ok"] and precision["ok"] and markup["ok"] and html_markup["ok"]
          and headings["ok"] and placement["ok"])
    return {
        "file": str(path), "ok": ok, "status": "PASS" if ok else "FAIL",
        "colours": colours, "typography": typography, "phi_glyph": phi,
        "code_scientific_notation": notation, "cjk_characters": cjk,
        "raw_float_precision": precision, "docx_markup_leaks": markup,
        "html_markup_leaks": html_markup, "heading_structure": headings,
        "figure_placement": placement,
    }

def _safe_print(value: Any) -> None:
    """Print JSON safely on Windows legacy console encodings such as GBK."""
    payload = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    try:
        print(payload)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(payload.encode(encoding, errors="backslashreplace").decode(encoding))

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generic editorial gates for Markdown sources and rendered DOCX files."
    )
    parser.add_argument("markdown", nargs="*", help="Markdown sources to scan")
    parser.add_argument("--docx", action="append", default=[], help="DOCX file to audit")
    parser.add_argument("--require-in", action="append", default=[], metavar="SECTION:LITERAL",
                        help="literal that must appear in a named Markdown section")
    parser.add_argument("--si-mode", action="store_true",
                        help="enforce S-prefixed SI citations and cross-document note")
    parser.add_argument("--deprecated-registry", metavar="JSON",
                        help="JSON file containing deprecated_values/deprecated_modules")
    parser.add_argument("--allow-cjk", action="store_true",
                        help="disable the default English-only CJK zero-tolerance gate")
    parser.add_argument("--check-methods-citations", action="store_true",
                        help="legacy alias; Methods citation checking is enabled by default")
    parser.add_argument("--skip-methods-citations", action="store_true",
                        help="explicitly disable the default Methods citation gate")
    parser.add_argument("--article-type", choices=("full_article", "communication", "review"),
                        default="full_article")
    parser.add_argument("--skip-coverage-gate", action="store_true",
                        help="skip reference coverage for local or partial drafts")
    args = parser.parse_args(argv)
    report: dict[str, Any] = {"markdown": {}, "docx": {}, "ok": True}
    texts_by_file: dict[str, str] = {}
    for name in args.markdown:
        source = Path(name).read_text(encoding="utf-8")
        texts_by_file[name] = source
        jargon = scan_jargon(source)
        phi = phi_glyph_report(source)
        notation = find_code_scientific_notation(source)
        citation_shape = citation_superscript_report(source)
        citation_order = citation_order_monotonic_gate(
            source, prefix="S" if args.si_mode else "", require_cross_doc_note=args.si_mode,
        )
        equations = equation_numbering_report(source)
        cjk = cjk_character_gate(source)
        cjk = {**cjk, "ok": cjk["ok"] if not args.allow_cjk else True,
               "enforced": not args.allow_cjk}
        precision = raw_float_precision_gate(source)
        structure = heading_structure_gate(source)
        html_markup = html_markup_leak_gate(source)
        entry: dict[str, Any] = {
            "jargon": jargon, "phi_glyph": phi, "code_scientific_notation": notation,
            "citation_superscripts": citation_shape, "citation_order": citation_order,
            "equation_numbering": equations, "cjk_characters": cjk,
            "raw_float_precision": precision, "heading_structure": structure,
            "html_markup_leaks": html_markup,
        }
        if not args.skip_methods_citations or args.check_methods_citations:
            entry["methods_citations"] = methods_citation_completeness_gate(source)
        if not args.skip_coverage_gate:
            entry["citation_coverage"] = citation_coverage_gate(source, article_type=args.article_type)
            entry["bibliography_closure"] = bibliography_closure_gate(source)
        report["markdown"][name] = entry
        report["ok"] &= (
            not jargon and phi["ok"] and not notation and not citation_shape
            and citation_order["ok"] and equations["ok"] and cjk["ok"]
            and precision["ok"] and structure["ok"] and html_markup["ok"]
            and entry.get("methods_citations", {}).get("ok", True)
            and entry.get("citation_coverage", {}).get("ok", True)
            and entry.get("bibliography_closure", {}).get("ok", True)
        )
    if args.require_in:
        sections: dict[str, str] = {}
        for pair in args.require_in:
            section, _, literal = pair.partition(":")
            for name, source in texts_by_file.items():
                if f"## {section}" in source:
                    sections[f"{name}:{section}"] = source.split(f"## {section}", 1)[1]
        consistency = check_cross_section_consistency(
            sections, [pair.partition(":")[2] for pair in args.require_in]
        )
        report["cross_section_consistency"] = consistency
        report["ok"] &= consistency["ok"]
    for name in args.docx:
        entry = audit_docx(name, english_only=not args.allow_cjk)
        report["docx"][name] = entry
        report["ok"] &= entry["ok"]
        try:
            texts_by_file[name] = _docx_visible_parts_text(name)
        except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError) as exc:
            report["ok"] = False
            report.setdefault("docx_read_errors", []).append({"file": name, "error": str(exc)})
    if args.deprecated_registry:
        registry = load_deprecated_registry(args.deprecated_registry)
        deprecated = deprecated_registry_gate(
            texts_by_file, deprecated_values=registry["deprecated_values"],
            deprecated_modules=registry["deprecated_modules"],
        )
        report["deprecated_registry"] = deprecated
        report["ok"] &= deprecated["ok"]
    _safe_print(report)
    return 0 if report["ok"] else 1

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1:]))
