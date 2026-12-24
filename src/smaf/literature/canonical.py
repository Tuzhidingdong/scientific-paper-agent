"""Canonical metadata acquisition, immutable registry saving and bibliography rendering."""
from __future__ import annotations

import hashlib
import json
import re
from html import unescape
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .clients import LiteratureClient, LiteratureHTTPError


def _first(value: Any) -> Any:
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _year_with_source(message: dict[str, Any]) -> tuple[int | None, str | None]:
    """Prefer the formal print year; retain the source field for auditability."""
    def read(key: str) -> int | None:
        value = message.get(key) or {}
        parts = value.get("date-parts") if isinstance(value, dict) else None
        try:
            return int(parts[0][0]) if parts and parts[0] else None
        except (TypeError, ValueError, IndexError):
            return None

    year = read("published-print")
    if year:
        return year, "published-print"
    if message.get("volume"):
        year = read("issued")
        if year:
            return year, "issued_volume"
    for key in ("published-online", "published", "issued", "created"):
        year = read(key)
        if year:
            return year, key
    return None, None


def _year(message: dict[str, Any]) -> int | None:
    return _year_with_source(message)[0]


def normalize_and_deduplicate_dois(dois_or_records: Iterable[Any]) -> dict[str, Any]:
    """Normalize DOI aliases and merge Wiley Angew./Anie. translated editions."""
    def extract(item: Any) -> tuple[str, Any]:
        raw = item.get("doi") or item.get("DOI") or item.get("url") or "" if isinstance(item, dict) else item
        doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", str(raw or "").strip(), flags=re.I)
        return doi.rstrip(" .;,").lower(), item

    def identity(doi: str) -> str:
        return re.sub(r"^10\.1002/(?:ange|anie)\.", "10.1002/wiley-bilingual.", doi, flags=re.I)

    groups: dict[str, list[tuple[str, Any]]] = {}
    for item in dois_or_records:
        doi, original = extract(item)
        if doi:
            groups.setdefault(identity(doi), []).append((doi, original))
    retained: list[Any] = []
    mapping: dict[str, str] = {}
    warnings: list[dict[str, Any]] = []
    for members in groups.values():
        canonical_doi, first = members[0]
        retained_item = dict(first) if isinstance(first, dict) else canonical_doi
        if isinstance(retained_item, dict):
            retained_item["doi"] = canonical_doi
            aliases = list(dict.fromkeys(doi for doi, _ in members[1:]))
            if aliases:
                retained_item["alternate_dois"] = aliases
        retained.append(retained_item)
        for doi, _ in members:
            mapping[doi] = canonical_doi
        for duplicate, _ in members[1:]:
            warnings.append({
                "code": "DUPLICATE_DOI_VERSION",
                "canonical_doi": canonical_doi,
                "duplicate_doi": duplicate,
                "message": "Wiley Angew./Anie. translated editions share the same DOI suffix.",
            })
    return {"records": retained, "mapping": mapping, "warnings": warnings}


def _clean_text(value: Any) -> str:
    """Remove residual markup/entities and collapse metadata whitespace."""
    if value is None:
        return ""
    text = unescape(str(value))
    text = re.sub(r"<[^>]*>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _author_records(authors: Any) -> list[dict[str, str]]:
    result = []
    for author in authors or []:
        if not isinstance(author, dict):
            continue
        given = _clean_text(author.get("given"))
        family = _clean_text(author.get("family"))
        literal = _clean_text(author.get("literal") or author.get("organization"))
        name = _clean_text(author.get("name") or literal or " ".join(
            x for x in (given, family) if x
        ))
        item = {"given": given, "family": family, "name": name}
        if literal:
            item["literal"] = literal
        if any(item.values()):
            result.append(item)
    return result


def _is_retracted(message: dict[str, Any], openalex: dict[str, Any]) -> tuple[bool, str | None]:
    if openalex.get("is_retracted") is True:
        return True, "OpenAlex is_retracted=true"
    notices = []
    for item in message.get("update-to") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("type") or "").lower() in {
            "retraction", "retracted", "is-retracted-by", "retraction-notice"
        }:
            notices.append(item.get("DOI") or item.get("doi") or item.get("id") or "Crossref update-to")
    relation = message.get("relation") or {}
    for relation_type, related in relation.items():
        if "retract" in relation_type.lower():
            for item in (related if isinstance(related, list) else [related]):
                if isinstance(item, dict):
                    notices.append(item.get("id") or item.get("DOI") or relation_type)
                else:
                    notices.append(str(item) or relation_type)
    if notices:
        return True, "; ".join(str(x) for x in notices)
    return False, None


