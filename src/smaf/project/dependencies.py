"""Append-only dependency graph and targeted STALE propagation."""
from __future__ import annotations

import argparse
import json
import os
import re
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

NODE_TYPES = {
    "source_artifact", "derived_artifact", "analysis", "evidence",
    "claim", "figure_table", "manuscript_passage", "bibliographic_reference", "review_report",
    "compliance_report", "other",
}
EDGE_TYPES = {
    "derived_from", "supports", "illustrates", "described_by", "cited_by", "documents",
    "reviewed_by", "checked_by", "depends_on", "other",
}
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{prefix}-{stamp}-{uuid.uuid4().hex[:8]}"


def _validate_id(value: str) -> str:
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise ValueError(f"invalid dependency node identifier: {value!r}")
    return value


def _write_new(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


class DependencyGraph:
    """Directed upstream -> downstream graph with immutable nodes, edges and events."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.root = self.project_root / "state" / "dependencies"
        self.nodes_root = self.root / "nodes"
        self.edges_root = self.root / "edges"
        self.events_root = self.root / "events"

    def _node_path(self, node_id: str) -> Path:
        node_id = _validate_id(node_id)
        return self.nodes_root / f"{node_id}.json"

    def register_node(
        self, node_id: str, node_type: str, *, label: str | None = None,
        change_request_id: str | None = None,
    ) -> dict[str, Any]:
        if node_type not in NODE_TYPES:
            raise ValueError(f"unsupported node_type: {node_type}")
        if change_request_id is not None and not re.fullmatch(r"CR-[A-Za-z0-9._-]+", change_request_id):
            raise ValueError("change_request_id must be a valid CR-... identifier")
        path = self._node_path(node_id)
        if path.exists():
            existing = _load(path)
            if existing["node_type"] != node_type:
                raise ValueError(
                    f"node {node_id} already exists as {existing['node_type']}, not {node_type}"
                )
            return existing
        node = {
            "node_id": node_id,
            "node_type": node_type,
            "label": label or node_id,
            "registered_at": _now(),
        }
        _write_new(path, node)
        event = {
            "event_id": _new_id("EVT"),
            "event_type": "dependency_node_registered",
            "recorded_at": _now(),
            "node_id": node_id,
            "status": "current",
            "reason": "Node registered in the project dependency graph.",
            **({"change_request_id": change_request_id} if change_request_id else {}),
        }
        _write_new(self.events_root / f"{event['event_id']}.json", event)
        return node

    def list_nodes(self) -> list[dict[str, Any]]:
        return [_load(path) for path in sorted(self.nodes_root.glob("*.json"))] if self.nodes_root.is_dir() else []

    def list_edges(self, *, include_retired: bool = False) -> list[dict[str, Any]]:
        edges = [_load(path) for path in sorted(self.edges_root.glob("EDGE-*.json"))] if self.edges_root.is_dir() else []
        if include_retired or not edges:
            return edges
        retired = set()
        if self.events_root.is_dir():
            for path in self.events_root.glob("EVT-*.json"):
                event = _load(path)
                if event.get("event_type") == "dependency_edge_retired":
                    retired.add(event["edge_id"])
        return [edge for edge in edges if edge["edge_id"] not in retired]

    def _adjacency(self) -> dict[str, set[str]]:
        graph: dict[str, set[str]] = {}
        for edge in self.list_edges():
            graph.setdefault(edge["upstream_id"], set()).add(edge["downstream_id"])
        return graph

    def _reachable(self, start: str, target: str) -> bool:
        adjacency = self._adjacency()
        queue = [start]
        visited = set()
        while queue:
            current = queue.pop()
            if current == target:
                return True
            if current in visited:
                continue
            visited.add(current)
            queue.extend(sorted(adjacency.get(current, ()), reverse=True))
        return False

    def add_edge(
        self,
        upstream_id: str,
        downstream_id: str,
        *,
        edge_type: str = "depends_on",
        reason: str = "",
        change_request_id: str | None = None,
    ) -> dict[str, Any]:
        upstream_id = _validate_id(upstream_id)
        downstream_id = _validate_id(downstream_id)
        if upstream_id == downstream_id:
            raise ValueError("a dependency node cannot depend on itself")
        if edge_type not in EDGE_TYPES:
            raise ValueError(f"unsupported edge_type: {edge_type}")
        if change_request_id is not None and not re.fullmatch(r"CR-[A-Za-z0-9._-]+", change_request_id):
            raise ValueError("change_request_id must be a valid CR-... identifier")
        if not self._node_path(upstream_id).is_file():
            raise FileNotFoundError(f"upstream node is not registered: {upstream_id}")
        if not self._node_path(downstream_id).is_file():
            raise FileNotFoundError(f"downstream node is not registered: {downstream_id}")
        for existing in self.list_edges():
            if existing["upstream_id"] == upstream_id and existing["downstream_id"] == downstream_id:
                if existing["edge_type"] == edge_type:
                    return existing
        if self._reachable(downstream_id, upstream_id):
            raise ValueError(f"edge {upstream_id} -> {downstream_id} would create a dependency cycle")
        edge = {
            "edge_id": _new_id("EDGE"),
            "upstream_id": upstream_id,
            "downstream_id": downstream_id,
            "edge_type": edge_type,
            "created_at": _now(),
            "reason": reason,
            **({"change_request_id": change_request_id} if change_request_id else {}),
        }
        _write_new(self.edges_root / f"{edge['edge_id']}.json", edge)
        return edge

    def retire_edge(self, edge_id: str, *, reason: str) -> dict[str, Any]:
        """Retire a mistaken/outdated edge by tombstone; never delete its history."""
        _validate_id(edge_id)
        if not reason or not reason.strip():
            raise ValueError("a non-empty retirement reason is required")
        all_edges = {edge["edge_id"]: edge for edge in self.list_edges(include_retired=True)}
        if edge_id not in all_edges:
            raise FileNotFoundError(f"unknown dependency edge: {edge_id}")
        if edge_id not in {edge["edge_id"] for edge in self.list_edges()}:
            return {"edge_id": edge_id, "status": "retired", "already_retired": True}
        event = {
            "event_id": _new_id("EVT"),
            "event_type": "dependency_edge_retired",
            "recorded_at": _now(),
            "edge_id": edge_id,
            "upstream_id": all_edges[edge_id]["upstream_id"],
            "downstream_id": all_edges[edge_id]["downstream_id"],
            "reason": reason.strip(),
        }
        _write_new(self.events_root / f"{event['event_id']}.json", event)
        return {"edge_id": edge_id, "status": "retired", "event_id": event["event_id"]}

    def _events_for_node(self, node_id: str) -> list[dict[str, Any]]:
        result = []
        for path in self.events_root.glob("EVT-*.json") if self.events_root.is_dir() else []:
            item = _load(path)
            if item.get("node_id") == node_id:
                result.append(item)
        return sorted(result, key=lambda item: (item["recorded_at"], item["event_id"]))

    def get_status(self, node_id: str) -> dict[str, Any]:
        node = _load(self._node_path(node_id))
        events = self._events_for_node(node_id)
        last = events[-1] if events else None
        return {
            **node,
            "status": last.get("status", "current") if last else "current",
            "last_event": last,
            "event_count": len(events),
        }

    def list_status(self) -> list[dict[str, Any]]:
        return [self.get_status(node["node_id"]) for node in self.list_nodes()]

    def propagate_stale(
        self,
        changed_node_id: str,
        *,
        reason: str,
        change_request_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Mark only descendants of the changed upstream node STALE.

        The changed node itself is not marked stale. Every event records the
        originating node and a shortest dependency path for auditability.
        """
        changed_node_id = _validate_id(changed_node_id)
        if not self._node_path(changed_node_id).is_file():
            raise FileNotFoundError(f"unknown changed node: {changed_node_id}")
        if not reason or not reason.strip():
            raise ValueError("a non-empty reason is required")
        adjacency = self._adjacency()
        queue: deque[tuple[str, list[str]]] = deque([(changed_node_id, [changed_node_id])])
        visited = {changed_node_id}
        impacted: list[dict[str, Any]] = []
        while queue:
            current, path = queue.popleft()
            for child in sorted(adjacency.get(current, ())):
                if child in visited:
                    continue
                visited.add(child)
                child_path = path + [child]
                event = {
                    "event_id": _new_id("EVT"),
                    "event_type": "dependency_marked_stale",
                    "recorded_at": _now(),
                    "node_id": child,
                    "status": "stale",
                    "trigger_node_id": changed_node_id,
                    "dependency_path": child_path,
                    "reason": reason.strip(),
                    "change_request_id": change_request_id,
                }
                _write_new(self.events_root / f"{event['event_id']}.json", event)
                impacted.append({
                    "node_id": child,
                    "status": "stale",
                    "dependency_path": child_path,
                    "event_id": event["event_id"],
                })
                queue.append((child, child_path))
        return impacted

    def mark_current(
        self, node_id: str, *, reason: str, verified_by: str,
        change_request_id: str | None = None,
    ) -> dict[str, Any]:
        """Append a CURRENT event after an output has been explicitly refreshed."""
        node_id = _validate_id(node_id)
        if not self._node_path(node_id).is_file():
            raise FileNotFoundError(f"unknown dependency node: {node_id}")
        if not reason or not reason.strip() or not verified_by or not verified_by.strip():
            raise ValueError("reason and verified_by are required")
        if change_request_id is not None and not re.fullmatch(r"CR-[A-Za-z0-9._-]+", change_request_id):
            raise ValueError("change_request_id must be a valid CR-... identifier")
        event = {
            "event_id": _new_id("EVT"),
            "event_type": "dependency_marked_current",
            "recorded_at": _now(),
            "node_id": node_id,
            "status": "current",
            "reason": reason.strip(),
            "verified_by": verified_by.strip(),
            **({"change_request_id": change_request_id} if change_request_id else {}),
        }
        _write_new(self.events_root / f"{event['event_id']}.json", event)
        return self.get_status(node_id)


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage SMAF project dependency nodes and edges.")
    sub = parser.add_subparsers(dest="command", required=True)

    node = sub.add_parser("add-node")
    node.add_argument("--project-root", required=True, type=Path)
    node.add_argument("--id", required=True)
    node.add_argument("--type", required=True, choices=sorted(NODE_TYPES))
    node.add_argument("--label")
    node.add_argument("--request-id")

    edge = sub.add_parser("add-edge")
    edge.add_argument("--project-root", required=True, type=Path)
    edge.add_argument("--upstream", required=True)
    edge.add_argument("--downstream", required=True)
    edge.add_argument("--type", default="depends_on", choices=sorted(EDGE_TYPES))
    edge.add_argument("--reason", default="")
    edge.add_argument("--request-id")

    retire = sub.add_parser("remove-edge", help="Append a retirement event; the edge record is retained.")
    retire.add_argument("--project-root", required=True, type=Path)
    retire.add_argument("--edge-id", required=True)
    retire.add_argument("--reason", required=True)

    current = sub.add_parser("mark-current")
    current.add_argument("--project-root", required=True, type=Path)
    current.add_argument("--id", required=True)
    current.add_argument("--reason", required=True)
    current.add_argument("--verified-by", required=True)
    current.add_argument("--request-id")

    status = sub.add_parser("status")
    status.add_argument("--project-root", required=True, type=Path)
    status.add_argument("--id")

    args = parser.parse_args()
    graph = DependencyGraph(args.project_root)
    if args.command == "add-node":
        result = graph.register_node(args.id, args.type, label=args.label, change_request_id=args.request_id)
    elif args.command == "add-edge":
        result = graph.add_edge(args.upstream, args.downstream, edge_type=args.type, reason=args.reason, change_request_id=args.request_id)
    elif args.command == "remove-edge":
        result = graph.retire_edge(args.edge_id, reason=args.reason)
    elif args.command == "mark-current":
        result = graph.mark_current(args.id, reason=args.reason, verified_by=args.verified_by, change_request_id=args.request_id)
    elif args.id:
        result = graph.get_status(args.id)
    else:
        result = graph.list_status()
    _print(result)
    return 0


def impact_main() -> int:
    parser = argparse.ArgumentParser(description="Mark only downstream dependants of a changed node STALE.")
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--changed-id", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--change-request-id")
    args = parser.parse_args()
    graph = DependencyGraph(args.project_root)
    impacted = graph.propagate_stale(
        args.changed_id,
        reason=args.reason,
        change_request_id=args.change_request_id,
    )
    _print({
        "changed_node_id": args.changed_id,
        "stale_count": len(impacted),
        "stale_nodes": impacted,
        "unrelated_nodes_unchanged": True,
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
