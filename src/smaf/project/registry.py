"""Append-only local registry for immutable researcher-supplied data artifacts.

The registry copies incoming source files into a project-owned original store,
records SHA-256/provenance, detects exact byte duplicates, and keeps later
quality/eligibility/manuscript-use decisions as separate immutable records.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from smaf.ingestion.inventory import detect_format

SOURCE_CLASSES = {
    "instrument_raw", "instrument_export", "author_processed",
    "computational_output", "ml_output", "published_dataset",
    "literature_document", "manuscript_asset", "other", "unknown",
}
RECEIVED_FROM = {
    "author", "instrument_system", "collaborator", "publication",
    "repository", "other", "unknown",
}
DECISION_VALUES = {
    "quality_assessment": {
        "not_assessed", "acceptable", "acceptable_with_caveat",
        "suspect", "failed_qc", "unreadable",
    },
    "analysis_eligibility": {
        "not_assessed", "eligible", "eligible_with_caveat",
        "ineligible", "pending_author_decision",
    },
    "manuscript_use": {
        "undecided", "candidate", "used", "not_used",
        "pending_author_decision",
    },
    "exact_duplicate": {"exact_duplicate"},
    "suspected_duplicate": {"suspected_duplicate"},
}
AGENT_DECISION_TYPES = {
    "quality_assessment", "suspected_duplicate",
}
SKIP_DIRECTORY_NAMES = {".git", ".venv", "venv", "__pycache__", ".pytest_cache"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_file_and_hash(source: Path, destination: Path, chunk_size: int = 1024 * 1024) -> tuple[str, int]:
    """Copy bytes while hashing the copied stream, without reopening the destination."""
    digest = hashlib.sha256()
    size = 0
    with source.open("rb") as src, destination.open("xb") as dst:
        for chunk in iter(lambda: src.read(chunk_size), b""):
            dst.write(chunk)
            digest.update(chunk)
            size += len(chunk)
        dst.flush()
        os.fsync(dst.fileno())
    return digest.hexdigest(), size


def _identifier(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:8]}"


def _write_new_json(path: Path, payload: dict[str, Any]) -> None:
    """Create an immutable JSON record; fail rather than overwrite an existing ID."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _source_files(inputs: Iterable[str | Path], project_root: Path) -> list[Path]:
    excluded_roots = [
        (project_root / "data" / "original_received").resolve(),
        (project_root / "data" / "derived").resolve(),
        (project_root / "data" / "registry").resolve(),
        (project_root / "state").resolve(),
        (project_root / "tasks").resolve(),
    ]
    found: dict[str, Path] = {}
    for supplied in inputs:
        path = Path(supplied).expanduser()
        if path.is_symlink():
            raise ValueError(f"symbolic-link inputs are not followed: {path}")
        if not path.exists():
            raise FileNotFoundError(path)

        if path.is_file():
            candidates = [path]
        elif path.is_dir():
            if path.resolve() == project_root:
                walk_root = path
            else:
                walk_root = path
            candidates = []
            for current, dirnames, filenames in os.walk(walk_root, topdown=True, followlinks=False):
                current_path = Path(current).resolve()
                dirnames[:] = sorted(
                    name for name in dirnames
                    if name not in SKIP_DIRECTORY_NAMES
                    and not (Path(current) / name).is_symlink()
                    and not any(
                        (current_path / name).resolve() == excluded
                        or excluded in (current_path / name).resolve().parents
                        for excluded in excluded_roots
                    )
                )
                for filename in sorted(filenames):
                    item = Path(current) / filename
                    if item.is_symlink() or not item.is_file():
                        continue
                    resolved = item.resolve()
                    if any(resolved == excluded or excluded in resolved.parents for excluded in excluded_roots):
                        continue
                    candidates.append(item)
        else:
            raise ValueError(f"input is neither a regular file nor a directory: {path}")

        for candidate in candidates:
            resolved = candidate.resolve()
            if any(resolved == excluded or excluded in resolved.parents for excluded in excluded_roots):
                continue
            found[str(resolved)] = resolved

    return [found[key] for key in sorted(found)]


