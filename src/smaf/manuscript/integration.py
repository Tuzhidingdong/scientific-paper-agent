"""Register a structured manuscript package with its claim/evidence lineage.

The prose package remains unchanged. A companion provenance JSON binds selected
paragraphs to immutable claim/evidence records and to registered source nodes.
This is a traceability mechanism, not an automated scientific-validity judgement.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

import jsonschema

from smaf.project.dependencies import DependencyGraph
from smaf.project.records import (
    ManuscriptRecordError,
    ManuscriptRecordRegistry,
    _schema_root,
    _verify_evidence_artifact_source,
    _validate_record,
)
from smaf.project.state import ProjectState


class ManuscriptIntegrationError(ValueError):
    """A manuscript content/provenance package cannot be safely integrated."""


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _project_file(root: Path, relative: str) -> Path:
    if (
        not isinstance(relative, str) or not relative or "\\" in relative
        or PurePosixPath(relative).is_absolute() or ".." in PurePosixPath(relative).parts
    ):
        raise ManuscriptIntegrationError(f"unsafe project-relative path: {relative!r}")
    candidate = root.joinpath(*PurePosixPath(relative).parts)
    cursor = root
    for part in PurePosixPath(relative).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ManuscriptIntegrationError(f"project path contains a symlink: {relative}")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise ManuscriptIntegrationError(f"project file is missing or outside project: {relative}") from exc
    if not resolved.is_file():
        raise ManuscriptIntegrationError(f"project path is not a regular file: {relative}")
    return resolved


def _validate_schema(name: str, value: Any) -> None:
    path = _schema_root() / name
    try:
        schema = json.loads(path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        ).validate(value)
    except jsonschema.ValidationError as exc:
        location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
        raise ManuscriptIntegrationError(
            f"provenance package violates {name} at {location}: {exc.message}"
        ) from exc
    except (OSError, json.JSONDecodeError, jsonschema.SchemaError) as exc:
        raise ManuscriptIntegrationError(f"cannot validate {name}: {exc}") from exc


def register_manuscript_package(
    project_root: str | Path,
    *,
    change_request_id: str,
    content_relative_path: str,
    provenance_relative_path: str,
    docx_relative_path: str,
) -> dict[str, Any]:
    """Validate and register one content/provenance/DOCX package with immutable passage lineage."""
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    try:
        request = ProjectState(root).get_change_request(change_request_id)
    except (OSError, ValueError) as exc:
        raise ManuscriptIntegrationError(
            f"unknown Change Request: {change_request_id}"
        ) from exc

    content_path = _project_file(root, content_relative_path)
    provenance_path = _project_file(root, provenance_relative_path)
    docx_path = _project_file(root, docx_relative_path)
    try:
        content = json.loads(content_path.read_text(encoding="utf-8"))
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ManuscriptIntegrationError(f"invalid JSON in manuscript package: {exc}") from exc

    _validate_schema("manuscript_content_package.schema.json", content)
    _validate_schema("manuscript_provenance_package.schema.json", provenance)
    for record in provenance["evidence_records"]:
        _validate_record("evidence", record)
    for record in provenance["claim_records"]:
        _validate_record("claim", record)
    declared = provenance["content_package"]
    actual_relative = content_path.relative_to(root).as_posix()
    if declared["relative_path"] != actual_relative or declared["sha256"].lower() != _hash(content_path):
        raise ManuscriptIntegrationError(
            "provenance sidecar does not match the exact manuscript content package path/hash"
        )

    components = content["document"]["components"]
    bindings = provenance["paragraph_bindings"]
    seen_bindings: set[tuple[str, int]] = set()
    claim_ids = {item["claim_id"] for item in provenance["claim_records"]}
    evidence_ids = {item["evidence_id"] for item in provenance["evidence_records"]}
    if len(claim_ids) != len(provenance["claim_records"]) or len(evidence_ids) != len(provenance["evidence_records"]):
        raise ManuscriptIntegrationError("claim/evidence IDs must be unique within the package")
    referenced_evidence_ids: set[str] = set()
    for claim in provenance["claim_records"]:
        all_claim_evidence = (
            set(claim["supporting_evidence_ids"])
            | set(claim.get("contradictory_evidence_ids", []))
        )
        unknown = all_claim_evidence - evidence_ids
        if unknown:
            raise ManuscriptIntegrationError(
                f"claim {claim['claim_id']} references evidence absent from this package: {sorted(unknown)}"
            )
        referenced_evidence_ids.update(all_claim_evidence)
        if claim["status"] not in {"supported", "partially_supported"}:
            raise ManuscriptIntegrationError(
                f"claim status {claim['status']!r} cannot be integrated as manuscript prose: {claim['claim_id']}"
            )
        if not claim["supporting_evidence_ids"]:
            raise ManuscriptIntegrationError(f"integrated claim has no supporting evidence: {claim['claim_id']}")
    if referenced_evidence_ids != evidence_ids:
        raise ManuscriptIntegrationError(
            f"evidence records must be referenced as supporting or contradictory evidence: {sorted(evidence_ids - referenced_evidence_ids)}"
        )
    sources: dict[str, set[str]] = {}
    for item in provenance["evidence_sources"]:
        if item["evidence_id"] not in evidence_ids:
            raise ManuscriptIntegrationError(
                f"source mapping references evidence absent from package: {item['evidence_id']}"
            )
        sources.setdefault(item["evidence_id"], set()).add(item["source_node_id"])
    if set(sources) != evidence_ids:
        missing = sorted(evidence_ids - set(sources))
        raise ManuscriptIntegrationError(f"evidence records lack registered source-node mappings: {missing}")
    claims_by_paragraph: dict[tuple[str, int], set[str]] = {}
    for binding in bindings:
        key = (binding["slot"], binding["paragraph_index"])
        if key in seen_bindings:
            raise ManuscriptIntegrationError(f"duplicate paragraph binding: {key}")
        seen_bindings.add(key)
        component = next((item for item in components if item.get("slot") == key[0]), None)
        if component is None or not isinstance(component.get("paragraphs"), list):
            raise ManuscriptIntegrationError(f"binding does not target a paragraph slot: {key}")
        if key[1] >= len(component["paragraphs"]) or not component["paragraphs"][key[1]].strip():
            raise ManuscriptIntegrationError(f"binding targets a missing/empty paragraph: {key}")
        unknown_claims = set(binding["claim_ids"]) - claim_ids
        if unknown_claims:
            raise ManuscriptIntegrationError(f"paragraph binding has unknown claims: {sorted(unknown_claims)}")
        claims_by_paragraph[key] = set(binding["claim_ids"])
    if not bindings:
        raise ManuscriptIntegrationError("at least one paragraph-to-claim binding is required")
    bound_claim_ids = set().union(*claims_by_paragraph.values())
    if bound_claim_ids != claim_ids:
        raise ManuscriptIntegrationError(
            f"every registered claim must be bound to manuscript text; unbound claims: {sorted(claim_ids - bound_claim_ids)}"
        )

    content_passages = content.get("passage_bindings", [])
    if not isinstance(content_passages, list) or not content_passages:
        raise ManuscriptIntegrationError(
            "content package must declare passage_bindings for every provenance-bound paragraph"
        )
    passage_map: dict[tuple[str, int], dict[str, Any]] = {}
    for binding in content_passages:
        key = (binding["slot"], binding["paragraph_index"])
        if key in passage_map:
            raise ManuscriptIntegrationError(f"duplicate content passage binding: {key}")
        if set(binding["claim_ids"]) != claims_by_paragraph.get(key, set()):
            raise ManuscriptIntegrationError(
                f"content passage Claim IDs differ from provenance paragraph binding: {key}"
            )
        passage_map[key] = binding
    if set(passage_map) != set(claims_by_paragraph):
        raise ManuscriptIntegrationError(
            "content passage_bindings must match every and only provenance paragraph binding"
        )

    from smaf.project.references import prepare_reference_records
    try:
        prepared_references = prepare_reference_records(root, content_path, docx_path, content=content)
    except ManuscriptRecordError as exc:
        raise ManuscriptIntegrationError(f"persistent Reference preparation failed: {exc}") from exc
    reference_ids = {item["reference_id"] for item in prepared_references}
    reference_by_id = {item["reference_id"]: item for item in prepared_references}
    evidence_artifact_ids: dict[str, str] = {}
    for evidence in provenance["evidence_records"]:
        if evidence.get("evidence_type") != "literature":
            continue
        evidence_id = evidence["evidence_id"]
        source = evidence.get("source", {})
        reference_id = source.get("reference_id")
        reference = reference_by_id.get(reference_id)
        if reference is None:
            raise ManuscriptIntegrationError(
                f"literature evidence {evidence_id} references a REF ID absent from the manuscript package: {reference_id}"
            )
        source_doi = source.get("doi")
        reference_doi = reference.get("doi")
        from smaf.project.records import _normalise_doi
        if reference_doi and _normalise_doi(source_doi) != _normalise_doi(reference_doi):
            raise ManuscriptIntegrationError(
                f"literature evidence DOI differs from its Reference record: {evidence_id}"
            )
        try:
            artifact_id = _verify_evidence_artifact_source(root, evidence)
        except ManuscriptRecordError as exc:
            raise ManuscriptIntegrationError(
                f"literature evidence source PDF must resolve to one registered ART copy: {evidence_id}: {exc}"
            ) from exc
        if not artifact_id or artifact_id not in sources.get(evidence_id, set()):
            raise ManuscriptIntegrationError(
                f"literature evidence source ART must be explicitly mapped to its EVD supports edge: {evidence_id}"
            )
        evidence_artifact_ids[evidence_id] = artifact_id

    from smaf.project.blueprint import BlueprintManager, WRITING_TASK_TYPES
    if request.get("task_type") in WRITING_TASK_TYPES:
        try:
            BlueprintManager(root).require_approved()
        except ValueError as exc:
            raise ManuscriptIntegrationError(
                f"manuscript integration is blocked by the approved Blueprint ART snapshot: {exc}"
            ) from exc

    graph = DependencyGraph(root)
    node_map = {node["node_id"]: node for node in graph.list_nodes()}
    allowed_sources = {"source_artifact", "derived_artifact", "analysis"}
    passage_registry = root / "data" / "registry" / "manuscript_records" / "passages"
    reference_registry = root / "data" / "registry" / "manuscript_records" / "references"
    for reference_id in reference_ids:
        if reference_id in node_map or (reference_registry / f"{reference_id}.json").exists() or (reference_registry / f"{reference_id}.json").is_symlink():
            raise ManuscriptIntegrationError(f"immutable Reference ID already exists; use a new ID: {reference_id}")
    for binding in content_passages:
        passage_id = binding["passage_id"]
        if (
            passage_id in node_map
            or (passage_registry / f"{passage_id}.json").exists()
            or (passage_registry / f"{passage_id}.json").is_symlink()
        ):
            raise ManuscriptIntegrationError(
                f"immutable Passage ID already exists; use a new ID: {passage_id}"
            )
        for figure_id in binding["figure_ids"]:
            node = node_map.get(figure_id)
            if node is None or node.get("node_type") != "figure_table":
                raise ManuscriptIntegrationError(
                    f"paragraph binding references an unregistered Figure/Table node: {figure_id}"
                )
    for evidence_id, source_ids in sources.items():
        for source_id in source_ids:
            node = node_map.get(source_id)
            artifact_path = root / "data" / "registry" / "artifacts" / f"{source_id}.json"
            if node is None and artifact_path.is_file() and not artifact_path.is_symlink():
                try:
                    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ManuscriptIntegrationError(
                        f"cannot read registered artifact record: {source_id}"
                    ) from exc
                if artifact.get("artifact_id") == source_id:
                    node_type = (
                        "source_artifact"
                        if artifact.get("custody_class") == "original_as_received"
                        else "derived_artifact"
                    )
                    node = graph.register_node(
                        source_id, node_type, change_request_id=change_request_id
                    )
                    node_map[source_id] = node
            if node is None or node.get("node_type") not in allowed_sources:
                raise ManuscriptIntegrationError(
                    f"evidence source must resolve to an existing registered ART/analysis node: {source_id}"
                )
    # Preflight all IDs before the first append-only write.
    registry_root = root / "data" / "registry" / "manuscript_records"
    for record_type, ids, folder in (
        ("evidence", evidence_ids, "evidence"),
        ("claim", claim_ids, "claims"),
        ("reference", reference_ids, "references"),
    ):
        for record_id in ids:
            target = registry_root / folder / f"{record_id}.json"
            if target.exists() or target.is_symlink():
                raise ManuscriptIntegrationError(
                    f"immutable record ID already exists; use a new ID: {record_id}"
                )

    registry = ManuscriptRecordRegistry(root)
    registered_evidence = []
    registered_claims = []
    for record in provenance["evidence_records"]:
        registered_evidence.append(registry.register_evidence(record, change_request_id=change_request_id))
    for record in provenance["claim_records"]:
        registered_claims.append(registry.register_claim(record, change_request_id=change_request_id))

    edge_count = 0
    for evidence_id, source_ids in sources.items():
        for source_id in sorted(source_ids):
            graph.add_edge(
                source_id, evidence_id, edge_type="supports",
                reason="Registered evidence source declared by manuscript provenance package.",
                change_request_id=change_request_id,
            )
            edge_count += 1
    for claim in provenance["claim_records"]:
        for evidence_id in claim["supporting_evidence_ids"]:
            graph.add_edge(
                evidence_id, claim["claim_id"], edge_type="supports",
                reason="Claim support declared in the immutable claim record.",
                change_request_id=change_request_id,
            )
            edge_count += 1

    from smaf.project.records import (
        _BLUEPRINT_GATE_PREVALIDATED_TOKEN,
        register_passages_from_manuscript,
    )
    try:
        passage_result = register_passages_from_manuscript(
            root, content_path, docx_path, change_request_id=change_request_id,
            prepared_reference_records=prepared_references,
            _blueprint_gate_token=_BLUEPRINT_GATE_PREVALIDATED_TOKEN,
        )
    except ManuscriptRecordError as exc:
        raise ManuscriptIntegrationError(
            f"persistent manuscript passage registration failed: {exc}"
        ) from exc
    passage_ids = [
        item["record"]["record_id"] for item in passage_result["passages"]
    ]
    edge_count += sum(len(item["edge_ids"]) for item in passage_result["passages"])

    registered_reference_ids = sorted(
        item["record_id"] for item in passage_result["references"]
    )
    for evidence_id, evidence in (
        (item["evidence_id"], item)
        for item in provenance["evidence_records"]
        if item.get("evidence_type") == "literature"
    ):
        graph.add_edge(
            evidence["source"]["reference_id"], evidence_id, edge_type="documents",
            reason="The immutable literature evidence record identifies this exact bibliographic Reference and its registered source ART copy.",
            change_request_id=change_request_id,
        )
        edge_count += 1
    content_hash = _hash(content_path)

    from smaf.project.claim_provenance import (
        ClaimEvidenceProvenanceError,
        evaluate_claim_evidence_figure_provenance,
    )
    all_nodes = graph.list_nodes()
    try:
        provenance_checks = evaluate_claim_evidence_figure_provenance(
            root,
            node_records={item["node_id"]: item for item in all_nodes},
            status_records={item["node_id"]: item for item in graph.list_status()},
            active_edges=graph.list_edges(),
            relevant_node_ids=set(evidence_ids) | set(claim_ids) | set(passage_ids) | set(reference_ids),
        )
    except ClaimEvidenceProvenanceError as exc:
        raise ManuscriptIntegrationError(
            f"registered manuscript provenance failed graph/source verification: {exc}"
        ) from exc
    try:
        from smaf.project.records import verify_registered_manuscript_records

        persistent_record_checks = verify_registered_manuscript_records(
            root,
            node_records={item["node_id"]: item for item in all_nodes},
            relevant_node_ids=set(evidence_ids) | set(claim_ids) | set(passage_ids) | set(reference_ids)
            | {figure_id for binding in content_passages for figure_id in binding["figure_ids"]},
            active_edges=graph.list_edges(),
        )
    except ManuscriptRecordError as exc:
        raise ManuscriptIntegrationError(
            f"persistent claim/evidence/figure/passage/reference record verification failed: {exc}"
        ) from exc

    event_root = root / "data" / "registry" / "manuscript_records" / "package_events"
    if any(path.is_symlink() for path in (
        root / "data", root / "data" / "registry",
        root / "data" / "registry" / "manuscript_records", event_root,
    )):
        raise ManuscriptIntegrationError("manuscript package event path must not contain symlinks")
    event_root.mkdir(parents=True, exist_ok=True)
    event_id = f"PKG-{content_hash[:20]}-{hashlib.sha256(provenance_path.read_bytes()).hexdigest()[:12]}"
    event_path = event_root / f"{event_id}.json"
    if event_path.exists() or event_path.is_symlink():
        raise ManuscriptIntegrationError("this exact manuscript provenance package was already registered")
    event = {
        "event_id": event_id,
        "event_type": "manuscript_provenance_package_registered",
        "change_request_id": change_request_id,
        "content_relative_path": actual_relative,
        "content_sha256": content_hash,
        "provenance_relative_path": provenance_path.relative_to(root).as_posix(),
        "provenance_sha256": _hash(provenance_path),
        "claim_ids": sorted(claim_ids),
        "evidence_ids": sorted(evidence_ids),
        "passage_ids": sorted(passage_ids),
        "reference_ids": registered_reference_ids,
        "registered_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
    }
    with event_path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(event, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        stream.flush()
        __import__("os").fsync(stream.fileno())
    return {
        "content_relative_path": actual_relative,
        "content_sha256": content_hash,
        "claim_ids_registered": sorted(claim_ids),
        "evidence_ids_registered": sorted(evidence_ids),
        "passage_ids_registered": sorted(passage_ids),
        "reference_ids_registered": registered_reference_ids,
        "dependency_edges_added_or_reused": edge_count,
        "persistent_record_checks": persistent_record_checks,
        "package_event_id": event_id,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Register a structured manuscript package and its evidence lineage.")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--change-request-id", required=True)
    parser.add_argument("--content-package", required=True)
    parser.add_argument("--provenance-package", required=True)
    parser.add_argument("--docx", required=True)
    args = parser.parse_args()
    try:
        result = register_manuscript_package(
            args.project_root,
            change_request_id=args.change_request_id,
            content_relative_path=args.content_package,
            provenance_relative_path=args.provenance_package,
            docx_relative_path=args.docx,
        )
    except (OSError, ValueError, ManuscriptRecordError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
