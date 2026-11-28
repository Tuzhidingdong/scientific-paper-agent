"""Low-dependency scholarly discovery and metadata verification.

Tavily is used for web discovery and page extraction. Crossref and OpenAlex
provide scholarly metadata cross-checks. None of these adapters claims that a
paper supports a scientific statement: claim-to-source verification requires
inspection of the cited source and a recorded source location.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


_JSON = dict[str, Any]
JsonRequester = Callable[[str, str, dict[str, str] | None, _JSON | None, int], _JSON]


class LiteratureAPIError(RuntimeError):
    """A safe-to-report provider/API failure."""

    def __init__(self, provider: str, message: str, *, status_code: int | None = None):
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.status_code = status_code


def _request_json(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: _JSON | None = None,
    timeout: int = 30,
) -> _JSON:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request_headers = {"Accept": "application/json", "User-Agent": "SMAF-literature/0.1"}
    request_headers.update(headers or {})
    request = Request(url, data=data, headers=request_headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise LiteratureAPIError("HTTP", "response exceeded the 8 MiB safety limit")
    except HTTPError as exc:
        detail = exc.read(1200).decode("utf-8", errors="replace").strip()
        raise LiteratureAPIError(
            "HTTP", f"request failed with HTTP {exc.code}: {detail[:500]}",
            status_code=exc.code,
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise LiteratureAPIError("HTTP", f"network request failed: {exc}") from exc

    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LiteratureAPIError("HTTP", "provider returned invalid JSON") from exc
    if not isinstance(value, dict):
        raise LiteratureAPIError("HTTP", "provider response was not a JSON object")
    return value


def _normalise_space(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip().casefold()


def _normalise_title(value: str) -> str:
    value = _normalise_space(value)
    return re.sub(r"[^\w\s]", "", value)


def _date_year(value: Any) -> int | None:
    if isinstance(value, dict):
        parts = value.get("date-parts") or value.get("date_parts")
        if parts and parts[0]:
            try:
                return int(parts[0][0])
            except (TypeError, ValueError):
                return None
    if isinstance(value, list) and value:
        try:
            return int(value[0][0])
        except (TypeError, ValueError, IndexError):
            return None
    if isinstance(value, str):
        match = re.search(r"\b(18|19|20|21)\d{2}\b", value)
        if match:
            return int(match.group(0))
    return None


def _crossref_record(message: _JSON) -> _JSON:
    titles = message.get("title") or []
    journals = message.get("container-title") or []
    authors = []
    for author in message.get("author") or []:
        if not isinstance(author, dict):
            continue
        name = " ".join(part for part in (author.get("given"), author.get("family")) if part)
        if name:
            authors.append(name)
    update_types = [
        str(item.get("update-type", "")).casefold()
        for item in (message.get("update-to") or [])
        if isinstance(item, dict)
    ]
    retraction = any("retraction" in item for item in update_types)
    correction = any(any(term in item for term in ("correction", "erratum", "corrigendum")) for item in update_types)
    return {
        "doi": message.get("DOI"),
        "title": titles[0] if titles else None,
        "authors": authors,
        "journal": journals[0] if journals else None,
        "year": _date_year(message.get("published-print") or message.get("published-online") or message.get("issued") or message.get("created")),
        "volume": message.get("volume"),
        "issue": message.get("issue"),
        "page": message.get("page"),
        "article_number": message.get("article-number"),
        "publisher": message.get("publisher"),
        "type": message.get("type"),
        "url": message.get("URL"),
        "is_referenced_by_count": message.get("is-referenced-by-count"),
        "update_records": message.get("update-to") or [],
        "publication_update_signal": "RETRACTION_RECORDED" if retraction else "CORRECTION_RECORDED" if correction else "NO_UPDATE_SIGNAL_IN_CROSSREF_RECORD",
        "metadata_source": "Crossref",
    }


def _openalex_record(work: _JSON) -> _JSON:
    authors = []
    for authorship in work.get("authorships") or []:
        author = (authorship or {}).get("author") or {}
        name = author.get("display_name")
        if name:
            authors.append(name)
    location = work.get("primary_location") or {}
    source = location.get("source") or {}
    open_access = work.get("open_access") or {}
    locations = []
    for item in work.get("locations") or []:
        if not isinstance(item, dict):
            continue
        locations.append({
            "landing_page_url": item.get("landing_page_url"),
            "pdf_url": item.get("pdf_url"),
            "is_oa": item.get("is_oa"),
            "source": ((item.get("source") or {}).get("display_name")),
        })
    biblio = work.get("biblio") or {}
    return {
        "doi": work.get("doi"),
        "title": work.get("title"),
        "authors": authors,
        "journal": source.get("display_name"),
        "year": work.get("publication_year"),
        "volume": biblio.get("volume"),
        "issue": biblio.get("issue"),
        "page": (
            f"{biblio.get('first_page')}-{biblio.get('last_page')}"
            if biblio.get("first_page") and biblio.get("last_page")
            else biblio.get("first_page") or None
        ),
        "article_number": None,
        "publisher": (source.get("host_organization_name") if source else None),
        "type": work.get("type"),
        "url": location.get("landing_page_url") or location.get("pdf_url") or work.get("id"),
        "openalex_id": work.get("id"),
        "is_referenced_by_count": work.get("cited_by_count"),
        "open_access": {
            "is_oa": open_access.get("is_oa"),
            "oa_status": open_access.get("oa_status"),
            "oa_url": open_access.get("oa_url"),
            "any_repository_has_fulltext": open_access.get("any_repository_has_fulltext"),
        },
        "locations": locations,
        "metadata_source": "OpenAlex",
    }


class TavilyClient:
    """Tavily search/extract client; API key is read from TAVILY_API_KEY."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        requester: JsonRequester = _request_json,
        timeout: int = 30,
    ):
        self.api_key = os.getenv("TAVILY_API_KEY") if api_key is None else api_key
        self.requester = requester
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise LiteratureAPIError("Tavily", "TAVILY_API_KEY is not set")
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def search(
        self,
        query: str,
        *,
        max_results: int = 10,
        search_depth: str = "advanced",
        include_domains: list[str] | None = None,
        exclude_domains: list[str] | None = None,
    ) -> list[_JSON]:
        if not query.strip():
            raise ValueError("query must not be empty")
        if not 1 <= max_results <= 20:
            raise ValueError("max_results must be between 1 and 20")
        if search_depth not in {"basic", "advanced"}:
            raise ValueError("search_depth must be basic or advanced")
        payload: _JSON = {
            "query": query,
            "search_depth": search_depth,
            "max_results": max_results,
            "topic": "general",
            "include_answer": False,
            "include_raw_content": False,
            "include_images": False,
            "include_domains": include_domains or [],
            "exclude_domains": exclude_domains or [],
        }
        response = self.requester(
            "https://api.tavily.com/search", "POST", self._headers(), payload, self.timeout
        )
        results = response.get("results")
        if not isinstance(results, list):
            raise LiteratureAPIError("Tavily", "search response has no results array")
        return [
            {
                "title": item.get("title"),
                "url": item.get("url"),
                "content": item.get("content"),
                "published_date": item.get("published_date"),
                "score": item.get("score"),
                "provider": "Tavily",
            }
            for item in results if isinstance(item, dict)
        ]

    def extract(
        self,
        urls: list[str],
        *,
        query: str | None = None,
        extract_depth: str = "advanced",
    ) -> _JSON:
        if not urls or len(urls) > 20:
            raise ValueError("extract requires between 1 and 20 URLs")
        if any(not str(url).startswith(("https://", "http://")) for url in urls):
            raise ValueError("only HTTP(S) URLs can be extracted")
        if extract_depth not in {"basic", "advanced"}:
            raise ValueError("extract_depth must be basic or advanced")
        payload: _JSON = {
            "urls": urls,
            "extract_depth": extract_depth,
            "format": "markdown",
            "include_usage": True,
        }
        if query:
            payload["query"] = query
        response = self.requester(
            "https://api.tavily.com/extract", "POST", self._headers(), payload, self.timeout
        )
        return {
            "results": response.get("results") or [],
            "failed_results": response.get("failed_results") or [],
            "request_id": response.get("request_id"),
            "response_time": response.get("response_time"),
            "provider": "Tavily",
        }


