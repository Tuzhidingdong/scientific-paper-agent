"""Content-addressed extraction cache with output-integrity checks."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_cache_key(
    *,
    source_sha256: str,
    adapter_id: str,
    adapter_version: str,
    config: dict[str, Any] | None = None,
    schema_version: str = "1.0.0",
) -> str:
    """Build a stable key from source content, adapter, config and schema versions."""
    if len(source_sha256) != 64 or any(char not in "0123456789abcdef" for char in source_sha256.lower()):
        raise ValueError("source_sha256 must be a 64-character hexadecimal SHA-256")
    payload = {
        "source_sha256": source_sha256.lower(),
        "adapter_id": adapter_id,
        "adapter_version": adapter_version,
        "config": config or {},
        "schema_version": schema_version,
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


class ExtractionCache:
    """JSON manifest cache; output data remain in the project processed directory.

    A cache entry is a hit only if every output exists inside project_root and
    its SHA-256 still matches the manifest. Cache hits never imply that the
    extraction was scientifically validated.
    """

    def __init__(self, cache_dir: str | Path, project_root: str | Path):
        self.cache_dir = Path(cache_dir).expanduser().resolve()
        self.project_root = Path(project_root).expanduser().resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _entry_path(self, key: str) -> Path:
        if len(key) != 64 or any(char not in "0123456789abcdef" for char in key.lower()):
            raise ValueError("cache key must be a 64-character SHA-256 hex string")
        return self.cache_dir / f"{key.lower()}.json"

    def _safe_output_path(self, relative_path: str) -> Path:
        candidate = (self.project_root / relative_path).resolve()
        try:
            candidate.relative_to(self.project_root)
        except ValueError as exc:
            raise ValueError(f"cache output path escapes project root: {relative_path}") from exc
        return candidate

    def get(self, key: str) -> dict[str, Any] | None:
        normalized_key = key.lower()
        path = self._entry_path(normalized_key)
        if not path.is_file():
            return None
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
            if entry.get("cache_key") != normalized_key or not isinstance(entry.get("outputs"), list):
                return None
            for output in entry["outputs"]:
                target = self._safe_output_path(output["relative_path"])
                if not target.is_file() or _sha256_file(target) != output.get("sha256"):
                    return None
            return entry
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return None

    def put(
        self,
        key: str,
        *,
        adapter_id: str,
        adapter_version: str,
        source_sha256: str,
        config: dict[str, Any] | None,
        output_paths: Iterable[str | Path],
        status: str = "extracted",
        assurance: str = "not_assessed",
    ) -> dict[str, Any]:
        normalized_key = key.lower()
        outputs: list[dict[str, str]] = []
        for output_path in output_paths:
            supplied = Path(output_path)
            absolute = supplied if supplied.is_absolute() else self.project_root / supplied
            absolute = absolute.resolve()
            try:
                relative = absolute.relative_to(self.project_root).as_posix()
            except ValueError as exc:
                raise ValueError(f"cache output must be inside project root: {output_path}") from exc
            if not absolute.is_file():
                raise FileNotFoundError(f"cache output does not exist: {absolute}")
            outputs.append({"relative_path": relative, "sha256": _sha256_file(absolute)})

        if not outputs:
            raise ValueError("at least one output artifact is required for a reusable cache entry")

        entry = {
            "cache_schema_version": "1.0.0",
            "cache_key": normalized_key,
            "source_sha256": source_sha256.lower(),
            "adapter_id": adapter_id,
            "adapter_version": adapter_version,
            "config": config or {},
            "status": status,
            "assurance": assurance,
            "outputs": outputs,
        }
        target = self._entry_path(normalized_key)
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(entry, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        temporary.replace(target)
        return entry
