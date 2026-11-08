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
) -> dict[str, Any]:
    """Validate and register one manuscript JSON + provenance sidecar pair."""
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    try:
        ProjectState(root).get_change_request(change_request_id)
    except (OSError, ValueError) as exc:
        raise ManuscriptIntegrationError(
            f"unknown Change Request: {change_request_id}"
        ) from exc

    content_path = _project_file(root, content_relative_path)
    provenance_path = _project_file(root, provenance_relative_path)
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

    graph = DependencyGraph(root)
    node_map = {node["node_id"]: node for node in graph.list_nodes()}
    allowed_sources = {"source_artifact", "derived_artifact", "analysis"}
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

    passage_ids = []
    content_hash = _hash(content_path)
    for (slot, paragraph_index), linked_claims in sorted(claims_by_paragraph.items()):
        token = hashlib.sha256(
            f"{content_hash}:{slot}:{paragraph_index}".encode("utf-8")
        ).hexdigest()[:20]
        passage_id = f"TXT-{token}"
        graph.register_node(
            passage_id, "manuscript_passage",
            label=f"{slot} paragraph {paragraph_index + 1}",
            change_request_id=change_request_id,
        )
        for claim_id in sorted(linked_claims):
            graph.add_edge(
                claim_id, passage_id, edge_type="supports",
                reason="Paragraph binding declared by manuscript provenance package.",
                change_request_id=change_request_id,
            )
            edge_count += 1
        passage_ids.append(passage_id)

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
            relevant_node_ids=set(evidence_ids) | set(claim_ids) | set(passage_ids),
        )
    except ClaimEvidenceProvenanceError as exc:
        raise ManuscriptIntegrationError(
            f"registered manuscript provenance failed graph/source verification: {exc}"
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
        "dependency_edges_added_or_reused": edge_count,
        "package_event_id": event_id,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Register a structured manuscript package and its evidence lineage.")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--change-request-id", required=True)
    parser.add_argument("--content-package", required=True)
    parser.add_argument("--provenance-package", required=True)
    args = parser.parse_args()
    try:
        result = register_manuscript_package(
            args.project_root,
            change_request_id=args.change_request_id,
            content_relative_path=args.content_package,
            provenance_relative_path=args.provenance_package,
        )
    except (OSError, ValueError, ManuscriptRecordError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
