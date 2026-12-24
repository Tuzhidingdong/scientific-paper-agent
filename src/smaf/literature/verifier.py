"""Fail-closed bibliography verification against canonical DOI metadata."""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from html import unescape
from pathlib import Path
from typing import Any

from .canonical import fetch_canonical_record, normalize_and_deduplicate_dois
from .clients import LiteratureClient, LiteratureHTTPError


DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+\b", re.I)


def _text(value: Any) -> str:
    if isinstance(value, list):
        return str(value[0]) if value else ""
    if value is None:
        return ""
    return str(value)


def _normalise(value: Any) -> str:
    raw = unescape(_text(value))
    raw = re.sub(r"<[^>]*>", "", raw)
    raw = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", raw)).strip()
    return raw


def _comparison(value: Any) -> str:
    return _normalise(value).replace("\u00a0", " ")


def _surname(author: Any) -> str:
    if isinstance(author, dict):
        return _normalise(author.get("family") or author.get("name") or "").casefold().strip(" .")
    value = _normalise(author)
    if not value:
        return ""
    if "," in value:
        value = value.split(",", 1)[0]
    else:
        parts = value.split()
        if len(parts) >= 2 and re.fullmatch(r"[A-Z]\.?", parts[-1], re.I):
            value = parts[-2]
        elif parts:
            value = parts[-1]
    return value.casefold().strip(" .")


def _author_items(value: Any) -> tuple[list[str], bool]:
    """Return ordered surnames and whether a standard et-al truncation was used."""
    if isinstance(value, list):
        return [_surname(item) for item in value if _surname(item)], False
    raw = _normalise(value)
    truncated = bool(re.search(r"\bet\s+al\.?", raw, re.I))
    raw = re.sub(r"\bet\s+al\.?", "", raw, flags=re.I).strip(" ,;")
    if not raw:
        return [], truncated
    if ";" in raw:
        chunks = [part.strip() for part in raw.split(";") if part.strip()]
    elif re.search(r"\s+(?:&|and)\s+", raw):
        chunks = re.split(r"\s+(?:&|and)\s+", raw)
    else:
        # Accommodate "Smith, J., Jones, A." without splitting family/given pairs.
        chunks = re.split(r",\s+(?=[A-Z][A-Za-z'’-]+,\s)", raw)
        if len(chunks) == 1:
            chunks = [raw]
    return [_surname(item) for item in chunks if _surname(item)], truncated


def _character_diff(expected: str, actual: str) -> dict[str, Any]:
    matcher = difflib.SequenceMatcher(a=expected, b=actual)
    changes = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            changes.append({
                "operation": tag,
                "expected": expected[i1:i2],
                "actual": actual[j1:j2],
                "expected_span": [i1, i2],
                "actual_span": [j1, j2],
            })
    return {
        "expected": expected,
        "actual": actual,
        "character_changes": changes,
        "word_diff": list(difflib.ndiff(expected.split(), actual.split())),
    }


