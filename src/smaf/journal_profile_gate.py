"""Journal-profile and single-author voice gates (Python standard library only)."""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any, Mapping


JOURNAL_PROFILES: dict[str, dict[str, Any]] = {
    "angew": {
        "abstract_max_words": 200, "body_max_words": 5000,
        "toc_max_words": 50, "toc_max_characters": 450,
        "toc_width_cm": 5.5, "toc_height_cm": 5.0, "toc_min_dpi": 300,
        "keywords_max": 5, "si_page_prefix": "S",
    },
    "jacs": {
        "abstract_max_words": 200, "body_max_words": None,
        "toc_max_words": None, "toc_max_characters": None,
        "toc_width_cm": None, "toc_height_cm": None, "toc_min_dpi": None,
        "keywords_max": None, "si_page_prefix": "S",
    },
    "nature_comm": {
        "abstract_max_words": 200, "body_max_words": None,
        "toc_max_words": None, "toc_max_characters": None,
        "toc_width_cm": None, "toc_height_cm": None, "toc_min_dpi": None,
        "keywords_max": None, "si_page_prefix": "S",
    },
}

_QUOTED = re.compile(r'"[^"]*"|“[^”]*”|‘[^’]*’|(?<!\w)\'[^\']*\'', re.S)
_PLURAL = re.compile(r"\b(?:we|our|us)\b", re.I)


def _word_count(text: str) -> int:
    return len(re.findall(r"\b[\w]+(?:[’'-][\w]+)*\b", text, re.UNICODE))


def author_voice_gate(text: str, *, n_authors: int) -> dict[str, Any]:
    """Reject unquoted We/Our/Us in single-author prose."""
    if isinstance(n_authors, bool) or not isinstance(n_authors, int) or n_authors < 1:
        raise ValueError("n_authors must be a positive integer")
    if n_authors != 1:
        return {"status": "PASS", "n_authors": n_authors, "findings": []}
    visible = _QUOTED.sub(lambda match: " " * len(match.group(0)), str(text or ""))
    findings = [
        {"term": match.group(0), "offset": match.start(),
         "line": visible.count("\n", 0, match.start()) + 1}
        for match in _PLURAL.finditer(visible)
    ]
    return {"status": "FAIL" if findings else "PASS", "n_authors": n_authors, "findings": findings}


def _png_metadata(path: Path) -> dict[str, Any]:
    width = height = dpi_x = dpi_y = None
    with path.open("rb") as stream:
        if stream.read(8) != b"\x89PNG\r\n\x1a\n":
            raise ValueError("not a PNG file")
        while True:
            raw = stream.read(4)
            if not raw:
                break
            if len(raw) != 4:
                raise ValueError("truncated PNG chunk")
            length = struct.unpack(">I", raw)[0]
            kind, data = stream.read(4), stream.read(length)
            stream.read(4)
            if len(data) != length:
                raise ValueError("truncated PNG chunk data")
            if kind == b"IHDR":
                width, height = struct.unpack(">II", data[:8])
            elif kind == b"pHYs" and len(data) >= 9 and data[8] == 1:
                xppm, yppm = struct.unpack(">II", data[:8])
                dpi_x, dpi_y = xppm * 0.0254, yppm * 0.0254
            elif kind == b"IEND":
                break
    return {"width_px": width, "height_px": height, "dpi_x": dpi_x, "dpi_y": dpi_y}


