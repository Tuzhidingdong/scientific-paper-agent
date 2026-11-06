"""Check manifest-declared submission files.

This utility checks file presence, safe relative paths, optional size limits, and
optional SHA-256 values. It does not decide whether journal requirements are
current, complete, or correctly interpreted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_inside(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    base = root.resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"path escapes package root: {relative}") from exc
    return candidate


def audit_manifest(manifest: dict[str, Any], root: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    files = manifest.get("files")
    if not isinstance(files, list):
        raise ValueError("manifest field 'files' must be a list")

    for index, item in enumerate(files):
        if not isinstance(item, dict):
            findings.append({"item": str(index), "status": "FAIL", "reason": "entry must be an object"})
            continue

        rel = item.get("path")
        role = item.get("role", f"file_{index}")
        requirement = item.get("requirement", "mandatory")
        applies = item.get("condition_applies")

        if not isinstance(rel, str) or not rel.strip():
            findings.append({"item": role, "status": "FAIL", "reason": "missing or invalid path"})
            continue
        if requirement not in {"mandatory", "conditional", "optional"}:
            findings.append({"item": role, "path": rel, "status": "FAIL", "reason": "invalid requirement class"})
            continue
        if requirement == "conditional" and applies is None:
            findings.append({"item": role, "path": rel, "status": "NEEDS_AUTHOR_INPUT", "reason": "conditional applicability is unknown"})
            continue
        if requirement == "conditional" and applies is False:
            findings.append({"item": role, "path": rel, "status": "NOT_APPLICABLE", "reason": "recorded condition does not apply"})
            continue

        try:
            path = resolve_inside(root, rel)
        except (ValueError, OSError) as exc:
            findings.append({"item": role, "path": rel, "status": "FAIL", "reason": str(exc)})
            continue

        if not path.is_file():
            status = "OPTIONAL_MISSING" if requirement == "optional" else "FAIL"
            findings.append({"item": role, "path": rel, "status": status, "reason": "file not found"})
            continue

        size_bytes = path.stat().st_size
        max_size_mb = item.get("max_size_mb")
        if max_size_mb is not None and size_bytes > float(max_size_mb) * 1024 * 1024:
            findings.append({"item": role, "path": rel, "status": "FAIL", "reason": f"file exceeds max_size_mb ({size_bytes} bytes)"})
            continue

        actual_hash = sha256_file(path)
        expected_hash = item.get("expected_sha256")
        if expected_hash and actual_hash.lower() != str(expected_hash).lower():
            findings.append({
                "item": role, "path": rel, "status": "FAIL",
                "reason": "SHA-256 mismatch", "expected_sha256": expected_hash,
                "actual_sha256": actual_hash
            })
            continue

        findings.append({"item": role, "path": rel, "status": "PASS", "size_bytes": size_bytes, "sha256": actual_hash})

    blocking = any(x["status"] == "FAIL" for x in findings)
    needs_input = any(x["status"] == "NEEDS_AUTHOR_INPUT" for x in findings)
    optional_missing = sum(x["status"] == "OPTIONAL_MISSING" for x in findings)
    overall = "NOT_READY" if blocking else ("NEEDS_AUTHOR_INPUT" if needs_input else "FILE_INVENTORY_PASS")

    return {
        "journal": manifest.get("journal", "unspecified"),
        "article_type": manifest.get("article_type", "unspecified"),
        "submission_stage": manifest.get("submission_stage", "unknown"),
        "overall_status": overall,
        "summary": {
            "total_entries": len(files),
            "passed": sum(x["status"] == "PASS" for x in findings),
            "failed": sum(x["status"] == "FAIL" for x in findings),
            "needs_author_input": sum(x["status"] == "NEEDS_AUTHOR_INPUT" for x in findings),
            "optional_missing": optional_missing
        },
        "findings": findings,
        "scope_note": (
            "Deterministic file-inventory/integrity check only. It does not verify "
            "that journal rules in the manifest are current or complete."
        )
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="JSON submission manifest")
    parser.add_argument("--root", default=Path.cwd(), type=Path, help="submission package root")
    parser.add_argument("--output", type=Path, help="optional JSON report path")
    args = parser.parse_args()

    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        report = audit_manifest(manifest, args.root)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        print(json.dumps({"overall_status": "INVALID_INPUT", "error": str(exc)}, indent=2))
        return 2

    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 1 if report["overall_status"] == "NOT_READY" else 0


if __name__ == "__main__":
    sys.exit(main())
