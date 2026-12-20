"""Domain-neutral literature selection using OpenAlex work and source metadata."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from .clients import LiteratureClient

# General cross-disciplinary journal reference set. This is a transparent seed
# list, not an exhaustive or field-specific ranking; callers should extend it.
DEFAULT_PREFERRED_ISSNS = frozenset({
    "0028-0836", "1476-4687",  # Nature
    "0036-8075", "1095-9203",  # Science
    "0027-8424", "1091-6490",  # PNAS
    "0092-8674", "1097-4172",  # Cell
    "2041-1723",               # Nature Communications
    "2375-2548",               # Science Advances
    "0002-7863", "1520-5126",  # JACS
    "1433-7851", "1521-3773",  # Angewandte Chemie
    "0935-9648", "1616-3028",  # Advanced Materials
    "0031-9007", "1079-7114",  # Physical Review Letters
    "0034-6861", "1539-0756",  # Reviews of Modern Physics
})


def _clean_issn(value: str) -> str:
    return str(value or "").strip().upper()


def _source_id_for_work(work: dict[str, Any]) -> str:
    location = work.get("primary_location") or {}
    source = location.get("source") or {}
    raw_id = str(source.get("id") or location.get("source_id") or "").strip()
    return raw_id.rstrip("/").rsplit("/", 1)[-1] if raw_id else ""


def _hydrate_source(
    source: dict[str, Any],
    source_id: str,
    hydrated: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if not source_id:
        return dict(source)
    short_id = source_id.rstrip("/").rsplit("/", 1)[-1]
    resolved = hydrated.get(source_id) or hydrated.get(short_id) or {}
    merged = {**resolved, **source}
    # A compact/stale work payload must never erase an observed hijack warning.
    merged["is_suspected_hijacked"] = bool(
        source.get("is_suspected_hijacked") or resolved.get("is_suspected_hijacked")
    )
    return merged


def _work_doi(work: dict[str, Any]) -> str:
    doi = work.get("doi") or ""
    if doi.startswith("https://doi.org/"):
        doi = doi[len("https://doi.org/"):]
    return doi.strip()


def _authors(work: dict[str, Any]) -> list[dict[str, str]]:
    result = []
    for author in work.get("authorships") or []:
        person = author.get("author") or {}
        name = person.get("display_name") or ""
        result.append({"name": name, "family": (name.split()[-1] if name else "")})
    return result


def select_references(
    query: str,
    *,
    top_k: int = 15,
    min_year: int | None = None,
    include_preprints: bool = False,
    preferred_issns: Iterable[str] = (),
    classic_min_citations: int = 100,
    client: LiteratureClient | None = None,
) -> list[dict[str, Any]]:
    """Return screened, scored references in two transparent recommendation tiers."""
    api = client or LiteratureClient()
    works = api.openalex_works(query, per_page=max(25, min(200, top_k * 8)))
    preferred = set(DEFAULT_PREFERRED_ISSNS)
    preferred.update(_clean_issn(value) for value in preferred_issns)

    # Perform all inexpensive work-level filters before hydrating journal sources.
    candidates: list[tuple[dict[str, Any], dict[str, Any], bool, str]] = []
    source_ids: list[str] = []
    seen_source_ids: set[str] = set()
    for work in works:
        if work.get("is_retracted") is True or not _work_doi(work):
            continue
        work_type = str(work.get("type") or "").lower()
        is_preprint = work_type in {"preprint", "posted-content"} or "preprint" in work_type
        if is_preprint and not include_preprints:
            continue
        if not is_preprint and work_type not in {"article", "review"}:
            continue
        year = work.get("publication_year")
        if min_year is not None:
            try:
                if not year or int(year) < int(min_year):
                    continue
            except (TypeError, ValueError):
                continue

        location = work.get("primary_location") or {}
        source = location.get("source") or {}
        source_id = _source_id_for_work(work)
        candidates.append((work, dict(source), is_preprint, source_id))
        if source_id and source_id not in seen_source_ids:
            seen_source_ids.add(source_id)
            source_ids.append(source_id)

    # One bulk hydration pass replaces the previous per-work /sources/{id} N+1.
    hydrated_sources = api.openalex_sources(source_ids) if source_ids else {}

    enriched: list[tuple[dict[str, Any], dict[str, Any], bool]] = []
    for work, embedded_source, is_preprint, source_id in candidates:
        source = _hydrate_source(embedded_source, source_id, hydrated_sources)
        if not source and not is_preprint:
            continue
        if source.get("is_suspected_hijacked") is True:
            continue
        source_type = str(source.get("type") or "").lower()
        if not is_preprint and source_type != "journal":
            continue
        enriched.append((work, source, is_preprint))

    current_year = datetime.now(timezone.utc).year
    scored: list[dict[str, Any]] = []
    for work, source, is_preprint in enriched:
        doi = _work_doi(work)
        year = int(work.get("publication_year") or 0)
        citations = int(work.get("cited_by_count") or 0)
        issns = set(_clean_issn(x) for x in (source.get("issn") or []))
        if source.get("issn_l"):
            issns.add(_clean_issn(source["issn_l"]))
        preferred_match = bool(issns & preferred)
        is_core = bool(source.get("is_core", False))
        stats = source.get("summary_stats") or {}
        mean_citedness = float(stats.get("2yr_mean_citedness") or 0.0)
        h_index = int(stats.get("h_index") or 0)
        recent = year >= current_year - 4
        foundational = citations >= classic_min_citations and is_core and not recent
        if is_preprint:
            category = "preprint"
            reason = "Explicitly included by caller; this record is a preprint, not a peer-reviewed journal article"
        elif recent and is_core:
            category = "high_impact_recent"
            reason = "Recent paper in an OpenAlex core journal, ranked using journal indicators and citation performance"
        elif foundational:
            category = "classic_foundational"
            reason = "Highly cited foundational paper in a journal OpenAlex identifies as core"
        else:
            continue

        score = (
            (35.0 if category == "classic_foundational" else 25.0 if category == "high_impact_recent" else 0.0)
            + (20.0 if preferred_match else 0.0)
            + (15.0 if is_core else 0.0)
            + min(15.0, citations / max(1, classic_min_citations) * 5.0)
            + min(10.0, mean_citedness * 2.0)
            + min(5.0, h_index / 20.0)
            + (5.0 if recent else 0.0)
        )
        title_values = work.get("title") or work.get("display_name") or ""
        if isinstance(title_values, list):
            title_values = title_values[0] if title_values else ""
        scored.append({
            "doi": doi,
            "title": title_values,
            "authors": _authors(work),
            "journal": source.get("display_name") or "",
            "year": year or None,
            "cited_by_count": citations,
            "journal_2yr_mean_citedness": mean_citedness,
            "journal_h_index": h_index,
            "is_core": is_core,
            "is_suspected_hijacked": bool(source.get("is_suspected_hijacked", False)),
            "issns": sorted(issns),
            "category": category,
            "recommendation_reason": reason,
            "score": round(score, 3),
            "openalex_id": work.get("id"),
            "openalex_source_id": source.get("id"),
        })

    scored.sort(
        key=lambda item: (item["score"], item["cited_by_count"], item["year"] or 0),
        reverse=True,
    )
    return scored[:max(0, int(top_k))]
