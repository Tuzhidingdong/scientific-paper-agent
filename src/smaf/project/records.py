"""Append-only persistence for manuscript claims and evidence records.

Records are validated against the repository's canonical JSON Schemas and are
never overwritten. Dependency-graph nodes and registration events provide the
separate lineage/control layer; this module does not judge scientific validity.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import sys
import uuid
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import jsonschema

from smaf.project.dependencies import DependencyGraph

RECORDS = {
    "claim": {
        "prefix": "CLM",
        "schema": "claim_record.schema.json",
        "directory": "claims",
        "node_type": "claim",
        "id_field": "claim_id",
    },
    "evidence": {
        "prefix": "EVD",
        "schema": "evidence_record.schema.json",
        "directory": "evidence",
        "node_type": "evidence",
        "id_field": "evidence_id",
    },
    "figure": {
        "prefix": "FIG",
        "schema": "figure_record.schema.json",
        "directory": "figures",
        "node_type": "figure_table",
        "id_field": "figure_id",
    },
    "passage": {
        "prefix": "TXT",
        "schema": "passage_record.schema.json",
        "directory": "passages",
        "node_type": "manuscript_passage",
        "id_field": "passage_id",
    },
    "reference": {
        "prefix": "REF",
        "schema": "reference_record.schema.json",
        "directory": "references",
        "node_type": "bibliographic_reference",
        "id_field": "reference_id",
    },
    "review": {
        "prefix": "REV",
        "schema": "review_record.schema.json",
        "directory": "reviews",
        "node_type": "review_report",
        "id_field": "review_id",
    },
}


class ManuscriptRecordError(ValueError):
    """A claim/evidence record or its append-only registration is invalid."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalise_doi(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/"):
        if value.casefold().startswith(prefix):
            value = value[len(prefix):]
            break
    return value.casefold()


def _new_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"EVT-{stamp}-{uuid.uuid4().hex[:8]}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_new(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _schema_root() -> Path:
    # In a source checkout, src/smaf/project/ is three levels below the repo root.
    source_root = Path(__file__).resolve().parents[3] / "schemas"
    installed_root = Path(sys.prefix) / "share" / "smaf" / "schemas"
    for candidate in (source_root, installed_root):
        if candidate.is_dir():
            return candidate
    raise ManuscriptRecordError(
        "canonical SMAF schemas are unavailable; install the project with its schema data"
    )


def _validate_record(record_type: str, record: Any) -> dict[str, Any]:
    if record_type not in RECORDS:
        raise ManuscriptRecordError(f"unsupported manuscript record type: {record_type}")
    if not isinstance(record, dict):
        raise ManuscriptRecordError(f"{record_type} record must be a JSON object")
    spec = RECORDS[record_type]
    identifier = record.get(spec["id_field"])
    if not isinstance(identifier, str) or not re.fullmatch(
        rf"{spec['prefix']}-[A-Za-z0-9._-]+", identifier
    ):
        raise ManuscriptRecordError(
            f"{spec['id_field']} must match {spec['prefix']}-<identifier>"
        )
    schema_path = _schema_root() / spec["schema"]
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(record)
    except (OSError, json.JSONDecodeError) as exc:
        raise ManuscriptRecordError(f"cannot load canonical {record_type} schema: {exc}") from exc
    except jsonschema.ValidationError as exc:
        location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
        raise ManuscriptRecordError(
            f"{record_type} record violates {spec['schema']} at {location}: {exc.message}"
        ) from exc
    return record


# Internal capability used only after a higher-level atomic package gate has
# verified the approved Blueprint ART snapshot for the current integration.
_BLUEPRINT_GATE_PREVALIDATED_TOKEN = object()


