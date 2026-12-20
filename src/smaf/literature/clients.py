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

    def _call_transport(self, url: str, headers: dict[str, str], timeout: float | None = None) -> Any:
        request_timeout = self.timeout if timeout is None else float(timeout)
        try:
            return self.transport(url, headers=headers, timeout=request_timeout)
        except TypeError as first_error:
            try:
                return self.transport(url, headers)
            except TypeError:
                try:
                    return self.transport(url)
                except TypeError:
                    raise first_error

    def _wait_for_crossref(self, url: str) -> None:
        if "api.crossref.org/" not in url or self.min_interval <= 0:
            return
        elapsed = time.monotonic() - self._last_crossref_request
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_crossref_request = time.monotonic()

    def _request_json(
        self,
        url: str,
        *,
        accept: str = "application/json",
        timeout: float | None = None,
        retries: int | None = None,
    ) -> Any:
        headers = {"Accept": accept, "User-Agent": self.user_agent}
        key = self._cache_key(url, headers)
        cache_path = self.cache_dir / f"{key}.json"
        request_timeout = self.timeout if timeout is None else max(0.1, float(timeout))
        retry_count = self.retries if retries is None else max(0, int(retries))

        if cache_path.is_file():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                cache_path.unlink(missing_ok=True)
            else:
                if isinstance(cached, dict) and "__smaf_cached_http_error__" in cached:
                    marker = cached.get("__smaf_cached_http_error__") or {}
                    try:
                        status = int(marker.get("status", 0))
                        cached_at = float(marker.get("cached_at", 0))
                    except (TypeError, ValueError):
                        status, cached_at = 0, 0.0
                    if status == 404 and 0 <= time.time() - cached_at < 24 * 60 * 60:
                        raise LiteratureHTTPError(
                            404, str(marker.get("url") or url), "cached HTTP 404"
                        )
                    cache_path.unlink(missing_ok=True)
                else:
                    return cached

        last_error: Exception | None = None
        for attempt in range(retry_count + 1):
            self._wait_for_crossref(url)
            try:
                raw = self._call_transport(url, headers, request_timeout)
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
                if exc.status == 404:
                    # A 404 is definitive for this exact URL; transient HTTP and
                    # transport failures are deliberately never negative-cached.
                    try:
                        self.cache_dir.mkdir(parents=True, exist_ok=True)
                        cache_path.write_text(
                            json.dumps(
                                {"__smaf_cached_http_error__": {
                                    "status": 404,
                                    "url": url,
                                    "cached_at": time.time(),
                                }},
                                sort_keys=True,
                            ),
                            encoding="utf-8",
                        )
                    except OSError:
                        pass
                    raise
                if exc.status not in {429, 500, 502, 503, 504} or attempt >= retry_count:
                    raise
                time.sleep(self.backoff * (2 ** attempt))
            except (TimeoutError, OSError, RuntimeError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= retry_count:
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

    def doi_content_negotiation(
        self, doi: str, *, timeout: float | None = None, retries: int | None = None
    ) -> dict[str, Any]:
        encoded = quote(doi.strip(), safe="/")
        payload = self._request_json(
            f"https://doi.org/{encoded}",
            accept="application/vnd.citationstyles.csl+json",
            timeout=timeout,
            retries=retries,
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
        """Fetch source metadata in batches of at most 50 IDs.

        Returned records are indexed by the caller's identifier as well as the
        short OpenAlex ID. Each batch response is cached by the normal request cache.
        """
        aliases: dict[str, str] = {}
        short_ids: list[str] = []
        for raw_id in source_ids:
            original = str(raw_id or "").strip()
            if not original:
                continue
            short_id = original.rstrip("/").rsplit("/", 1)[-1]
            if not short_id:
                continue
            aliases[original] = short_id
            if short_id not in short_ids:
                short_ids.append(short_id)

        result: dict[str, dict[str, Any]] = {}
        for offset in range(0, len(short_ids), 50):
            batch = short_ids[offset:offset + 50]
            params: dict[str, Any] = {
                "filter": "openalex:" + "|".join(batch),
                "per-page": 50,
            }
            if self.mailto:
                params["mailto"] = self.mailto
            if self.openalex_api_key:
                params["api_key"] = self.openalex_api_key
            payload = self._request_json(
                "https://api.openalex.org/sources?" + urlencode(params)
            )
            rows = payload.get("results", []) if isinstance(payload, dict) else []
            for source in rows:
                if not isinstance(source, dict):
                    continue
                short_id = str(source.get("id") or "").rstrip("/").rsplit("/", 1)[-1]
                if short_id:
                    result[short_id] = source
                    result[f"https://openalex.org/{short_id}"] = source

        for original, short_id in aliases.items():
            if short_id in result:
                result[original] = result[short_id]
        return result


# Friendly aliases for callers that prefer explicit verb names.
CrossrefClient = LiteratureClient