def _tiff_metadata(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    if len(data) < 8 or data[:2] not in (b"II", b"MM"):
        raise ValueError("not a TIFF file")
    endian = "<" if data[:2] == b"II" else ">"
    if struct.unpack(endian + "H", data[2:4])[0] != 42:
        raise ValueError("unsupported TIFF header")
    offset = struct.unpack(endian + "I", data[4:8])[0]
    count = struct.unpack(endian + "H", data[offset:offset + 2])[0]
    tags: dict[int, tuple[int, int, int]] = {}
    pos = offset + 2
    for _ in range(count):
        tag, kind, n, value = struct.unpack(endian + "HHII", data[pos:pos + 12])
        pos += 12
        tags[tag] = (kind, n, value)

    def scalar(tag: int) -> float | None:
        if tag not in tags:
            return None
        kind, n, value = tags[tag]
        if kind == 3:
            if n == 1:
                raw = (data[value:value + 2] if endian == ">" else data[value:value + 2])
                # Inline SHORT occupies the first two bytes in big-endian and
                # the first two bytes of the value word in little-endian.
                if endian == ">":
                    raw = struct.pack(">I", value)[:2]
                else:
                    raw = struct.pack("<I", value)[:2]
                return float(struct.unpack(endian + "H", raw)[0])
            return float(struct.unpack(endian + "H", data[value:value + 2])[0])
        if kind == 4:
            return float(value)
        if kind == 5:
            num, den = struct.unpack(endian + "II", data[value:value + 8])
            return num / den if den else None
        return None

    width, height = scalar(256), scalar(257)
    xres, yres, unit = scalar(282), scalar(283), scalar(296)
    factor = 2.54 if unit == 3 else 1.0
    return {
        "width_px": width, "height_px": height,
        "dpi_x": xres * factor if xres else None,
        "dpi_y": yres * factor if yres else None,
    }


def _toc_image_audit(path_value: Any, profile: Mapping[str, Any]) -> dict[str, Any]:
    if not path_value:
        return {"status": "FAIL", "reason": "TOC image path is required"}
    path = Path(str(path_value))
    try:
        metadata = _png_metadata(path) if path.suffix.lower() == ".png" else _tiff_metadata(path)
    except (OSError, ValueError, struct.error) as exc:
        return {"status": "FAIL", "reason": str(exc)}
    width, height = metadata.get("width_px"), metadata.get("height_px")
    dpi_x, dpi_y = metadata.get("dpi_x"), metadata.get("dpi_y")
    if not all(isinstance(x, (int, float)) and x > 0 for x in (width, height, dpi_x, dpi_y)):
        return {"status": "FAIL", "reason": "pixel dimensions and DPI metadata are required", **metadata}
    width_cm, height_cm = width / dpi_x * 2.54, height / dpi_y * 2.54
    ew, eh = profile["toc_width_cm"], profile["toc_height_cm"]
    direct = abs(width_cm - ew) <= ew * 0.05 and abs(height_cm - eh) <= eh * 0.05
    rotated = abs(width_cm - eh) <= eh * 0.05 and abs(height_cm - ew) <= ew * 0.05
    size_ok, dpi_ok = direct or rotated, min(dpi_x, dpi_y) >= profile["toc_min_dpi"] - 0.5
    return {
        "status": "PASS" if size_ok and dpi_ok else "FAIL", **metadata,
        "width_cm": round(width_cm, 3), "height_cm": round(height_cm, 3),
        "size_ok": size_ok, "dpi_ok": dpi_ok, "required_dpi": profile["toc_min_dpi"],
    }


def _si_page_audit(text: str, prefix: str = "S") -> dict[str, Any]:
    labels = [int(x) for x in re.findall(r"(?m)^\s*" + re.escape(prefix) + r"(\d+)\s*$", text)]
    if not labels:
        labels = [int(x) for x in re.findall(r"\b" + re.escape(prefix) + r"(\d+)\b", text)]
    unique = list(dict.fromkeys(labels))
    expected = list(range(1, len(unique) + 1))
    status = "PASS" if unique == expected or (not unique and not text.strip()) else "FAIL"
    return {"status": status, "pages": unique, "expected": expected}



ARTICLE_TYPE_MINIMUMS: dict[str, dict[str, int | None]] = {
    "full_article": {"abstract": 120, "body": 3000, "introduction": 400,
        "results_discussion": 1500, "methods": 300, "figure_discussion": 150},
    "communication": {"abstract": 100, "body": 1800, "introduction": 250,
        "results_discussion": 900, "methods": 150, "figure_discussion": None},
    "review": {"abstract": 150, "body": 4500, "introduction": None,
        "results_discussion": None, "methods": None, "figure_discussion": None},
}
_METHOD_SECTION_TITLE = re.compile(
    r"\b(?:methods?|materials\s+and\s+methods|experimental|computational|simulation|methodology|theoretical)\b",
    re.IGNORECASE,
)
_FIGURE_MENTION = re.compile(r"\b(?:figure|fig\.?)\s*(\d+[A-Za-z]?)\b", re.IGNORECASE)


def _depth_sections(markdown: str) -> list[dict[str, Any]]:
    lines = str(markdown or "").splitlines()
    sections: list[dict[str, Any]] = []
    stack: list[dict[str, Any]] = []
    for number, line in enumerate(lines, 1):
        match = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if match:
            level, title = len(match.group(1)), match.group(2).strip()
            while stack and stack[-1]["level"] >= level:
                stack.pop()
            entry = {"level": level, "title": title, "start_line": number,
                     "lines": [], "end_line": len(lines)}
            sections.append(entry)
            stack.append(entry)
        elif stack:
            stack[-1]["lines"].append(line)
    return sections


def _section_subtree_text(sections: list[dict[str, Any]], index: int) -> str:
    current = sections[index]
    parts = ["\n".join(current["lines"])]
    for child in sections[index + 1:]:
        if child["level"] <= current["level"]:
            break
        parts.append("\n".join(child["lines"]))
    return "\n".join(parts)


def manuscript_depth_gate(
    markdown: str, *, article_type: str = "full_article",
    overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Enforce article-type minimum word counts and per-figure discussion depth."""
    if article_type not in ARTICLE_TYPE_MINIMUMS:
        raise ValueError("article_type must be full_article, communication, or review")
    limits: dict[str, int | None] = dict(ARTICLE_TYPE_MINIMUMS[article_type])
    aliases = {
        "abstract_min_words": "abstract", "body_min_words": "body",
        "manuscript_min_words": "body", "introduction_min_words": "introduction",
        "results_discussion_min_words": "results_discussion",
        "methods_min_words": "methods", "figure_discussion_min_words": "figure_discussion",
    }
    for key, value in dict(overrides or {}).items():
        limits[aliases.get(key, key)] = value
    sections = _depth_sections(markdown)
    abstract_parts: list[str] = []
    body_parts: list[str] = []
    intro_parts: list[str] = []
    results_parts: list[str] = []
    methods_parts: list[str] = []
    rd_paragraphs: list[str] = []
    in_references = False
    for section_index, section in enumerate(sections):
        title = str(section["title"]).strip()
        folded = title.casefold()
        text = "\n".join(section["lines"])
        if re.match(r"^(?:references|bibliography)\b", folded):
            in_references = True
        if in_references:
            continue
        if re.match(r"^abstract\b", folded):
            abstract_parts.append(_section_subtree_text(sections, section_index))
            continue
        if re.match(r"^(?:keywords?|graphical abstract|title|author information|acknowledg(?:e)?ments|funding|conflict of interest|data availability)\b", folded):
            continue
        body_parts.append(text)
        if "introduction" in folded:
            intro_parts.append(_section_subtree_text(sections, section_index))
        if re.search(r"\b(?:results?|discussion)\b", folded):
            subtree = _section_subtree_text(sections, section_index)
            results_parts.append(subtree)
            rd_paragraphs.extend(p.strip() for p in re.split(r"\n\s*\n", subtree) if p.strip())
        if _METHOD_SECTION_TITLE.search(title):
            methods_parts.append(_section_subtree_text(sections, section_index))
    if not sections:
        body_text = re.split(r"(?im)^\s*#{1,6}\s*(?:references|bibliography)\s*$", markdown)[0]
        body_parts = [body_text]
    else:
        body_text = "\n".join(body_parts)
    abstract_text = "\n".join(abstract_parts)
    if not abstract_text:
        match = re.search(r"(?is)^\s*(?:\*\*?abstract\*\*?\s*[:\n])(.+?)(?=^\s*#{1,6}\s+|\n\s*keywords?\s*:|\Z)", markdown, re.M)
        if match:
            abstract_text = match.group(1)
    metrics = {
        "article_type": article_type,
        "word_counts": {
            "abstract": _word_count(abstract_text), "body": _word_count(body_text),
            "introduction": _word_count("\n".join(intro_parts)),
            "results_discussion": _word_count("\n".join(results_parts)),
            "methods": _word_count("\n".join(methods_parts)),
        },
        "minimums": limits,
    }
    findings: list[dict[str, Any]] = []
    for key, code in (
        ("abstract", "ABSTRACT_TOO_SHORT"), ("body", "MANUSCRIPT_TOO_SHORT"),
        ("introduction", "SECTION_TOO_SHORT"), ("results_discussion", "SECTION_TOO_SHORT"),
        ("methods", "SECTION_TOO_SHORT"),
    ):
        minimum = limits.get(key)
        actual = metrics["word_counts"][key]
        if minimum is not None and actual < int(minimum):
            findings.append({"code": code, "section": key, "actual": actual, "minimum": int(minimum)})
    figure_min = limits.get("figure_discussion")
    if figure_min is not None:
        body_before_refs = re.split(r"(?im)^\s*#{1,6}\s*(?:references|bibliography)\b", markdown)[0]
        figures = sorted({m.group(1).casefold() for m in _FIGURE_MENTION.finditer(body_before_refs)})
        figure_counts: dict[str, int] = {}
        for figure in figures:
            relevant = [p for p in rd_paragraphs
                        if re.search(r"\b(?:figure|fig\.?)\s*" + re.escape(figure) + r"\b", p, re.I)]
            count = _word_count("\n".join(relevant))
            figure_counts[figure] = count
            if count < int(figure_min):
                findings.append({"code": "FIGURE_DISCUSSION_TOO_SHORT", "figure": figure,
                                 "actual": count, "minimum": int(figure_min)})
        metrics["figure_discussion_words"] = figure_counts
    return {"status": "FAIL" if findings else "PASS", "article_type": article_type,
            "metrics": metrics, "findings": findings}


def journal_profile_audit(
    manuscript: Mapping[str, Any], *, journal: str = "angew",
    profile_overrides: Mapping[str, Any] | None = None,
    article_type: str = "full_article", check_min_length: bool = True,
    min_length_overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Audit text limits, keywords, artwork metadata, SI pages and author voice."""
    key = journal.lower().replace("-", "_").replace(" ", "_")
    if key not in JOURNAL_PROFILES:
        raise ValueError("journal must be one of: angew, jacs, nature_comm")
    profile = dict(JOURNAL_PROFILES[key])
    profile.update(dict(profile_overrides or {}))
    findings: list[dict[str, Any]] = []
    metrics: dict[str, Any] = {}

    def check_limit(name: str, content: str, setting: str, unit: str) -> None:
        maximum = profile.get(setting)
        if maximum is None:
            return
        actual = _word_count(content) if unit == "words" else len(content)
        metrics[name] = {"actual": actual, "maximum": maximum, "unit": unit}
        if actual > maximum:
            findings.append({"code": name.upper() + "_LIMIT_EXCEEDED", "actual": actual, "maximum": maximum})

    markdown = str(manuscript.get("markdown") or manuscript.get("body") or manuscript.get("manuscript_text") or "")
    abstract = str(manuscript.get("abstract") or "")
    if not abstract:
        for section in _depth_sections(markdown):
            if str(section["title"]).strip().casefold() == "abstract":
                abstract = "\n".join(section["lines"])
                break
    body = str(manuscript.get("body") or manuscript.get("manuscript_text") or markdown)
    toc = str(manuscript.get("toc_text") or "")
    if check_min_length:
        depth_report = manuscript_depth_gate(
            markdown or body, article_type=article_type,
            overrides=min_length_overrides or profile.get("min_length_overrides"),
        )
        metrics["manuscript_depth"] = depth_report
        findings.extend(depth_report["findings"])
    check_limit("abstract", abstract, "abstract_max_words", "words")
    check_limit("body", body, "body_max_words", "words")
    check_limit("toc_words", toc, "toc_max_words", "words")
    check_limit("toc_characters", toc, "toc_max_characters", "characters")

    raw_keywords = manuscript.get("keywords") or []
    keywords = [str(x).strip() for x in (raw_keywords.split(";") if isinstance(raw_keywords, str) else raw_keywords) if str(x).strip()]
    maximum = profile.get("keywords_max")
    if maximum is not None:
        alphabetical = keywords == sorted(keywords, key=str.casefold)
        metrics["keywords"] = {"count": len(keywords), "maximum": maximum, "alphabetical": alphabetical}
        if len(keywords) > maximum:
            findings.append({"code": "KEYWORDS_LIMIT_EXCEEDED", "actual": len(keywords), "maximum": maximum})
        if not alphabetical:
            findings.append({"code": "KEYWORDS_NOT_ALPHABETICAL", "keywords": keywords})

    if profile.get("toc_width_cm") is not None:
        image_report = _toc_image_audit(manuscript.get("toc_image_path"), profile)
        metrics["toc_image"] = image_report
        if image_report["status"] != "PASS":
            findings.append({"code": "TOC_IMAGE_INVALID", "details": image_report})

    pages = _si_page_audit(str(manuscript.get("si_text") or ""), profile.get("si_page_prefix", "S"))
    metrics["si_pages"] = pages
    if pages["status"] != "PASS":
        findings.append({"code": "SI_PAGE_NUMBERING_INVALID", "details": pages})

    voice = {}
    if manuscript.get("n_authors") is not None:
        n_authors = int(manuscript["n_authors"])
        voice["manuscript"] = author_voice_gate(body, n_authors=n_authors)
        voice["cover_letter"] = author_voice_gate(str(manuscript.get("cover_letter") or ""), n_authors=n_authors)
        for section, result in voice.items():
            if result["status"] == "FAIL":
                findings.append({"code": "SINGLE_AUTHOR_PLURAL_VOICE", "section": section, "details": result})
    metrics["author_voice"] = voice
    return {"status": "FAIL" if findings else "PASS", "journal": key,
            "profile": profile, "metrics": metrics, "findings": findings}


def _safe_print(value: Any) -> None:
    ensure_ascii = (sys.stdout.encoding or "").lower() not in {"utf-8", "utf8"}
    try:
        sys.stdout.write(json.dumps(value, ensure_ascii=ensure_ascii, indent=2, sort_keys=True) + "\n")
    except UnicodeEncodeError:
        sys.stdout.write(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit manuscript material against a journal profile")
    parser.add_argument("input", help="UTF-8 JSON with abstract/body/TOC/SI sections")
    parser.add_argument("--journal", choices=tuple(JOURNAL_PROFILES), default="angew")
    parser.add_argument("--article-type", choices=tuple(ARTICLE_TYPE_MINIMUMS), default="full_article")
    parser.add_argument("--skip-min-length", action="store_true",
                        help="Skip article-type minimum word-count checks.")
    parser.add_argument("--output", help="Optional UTF-8 JSON report path")
    args = parser.parse_args(argv)
    try:
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        report = journal_profile_audit(
            payload, journal=args.journal, article_type=args.article_type,
            check_min_length=not args.skip_min_length,
        )
        rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        if args.output:
            Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        else:
            _safe_print(report)
        return 0 if report["status"] == "PASS" else 1
    except Exception as exc:
        _safe_print({"status": "FAIL", "error": str(exc)})
        return 1
