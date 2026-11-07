from __future__ import annotations

from pathlib import Path

import pytest

from smaf.project.dependencies import DependencyGraph


def _graph(tmp_path: Path) -> DependencyGraph:
    project = tmp_path / "paper"
    project.mkdir()
    return DependencyGraph(project)


def test_change_marks_only_downstream_chain_stale(tmp_path: Path) -> None:
    graph = _graph(tmp_path)
    for node_id, node_type in [
        ("ART-XRD-01", "source_artifact"),
        ("ANA-014", "analysis"),
        ("EVD-031", "evidence"),
        ("CLM-008", "claim"),
        ("FIG-004", "figure_table"),
        ("TXT-DISC-03", "manuscript_passage"),
        ("ART-FTIR-01", "source_artifact"),
        ("ANA-FTIR-01", "analysis"),
        ("TXT-INTRO-01", "manuscript_passage"),
    ]:
        graph.register_node(node_id, node_type)

    for upstream, downstream in [
        ("ART-XRD-01", "ANA-014"),
        ("ANA-014", "EVD-031"),
        ("EVD-031", "CLM-008"),
        ("CLM-008", "FIG-004"),
        ("FIG-004", "TXT-DISC-03"),
        ("ART-FTIR-01", "ANA-FTIR-01"),
    ]:
        graph.add_edge(upstream, downstream)

    impacted = graph.propagate_stale(
        "ART-XRD-01",
        reason="The author replaced the XRD source with a new data version.",
        change_request_id="CR-2026-0001",
    )
    stale_ids = {item["node_id"] for item in impacted}

    assert stale_ids == {"ANA-014", "EVD-031", "CLM-008", "FIG-004", "TXT-DISC-03"}
    assert graph.get_status("ART-XRD-01")["status"] == "current"
    assert graph.get_status("ANA-014")["status"] == "stale"
    assert graph.get_status("TXT-DISC-03")["status"] == "stale"
    assert graph.get_status("ANA-FTIR-01")["status"] == "current"
    assert graph.get_status("TXT-INTRO-01")["status"] == "current"


def test_dependency_graph_rejects_cycles_and_unknown_nodes(tmp_path: Path) -> None:
    graph = _graph(tmp_path)
    graph.register_node("ANA-1", "analysis")
    graph.register_node("EVD-1", "evidence")
    graph.add_edge("ANA-1", "EVD-1")
    with pytest.raises(ValueError, match="cycle"):
        graph.add_edge("EVD-1", "ANA-1")
    with pytest.raises(FileNotFoundError, match="not registered"):
        graph.add_edge("ANA-1", "CLM-1")


def test_stale_and_current_history_is_append_only(tmp_path: Path) -> None:
    graph = _graph(tmp_path)
    graph.register_node("ART-1", "source_artifact")
    graph.register_node("ANA-1", "analysis")
    graph.add_edge("ART-1", "ANA-1")
    before = len(list(graph.events_root.glob("EVT-*.json")))

    graph.propagate_stale("ART-1", reason="Source updated.")
    stale = graph.get_status("ANA-1")
    assert stale["status"] == "stale"

    current = graph.mark_current("ANA-1", reason="Analysis rerun from current input.", verified_by="author")
    assert current["status"] == "current"
    assert current["event_count"] == 3
    assert len(list(graph.events_root.glob("EVT-*.json"))) == before + 2

    graph.propagate_stale("ART-1", reason="Source changed again.")
    assert graph.get_status("ANA-1")["status"] == "stale"


def test_adding_same_edge_is_idempotent_and_does_not_create_duplicate(tmp_path: Path) -> None:
    graph = _graph(tmp_path)
    graph.register_node("ART-1", "source_artifact")
    graph.register_node("ANA-1", "analysis")
    first = graph.add_edge("ART-1", "ANA-1", edge_type="derived_from")
    second = graph.add_edge("ART-1", "ANA-1", edge_type="derived_from")
    assert first["edge_id"] == second["edge_id"]
    assert len(graph.list_edges()) == 1


def test_edge_correction_uses_tombstone_and_no_longer_affects_impact(tmp_path: Path) -> None:
    graph = _graph(tmp_path)
    graph.register_node("ART-1", "source_artifact")
    graph.register_node("ANA-1", "analysis")
    edge = graph.add_edge("ART-1", "ANA-1")
    retired = graph.retire_edge(edge["edge_id"], reason="The analysis did not use this source.")
    assert retired["status"] == "retired"
    assert len(graph.list_edges()) == 0
    assert len(graph.list_edges(include_retired=True)) == 1
    assert graph.propagate_stale("ART-1", reason="Later source correction.") == []
    assert graph.get_status("ANA-1")["status"] == "current"


def test_node_type_conflict_and_bad_status_requests_are_rejected(tmp_path: Path) -> None:
    graph = _graph(tmp_path)
    graph.register_node("CLM-1", "claim")
    with pytest.raises(ValueError, match="already exists"):
        graph.register_node("CLM-1", "analysis")
    with pytest.raises(FileNotFoundError):
        graph.get_status("NO-SUCH-NODE")
    with pytest.raises(ValueError, match="reason and verified_by"):
        graph.mark_current("CLM-1", reason="", verified_by="author")
