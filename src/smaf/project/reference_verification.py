"""Optional Crossref DOI metadata checks for immutable SMAF References."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from smaf.project.dependencies import DependencyGraph
from smaf.project.records import (
    ManuscriptRecordError,
    _validate_record,
    verify_registered_manuscript_records,
)

TOOL_VERSION = "0.1.0"
CACHE_TTL_DAYS = 30
CACHE_TTL_SECONDS = CACHE_TTL_DAYS * 86400
CROSSREF_BASE_URL = "https://api.crossref.org/works"
USER_AGENT = "SMAF-reference-verifier/0.1 (https://github.com/Tuzhidingdong/scientific-paper-agent)"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _doi_key(value: str) -> str:
    value = value.strip()
    value = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", value, flags=re.IGNORECASE)
    return value.casefold()


def _normalise(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return "".join(character for character in text if character.isalnum())


def _first(value: Any) -> str | None:
    if isinstance(value, list):
        value = value[0] if value else None
    return value.strip() if isinstance(value, str) and value.strip() else None


def _year(message: dict[str, Any]) -> str | None:
    for key in ("published-print", "published-online", "published", "issued", "created"):
        date = message.get(key)
        parts = date.get("date-parts") if isinstance(date, dict) else None
        if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
            try:
                return str(int(parts[0][0]))
            except (TypeError, ValueError):
                pass
    return None


def _metadata(message: dict[str, Any]) -> dict[str, Any]:
    authors: list[str] = []
    for author in message.get("author", []) if isinstance(message.get("author"), list) else []:
        if isinstance(author, dict):
            family = author.get("family") or author.get("name")
            if isinstance(family, str) and family.strip():
                authors.append(family.strip())
    return {
        "doi": _first(message.get("DOI")),
        "title": _first(message.get("title")),
        "authors": authors,
        "container_title": _first(message.get("container-title")),
        "year": _year(message),
        "volume": _first(message.get("volume")),
        "issue": _first(message.get("issue")),
        "pages": _first(message.get("page")) or _first(message.get("article-number")),
        "type": _first(message.get("type")),
    }


def _update_notices(message: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract Crossref/Retraction Watch post-publication update notices."""
    notices = message.get("update-to", [])
    if not isinstance(notices, list):
        return []
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for item in notices:
        if not isinstance(item, dict):
            continue
        doi = _first(item.get("DOI"))
        update_type = _first(item.get("type"))
        source = _first(item.get("source"))
        if not doi or not update_type:
            continue
        key = (_doi_key(doi), update_type.casefold(), (source or "").casefold())
        if key in seen:
            continue
        seen.add(key)
        updated = item.get("updated")
        date_time = _first(updated.get("date-time")) if isinstance(updated, dict) else None
        result.append({
            "doi": doi,
            "type": update_type.casefold().replace("-", "_"),
            "label": _first(item.get("label")),
            "source": source,
            "updated_at": date_time,
            "record_id": item.get("record-id") if isinstance(item.get("record-id"), int) else None,
        })
    return result


def _update_status(notices: list[dict[str, Any]]) -> str:
    types = {item["type"] for item in notices}
    if "retraction" in types:
        return "retraction_notice_found"
    if "partial_retraction" in types:
        return "partial_retraction_notice_found"
    if "expression_of_concern" in types:
        return "expression_of_concern_found"
    if types & {"correction", "corrigendum", "erratum", "addendum", "clarification"}:
        return "correction_notice_found"
    if types & {"withdrawal", "removal"}:
        return "withdrawal_notice_found"
    if notices:
        return "other_update_found"
    return "no_update_recorded"


def _author_families(author: Any) -> set[str]:
    if not isinstance(author, str) or not author.strip():
        return set()
    if "," in author:
        candidates = [author.split(",", 1)[0]]
    else:
        tokens = re.findall(r"[^\W\d_]+", author, flags=re.UNICODE)
        tokens = [token for token in tokens if token.casefold() not in {"et", "al", "and"}]
        candidates = [tokens[0], tokens[-1]] if tokens else []
    return {_normalise(value) for value in candidates if len(_normalise(value)) > 1}


