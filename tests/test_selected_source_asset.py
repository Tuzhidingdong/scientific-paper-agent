from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from smaf.project.state import ProjectState
from smaf.runtime.bridge import SMAFBridge


def test_selected_source_asset_is_pinned_and_included_in_handoff(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    source = project / "figures" / "Figure_4.tif"
    source.parent.mkdir()
    source.write_bytes(b"author supplied figure bytes")
    expected_hash = hashlib.sha256(source.read_bytes()).hexdigest()

    request = ProjectState(project).create_change_request(
        user_request="Create a standalone Word file for Figure 4.",
        task_type="update_figure_table",
        template_scope="figure_caption_only",
        selected_source_asset="figures/Figure_4.tif",
    )
    selected = request["scope"]["selected_source_asset"]
    assert selected == {
        "relative_path": "figures/Figure_4.tif",
        "file_name": "Figure_4.tif",
        "size_bytes": source.stat().st_size,
        "sha256": expected_hash,
    }

    bridge = SMAFBridge(project)
    receipt = bridge.prepare(
        request_id=request["request_id"],
        target="opencode",
        objective="Prepare the selected figure caption deliverable.",
    )
    packet = bridge.inspect(receipt["handoff_id"])
    assert packet["scope"]["selected_source_asset"]["relative_path"] == "figures/Figure_4.tif"
    assert any(item["relative_path"] == "figures/Figure_4.tif" for item in packet["input_files"])


def test_handoff_refuses_a_selected_source_asset_changed_after_request(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    source = project / "figure.png"
    source.write_bytes(b"original")
    request = ProjectState(project).create_change_request(
        user_request="Create Figure 1 caption document.",
        task_type="update_figure_table",
        template_scope="figure_caption_only",
        selected_source_asset="figure.png",
    )
    source.write_bytes(b"changed")

    with pytest.raises(ValueError, match="selected source asset changed"):
        SMAFBridge(project).prepare(
            request_id=request["request_id"],
            target="opencode",
            objective="Prepare figure deliverable.",
        )


def test_selected_source_asset_must_be_inside_project(tmp_path: Path) -> None:
    project = tmp_path / "paper"
    project.mkdir()
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"not in project")

    with pytest.raises(ValueError, match="inside the project root"):
        ProjectState(project).create_change_request(
            user_request="Create a figure caption.",
            selected_source_asset=outside,
        )