class CrossrefClient:
    """Crossref metadata search and DOI lookup."""

    def __init__(
        self,
        *,
        mailto: str | None = None,
        requester: JsonRequester = _request_json,
        timeout: int = 30,
    ):
        self.mailto = os.getenv("CROSSREF_MAILTO") if mailto is None else mailto
        self.requester = requester
        self.timeout = timeout

    def _url(self, path: str, params: dict[str, Any] | None = None) -> str:
        query = dict(params or {})
        if self.mailto:
            query["mailto"] = self.mailto
        return f"https://api.crossref.org/{path}" + (f"?{urlencode(query)}" if query else "")

    def get_by_doi(self, doi: str) -> _JSON | None:
        clean = doi.strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/")
        clean = clean.removeprefix("doi:")
        if not clean or not re.match(r"^10\.\d{4,9}/\S+$", clean, re.IGNORECASE):
            raise ValueError(f"invalid DOI syntax: {doi!r}")
        try:
            response = self.requester(
                self._url(f"works/{quote(clean, safe='')}"), "GET", None, None, self.timeout
            )
        except LiteratureAPIError as exc:
            if exc.status_code == 404:
                return None
            raise LiteratureAPIError("Crossref", str(exc), status_code=exc.status_code) from exc
        message = response.get("message")
        return _crossref_record(message) if isinstance(message, dict) else None

    def search(self, query: str, *, rows: int = 10) -> list[_JSON]:
        if not query.strip():
            raise ValueError("query must not be empty")
        if not 1 <= rows <= 100:
            raise ValueError("rows must be between 1 and 100")
        response = self.requester(
            self._url("works", {"query.bibliographic": query, "rows": rows}),
            "GET", None, None, self.timeout,
        )
        message = response.get("message") or {}
        items = message.get("items") or []
        return [_crossref_record(item) for item in items if isinstance(item, dict)]


