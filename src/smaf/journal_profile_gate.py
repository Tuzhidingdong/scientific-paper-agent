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


def journal_profile_audit(
    manuscript: Mapping[str, Any], *, journal: str = "angew",
    profile_overrides: Mapping[str, Any] | None = None,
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

    abstract = str(manuscript.get("abstract") or "")
    body = str(manuscript.get("body") or manuscript.get("manuscript_text") or "")
    toc = str(manuscript.get("toc_text") or "")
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
    parser.add_argument("--output", help="Optional UTF-8 JSON report path")
    args = parser.parse_args(argv)
    try:
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        report = journal_profile_audit(payload, journal=args.journal)
        rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
        if args.output:
            Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        else:
            _safe_print(report)
        return 0 if report["status"] == "PASS" else 1
    except Exception as exc:
        _safe_print({"status": "FAIL", "error": str(exc)})
        return 1
