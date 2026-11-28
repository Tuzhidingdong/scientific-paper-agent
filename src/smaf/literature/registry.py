"""Append-only project records for literature discovery and reference audits."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record_id(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:8]}"


def _write_new(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class LiteratureRegistry:
    """Append-only search and metadata-audit records for one manuscript project."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.search_root = self.project_root / "literature" / "searches"
        self.reference_root = self.project_root / "literature" / "references"

    def record_search(
        self,
        *,
        provider: str,
        query: str,
        results: list[dict[str, Any]],
        request_id: str | None = None,
        parameters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if provider not in {"Tavily", "Crossref", "OpenAlex"}:
            raise ValueError(f"unsupported literature discovery provider: {provider}")
        if not query.strip():
            raise ValueError("search query must not be empty")
        if not isinstance(results, list):
            raise TypeError("results must be a list")
        record = {
            "search_id": _record_id("LSEARCH"),
            "record_type": "literature_search",
            "recorded_at": _now(),
            "provider": provider,
            "query": query.strip(),
            "request_id": request_id,
            "parameters": parameters or {},
            "result_count": len(results),
            "results": results,
        }
        path = self.search_root / f"{record['search_id']}.json"
        _write_new(path, record)
        return {
            "search_id": record["search_id"],
            "record_path": path.relative_to(self.project_root).as_posix(),
            "sha256": _sha256(path),
            "result_count": len(results),
        }

    def record_reference_audit(
        self,
        *,
        verification: dict[str, Any],
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Persist a flat literature-reference record matching its JSON Schema."""
        if not isinstance(verification, dict) or not verification.get("verification_status"):
            raise ValueError("verification must contain a verification_status")
        reference_id = _record_id("LREF")
        metadata = verification.get("matched_metadata") or {}
        provider = verification.get("metadata_source")
        metadata_sources = []
        if provider and (metadata.get("url") or metadata.get("doi")):
            metadata_sources.append({
                "provider": provider if provider in {"Crossref", "OpenAlex", "Publisher", "Repository", "Other"} else "Other",
                "record_id_or_url": metadata.get("url") or f"https://doi.org/{metadata['doi']}",
                "retrieved_at": _now(),
            })
        update_signal = verification.get("publication_update_signal", "NOT_CHECKED")
        inferred_status = (
            "retracted" if "RETRACTION" in str(update_signal).upper()
            else "corrected" if "CORRECTION" in str(update_signal).upper()
            else "unknown"
        )
        record = {
            "reference_id": reference_id,
            "recorded_at": _now(),
            "change_request_id": request_id,
            "supplied_reference": verification.get("supplied_reference") or {},
            "matched_metadata": metadata or None,
            "verification_status": verification["verification_status"],
            "metadata_sources": metadata_sources,
            "source_access_level": verification.get("source_access_level", "metadata_only"),
            "publication_status": verification.get("publication_status", inferred_status),
            "source_locator": verification.get("source_locator") or {},
            "limitations": verification.get("limitations") or [],
            "discrepancies": verification.get("discrepancies") or [],
            "unverified_fields": verification.get("unverified_fields") or [],
            "claim_support_checks": verification.get("claim_support_checks") or [],
        }
        if request_id is None:
            record.pop("change_request_id")
        path = self.reference_root / f"{reference_id}.json"
        _write_new(path, record)
        return {
            "reference_id": reference_id,
            "reference_audit_id": reference_id,
            "record_path": path.relative_to(self.project_root).as_posix(),
            "sha256": _sha256(path),
            "verification_status": verification["verification_status"],
        }

    def record_claim_reference_link(
        self,
        *,
        claim_id: str,
        reference_id: str,
        support_type: str,
        verification_status: str,
        assessment: str,
        source_locator: dict[str, Any] | None = None,
        reviewed_by: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Append an explicit claim-to-source assessment; never infer support from metadata."""
        if not claim_id.startswith("CLM-"):
            raise ValueError("claim_id must use the CLM- prefix")
        if not re.fullmatch(r"LREF-[A-Za-z0-9T-]+", reference_id):
            raise ValueError("reference_id must be a valid LREF- record identifier")
        reference_path = self.reference_root / f"{reference_id}.json"
        if not reference_path.is_file():
            raise ValueError(f"reference audit does not exist: {reference_id}")
        try:
            reference_record = json.loads(reference_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"reference audit is unreadable: {reference_id}") from exc
        if not isinstance(reference_record, dict) or reference_record.get("reference_id") != reference_id:
            raise ValueError(f"reference audit identity does not match: {reference_id}")
        if support_type not in {"direct", "indirect", "contextual", "contradictory", "not_assessed"}:
            raise ValueError("unsupported claim/reference support_type")
        if verification_status not in {"CLAIM_VERIFIED", "PARTIALLY_VERIFIED", "NOT_ACCESSIBLE", "CONFLICTED", "NOT_CHECKED"}:
            raise ValueError("unsupported claim/reference verification_status")
        if not assessment.strip():
            raise ValueError("assessment must explain the source/claim relationship")
        link_id = _record_id("CREF")
        record = {
            "link_id": link_id,
            "claim_id": claim_id,
            "reference_id": reference_id,
            "change_request_id": request_id,
            "support_type": support_type,
            "verification_status": verification_status,
            "source_locator": source_locator or {},
            "assessment": assessment.strip(),
            "reviewed_by": reviewed_by,
            "reviewed_at": _now(),
        }
        if request_id is None:
            record.pop("change_request_id")
        if reviewed_by is None:
            record.pop("reviewed_by")
        path = self.project_root / "literature" / "claim_links" / f"{link_id}.json"
        _write_new(path, record)
        return {
            "link_id": link_id,
            "record_path": path.relative_to(self.project_root).as_posix(),
            "sha256": _sha256(path),
            "verification_status": verification_status,
            "change_request_id": request_id,
        }


def claim_link_main() -> int:
    parser = argparse.ArgumentParser(description="Record an inspected claim-to-literature support assessment.")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--claim-id", required=True)
    parser.add_argument("--reference-id", required=True)
    parser.add_argument("--support-type", required=True, choices=["direct", "indirect", "contextual", "contradictory", "not_assessed"])
    parser.add_argument("--status", required=True, choices=["CLAIM_VERIFIED", "PARTIALLY_VERIFIED", "NOT_ACCESSIBLE", "CONFLICTED", "NOT_CHECKED"])
    parser.add_argument("--assessment", required=True)
    parser.add_argument("--locator-json", help="JSON object with page/section/figure/table/SI locator.")
    parser.add_argument("--reviewed-by", default="worker_a")
    parser.add_argument("--request-id")
    args = parser.parse_args()
    try:
        locator = json.loads(args.locator_json) if args.locator_json else {}
        if not isinstance(locator, dict):
            raise ValueError("--locator-json must decode to a JSON object")
        result = LiteratureRegistry(args.project_root).record_claim_reference_link(
            claim_id=args.claim_id,
            reference_id=args.reference_id,
            support_type=args.support_type,
            verification_status=args.status,
            assessment=args.assessment,
            source_locator=locator,
            reviewed_by=args.reviewed_by,
            request_id=args.request_id,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
