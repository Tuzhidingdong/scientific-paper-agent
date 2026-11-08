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
    ManuscriptRecordRegistry,
    _file_metadata,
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



def _latest_crossref_audits(root: Path, reference_ids: set[str]) -> dict[str, dict[str, Any]]:
    """Load the newest Crossref audit result for each selected REF ID."""
    data_dir = root / "data"
    audit_dir = data_dir / "audit"
    if data_dir.is_symlink() or audit_dir.is_symlink():
        raise ReviewValidationError("Crossref audit path must not contain symlinks")
    if not audit_dir.is_dir():
        return {}
    schema_path = _schema_root() / "reference_verification_report.schema.json"
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewValidationError(f"cannot load Crossref audit schema: {exc}") from exc
    latest: dict[str, tuple[datetime, str, dict[str, Any]]] = {}
    for path in sorted(audit_dir.glob("reference_verification_*.json")):
        if path.is_symlink():
            raise ReviewValidationError(f"Crossref audit report must not be a symlink: {path.name}")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ReviewValidationError(f"cannot read Crossref audit report {path.name}: {exc}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise ReviewValidationError(f"Crossref audit report is malformed: {path.name}")
        results = payload["results"]
        legacy = bool(results) and all(
            isinstance(item, dict) and "update_status" not in item and "update_notices" not in item
            for item in results
        )
        if not legacy:
            try:
                jsonschema.Draft202012Validator(
                    schema, format_checker=jsonschema.FormatChecker()
                ).validate(payload)
            except jsonschema.ValidationError as exc:
                raise ReviewValidationError(
                    f"Crossref audit report violates its schema ({path.name}): {exc.message}"
                ) from exc
        try:
            timestamp = datetime.fromisoformat(str(payload["checked_at"]).replace("Z", "+00:00"))
        except (KeyError, ValueError) as exc:
            raise ReviewValidationError(f"Crossref audit report has invalid checked_at: {path.name}") from exc
        report_hash = _sha256(path)
        seen_in_file: set[str] = set()
        for item in results:
            if not isinstance(item, dict):
                raise ReviewValidationError(f"Crossref audit result is invalid: {path.name}")
            reference_id = item.get("reference_id")
            if reference_id not in reference_ids:
                continue
            if reference_id in seen_in_file:
                raise ReviewValidationError(f"Crossref audit duplicates REF ID {reference_id}: {path.name}")
            seen_in_file.add(reference_id)
            update_status = item.get("update_status", "not_checked" if legacy else None)
            notices = item.get("update_notices", [] if legacy else None)
            if update_status not in {
                "retraction_notice_found", "partial_retraction_notice_found",
                "expression_of_concern_found", "correction_notice_found",
                "withdrawal_notice_found", "other_update_found", "no_update_recorded", "not_checked",
            } or not isinstance(notices, list):
                raise ReviewValidationError(f"Crossref update fields are invalid for {reference_id}: {path.name}")
            notice_dois = []
            for notice in notices:
                if not isinstance(notice, dict) or not isinstance(notice.get("doi"), str):
                    raise ReviewValidationError(f"Crossref update notice has no DOI: {path.name}")
                notice_dois.append(notice["doi"])
            entry = {
                "crossref_audit_sha256": report_hash,
                "crossref_outcome": item.get("outcome"),
                "update_status": update_status,
                "notice_dois": notice_dois,
            }
            previous = latest.get(reference_id)
            if previous is None or (timestamp, path.name) > (previous[0], previous[1]):
                latest[reference_id] = (timestamp, path.name, entry)
    return {reference_id: value[2] for reference_id, value in latest.items()}


def _validate_reference_update_reviews(
    report_items: list[dict[str, Any]],
    expected_reference_ids: set[str],
    crossref_audits: dict[str, dict[str, Any]],
) -> list[str]:
    seen: set[str] = set()
    unresolved: list[str] = []
    for item in report_items:
        reference_id = item["reference_id"]
        if reference_id in seen:
            raise ReviewValidationError(f"duplicate reference update review: {reference_id}")
        seen.add(reference_id)
        if reference_id not in expected_reference_ids:
            raise ReviewValidationError(f"reference update review is outside the reviewed literature scope: {reference_id}")
        latest = crossref_audits.get(reference_id)
        expected = (
            {"crossref_audit_sha256": None, "crossref_outcome": "no_audit_report",
             "update_status": "not_checked", "notice_dois": []}
            if latest is None
            else {key: latest[key] for key in (
                "crossref_audit_sha256", "crossref_outcome", "update_status", "notice_dois"
            )}
        )
        for key, value in expected.items():
            if item.get(key) != value:
                raise ReviewValidationError(
                    f"Worker B {key} does not match the latest Crossref audit for {reference_id}"
                )
        disposition = item["review_disposition"]
        publisher_check = item["publisher_notice_check"]
        has_notice = bool(expected["notice_dois"]) or expected["update_status"] in {
            "retraction_notice_found", "partial_retraction_notice_found",
            "expression_of_concern_found", "correction_notice_found",
            "withdrawal_notice_found", "other_update_found",
        }
        if disposition == "no_known_update" and publisher_check != "checked_no_relevant_notice":
            raise ReviewValidationError(
                f"no_known_update requires a checked publisher notice page: {reference_id}"
            )
        if disposition in {"update_does_not_affect_claim", "update_affects_claim"}:
            if not has_notice or publisher_check != "checked_notice_found":
                raise ReviewValidationError(
                    f"an update impact decision requires an inspected notice: {reference_id}"
                )
        if has_notice and disposition == "no_known_update":
            raise ReviewValidationError(
                f"Crossref reports an update notice but Worker B reported no known update: {reference_id}"
            )
        if disposition == "unresolved":
            unresolved.append(reference_id)
    missing = sorted(expected_reference_ids - seen)
    extra = sorted(seen - expected_reference_ids)
    if missing or extra:
        raise ReviewValidationError(
            f"reference_update_reviews must cover every and only reviewed literature REF; missing={missing}, extra={extra}"
        )
    return unresolved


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

    expected_reference_ids = set(reference_by_evidence.values())
    crossref_audits = _latest_crossref_audits(root, expected_reference_ids)
    unresolved_reference_updates = _validate_reference_update_reviews(
        report["reference_update_reviews"], expected_reference_ids, crossref_audits
    )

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
        "reviewed_evidence_ids": sorted(evidence_by_id),
        "literature_assessments_expected": len(expected_pairs),
        "literature_assessments_validated": len(seen_pairs),
        "assessment_counts": dict(sorted(assessment_counts.items())),
        "unverifiable_pairs": unverifiable_pairs,
        "unresolved_reference_update_ids": sorted(unresolved_reference_updates),
        "validated_reference_ids": sorted(expected_reference_ids),
        "validated_source_artifact_ids": sorted(set(source_artifact_by_evidence.values())),
        "validation_status": (
            "VALID_WITH_UNVERIFIABLE_SOURCES_AND_UNRESOLVED_UPDATES"
            if unverifiable_pairs and unresolved_reference_updates
            else "VALID_WITH_UNVERIFIABLE_SOURCES" if unverifiable_pairs
            else "VALID_WITH_UNRESOLVED_UPDATES" if unresolved_reference_updates
            else "STRUCTURALLY_VALID"
        ),
        "scientific_verdict": "not_assessed",
        "message": "This audit checks report structure, Claim/EVD/REF/ART linkage, immutable source hashes, excerpt/locator consistency and the latest Crossref update notices. It does not decide scientific support or the effect of an update on the scientific conclusion.",
    }





