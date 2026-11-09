from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from smaf.figures.policy import (
    FigurePolicyError,
    FigurePolicyResolver,
    load_figure_baseline,
    verify_effective_figure_policy_sources,
)
from smaf.project.blueprint import BlueprintManager
from smaf.project.registry import DataRegistry
from smaf.project.state import ProjectState


ROOT = Path(__file__).resolve().parents[1]


def _project_with_blueprint(tmp_path: Path, *, select_all: bool = True):
    root = tmp_path / "paper"
    root.mkdir()
    artifact_ids = []
    for index in range(2 if not select_all else 1):
        source = root / f"source_{index + 1}.csv"
        source.write_text("potential,current\n0.1,1.2\n0.2,1.5\n", encoding="utf-8")
        artifact_ids.append(
            DataRegistry(root).register(
                [source], source_class="instrument_export"
            )[0]["artifact_id"]
        )

    selected_ids = artifact_ids if select_all else artifact_ids[:1]
    assignments = []
    for artifact_id in artifact_ids:
        selected = artifact_id in selected_ids
        assignments.append({
            "artifact_id": artifact_id,
            "asset_kind": "dataset",
            "proposed_role": "raw_data" if selected else "unassigned",
            "proposed_section": "Results" if selected else "",
            "related_artifact_ids": [],
            "rationale": "Registered policy resolver test fixture.",
            "confidence": "medium" if selected else "unknown",
            "needs_author_confirmation": not selected,
            "notes": "",
        })
    proposal = {
        "working_title": "Policy resolver fixture",
        "research_question": "Can a registered dataset be represented by a constrained figure contract?",
        "research_gap": "Test fixture only.",
        "proposed_thesis": "The fixture checks deterministic policy resolution only.",
        "narrative_arc": [{
            "step": "Bind a figure to source data.",
            "argument": "The figure refers only to author-selected registered source data.",
            "supporting_artifact_ids": selected_ids,
            "limitations": ["This is not a scientific conclusion."],
        }],
        "registered_artifact_ids": artifact_ids,
        "author_selected_artifact_ids": selected_ids,
        "potential_contributions": [],
        "artifact_assignments": assignments,
        "methods_map": [],
        "figure_plan": [],
        "paper_outline": [{
            "section": "Results",
            "purpose": "Exercise the structured figure policy resolver.",
            "supporting_artifact_ids": selected_ids,
            "planned_figure_ids": ["FIG-policy-test"],
        }],
        "unassigned_artifact_ids": [
            artifact_id for artifact_id in artifact_ids if artifact_id not in selected_ids
        ],
        "open_questions": [],
        "limitations": ["Test fixture only."],
    }
    proposal_path = root / "blueprint.json"
    proposal_path.write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding="utf-8")
    manager = BlueprintManager(root)
    record = manager.propose(proposal_path)
    approved = manager.approve(
        record["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="Approve the registered source snapshot for the test fixture.",
    )
    request = ProjectState(root).create_change_request(
        user_request="Resolve a structured FigureSpec for the approved test source.",
        task_type="update_figure_table",
        scope={"artifact_ids": selected_ids},
    )
    return root, selected_ids, artifact_ids, approved, request


def _figure_spec(source_artifact_id: str) -> dict:
    return {
        "schema_version": "1.0",
        "figure_id": "FIG-policy-test",
        "purpose": "Compare the supplied current response over potential.",
        "key_message": "The current response changes across the selected potential range.",
        "width_profile": "single_column",
        "layout_template": "single",
        "panels": [{
            "panel_id": "a",
            "role": "main_result",
            "message": "Show the measured current response.",
            "plot_type": "line",
            "source_artifact_ids": [source_artifact_id],
            "claim_ids": ["CLM-policy-test"],
            "x_axis": {
                "label": "Potential",
                "unit": "V",
                "scale": "linear",
                "minimum": None,
                "maximum": None,
            },
            "y_axis": {
                "label": "Current",
                "unit": "mA",
                "scale": "linear",
                "minimum": None,
                "maximum": None,
            },
            "series": [{
                "series_id": "sample_a",
                "label": "Sample A",
                "entity_id": "sample_a",
                "source_artifact_id": source_artifact_id,
                "x_field": "potential",
                "y_field": "current",
                "error_field": None,
                "value_field": None,
                "filters": [],
                "claim_ids": ["CLM-policy-test"],
                "limitations": [],
            }],
            "limitations": [],
        }],
        "shared_legend": "none",
        "shared_colourbar": False,
        "source_artifact_ids": [source_artifact_id],
        "claim_ids": ["CLM-policy-test"],
        "rationale": "Test fixture.",
        "open_questions": [],
    }


def _verified_override(project_root: Path, **rules) -> dict:
    import hashlib

    handoff_id = "HND-FIGURE-POLICY-001"
    source_url = "https://journal.example.org/author-guide"
    retrieved_at = "2026-11-08T10:00:00Z"
    checks = []
    for index, (rule_name, rule_value) in enumerate(rules.items(), start=1):
        checks.append({
            "check_id": f"FIG-POLICY-{index:02d}",
            "item": f"Verified figure rule {rule_name}",
            "requirement_class": "mandatory",
            "status": "pass",
            "severity": "info",
            "official_source_url": source_url,
            "official_source_location": "Figures and artwork",
            "finding": "The exact figure rule was verified against the official journal guide.",
            "required_action": "",
            "verified_figure_rules": {rule_name: rule_value},
        })
    report = {
        "report_id": "CR-COMPLIANCE-FIGURE-001",
        "journal": "Journal of Testable Figures",
        "article_type": "Original Research",
        "submission_stage": "initial",
        "sources": [{
            "url": source_url,
            "retrieved_at": retrieved_at,
            "scope": "journal_specific",
            "version_or_effective_date": "2026",
            "sha256": "a" * 64,
            "notes": "Official journal guide inspected by Worker C.",
        }],
        "checks": checks,
        "overall_status": "ready_for_submission",
        "unresolved_author_inputs": [],
    }
    report_path = project_root / "reports" / "worker_c_compliance.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_bytes = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    report_path.write_bytes(report_bytes)
    report_sha256 = hashlib.sha256(report_bytes).hexdigest()
    report_relative = report_path.relative_to(project_root).as_posix()
    output = {
        "kind": "compliance_report",
        "relative_path": report_relative,
        "file_name": report_path.name,
        "size_bytes": report_path.stat().st_size,
        "sha256": report_sha256,
    }
    request = {
        "protocol_version": "1.2",
        "handoff_id": handoff_id,
        "request_id": "CR-FIGURE-POLICY-COMPLIANCE",
        "target": "worker_c",
        "execution_lane": "model_worker",
    }
    result = {
        "protocol_version": "1.2",
        "handoff_id": handoff_id,
        "request_id": request["request_id"],
        "worker": "worker_c",
        "execution_lane": "model_worker",
        "status": "completed",
        "output_files": [output],
    }
    request_dir = project_root / "tasks" / "handoffs" / "requests"
    result_dir = project_root / "tasks" / "handoffs" / "results"
    request_dir.mkdir(parents=True, exist_ok=True)
    result_dir.mkdir(parents=True, exist_ok=True)
    (request_dir / f"{handoff_id}.json").write_text(
        json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (result_dir / f"{handoff_id}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "verification_status": "VERIFIED",
        "compliance_handoff_id": handoff_id,
        "compliance_report_path": report_relative,
        "compliance_report_sha256": report_sha256,
        "source_url": source_url,
        "retrieved_at": retrieved_at,
        "journal": "Journal of Testable Figures",
        "article_type": "Original Research",
        "submission_stage": "initial",
        "rules": rules,
    }


def test_canonical_figure_baseline_is_schema_valid_and_plot_enum_matches() -> None:
    baseline = load_figure_baseline()
    schema = json.loads((ROOT / "schemas/figure_visual_baseline.schema.json").read_text())
    figure_schema = json.loads((ROOT / "schemas/figure_spec.schema.json").read_text())

    jsonschema.validate(baseline, schema)

    panel_plot_types = figure_schema["$defs"]["panel_spec"]["properties"]["plot_type"]["enum"]
    assert sorted(panel_plot_types) == sorted(baseline["supported_plot_types"])
    assert set(baseline["width_profiles_mm"]) == {"one_third", "single_column", "double_column"}


def test_publication_mplstyle_matches_canonical_baseline() -> None:
    from matplotlib import rc_params_from_file

    baseline = load_figure_baseline()
    params = rc_params_from_file(
        ROOT / "styles/smaf_publication.mplstyle",
        use_default_template=False,
    )
    assert params["font.family"] == [baseline["typography"]["font_family"]]
    assert params["font.size"] == baseline["typography"]["text_pt"]
    assert params["axes.labelsize"] == baseline["typography"]["text_pt"]
    assert params["xtick.labelsize"] == baseline["typography"]["text_pt"]
    assert params["ytick.labelsize"] == baseline["typography"]["text_pt"]
    assert params["savefig.dpi"] == baseline["raster"]["default_dpi"]
    assert len(params["axes.prop_cycle"].by_key()["color"]) == len(baseline["palette"]["colours"])


def test_policy_resolver_persists_a_repeatable_immutable_snapshot(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    spec = _figure_spec(selected[0])
    resolver = FigurePolicyResolver(root)

    first = resolver.resolve(spec)
    second = resolver.resolve(spec)

    assert first["policy_id"] == second["policy_id"]
    assert first["record_relative_path"] == second["record_relative_path"]
    assert first["resolved_values"]["width_mm"] == 89.0
    assert first["resolved_values"]["font_family"] == "Arial"
    assert first["canonical_input_hashes"]["figure_spec_sha256"] == second["canonical_input_hashes"]["figure_spec_sha256"]
    record_path = root / first["record_relative_path"]
    stored = json.loads(record_path.read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "schemas/effective_figure_policy.schema.json").read_text())
    jsonschema.validate(stored, schema)


def test_policy_resolver_applies_verified_journal_constraints_and_records_source(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    override = _verified_override(root,
        minimum_raster_dpi=1200,
        allowed_output_formats=["pdf", "tif"],
        width_range_mm={"minimum": 88, "maximum": 90},
    )

    result = FigurePolicyResolver(root).resolve(
        _figure_spec(selected[0]),
        journal_override_input=override,
        persist=False,
    )

    assert result["resolved_values"]["raster_dpi"] == 1200
    assert result["resolved_values"]["output_formats"] == ["pdf", "tif"]
    assert result["resolution_outcomes"] == ["OVERRIDDEN_DEFAULT"]
    assert result["source_verification_state"] == "VERIFIED"
    assert result["source_register"][-1]["authority"] == "verified_external_source"


def test_policy_resolver_does_not_claim_override_when_verified_rules_match_defaults(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    override = _verified_override(root,
        minimum_raster_dpi=600,
        font_family="Arial",
        text_pt=7.0,
    )

    result = FigurePolicyResolver(root).resolve(
        _figure_spec(selected[0]),
        journal_override_input=override,
        persist=False,
    )

    assert result["resolution_outcomes"] == ["RESOLVED"]


def test_policy_resolver_blocks_unverified_or_unsatisfiable_journal_rules(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    resolver = FigurePolicyResolver(root)
    unverified = _verified_override(root, minimum_raster_dpi=1200)
    unverified["verification_status"] = "PENDING"

    with pytest.raises(FigurePolicyError, match="journal figure override violates"):
        resolver.resolve(_figure_spec(selected[0]), journal_override_input=unverified)

    incompatible = _verified_override(root,
        allowed_continuous_colormaps=["jet"]
    )
    with pytest.raises(FigurePolicyError, match="UNSATISFIABLE_CONSTRAINTS"):
        resolver.resolve(_figure_spec(selected[0]), journal_override_input=incompatible)


def test_journal_height_and_dpi_only_tighten_framework_constraints(tmp_path: Path) -> None:
    root, selected, _, _ = _project_with_blueprint(tmp_path)
    resolver = FigurePolicyResolver(root)

    strict = _verified_override(
        root,
        max_height_mm=180.0,
        minimum_raster_dpi=1200,
    )
    result = resolver.resolve(
        _figure_spec(selected[0]),
        journal_override_input=strict,
        persist=False,
    )
    assert result["resolved_values"]["height_limit_mm"] == 180.0
    assert result["resolved_values"]["raster_dpi"] == 1200

    relaxed = _verified_override(
        root,
        max_height_mm=300.0,
        minimum_raster_dpi=300,
    )
    result = resolver.resolve(
        _figure_spec(selected[0]),
        journal_override_input=relaxed,
        persist=False,
    )
    assert result["resolved_values"]["height_limit_mm"] == 230.0
    assert result["resolved_values"]["raster_dpi"] == 600
    assert result["resolution_outcomes"] == ["RESOLVED"]


def test_journal_output_formats_must_cover_the_complete_exporter_contract(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    override = _verified_override(root, allowed_output_formats=["pdf", "tif"])

    with pytest.raises(FigurePolicyError, match="current publication exporter requires"):
        FigurePolicyResolver(root).resolve(
            _figure_spec(selected[0]),
            journal_override_input=override,
            persist=False,
        )


def test_journal_override_cannot_weaken_font_or_typography_baseline(tmp_path: Path) -> None:
    root, selected, _, _ = _project_with_blueprint(tmp_path)
    resolver = FigurePolicyResolver(root)

    for override in (
        _verified_override(root, font_family="Helvetica"),
        _verified_override(root, text_pt=6.0),
        _verified_override(root, panel_label_pt=9.0),
    ):
        with pytest.raises(FigurePolicyError, match="UNSATISFIABLE_CONSTRAINTS"):
            resolver.resolve(
                _figure_spec(selected[0]),
                journal_override_input=override,
                persist=False,
            )


def test_effective_policy_revalidates_worker_c_handoff_and_report_bytes(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    override = _verified_override(root, minimum_raster_dpi=1200)
    policy = FigurePolicyResolver(root).resolve(
        _figure_spec(selected[0]),
        journal_override_input=override,
        persist=True,
    )
    policy_path = root / policy["record_relative_path"]
    persisted = json.loads(policy_path.read_text(encoding="utf-8"))

    verify_effective_figure_policy_sources(root, persisted)

    result_path = root / "tasks/handoffs/results" / f"{override['compliance_handoff_id']}.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["summary"] = "Changed after the policy was resolved."
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    with pytest.raises(FigurePolicyError, match="handoff bytes changed"):
        verify_effective_figure_policy_sources(root, persisted)


def test_effective_policy_rejects_modified_worker_c_report_after_resolution(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    override = _verified_override(root, minimum_raster_dpi=1200)
    policy = FigurePolicyResolver(root).resolve(
        _figure_spec(selected[0]),
        journal_override_input=override,
        persist=True,
    )
    persisted = json.loads((root / policy["record_relative_path"]).read_text(encoding="utf-8"))
    report_path = root / override["compliance_report_path"]
    report_path.write_text(report_path.read_text(encoding="utf-8") + " ", encoding="utf-8")

    with pytest.raises(FigurePolicyError, match="bytes do not match"):
        verify_effective_figure_policy_sources(root, persisted)


def test_policy_resolver_rejects_forged_verified_override_without_worker_c_handoff(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    override = {
        "verification_status": "VERIFIED",
        "compliance_handoff_id": "HND-NOT-RECORDED",
        "compliance_report_path": "reports/fabricated.json",
        "compliance_report_sha256": "a" * 64,
        "source_url": "https://journal.example.org/author-guide",
        "retrieved_at": "2026-11-08T10:00:00Z",
        "journal": "Journal of Testable Figures",
        "article_type": "Original Research",
        "submission_stage": "initial",
        "rules": {"minimum_raster_dpi": 1200},
    }

    with pytest.raises(FigurePolicyError, match="Worker C handoff request is missing"):
        FigurePolicyResolver(root).resolve(
            _figure_spec(selected[0]),
            journal_override_input=override,
            persist=False,
        )


def test_policy_resolver_rejects_worker_c_report_modified_after_handoff(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    override = _verified_override(root, minimum_raster_dpi=1200)
    report_path = root / override["compliance_report_path"]
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["checks"][0]["verified_figure_rules"]["minimum_raster_dpi"] = 72
    report_path.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(FigurePolicyError, match="bytes do not match"):
        FigurePolicyResolver(root).resolve(
            _figure_spec(selected[0]),
            journal_override_input=override,
            persist=False,
        )


def test_policy_resolver_requires_each_override_value_to_have_a_passing_worker_c_check(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    override = _verified_override(root, minimum_raster_dpi=1200)
    report_path = root / override["compliance_report_path"]
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["checks"][0]["status"] = "unknown"
    report_bytes = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    report_path.write_bytes(report_bytes)
    override["compliance_report_sha256"] = __import__("hashlib").sha256(report_bytes).hexdigest()
    result_path = root / "tasks/handoffs/results" / f"{override['compliance_handoff_id']}.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    result["output_files"][0]["sha256"] = override["compliance_report_sha256"]
    result["output_files"][0]["size_bytes"] = len(report_bytes)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    with pytest.raises(FigurePolicyError, match="no passing official-source check"):
        FigurePolicyResolver(root).resolve(
            _figure_spec(selected[0]),
            journal_override_input=override,
            persist=False,
        )


def test_policy_resolver_requires_author_approved_blueprint(tmp_path: Path) -> None:
    root, selected, _, approved, _ = _project_with_blueprint(tmp_path)
    blueprint_root = root / "plans/blueprints/records" / f"{approved['blueprint_id']}.json"
    blueprint_root.unlink()
    manager_events = root / "plans/blueprints/events"
    for event in manager_events.glob("*.json"):
        event.unlink()

    with pytest.raises(FigurePolicyError, match="author-approved Blueprint"):
        FigurePolicyResolver(root).resolve(_figure_spec(selected[0]), persist=False)


def test_policy_resolver_rejects_unselected_registered_sources(tmp_path: Path) -> None:
    root, selected, all_ids, _, _ = _project_with_blueprint(tmp_path, select_all=False)
    unselected_id = next(item for item in all_ids if item not in selected)

    with pytest.raises(FigurePolicyError, match="not selected by the author"):
        FigurePolicyResolver(root).resolve(_figure_spec(unselected_id), persist=False)


def test_policy_resolver_rejects_unsupported_scale_bar_claims(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    spec = _figure_spec(selected[0])
    panel = {
        "panel_id": "a",
        "role": "mechanistic_evidence",
        "message": "Registered microscope image.",
        "plot_type": "image",
        "source_artifact_ids": [selected[0]],
        "claim_ids": ["CLM-policy-test"],
        "image": {
            "source_artifact_id": selected[0],
            "description": "Test image fixture",
            "scale_bar_source": "unverified scale bar source",
            "calibration_status": "verified",
        },
        "limitations": [],
    }
    spec["panels"] = [panel]

    with pytest.raises(FigurePolicyError, match="does not generate or verify scale-bar overlays"):
        FigurePolicyResolver(root).resolve(spec, persist=False)


def test_policy_resolver_rejects_agent_authored_style_or_geometry_fields(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    spec = _figure_spec(selected[0])
    spec["panels"][0]["font_size_pt"] = 42
    spec["panels"][0]["x_position_mm"] = 123

    with pytest.raises(FigurePolicyError, match="figure_spec.schema.json"):
        FigurePolicyResolver(root).resolve(spec, persist=False)


def test_policy_resolver_rejects_layout_overflow_and_invalid_log_axes(tmp_path: Path) -> None:
    root, selected, _, _, _ = _project_with_blueprint(tmp_path)
    spec = _figure_spec(selected[0])
    spec["layout_template"] = "single"
    spec["panels"].append({
        **spec["panels"][0],
        "panel_id": "b",
    })

    with pytest.raises(FigurePolicyError, match="supports at most"):
        FigurePolicyResolver(root).resolve(spec, persist=False)

    invalid = _figure_spec(selected[0])
    invalid["panels"][0]["x_axis"]["scale"] = "log10"
    invalid["panels"][0]["x_axis"]["minimum"] = -1
    invalid["panels"][0]["x_axis"]["maximum"] = 1
    with pytest.raises(FigurePolicyError, match="log10 limits must be positive"):
        FigurePolicyResolver(root).resolve(invalid, persist=False)