def _field(field: str, supplied: Any, crossref: Any, normalise: Callable[[Any], str] = _normalise) -> dict[str, Any]:
    if supplied is None or (isinstance(supplied, str) and not supplied.strip()):
        result = "not_supplied"
    elif crossref is None or (isinstance(crossref, str) and not crossref.strip()):
        result = "missing_from_crossref"
    else:
        result = "matched" if normalise(supplied) == normalise(crossref) else "mismatch"
    return {
        "field": field,
        "supplied": None if supplied is None else str(supplied),
        "crossref": None if crossref is None else str(crossref),
        "result": result,
    }


def _authors_field(supplied: Any, crossref_authors: list[str]) -> dict[str, Any]:
    if not isinstance(supplied, list) or not supplied:
        result = "not_supplied"
    elif not crossref_authors:
        result = "missing_from_crossref"
    else:
        crossref_names = {_normalise(value) for value in crossref_authors}
        supplied_families = [_author_families(str(value)) for value in supplied]
        result = (
            "matched"
            if supplied_families and all(bool(families & crossref_names) for families in supplied_families)
            else "mismatch"
        )
    return {
        "field": "authors",
        "supplied": "; ".join(str(value) for value in supplied) if isinstance(supplied, list) else None,
        "crossref": "; ".join(crossref_authors) if crossref_authors else None,
        "result": result,
    }