def fetch_canonical_record(doi: str, *, client: LiteratureClient | None = None) -> dict[str, Any]:
    """Fetch and lock a normalized record against Crossref/CSL-JSON and OpenAlex."""
    clean_doi = str(doi or "").strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/")
    if not clean_doi or not re.match(r"^10\.\d{4,9}/\S+$", clean_doi, re.I):
        raise ValueError(f"Invalid DOI syntax: {doi!r}")
    api = client or LiteratureClient()
    crossref: dict[str, Any] = {}
    csl: dict[str, Any] = {}
    try:
        crossref = api.crossref_work(clean_doi)
    except LiteratureHTTPError as exc:
        if exc.status != 404:
            raise
    if not crossref:
        try:
            csl = api.doi_content_negotiation(clean_doi, timeout=8.0, retries=1)
        except LiteratureHTTPError:
            raise
        if not csl:
            raise LiteratureHTTPError(404, f"https://doi.org/{clean_doi}", "DOI not found")
        crossref = {
            "DOI": csl.get("DOI") or clean_doi,
            "title": csl.get("title") or [],
            "author": csl.get("author") or [],
            "editor": csl.get("editor") or [],
            "organization": csl.get("organization"),
            "container-title": csl.get("container-title") or [],
            "short-container-title": csl.get("short-container-title") or [],
            "issued": csl.get("issued") or {},
            "volume": csl.get("volume"),
            "issue": csl.get("issue"),
            "page": csl.get("page"),
            "article-number": csl.get("article-number"),
            "type": csl.get("type"),
            "URL": csl.get("URL"),
            "relation": csl.get("relation") or {},
        }
    try:
        openalex = api.openalex_work(clean_doi)
    except (LiteratureHTTPError, RuntimeError, OSError):
        openalex = {}

    title = _clean_text(_first(crossref.get("title")) or _first(csl.get("title")))
    journal = _clean_text(
        _first(crossref.get("container-title")) or _first(csl.get("container-title"))
    )
    journal_abbrev = _clean_text(
        _first(crossref.get("short-container-title"))
        or _first(csl.get("short-container-title"))
        or journal
    )
    authors = _author_records(crossref.get("author") or csl.get("author"))
    editors = _author_records(crossref.get("editor") or csl.get("editor"))
    organization = _clean_text(crossref.get("organization") or csl.get("organization"))
    pages = str(crossref.get("page") or csl.get("page") or "").strip() or None
    article_number = str(
        crossref.get("article-number") or csl.get("article-number") or ""
    ).strip() or None
    if not article_number and pages and re.fullmatch(r"[A-Za-z]?\d{5,}", pages):
        article_number, pages = pages, None
    is_retracted, retraction_notice = _is_retracted(crossref, openalex)
    openalex_type = str(openalex.get("type") or "").lower()
    crossref_type = str(crossref.get("type") or "").lower()
    csl_type = str(csl.get("type") or "").lower()
    work_type = openalex_type or crossref_type or csl_type
    is_preprint = any(
        value in {"preprint", "posted-content"} or "preprint" in value
        for value in (openalex_type, crossref_type, csl_type)
    )
    source_payload = {
        "crossref": crossref,
        "csl": csl,
        "openalex": {
            key: openalex.get(key) for key in ("id", "is_retracted", "type", "primary_location")
            if key in openalex
        },
    }
    source_sha256 = hashlib.sha256(
        json.dumps(source_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    record = {
        "doi": str(crossref.get("DOI") or csl.get("DOI") or clean_doi).lower(),
        "title": title,
        "authors": authors,
        "editors": editors,
        "organization": organization or None,
        "journal": journal,
        "journal_abbrev": journal_abbrev,
        **({"missing_authors": True} if not authors else {}),
        "year": _year_with_source(crossref)[0] or _year_with_source(csl)[0],
        "year_source": _year_with_source(crossref)[1] or ("csl_issued" if _year_with_source(csl)[0] else None),
        "volume": str(crossref.get("volume") or csl.get("volume") or "").strip() or None,
        "issue": str(crossref.get("issue") or csl.get("issue") or "").strip() or None,
        "pages": pages,
        "article_number": article_number,
        "is_retracted": is_retracted,
        "retraction_notice": retraction_notice,
        "is_preprint": is_preprint,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source_sha256": source_sha256,
        "type": work_type,
        "citation_count": openalex.get("cited_by_count"),
        "openalex_id": openalex.get("id"),
    }
    if not record["title"]:
        raise ValueError(f"Authoritative metadata for DOI {clean_doi} has no title")
    return record


def save_canonical_registry(records: Iterable[dict[str, Any]], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    material = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "records": [_clean_record_for_render(record) for record in records],
    }
    target.write_text(json.dumps(material, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def _author_nature(author: dict[str, str]) -> str:
    family = author.get("family") or author.get("name") or ""
    given = author.get("given") or ""
    initials = "".join(part[0] + "." for part in given.replace("-", " ").split() if part)
    return f"{family}, {initials}".strip(", ")


def _author_acs(author: dict[str, str]) -> str:
    family = author.get("family") or author.get("name") or ""
    given = author.get("given") or ""
    initials = " ".join(part[0] + "." for part in given.replace("-", " ").split() if part)
    return f"{family}, {initials}".strip(", ")


def _clean_record_for_render(record: dict[str, Any]) -> dict[str, Any]:
    cleaned = dict(record)
    for field in ("title", "journal", "journal_abbrev", "organization"):
        if field in cleaned:
            cleaned[field] = _clean_text(cleaned[field])
    cleaned["authors"] = _author_records(cleaned.get("authors") or [])
    cleaned["editors"] = _author_records(
        cleaned.get("editors") or cleaned.get("editor") or []
    )
    if not cleaned["authors"]:
        cleaned["missing_authors"] = True
    return cleaned


def _csl_people(people: list[dict[str, str]]) -> list[dict[str, str]]:
    output = []
    for person in people:
        literal = _clean_text(person.get("literal"))
        given = _clean_text(person.get("given"))
        family = _clean_text(person.get("family"))
        name = _clean_text(person.get("name"))
        if literal:
            output.append({"literal": literal})
        elif given or family:
            item = {}
            if given:
                item["given"] = given
            if family:
                item["family"] = family
            output.append(item)
        elif name:
            output.append({"literal": name})
    return output


def _csl_json_record(record: dict[str, Any], index: int) -> dict[str, Any]:
    doi = str(record.get("doi") or "").strip()
    kind = str(record.get("type") or "journal-article").lower()
    type_map = {
        "journal-article": "article-journal",
        "review": "article-journal",
        "review-article": "article-journal",
        "proceedings-article": "paper-conference",
        "book-chapter": "chapter",
        "posted-content": "article",
        # Generic Crossref/OpenAlex "article" is never treated as a preprint
        # without explicit posted-content or a recognised preprint DOI.
        "article": "article-journal",
    }
    doi_key = re.sub(
        r"^https?://(?:dx\.)?doi\.org/",
        "",
        doi,
        flags=re.IGNORECASE,
    ).casefold()
    preprint_prefixes = (
        "10.1101/", "10.26434/", "10.21203/", "10.48550/", "10.31223/",
    )
    is_preprint = kind == "posted-content" or doi_key.startswith(preprint_prefixes)
    has_journal_metadata = any(
        record.get(field) not in (None, "", [], {})
        for field in ("journal", "journal_abbrev", "container-title", "container-title-short", "volume", "issue")
    )
    if is_preprint:
        csl_type = "article"
    elif kind == "journal-article" or (kind == "article" and has_journal_metadata):
        csl_type = "article-journal"
    else:
        csl_type = type_map.get(kind, kind)
    authors = _csl_people(record.get("authors") or [])
    organization = _clean_text(record.get("organization"))
    if not authors and organization:
        authors = [{"literal": organization}]
    item: dict[str, Any] = {
        "id": doi or f"reference-{index}",
        "type": csl_type,
        "title": _clean_text(record.get("title")),
        "author": authors,
        "missing_authors": bool(record.get("missing_authors")),
    }
    editors = _csl_people(record.get("editors") or [])
    if editors:
        item["editor"] = editors
    for source, target in (
        ("journal", "container-title"),
        ("journal_abbrev", "container-title-short"),
        ("volume", "volume"),
        ("issue", "issue"),
        ("pages", "page"),
        ("doi", "DOI"),
    ):
        value = record.get(source)
        if value not in (None, ""):
            item[target] = _clean_text(value)
    if not item.get("container-title") and record.get("container-title"):
        item["container-title"] = _clean_text(record.get("container-title"))
    if not item.get("container-title-short") and record.get("container-title-short"):
        item["container-title-short"] = _clean_text(record.get("container-title-short"))
    if not item.get("page") and record.get("article_number"):
        item["page"] = _clean_text(record["article_number"])
    if record.get("year"):
        item["issued"] = {"date-parts": [[int(record["year"])]]}
    if doi:
        item["URL"] = f"https://doi.org/{doi}"
    return item


def render_bibliography(
    records: Iterable[dict[str, Any]], style: str = "nature"
) -> str:
    """Render bibliography text or CSL-JSON from sanitized canonical records."""
    items = [_clean_record_for_render(record) for record in records]
    style_key = style.lower().replace("-", "").replace("_", "")
    if style_key not in {"nature", "acs", "bibtex", "angew", "jacs", "csljson"}:
        raise ValueError("style must be one of: nature, acs, bibtex, angew, jacs, csl-json")
    if style_key == "csljson":
        return json.dumps(
            [_csl_json_record(record, index) for index, record in enumerate(items, 1)],
            ensure_ascii=False, indent=2,
        )
    rendered = []
    for index, record in enumerate(items, 1):
        authors = record.get("authors") or []
        if style_key == "bibtex":
            key_author = (authors[0].get("family") or "reference") if authors else "reference"
            key = re.sub(r"[^A-Za-z0-9]+", "", key_author) + str(record.get("year") or index)
            values = {
                "author": " and ".join(
                    " ".join(x for x in (a.get("given"), a.get("family")) if x)
                    or a.get("literal") or a.get("name", "") for a in authors
                ) or "[missing authors]",
                "title": record.get("title") or "",
                "journal": record.get("journal") or "",
                "year": record.get("year") or "",
                "volume": record.get("volume") or "",
                "number": record.get("issue") or "",
                "pages": record.get("pages") or record.get("article_number") or "",
                "doi": record.get("doi") or "",
            }
            fields = ",\n".join(
                f"  {field} = {{{value}}}" for field, value in values.items() if value != ""
            )
            rendered.append(f"@article{{{key},\n{fields}\n}}")
            continue
        if style_key == "angew":
            names = "; ".join(_author_nature(a).rstrip(".") for a in authors[:10]) or "[missing authors]"
            if len(authors) > 10:
                names += ", et al."
            journal = record.get("journal_abbrev") or record.get("journal") or ""
            locator = record.get("pages") or record.get("article_number") or ""
            locator = re.sub(r"(?<=\w)-(?=\w)", "–", str(locator))
            parts = [f"[{index}] {names}. {record.get('title', '')}. *{journal}*"]
            if record.get("year"):
                parts.append(f"**{record['year']}**")
            if record.get("volume"):
                parts.append(f"*{record['volume']}*")
            if locator:
                parts.append(locator)
            rendered.append(". ".join(parts) + ".")
            continue
        if style_key == "jacs":
            names = "; ".join(_author_acs(a).rstrip(".") for a in authors) or "[missing authors]"
            journal = record.get("journal_abbrev") or record.get("journal") or ""
            tail = f"*{journal}*"
            if record.get("year"):
                tail += f" **{record['year']}**"
            if record.get("volume"):
                tail += f", *{record['volume']}*"
            locator = record.get("pages") or record.get("article_number")
            if locator:
                locator = re.sub(r"(?<=\w)-(?=\w)", "–", str(locator))
                tail += f", {locator}"
            rendered.append(f"[{index}] {names}. {record.get('title', '')}. {tail}.")
            continue
        if style_key == "acs":
            names = "; ".join(_author_acs(a).rstrip(".") for a in authors) or "[missing authors]"
            journal = record.get("journal_abbrev") or record.get("journal") or ""
            tail = f"{journal} {record.get('year') or ''}"
            if record.get("volume"):
                tail += f", {record['volume']}"
            if record.get("issue"):
                tail += f" ({record['issue']})"
            locator = record.get("pages") or record.get("article_number")
            if locator:
                tail += f", {locator}"
            rendered.append(f"{names}. {record.get('title', '')}. {tail}. https://doi.org/{record.get('doi', '')}")
            continue
        names = "; ".join(_author_nature(a).rstrip(".") for a in authors) or "[missing authors]"
        if len(authors) > 6:
            names = "; ".join(_author_nature(a).rstrip(".") for a in authors[:6]) + ", et al"
        journal = record.get("journal_abbrev") or record.get("journal") or ""
        tail = f"{journal}"
        if record.get("volume"):
            tail += f" {record['volume']}"
            if record.get("issue"):
                tail += f"({record['issue']})"
        locator = record.get("pages") or record.get("article_number")
        if locator:
            tail += f", {locator}"
        if record.get("year"):
            tail += f" ({record['year']})"
        rendered.append(f"{index}. {names}. {record.get('title', '')}. {tail}. https://doi.org/{record.get('doi', '')}")
    return "\n".join(rendered)