def _safe_project_path(root: Path, supplied: str | Path, *, label: str) -> Path:
    value = Path(supplied).expanduser()
    candidate = value if value.is_absolute() else root / value
    try:
        relative = candidate.relative_to(root)
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise ReviewValidationError(f"{label} must resolve inside the project") from exc
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ReviewValidationError(f"{label} path must not traverse symlinks")
    if not resolved.is_file():
        raise ReviewValidationError(f"{label} must be a regular file")
    return resolved


def _write_new_json(path: Path, payload: dict[str, Any]) -> None:
    if path.exists() or path.is_symlink():
        raise ReviewValidationError(f"refusing to overwrite an existing report: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        import os
        os.fsync(stream.fileno())


def register_review_report(
    project_root: str | Path,
    review_report_path: str | Path,
    *,
    change_request_id: str,
) -> dict[str, Any]:
    """Validate, persist and graph-link one immutable Worker B review result."""
    root = Path(project_root).expanduser().resolve(strict=True)
    report_path = _safe_project_path(root, review_report_path, label="Worker B review report")
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewValidationError(f"Worker B review report is unreadable: {exc}") from exc
    if not isinstance(report, dict):
        raise ReviewValidationError("Worker B review report must be a JSON object")

    # Complete structural and source validation before appending a Review record.
    validation = audit_review_report(root, report)
    review_id = report["review_id"]
    report_meta = _file_metadata(root, report_path, label="Worker B review report")
    registry = ManuscriptRecordRegistry(root)
    record_path = registry._record_path("review", review_id)
    graph = DependencyGraph(root)
    nodes = {node["node_id"]: node for node in graph.list_nodes()}
    if record_path.exists() or record_path.is_symlink() or review_id in nodes:
        raise ReviewValidationError(
            f"immutable Review ID already exists; use a new review_id: {review_id}"
        )

    reviewed_claim_ids = validation["reviewed_claim_ids"]
    reviewed_evidence_ids = validation["reviewed_evidence_ids"]
    reference_ids = validation["validated_reference_ids"]
    source_artifact_ids = validation["validated_source_artifact_ids"]
    parent_ids = (
        set(reviewed_claim_ids) | set(reviewed_evidence_ids)
        | set(reference_ids) | set(source_artifact_ids)
    )
    expected_types = {
        **{item: "claim" for item in reviewed_claim_ids},
        **{item: "evidence" for item in reviewed_evidence_ids},
        **{item: "bibliographic_reference" for item in reference_ids},
    }
    for artifact_id in source_artifact_ids:
        node_type = nodes.get(artifact_id, {}).get("node_type")
        if node_type not in {"source_artifact", "derived_artifact"}:
            raise ReviewValidationError(
                f"Review source ART must be a registered dependency node: {artifact_id}"
            )
        expected_types[artifact_id] = node_type
    missing_or_wrong = {
        node_id: (expected_types[node_id], nodes.get(node_id, {}).get("node_type"))
        for node_id in sorted(parent_ids)
        if nodes.get(node_id, {}).get("node_type") != expected_types[node_id]
    }
    if missing_or_wrong:
        raise ReviewValidationError(
            f"Review scope contains missing or wrongly typed graph nodes: {missing_or_wrong}"
        )

    data_dir = root / "data"
    audit_dir = data_dir / "audit"
    if data_dir.is_symlink() or audit_dir.is_symlink():
        raise ReviewValidationError("Review audit output path must not traverse symlinks")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    validation_path = audit_dir / f"literature_review_validation_{stamp}.json"
    validation["review_report_file"] = report_meta
    _write_new_json(validation_path, validation)
    validation_meta = _file_metadata(root, validation_path, label="Review validation report")

    record = {
        "review_id": review_id,
        "reviewer_role": report["reviewer_role"],
        "recommendation": report["recommendation"],
        "reviewed_claim_ids": reviewed_claim_ids,
        "reviewed_evidence_ids": reviewed_evidence_ids,
        "reference_ids": reference_ids,
        "source_artifact_ids": source_artifact_ids,
        "literature_assessment_count": len(report["literature_assessments"]),
        "reference_update_review_count": len(report["reference_update_reviews"]),
        "crossref_audit_sha256s": sorted({
            item["crossref_audit_sha256"]
            for item in report["reference_update_reviews"]
            if item.get("crossref_audit_sha256")
        }),
        "validation_status": validation["validation_status"],
        "scientific_verdict": "not_assessed",
        "unverifiable_pairs": validation["unverifiable_pairs"],
        "unresolved_reference_update_ids": validation["unresolved_reference_update_ids"],
        "review_report_file": report_meta,
        "validation_report_file": validation_meta,
        "created_at": _now(),
    }
    if "manuscript_version" in report:
        record["manuscript_version"] = report["manuscript_version"]
    record = _validate_review_record(record)
    registered = registry.register_review(record, change_request_id=change_request_id)
    edges = [
        graph.add_edge(
            upstream_id, review_id, edge_type="reviewed_by",
            reason="This immutable Worker B report reviewed the linked Claim, Evidence, Reference or source artifact.",
            change_request_id=change_request_id,
        )
        for upstream_id in sorted(parent_ids)
    ]

    refreshed_nodes = {node["node_id"]: node for node in graph.list_nodes()}
    checks = verify_registered_manuscript_records(
        root,
        node_records=refreshed_nodes,
        relevant_node_ids={review_id},
        active_edges=graph.list_edges(),
    )
    return {
        "review_record": registered,
        "reviewed_by_edge_ids": [edge["edge_id"] for edge in edges],
        "validation_status": validation["validation_status"],
        "validation_report_file": validation_meta,
        "persistent_record_checks": checks,
    }


def _validate_review_record(record: dict[str, Any]) -> dict[str, Any]:
    schema_path = _schema_root() / "review_record.schema.json"
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(record)
    except jsonschema.ValidationError as exc:
        raise ReviewValidationError(
            f"Review record violates review_record.schema.json: {exc.message}"
        ) from exc
    except (OSError, json.JSONDecodeError, jsonschema.SchemaError) as exc:
        raise ReviewValidationError(f"cannot load review record schema: {exc}") from exc
    return record


def register_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate and persist an immutable Worker B review record."
    )
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--change-request-id", required=True)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = register_review_report(
            args.project_root, args.report, change_request_id=args.change_request_id
        )
    except (OSError, ValueError, json.JSONDecodeError, ReviewValidationError, ManuscriptRecordError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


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
