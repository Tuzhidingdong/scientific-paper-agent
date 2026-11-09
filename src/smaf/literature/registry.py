"""Append-only project records for literature discovery and reference audits."""
from __future__ import annotations

import hashlib
import json
import os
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
        if not isinstance(verification, dict) or not verification.get("verification_status"):
            raise ValueError("verification must contain a verification_status")
        reference_id = _record_id("LREF")
        record = {
            "reference_id": reference_id,
            "reference_audit_id": reference_id,
            "record_type": "reference_metadata_audit",
            "recorded_at": _now(),
            "request_id": request_id,
            "verification": verification,
        }
        path = self.reference_root / f"{record['reference_audit_id']}.json"
        _write_new(path, record)
        return {
            "reference_audit_id": record["reference_audit_id"],
            "record_path": path.relative_to(self.project_root).as_posix(),
            "sha256": _sha256(path),
            "verification_status": verification["verification_status"],
        }