class DataRegistry:
    """Project-local append-only data registry."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.original_root = self.project_root / "data" / "original_received"
        self.artifacts_root = self.project_root / "data" / "registry" / "artifacts"
        self.decisions_root = self.project_root / "data" / "registry" / "decisions"
        self.events_root = self.project_root / "data" / "registry" / "events"
        for directory in (
            self.original_root, self.artifacts_root,
            self.decisions_root, self.events_root,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def list_artifacts(self) -> list[dict[str, Any]]:
        records = []
        for path in sorted(self.artifacts_root.glob("ART-*.json")):
            records.append(json.loads(path.read_text(encoding="utf-8")))
        return records

    def register(
        self,
        inputs: Iterable[str | Path],
        *,
        source_class: str = "unknown",
        received_from: str = "author",
        dataset_id: str | None = None,
        intake_batch_id: str | None = None,
        provider_or_operator: str | None = None,
        instrument: str | None = None,
        instrument_software: str | None = None,
        acquisition_date: str | None = None,
        notes: str | None = None,
    ) -> list[dict[str, Any]]:
        if source_class not in SOURCE_CLASSES:
            raise ValueError(f"unsupported source_class: {source_class}")
        if received_from not in RECEIVED_FROM:
            raise ValueError(f"unsupported received_from: {received_from}")

        paths = _source_files(inputs, self.project_root)
        if not paths:
            raise ValueError("no regular source files found in the supplied inputs")

        batch_id = intake_batch_id or _identifier("INTAKE")
        if (
            not batch_id
            or batch_id in {".", ".."}
            or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for character in batch_id)
        ):
            raise ValueError("intake_batch_id may contain only letters, digits, dot, underscore and hyphen")
        existing_by_hash: dict[str, dict[str, Any]] = {}
        for existing in self.list_artifacts():
            existing_by_hash.setdefault(existing["sha256"], existing)

        registered: list[dict[str, Any]] = []
        for source in paths:
            if source.is_symlink():
                raise ValueError(f"symbolic-link input is not allowed: {source}")
            source_hash = sha256_file(source)
            source_size = source.stat().st_size
            artifact_id = _identifier("ART")
            received_at = utc_now()
            stored_dir = self.original_root / batch_id / artifact_id
            stored_dir.mkdir(parents=True, exist_ok=False)
            stored_path = stored_dir / source.name

            temporary_path = stored_dir / (source.name + ".smaf-tmp")
            try:
                stored_hash, copied_size = _copy_file_and_hash(source, temporary_path)
                if stored_hash != source_hash or copied_size != source_size:
                    raise IOError(f"source-copy integrity check failed for {source}")
                temporary_path.replace(stored_path)
            except Exception:
                temporary_path.unlink(missing_ok=True)
                raise

            duplicate = existing_by_hash.get(source_hash)
            processing_stage = {
                "instrument_raw": "raw_acquisition",
                "instrument_export": "instrument_processed",
                "author_processed": "author_processed",
                "computational_output": "not_applicable",
                "ml_output": "not_applicable",
                "published_dataset": "not_applicable",
                "literature_document": "not_applicable",
                "manuscript_asset": "not_applicable",
                "other": "unknown",
                "unknown": "unknown",
            }[source_class]

            fmt = detect_format(source)
            relative = stored_path.relative_to(self.project_root).as_posix()
            provenance: dict[str, Any] = {
                "received_from": received_from,
                "original_path_or_uri": str(source),
            }
            optional_provenance = {
                "provider_or_operator": provider_or_operator,
                "instrument": instrument,
                "instrument_software": instrument_software,
                "acquisition_date": acquisition_date,
                "notes": notes,
            }
            provenance.update({key: value for key, value in optional_provenance.items() if value is not None})

            artifact: dict[str, Any] = {
                "artifact_id": artifact_id,
                "dataset_id": dataset_id,
                "relative_path": relative,
                "file_name": source.name,
                "size_bytes": source_size,
                "sha256": source_hash,
                "received_at": received_at,
                "intake_batch_id": batch_id,
                "source_class": source_class,
                "custody_class": "original_as_received",
                "processing_stage": processing_stage,
                "quality_status": "not_assessed",
                "analysis_eligibility": "not_assessed",
                "manuscript_use_status": "undecided",
                "duplicate_status": "exact_duplicate" if duplicate else "unique",
                "derived_from_artifact_ids": [],
                "related_artifact_ids": [],
                "format_id": fmt.get("format_id", "unknown"),
                "provenance": provenance,
                "notes": "Immutable copy received by SMAF; source bytes must not be modified.",
            }
            if duplicate:
                artifact["duplicate_of_artifact_id"] = duplicate["artifact_id"]
                artifact["related_artifact_ids"] = [duplicate["artifact_id"]]

            _write_new_json(self.artifacts_root / f"{artifact_id}.json", artifact)
            event = {
                "event_id": _identifier("EVT"),
                "event_type": "artifact_registered",
                "recorded_at": utc_now(),
                "artifact_id": artifact_id,
                "intake_batch_id": batch_id,
                "source_sha256": source_hash,
                "duplicate_of_artifact_id": artifact.get("duplicate_of_artifact_id"),
            }
            _write_new_json(self.events_root / f"{event['event_id']}.json", event)

            if duplicate:
                self.record_decision(
                    artifact_id,
                    decision_type="exact_duplicate",
                    new_value="exact_duplicate",
                    reason=f"SHA-256 exactly matches artifact {duplicate['artifact_id']}. Source copy retained.",
                    decided_by="deterministic_tool",
                    supporting_artifact_ids=[duplicate["artifact_id"]],
                )
            registered.append(artifact)
            existing_by_hash.setdefault(source_hash, artifact)

        return registered

    def record_decision(
        self,
        artifact_id: str,
        *,
        decision_type: str,
        new_value: str,
        reason: str,
        decided_by: str,
        supporting_artifact_ids: Iterable[str] = (),
        rule_or_protocol_reference: str | None = None,
        author_approval: bool = False,
    ) -> dict[str, Any]:
        if (
            not artifact_id.startswith("ART-")
            or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for character in artifact_id)
        ):
            raise ValueError("artifact_id is not a valid SMAF artifact identifier")
        artifact_path = self.artifacts_root / f"{artifact_id}.json"
        if not artifact_path.is_file():
            raise FileNotFoundError(f"unknown artifact_id: {artifact_id}")
        if not reason.strip():
            raise ValueError("a non-empty reason is required")

        if decision_type not in DECISION_VALUES:
            raise ValueError(f"unsupported decision_type: {decision_type}")
        if new_value not in DECISION_VALUES[decision_type]:
            raise ValueError(f"invalid value for {decision_type}: {new_value}")

        if decided_by not in {"author", "agent_observation", "deterministic_tool", "approved_study_rule"}:
            raise ValueError(f"unsupported decision authority: {decided_by}")
        if decided_by == "author" and not author_approval:
            raise ValueError("author decisions must set author_approval=true")
        if decided_by == "approved_study_rule" and not rule_or_protocol_reference:
            raise ValueError("approved study-rule decisions require rule_or_protocol_reference")
        if decision_type in {"analysis_eligibility", "manuscript_use"} and decided_by not in {"author", "approved_study_rule"}:
            raise PermissionError(
                "analysis eligibility and manuscript-use decisions require author authority "
                "or a pre-approved study rule"
            )

        if decision_type == "exact_duplicate" and decided_by != "deterministic_tool":
            raise PermissionError("exact duplicates can only be recorded from deterministic hash comparison")

        current = self.current_state(artifact_id)
        previous_key = {
            "quality_assessment": "quality_status",
            "analysis_eligibility": "analysis_eligibility",
            "manuscript_use": "manuscript_use_status",
            "exact_duplicate": "duplicate_status",
            "suspected_duplicate": "duplicate_status",
        }[decision_type]
        decision = {
            "decision_id": _identifier("DEC"),
            "artifact_id": artifact_id,
            "decision_type": decision_type,
            "previous_value": current.get(previous_key),
            "new_value": new_value,
            "recorded_at": utc_now(),
            "reason": reason,
            "decided_by": decided_by,
            "author_approval": author_approval,
            "supporting_artifact_ids": list(supporting_artifact_ids),
        }
        if rule_or_protocol_reference:
            decision["rule_or_protocol_reference"] = rule_or_protocol_reference
        _write_new_json(self.decisions_root / f"{decision['decision_id']}.json", decision)
        event = {
            "event_id": _identifier("EVT"),
            "event_type": "data_decision_recorded",
            "recorded_at": utc_now(),
            "artifact_id": artifact_id,
            "decision_id": decision["decision_id"],
        }
        _write_new_json(self.events_root / f"{event['event_id']}.json", event)
        return decision

    def current_state(self, artifact_id: str) -> dict[str, Any]:
        if (
            not artifact_id.startswith("ART-")
            or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for character in artifact_id)
        ):
            raise ValueError("artifact_id is not a valid SMAF artifact identifier")
        artifact_path = self.artifacts_root / f"{artifact_id}.json"
        if not artifact_path.is_file():
            raise FileNotFoundError(f"unknown artifact_id: {artifact_id}")
        state = json.loads(artifact_path.read_text(encoding="utf-8"))
        decisions = []
        for path in self.decisions_root.glob("DEC-*.json"):
            item = json.loads(path.read_text(encoding="utf-8"))
            if item.get("artifact_id") == artifact_id:
                decisions.append(item)
        decisions.sort(key=lambda item: item["recorded_at"])
        for decision in decisions:
            key = {
                "quality_assessment": "quality_status",
                "analysis_eligibility": "analysis_eligibility",
                "manuscript_use": "manuscript_use_status",
                "exact_duplicate": "duplicate_status",
                "suspected_duplicate": "duplicate_status",
            }.get(decision["decision_type"])
            if key:
                state[key] = decision["new_value"]
        state["decision_history"] = decisions
        return state

    def list_current_states(self) -> list[dict[str, Any]]:
        return [self.current_state(item["artifact_id"]) for item in self.list_artifacts()]


def register_main() -> int:
    parser = argparse.ArgumentParser(description="Register immutable researcher-supplied data files.")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--file", action="append", required=True, type=Path, help="file or directory; repeat for multiple inputs")
    parser.add_argument("--source-class", choices=sorted(SOURCE_CLASSES), default="unknown")
    parser.add_argument("--received-from", choices=sorted(RECEIVED_FROM), default="author")
    parser.add_argument("--dataset-id")
    parser.add_argument("--intake-batch-id")
    parser.add_argument("--provider-or-operator")
    parser.add_argument("--instrument")
    parser.add_argument("--instrument-software")
    parser.add_argument("--acquisition-date")
    parser.add_argument("--notes")
    args = parser.parse_args()

    registry = DataRegistry(args.project_root)
    records = registry.register(
        args.file,
        source_class=args.source_class,
        received_from=args.received_from,
        dataset_id=args.dataset_id,
        intake_batch_id=args.intake_batch_id,
        provider_or_operator=args.provider_or_operator,
        instrument=args.instrument,
        instrument_software=args.instrument_software,
        acquisition_date=args.acquisition_date,
        notes=args.notes,
    )
    print(json.dumps({
        "registered": len(records),
        "artifacts": [
            {"artifact_id": item["artifact_id"], "relative_path": item["relative_path"], "sha256": item["sha256"], "duplicate_status": item["duplicate_status"]}
            for item in records
        ],
    }, ensure_ascii=False, indent=2))
    return 0


def decide_main() -> int:
    parser = argparse.ArgumentParser(description="Append an author-approved data-status decision.")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--artifact-id", required=True)
    parser.add_argument("--decision-type", choices=sorted(DECISION_VALUES), required=True)
    parser.add_argument("--new-value", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--decided-by", choices=["author", "approved_study_rule", "agent_observation", "deterministic_tool"], required=True)
    parser.add_argument("--author-approval", action="store_true")
    parser.add_argument("--rule-reference")
    parser.add_argument("--supporting-artifact-id", action="append", default=[])
    args = parser.parse_args()

    registry = DataRegistry(args.project_root)
    decision = registry.record_decision(
        args.artifact_id,
        decision_type=args.decision_type,
        new_value=args.new_value,
        reason=args.reason,
        decided_by=args.decided_by,
        author_approval=args.author_approval,
        rule_or_protocol_reference=args.rule_reference,
        supporting_artifact_ids=args.supporting_artifact_id,
    )
    print(json.dumps(decision, ensure_ascii=False, indent=2))
    return 0


def status_main() -> int:
    parser = argparse.ArgumentParser(description="Show current registered artifact states.")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--artifact-id")
    args = parser.parse_args()
    registry = DataRegistry(args.project_root)
    if args.artifact_id:
        result: Any = registry.current_state(args.artifact_id)
    else:
        result = registry.list_current_states()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
