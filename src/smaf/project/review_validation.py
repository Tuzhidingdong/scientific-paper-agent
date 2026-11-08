"""Deterministic validation of Worker B literature assessments against SMAF records.

Checks report completeness, identity, graph links, file hashes, excerpt and
source-locator correspondence. It never assesses scientific support or truth.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import jsonschema

from smaf.project.dependencies import DependencyGraph
from smaf.project.records import (
    ManuscriptRecordError,
    _normalise_doi,
    _schema_root,
    _validate_record,
    _verify_evidence_artifact_source,
    verify_registered_manuscript_records,
)

TOOL_VERSION = "0.1.0"
LOCATOR_FIELDS = ("page", "section", "figure", "table", "supporting_information_location")


class ReviewValidationError(ValueError):
    """A Worker B report cannot be reconciled to registered project evidence."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _normalise_excerpt(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _read_record(root: Path, folder: str, record_id: str, record_type: str) -> dict[str, Any]:
    path = root / "data" / "registry" / "manuscript_records" / folder / f"{record_id}.json"
    if any(item.is_symlink() for item in (
        root / "data", root / "data" / "registry",
        root / "data" / "registry" / "manuscript_records",
        path.parent, path,
    )) or not path.is_file():
        raise ReviewValidationError(f"missing or unsafe {record_type} record: {record_id}")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewValidationError(f"cannot read {record_type} record {record_id}: {exc}") from exc
    try:
        _validate_record(record_type, record)
    except ManuscriptRecordError as exc:
        raise ReviewValidationError(str(exc)) from exc
    field = {"claim": "claim_id", "evidence": "evidence_id", "reference": "reference_id"}[record_type]
    if record.get(field) != record_id:
        raise ReviewValidationError(f"{record_type} record filename/ID mismatch: {record_id}")
    return record


def _validate_schema(report: Any) -> None:
    path = _schema_root() / "review_report.schema.json"
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(report)
    except jsonschema.ValidationError as exc:
        location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
        raise ReviewValidationError(
            f"review report violates review_report.schema.json at {location}: {exc.message}"
        ) from exc
    except (OSError, json.JSONDecodeError, jsonschema.SchemaError) as exc:
        raise ReviewValidationError(f"cannot validate review_report.schema.json: {exc}") from exc


