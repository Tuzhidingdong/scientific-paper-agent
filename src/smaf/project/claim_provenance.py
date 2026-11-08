"""Deterministic Claim-Evidence-Figure provenance checks over the project dependency graph.

This module verifies registered graph relationships and the integrity of the
registered artifact bytes. It does not assess whether a scientific argument is
true, whether evidence is sufficient, or whether an interpretation is valid.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict, deque
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

ARTIFACT_NODE_TYPES = {"source_artifact", "derived_artifact"}
EVIDENCE_ID = re.compile(r"^EVD-[A-Za-z0-9._-]+$")
ARTIFACT_ID = re.compile(r"^ART-[A-Za-z0-9._-]+$")
CLAIM_ID = re.compile(r"^CLM-[A-Za-z0-9._-]+$")


class ClaimEvidenceProvenanceError(ValueError):
    """A touched manuscript node has no verifiable typed evidence path."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_registered_artifact(
    project_root: Path,
    artifact_id: str,
    cache: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if artifact_id in cache:
        return cache[artifact_id]
    if not ARTIFACT_ID.fullmatch(artifact_id):
        raise ClaimEvidenceProvenanceError(
            f"artifact provenance node has a non-ART identifier: {artifact_id}"
        )

    record_path = project_root / "data" / "registry" / "artifacts" / f"{artifact_id}.json"
    if record_path.is_symlink() or not record_path.is_file():
        raise ClaimEvidenceProvenanceError(
            f"artifact provenance node has no regular registered artifact record: {artifact_id}"
        )
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ClaimEvidenceProvenanceError(
            f"cannot read registered artifact record {artifact_id}: {exc}"
        ) from exc
    if not isinstance(record, dict) or record.get("artifact_id") != artifact_id:
        raise ClaimEvidenceProvenanceError(
            f"registered artifact record identity mismatch: {artifact_id}"
        )

    relative = record.get("relative_path")
    if (
        not isinstance(relative, str)
        or not relative
        or "\\" in relative
        or PurePosixPath(relative).is_absolute()
        or ".." in PurePosixPath(relative).parts
    ):
        raise ClaimEvidenceProvenanceError(
            f"registered artifact has an unsafe project-relative path: {artifact_id}"
        )
    candidate = project_root.joinpath(*PurePosixPath(relative).parts)
    cursor = project_root
    for part in PurePosixPath(relative).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ClaimEvidenceProvenanceError(
                f"registered artifact path contains a symbolic link: {artifact_id}"
            )
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(project_root)
    except (OSError, ValueError) as exc:
        raise ClaimEvidenceProvenanceError(
            f"registered artifact file is missing or outside the project: {artifact_id}"
        ) from exc
    if not resolved.is_file():
        raise ClaimEvidenceProvenanceError(
            f"registered artifact path is not a regular file: {artifact_id}"
        )

    expected_size = record.get("size_bytes")
    expected_hash = record.get("sha256")
    if (
        not isinstance(expected_size, int)
        or isinstance(expected_size, bool)
        or expected_size < 0
        or not isinstance(expected_hash, str)
        or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash)
    ):
        raise ClaimEvidenceProvenanceError(
            f"registered artifact record has invalid size/hash metadata: {artifact_id}"
        )
    if resolved.stat().st_size != expected_size or _sha256(resolved).lower() != expected_hash.lower():
        raise ClaimEvidenceProvenanceError(
            f"registered artifact bytes no longer match the registry record: {artifact_id}"
        )
    cache[artifact_id] = record
    return record