def _get(entry: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in entry and entry[key] not in (None, "", []):
            return entry[key]
    return None


def _year_from_csl(item: dict[str, Any]) -> int | None:
    issued = item.get("issued") or item.get("date") or {}
    parts = issued.get("date-parts") if isinstance(issued, dict) else None
    try:
        return int(parts[0][0]) if parts and parts[0] else None
    except (TypeError, ValueError, IndexError):
        return None


def _verify_metadata(entry: dict[str, Any], canonical: dict[str, Any]) -> list[dict[str, Any]]:
    mismatches = []

    def compare(field: str, supplied: Any, expected: Any, *, required: bool = False) -> None:
        if expected in (None, ""):
            return
        actual = _normalise(supplied)
        wanted = _normalise(expected)
        if not actual and not required:
            # Fields absent from a source may legitimately be absent in a citation.
            return
        if actual.casefold() != wanted.casefold():
            mismatches.append({
                "field": field,
                "expected": wanted,
                "actual": actual or None,
                "reason": "missing" if not actual else "different",
            })

    supplied_year = _get(entry, "year", "publication_year")
    compare("year", supplied_year, canonical.get("year"), required=True)
    supplied_journal = _get(entry, "journal", "container-title", "container_title", "publication")
    journal_expected = canonical.get("journal")
    journal_actual = _normalise(supplied_journal)
    allowed_journals = {
        _normalise(journal_expected).casefold(),
        _normalise(canonical.get("journal_abbrev")).casefold(),
    } - {""}
    if journal_expected and journal_actual.casefold() not in allowed_journals:
        mismatches.append({
            "field": "journal",
            "expected": [journal_expected, canonical.get("journal_abbrev")],
            "actual": journal_actual or None,
            "reason": "missing" if not journal_actual else "different",
        })

    compare("volume", _get(entry, "volume"), canonical.get("volume"), required=True)
    compare("issue", _get(entry, "issue", "number"), canonical.get("issue"), required=True)
    locator = _get(entry, "pages", "page", "article_number", "article-number")
    expected_locator = canonical.get("article_number") or canonical.get("pages")
    compare("pages_or_article_number", locator, expected_locator, required=True)
    return mismatches


def verify_reference(
    entry: dict[str, Any], *, client: LiteratureClient | None = None
) -> dict[str, Any]:
    """Verify one structured reference. Any discrepancy is a hard FAIL."""
    api = client or LiteratureClient()
    candidate = dict(entry or {})
    supplied_doi = _get(candidate, "doi", "DOI", "url")
    supplied_authors = _get(candidate, "authors", "author")
    institutional_author = _get(candidate, "editor", "editors", "organization")
    missing_authors = not supplied_authors and not institutional_author
    doi_match = DOI_RE.search(_text(supplied_doi))
    doi = doi_match.group(0).rstrip(".,);]") if doi_match else ""
    suggested_doi = None
    if not doi:
        title = _normalise(_get(candidate, "title"))
        authors, _ = _author_items(_get(candidate, "authors", "author"))
        if title:
            try:
                matches = api.crossref_search(title, author=authors[0] if authors else None, rows=5)
            except Exception as exc:
                return {
                    "status": "FAIL" if missing_authors else "UNVERIFIED",
                    "error_codes": (
                        ["MISSING_AUTHORS", "UNVERIFIED_NEEDS_REVIEW"]
                        if missing_authors else ["UNVERIFIED_NEEDS_REVIEW"]
                    ),
                    "doi": None,
                    "error": str(exc),
                    "manual_review_required": True,
                    "diff": {},
                    "canonical_fix": None,
                }
            if matches:
                suggested_doi = matches[0].get("DOI")
        return {
            "status": "FAIL",
            "error_codes": (
                ["MISSING_AUTHORS", "MISSING_OR_INVALID_DOI"]
                if missing_authors else ["MISSING_OR_INVALID_DOI"]
            ),
            "doi": None,
            "suggested_doi": suggested_doi,
            "diff": {},
            "canonical_fix": None,
        }

    try:
        canonical = fetch_canonical_record(doi, client=api)
    except LiteratureHTTPError as exc:
        if exc.status == 404:
            return {
                "status": "FAIL",
                "error_codes": (
                    ["MISSING_AUTHORS", "MISSING_OR_INVALID_DOI"]
                    if missing_authors else ["MISSING_OR_INVALID_DOI"]
                ),
                "doi": doi,
                "http_status": exc.status,
                "suspected_hallucination": True,
                "diff": {},
                "canonical_fix": None,
            }
        return {
            "status": "FAIL" if missing_authors else "UNVERIFIED",
            "error_codes": (
                ["MISSING_AUTHORS", "UNVERIFIED_NEEDS_REVIEW"]
                if missing_authors else ["UNVERIFIED_NEEDS_REVIEW"]
            ),
            "doi": doi,
            "http_status": exc.status,
            "manual_review_required": True,
            "diff": {},
            "canonical_fix": None,
        }
    except (ValueError, RuntimeError, OSError) as exc:
        return {
            "status": "FAIL" if missing_authors else "UNVERIFIED",
            "error_codes": (
                ["MISSING_AUTHORS", "UNVERIFIED_NEEDS_REVIEW"]
                if missing_authors else ["UNVERIFIED_NEEDS_REVIEW"]
            ),
            "doi": doi,
            "error": str(exc),
            "manual_review_required": True,
            "diff": {},
            "canonical_fix": None,
        }

    errors: list[str] = ["MISSING_AUTHORS"] if missing_authors else []
    diffs: dict[str, Any] = {}
    identifier_text = " ".join(str(candidate.get(key) or "") for key in ("doi", "DOI", "url", "URL", "repository"))
    preprint_patterns = (
        r"ssrn", r"arxiv", r"chemrxiv", r"biorxiv", r"medrxiv",
        r"10\.2139/ssrn", r"10\.48550/arxiv", r"10\.26434/chemrxiv", r"10\.1101/",
    )
    if any(re.search(pattern, identifier_text, re.I) for pattern in preprint_patterns):
        errors.append("PREPRINT_CONFIRMATION_REQUIRED")
        diffs["preprint_confirmation"] = {
            "required": True,
            "message": "Confirm formal journal publication before treating this repository/preprint identifier as a published reference.",
        }
    supplied_title = _normalise(_get(candidate, "title"))
    canonical_title = _normalise(canonical.get("title"))
    if supplied_title != canonical_title:
        errors.append("TITLE_MISMATCH")
        diffs["title"] = _character_diff(canonical_title, supplied_title)

    supplied_authors, truncated = _author_items(_get(candidate, "authors", "author"))
    canonical_authors = [_surname(author) for author in canonical.get("authors") or []]
    author_ok = False
    if supplied_authors and canonical_authors:
        if truncated:
            prefix_length = len(supplied_authors)
            author_ok = (
                prefix_length >= 3
                and prefix_length < len(canonical_authors)
                and supplied_authors == canonical_authors[:prefix_length]
            )
        else:
            author_ok = supplied_authors == canonical_authors
    if not institutional_author and not missing_authors and not author_ok and (supplied_authors or canonical_authors):
        errors.append("AUTHOR_MISMATCH")
        diffs["authors"] = {
            "expected_surnames_in_order": canonical_authors,
            "actual_surnames_in_order": supplied_authors,
            "et_al_truncation": truncated,
            "expected_count": len(canonical_authors),
            "actual_count": len(supplied_authors),
        }

    metadata_mismatches = _verify_metadata(candidate, canonical)
    if metadata_mismatches:
        errors.append("METADATA_MISMATCH")
        diffs["metadata"] = metadata_mismatches

    if canonical.get("is_retracted"):
        errors.append("RETRACTED")
        diffs["retraction_notice"] = canonical.get("retraction_notice")
    supplied_journal = _get(candidate, "journal", "container-title", "container_title", "publication")
    if canonical.get("is_preprint") and supplied_journal:
        errors.append("PREPRINT_MISMATCH")
        diffs["preprint"] = {
            "canonical_type": canonical.get("type"),
            "supplied_journal": supplied_journal,
        }

    return {
        "status": "FAIL" if errors else "PASS",
        "error_codes": list(dict.fromkeys(errors)),
        "doi": doi,
        "year_source": canonical.get("year_source"),
        "diff": diffs,
        "canonical_fix": canonical,
    }


def _split_markdown_entries(text: str) -> list[str]:
    section_match = re.search(r"(?im)^#{1,6}\s*(?:references|bibliography)\s*$", text)
    if section_match:
        text = text[section_match.end():]
        next_heading = re.search(r"(?m)^#{1,6}\s+\S", text)
        if next_heading:
            text = text[:next_heading.start()]
    starts = list(re.finditer(r"(?m)^\s*(?:\[\d+\]|\d+[.)])\s+", text))
    if starts:
        entries = []
        for index, match in enumerate(starts):
            end = starts[index + 1].start() if index + 1 < len(starts) else len(text)
            entries.append(text[match.start():end].strip())
        return [entry for entry in entries if entry]
    return [chunk.strip() for chunk in re.split(r"\n\s*\n", text) if chunk.strip()]


def _markdown_to_entry(block: str, canonical: dict[str, Any] | None = None) -> dict[str, Any]:
    doi_match = DOI_RE.search(block)
    doi = doi_match.group(0).rstrip(".,);]") if doi_match else ""
    clean = re.sub(r"https?://doi\.org/\S+", "", block, flags=re.I)
    clean = DOI_RE.sub("", clean).strip()
    clean = re.sub(r"^\s*(?:\[\d+\]|\d+[.)])\s*", "", clean)
    year_matches = list(re.finditer(r"(?<!\d)\(((?:1[6-9]\d{2}|20\d{2}))\)", clean))
    year = int(year_matches[-1].group(1)) if year_matches else None
    journal_name = ""
    volume = issue = locator = None
    title = ""
    author_text = ""

    if canonical:
        labels = [canonical.get("journal_abbrev") or "", canonical.get("journal") or ""]
        labels = sorted({x for x in labels if x}, key=len, reverse=True)
        lowered = clean.casefold()
        positions = [(lowered.rfind(label.casefold()), label) for label in labels if lowered.rfind(label.casefold()) >= 0]
        if positions:
            pos, journal_name = max(positions, key=lambda item: item[0])
            prefix = clean[:pos].strip()
            suffix = clean[pos + len(journal_name):].strip(" .")
            number_suffix = suffix
            acs_year_match = re.match(r"(?<!\d)((?:1[6-9]\d{2}|20\d{2}))\s*,", suffix)
            if year is None and acs_year_match:
                year = int(acs_year_match.group(1))
                number_suffix = suffix[acs_year_match.end():].lstrip()
            number_match = re.search(
                r"(?P<volume>\d+)(?:\s*\((?P<issue>[^)]+)\))?(?:,\s*(?P<locator>[\w–-]+))?",
                number_suffix,
            )
            if number_match:
                volume = number_match.group("volume")
                issue = number_match.group("issue")
                locator = number_match.group("locator")
            separators = list(re.finditer(r"\.\s+(?=[A-Z])", prefix))
            if separators:
                split = separators[-1]
                author_text = prefix[:split.start()].strip()
                title = prefix[split.end():].strip().rstrip(".")
            else:
                title = prefix
    if not title:
        # Generic fallback for journal abbreviations absent from canonical metadata.
        tail = re.search(r"\.\s+(.+?)\s+\d+(?:\([^)]+\))?,\s*[\w–-]+\s*\(\d{4}\)", clean)
        prefix = clean[:tail.start()] if tail else clean
        separators = list(re.finditer(r"\.\s+(?=[A-Z])", prefix))
        if separators:
            split = separators[-1]
            author_text = prefix[:split.start()].strip()
            title = prefix[split.end():].strip().rstrip(".")
        else:
            title = prefix.strip()
    authors, _ = _author_items(author_text)
    if canonical and not authors and canonical.get("authors"):
        # Preserve visibly supplied author text; do not replace it with the source.
        authors = []
    result: dict[str, Any] = {"doi": doi, "title": title, "authors": author_text}
    if year:
        result["year"] = year
    if journal_name:
        result["journal"] = journal_name
    if volume:
        result["volume"] = volume
    if issue:
        result["issue"] = issue
    if locator:
        result["pages"] = locator
    return result


def _bibtex_entries(text: str) -> list[dict[str, Any]]:
    entries = []
    for match in re.finditer(r"@\w+\s*\{\s*[^,]+,(.*?)\n\s*\}", text, re.S):
        body = match.group(1)
        fields: dict[str, Any] = {}
        for field_match in re.finditer(
            r"(?im)^\s*([A-Za-z]+)\s*=\s*[\{\"](.+?)[\}\"]\s*,?\s*$", body
        ):
            fields[field_match.group(1).lower()] = field_match.group(2).strip()
        if fields:
            entries.append({
                "doi": fields.get("doi"),
                "title": fields.get("title"),
                "authors": fields.get("author", "").replace(" and ", "; "),
                "editor": fields.get("editor"),
                "organization": fields.get("organization"),
                "journal": fields.get("journal"),
                "year": int(fields["year"]) if fields.get("year", "").isdigit() else None,
                "volume": fields.get("volume"),
                "issue": fields.get("number"),
                "pages": fields.get("pages"),
            })
    return entries


def _csl_entries(payload: Any) -> list[dict[str, Any]]:
    records = payload if isinstance(payload, list) else [payload]
    entries = []
    for item in records:
        if not isinstance(item, dict):
            continue
        entries.append({
            "doi": item.get("DOI") or item.get("doi"),
            "title": _text(item.get("title")),
            "authors": item.get("author") or item.get("authors") or [],
            "editor": item.get("editor"),
            "organization": item.get("organization"),
            "journal": _text(item.get("container-title") or item.get("journal")),
            "year": _year_from_csl(item),
            "volume": item.get("volume"),
            "issue": item.get("issue"),
            "pages": item.get("page") or item.get("pages"),
            "article_number": item.get("article-number"),
        })
    return entries


def _duplicate_reference_pairs(entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[int, int]]:
    """Find repeated DOI/translated-edition aliases and normalized exact titles."""
    normalized = normalize_and_deduplicate_dois(entries)
    doi_mapping = normalized.get("mapping", {})
    seen_dois: dict[str, int] = {}
    seen_titles: dict[str, int] = {}
    pairs: list[dict[str, Any]] = []
    duplicate_indexes: dict[int, int] = {}

    for index, entry in enumerate(entries):
        raw_doi = _get(entry, "doi", "DOI", "url")
        doi_match = DOI_RE.search(_text(raw_doi))
        doi_key = ""
        if doi_match:
            doi = doi_match.group(0).rstrip(".,);]").casefold()
            doi_key = doi_mapping.get(doi, doi)
            doi_key = re.sub(
                r"^10\.1002/(?:ange|anie)\.",
                "10.1002/wiley-bilingual.", doi_key, flags=re.I,
            )
        title = _normalise(_get(entry, "title"))
        title_key = re.sub(r"[^\w]+", " ", title.casefold(), flags=re.UNICODE).strip()

        prior_index = None
        reason = None
        if doi_key and doi_key in seen_dois:
            prior_index, reason = seen_dois[doi_key], "doi"
        elif title_key and title_key in seen_titles:
            prior_index, reason = seen_titles[title_key], "normalized_title"

        if prior_index is not None:
            duplicate_indexes[index] = prior_index
            pairs.append({
                "reference_numbers": [prior_index + 1, index + 1],
                "reason": reason,
                "doi": doi_key or None,
                "title": title or None,
            })
        else:
            if doi_key:
                seen_dois[doi_key] = index
            if title_key:
                seen_titles[title_key] = index
    return pairs, duplicate_indexes


def verify_bibliography(
    source_path_or_text: str | Path, *, fmt: str = "auto", client: LiteratureClient | None = None
) -> dict[str, Any]:
    """Parse Markdown, BibTeX or CSL-JSON and return a machine-readable audit."""
    api = client or LiteratureClient()
    source = None
    if isinstance(source_path_or_text, Path):
        source = source_path_or_text
    elif isinstance(source_path_or_text, str) and chr(10) not in source_path_or_text and chr(13) not in source_path_or_text and len(source_path_or_text) < 240:
        candidate = Path(source_path_or_text)
        try:
            if candidate.is_file():
                source = candidate
        except OSError:
            source = None
    if source is not None:
        text = source.read_text(encoding="utf-8")
        suffix = source.suffix.lower()
    else:
        text = str(source_path_or_text)
        suffix = ""
    selected_format = fmt.lower()
    if selected_format == "auto":
        stripped = text.lstrip()
        if suffix in {".bib", ".bibtex"} or stripped.startswith("@"):
            selected_format = "bibtex"
        elif suffix in {".json", ".csl"} or stripped.startswith("{") or stripped.startswith("["):
            selected_format = "csl-json"
        else:
            selected_format = "markdown"

    if selected_format in {"csl", "csl-json", "json"}:
        try:
            entries = _csl_entries(json.loads(text))
        except json.JSONDecodeError as exc:
            return {"status": "FAIL", "format": "csl-json", "items": [], "summary": {
                "total": 0, "passed": 0, "failed": 1, "retracted": 0,
                "unverified": 0, "duplicates": 0,
                "parse_error": str(exc),
            }}
    elif selected_format in {"bib", "bibtex"}:
        entries = _bibtex_entries(text)
        selected_format = "bibtex"
    elif selected_format in {"md", "markdown", "auto"}:
        entries = []
        for block in _split_markdown_entries(text):
            doi_match = DOI_RE.search(block)
            pre_record = None
            if doi_match:
                try:
                    pre_record = fetch_canonical_record(doi_match.group(0).rstrip(".,);]"), client=api)
                except Exception:
                    pre_record = None
            entries.append(_markdown_to_entry(block, pre_record))
        selected_format = "markdown"
    else:
        raise ValueError("fmt must be auto, markdown, bibtex or csl-json")

    if not entries:
        return {
            "status": "FAIL",
            "format": selected_format,
            "error_codes": ["EMPTY_BIBLIOGRAPHY"],
            "items": [],
            "summary": {
                "total": 0,
                "passed": 0,
                "failed": 1,
                "retracted": 0,
                "unverified": 0,
                "duplicates": 0,
                "parse_error": "No bibliography entries were parsed.",
            },
        }

    duplicate_pairs, duplicate_indexes = _duplicate_reference_pairs(entries)
    audits: list[dict[str, Any]] = []
    for index, entry in enumerate(entries):
        if index in duplicate_indexes:
            doi_match = DOI_RE.search(_text(_get(entry, "doi", "DOI", "url")))
            audits.append({
                "status": "FAIL",
                "error_codes": ["DUPLICATE_REFERENCE"],
                "doi": doi_match.group(0).rstrip(".,);]") if doi_match else None,
                "duplicate_of": duplicate_indexes[index] + 1,
                "diff": {},
                "canonical_fix": None,
            })
        else:
            audits.append(verify_reference(entry, client=api))
    failed = sum(item.get("status") != "PASS" for item in audits)
    retracted = sum("RETRACTED" in item.get("error_codes", []) for item in audits)
    unverified = sum(item.get("status") == "UNVERIFIED" for item in audits)
    return {
        "status": "FAIL" if failed or unverified or duplicate_indexes else "PASS",
        "format": selected_format,
        "items": audits,
        "duplicate_pairs": duplicate_pairs,
        "error_codes": sorted({
            code for item in audits for code in item.get("error_codes", [])
        }),
        "summary": {
            "total": len(audits),
            "passed": sum(item.get("status") == "PASS" for item in audits),
            "failed": failed,
            "retracted": retracted,
            "unverified": unverified,
            "duplicates": len(duplicate_indexes),
        },
    }