class ManuscriptRecordRegistry:
    """Append-only claim/evidence record store bound to dependency graph events."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.root = self.project_root / "data" / "registry"
        self.records_root = self.root / "manuscript_records"
        self.events_root = self.records_root / "events"
        for directory in (self.root, self.records_root, self.events_root):
            if directory.is_symlink():
                raise ManuscriptRecordError(
                    f"manuscript registry directory must not be a symlink: {directory}"
                )
            directory.mkdir(parents=True, exist_ok=True)

    def _record_path(self, record_type: str, record_id: str) -> Path:
        spec = RECORDS[record_type]
        return self.root / "manuscript_records" / spec["directory"] / f"{record_id}.json"

    def register(
        self,
        record_type: str,
        record: dict[str, Any],
        *,
        change_request_id: str,
        _blueprint_gate_token: object | None = None,
    ) -> dict[str, Any]:
        record = _validate_record(record_type, record)
        if not isinstance(change_request_id, str) or not re.fullmatch(
            r"CR-[A-Za-z0-9._-]+", change_request_id
        ):
            raise ManuscriptRecordError("change_request_id must be a valid CR-... identifier")
        from smaf.project.state import ProjectState
        try:
            request = ProjectState(self.project_root).get_change_request(change_request_id)
        except (OSError, ValueError) as exc:
            raise ManuscriptRecordError(
                f"change_request_id is not registered in this project: {change_request_id}"
            ) from exc

        from smaf.project.blueprint import BlueprintManager, WRITING_TASK_TYPES
        if (
            record_type in {"figure", "passage", "reference"}
            and request.get("task_type") in WRITING_TASK_TYPES
            and _blueprint_gate_token is not _BLUEPRINT_GATE_PREVALIDATED_TOKEN
        ):
            try:
                BlueprintManager(self.project_root).require_approved()
            except ValueError as exc:
                raise ManuscriptRecordError(
                    f"{record_type} registration is blocked by the approved Blueprint ART snapshot: {exc}"
                ) from exc

        spec = RECORDS[record_type]
        record_id = record[spec["id_field"]]
        record_path = self._record_path(record_type, record_id)
        for directory in (self.root, self.records_root, record_path.parent):
            if directory.is_symlink():
                raise ManuscriptRecordError(
                    f"manuscript record directory must not be a symlink: {directory}"
                )
            directory.mkdir(parents=True, exist_ok=True)
        if record_path.exists() or record_path.is_symlink():
            raise ManuscriptRecordError(
                f"{record_type} record ID already exists; immutable records cannot be replaced: {record_id}"
            )

        _write_new(record_path, record)
        record_hash = _sha256(record_path)
        event = {
            "event_id": _new_id(),
            "event_type": f"{record_type}_record_registered",
            "record_type": record_type,
            "record_id": record_id,
            "record_relative_path": record_path.relative_to(self.project_root).as_posix(),
            "record_sha256": record_hash,
            "change_request_id": change_request_id,
            "recorded_at": _now(),
        }
        _write_new(self.events_root / f"{event['event_id']}.json", event)
        DependencyGraph(self.project_root).register_node(
            record_id, spec["node_type"], change_request_id=change_request_id
        )
        return {
            "record_id": record_id,
            "record_type": record_type,
            "relative_path": event["record_relative_path"],
            "sha256": record_hash,
            "change_request_id": change_request_id,
            "event_id": event["event_id"],
        }

    def register_claim(self, record: dict[str, Any], *, change_request_id: str) -> dict[str, Any]:
        return self.register("claim", record, change_request_id=change_request_id)

    def register_evidence(self, record: dict[str, Any], *, change_request_id: str) -> dict[str, Any]:
        return self.register("evidence", record, change_request_id=change_request_id)

    def register_figure(
        self, record: dict[str, Any], *, change_request_id: str,
        _blueprint_gate_token: object | None = None,
    ) -> dict[str, Any]:
        return self.register(
            "figure", record, change_request_id=change_request_id,
            _blueprint_gate_token=_blueprint_gate_token,
        )

    def register_passage(
        self, record: dict[str, Any], *, change_request_id: str,
        _blueprint_gate_token: object | None = None,
    ) -> dict[str, Any]:
        return self.register(
            "passage", record, change_request_id=change_request_id,
            _blueprint_gate_token=_blueprint_gate_token,
        )

    def register_reference(
        self, record: dict[str, Any], *, change_request_id: str,
        _blueprint_gate_token: object | None = None,
    ) -> dict[str, Any]:
        return self.register(
            "reference", record, change_request_id=change_request_id,
            _blueprint_gate_token=_blueprint_gate_token,
        )

    def register_review(self, record: dict[str, Any], *, change_request_id: str) -> dict[str, Any]:
        return self.register("review", record, change_request_id=change_request_id)



def _verify_project_file(project_root: Path, item: dict[str, Any], *, label: str) -> None:
    relative = item.get("relative_path")
    expected_hash = item.get("sha256")
    expected_size = item.get("size_bytes")
    if (
        not isinstance(relative, str) or not relative or "\\" in relative
        or Path(relative).is_absolute() or ".." in Path(relative).parts
        or not isinstance(expected_hash, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash)
        or not isinstance(expected_size, int) or isinstance(expected_size, bool) or expected_size < 0
    ):
        raise ManuscriptRecordError(f"{label} has invalid path/hash/size metadata")
    candidate = project_root / relative
    cursor = project_root
    for part in Path(relative).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ManuscriptRecordError(f"{label} path contains a symbolic link")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(project_root)
    except (OSError, ValueError) as exc:
        raise ManuscriptRecordError(f"{label} file is missing or outside project") from exc
    if not resolved.is_file() or resolved.stat().st_size != expected_size or _sha256(resolved).lower() != expected_hash.lower():
        raise ManuscriptRecordError(f"{label} bytes no longer match their recorded size/SHA-256")


def _passage_bookmark_name(passage_id: str) -> str:
    return "smaf_passage_" + passage_id.removeprefix("TXT-").replace("-", "_").replace(".", "_")


def _docx_paragraph_records(path: Path) -> list[dict[str, Any]]:
    word_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path) as archive:
            document = ET.fromstring(archive.read("word/document.xml"))
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise ManuscriptRecordError(f"cannot read DOCX document.xml: {path}") from exc
    body = document.find(f"{word_ns}body")
    if body is None:
        raise ManuscriptRecordError(f"DOCX has no document body: {path}")
    paragraphs = []
    for element in body.findall(f"{word_ns}p"):
        text = "".join(node.text or "" for node in element.iter(f"{word_ns}t"))
        bookmarks = [
            node.get(f"{word_ns}name")
            for node in element.iter(f"{word_ns}bookmarkStart")
            if node.get(f"{word_ns}name")
        ]
        paragraphs.append({"text": text, "bookmarks": bookmarks})
    return paragraphs


def _figure_ids_from_passage_bindings(bindings: Any) -> set[str]:
    if not isinstance(bindings, list) or not bindings:
        raise ManuscriptRecordError("content package passage_bindings must be a non-empty array")
    result: set[str] = set()
    for index, binding in enumerate(bindings):
        if not isinstance(binding, dict):
            raise ManuscriptRecordError(f"passage_bindings[{index}] must be an object")
        values = binding.get("figure_ids", [])
        if (
            not isinstance(values, list)
            or any(
                not isinstance(value, str)
                or not re.fullmatch(r"FIG-[A-Za-z0-9._-]+", value)
                for value in values
            )
            or len(values) != len(set(values))
        ):
            raise ManuscriptRecordError(
                f"passage_bindings[{index}].figure_ids must be unique valid Figure IDs"
            )
        result.update(values)
    return result


def _verify_docx_figure_bindings(
    project_root: Path, docx_path: Path, figure_ids: set[str] | list[str]
) -> dict[str, Any]:
    """Bind every manuscript Figure caption and embedded image to its immutable FigureRecord."""
    if not isinstance(figure_ids, (set, list)) or any(
        not isinstance(item, str)
        or not re.fullmatch(r"FIG-[A-Za-z0-9._-]+", item)
        for item in figure_ids
    ):
        raise ManuscriptRecordError("Figure IDs for DOCX binding audit must be a collection of valid IDs")
    root = project_root.resolve()
    docx_file = docx_path.resolve(strict=True)
    try:
        docx_file.relative_to(root)
    except ValueError as exc:
        raise ManuscriptRecordError("manuscript DOCX must be inside the project") from exc

    word_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    drawing_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    office_rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    package_rel_ns = "{http://schemas.openxmlformats.org/package/2006/relationships}"
    figure_pattern = re.compile(r"^\s*(?:Figure|Fig\.?)\s*(\d+)\.", re.IGNORECASE)

    try:
        with zipfile.ZipFile(docx_file) as archive:
            document = ET.fromstring(archive.read("word/document.xml"))
            relationships = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
            relationship_map = {
                item.get("Id"): item
                for item in relationships.findall(f"{package_rel_ns}Relationship")
                if item.get("Id")
            }
            body = document.find(f"{word_ns}body")
            if body is None:
                raise ManuscriptRecordError("manuscript DOCX has no Word document body")

            paragraphs = body.findall(f"{word_ns}p")
            all_embedded_blips = list(document.iter(f"{drawing_ns}blip"))
            image_blocks: dict[int, list[str]] = {}
            caption_blocks: dict[int, tuple[int, str]] = {}
            for paragraph_index, paragraph in enumerate(paragraphs):
                text_value = "".join(
                    node.text or "" for node in paragraph.iter(f"{word_ns}t")
                )
                blips = list(paragraph.iter(f"{drawing_ns}blip"))
                if blips:
                    if len(blips) != 1:
                        raise ManuscriptRecordError(
                            f"Figure paragraph {paragraph_index} must embed exactly one image object"
                        )
                    embedded_id = blips[0].get(f"{office_rel_ns}embed")
                    if not isinstance(embedded_id, str) or blips[0].get(f"{office_rel_ns}link"):
                        raise ManuscriptRecordError(
                            f"Figure paragraph {paragraph_index} must embed, not externally link, its image"
                        )
                    relation = relationship_map.get(embedded_id)
                    if (
                        relation is None
                        or not (relation.get("Type") or "").endswith("/image")
                        or relation.get("TargetMode") == "External"
                    ):
                        raise ManuscriptRecordError(
                            f"Figure paragraph {paragraph_index} has no safe internal image relationship"
                        )
                    target = relation.get("Target", "")
                    if not isinstance(target, str) or not target or "\\" in target:
                        raise ManuscriptRecordError(
                            f"Figure paragraph {paragraph_index} has an invalid image relationship target"
                        )
                    media_path = (
                        target.lstrip("/")
                        if target.startswith("/")
                        else posixpath.normpath(posixpath.join("word", target))
                    )
                    if media_path.startswith("../") or media_path not in archive.namelist():
                        raise ManuscriptRecordError(
                            f"Figure paragraph {paragraph_index} references a missing or unsafe media part"
                        )
                    media_bytes = archive.read(media_path)
                    image_blocks[paragraph_index] = [hashlib.sha256(media_bytes).hexdigest()]
                elif any(paragraph.iter(f"{word_ns}drawing")):
                    raise ManuscriptRecordError(
                        f"Figure paragraph {paragraph_index} contains a drawing without an embedded image"
                    )

                caption_match = figure_pattern.match(text_value.strip())
                if caption_match:
                    number = int(caption_match.group(1))
                    if number in {value[0] for value in caption_blocks.values()}:
                        raise ManuscriptRecordError(
                            f"Figure {number} caption appears more than once in the manuscript DOCX"
                        )
                    caption_blocks[paragraph_index] = (number, text_value.strip())

            if len(all_embedded_blips) != sum(len(value) for value in image_blocks.values()):
                raise ManuscriptRecordError(
                    "manuscript DOCX contains embedded images outside top-level Figure image paragraphs"
                )
            expected_by_number: dict[int, tuple[str, str, str]] = {}
            record_root = root / "data" / "registry" / "manuscript_records" / "figures"
            for figure_id in sorted(set(figure_ids)):
                if not isinstance(figure_id, str) or not re.fullmatch(
                    r"FIG-[A-Za-z0-9._-]+", figure_id
                ):
                    raise ManuscriptRecordError(f"invalid Figure ID in manuscript package: {figure_id!r}")
                record_path = record_root / f"{figure_id}.json"
                if record_path.is_symlink() or not record_path.is_file():
                    raise ManuscriptRecordError(
                        f"manuscript passage references a Figure without an immutable FigureRecord: {figure_id}"
                    )
                try:
                    record = json.loads(record_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ManuscriptRecordError(
                        f"cannot read manuscript FigureRecord {figure_id}: {exc}"
                    ) from exc
                _validate_record("figure", record)
                if record.get("figure_id") != figure_id:
                    raise ManuscriptRecordError(f"FigureRecord identity mismatch: {figure_id}")
                if record.get("figure_kind") != "figure":
                    continue
                caption = record.get("caption", "")
                caption_match = figure_pattern.match(caption.strip())
                if caption_match is None:
                    raise ManuscriptRecordError(
                        f"FigureRecord caption must begin with its numbered Figure label: {figure_id}"
                    )
                figure_number = int(caption_match.group(1))
                if figure_number in expected_by_number:
                    raise ManuscriptRecordError(
                        f"multiple immutable FigureRecords declare Figure number {figure_number}"
                    )
                outputs = record.get("outputs", {})
                selected_format = next(
                    (fmt for fmt in ("png", "tif") if fmt in outputs),
                    None,
                )
                if selected_format is None:
                    raise ManuscriptRecordError(
                        f"FigureRecord has no embeddable PNG/TIFF export: {figure_id}"
                    )
                image_ref = outputs[selected_format]
                _verify_project_file(
                    root, image_ref, label=f"FigureRecord {figure_id} embedded {selected_format}"
                )
                expected_by_number[figure_number] = (
                    figure_id, image_ref["sha256"].lower(), caption.strip()
                )
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        raise ManuscriptRecordError(f"cannot inspect Figure media in manuscript DOCX: {exc}") from exc

    if set(caption_blocks.values()) and not expected_by_number:
        raise ManuscriptRecordError("manuscript DOCX contains Figure captions with no registered Figure IDs")
    if set(number for number, _ in caption_blocks.values()) != set(expected_by_number):
        raise ManuscriptRecordError(
            "manuscript Figure captions must match every and only Figure ID declared by Passage records; "
            f"expected={sorted(expected_by_number)}, "
            f"found={sorted(number for number, _ in caption_blocks.values())}"
        )
    if len(image_blocks) != len(expected_by_number):
        raise ManuscriptRecordError(
            "manuscript embedded Figure images must match the declared FigureRecord set exactly; "
            f"expected={len(expected_by_number)}, found={len(image_blocks)}"
        )

    verified: list[dict[str, Any]] = []
    for paragraph_index, (number, actual_caption) in sorted(caption_blocks.items()):
        expected_id, expected_image_hash, expected_caption = expected_by_number[number]
        if re.sub(r"\s+", " ", actual_caption) != re.sub(r"\s+", " ", expected_caption):
            raise ManuscriptRecordError(
                f"Figure {number} DOCX caption differs from immutable FigureRecord {expected_id}"
            )
        image_paragraph_index = paragraph_index - 1
        image_hashes = image_blocks.get(image_paragraph_index)
        if image_hashes is None or len(image_hashes) != 1:
            raise ManuscriptRecordError(
                f"Figure {number} caption is not immediately preceded by exactly one embedded image"
            )
        if image_hashes[0].lower() != expected_image_hash:
            raise ManuscriptRecordError(
                f"Figure {number} embedded DOCX image bytes differ from registered FigureRecord {expected_id}"
            )
        verified.append({
            "figure_id": expected_id,
            "figure_number": number,
            "caption_paragraph_index": paragraph_index,
            "image_paragraph_index": image_paragraph_index,
            "embedded_image_sha256": image_hashes[0],
        })

    unpaired_images = sorted(set(image_blocks) - {item["image_paragraph_index"] for item in verified})
    if unpaired_images:
        raise ManuscriptRecordError(
            f"manuscript DOCX contains orphan Figure image paragraphs: {unpaired_images}"
        )
    return {
        "verified_figure_bindings": verified,
        "figure_binding_count": len(verified),
        "figure_media_hashes_verified": True,
        "figure_captions_verified": True,
    }


def _file_metadata(project_root: Path, path: str | Path, *, label: str) -> dict[str, Any]:
    candidate = Path(path).expanduser().resolve(strict=True)
    try:
        relative = candidate.relative_to(project_root).as_posix()
    except ValueError as exc:
        raise ManuscriptRecordError(f"{label} must be inside the manuscript project") from exc
    if not candidate.is_file():
        raise ManuscriptRecordError(f"{label} must be a regular file")
    data = candidate.read_bytes()
    return {"relative_path": relative, "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}


def _verify_passage_files_and_binding(project_root: Path, record: dict[str, Any]) -> None:
    _verify_project_file(project_root, record["content_package"], label=f"passage {record['passage_id']} content package")
    _verify_project_file(project_root, record["docx_file"], label=f"passage {record['passage_id']} DOCX")
    package_path = project_root / record["content_package"]["relative_path"]
    try:
        package = json.loads(package_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManuscriptRecordError(f"passage content package is unreadable: {record['passage_id']}") from exc
    if not isinstance(package, dict):
        raise ManuscriptRecordError(f"passage content package must be an object: {record['passage_id']}")
    bindings = package.get("passage_bindings", [])
    if not isinstance(bindings, list):
        raise ManuscriptRecordError(f"passage_bindings must be an array: {record['passage_id']}")
    matches = [item for item in bindings if isinstance(item, dict) and item.get("passage_id") == record["passage_id"]]
    if len(matches) != 1:
        raise ManuscriptRecordError(f"passage must have exactly one content-package binding: {record['passage_id']}")
    binding = matches[0]
    for key in ("slot", "paragraph_index", "claim_ids", "figure_ids"):
        if binding.get(key) != record.get(key):
            raise ManuscriptRecordError(f"passage {key} differs from its content-package binding: {record['passage_id']}")
    if binding.get("citation_ids", []) != record.get("citation_ids", []):
        raise ManuscriptRecordError(f"passage citation_ids differ from its content-package binding: {record['passage_id']}")
    document = package.get("document", {})
    components_value = document.get("components", []) if isinstance(document, dict) else []
    components = {item.get("slot"): item for item in components_value if isinstance(item, dict)}
    component = components.get(record["slot"], {})
    paragraphs = component.get("paragraphs", [])
    index = record["paragraph_index"]
    if not isinstance(index, int) or index < 0 or index >= len(paragraphs) or paragraphs[index] != record["text"]:
        raise ManuscriptRecordError(f"passage text differs from its content-package paragraph: {record['passage_id']}")
    if hashlib.sha256(record["text"].encode("utf-8")).hexdigest() != record["text_sha256"]:
        raise ManuscriptRecordError(f"passage text SHA-256 mismatch: {record['passage_id']}")
    package_figure_ids = _figure_ids_from_passage_bindings(bindings)
    _verify_docx_figure_bindings(
        project_root,
        project_root / record["docx_file"]["relative_path"],
        package_figure_ids,
    )
    docx_paragraphs = _docx_paragraph_records(project_root / record["docx_file"]["relative_path"])
    docx_index = record["docx_paragraph_index"]
    bookmark = record["bookmark"]
    occurrences = sum(bookmark in item["bookmarks"] for item in docx_paragraphs)
    if (
        not isinstance(docx_index, int) or docx_index < 0 or docx_index >= len(docx_paragraphs)
        or occurrences != 1 or bookmark != _passage_bookmark_name(record["passage_id"])
        or bookmark not in docx_paragraphs[docx_index]["bookmarks"]
        or docx_paragraphs[docx_index]["text"] != record["text"]
    ):
        raise ManuscriptRecordError(f"passage bookmark/text does not resolve uniquely in DOCX: {record['passage_id']}")




def _reference_bookmark_name(reference_id: str) -> str:
    return "smaf_reference_" + reference_id.removeprefix("REF-").replace("-", "_").replace(".", "_")


def _verify_reference_files_and_binding(project_root: Path, record: dict[str, Any]) -> None:
    _verify_project_file(project_root, record["content_package"], label=f"reference {record['reference_id']} content package")
    _verify_project_file(project_root, record["docx_file"], label=f"reference {record['reference_id']} DOCX")
    package_path = project_root / record["content_package"]["relative_path"]
    try:
        package = json.loads(package_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManuscriptRecordError(f"reference content package is unreadable: {record['reference_id']}") from exc
    items = package.get("references", []) if isinstance(package, dict) else []
    matches = [item for item in items if isinstance(item, dict) and item.get("reference_id") == record["reference_id"]]
    if len(matches) != 1:
        raise ManuscriptRecordError(f"reference must have exactly one content-package binding: {record['reference_id']}")
    item = matches[0]
    for key in ("citation_key","in_text_forms","source_type","bibliography_text","bibliography_paragraph_index","verification_status",
                "authors","year","title","container_title","volume","issue","pages","doi","url","verification_note"):
        if item.get(key) != record.get(key):
            raise ManuscriptRecordError(f"reference {key} differs from its content-package binding: {record['reference_id']}")
    if hashlib.sha256(record["bibliography_text"].encode("utf-8")).hexdigest() != record["bibliography_sha256"]:
        raise ManuscriptRecordError(f"reference bibliography SHA-256 mismatch: {record['reference_id']}")
    components = package.get("document", {}).get("components", [])
    comp = next((part for part in components if part.get("slot") == "references"), None)
    paragraphs = comp.get("paragraphs", []) if comp else []
    idx = record["bibliography_paragraph_index"]
    if not isinstance(idx,int) or idx<0 or idx>=len(paragraphs) or paragraphs[idx]!=record["bibliography_text"]:
        raise ManuscriptRecordError(f"reference text/index differs from bibliography component: {record['reference_id']}")
    bindings = package.get("passage_bindings", [])
    used = {r for b in bindings if isinstance(b,dict) for r in b.get("citation_ids",[])}
    declared = {x.get("reference_id") for x in items if isinstance(x,dict)}
    if used != declared:
        raise ManuscriptRecordError("content package Reference records do not match passage citation_ids")
    for binding in bindings:
        if record["reference_id"] in binding.get("citation_ids",[]):
            component = next((part for part in components if part.get("slot")==binding["slot"]), {})
            paragraph = component.get("paragraphs",[])[binding["paragraph_index"]]
            if not any(form in paragraph for form in record["in_text_forms"]):
                raise ManuscriptRecordError(f"reference in-text form is absent from its bound passage: {record['reference_id']}")
    docx = _docx_paragraph_records(project_root / record["docx_file"]["relative_path"])
    docx_idx, bookmark = record["docx_paragraph_index"], record["bookmark"]
    count = sum(bookmark in para["bookmarks"] for para in docx)
    if (not isinstance(docx_idx,int) or docx_idx<0 or docx_idx>=len(docx) or count!=1
        or bookmark!=_reference_bookmark_name(record["reference_id"])
        or bookmark not in docx[docx_idx]["bookmarks"] or docx[docx_idx]["text"]!=record["bibliography_text"]):
        raise ManuscriptRecordError(f"reference bookmark/text does not resolve uniquely in DOCX: {record['reference_id']}")




def _verify_review_files_and_binding(project_root: Path, record: dict[str, Any]) -> None:
    _verify_project_file(project_root, record["review_report_file"], label=f"review {record['review_id']} JSON report")
    _verify_project_file(project_root, record["validation_report_file"], label=f"review {record['review_id']} validation report")
    report_path = project_root / record["review_report_file"]["relative_path"]
    validation_path = project_root / record["validation_report_file"]["relative_path"]
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        validation = json.loads(validation_path.read_text(encoding="utf-8"))
        report_schema = json.loads((_schema_root() / "review_report.schema.json").read_text(encoding="utf-8"))
        validation_schema = json.loads((_schema_root() / "review_validation_report.schema.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManuscriptRecordError(f"Review report or validation schema is unreadable: {record['review_id']}") from exc
    try:
        jsonschema.Draft202012Validator(
            report_schema, format_checker=jsonschema.FormatChecker()
        ).validate(report)
        jsonschema.Draft202012Validator(
            validation_schema, format_checker=jsonschema.FormatChecker()
        ).validate(validation)
    except jsonschema.ValidationError as exc:
        raise ManuscriptRecordError(
            f"Review report/validation report violates its schema: {record['review_id']}: {exc.message}"
        ) from exc

    if (
        report.get("review_id") != record["review_id"]
        or report.get("reviewer_role") != record["reviewer_role"]
        or report.get("recommendation") != record["recommendation"]
        or report.get("manuscript_version") != record.get("manuscript_version")
        or sorted(report.get("reviewed_claim_ids", [])) != record["reviewed_claim_ids"]
    ):
        raise ManuscriptRecordError(f"Review record metadata differs from Worker B report: {record['review_id']}")

    report_meta = record["review_report_file"]
    if validation.get("review_report_file") != report_meta:
        raise ManuscriptRecordError(
            f"Review validation report does not bind the exact Worker B report bytes: {record['review_id']}"
        )
    if (
        validation.get("review_id") != record["review_id"]
        or validation.get("reviewer_role") != record["reviewer_role"]
        or validation.get("reviewed_claim_ids") != record["reviewed_claim_ids"]
        or validation.get("reviewed_evidence_ids") != record["reviewed_evidence_ids"]
        or validation.get("validated_reference_ids") != record["reference_ids"]
        or validation.get("validated_source_artifact_ids") != record["source_artifact_ids"]
        or validation.get("validation_status") != record["validation_status"]
        or validation.get("scientific_verdict") != "not_assessed"
        or validation.get("unverifiable_pairs") != record["unverifiable_pairs"]
        or validation.get("unresolved_reference_update_ids") != record["unresolved_reference_update_ids"]
    ):
        raise ManuscriptRecordError(
            f"Review record metadata differs from deterministic validation report: {record['review_id']}"
        )

    expected_pairs = {
        (item["claim_id"], item["evidence_id"])
        for item in report["literature_assessments"]
    }
    if len(expected_pairs) != len(report["literature_assessments"]):
        raise ManuscriptRecordError(f"Review report contains duplicate Claim/Evidence pairs: {record['review_id']}")
    if (
        len(report["literature_assessments"]) != record["literature_assessment_count"]
        or len(report["reference_update_reviews"]) != record["reference_update_review_count"]
        or sorted({item["crossref_audit_sha256"] for item in report["reference_update_reviews"]
                   if item.get("crossref_audit_sha256")}) != record["crossref_audit_sha256s"]
    ):
        raise ManuscriptRecordError(f"Review count or Crossref audit bindings differ from report: {record['review_id']}")

    derived_evidence_ids: set[str] = set()
    derived_reference_ids: set[str] = set()
    derived_artifact_ids: set[str] = set()
    for claim_id in record["reviewed_claim_ids"]:
        claim_path = project_root / "data" / "registry" / "manuscript_records" / "claims" / f"{claim_id}.json"
        if claim_path.is_symlink() or not claim_path.is_file():
            raise ManuscriptRecordError(f"Review references a missing Claim record: {claim_id}")
        try:
            claim = json.loads(claim_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManuscriptRecordError(f"cannot read Review Claim record: {claim_id}") from exc
        _validate_record("claim", claim)
        derived_evidence_ids.update(claim.get("supporting_evidence_ids", []))
        derived_evidence_ids.update(claim.get("contradictory_evidence_ids", []))
    for evidence_id in sorted(derived_evidence_ids):
        evidence_path = project_root / "data" / "registry" / "manuscript_records" / "evidence" / f"{evidence_id}.json"
        if evidence_path.is_symlink() or not evidence_path.is_file():
            raise ManuscriptRecordError(f"Review references a missing Evidence record: {evidence_id}")
        try:
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManuscriptRecordError(f"cannot read Review Evidence record: {evidence_id}") from exc
        _validate_record("evidence", evidence)
        if evidence.get("evidence_type") != "literature":
            continue
        reference_id = evidence["source"].get("reference_id")
        artifact_id = _verify_evidence_artifact_source(project_root, evidence)
        if not reference_id or not artifact_id:
            raise ManuscriptRecordError(f"Review Literature Evidence lacks its REF/ART binding: {evidence_id}")
        derived_reference_ids.add(reference_id)
        derived_artifact_ids.add(artifact_id)
    if (
        sorted(derived_evidence_ids) != record["reviewed_evidence_ids"]
        or sorted(derived_reference_ids) != record["reference_ids"]
        or sorted(derived_artifact_ids) != record["source_artifact_ids"]
    ):
        raise ManuscriptRecordError(f"Review source scope differs from immutable Claim/Evidence records: {record['review_id']}")


def register_passages_from_manuscript(
    project_root: str | Path, content_package_path: str | Path, docx_path: str | Path, *,
    change_request_id: str,
    prepared_reference_records: list[dict[str, Any]] | None = None,
    _blueprint_gate_token: object | None = None,
) -> dict[str, Any]:
    """Create immutable Passage/Reference records and all declared manuscript graph links."""
    root = Path(project_root).expanduser().resolve()
    from smaf.project.state import ProjectState
    try:
        request = ProjectState(root).get_change_request(change_request_id)
    except (OSError, ValueError) as exc:
        raise ManuscriptRecordError(
            f"change_request_id is not registered in this project: {change_request_id}"
        ) from exc
    from smaf.project.blueprint import BlueprintManager, WRITING_TASK_TYPES
    if (
        request.get("task_type") in WRITING_TASK_TYPES
        and _blueprint_gate_token is not _BLUEPRINT_GATE_PREVALIDATED_TOKEN
    ):
        try:
            BlueprintManager(root).require_approved()
        except ValueError as exc:
            raise ManuscriptRecordError(
                f"passage/reference registration is blocked by the approved Blueprint ART snapshot: {exc}"
            ) from exc
    package_input = Path(content_package_path).expanduser()
    docx_input = Path(docx_path).expanduser()
    package_path = (package_input if package_input.is_absolute() else root / package_input).resolve(strict=True)
    docx_file = (docx_input if docx_input.is_absolute() else root / docx_input).resolve(strict=True)
    package_meta = _file_metadata(root, package_path, label="content package")
    docx_meta = _file_metadata(root, docx_file, label="composed DOCX")
    try:
        package = json.loads(package_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManuscriptRecordError("content package is not valid JSON") from exc
    if not isinstance(package, dict) or not isinstance(package.get("document"), dict):
        raise ManuscriptRecordError("content package must contain a document object")
    bindings = package.get("passage_bindings", [])
    if not isinstance(bindings, list) or not bindings:
        raise ManuscriptRecordError("content package contains no passage_bindings")
    components_value = package["document"].get("components", [])
    if not isinstance(components_value, list):
        raise ManuscriptRecordError("content package document.components must be an array")
    components = {item.get("slot"): item for item in components_value if isinstance(item, dict)}
    docx_paragraphs = _docx_paragraph_records(docx_file)
    package_figure_ids = _figure_ids_from_passage_bindings(bindings)
    _verify_docx_figure_bindings(root, docx_file, package_figure_ids)
    graph = DependencyGraph(root)
    node_types = {item["node_id"]: item["node_type"] for item in graph.list_nodes()}
    if prepared_reference_records is None:
        from smaf.project.references import prepare_reference_records
        reference_records = prepare_reference_records(
            root, package_path, docx_file, content=package
        )
    else:
        reference_records = prepared_reference_records
    used_reference_ids = {
        reference_id for binding in bindings
        for reference_id in binding.get("citation_ids", [])
    }
    declared_reference_ids = {
        record.get("reference_id") for record in reference_records
        if isinstance(record, dict)
    }
    if used_reference_ids != declared_reference_ids:
        raise ManuscriptRecordError(
            "Reference records must match every and only Passage citation_ids; "
            f"missing={sorted(used_reference_ids-declared_reference_ids)}, "
            f"unused={sorted(declared_reference_ids-used_reference_ids)}"
        )
    if len(declared_reference_ids) != len(reference_records):
        raise ManuscriptRecordError("Reference records contain invalid or duplicate reference IDs")
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for binding in bindings:
        if not isinstance(binding, dict):
            raise ManuscriptRecordError("passage binding must be an object")
        passage_id = binding.get("passage_id")
        if not isinstance(passage_id, str) or passage_id in seen:
            raise ManuscriptRecordError("passage bindings contain an invalid or duplicate passage_id")
        seen.add(passage_id)
        component = components.get(binding.get("slot"), {})
        paragraph_index = binding.get("paragraph_index")
        paragraphs = component.get("paragraphs", [])
        if not isinstance(paragraph_index, int) or isinstance(paragraph_index, bool) or paragraph_index < 0 or paragraph_index >= len(paragraphs):
            raise ManuscriptRecordError(f"invalid passage paragraph location: {passage_id}")
        text = paragraphs[paragraph_index]
        bookmark = _passage_bookmark_name(passage_id)
        matches = [(index, item) for index, item in enumerate(docx_paragraphs) if bookmark in item["bookmarks"]]
        if len(matches) != 1 or matches[0][1]["text"] != text:
            raise ManuscriptRecordError(f"composed DOCX does not contain the exact bound passage: {passage_id}")
        claim_ids = binding.get("claim_ids", [])
        figure_ids = binding.get("figure_ids", [])
        for claim_id in claim_ids:
            if node_types.get(claim_id) != "claim":
                raise ManuscriptRecordError(f"passage references an unregistered Claim node: {claim_id}")
        for figure_id in figure_ids:
            if node_types.get(figure_id) != "figure_table":
                raise ManuscriptRecordError(f"passage references an unregistered Figure/Table node: {figure_id}")
        records.append({
            "passage_id": passage_id, "version": "1", "slot": binding["slot"],
            "paragraph_index": paragraph_index, "docx_paragraph_index": matches[0][0],
            "bookmark": bookmark, "text": text,
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "claim_ids": claim_ids, "figure_ids": figure_ids,
            "citation_ids": binding.get("citation_ids", []),
            "content_package": package_meta, "docx_file": docx_meta, "created_at": _now(),
        })
    registry = ManuscriptRecordRegistry(root)
    from smaf.project.state import ProjectState
    try:
        ProjectState(root).get_change_request(change_request_id)
    except (OSError, ValueError) as exc:
        raise ManuscriptRecordError(f"change_request_id is not registered in this project: {change_request_id}") from exc
    for record in reference_records:
        _validate_record("reference", record)
        reference_id = record["reference_id"]
        path = registry._record_path("reference", reference_id)
        if path.exists() or path.is_symlink() or reference_id in node_types:
            raise ManuscriptRecordError(
                f"reference record/node ID already exists; immutable records cannot be replaced: {reference_id}"
            )
        if record.get("content_package") != package_meta or record.get("docx_file") != docx_meta:
            raise ManuscriptRecordError(
                f"Reference files do not match the package and DOCX being registered: {reference_id}"
            )
    for record in records:
        _validate_record("passage", record)
        path = registry._record_path("passage", record["passage_id"])
        if path.exists() or path.is_symlink() or record["passage_id"] in node_types:
            raise ManuscriptRecordError(
                f"passage record/node ID already exists; immutable records cannot be replaced: {record['passage_id']}"
            )
    registered_references = [
        registry.register_reference(
            record, change_request_id=change_request_id,
            _blueprint_gate_token=_BLUEPRINT_GATE_PREVALIDATED_TOKEN,
        )
        for record in reference_records
    ]
    results = []
    for record in records:
        registered = registry.register_passage(
            record, change_request_id=change_request_id,
            _blueprint_gate_token=_BLUEPRINT_GATE_PREVALIDATED_TOKEN,
        )
        edges = []
        for claim_id in record["claim_ids"]:
            edges.append(graph.add_edge(claim_id, record["passage_id"], edge_type="described_by",
                reason="The registered manuscript paragraph describes this Claim.", change_request_id=change_request_id))
        for figure_id in record["figure_ids"]:
            edges.append(graph.add_edge(figure_id, record["passage_id"], edge_type="described_by",
                reason="The registered manuscript paragraph cites this Figure/Table.", change_request_id=change_request_id))
        for reference_id in record["citation_ids"]:
            edges.append(graph.add_edge(reference_id, record["passage_id"], edge_type="cited_by",
                reason="The registered manuscript paragraph contains an author-declared in-text citation to this Reference.",
                change_request_id=change_request_id))
        results.append({"record": registered, "edge_ids": [edge["edge_id"] for edge in edges]})
    return {
        "registered_passage_count": len(results),
        "passages": results,
        "registered_reference_count": len(registered_references),
        "references": registered_references,
    }

def _verify_evidence_artifact_source(
    project_root: Path, record: dict[str, Any]
) -> str | None:
    """Bind an explicitly project-local evidence source to one immutable ART record."""
    source = record.get("source", {})
    identifier = source.get("path_or_identifier")
    if not isinstance(identifier, str) or not identifier.strip():
        raise ManuscriptRecordError(
            f"evidence source path_or_identifier is empty: {record.get('evidence_id')}"
        )
    artifacts_root = project_root / "data" / "registry" / "artifacts"
    if artifacts_root.is_symlink():
        raise ManuscriptRecordError("artifact registry directory must not be a symlink")
    artifact_records: list[dict[str, Any]] = []
    if artifacts_root.is_dir():
        for path in sorted(artifacts_root.glob("ART-*.json")):
            if path.is_symlink():
                raise ManuscriptRecordError(f"artifact registry record is a symlink: {path.name}")
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ManuscriptRecordError(f"cannot read artifact registry record {path.name}: {exc}") from exc
            if isinstance(item, dict):
                artifact_records.append(item)
    matches = [
        item for item in artifact_records
        if identifier == item.get("artifact_id") or identifier == item.get("relative_path")
    ]
    requires_artifact = record.get("evidence_type") in {
        "supplied_data", "derived_analysis", "computational_output", "ml_output", "literature"
    }
    is_artifact_reference = identifier.startswith("ART-") or any(
        identifier == item.get("relative_path") for item in artifact_records
    )
    if not matches:
        if requires_artifact or is_artifact_reference:
            raise ManuscriptRecordError(
                f"evidence source does not resolve to exactly one registered ART record: "
                f"{record.get('evidence_id')} -> {identifier}"
            )
        return None
    if len(matches) != 1:
        raise ManuscriptRecordError(
            f"evidence source is ambiguous across ART records: {record.get('evidence_id')} -> {identifier}"
        )
    artifact = matches[0]
    artifact_id = artifact.get("artifact_id")
    if not isinstance(artifact_id, str) or not re.fullmatch(r"ART-[A-Za-z0-9._-]+", artifact_id):
        raise ManuscriptRecordError(f"invalid artifact identity for evidence source: {identifier}")
    expected_hash, expected_size = artifact.get("sha256"), artifact.get("size_bytes")
    supplied_hash = source.get("sha256")
    if (
        not isinstance(expected_hash, str)
        or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash)
        or not isinstance(expected_size, int)
        or isinstance(expected_size, bool)
        or expected_size < 0
    ):
        raise ManuscriptRecordError(f"ART record has invalid hash/size metadata: {artifact_id}")
    if not isinstance(supplied_hash, str) or supplied_hash.lower() != expected_hash.lower():
        raise ManuscriptRecordError(
            f"evidence source SHA-256 must match its ART registry record: {record.get('evidence_id')}"
        )
    relative = artifact.get("relative_path")
    if (
        not isinstance(relative, str) or not relative or "\\" in relative
        or Path(relative).is_absolute() or ".." in Path(relative).parts
    ):
        raise ManuscriptRecordError(f"ART record has an unsafe relative path: {artifact_id}")
    candidate = project_root / relative
    cursor = project_root
    for part in Path(relative).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ManuscriptRecordError(f"ART source path contains a symlink: {artifact_id}")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(project_root)
    except (OSError, ValueError) as exc:
        raise ManuscriptRecordError(f"ART source file is missing or outside project: {artifact_id}") from exc
    if (
        not resolved.is_file()
        or resolved.stat().st_size != expected_size
        or _sha256(resolved).lower() != expected_hash.lower()
    ):
        raise ManuscriptRecordError(f"ART source bytes no longer match registry record: {artifact_id}")
    return artifact_id


def verify_registered_manuscript_records(
    project_root: str | Path,
    *,
    node_records: dict[str, dict[str, Any]],
    relevant_node_ids: set[str] | list[str],
    active_edges: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Revalidate touched CLM/EVD records, schema/hash events and graph bindings."""
    root = Path(project_root).expanduser().resolve()
    registry_root = root / "data" / "registry" / "manuscript_records"
    event_root = registry_root / "events"
    events: list[dict[str, Any]] = []
    if event_root.exists():
        for path in sorted(event_root.glob("EVT-*.json")):
            if path.is_symlink():
                raise ManuscriptRecordError(f"manuscript registration event is a symlink: {path.name}")
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ManuscriptRecordError(f"cannot read manuscript registration event {path.name}: {exc}") from exc
            if isinstance(item, dict):
                if item.get("event_id") != path.stem:
                    raise ManuscriptRecordError(
                        f"manuscript registration event ID mismatch: {path.name}"
                    )
                events.append(item)

    verified: dict[str, list[str]] = {"claim": [], "evidence": [], "figure": [], "passage": [], "reference": [], "review": []}
    verified_source_artifacts: set[str] = set()
    incoming_supports: dict[str, set[str]] = {}
    linked_evidence_ids: set[str] = set()
    for edge in active_edges or []:
        upstream_id = edge.get("upstream_id")
        downstream_id = edge.get("downstream_id")
        if (
            edge.get("edge_type") == "supports"
            and node_records.get(upstream_id, {}).get("node_type") == "evidence"
            and node_records.get(downstream_id, {}).get("node_type") == "claim"
        ):
            incoming_supports.setdefault(downstream_id, set()).add(upstream_id)
            linked_evidence_ids.add(upstream_id)

    # Validate upstream EVD records linked to touched claims, even though they
    # are not necessarily in the downstream dependency-impact set.
    linked_passage_parents = {
        edge.get("upstream_id") for edge in (active_edges or [])
        if edge.get("downstream_id") in set(relevant_node_ids)
        and node_records.get(edge.get("downstream_id"), {}).get("node_type") == "manuscript_passage"
        and node_records.get(edge.get("upstream_id"), {}).get("node_type") in {"claim", "figure_table", "bibliographic_reference"}
    }
    linked_reference_passages = {
        edge.get("downstream_id") for edge in (active_edges or [])
        if edge.get("upstream_id") in set(relevant_node_ids)
        and node_records.get(edge.get("upstream_id"), {}).get("node_type") == "bibliographic_reference"
        and node_records.get(edge.get("downstream_id"), {}).get("node_type") == "manuscript_passage"
    }
    linked_literature_references = {
        edge.get("upstream_id") for edge in (active_edges or [])
        if edge.get("downstream_id") in (set(relevant_node_ids) | linked_evidence_ids)
        and edge.get("edge_type") == "documents"
        and node_records.get(edge.get("upstream_id"), {}).get("node_type") == "bibliographic_reference"
        and node_records.get(edge.get("downstream_id"), {}).get("node_type") == "evidence"
    }
    linked_review_parents = {
        edge.get("upstream_id") for edge in (active_edges or [])
        if edge.get("downstream_id") in set(relevant_node_ids)
        and edge.get("edge_type") == "reviewed_by"
        and node_records.get(edge.get("downstream_id"), {}).get("node_type") == "review_report"
    }
    linked_review_reports = {
        edge.get("downstream_id") for edge in (active_edges or [])
        if edge.get("upstream_id") in set(relevant_node_ids)
        and edge.get("edge_type") == "reviewed_by"
        and node_records.get(edge.get("downstream_id"), {}).get("node_type") == "review_report"
    }
    target_ids = (
        set(relevant_node_ids) | linked_evidence_ids | linked_passage_parents
        | linked_reference_passages | linked_literature_references
        | linked_review_parents | linked_review_reports
    )
    for node_id in sorted(target_ids):
        node = node_records.get(node_id)
        if node is None or node.get("node_type") not in {"claim", "evidence", "figure_table", "manuscript_passage", "bibliographic_reference", "review_report"}:
            continue
        record_type = (
            "figure" if node["node_type"] == "figure_table"
            else "passage" if node["node_type"] == "manuscript_passage"
            else "reference" if node["node_type"] == "bibliographic_reference"
            else "review" if node["node_type"] == "review_report"
            else node["node_type"]
        )
        spec = RECORDS[record_type]
        record_path = registry_root / spec["directory"] / f"{node_id}.json"
        if any(
            path.is_symlink()
            for path in (root / "data", root / "data" / "registry", registry_root,
                         record_path.parent, record_path)
        ) or not record_path.is_file():
            raise ManuscriptRecordError(
                f"dependency node has no regular immutable {record_type} record: {node_id}"
            )
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManuscriptRecordError(f"cannot read {record_type} record {node_id}: {exc}") from exc
        _validate_record(record_type, record)
        if record.get(spec["id_field"]) != node_id:
            raise ManuscriptRecordError(f"{record_type} record identity mismatch: {node_id}")
        if record_type == "evidence":
            artifact_id = _verify_evidence_artifact_source(root, record)
            if artifact_id:
                verified_source_artifacts.add(artifact_id)
            if record.get("evidence_type") == "literature":
                source = record.get("source", {})
                reference_id = source.get("reference_id")
                if not isinstance(reference_id, str) or not re.fullmatch(r"REF-[A-Za-z0-9_]{1,24}", reference_id):
                    raise ManuscriptRecordError(f"literature evidence lacks a stable Reference ID: {node_id}")
                if active_edges is None:
                    raise ManuscriptRecordError("literature evidence reconciliation requires active graph edges")
                linked_references = {
                    edge.get("upstream_id") for edge in active_edges
                    if edge.get("downstream_id") == node_id and edge.get("edge_type") == "documents"
                    and node_records.get(edge.get("upstream_id"), {}).get("node_type") == "bibliographic_reference"
                }
                if linked_references != {reference_id}:
                    raise ManuscriptRecordError(
                        f"literature evidence reference_id must match its every/only incoming documents edge: {node_id}"
                    )
        if record_type == "figure":
            _verify_project_file(root, record["source_script"], label=f"figure {node_id} source script")
            for fmt, item in record["outputs"].items():
                _verify_project_file(root, item, label=f"figure {node_id} {fmt}")
            qc_path = root / record["outputs"]["qc_json"]["relative_path"]
            try:
                qc = json.loads(qc_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ManuscriptRecordError(f"figure QC report is unreadable: {node_id}") from exc
            font_audit = qc.get("pdf_font_audit")
            audited_fonts = font_audit.get("fonts") if isinstance(font_audit, dict) else None
            if (
                qc.get("status") != "PASS_WITH_VISUAL_REVIEW"
                or qc.get("source_artifact_ids") != record["source_artifact_ids"]
                or qc.get("source_script") != record["source_script"]["relative_path"]
                or qc.get("source_script_sha256") != record["source_script"]["sha256"]
                or not isinstance(font_audit, dict)
                or font_audit.get("status") != "PASS"
                or not isinstance(audited_fonts, list)
                or not audited_fonts
                or any(
                    not isinstance(font, dict)
                    or font.get("embedded") is not True
                    or font.get("is_arial") is not True
                    or font.get("is_truetype") is not True
                    for font in audited_fonts
                )
            ):
                raise ManuscriptRecordError(
                    f"figure QC report does not bind the registered sources/script and embedded PDF fonts: {node_id}"
                )
            source_hashes = []
            for artifact_id in record["source_artifact_ids"]:
                artifact_path = root / "data" / "registry" / "artifacts" / f"{artifact_id}.json"
                if artifact_path.is_symlink() or not artifact_path.is_file():
                    raise ManuscriptRecordError(f"figure references an unregistered source ART: {artifact_id}")
                artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
                if artifact.get("artifact_id") != artifact_id:
                    raise ManuscriptRecordError(f"figure source ART identity mismatch: {artifact_id}")
                _verify_project_file(root, {
                    "relative_path": artifact.get("relative_path"),
                    "sha256": artifact.get("sha256"),
                    "size_bytes": artifact.get("size_bytes"),
                }, label=f"figure source {artifact_id}")
                verified_source_artifacts.add(artifact_id)
                source_hashes.append(artifact.get("sha256"))
            if qc.get("source_hashes") != source_hashes:
                raise ManuscriptRecordError(f"figure QC report source hashes do not match ART records: {node_id}")
            qc_files = qc.get("files")
            qc_hashes = qc.get("output_hashes")
            recorded_formats = set(record["outputs"]) - {"qc_json"}
            if (
                not isinstance(qc_files, dict)
                or not isinstance(qc_hashes, dict)
                or not {"pdf", "tif"}.issubset(recorded_formats)
                or set(qc_files) != recorded_formats
                or set(qc_hashes) != recorded_formats
            ):
                raise ManuscriptRecordError(
                    f"figure record outputs must match the QC-declared format set and include PDF/TIFF: {node_id}"
                )
            for fmt in sorted(recorded_formats):
                output_record = record["outputs"][fmt]
                recorded = (root / output_record["relative_path"]).resolve()
                reported = Path(qc_files.get(fmt, "")).resolve()
                if reported != recorded:
                    raise ManuscriptRecordError(f"figure QC report output path mismatch ({fmt}): {node_id}")
                hash_record = qc_hashes.get(fmt)
                if (
                    not isinstance(hash_record, dict)
                    or hash_record.get("sha256") != output_record["sha256"]
                    or hash_record.get("size_bytes") != output_record["size_bytes"]
                ):
                    raise ManuscriptRecordError(
                        f"figure QC report output hash/size differs from immutable Figure record ({fmt}): {node_id}"
                    )
            if record.get("figure_spec", {}).get("schema_version") == "1.0":
                from smaf.figures.policy import (
                    _validate,
                    effective_figure_policy_digest,
                    figure_policy_baseline_path,
                    verify_effective_figure_policy_sources,
                )
                spec_source = record.get("figure_spec_source")
                effective_policy = record.get("effective_policy")
                if not isinstance(spec_source, dict) or not isinstance(effective_policy, dict):
                    raise ManuscriptRecordError(
                        f"structured Figure record lacks its immutable FigureSpec/effective-policy files: {node_id}"
                    )
                _verify_project_file(root, spec_source, label=f"figure {node_id} FigureSpec source")
                spec_path = root / spec_source["relative_path"]
                try:
                    spec_file_value = json.loads(spec_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ManuscriptRecordError(f"structured FigureSpec source is unreadable: {node_id}") from exc
                if spec_file_value != record["figure_spec"]:
                    raise ManuscriptRecordError(
                        f"structured FigureSpec file does not match the immutable Figure record: {node_id}"
                    )
                if (
                    spec_file_value.get("source_artifact_ids") != record["source_artifact_ids"]
                    or spec_file_value.get("claim_ids") != record["claim_ids"]
                ):
                    raise ManuscriptRecordError(
                        f"structured FigureSpec sources/claims differ from the immutable Figure record: {node_id}"
                    )
                policy_file_record = effective_policy.get("record")
                policy_id = effective_policy.get("policy_id")
                if not isinstance(policy_file_record, dict) or not isinstance(policy_id, str):
                    raise ManuscriptRecordError(f"structured Figure record has invalid effective policy metadata: {node_id}")
                _verify_project_file(root, policy_file_record, label=f"figure {node_id} effective policy")
                policy_path = root / policy_file_record["relative_path"]
                try:
                    policy_record = json.loads(policy_path.read_text(encoding="utf-8"))
                    _validate(
                        policy_record,
                        "effective_figure_policy.schema.json",
                        "effective figure policy",
                    )
                    verify_effective_figure_policy_sources(root, policy_record)
                except Exception as exc:
                    raise ManuscriptRecordError(f"structured Figure effective policy is invalid: {node_id}: {exc}") from exc
                baseline_path = figure_policy_baseline_path()
                resolved_policy_values = policy_record.get("resolved_values")
                policy_formats = (
                    resolved_policy_values.get("output_formats")
                    if isinstance(resolved_policy_values, dict)
                    else None
                )
                if (
                    not isinstance(policy_formats, list)
                    or any(not isinstance(item, str) for item in policy_formats)
                    or len(policy_formats) != len(set(policy_formats))
                    or not {"pdf", "tif"}.issubset(policy_formats)
                    or not set(policy_formats).issubset({"pdf", "svg", "tif", "png"})
                    or set(policy_formats) != recorded_formats
                ):
                    raise ManuscriptRecordError(
                        f"Figure record output formats differ from the immutable effective policy: {node_id}"
                    )
                figure_stem = Path(record["outputs"]["pdf"]["relative_path"]).with_suffix("")
                stale_files = [
                    root / figure_stem.with_suffix(f".{extension}")
                    for extension in {"pdf", "svg", "tif", "png"} - set(policy_formats)
                    if (
                        (root / figure_stem.with_suffix(f".{extension}")).exists()
                        or (root / figure_stem.with_suffix(f".{extension}")).is_symlink()
                    )
                ]
                if stale_files:
                    raise ManuscriptRecordError(
                        f"Figure record project folder contains formats excluded by its effective policy: {node_id}"
                    )
                if (
                    policy_record.get("policy_id") != policy_id
                    or policy_id != f"FPOL-{effective_figure_policy_digest(policy_record)[:16]}"
                    or policy_record.get("figure_id") != record["figure_id"]
                    or policy_record.get("canonical_input_hashes", {}).get("figure_spec_sha256")
                    != spec_source["sha256"]
                    or policy_record.get("canonical_input_hashes", {}).get("baseline_sha256")
                    != _sha256(baseline_path)
                    or qc.get("effective_policy_id") != policy_id
                    or qc.get("effective_policy_path") != policy_file_record["relative_path"]
                    or qc.get("effective_policy_sha256") != policy_file_record["sha256"]
                    or qc.get("output_hashes") is None
                    or set(qc.get("output_hashes", {})) != set(policy_formats)
                    or set(qc.get("files", {})) != set(policy_formats)
                ):
                    raise ManuscriptRecordError(
                        f"FigureSpec, effective policy, canonical baseline and QC report are not consistently bound: {node_id}"
                    )
                if (
                    qc.get("figure_spec_path") != spec_source["relative_path"]
                    or qc.get("figure_spec_sha256") != spec_source["sha256"]
                ):
                    raise ManuscriptRecordError(
                        f"Figure QC report does not bind the registered FigureSpec source: {node_id}"
                    )
                semantic_assignments = record.get("semantic_assignments")
                if (
                    not isinstance(semantic_assignments, list)
                    or qc.get("semantic_assignments") != semantic_assignments
                ):
                    raise ManuscriptRecordError(
                        f"Figure QC report does not match the immutable semantic assignment list: {node_id}"
                    )
                palette = policy_record.get("resolved_values", {}).get("categorical_palette")
                if not isinstance(palette, list) or not palette:
                    raise ManuscriptRecordError(
                        f"effective figure policy has no categorical palette: {node_id}"
                    )
                palette_sha256 = hashlib.sha256(
                    json.dumps(
                        palette, ensure_ascii=False, separators=(",", ":")
                    ).encode("utf-8")
                ).hexdigest()
                required_entities = {
                    series.get("entity_id") or f"{series['source_artifact_id']}:{series['series_id']}"
                    for panel in spec_file_value["panels"]
                    for series in panel.get("series", [])
                }
                seen_entities: set[str] = set()
                from smaf.figures.semantics import _validate_assignment
                for assignment in semantic_assignments:
                    if not isinstance(assignment, dict):
                        raise ManuscriptRecordError(
                            f"figure semantic assignment is malformed: {node_id}"
                        )
                    entity_id = assignment.get("entity_id")
                    expected_path = (
                        Path("plans") / "figure_semantics" / "entities"
                        / f"{hashlib.sha256(str(entity_id).encode('utf-8')).hexdigest()}.json"
                    ).as_posix()
                    if (
                        not isinstance(entity_id, str)
                        or entity_id in seen_entities
                        or assignment.get("relative_path") != expected_path
                        or assignment.get("palette_sha256") != palette_sha256
                    ):
                        raise ManuscriptRecordError(
                            f"figure semantic assignment identity/path/palette is invalid: {node_id}"
                        )
                    _verify_project_file(
                        root, assignment, label=f"figure {node_id} semantic assignment {entity_id}"
                    )
                    semantic_path = root / expected_path
                    try:
                        semantic_record = json.loads(semantic_path.read_text(encoding="utf-8"))
                        _validate_assignment(semantic_record)
                    except Exception as exc:
                        raise ManuscriptRecordError(
                            f"figure semantic assignment record is invalid: {entity_id}: {exc}"
                        ) from exc
                    if (
                        semantic_record.get("entity_id") != entity_id
                        or semantic_record.get("colour_hex") != assignment.get("colour_hex")
                        or semantic_record.get("palette_sha256") != palette_sha256
                        or assignment.get("colour_hex") not in palette
                    ):
                        raise ManuscriptRecordError(
                            f"figure semantic assignment does not match the effective palette: {entity_id}"
                        )
                    seen_entities.add(entity_id)
                if seen_entities != required_entities:
                    raise ManuscriptRecordError(
                        f"Figure semantic assignments must cover every and only FigureSpec series entity: {node_id}"
                    )
        if record_type == "figure" and active_edges is not None:
            declared_claims = set(record["claim_ids"])
            linked_claims = {
                edge.get("upstream_id") for edge in active_edges
                if edge.get("downstream_id") == node_id and edge.get("edge_type") == "illustrates"
                and node_records.get(edge.get("upstream_id"), {}).get("node_type") == "claim"
            }
            if declared_claims != linked_claims:
                raise ManuscriptRecordError(
                    f"figure claim_ids must match every and only active incoming illustrates edges: {node_id}"
                )
            incoming_figure_sources = [
                edge for edge in active_edges
                if edge.get("downstream_id") == node_id and edge.get("edge_type") in {"derived_from", "depends_on"}
            ]
            graph_sources: set[str] = set()
            pending = [edge.get("upstream_id") for edge in incoming_figure_sources]
            visited_sources: set[str] = set()
            while pending:
                source_id = pending.pop()
                if source_id in visited_sources:
                    continue
                visited_sources.add(source_id)
                source_node = node_records.get(source_id, {})
                source_type = source_node.get("node_type")
                if source_type in {"source_artifact", "derived_artifact"}:
                    graph_sources.add(source_id)
                elif source_type == "analysis":
                    pending.extend(
                        edge.get("upstream_id") for edge in active_edges
                        if edge.get("downstream_id") == source_id
                        and edge.get("edge_type") in {"derived_from", "depends_on"}
                    )
                else:
                    raise ManuscriptRecordError(
                        f"figure source lineage contains an unsupported node: {node_id} -> {source_id}"
                    )
            if graph_sources != set(record["source_artifact_ids"]):
                raise ManuscriptRecordError(
                    f"figure source_artifact_ids must match the complete graph ART ancestry: {node_id}"
                )
        if record_type == "reference":
            _verify_reference_files_and_binding(root, record)
        if record_type == "review":
            _verify_review_files_and_binding(root, record)
            if active_edges is None:
                raise ManuscriptRecordError("Review reconciliation requires active graph edges")
            expected_reviewed = (
                set(record["reviewed_claim_ids"]) | set(record["reviewed_evidence_ids"])
                | set(record["reference_ids"]) | set(record["source_artifact_ids"])
            )
            actual_reviewed = {
                edge.get("upstream_id") for edge in active_edges
                if edge.get("downstream_id") == node_id and edge.get("edge_type") == "reviewed_by"
            }
            if actual_reviewed != expected_reviewed:
                raise ManuscriptRecordError(
                    f"Review scope must match every and only incoming reviewed_by links: {node_id}"
                )
            expected_types = {}
            expected_types.update({item: "claim" for item in record["reviewed_claim_ids"]})
            expected_types.update({item: "evidence" for item in record["reviewed_evidence_ids"]})
            expected_types.update({item: "bibliographic_reference" for item in record["reference_ids"]})
            expected_types.update({
                item: node_records.get(item, {}).get("node_type")
                for item in record["source_artifact_ids"]
            })
            for upstream_id, expected_type in expected_types.items():
                actual_type = node_records.get(upstream_id, {}).get("node_type")
                if actual_type != expected_type or (
                    upstream_id in record["source_artifact_ids"]
                    and actual_type not in {"source_artifact", "derived_artifact"}
                ):
                    raise ManuscriptRecordError(
                        f"Review reviewed_by parent has the wrong registered node type: {upstream_id}"
                    )
        if record_type == "passage":
            _verify_passage_files_and_binding(root, record)
            if active_edges is not None:
                linked_references = {
                    edge.get("upstream_id") for edge in active_edges
                    if edge.get("downstream_id") == node_id and edge.get("edge_type") == "cited_by"
                    and node_records.get(edge.get("upstream_id"), {}).get("node_type") == "bibliographic_reference"
                }
                if linked_references != set(record.get("citation_ids", [])):
                    raise ManuscriptRecordError(f"passage citation_ids must match every and only incoming Reference links: {node_id}")
                linked_claims = {
                    edge.get("upstream_id") for edge in active_edges
                    if edge.get("downstream_id") == node_id
                    and edge.get("edge_type") in {"described_by", "supports"}
                    and node_records.get(edge.get("upstream_id"), {}).get("node_type") == "claim"
                }
                linked_figures = {
                    edge.get("upstream_id") for edge in active_edges
                    if edge.get("downstream_id") == node_id and edge.get("edge_type") == "described_by"
                    and node_records.get(edge.get("upstream_id"), {}).get("node_type") == "figure_table"
                }
                if linked_claims != set(record["claim_ids"]):
                    raise ManuscriptRecordError(f"passage claim_ids must match every and only incoming Claim links: {node_id}")
                if linked_figures != set(record["figure_ids"]):
                    raise ManuscriptRecordError(f"passage figure_ids must match every and only incoming Figure/Table links: {node_id}")
        if record_type == "claim" and active_edges is not None:
            declared = record.get("supporting_evidence_ids", [])
            if (
                not isinstance(declared, list)
                or any(not isinstance(item, str) for item in declared)
                or len(declared) != len(set(declared))
                or set(declared) != incoming_supports.get(node_id, set())
            ):
                raise ManuscriptRecordError(
                    "claim supporting_evidence_ids must match every and only active incoming "
                    f"supports edge from evidence nodes: {node_id}"
                )
            contradictory = record.get("contradictory_evidence_ids", [])
            if (
                not isinstance(contradictory, list)
                or any(not isinstance(item, str) for item in contradictory)
                or len(contradictory) != len(set(contradictory))
                or set(contradictory) & set(declared)
            ):
                raise ManuscriptRecordError(
                    f"claim contradictory_evidence_ids must be unique and disjoint from supporting evidence: {node_id}"
                )
        matches = [
            item for item in events
            if item.get("event_type") == f"{record_type}_record_registered"
            and item.get("record_id") == node_id
        ]
        if len(matches) != 1:
            raise ManuscriptRecordError(
                f"{record_type} record must have exactly one append-only registration event: {node_id}"
            )
        event = matches[0]
        relative = record_path.relative_to(root).as_posix()
        if (
            event.get("record_type") != record_type
            or event.get("record_relative_path") != relative
            or event.get("record_sha256") != _sha256(record_path)
            or not isinstance(event.get("change_request_id"), str)
            or not re.fullmatch(r"CR-[A-Za-z0-9._-]+", event["change_request_id"])
        ):
            raise ManuscriptRecordError(
                f"{record_type} registration event does not match immutable record bytes: {node_id}"
            )
        graph_event_root = root / "state" / "dependencies" / "events"
        if graph_event_root.is_symlink():
            raise ManuscriptRecordError("dependency graph event directory must not be a symlink")
        graph_registrations = []
        if graph_event_root.is_dir():
            for graph_path in graph_event_root.glob("EVT-*.json"):
                if graph_path.is_symlink():
                    raise ManuscriptRecordError(
                        f"dependency registration event is a symlink: {graph_path.name}"
                    )
                try:
                    graph_event = json.loads(graph_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ManuscriptRecordError(
                        f"cannot read dependency registration event {graph_path.name}: {exc}"
                    ) from exc
                if (
                    isinstance(graph_event, dict)
                    and graph_event.get("event_type") == "dependency_node_registered"
                    and graph_event.get("node_id") == node_id
                ):
                    graph_registrations.append(graph_event)
        if (
            len(graph_registrations) != 1
            or graph_registrations[0].get("change_request_id") != event.get("change_request_id")
        ):
            raise ManuscriptRecordError(
                f"{record_type} record and dependency-node registration must share one Change Request: {node_id}"
            )
        try:
            from smaf.project.state import ProjectState
            ProjectState(root).get_change_request(event["change_request_id"])
        except (OSError, ValueError) as exc:
            raise ManuscriptRecordError(
                f"{record_type} registration references an unknown Change Request: {node_id}"
            ) from exc
        verified[record_type].append(node_id)

    return {
        "claim_record_ids_verified": verified["claim"],
        "evidence_record_ids_verified": verified["evidence"],
        "figure_record_ids_verified": verified["figure"],
        "passage_record_ids_verified": verified["passage"],
        "reference_record_ids_verified": verified["reference"],
        "review_record_ids_verified": verified["review"],
        "record_schemas_verified": True,
        "registration_events_verified": True,
        "evidence_source_artifact_ids_verified": sorted(verified_source_artifacts),
        "evidence_source_hashes_verified": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Register immutable SMAF claim/evidence records against canonical schemas."
    )
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--change-request-id")
    sub = parser.add_subparsers(dest="record_type", required=True)
    for record_type in RECORDS:
        if record_type in {"passage", "review"}:
            continue
        command = sub.add_parser(f"register-{record_type}")
        command.add_argument("--record-json", required=True, type=Path)
    passage_command = sub.add_parser("register-passages")
    passage_command.add_argument("--content-package", required=True, type=Path)
    passage_command.add_argument("--docx", required=True, type=Path)
    verify_command = sub.add_parser("verify")
    verify_command.add_argument("--all", action="store_true", help="verify every dependency-graph node with a manuscript record")
    verify_command.add_argument("--node-id", action="append", default=[], help="verify a specific record and its dependency scope; repeatable")
    args = parser.parse_args()
    try:
        if args.record_type == "verify":
            if args.all and args.node_id:
                raise ManuscriptRecordError("verify accepts either --all or --node-id, not both")
            if not args.all and not args.node_id:
                raise ManuscriptRecordError("verify requires --all or at least one --node-id")
            graph = DependencyGraph(args.project_root)
            node_records = {item["node_id"]: item for item in graph.list_nodes()}
            relevant_ids = set(node_records) if args.all else set(args.node_id)
            unknown_ids = sorted(relevant_ids - set(node_records))
            if unknown_ids:
                raise ManuscriptRecordError(f"verify references unknown dependency nodes: {unknown_ids}")
            result = verify_registered_manuscript_records(
                args.project_root,
                node_records=node_records,
                relevant_node_ids=relevant_ids,
                active_edges=graph.list_edges(),
            )
        elif not args.change_request_id:
            raise ManuscriptRecordError("register commands require --change-request-id")
        elif args.record_type == "register-passages":
            result = register_passages_from_manuscript(
                args.project_root, args.content_package, args.docx,
                change_request_id=args.change_request_id,
            )
        else:
            payload = json.loads(args.record_json.read_text(encoding="utf-8"))
            result = ManuscriptRecordRegistry(args.project_root).register(
                args.record_type.removeprefix("register-"), payload,
                change_request_id=args.change_request_id
            )
    except (OSError, json.JSONDecodeError, ManuscriptRecordError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