class OpenAlexClient:
    """OpenAlex work discovery and DOI lookup."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        requester: JsonRequester = _request_json,
        timeout: int = 30,
    ):
        self.api_key = os.getenv("OPENALEX_API_KEY") if api_key is None else api_key
        self.requester = requester
        self.timeout = timeout

    def _url(self, path: str, params: dict[str, Any] | None = None) -> str:
        query = dict(params or {})
        if self.api_key:
            query["api_key"] = self.api_key
        return f"https://api.openalex.org/{path}" + (f"?{urlencode(query)}" if query else "")

    def search_works(self, query: str, *, per_page: int = 10) -> list[_JSON]:
        if not query.strip():
            raise ValueError("query must not be empty")
        if not 1 <= per_page <= 100:
            raise ValueError("per_page must be between 1 and 100")
        response = self.requester(
            self._url("works", {"search": query, "per_page": per_page}),
            "GET", None, None, self.timeout,
        )
        results = response.get("results")
        if not isinstance(results, list):
            raise LiteratureAPIError("OpenAlex", "works response has no results array")
        return [_openalex_record(item) for item in results if isinstance(item, dict)]

    def get_by_doi(self, doi: str) -> _JSON | None:
        clean = doi.strip().removeprefix("https://doi.org/").removeprefix("http://doi.org/")
        clean = clean.removeprefix("doi:")
        if not clean or not re.match(r"^10\.\d{4,9}/\S+$", clean, re.IGNORECASE):
            raise ValueError(f"invalid DOI syntax: {doi!r}")
        identifier = quote(f"https://doi.org/{clean}", safe="")
        try:
            response = self.requester(
                self._url(f"works/{identifier}"), "GET", None, None, self.timeout
            )
        except LiteratureAPIError as exc:
            if exc.status_code == 404:
                return None
            raise LiteratureAPIError("OpenAlex", str(exc), status_code=exc.status_code) from exc
        return _openalex_record(response) if response.get("id") else None


@dataclass
class ReferenceVerification:
    verification_status: str
    supplied_reference: _JSON
    matched_metadata: _JSON | None
    metadata_source: str | None
    discrepancies: list[str]
    publication_update_signal: str
    limitations: list[str]
    unverified_fields: list[str] = field(default_factory=list)

    def to_dict(self) -> _JSON:
        return asdict(self)


class ReferenceVerifier:
    """Cross-check supplied bibliography fields against registries.

    A metadata match is not a claim-support audit and is not proof of peer
    review or research quality. Those require inspection of source content.
    """

    def __init__(
        self,
        crossref: CrossrefClient | None = None,
        openalex: OpenAlexClient | None = None,
    ):
        self.crossref = crossref or CrossrefClient()
        self.openalex = openalex or OpenAlexClient()

    def verify(self, reference: _JSON) -> ReferenceVerification:
        if not isinstance(reference, dict):
            raise TypeError("reference must be a JSON object")
        supplied = dict(reference)
        doi = str(supplied.get("doi") or "").strip()
        if not doi:
            title = str(supplied.get("title") or "").strip()
            if not title:
                raise ValueError("provide at least a DOI or a title")
            candidates = self.crossref.search(title, rows=5)
            return ReferenceVerification(
                verification_status="CANDIDATES_FOUND_REQUIRES_EXACT_MATCH" if candidates else "UNVERIFIED_NOT_FOUND",
                supplied_reference=supplied,
                matched_metadata=candidates[0] if candidates else None,
                metadata_source="Crossref" if candidates else None,
                discrepancies=[],
                publication_update_signal="NOT_CHECKED",
                limitations=["Title search returns candidates; it does not establish an exact identity match."],
                unverified_fields=["exact DOI/reference identity", "all supplied author and publication fields"],
            )

        metadata = self.crossref.get_by_doi(doi)
        if metadata is None:
            alternate = self.openalex.get_by_doi(doi)
            if alternate is None:
                return ReferenceVerification(
                    verification_status="UNVERIFIED_NOT_FOUND",
                    supplied_reference=supplied,
                    matched_metadata=None,
                    metadata_source=None,
                    discrepancies=[],
                    publication_update_signal="NOT_CHECKED",
                    limitations=[
                        "No matching Crossref or OpenAlex work was found. This does not prove the DOI is invalid; check its registration agency and publisher record."
                    ],
                )
            return ReferenceVerification(
                verification_status="FOUND_OPENALEX_ONLY",
                supplied_reference=supplied,
                matched_metadata=alternate,
                metadata_source="OpenAlex",
                discrepancies=self._compare(supplied, alternate),
                publication_update_signal="NOT_CHECKED",
                limitations=[
                    "Crossref did not return a record. Verify the DOI registration agency and publisher version before citing.",
                    "OpenAlex metadata alone is not a claim-support or publication-status audit.",
                ],
                unverified_fields=self._unverified(supplied, alternate),
            )

        discrepancies = self._compare(supplied, metadata)
        unverified_fields = self._unverified(supplied, metadata)
        status = "METADATA_MISMATCH" if discrepancies else "PARTIALLY_VERIFIED" if unverified_fields else "METADATA_VERIFIED"
        return ReferenceVerification(
            verification_status=status,
            supplied_reference=supplied,
            matched_metadata=metadata,
            metadata_source="Crossref",
            discrepancies=discrepancies,
            publication_update_signal=metadata.get("publication_update_signal", "NOT_CHECKED"),
            limitations=(
                ["Some supplied bibliography fields could not be cross-checked because the registry record lacks those fields."] if unverified_fields else []
            ) + [
                "Metadata verification does not establish claim support; the cited source passage must be inspected and its location recorded.",
                "No update signal in Crossref is not proof that no correction or retraction exists elsewhere; inspect the publisher record for consequential citations.",
            ],
        )

    @staticmethod
    def _unverified(supplied: _JSON, metadata: _JSON) -> list[str]:
        fields = {
            "title": "title",
            "year": "year",
            "journal": "journal/source",
            "volume": "volume",
            "issue": "issue",
            "page": "page",
            "article_number": "article number",
            "publication_type": "publication type",
        }
        missing = [
            label for key, label in fields.items()
            if supplied.get(key) not in (None, "") and metadata.get(
                "type" if key == "publication_type" else key
            ) in (None, "")
        ]
        supplied_authors = supplied.get("authors") or []
        if supplied_authors and not (metadata.get("authors") or []):
            missing.append("authors")
        return missing

    @staticmethod
    def _compare(supplied: _JSON, metadata: _JSON) -> list[str]:
        discrepancies: list[str] = []
        supplied_doi = str(supplied.get("doi") or "").strip().lower().removeprefix("https://doi.org/").removeprefix("http://doi.org/").removeprefix("doi:")
        registry_doi = str(metadata.get("doi") or "").strip().lower().removeprefix("https://doi.org/").removeprefix("http://doi.org/").removeprefix("doi:")
        if supplied_doi and registry_doi and supplied_doi != registry_doi:
            discrepancies.append(f"DOI mismatch: supplied={supplied_doi!r}; registry={registry_doi!r}")
        expected_title = str(supplied.get("title") or "").strip()
        actual_title = str(metadata.get("title") or "").strip()
        if expected_title and actual_title:
            similarity = SequenceMatcher(
                None, _normalise_title(expected_title), _normalise_title(actual_title)
            ).ratio()
            if similarity < 0.96:
                discrepancies.append(
                    f"title mismatch (similarity {similarity:.2f}): supplied={expected_title!r}; registry={actual_title!r}"
                )
        expected_year = supplied.get("year")
        actual_year = metadata.get("year")
        if expected_year is not None and actual_year is not None:
            try:
                if int(expected_year) != int(actual_year):
                    discrepancies.append(f"year mismatch: supplied={expected_year}; registry={actual_year}")
            except (TypeError, ValueError):
                discrepancies.append("year could not be compared as an integer")
        expected_journal = str(supplied.get("journal") or "").strip()
        actual_journal = str(metadata.get("journal") or "").strip()
        if expected_journal and actual_journal:
            if _normalise_space(expected_journal) != _normalise_space(actual_journal):
                discrepancies.append(
                    f"journal/source mismatch: supplied={expected_journal!r}; registry={actual_journal!r}"
                )
        expected_authors = supplied.get("authors") or []
        actual_authors = metadata.get("authors") or []

        def surname(value: Any) -> str:
            name = str(value or "").strip()
            if "," in name:
                return _normalise_space(name.split(",", 1)[0]).split(" ")[-1]
            parts = _normalise_space(name).split()
            return parts[-1] if parts else ""

        if expected_authors and actual_authors:
            if surname(expected_authors[0]) != surname(actual_authors[0]):
                discrepancies.append(
                    f"first-author surname mismatch: supplied={expected_authors[0]!r}; registry={actual_authors[0]!r}"
                )
            if supplied.get("authors_complete") is True:
                expected_surnames = [surname(item) for item in expected_authors]
                actual_surnames = [surname(item) for item in actual_authors]
                if expected_surnames != actual_surnames:
                    discrepancies.append(
                        "author order/list mismatch: supplied surnames do not match registry order"
                    )

        for field in ("volume", "issue", "page", "article_number"):
            expected_value = supplied.get(field)
            actual_value = metadata.get(field)
            if expected_value not in (None, "") and actual_value not in (None, ""):
                expected_clean = _normalise_space(str(expected_value)).replace("–", "-")
                actual_clean = _normalise_space(str(actual_value)).replace("–", "-")
                if expected_clean != actual_clean:
                    discrepancies.append(
                        f"{field} mismatch: supplied={expected_value!r}; registry={actual_value!r}"
                    )
        expected_type = supplied.get("publication_type")
        actual_type = metadata.get("type")
        if expected_type and actual_type and _normalise_space(str(expected_type)) != _normalise_space(str(actual_type)):
            discrepancies.append(
                f"publication type mismatch: supplied={expected_type!r}; registry={actual_type!r}"
            )
        return discrepancies


def search_main() -> int:
    parser = argparse.ArgumentParser(description="Search scholarly sources with Tavily, Crossref or OpenAlex.")
    parser.add_argument("query")
    parser.add_argument("--provider", choices=["tavily", "crossref", "openalex"], default="tavily")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--json", dest="json_path")
    parser.add_argument("--project-root", help="Persist the search record in this manuscript project.")
    parser.add_argument("--request-id", help="Associate the search with a Change Request.")
    args = parser.parse_args()
    try:
        if args.provider == "tavily":
            results: Any = TavilyClient().search(args.query, max_results=args.limit)
        elif args.provider == "crossref":
            results = CrossrefClient().search(args.query, rows=args.limit)
        else:
            results = OpenAlexClient().search_works(args.query, per_page=args.limit)
        record = None
        if args.project_root:
            from smaf.literature.registry import LiteratureRegistry
            record = LiteratureRegistry(args.project_root).record_search(
                provider={"tavily": "Tavily", "crossref": "Crossref", "openalex": "OpenAlex"}[args.provider],
                query=args.query, results=results, request_id=args.request_id,
                parameters={"limit": args.limit},
            )
        rendered = json.dumps({"provider": args.provider, "query": args.query, "results": results, "project_record": record}, ensure_ascii=False, indent=2)
        if args.json_path:
            from pathlib import Path
            Path(args.json_path).write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        return 0
    except (ValueError, LiteratureAPIError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2



def extract_main() -> int:
    parser = argparse.ArgumentParser(description="Extract accessible scholarly/publisher pages with Tavily.")
    parser.add_argument("urls", nargs="+", help="One to twenty HTTP(S) source URLs.")
    parser.add_argument("--query", help="Focused extraction query, if useful.")
    parser.add_argument("--json", dest="json_path")
    parser.add_argument("--project-root", help="Persist extraction results and failures in a manuscript project.")
    parser.add_argument("--request-id", help="Associate the extraction with a Change Request.")
    args = parser.parse_args()
    try:
        result = TavilyClient().extract(args.urls, query=args.query)
        record = None
        if args.project_root:
            from smaf.literature.registry import LiteratureRegistry
            failed = result.get("failed_results") or []
            record = LiteratureRegistry(args.project_root).record_search(
                provider="Tavily",
                query=args.query or "Extract source URLs: " + "; ".join(args.urls),
                results=result.get("results") or [],
                request_id=args.request_id,
                parameters={"operation": "extract", "urls": args.urls, "tavily_request_id": result.get("request_id"), "failed_results": failed},
            )
        rendered = json.dumps({"extraction": result, "project_record": record}, ensure_ascii=False, indent=2)
        if args.json_path:
            from pathlib import Path
            Path(args.json_path).write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        return 0 if not result.get("failed_results") else 1
    except (ValueError, LiteratureAPIError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


def verify_main() -> int:
    parser = argparse.ArgumentParser(description="Verify supplied reference metadata against scholarly registries.")
    parser.add_argument("--doi")
    parser.add_argument("--title")
    parser.add_argument("--year", type=int)
    parser.add_argument("--journal")
    parser.add_argument("--first-author")
    parser.add_argument("--project-root", help="Persist the verification result in this manuscript project.")
    parser.add_argument("--request-id", help="Associate the audit with a Change Request.")
    args = parser.parse_args()
    reference: _JSON = {}
    for key in ("doi", "title", "year", "journal"):
        value = getattr(args, key)
        if value is not None:
            reference[key] = value
    if args.first_author:
        reference["authors"] = [args.first_author]
    try:
        report = ReferenceVerifier().verify(reference).to_dict()
        record = None
        if args.project_root:
            from smaf.literature.registry import LiteratureRegistry
            record = LiteratureRegistry(args.project_root).record_reference_audit(verification=report, request_id=args.request_id)
        print(json.dumps({"verification": report, "project_record": record}, ensure_ascii=False, indent=2))
        return 0 if report["verification_status"] == "METADATA_VERIFIED" else 1
    except (ValueError, LiteratureAPIError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