def audit_review_report(project_root: str | Path, report: dict[str, Any]) -> dict[str, Any]:
    """Validate one Worker B assessment for each reviewed Claim/Literature-EVD pair."""
    root = Path(project_root).expanduser().resolve(strict=True)
    _validate_schema(report)
    reviewed_claim_ids = report["reviewed_claim_ids"]
    assessments = report["literature_assessments"]
    if len(reviewed_claim_ids) != len(set(reviewed_claim_ids)):
        raise ReviewValidationError("reviewed_claim_ids contains duplicates")

    claims = {
        claim_id: _read_record(root, "claims", claim_id, "claim")
        for claim_id in reviewed_claim_ids
    }
    evidence_by_id: dict[str, dict[str, Any]] = {}
    expected_pairs: set[tuple[str, str]] = set()
    for claim_id, claim in claims.items():
        evidence_ids = (
            list(claim.get("supporting_evidence_ids", []))
            + list(claim.get("contradictory_evidence_ids", []))
        )
        for evidence_id in evidence_ids:
            evidence = evidence_by_id.get(evidence_id)
            if evidence is None:
                evidence = _read_record(root, "evidence", evidence_id, "evidence")
                evidence_by_id[evidence_id] = evidence
            if evidence.get("evidence_type") == "literature":
                expected_pairs.add((claim_id, evidence_id))

    graph = DependencyGraph(root)
    graph_nodes = {node["node_id"]: node for node in graph.list_nodes()}
    relevant_ids = set(reviewed_claim_ids) | set(evidence_by_id)
    reference_by_evidence: dict[str, str] = {}
    source_artifact_by_evidence: dict[str, str] = {}
    for _, evidence_id in expected_pairs:
        evidence = evidence_by_id[evidence_id]
        source = evidence["source"]
        reference_id = source.get("reference_id")
        if not isinstance(reference_id, str):
            raise ReviewValidationError(f"literature Evidence has no REF ID: {evidence_id}")
        reference = _read_record(root, "references", reference_id, "reference")
        reference_by_evidence[evidence_id] = reference_id
        if reference.get("doi") and _normalise_doi(source.get("doi")) != _normalise_doi(reference.get("doi")):
            raise ReviewValidationError(f"literature Evidence DOI differs from Reference: {evidence_id}")
        try:
            artifact_id = _verify_evidence_artifact_source(root, evidence)
        except ManuscriptRecordError as exc:
            raise ReviewValidationError(f"literature source ART validation failed for {evidence_id}: {exc}") from exc
        if not artifact_id:
            raise ReviewValidationError(f"literature Evidence has no registered ART source copy: {evidence_id}")
        source_artifact_by_evidence[evidence_id] = artifact_id
        relevant_ids.add(reference_id)

    try:
        verify_registered_manuscript_records(
            root,
            node_records=graph_nodes,
            relevant_node_ids=relevant_ids,
            active_edges=graph.list_edges(),
        )
    except ManuscriptRecordError as exc:
        raise ReviewValidationError(f"registered project evidence reconciliation failed: {exc}") from exc

    seen_pairs: set[tuple[str, str]] = set()
    assessment_counts: Counter[str] = Counter()
    unverifiable_pairs: list[dict[str, str]] = []
    for item in assessments:
        pair = (item["claim_id"], item["evidence_id"])
        if pair in seen_pairs:
            raise ReviewValidationError(f"duplicate literature assessment: {pair[0]} / {pair[1]}")
        seen_pairs.add(pair)
        if pair not in expected_pairs:
            raise ReviewValidationError(
                f"assessment is not a literature Evidence item linked to a reviewed Claim: {pair[0]} / {pair[1]}"
            )
        evidence_id = pair[1]
        source = evidence_by_id[evidence_id]["source"]
        reference_id = reference_by_evidence[evidence_id]
        artifact_id = source_artifact_by_evidence[evidence_id]
        if item["reference_id"] != reference_id:
            raise ReviewValidationError(f"review points to wrong REF ID: {evidence_id}")
        if item["source_artifact_id"] != artifact_id:
            raise ReviewValidationError(f"review points to wrong source ART ID: {evidence_id}")
        if item["source_artifact_sha256"].lower() != source["sha256"].lower():
            raise ReviewValidationError(f"review source ART hash differs from immutable EVD: {evidence_id}")

        access, assessment = item["source_access"], item["assessment"]
        if assessment in {"supports", "does_not_support", "contradicts"} and access != "full_text":
            raise ReviewValidationError(f"{assessment} requires full_text access: {evidence_id}")
        if access == "abstract_only" and assessment not in {"partially_supports", "unverifiable"}:
            raise ReviewValidationError(f"abstract_only cannot establish {assessment}: {evidence_id}")
        if access in {"metadata_only", "unavailable"} and assessment != "unverifiable":
            raise ReviewValidationError(f"{access} access must be reported as unverifiable: {evidence_id}")
        if assessment == "unverifiable":
            if not item["limitations"]:
                raise ReviewValidationError(f"unverifiable assessment needs limitations: {evidence_id}")
            unverifiable_pairs.append({"claim_id": pair[0], "evidence_id": evidence_id})

        if assessment != "unverifiable":
            if _normalise_excerpt(item["quoted_text"]) != _normalise_excerpt(source.get("quote", "")):
                raise ReviewValidationError(f"review quote differs from registered EVD excerpt: {evidence_id}")
            if len(_normalise_excerpt(item["quoted_text"])) < 15:
                raise ReviewValidationError(f"review quote is too short: {evidence_id}")
        source_location = item["source_location"]
        available_locators = {key: source[key] for key in LOCATOR_FIELDS if key in source}
        if assessment != "unverifiable" and not source_location:
            raise ReviewValidationError(f"literature assessment needs a source locator: {evidence_id}")
        for key, value in source_location.items():
            if key not in available_locators or available_locators[key] != value:
                raise ReviewValidationError(f"review source locator {key} differs from EVD: {evidence_id}")
        assessment_counts[assessment] += 1

    missing = sorted(expected_pairs - seen_pairs)
    extra = sorted(seen_pairs - expected_pairs)
    if missing or extra:
        raise ReviewValidationError(
            "literature assessments must cover every and only reviewed Claim/Literature-EVD pair; "
            f"missing={missing}, extra={extra}"
        )

    return {
        "schema_version": "1.0",
        "tool_version": TOOL_VERSION,
        "checked_at": _now(),
        "review_id": report["review_id"],
        "reviewer_role": report["reviewer_role"],
        "reviewed_claim_ids": sorted(reviewed_claim_ids),
        "literature_assessments_expected": len(expected_pairs),
        "literature_assessments_validated": len(seen_pairs),
        "assessment_counts": dict(sorted(assessment_counts.items())),
        "unverifiable_pairs": unverifiable_pairs,
        "validated_reference_ids": sorted(set(reference_by_evidence.values())),
        "validated_source_artifact_ids": sorted(set(source_artifact_by_evidence.values())),
        "validation_status": "VALID_WITH_UNVERIFIABLE_SOURCES" if unverifiable_pairs else "STRUCTURALLY_VALID",
        "scientific_verdict": "not_assessed",
        "message": "This audit checks report structure, Claim/EVD/REF/ART linkage, immutable source hashes, excerpt consistency and locators. It does not decide scientific support or manuscript quality.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Worker B literature assessments against immutable SMAF evidence."
    )
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        root = args.project_root.expanduser().resolve(strict=True)
        supplied = args.report.expanduser()
        report_path = supplied if supplied.is_absolute() else root / supplied
        resolved = report_path.resolve(strict=True)
        resolved.relative_to(root)
        cursor = root
        for part in report_path.relative_to(root).parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ReviewValidationError("review report path must not traverse symlinks")
        report = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ReviewValidationError("review report must be a JSON object")
        result = audit_review_report(root, report)
        result["review_report_file"] = {
            "relative_path": resolved.relative_to(root).as_posix(),
            "sha256": _sha256(resolved),
            "size_bytes": resolved.stat().st_size,
        }
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output = args.output if args.output and args.output.is_absolute() else (
            root / args.output if args.output else root / "data" / "audit" / f"literature_review_validation_{stamp}.json"
        )
        output = output.resolve()
        output.relative_to(root)
        if output.exists() and output.is_symlink():
            raise ReviewValidationError("validation report destination must not be a symlink")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, json.JSONDecodeError, ReviewValidationError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(f"Report: {output.relative_to(root)}")
    print(f"Validation: {result['validation_status']}")
    print(f"Literature assessments: {result['literature_assessments_validated']}")
    print(f"Unverifiable: {len(result['unverifiable_pairs'])}")
    print("Scientific verdict: not assessed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
