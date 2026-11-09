from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pytest

from smaf.figures.policy import FigurePolicyResolver
from smaf.figures.renderer import FigureRenderError, _write_runner_script, render_figure_content
from smaf.figures.semantics import FigureSemanticError, FigureSemanticRegistry
from smaf.project.blueprint import BlueprintManager
from smaf.project.registry import DataRegistry


def _project_with_render_data(tmp_path: Path):
    root = tmp_path / "figure-project"
    root.mkdir()
    source = root / "measurements.csv"
    source.write_text(
        "potential,current,error,condition,bar_category,value_a,value_b,x,y,z\n"
        "0.1,1.2,0.1,Control,Control-1,1.0,1.4,0,0,1.0\n"
        "0.2,1.5,0.1,Control,Control-2,1.2,1.6,1,0,2.0\n"
        "0.1,0.9,0.08,Test,Test-1,1.8,1.9,0,1,3.0\n"
        "0.2,1.1,0.09,Test,Test-2,2.0,2.1,1,1,4.0\n",
        encoding="utf-8",
    )
    artifact = DataRegistry(root).register(
        [source], source_class="instrument_export"
    )[0]
    artifact_id = artifact["artifact_id"]
    proposal = {
        "working_title": "Deterministic figure renderer fixture",
        "research_question": "Can the registered numerical table be rendered from a typed figure specification?",
        "research_gap": "Test fixture only.",
        "proposed_thesis": "The fixture validates deterministic rendering, not scientific interpretation.",
        "narrative_arc": [{
            "step": "Render a registered measurement table.",
            "argument": "Only explicitly selected source data are available to the renderer.",
            "supporting_artifact_ids": [artifact_id],
            "limitations": ["Test fixture only."],
        }],
        "registered_artifact_ids": [artifact_id],
        "author_selected_artifact_ids": [artifact_id],
        "potential_contributions": [],
        "artifact_assignments": [{
            "artifact_id": artifact_id,
            "asset_kind": "dataset",
            "proposed_role": "raw_data",
            "proposed_section": "Results",
            "related_artifact_ids": [],
            "rationale": "Deterministic renderer fixture.",
            "confidence": "medium",
            "needs_author_confirmation": False,
            "notes": "",
        }],
        "methods_map": [],
        "figure_plan": ["FIG-RENDER-001"],
        "paper_outline": [{
            "section": "Results",
            "purpose": "Exercise deterministic figure rendering.",
            "supporting_artifact_ids": [artifact_id],
            "planned_figure_ids": ["FIG-RENDER-001"],
        }],
        "unassigned_artifact_ids": [],
        "open_questions": [],
        "limitations": ["Test fixture only."],
    }
    proposal_path = root / "blueprint-proposal.json"
    proposal_path.write_text(
        json.dumps(proposal, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    manager = BlueprintManager(root)
    proposed = manager.propose(proposal_path)
    manager.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approve the exact registered renderer fixture.",
    )
    specs_dir = root / "plans" / "figures" / "specs"
    specs_dir.mkdir(parents=True)
    scripts_dir = root / "scripts" / "figures"
    scripts_dir.mkdir(parents=True)
    source_script = scripts_dir / "fixture.py"
    source_script.write_text("# deterministic renderer test source\n", encoding="utf-8")
    return root, artifact, source_script


def _axis(label: str, unit: str) -> dict:
    return {
        "label": label,
        "unit": unit,
        "scale": "linear",
        "minimum": None,
        "maximum": None,
    }


def _line_spec(artifact_id: str) -> dict:
    return {
        "schema_version": "1.0",
        "figure_id": "FIG-RENDER-001",
        "purpose": "Compare the registered current response over potential.",
        "key_message": "The test sample has a different current response from the control.",
        "width_profile": "single_column",
        "layout_template": "single",
        "panels": [{
            "panel_id": "a",
            "role": "main_result",
            "message": "Current response.",
            "plot_type": "line",
            "source_artifact_ids": [artifact_id],
            "claim_ids": ["CLM-RENDER-001"],
            "x_axis": _axis("Potential", "V"),
            "y_axis": _axis("Current", "mA"),
            "series": [{
                "series_id": "test-sample",
                "label": "Test sample",
                "entity_id": "sample:test",
                "source_artifact_id": artifact_id,
                "x_field": "potential",
                "y_field": "current",
                "error_field": None,
                "value_field": None,
                "filters": [{"field": "condition", "operator": "eq", "value": "Test"}],
                "claim_ids": ["CLM-RENDER-001"],
                "limitations": [],
            }],
            "limitations": [],
        }],
        "shared_legend": "none",
        "shared_colourbar": False,
        "source_artifact_ids": [artifact_id],
        "claim_ids": ["CLM-RENDER-001"],
        "rationale": "Renderer integration test.",
        "open_questions": [],
    }


def _persist_spec_and_policy(root: Path, spec: dict) -> tuple[Path, dict]:
    spec_path = root / "plans" / "figures" / "specs" / f"{spec['figure_id']}.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    policy = FigurePolicyResolver(root).resolve(spec_path)
    return spec_path, policy


def test_panel_renderer_renders_registered_line_data_under_persisted_policy(tmp_path: Path) -> None:
    root, artifact, source_script = _project_with_render_data(tmp_path)
    spec_path, policy = _persist_spec_and_policy(root, _line_spec(artifact["artifact_id"]))

    figure, metadata = render_figure_content(
        root,
        spec_path,
        root / policy["record_relative_path"],
        source_script_path=source_script,
    )
    try:
        assert len(figure.axes) == 1
        line = figure.axes[0].lines[0]
        assert list(line.get_xdata()) == [0.1, 0.2]
        assert list(line.get_ydata()) == [0.9, 1.1]
        assert figure.axes[0].get_xlabel() == "Potential (V)"
        assert figure.axes[0].get_ylabel() == "Current (mA)"
        assert metadata["source_artifact_ids"] == [artifact["artifact_id"]]
        assert metadata["effective_policy_id"] == policy["policy_id"]
        assert len(metadata["source_hashes"][0]) == 64
        assert len(metadata["semantic_assignments"]) == 1
        semantic = metadata["semantic_assignments"][0]
        assert semantic["entity_id"] == "sample:test"
        assert (root / semantic["relative_path"]).is_file()
        assert len(semantic["sha256"]) == 64
    finally:
        plt.close(figure)


def test_figure_composer_places_ordered_panels_on_fixed_grid(tmp_path: Path) -> None:
    root, artifact, source_script = _project_with_render_data(tmp_path)
    first = _line_spec(artifact["artifact_id"])["panels"][0]
    second = {
        **first,
        "panel_id": "b",
        "role": "comparison",
        "message": "Current response as a scatter plot.",
        "plot_type": "scatter",
        "series": [{
            **first["series"][0],
            "series_id": "control-sample",
            "label": "Control",
            "entity_id": "sample:control",
            "filters": [{"field": "condition", "operator": "eq", "value": "Control"}],
        }],
    }
    spec = _line_spec(artifact["artifact_id"])
    spec["layout_template"] = "grid_1x2"
    spec["panels"] = [first, second]
    spec_path, policy = _persist_spec_and_policy(root, spec)

    figure, _ = render_figure_content(
        root, spec_path, root / policy["record_relative_path"], source_script_path=source_script
    )
    try:
        assert len(figure.axes) == 2
        assert len(figure.axes[0].lines) == 1
        assert len(figure.axes[1].collections) == 1
        assert figure.get_figwidth() * 25.4 == pytest.approx(89.0, abs=0.1)
    finally:
        plt.close(figure)


def test_panel_renderer_renders_grouped_bar_without_implicit_aggregation(tmp_path: Path) -> None:
    root, artifact, source_script = _project_with_render_data(tmp_path)
    spec = _line_spec(artifact["artifact_id"])
    panel = spec["panels"][0]
    panel["plot_type"] = "grouped_bar"
    panel["x_axis"] = _axis("Condition", "")
    panel["y_axis"] = _axis("Response", "a.u.")
    panel["series"] = [
        {
            **panel["series"][0],
            "series_id": "value-a",
            "label": "Series A",
            "entity_id": "series:A",
            "x_field": "bar_category",
            "y_field": "value_a",
            "filters": [],
        },
        {
            **panel["series"][0],
            "series_id": "value-b",
            "label": "Series B",
            "entity_id": "series:B",
            "x_field": "bar_category",
            "y_field": "value_b",
            "filters": [],
        },
    ]
    spec_path, policy = _persist_spec_and_policy(root, spec)

    figure, _ = render_figure_content(
        root, spec_path, root / policy["record_relative_path"], source_script_path=source_script
    )
    try:
        assert len(figure.axes[0].patches) == 8
        assert [label.get_text() for label in figure.axes[0].get_xticklabels()] == ["Control-1", "Control-2", "Test-1", "Test-2"]
    finally:
        plt.close(figure)


def test_panel_renderer_renders_heatmap_with_shared_colourbar(tmp_path: Path) -> None:
    root, artifact, source_script = _project_with_render_data(tmp_path)
    spec = _line_spec(artifact["artifact_id"])
    panel = spec["panels"][0]
    panel["plot_type"] = "heatmap"
    panel["series"][0].update({
        "x_field": "x",
        "y_field": "y",
        "value_field": "z",
        "error_field": None,
        "filters": [],
    })
    panel["x_axis"] = _axis("X", "a.u.")
    panel["y_axis"] = _axis("Y", "a.u.")
    spec["shared_colourbar"] = True
    spec_path, policy = _persist_spec_and_policy(root, spec)

    figure, _ = render_figure_content(
        root, spec_path, root / policy["record_relative_path"], source_script_path=source_script
    )
    try:
        assert len(figure.axes) == 2  # heatmap axis plus one shared colourbar
        assert len(figure.axes[0].collections) == 1
        assert figure.axes[1].get_ylabel() == "Value"
    finally:
        plt.close(figure)


def test_generated_figure_runner_loads_style_before_render_and_uses_audited_export(tmp_path: Path) -> None:
    root, artifact, _ = _project_with_render_data(tmp_path)
    spec_path, policy = _persist_spec_and_policy(root, _line_spec(artifact["artifact_id"]))
    policy_path = root / policy["record_relative_path"]
    output_stem = root / "figures" / "Figure_1"

    script_path = _write_runner_script(root, spec_path, policy_path, output_stem)
    source = script_path.read_text(encoding="utf-8")
    compile(source, str(script_path), "exec")

    assert source.index('plt.style.use("styles/smaf_publication.mplstyle")') < source.index(
        "render_figure_content("
    )
    assert "from smaf.figures.quality import export_figure" in source
    assert "export_figure(" in source
    assert ".savefig(" not in source
    assert "POLICY_RECORD_PATH" in source


def test_renderer_rejects_source_bytes_changed_after_blueprint_approval(tmp_path: Path) -> None:
    root, artifact, source_script = _project_with_render_data(tmp_path)
    spec_path, policy = _persist_spec_and_policy(root, _line_spec(artifact["artifact_id"]))
    blueprint = BlueprintManager(root).latest()
    artifact_snapshot = next(
        item for item in blueprint["artifact_snapshot"]["artifacts"]
        if item["artifact_id"] == artifact["artifact_id"]
    )
    (root / artifact_snapshot["relative_path"]).write_text("changed,source\n", encoding="utf-8")

    with pytest.raises(FigureRenderError, match="approved Blueprint"):
        render_figure_content(
            root, spec_path, root / policy["record_relative_path"], source_script_path=source_script
        )


def test_renderer_rejects_policy_record_tampering(tmp_path: Path) -> None:
    root, artifact, source_script = _project_with_render_data(tmp_path)
    spec_path, policy = _persist_spec_and_policy(root, _line_spec(artifact["artifact_id"]))
    policy_path = root / policy["record_relative_path"]
    record = json.loads(policy_path.read_text(encoding="utf-8"))
    record["resolved_values"]["font_family"] = "Comic Sans"
    policy_path.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(FigureRenderError, match="integrity hash is invalid"):
        render_figure_content(
            root, spec_path, policy_path, source_script_path=source_script
        )


def test_project_semantic_registry_reuses_and_preserves_unique_entity_colours(tmp_path: Path) -> None:
    root = tmp_path / "semantic-project"
    root.mkdir()
    palette = ["#000000", "#E69F00", "#56B4E9"]
    registry = FigureSemanticRegistry(root, palette)

    first = registry.assign(["entity-b"])
    second = registry.assign(["entity-a", "entity-b"])

    assert second["entity-b"] == first["entity-b"]
    assert second["entity-a"] != second["entity-b"]


def test_project_semantic_registry_fails_closed_when_palette_is_exhausted(tmp_path: Path) -> None:
    root = tmp_path / "semantic-project"
    root.mkdir()
    registry = FigureSemanticRegistry(root, ["#000000", "#E69F00"])

    with pytest.raises(FigureSemanticError, match="palette exhausted"):
        registry.assign(["entity-a", "entity-b", "entity-c"])


def test_project_semantic_registry_rejects_malformed_assignment_record(tmp_path: Path) -> None:
    root = tmp_path / "semantic-project"
    root.mkdir()
    registry = FigureSemanticRegistry(root, ["#000000", "#E69F00"])
    registry.assign(["entity-a"])
    record_path = next((root / "plans/figure_semantics/entities").glob("*.json"))
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record.pop("host")
    record_path.write_text(json.dumps(record), encoding="utf-8")

    with pytest.raises(FigureSemanticError, match="violates its schema"):
        registry.assign(["entity-a"])
