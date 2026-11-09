"""Project-wide immutable figure colour semantics.

A scientific entity receives one palette colour per project. Assignments are
append-only JSON records and are serialized by an OS-managed project lock.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sysconfig
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import jsonschema


class FigureSemanticError(ValueError):
    """A project-wide figure semantic mapping is invalid or exhausted."""


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _semantic_schema_path() -> Path:
    source = Path(__file__).resolve().parents[3] / "schemas" / "figure_semantic_assignment.schema.json"
    installed = (
        Path(sysconfig.get_path("data"))
        / "share" / "smaf" / "schemas" / "figure_semantic_assignment.schema.json"
    )
    for candidate in (source, installed):
        if candidate.is_file():
            return candidate
    raise FigureSemanticError("figure semantic assignment schema is not installed")


def _validate_assignment(record: Any) -> None:
    try:
        schema = json.loads(_semantic_schema_path().read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(record)
    except jsonschema.ValidationError as exc:
        location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
        raise FigureSemanticError(
            f"figure semantic assignment violates its schema at {location}: {exc.message}"
        ) from exc
    except (OSError, json.JSONDecodeError, jsonschema.SchemaError) as exc:
        raise FigureSemanticError(f"cannot validate figure semantic assignment: {exc}") from exc


class FigureSemanticRegistry:
    """Assign stable, unique palette colours to scientific entity identities."""

    def __init__(self, project_root: str | Path, palette: list[str]):
        self.project_root = Path(project_root).expanduser().resolve()
        self.palette = list(palette)
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        if not self.palette or len(set(self.palette)) != len(self.palette):
            raise FigureSemanticError("the canonical categorical palette must contain unique colours")
        self.palette_sha256 = _sha256_bytes(
            json.dumps(self.palette, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        self.root = self.project_root / "plans" / "figure_semantics"
        self.records_root = self.root / "entities"
        self.lock_path = self.root / ".registry.lock"

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.root.mkdir(parents=True, exist_ok=True)
        if self.root.is_symlink() or self.lock_path.is_symlink():
            raise FigureSemanticError("figure semantic registry paths must not be symbolic links")
        with self.lock_path.open("a+b") as stream:
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                stream.write(b"0")
                stream.flush()
                os.fsync(stream.fileno())
            stream.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                stream.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def _load_assignments(self) -> dict[str, dict]:
        if self.records_root.is_symlink():
            raise FigureSemanticError("figure semantic records directory must not be a symbolic link")
        mapping: dict[str, dict] = {}
        used_colours: dict[str, str] = {}
        if not self.records_root.exists():
            return mapping
        for path in sorted(self.records_root.glob("*.json")):
            if path.is_symlink():
                raise FigureSemanticError(f"figure semantic record must not be a symlink: {path.name}")
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise FigureSemanticError(f"cannot read figure semantic record {path.name}: {exc}") from exc
            _validate_assignment(record)
            entity_id = record.get("entity_id")
            colour = record.get("colour_hex")
            if (
                not isinstance(entity_id, str)
                or not entity_id
                or path.stem != _sha256_text(entity_id)
                or record.get("palette_sha256") != self.palette_sha256
                or colour not in self.palette
            ):
                raise FigureSemanticError(
                    f"figure semantic record is invalid or belongs to a different palette: {path.name}"
                )
            if entity_id in mapping:
                raise FigureSemanticError(f"duplicate figure semantic record for entity {entity_id}")
            previous = used_colours.get(colour)
            if previous is not None and previous != entity_id:
                raise FigureSemanticError(
                    f"two project entities share one categorical colour: {previous!r}, {entity_id!r}"
                )
            mapping[entity_id] = record
            used_colours[colour] = entity_id
        return mapping

    def describe(self, entity_ids: list[str]) -> list[dict[str, Any]]:
        """Return project-relative immutable assignment file references for selected entities."""
        requested = sorted(set(entity_ids))
        with self._locked():
            mapping = self._load_assignments()
            missing = sorted(set(requested) - set(mapping))
            if missing:
                raise FigureSemanticError(
                    f"semantic colour assignments are missing for entities: {missing}"
                )
            result = []
            for entity_id in requested:
                record_path = self.records_root / f"{_sha256_text(entity_id)}.json"
                if record_path.is_symlink() or not record_path.is_file():
                    raise FigureSemanticError(
                        f"semantic assignment record is missing or unsafe: {entity_id}"
                    )
                record_bytes = record_path.read_bytes()
                record = json.loads(record_bytes.decode("utf-8"))
                _validate_assignment(record)
                if record.get("entity_id") != entity_id:
                    raise FigureSemanticError(
                        f"semantic assignment identity mismatch: {entity_id}"
                    )
                result.append({
                    "entity_id": entity_id,
                    "colour_hex": record["colour_hex"],
                    "palette_sha256": record["palette_sha256"],
                    "relative_path": record_path.relative_to(self.project_root).as_posix(),
                    "sha256": _sha256_bytes(record_bytes),
                    "size_bytes": len(record_bytes),
                })
            return result

    def assign(self, entity_ids: list[str]) -> dict[str, str]:
        requested = sorted(set(entity_ids))
        if any(not isinstance(value, str) or not value.strip() for value in requested):
            raise FigureSemanticError("figure semantic entity IDs must be non-empty strings")
        with self._locked():
            mapping = self._load_assignments()
            used = {record["colour_hex"] for record in mapping.values()}
            new_ids = [entity_id for entity_id in requested if entity_id not in mapping]
            available = [colour for colour in self.palette if colour not in used]
            if len(new_ids) > len(available):
                raise FigureSemanticError(
                    f"project categorical palette exhausted: {len(mapping)} entities already have "
                    f"stable colours, only {len(available)} remain for {len(new_ids)} new entities"
                )
            self.records_root.mkdir(parents=True, exist_ok=True)
            if self.records_root.is_symlink():
                raise FigureSemanticError("figure semantic records directory must not be a symbolic link")
            for entity_id, colour in zip(new_ids, available[:len(new_ids)], strict=True):
                record = {
                    "schema_version": 1,
                    "entity_id": entity_id,
                    "colour_hex": colour,
                    "palette_sha256": self.palette_sha256,
                    "assigned_at": _now(),
                    "assigned_by": "smaf.figure_semantic_registry",
                    "host": socket.gethostname(),
                }
                _validate_assignment(record)
                target = self.records_root / f"{_sha256_text(entity_id)}.json"
                encoded = (json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
                try:
                    with target.open("xb") as stream:
                        stream.write(encoded)
                        stream.flush()
                        os.fsync(stream.fileno())
                except FileExistsError as exc:
                    raise FigureSemanticError(
                        f"figure semantic assignment appeared concurrently: {entity_id}"
                    ) from exc
                mapping[entity_id] = record
            return {entity_id: mapping[entity_id]["colour_hex"] for entity_id in requested}
