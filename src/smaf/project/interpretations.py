"""Append-only cache for model-assisted artifact interpretations.

This registry stores reusable descriptions of figures and other source assets. It
never calls a model: the orchestration Skill supplies a completed, source-grounded
JSON interpretation, then records it here. Reuse is keyed by source bytes and the
interpretation contract, not by filename alone.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from smaf.project.state import _read_json, _write_json_new


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def interpretation_key(
    *, source_sha256: str, interpretation_type: str, model_provider: str,
    model_id: str, prompt_version: str, schema_version: str,
) -> str:
    if len(source_sha256) != 64 or any(c not in "0123456789abcdef" for c in source_sha256.lower()):
        raise ValueError("source_sha256 must be a 64-character hexadecimal SHA-256")
    identity = {
        "source_sha256": source_sha256.lower(),
        "interpretation_type": interpretation_type,
        "model_provider": model_provider,
        "model_id": model_id,
        "prompt_version": prompt_version,
        "schema_version": schema_version,
    }
    return hashlib.sha256(_canonical(identity).encode("utf-8")).hexdigest()


class InterpretationRegistry:
    """Append-only interpretation records, reusable across manuscript sessions."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.records_root = self.project_root / "data" / "interpretations" / "records"

    def _paths(self) -> list[Path]:
        return sorted(self.records_root.glob("INT-*.json")) if self.records_root.is_dir() else []

    def list(self, artifact_id: str | None = None) -> list[dict[str, Any]]:
        records = [_read_json(path) for path in self._paths()]
        if artifact_id:
            records = [item for item in records if item.get("source_artifact_id") == artifact_id]
        return sorted(records, key=lambda item: (item["recorded_at"], item["interpretation_id"]), reverse=True)

    def find(self, key: str) -> dict[str, Any] | None:
        for item in self.list():
            if item.get("interpretation_key") == key:
                return item
        return None

    def record(self, payload_file: str | Path) -> dict[str, Any]:
        supplied = Path(payload_file).expanduser()
        if not supplied.is_absolute():
            supplied = self.project_root / supplied
        path = supplied.resolve()
        try:
            path.relative_to(self.project_root)
        except ValueError as exc:
            raise ValueError("interpretation payload must be inside project root") from exc
        payload = _read_json(path)
        required = (
            "source_artifact_id", "source_sha256", "interpretation_type",
            "model_provider", "model_id", "prompt_version", "schema_version",
            "interpretation", "confidence", "limitations",
        )
        missing = [field for field in required if field not in payload]
        if missing:
            raise ValueError(f"interpretation payload missing fields: {missing}")
        if not isinstance(payload["interpretation"], dict):
            raise ValueError("interpretation must be a JSON object")
        if payload["confidence"] not in {"high", "medium", "low", "unknown"}:
            raise ValueError("confidence must be high, medium, low or unknown")
        if not isinstance(payload["limitations"], list):
            raise ValueError("limitations must be an array")
        if not re.fullmatch(r"ART-[A-Za-z0-9._-]+", payload["source_artifact_id"]):
            raise ValueError("source_artifact_id is not a valid SMAF artifact identifier")
        artifact_path = self.project_root / "data" / "registry" / "artifacts" / f"{payload['source_artifact_id']}.json"
        if not artifact_path.is_file():
            raise FileNotFoundError(f"source artifact is not registered: {payload['source_artifact_id']}")
        artifact = _read_json(artifact_path)
        if artifact.get("sha256", "").lower() != payload["source_sha256"].lower():
            raise ValueError("source_sha256 does not match the registered source artifact")

        key = interpretation_key(
            source_sha256=payload["source_sha256"],
            interpretation_type=payload["interpretation_type"],
            model_provider=payload["model_provider"],
            model_id=payload["model_id"],
            prompt_version=payload["prompt_version"],
            schema_version=payload["schema_version"],
        )
        existing = self.find(key)
        if existing:
            raise FileExistsError(
                "matching interpretation already exists; reuse it instead of calling the model again "
                f"(interpretation_id={existing['interpretation_id']})"
            )
        record = {
            "interpretation_id": f"INT-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid.uuid4().hex[:8]}",
            "interpretation_key": key,
            "recorded_at": _now(),
            **payload,
            "payload_source": {
                "relative_path": path.relative_to(self.project_root).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            },
        }
        _write_json_new(self.records_root / f"{record['interpretation_id']}.json", record)
        return record

    def status(self, artifact_id: str) -> dict[str, Any]:
        records = self.list(artifact_id)
        return {
            "source_artifact_id": artifact_id,
            "interpretation_count": len(records),
            "interpretations": [
                {key: item.get(key) for key in (
                    "interpretation_id", "interpretation_type", "model_provider",
                    "model_id", "prompt_version", "schema_version", "confidence",
                    "recorded_at", "source_sha256",
                )}
                for item in records
            ],
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Store and reuse model-assisted artifact interpretations.")
    sub = parser.add_subparsers(dest="command", required=True)
    record = sub.add_parser("record", help="Store a completed interpretation; refuses duplicate model work.")
    record.add_argument("--project-root", required=True, type=Path)
    record.add_argument("--file", required=True, type=Path)
    show = sub.add_parser("show", help="Find an existing interpretation by its cache key.")
    show.add_argument("--project-root", required=True, type=Path)
    show.add_argument("--key", required=True)
    listing = sub.add_parser("list", help="List saved interpretations.")
    listing.add_argument("--project-root", required=True, type=Path)
    listing.add_argument("--artifact-id")
    status = sub.add_parser("status", help="Show cached interpretations for one artifact.")
    status.add_argument("--project-root", required=True, type=Path)
    status.add_argument("--artifact-id", required=True)
    args = parser.parse_args()
    registry = InterpretationRegistry(args.project_root)
    if args.command == "record":
        result = registry.record(args.file)
    elif args.command == "show":
        result = registry.find(args.key) or {"found": False, "interpretation_key": args.key}
    elif args.command == "list":
        result = registry.list(args.artifact_id)
    else:
        result = registry.status(args.artifact_id)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
