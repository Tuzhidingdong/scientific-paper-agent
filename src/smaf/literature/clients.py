"""Read-only clients for Crossref, DOI content negotiation and OpenAlex.

The public client is intentionally small and dependency-free.  Network access is
isolated behind an injectable transport so the whole literature stack can be
tested without making HTTP requests.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


class LiteratureHTTPError(RuntimeError):
    """HTTP failure with a stable status code for callers and audit reports."""

    def __init__(self, status: int, url: str, message: str = "") -> None:
        self.status = status
        self.url = url
        super().__init__(f"HTTP {status} for {url}: {message}".strip())


def _default_transport(url: str, headers: dict[str, str], timeout: float) -> bytes:
    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.read()
    except HTTPError as exc:
        detail = exc.read(512).decode("utf-8", errors="replace")
        raise LiteratureHTTPError(exc.code, url, detail) from exc
    except URLError as exc:
        raise RuntimeError(f"Request failed for {url}: {exc}") from exc


class LiteratureClient:
    """Cached, polite, retrying read-only API client.

    Args:
        cache_dir: JSON cache location. Defaults to SMAF_LITERATURE_CACHE or
            ~/.cache/smaf/literature.
        transport/fetcher: Callable accepting (url, headers, timeout). A
            one- or two-argument callable is also accepted for test doubles.
        retries: Number of retries after the initial attempt.
        backoff: Initial exponential backoff delay in seconds.
        min_interval: Minimum interval between uncached Crossref requests.
    """

    def __init__(
        self,
        cache_dir: str | os.PathLike[str] | None = None,
        *,
        transport: Callable[..., Any] | None = None,
        fetcher: Callable[..., Any] | None = None,
        retries: int = 3,
        backoff: float = 0.5,
        timeout: float = 20.0,
        min_interval: float = 1.0,
        user_agent: str | None = None,
    ) -> None:
        if transport is not None and fetcher is not None:
            raise ValueError("Pass either transport or fetcher, not both")
        self.transport = transport or fetcher or _default_transport
        configured_cache = cache_dir or os.environ.get("SMAF_LITERATURE_CACHE")
        self.cache_dir = Path(configured_cache).expanduser() if configured_cache else (
            Path.home() / ".cache" / "smaf" / "literature"
        )
        self.retries = max(0, int(retries))
        self.backoff = max(0.0, float(backoff))
        self.timeout = float(timeout)
        self.min_interval = max(0.0, float(min_interval))
        self.mailto = os.environ.get("SMAF_CROSSREF_MAILTO", "").strip()
        self.openalex_api_key = os.environ.get("OPENALEX_API_KEY", "").strip()
        contact = self.mailto or "unspecified"
        self.user_agent = user_agent or f"SMAF-Literature/1.0 (mailto:{contact})"
        self._last_crossref_request = 0.0

    @staticmethod
    def _cache_key(url: str, headers: dict[str, str]) -> str:
        material = url + "\n" + headers.get("Accept", "application/json")
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def _call_transport(self, url: str, headers: dict[str, str]) -> Any:
        try:
            return self.transport(url, headers=headers, timeout=self.timeout)
        except TypeError as first_error:
            try:
                return self.transport(url, headers)
            except TypeError:
                try:
                    return self.transport(url)
                except TypeError:
                    raise first_error

    def _wait_for_crossref(self, url: str) -> None:
        if "api.crossref.org/" not in url or self.min_interval <= 0 or self.transport is not _default_transport:
            return
        elapsed = time.monotonic() - self._last_crossref_request
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_crossref_request = time.monotonic()

    def _request_json(self, url: str, *, accept: str = "application/json") -> Any:
        headers = {"Accept": accept, "User-Agent": self.user_agent}
        key = self._cache_key(url, headers)
        cache_path = self.cache_dir / f"{key}.json"
        if cache_path.is_file():
            try:
                return json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                cache_path.unlink(missing_ok=True)

        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            self._wait_for_crossref(url)
            try:
                raw = self._call_transport(url, headers)
                if isinstance(raw, dict) or isinstance(raw, list):
                    payload = raw
                else:
                    if isinstance(raw, bytes):
                        raw = raw.decode("utf-8")
                    payload = json.loads(str(raw))
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(
                    json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2),
                    encoding="utf-8",
                )
                return payload
            except LiteratureHTTPError as exc:
                last_error = exc
                if exc.status not in {429, 500, 502, 503, 504} or attempt >= self.retries:
                    raise
                delay = self.backoff * (2 ** attempt)
                time.sleep(delay)
            except (TimeoutError, OSError, RuntimeError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= self.retries:
                    raise
                time.sleep(self.backoff * (2 ** attempt))
        raise RuntimeError("Request failed") from last_error

    def crossref_work(self, doi: str) -> dict[str, Any]:
        encoded = quote(doi.strip(), safe="/")
        payload = self._request_json(f"https://api.crossref.org/works/{encoded}")
        if isinstance(payload, dict) and isinstance(payload.get("message"), dict):
            return payload["message"]
        return payload if isinstance(payload, dict) else {}

    def crossref_search(
        self, query: str, *, author: str | None = None, rows: int = 25
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"query.title": query, "rows": max(1, min(int(rows), 100))}
        if author:
            params["query.author"] = author
        url = "https://api.crossref.org/works?" + urlencode(params)
        payload = self._request_json(url)
        return list(payload.get("message", {}).get("items", []))

    def doi_content_negotiation(self, doi: str) -> dict[str, Any]:
        encoded = quote(doi.strip(), safe="/")
        payload = self._request_json(
            f"https://doi.org/{encoded}",
            accept="application/vnd.citationstyles.csl+json",
        )
        return payload if isinstance(payload, dict) else {}

    def openalex_works(
        self,
        search: str | None = None,
        *,
        doi: str | None = None,
        per_page: int = 25,
        page: int = 1,
        filters: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"per-page": max(1, min(int(per_page), 200)), "page": max(1, int(page))}
        if search:
            params["search"] = search
        if doi:
            params["filter"] = "doi:" + doi.lower().removeprefix("https://doi.org/")
        if filters:
            params["filter"] = ",".join(filter(None, [params.get("filter", ""), filters]))
        if self.mailto:
            params["mailto"] = self.mailto
        if self.openalex_api_key:
            params["api_key"] = self.openalex_api_key
        payload = self._request_json("https://api.openalex.org/works?" + urlencode(params))
        return list(payload.get("results", []))

    def openalex_work(self, doi: str) -> dict[str, Any]:
        rows = self.openalex_works(doi=doi, per_page=1)
        return rows[0] if rows else {}

    def openalex_source(self, source_id: str) -> dict[str, Any]:
        if not source_id:
            return {}
        identifier = source_id.rstrip("/").rsplit("/", 1)[-1]
        if self.mailto or self.openalex_api_key:
            params = {}
            if self.mailto:
                params["mailto"] = self.mailto
            if self.openalex_api_key:
                params["api_key"] = self.openalex_api_key
            suffix = "?" + urlencode(params) if params else ""
        else:
            suffix = ""
        payload = self._request_json(f"https://api.openalex.org/sources/{quote(identifier)}{suffix}")
        return payload if isinstance(payload, dict) else {}

    def openalex_sources(self, source_ids: list[str]) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for source_id in dict.fromkeys(source_ids):
            source = self.openalex_source(source_id)
            if source:
                result[source_id] = source
        return result


# Friendly aliases for callers that prefer explicit verb names.
CrossrefClient = LiteratureClient