def _request(doi: str, *, mailto: str | None, timeout: int) -> tuple[int | None, dict[str, Any], str | None]:
    url = f"{CROSSREF_BASE_URL}/{quote(doi.strip(), safe='/')}"
    if mailto:
        url += "?" + urlencode({"mailto": mailto})
    user_agent = USER_AGENT + (f" mailto:{mailto}" if mailto else "")
    request = Request(url, headers={"Accept": "application/json", "User-Agent": user_agent})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return response.status, payload if isinstance(payload, dict) else {}, None
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = {}
        return exc.code, payload if isinstance(payload, dict) else {}, str(exc)
    except (URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, {}, str(exc)


class CrossrefMetadataVerifier:
    """Sequential Crossref lookup with local 30-day response caching."""

    def __init__(
        self,
        project_root: str | Path,
        *,
        mailto: str | None = None,
        refresh: bool = False,
        timeout: int = 20,
        request_interval_seconds: float = 0.25,
        fetcher: Callable[..., tuple[int | None, dict[str, Any], str | None]] | None = None,
    ) -> None:
        self.root = Path(project_root).expanduser().resolve()
        self.cache_dir = self.root / "data" / "cache" / "crossref"
        self.mailto = mailto.strip() if isinstance(mailto, str) and mailto.strip() else None
        self.refresh = refresh
        self.timeout = timeout
        self.interval = max(0.0, request_interval_seconds)
        self.fetcher = fetcher or _request
        self.last_request: float | None = None

    def _cache_file(self, doi: str) -> Path:
        digest = hashlib.sha256(_doi_key(doi).encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _assert_cache_path_safe(self) -> None:
        for directory in (self.root / "data", self.root / "data" / "cache", self.cache_dir):
            if directory.is_symlink():
                raise ManuscriptRecordError(
                    f"Crossref cache path component must not be a symlink: {directory}"
                )

    def _read_cache(self, doi: str) -> tuple[int, dict[str, Any], str] | None:
        if self.refresh:
            return None
        self._assert_cache_path_safe()
        path = self._cache_file(doi)
        if path.is_symlink():
            raise ManuscriptRecordError(f"Crossref cache file must not be a symlink: {path.name}")
        if not path.is_file():
            return None
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            fetched = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
            age = (_now() - fetched).total_seconds()
            if age < CACHE_TTL_SECONDS and isinstance(item["http_status"], int) and isinstance(item["payload"], dict):
                return item["http_status"], item["payload"], item["fetched_at"]
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            return None
        return None

    def _write_cache(self, doi: str, status: int, payload: dict[str, Any]) -> str:
        self._assert_cache_path_safe()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path = self._cache_file(doi)
        temporary = path.with_suffix(".tmp")
        if path.is_symlink() or temporary.is_symlink():
            raise ManuscriptRecordError("Crossref cache files must not be symlinks")
        fetched_at = _iso(_now())
        temporary.write_text(json.dumps({
            "schema_version": "1.0",
            "doi": _doi_key(doi),
            "fetched_at": fetched_at,
            "http_status": status,
            "payload": payload,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
        return fetched_at

    def _lookup(self, doi: str) -> tuple[int | None, dict[str, Any], str, str | None, str | None]:
        cached = self._read_cache(doi)
        if cached:
            return cached[0], cached[1], "cache", None, cached[2]
        if self.last_request is not None and self.interval:
            elapsed = time.monotonic() - self.last_request
            if elapsed < self.interval:
                time.sleep(self.interval - elapsed)
        self.last_request = time.monotonic()
        status, payload, error = self.fetcher(doi, mailto=self.mailto, timeout=self.timeout)
        fetched_at = _iso(_now())
        if status in {200, 404} and isinstance(payload, dict):
            fetched_at = self._write_cache(doi, status, payload)
        return status, payload if isinstance(payload, dict) else {}, "network", error, fetched_at

    @staticmethod
    def _compare(record: dict[str, Any], metadata: dict[str, Any]) -> list[dict[str, Any]]:
        checks = [
            _field("doi", record.get("doi"), metadata.get("doi"), _doi_key),
            _field("title", record.get("title"), metadata.get("title")),
            _field("year", str(record.get("year"))[:4] if record.get("year") else None,
                   metadata.get("year"), lambda value: str(value)[:4]),
            _field("container_title", record.get("container_title"), metadata.get("container_title")),
            _field("volume", record.get("volume"), metadata.get("volume")),
            _field("issue", record.get("issue"), metadata.get("issue")),
            _field("pages", record.get("pages"), metadata.get("pages")),
            _authors_field(record.get("authors"), metadata.get("authors", [])),
        ]
        return checks

    def verify_one(self, record: dict[str, Any]) -> dict[str, Any]:
        doi = record.get("doi")
        base = {
            "reference_id": record.get("reference_id"),
            "citation_key": record.get("citation_key"),
            "doi": doi,
            "http_status": None,
            "source_url": None,
            "retrieved_at": None,
            "crossref_metadata": None,
            "field_checks": [],
            "update_notices": [],
            "update_status": "not_checked",
        }
        if not isinstance(doi, str) or not doi.strip():
            return {
                **base, "outcome": "not_checked_no_doi", "lookup_source": "not_attempted",
                "message": "No DOI is supplied; verify manually against the original source or publisher record.",
            }
        source_url = f"{CROSSREF_BASE_URL}/{quote(doi.strip(), safe='/')}"
        status, payload, source, error, retrieved = self._lookup(doi)
        common = {
            **base, "http_status": status, "source_url": source_url,
            "retrieved_at": retrieved, "lookup_source": source,
        }
        if status == 404:
            return {
                **common, "outcome": "doi_not_found_in_crossref",
                "message": "Crossref returned no work record. This does not establish that the DOI is invalid or absent from another registration agency.",
            }
        if status == 429:
            return {**common, "outcome": "rate_limited", "message": "Crossref returned HTTP 429; retry later."}
        if status != 200:
            return {
                **common, "outcome": "lookup_error",
                "message": error or f"Crossref returned HTTP {status}.",
            }
        message = payload.get("message")
        if not isinstance(message, dict):
            return {
                **common, "outcome": "malformed_response",
                "message": "Crossref returned HTTP 200 without a valid message object.",
            }
        metadata = _metadata(message)
        notices = _update_notices(message)
        update_status = _update_status(notices)
        checks = self._compare(record, metadata)
        results = {item["result"] for item in checks}
        title_result = next(item["result"] for item in checks if item["field"] == "title")
        year_result = next(item["result"] for item in checks if item["field"] == "year")
        if "mismatch" in results:
            outcome = "metadata_mismatch"
            note = "One or more supplied fields disagree with Crossref metadata; resolve this manually and do not auto-correct the immutable Reference."
        elif title_result == "matched" and year_result == "matched":
            outcome = "metadata_consistent"
            note = "Supplied title/year match Crossref. Review field-level results and the original source."
        else:
            outcome = "metadata_partial"
            note = "The DOI resolves in Crossref but title/year coverage is incomplete; manual verification remains necessary."
        if update_status == "no_update_recorded":
            note += " No update notice is present in this Crossref response; this is not proof that no correction or retraction exists elsewhere."
        elif update_status in {
            "retraction_notice_found", "partial_retraction_notice_found",
            "expression_of_concern_found", "withdrawal_notice_found",
        }:
            note += f" IMPORTANT: Crossref reports {update_status}; inspect the linked notice and original source before relying on this work."
        elif update_status == "correction_notice_found":
            note += " Crossref reports a correction/update notice; inspect the linked notice to determine its effect on the cited statement."
        return {
            **common, "outcome": outcome, "crossref_metadata": metadata,
            "field_checks": checks, "update_notices": notices,
            "update_status": update_status, "message": note,
        }

    def verify_records(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "tool_version": TOOL_VERSION,
            "resolver": "Crossref REST API",
            "checked_at": _iso(_now()),
            "cache_ttl_days": CACHE_TTL_DAYS,
            "records_checked": len(records),
            "results": [self.verify_one(record) for record in records],
        }


def load_reference_records(project_root: str | Path, reference_ids: list[str] | None = None) -> list[dict[str, Any]]:
    root = Path(project_root).expanduser().resolve(strict=True)
    directory = root / "data" / "registry" / "manuscript_records" / "references"
    if directory.is_symlink():
        raise ManuscriptRecordError("Reference record directory must not be a symlink")
    if not directory.is_dir():
        raise ManuscriptRecordError("No registered Reference records exist in this project")
    records = []
    for path in sorted(directory.glob("REF-*.json")):
        if path.is_symlink():
            raise ManuscriptRecordError(f"Reference record must not be a symlink: {path.name}")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManuscriptRecordError(f"Cannot read Reference record {path.name}: {exc}") from exc
        if not isinstance(record, dict):
            raise ManuscriptRecordError(f"Reference record must be an object: {path.name}")
        _validate_record("reference", record)
        if record.get("reference_id") != path.stem:
            raise ManuscriptRecordError(f"Reference record filename/ID mismatch: {path.name}")
        records.append(record)
    if reference_ids:
        by_id = {record["reference_id"]: record for record in records}
        missing = sorted(set(reference_ids) - set(by_id))
        if missing:
            raise ManuscriptRecordError(f"Unknown Reference ID(s): {', '.join(missing)}")
        records = [by_id[reference_id] for reference_id in reference_ids]
    if not records:
        raise ManuscriptRecordError("No Reference records selected for verification")
    graph = DependencyGraph(root)
    verify_registered_manuscript_records(
        root,
        node_records={node["node_id"]: node for node in graph.list_nodes()},
        relevant_node_ids={record["reference_id"] for record in records},
        active_edges=graph.list_edges(),
    )
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare registered DOI metadata with Crossref without changing Reference records."
    )
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--reference-id", action="append", dest="reference_ids")
    parser.add_argument("--mailto", default=os.environ.get("SMAF_CROSSREF_MAILTO"))
    parser.add_argument("--refresh", action="store_true", help="Ignore the local 30-day response cache.")
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--output", type=Path, help="Report path inside the project; defaults to a timestamped audit file.")
    args = parser.parse_args(argv)
    try:
        root = args.project_root.expanduser().resolve(strict=True)
        records = load_reference_records(root, args.reference_ids)
        report = CrossrefMetadataVerifier(
            root, mailto=args.mailto, refresh=args.refresh, timeout=args.timeout
        ).verify_records(records)
        stamp = _now().strftime("%Y%m%dT%H%M%S%fZ")
        output = args.output if args.output and args.output.is_absolute() else (
            root / args.output if args.output else root / "data" / "audit" / f"reference_verification_{stamp}.json"
        )
        output = output.resolve()
        try:
            output.relative_to(root)
        except ValueError as exc:
            raise ManuscriptRecordError("Reference verification report must remain inside the project") from exc
        if output.exists() and output.is_symlink():
            raise ManuscriptRecordError("Report destination must not be a symlink")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, ManuscriptRecordError) as exc:
        parser.exit(2, f"error: {exc}\n")
    counts: dict[str, int] = {}
    for item in report["results"]:
        counts[item["outcome"]] = counts.get(item["outcome"], 0) + 1
    print(f"Report: {output.relative_to(root)}")
    print(f"Checked: {report['records_checked']} | Outcomes: {json.dumps(counts, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
