"""Deterministic file inventory, SHA-256 provenance and conservative format hints.

This module does not decode scientific arrays. It provides a low-cost, local
inventory so OpenCode can route files to specialist readers without an LLM.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = "1.0.0"
DEFAULT_IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache"}

SIGNATURE_FORMATS = (
    (b"%PDF-", "pdf"),
    (b"CPYUA", "origin_opju"),
    (b"CPYA", "origin_opj"),
    (b"\x89HDF\r\n\x1a\n", "hdf5"),
    (b"##JCAMP-DX=", "jcamp_dx"),
    (b"##TITLE=", "jcamp_dx"),
    (b"RAW1.01", "bruker_xrd_raw"),
    (b"RAW4.00", "bruker_xrd_raw"),
)


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Hash a file in bounded memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def detect_format(path: Path, header: bytes | None = None) -> dict[str, Any]:
    """Return a conservative format hint; never treats ambiguous extensions as proof."""
    if header is None:
        try:
            with path.open("rb") as stream:
                header = stream.read(8192)
        except OSError as exc:
            return {
                "format_id": "unknown",
                "confidence": "unknown",
                "method": "read_error",
                "notes": [str(exc)],
            }

    suffix = path.suffix.lower()
    for signature, format_id in SIGNATURE_FORMATS:
        if header.startswith(signature):
            return {
                "format_id": format_id,
                "confidence": "content_signature",
                "method": "magic_bytes",
                "notes": [],
            }

    # Text signatures can follow a UTF-8 BOM or leading whitespace/comments.
    text_head = header.decode("utf-8-sig", errors="replace").lstrip()
    if text_head.startswith("# XDI/"):
        return {
            "format_id": "xdi",
            "confidence": "content_signature",
            "method": "text_header",
            "notes": [],
        }

    if suffix == ".xrdml":
        return {"format_id": "panalytical_xrdml", "confidence": "extension_candidate", "method": "extension", "notes": ["XML structure must be validated"]}
    if suffix == ".brml" and header.startswith(b"PK"):
        return {"format_id": "bruker_brml", "confidence": "extension_and_container", "method": "zip_signature", "notes": ["BRML members must be validated"]}
    if suffix == ".rasx" and header.startswith(b"PK"):
        return {"format_id": "rigaku_rasx", "confidence": "extension_and_container", "method": "zip_signature", "notes": ["RASX members must be validated"]}
    if suffix in {".xlsx", ".xlsm"} and header.startswith(b"PK"):
        return {"format_id": "excel_workbook", "confidence": "extension_and_container", "method": "zip_signature", "notes": []}
    if suffix in {".h5", ".hdf5", ".nxs"}:
        return {"format_id": "hdf5_candidate", "confidence": "extension_candidate", "method": "extension", "notes": ["HDF5 signature was not confirmed; modality is not implied by HDF5"]}
    if suffix == ".wdf":
        return {"format_id": "renishaw_wdf_candidate", "confidence": "extension_candidate", "method": "extension", "notes": ["Validate WDF version and reader assurance"]}
    if suffix in {".wip", ".wid"}:
        return {"format_id": "witec_candidate", "confidence": "extension_candidate", "method": "extension", "notes": ["Validate WITec version and associated project/data files"]}
    if suffix in {".opj", ".opju"}:
        return {"format_id": "origin_candidate", "confidence": "extension_candidate", "method": "extension", "notes": ["Origin signature did not match the expected CPYA/CPYUA header"]}
    if suffix == ".raw":
        return {"format_id": "raw_ambiguous", "confidence": "ambiguous", "method": "extension", "notes": ["Do not assume Bruker XRD; inspect signature and instrument context"]}
    if suffix == ".spc":
        return {"format_id": "spc_ambiguous", "confidence": "ambiguous", "method": "extension", "notes": ["SPC can be used by different spectroscopy/electron-paramagnetic-resonance formats"]}
    if suffix in {".jdx", ".dx"} and ("##JCAMP-DX=" in text_head or "##TITLE=" in text_head):
        return {"format_id": "jcamp_dx", "confidence": "content_signature", "method": "text_header", "notes": []}
    if suffix in {".csv", ".tsv", ".txt", ".dat", ".xy", ".xye"}:
        return {"format_id": "delimited_text_candidate", "confidence": "extension_candidate", "method": "extension", "notes": ["Inspect delimiter, comments, decimal separator, header and units"]}
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}:
        return {"format_id": "image", "confidence": "extension_candidate", "method": "extension", "notes": ["Image pixels are not scientific numeric data unless calibrated/annotated"]}
    if suffix == ".pdf":
        return {"format_id": "pdf_candidate", "confidence": "extension_candidate", "method": "extension", "notes": ["Check PDF signature and inspect text/image pages separately"]}
    if suffix == ".json":
        return {"format_id": "json", "confidence": "extension_candidate", "method": "extension", "notes": []}
    if suffix == ".xml":
        return {"format_id": "xml_candidate", "confidence": "extension_candidate", "method": "extension", "notes": ["Schema and experiment type unknown"]}
    if suffix == ".prj":
        return {"format_id": "prj_ambiguous", "confidence": "ambiguous", "method": "extension", "notes": ["May be Athena or an unrelated project format; inspect content"]}
    if suffix in {".0", ".1", ".2", ".3"}:
        return {"format_id": "numeric_extension_ambiguous", "confidence": "ambiguous", "method": "extension", "notes": ["Numeric suffix may be Bruker OPUS or another instrument export"]}
    return {"format_id": "unknown", "confidence": "unknown", "method": "none", "notes": ["No registered signature or extension hint"]}


def inventory_directory(
    root: str | Path,
    *,
    hash_files: bool = True,
    ignored_dirs: Iterable[str] = DEFAULT_IGNORED_DIRS,
    exclude_globs: Iterable[str] = (),
    exclude_paths: Iterable[str | Path] = (),
) -> list[dict[str, Any]]:
    """Inventory files recursively without following symlinks or modifying inputs."""
    base = Path(root).expanduser().resolve()
    if not base.is_dir():
        raise NotADirectoryError(f"inventory root is not a directory: {base}")

    ignored = set(ignored_dirs)
    patterns = tuple(exclude_globs)
    excluded_abs = {Path(p).expanduser().resolve() for p in exclude_paths}
    records: list[dict[str, Any]] = []

    for current, dirnames, filenames in os.walk(base, topdown=True, followlinks=False):
        current_path = Path(current)
        dirnames[:] = sorted(
            name for name in dirnames
            if name not in ignored and not (current_path / name).is_symlink()
        )
        for filename in sorted(filenames):
            path = current_path / filename
            try:
                rel = path.relative_to(base).as_posix()
            except ValueError:
                continue
            if path.resolve(strict=False) in excluded_abs:
                continue
            if any(fnmatch.fnmatch(rel, pattern) for pattern in patterns):
                continue

            if path.is_symlink():
                records.append({
                    "schema_version": SCHEMA_VERSION,
                    "artifact_id": None,
                    "relative_path": rel,
                    "kind": "symlink",
                    "size_bytes": None,
                    "sha256": None,
                    "format": {"format_id": "not_read", "confidence": "not_applicable", "method": "symlink", "notes": ["Symlink target was not followed"]},
                    "status": "SYMLINK_NOT_FOLLOWED",
                })
                continue

            try:
                stat = path.stat()
                if not path.is_file():
                    continue
                fmt = detect_format(path)
                digest = sha256_file(path) if hash_files else None
                records.append({
                    "schema_version": SCHEMA_VERSION,
                    "artifact_id": f"ART-{digest[:16]}" if digest else None,
                    "relative_path": rel,
                    "kind": "file",
                    "size_bytes": stat.st_size,
                    "sha256": digest,
                    "format": fmt,
                    "status": "HASHED" if hash_files else "INVENTORIED",
                })
            except OSError as exc:
                records.append({
                    "schema_version": SCHEMA_VERSION,
                    "artifact_id": None,
                    "relative_path": rel,
                    "kind": "file",
                    "size_bytes": None,
                    "sha256": None,
                    "format": {"format_id": "unknown", "confidence": "unknown", "method": "read_error", "notes": [str(exc)]},
                    "status": "READ_ERROR",
                })

    return sorted(records, key=lambda item: item["relative_path"])


def write_jsonl(records: Iterable[dict[str, Any]], output: str | Path) -> Path:
    """Write inventory atomically as UTF-8 JSON Lines."""
    target = Path(output).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        for record in records:
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    temporary.replace(target)
    return target


def _is_existing_inventory(path: Path) -> bool:
    """Return True only when an existing output looks like a SMAF JSONL inventory."""
    try:
        with path.open("r", encoding="utf-8") as stream:
            first = next((line for line in stream if line.strip()), "")
        record = json.loads(first)
    except (OSError, StopIteration, json.JSONDecodeError):
        return False
    return (
        isinstance(record, dict)
        and record.get("schema_version") == SCHEMA_VERSION
        and {"relative_path", "format", "status"}.issubset(record)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="research project directory to inventory")
    parser.add_argument("--output", required=True, type=Path, help="JSONL output path; must not overwrite a raw input")
    parser.add_argument("--no-hash", action="store_true", help="skip SHA-256 (not recommended for reproducible ingestion)")
    parser.add_argument("--exclude-dir", action="append", default=[], help="directory name to skip; may be repeated")
    parser.add_argument("--exclude-glob", action="append", default=[], help="relative-path glob to skip; may be repeated")
    args = parser.parse_args()

    root = args.root.expanduser().resolve()
    output = args.output.expanduser().resolve()
    try:
        relative_output = output.relative_to(root)
    except ValueError:
        relative_output = None

    if relative_output and any(part.lower() in {"raw", "original"} for part in relative_output.parts[:-1]):
        parser.error("inventory output must not be placed inside a raw/original input directory")
    if output.exists() and not _is_existing_inventory(output):
        parser.error("refusing to overwrite an existing file that is not a SMAF inventory")

    records = inventory_directory(
        root,
        hash_files=not args.no_hash,
        ignored_dirs=DEFAULT_IGNORED_DIRS.union(args.exclude_dir),
        exclude_globs=args.exclude_glob,
        exclude_paths=[output],
    )
    write_jsonl(records, output)
    summary = {
        "root": str(args.root.expanduser().resolve()),
        "output": str(output),
        "files": len(records),
        "hashed": sum(record["status"] == "HASHED" for record in records),
        "symlinks_not_followed": sum(record["status"] == "SYMLINK_NOT_FOLLOWED" for record in records),
        "read_errors": sum(record["status"] == "READ_ERROR" for record in records),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if summary["read_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