def evaluate_claim_evidence_figure_provenance(
    project_root: str | Path,
    *,
    node_records: dict[str, dict[str, Any]],
    status_records: dict[str, dict[str, Any]],
    active_edges: list[dict[str, Any]],
    relevant_node_ids: Iterable[str],
) -> dict[str, Any]:
    """Validate evidence chains for manuscript entities affected by one Change Request.

    Required active edge patterns:
      registered ART -> (derived_from/depends_on) -> analysis -> supports -> EVD
      EVD --supports--> claim
      claim --illustrates--> figure_table
      claim/figure_table --described_by--> manuscript_passage

    Each active provenance edge must be bound to the Change Request that
    registered its downstream node. This permits a new CR to reuse older
    evidence while preventing an edge from being silently attributed to the
    upstream record's CR. Every evidence node used by a claim must trace
    upstream to a registered ART file whose bytes still match its registry
    size and SHA-256.
    """
    root = Path(project_root).expanduser().resolve()
    incoming: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for edge in active_edges:
        incoming[edge["downstream_id"]].append(edge)

    # Edge ownership is the Change Request that introduces the downstream
    # relationship. Upstream evidence may legitimately belong to an older CR
    # and be reused by a new claim; the edge itself must belong to the CR that
    # registered its downstream node.
    dependency_events_root = root / "state" / "dependencies" / "events"
    if dependency_events_root.is_symlink():
        raise ClaimEvidenceProvenanceError("dependency graph event directory must not be a symlink")
    node_request_ids: dict[str, list[str]] = defaultdict(list)
    if dependency_events_root.is_dir():
        for event_path in sorted(dependency_events_root.glob("EVT-*.json")):
            if event_path.is_symlink():
                raise ClaimEvidenceProvenanceError(
                    f"dependency graph event must not be a symlink: {event_path.name}"
                )
            try:
                event = json.loads(event_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ClaimEvidenceProvenanceError(
                    f"cannot read dependency graph event {event_path.name}: {exc}"
                ) from exc
            if not isinstance(event, dict) or event.get("event_id") != event_path.stem:
                raise ClaimEvidenceProvenanceError(
                    f"dependency graph event identity mismatch: {event_path.name}"
                )
            if event.get("event_type") == "dependency_node_registered":
                node_id = event.get("node_id")
                request_id = event.get("change_request_id")
                if isinstance(node_id, str) and isinstance(request_id, str):
                    node_request_ids[node_id].append(request_id)

    def verify_edge_change_request(edge: dict[str, Any], downstream_id: str) -> None:
        owners = node_request_ids.get(downstream_id, [])
        if len(owners) != 1:
            raise ClaimEvidenceProvenanceError(
                f"downstream node must have exactly one Change Request registration: {downstream_id}"
            )
        if edge.get("change_request_id") != owners[0]:
            raise ClaimEvidenceProvenanceError(
                "dependency edge Change Request must match its downstream node registration: "
                f"{edge.get('upstream_id')} -> {downstream_id}"
            )

    artifact_cache: dict[str, dict[str, Any]] = {}
    validated: dict[str, set[str]] = {}
    validating: set[str] = set()

    def status(node_id: str) -> str:
        value = status_records.get(node_id, {}).get("status", "current")
        if value not in {"current", "stale"}:
            raise ClaimEvidenceProvenanceError(
                f"dependency node has an unsupported status: {node_id} ({value})"
            )
        return value

    def artifact_ancestors(start_id: str) -> tuple[set[str], set[str]]:
        """Trace only declared computational ancestry through analysis nodes."""
        found: set[str] = set()
        visited: set[str] = set()
        queue: deque[str] = deque([start_id])
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            node = node_records.get(current)
            if node is None:
                raise ClaimEvidenceProvenanceError(
                    f"evidence chain references an unregistered dependency node: {current}"
                )
            node_type = node.get("node_type")
            if node_type in ARTIFACT_NODE_TYPES:
                _load_registered_artifact(root, current, artifact_cache)
                found.add(current)
                continue
            if node_type != "analysis":
                raise ClaimEvidenceProvenanceError(
                    f"evidence source must trace through analysis to a registered ART node; "
                    f"unsupported intermediate node {current} ({node_type})"
                )
            for edge in incoming.get(current, []):
                if edge.get("edge_type") not in {"derived_from", "depends_on"}:
                    continue
                verify_edge_change_request(edge, current)
                parent_id = edge["upstream_id"]
                parent = node_records.get(parent_id)
                if parent is None:
                    raise ClaimEvidenceProvenanceError(
                        f"analysis ancestry references an unregistered node: {parent_id}"
                    )
                if parent.get("node_type") in ARTIFACT_NODE_TYPES or parent.get("node_type") == "analysis":
                    queue.append(parent_id)
        if not found:
            raise ClaimEvidenceProvenanceError(
                f"evidence source {start_id} has no upstream registered ART artifact"
            )
        return found, visited

    def validate_evidence(evidence_id: str) -> set[str]:
        if evidence_id in validated:
            return validated[evidence_id]
        if evidence_id in validating:
            raise ClaimEvidenceProvenanceError(
                f"cycle encountered while validating evidence node: {evidence_id}"
            )
        validating.add(evidence_id)
        node = node_records.get(evidence_id)
        if (
            node is None
            or node.get("node_type") != "evidence"
            or not EVIDENCE_ID.fullmatch(evidence_id)
        ):
            raise ClaimEvidenceProvenanceError(
                f"claim support link does not resolve to a registered EVD evidence node: {evidence_id}"
            )
        support_edges = [
            edge for edge in incoming.get(evidence_id, [])
            if edge.get("edge_type") == "supports"
        ]
        if not support_edges:
            raise ClaimEvidenceProvenanceError(
                f"evidence node has no incoming supports edge from registered data/analysis: {evidence_id}"
            )
        artifacts: set[str] = set()
        ancestry_nodes: set[str] = {evidence_id}
        for edge in support_edges:
            verify_edge_change_request(edge, evidence_id)
            parent_id = edge["upstream_id"]
            parent = node_records.get(parent_id)
            if parent is None or parent.get("node_type") not in ARTIFACT_NODE_TYPES | {"analysis"}:
                raise ClaimEvidenceProvenanceError(
                    f"evidence supports edge has an invalid upstream node: {parent_id}"
                )
            found, traversed = artifact_ancestors(parent_id)
            artifacts.update(found)
            ancestry_nodes.update(traversed)
        if status(evidence_id) == "current":
            stale_upstream = sorted(item for item in ancestry_nodes - {evidence_id} if status(item) == "stale")
            if stale_upstream:
                raise ClaimEvidenceProvenanceError(
                    f"CURRENT evidence node depends on STALE upstream node(s): {evidence_id}: {stale_upstream}"
                )
        validating.remove(evidence_id)
        validated[evidence_id] = artifacts
        return artifacts

    def validate_claim(claim_id: str) -> set[str]:
        if claim_id in validated:
            return validated[claim_id]
        if claim_id in validating:
            raise ClaimEvidenceProvenanceError(
                f"cycle encountered while validating claim node: {claim_id}"
            )
        validating.add(claim_id)
        node = node_records.get(claim_id)
        if node is None or node.get("node_type") != "claim" or not CLAIM_ID.fullmatch(claim_id):
            raise ClaimEvidenceProvenanceError(f"figure/passage references an invalid claim node: {claim_id}")
        supports = [
            edge for edge in incoming.get(claim_id, [])
            if edge.get("edge_type") == "supports"
            and node_records.get(edge["upstream_id"], {}).get("node_type") == "evidence"
        ]
        if not supports:
            raise ClaimEvidenceProvenanceError(
                f"claim node has no incoming supports edge from an EVD evidence node: {claim_id}"
            )
        artifacts: set[str] = set()
        evidence_ids = [edge["upstream_id"] for edge in supports]
        for edge in supports:
            verify_edge_change_request(edge, claim_id)
        for evidence_id in evidence_ids:
            artifacts.update(validate_evidence(evidence_id))
        if status(claim_id) == "current":
            stale_evidence = sorted(item for item in evidence_ids if status(item) == "stale")
            if stale_evidence:
                raise ClaimEvidenceProvenanceError(
                    f"CURRENT claim depends on STALE evidence node(s): {claim_id}: {stale_evidence}"
                )
        validating.remove(claim_id)
        validated[claim_id] = artifacts
        return artifacts

    def validate_figure(figure_id: str) -> set[str]:
        if figure_id in validated:
            return validated[figure_id]
        if figure_id in validating:
            raise ClaimEvidenceProvenanceError(
                f"cycle encountered while validating figure/table node: {figure_id}"
            )
        validating.add(figure_id)
        node = node_records.get(figure_id)
        if node is None or node.get("node_type") != "figure_table":
            raise ClaimEvidenceProvenanceError(f"passage references a non-figure/table node: {figure_id}")
        illustrations = [
            edge for edge in incoming.get(figure_id, [])
            if edge.get("edge_type") == "illustrates"
            and node_records.get(edge["upstream_id"], {}).get("node_type") == "claim"
        ]
        if not illustrations:
            raise ClaimEvidenceProvenanceError(
                f"figure/table node has no incoming illustrates edge from an evidence-backed claim: {figure_id}"
            )
        for edge in illustrations:
            verify_edge_change_request(edge, figure_id)
        source_edges = [
            edge for edge in incoming.get(figure_id, [])
            if edge.get("edge_type") in {"derived_from", "depends_on"}
        ]
        if not source_edges:
            raise ClaimEvidenceProvenanceError(
                f"figure/table node has no derived_from/depends_on edge from a registered ART/analysis source: {figure_id}"
            )
        for edge in source_edges:
            verify_edge_change_request(edge, figure_id)
        artifacts: set[str] = set()
        source_ancestry_nodes: set[str] = set()
        for edge in source_edges:
            source_id = edge["upstream_id"]
            source_node = node_records.get(source_id)
            if source_node is None or source_node.get("node_type") not in ARTIFACT_NODE_TYPES | {"analysis"}:
                raise ClaimEvidenceProvenanceError(
                    f"figure/table source edge has an invalid upstream node: {source_id}"
                )
            found, traversed = artifact_ancestors(source_id)
            artifacts.update(found)
            source_ancestry_nodes.update(traversed)

        claim_ids = [edge["upstream_id"] for edge in illustrations]
        for claim_id in claim_ids:
            artifacts.update(validate_claim(claim_id))
        if status(figure_id) == "current":
            stale_claims = sorted(item for item in claim_ids if status(item) == "stale")
            if stale_claims:
                raise ClaimEvidenceProvenanceError(
                    f"CURRENT figure/table depends on STALE claim node(s): {figure_id}: {stale_claims}"
                )
            stale_sources = sorted(
                item for item in source_ancestry_nodes if status(item) == "stale"
            )
            if stale_sources:
                raise ClaimEvidenceProvenanceError(
                    f"CURRENT figure/table depends on STALE source node(s): {figure_id}: {stale_sources}"
                )
        validating.remove(figure_id)
        validated[figure_id] = artifacts
        return artifacts

    def validate_passage(passage_id: str) -> set[str]:
        if passage_id in validated:
            return validated[passage_id]
        if passage_id in validating:
            raise ClaimEvidenceProvenanceError(
                f"cycle encountered while validating manuscript passage node: {passage_id}"
            )
        validating.add(passage_id)
        node = node_records.get(passage_id)
        if node is None or node.get("node_type") != "manuscript_passage":
            raise ClaimEvidenceProvenanceError(f"expected a manuscript passage node: {passage_id}")
        parents: list[str] = []
        for edge in incoming.get(passage_id, []):
            parent = node_records.get(edge["upstream_id"], {})
            if parent.get("node_type") == "claim" and edge.get("edge_type") in {"described_by", "supports"}:
                verify_edge_change_request(edge, passage_id)
                parents.append(edge["upstream_id"])
            elif parent.get("node_type") == "figure_table" and edge.get("edge_type") == "described_by":
                verify_edge_change_request(edge, passage_id)
                parents.append(edge["upstream_id"])
        parents = sorted(set(parents))
        if not parents:
            raise ClaimEvidenceProvenanceError(
                f"manuscript passage has no described_by/supports link from a claim or figure/table: {passage_id}"
            )
        artifacts: set[str] = set()
        for parent_id in parents:
            parent_type = node_records[parent_id]["node_type"]
            artifacts.update(
                validate_claim(parent_id) if parent_type == "claim" else validate_figure(parent_id)
            )
        if status(passage_id) == "current":
            stale_parents = sorted(item for item in parents if status(item) == "stale")
            if stale_parents:
                raise ClaimEvidenceProvenanceError(
                    f"CURRENT manuscript passage depends on STALE claim/figure node(s): {passage_id}: {stale_parents}"
                )
        validating.remove(passage_id)
        validated[passage_id] = artifacts
        return artifacts

    relevant = sorted(set(relevant_node_ids))
    touched_claims: set[str] = set()
    touched_figures: set[str] = set()
    touched_passages: set[str] = set()
    all_artifacts: set[str] = set()
    evidence_ids: set[str] = set()
    support_edge_count = 0
    illustrates_edge_count = 0
    described_by_edge_count = 0

    for node_id in relevant:
        node = node_records.get(node_id)
        if node is None:
            continue
        node_type = node.get("node_type")
        if node_type == "evidence":
            all_artifacts.update(validate_evidence(node_id))
        elif node_type == "claim":
            touched_claims.add(node_id)
            all_artifacts.update(validate_claim(node_id))
        elif node_type == "figure_table":
            touched_figures.add(node_id)
            all_artifacts.update(validate_figure(node_id))
        elif node_type == "manuscript_passage":
            touched_passages.add(node_id)
            all_artifacts.update(validate_passage(node_id))

    for node_id in validated:
        if node_records.get(node_id, {}).get("node_type") == "evidence":
            evidence_ids.add(node_id)
    for edge in active_edges:
        if edge["downstream_id"] in validated:
            if edge.get("edge_type") == "supports":
                support_edge_count += 1
            elif edge.get("edge_type") == "illustrates":
                illustrates_edge_count += 1
            elif edge.get("edge_type") == "described_by":
                described_by_edge_count += 1

    return {
        "claim_ids_verified": sorted(touched_claims),
        "figure_table_ids_verified": sorted(touched_figures),
        "manuscript_passage_ids_verified": sorted(touched_passages),
        "evidence_ids_verified": sorted(evidence_ids),
        "registered_artifact_ids_verified": sorted(all_artifacts),
        "supports_edges_verified": support_edge_count,
        "illustrates_edges_verified": illustrates_edge_count,
        "described_by_edges_verified": described_by_edge_count,
        "scientific_validity_assessed": False,
    }
