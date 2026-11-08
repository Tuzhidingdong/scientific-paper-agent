from __future__ import annotations

from pathlib import Path

import pytest

from smaf.project.claim_provenance import (
    ClaimEvidenceProvenanceError,
    evaluate_claim_evidence_figure_provenance,
)
from smaf.project.dependencies import DependencyGraph
from smaf.project.registry import DataRegistry


def _chain(tmp_path: Path, *, include_claim_link: bool = True, connect_artifact: bool = True):
    root = tmp_path / "project"
    root.mkdir()
    source = root / "source.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    artifact = DataRegistry(root).register([source], source_class="instrument_export")[0]

    graph = DependencyGraph(root)
    graph.register_node(artifact["artifact_id"], "source_artifact")
    graph.register_node("ANA-test", "analysis")
    graph.register_node("EVD-test", "evidence")
    graph.register_node("CLM-test", "claim")
    graph.register_node("FIG-test", "figure_table")
    graph.register_node("TXT-test", "manuscript_passage")
    if connect_artifact:
        graph.add_edge(artifact["artifact_id"], "ANA-test", edge_type="derived_from")
    graph.add_edge("ANA-test", "EVD-test", edge_type="supports")
    if include_claim_link:
        graph.add_edge("EVD-test", "CLM-test", edge_type="supports")
    graph.add_edge(artifact["artifact_id"], "FIG-test", edge_type="derived_from")
    graph.add_edge("CLM-test", "FIG-test", edge_type="illustrates")
    graph.add_edge("FIG-test", "TXT-test", edge_type="described_by")
    return root, graph, artifact


def _evaluate(root: Path, graph: DependencyGraph, node_ids: list[str]):
    return evaluate_claim_evidence_figure_provenance(
        root,
        node_records={item["node_id"]: item for item in graph.list_nodes()},
        status_records={item["node_id"]: item for item in graph.list_status()},
        active_edges=graph.list_edges(),
        relevant_node_ids=node_ids,
    )


def test_valid_claim_figure_and_passage_have_registered_artifact_provenance(tmp_path: Path):
    root, graph, artifact = _chain(tmp_path)

    result = _evaluate(root, graph, ["CLM-test", "FIG-test", "TXT-test"])

    assert result["claim_ids_verified"] == ["CLM-test"]
    assert result["figure_table_ids_verified"] == ["FIG-test"]
    assert result["manuscript_passage_ids_verified"] == ["TXT-test"]
    assert result["evidence_ids_verified"] == ["EVD-test"]
    assert result["registered_artifact_ids_verified"] == [artifact["artifact_id"]]
    assert result["scientific_validity_assessed"] is False


def test_claim_without_evidence_support_edge_is_rejected(tmp_path: Path):
    root, graph, _ = _chain(tmp_path, include_claim_link=False)

    with pytest.raises(ClaimEvidenceProvenanceError, match="no incoming supports edge from an EVD evidence node"):
        _evaluate(root, graph, ["CLM-test"])


def test_evidence_without_registered_artifact_ancestry_is_rejected(tmp_path: Path):
    root, graph, _ = _chain(tmp_path, connect_artifact=False)

    with pytest.raises(ClaimEvidenceProvenanceError, match="no upstream registered ART artifact"):
        _evaluate(root, graph, ["CLM-test"])


def test_figure_without_illustrated_claim_is_rejected(tmp_path: Path):
    root, graph, _ = _chain(tmp_path)
    edge = next(
        edge for edge in graph.list_edges()
        if edge["upstream_id"] == "CLM-test" and edge["downstream_id"] == "FIG-test"
    )
    graph.retire_edge(edge["edge_id"], reason="Fixture removes the claim-to-figure link.")

    with pytest.raises(ClaimEvidenceProvenanceError, match="no incoming illustrates edge"):
        _evaluate(root, graph, ["FIG-test"])


def test_figure_without_registered_source_artifact_is_rejected(tmp_path: Path):
    root, graph, artifact = _chain(tmp_path)
    edge = next(
        edge for edge in graph.list_edges()
        if edge["upstream_id"] == artifact["artifact_id"] and edge["downstream_id"] == "FIG-test"
    )
    graph.retire_edge(edge["edge_id"], reason="Fixture removes the figure source link.")

    with pytest.raises(ClaimEvidenceProvenanceError, match="no derived_from/depends_on edge"):
        _evaluate(root, graph, ["FIG-test"])


def test_current_figure_cannot_depend_on_stale_source_artifact(tmp_path: Path):
    root, graph, _ = _chain(tmp_path)
    source = root / "second-source.csv"
    source.write_text("x,y\n2,4\n", encoding="utf-8")
    second = DataRegistry(root).register([source], source_class="instrument_export")[0]
    graph.register_node(second["artifact_id"], "source_artifact")
    graph.register_node("ANA-figure-source", "analysis")
    graph.add_edge(second["artifact_id"], "ANA-figure-source", edge_type="derived_from")
    graph.add_edge("ANA-figure-source", "FIG-test", edge_type="derived_from")
    graph.propagate_stale(second["artifact_id"], reason="The figure source was superseded.")
    graph.mark_current(
        "FIG-test",
        reason="Deliberately inconsistent fixture: figure refreshed without replacing its stale source.",
        verified_by="test",
    )

    with pytest.raises(ClaimEvidenceProvenanceError, match="CURRENT figure/table depends on STALE source"):
        _evaluate(root, graph, ["FIG-test"])


def test_passage_without_claim_or_figure_description_is_rejected(tmp_path: Path):
    root, graph, _ = _chain(tmp_path)
    edge = next(
        edge for edge in graph.list_edges()
        if edge["upstream_id"] == "FIG-test" and edge["downstream_id"] == "TXT-test"
    )
    graph.retire_edge(edge["edge_id"], reason="Fixture removes the figure-to-passage link.")

    with pytest.raises(ClaimEvidenceProvenanceError, match="no described_by/supports link"):
        _evaluate(root, graph, ["TXT-test"])


def test_current_claim_cannot_rely_on_stale_evidence(tmp_path: Path):
    root, graph, _ = _chain(tmp_path)
    artifact_id = next(item["artifact_id"] for item in DataRegistry(root).list_artifacts())
    graph.propagate_stale(artifact_id, reason="The source artifact changed.")
    graph.mark_current(
        "CLM-test",
        reason="Deliberately inconsistent fixture: claim marked current without refreshing evidence.",
        verified_by="test",
    )

    with pytest.raises(ClaimEvidenceProvenanceError, match="CURRENT claim depends on STALE evidence"):
        _evaluate(root, graph, ["CLM-test"])


def test_registered_artifact_hash_mismatch_is_rejected(tmp_path: Path):
    root, graph, artifact = _chain(tmp_path)
    (root / artifact["relative_path"]).write_text("tampered\n", encoding="utf-8")

    with pytest.raises(ClaimEvidenceProvenanceError, match="bytes no longer match"):
        _evaluate(root, graph, ["CLM-test"])
