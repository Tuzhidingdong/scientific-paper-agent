from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_json(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def test_new_project_can_start_without_any_research_materials() -> None:
    manifest = yaml.safe_load((ROOT / "templates" / "project.yaml").read_text(encoding="utf-8"))
    schema = load_json("schemas/project_manifest.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(manifest, schema)
    assert manifest["research_materials"] == []
    assert manifest["project_status"] == "active"
    assert manifest["submission_requires_explicit_author_approval"] is True
    assert manifest["scope"]["read_and_interpret_author_supplied_results"] is True
    assert manifest["scope"]["autonomous_new_data_analysis"] is False
    assert manifest["scope"]["generate_or_modify_figures"] is False
    assert manifest["literature_registry"]["cache_policy"] == "metadata_and_links_only"


def test_change_request_template_is_valid_and_incremental_by_default() -> None:
    request = yaml.safe_load((ROOT / "templates" / "change_request.example.yaml").read_text(encoding="utf-8"))
    schema = load_json("schemas/change_request.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(request, schema)
    assert request["execution_policy"]["mode"] == "incremental"
    assert request["execution_policy"]["rewrite_unrequested_sections"] is False
    assert request["execution_policy"]["prepare_submission"] is False


def test_author_processed_file_can_still_be_original_as_received() -> None:
    artifact = load_json("templates/data_artifact.example.json")
    schema = load_json("schemas/data_artifact.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(artifact, schema)
    assert artifact["source_class"] == "author_processed"
    assert artifact["custody_class"] == "original_as_received"


def test_data_decisions_do_not_allow_agent_to_exclude_manuscript_data() -> None:
    schema = load_json("schemas/data_decision.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    invalid = {
        "decision_id": "DEC-001",
        "artifact_id": "ART-001",
        "decision_type": "manuscript_use",
        "previous_value": "candidate",
        "new_value": "not_used",
        "recorded_at": "2026-11-07T10:00:00+08:00",
        "reason": "Agent decided it looked unimportant.",
        "decided_by": "agent_observation"
    }
    try:
        jsonschema.validate(invalid, schema)
    except jsonschema.ValidationError:
        pass
    else:
        raise AssertionError("An agent observation must not decide manuscript exclusion")


def test_deterministic_tool_can_record_exact_hash_duplicate_only() -> None:
    schema = load_json("schemas/data_decision.schema.json")
    jsonschema.validate({
        "decision_id": "DEC-002",
        "artifact_id": "ART-002",
        "decision_type": "exact_duplicate",
        "previous_value": "not_checked",
        "new_value": "exact_duplicate",
        "recorded_at": "2026-11-07T10:00:00+08:00",
        "reason": "SHA-256 equals canonical artifact ART-001.",
        "decided_by": "deterministic_tool",
        "supporting_artifact_ids": ["ART-001"]
    }, schema)


def test_academic_baseline_checklist_matches_schema_and_has_unique_rule_ids() -> None:
    checklist = yaml.safe_load((ROOT / "templates" / "academic_baseline_checklist.yaml").read_text(encoding="utf-8"))
    schema = load_json("schemas/academic_baseline.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(checklist, schema)
    ids = [rule["rule_id"] for rule in checklist["rules"]]
    assert len(ids) == len(set(ids))
    assert any(rule["rule_id"] == "BASE-REF-001" for rule in checklist["rules"])
    assert any(rule["rule_id"] == "BASE-REF-002" for rule in checklist["rules"])


def test_iterative_workflow_is_request_scoped_and_does_not_auto_review_or_submit() -> None:
    workflow = yaml.safe_load((ROOT / "workflows" / "manuscript_from_results.yaml").read_text(encoding="utf-8"))
    assert workflow["project_model"]["lifecycle"] == "long_lived_until_author_closes"
    assert workflow["project_model"]["default_execution_mode"] == "incremental"
    assert workflow["execution_policy"]["worker_b_invocation"] == "author_requested_or_high_risk_tasks_only"
    assert workflow["execution_policy"]["auto_invoke_worker_b"] is False
    assert workflow["execution_policy"]["auto_invoke_worker_c"] is False
    assert workflow["execution_policy"]["auto_prepare_submission"] is False
    assert workflow["invariants"]["author_supplied_files_are_immutable"] is True
    assert workflow["invariants"]["all_figures_are_author_supplied_and_image_content_is_unchanged"] is True
    assert workflow["invariants"]["exclusion_requires_author_or_approved_rule"] is True


def test_management_skill_is_connected_to_analysis_and_data_ingestion_skills() -> None:
    management = (ROOT / ".agents" / "skills" / "manuscript-project-management" / "SKILL.md").read_text(encoding="utf-8")
    analysis = (ROOT / ".agents" / "skills" / "scientific-analysis-writing" / "SKILL.md").read_text(encoding="utf-8")
    writing = (ROOT / ".agents" / "skills" / "manuscript-writing" / "SKILL.md").read_text(encoding="utf-8")
    ingestion = (ROOT / ".agents" / "skills" / "scientific-data-ingestion" / "SKILL.md").read_text(encoding="utf-8")
    assert "Create a Change Request record" in management
    assert "manuscript-writing" in analysis
    assert "DRAFT" in writing and "REVISE" in writing and "LITERATURE_RESEARCH" in writing
    assert "All manuscript figures are supplied by the author" in writing
    assert "original_as_received" in ingestion


def test_worker_c_ai_disclosure_boundary_remains_explicit() -> None:
    worker_c = (ROOT / "agents" / "worker-c-journal-compliance-editor.md").read_text(encoding="utf-8")
    assert "Do not ask the user which AI tools or features were used." in worker_c
    assert "Do not infer or classify whether a task" in worker_c
    assert "human author alone decides" in worker_c


def test_literature_and_claim_reference_schemas_validate_auditable_records() -> None:
    literature_schema = load_json("schemas/literature_reference.schema.json")
    claim_link_schema = load_json("schemas/claim_reference_link.schema.json")
    for schema in (literature_schema, claim_link_schema):
        jsonschema.Draft202012Validator.check_schema(schema)

    reference = {
        "reference_id": "LREF-20261109T120000000000Z-a1b2c3d4",
        "recorded_at": "2026-11-09T12:00:00+00:00",
        "supplied_reference": {"doi": "10.1000/example"},
        "matched_metadata": {"doi": "10.1000/example"},
        "verification_status": "METADATA_VERIFIED",
        "metadata_sources": [{
            "provider": "Crossref",
            "record_id_or_url": "https://doi.org/10.1000/example",
            "retrieved_at": "2026-11-09T12:00:00+00:00"
        }],
        "source_access_level": "metadata_only",
        "publication_status": "unknown",
        "source_locator": {},
        "limitations": ["Metadata does not verify claim support."],
        "discrepancies": [],
        "claim_support_checks": []
    }
    jsonschema.validate(reference, literature_schema)
    link = {
        "link_id": "CREF-20261109T120000000000Z-a1b2c3d4",
        "claim_id": "CLM-001",
        "reference_id": reference["reference_id"],
        "support_type": "direct",
        "verification_status": "CLAIM_VERIFIED",
        "source_locator": {"section": "Results"},
        "assessment": "Inspected source passage directly supports the bounded statement.",
        "reviewed_by": "worker_a",
        "reviewed_at": "2026-11-09T12:00:00+00:00",
        "change_request_id": "CR-20261109T120000000000Z-a1b2c3d4"
    }
    jsonschema.validate(link, claim_link_schema)


def test_format_profile_and_figure_manifest_schemas_and_examples_are_valid() -> None:
    for schema_path, example_path in (
        ("schemas/manuscript_format_profile.schema.json", "templates/general_manuscript_format_profile.json"),
        ("schemas/figure_manifest.schema.json", "templates/figure_manifest.example.json"),
    ):
        schema = load_json(schema_path)
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.validate(load_json(example_path), schema)


def test_canonical_writing_skill_defines_scoped_work_and_claim_source_boundary() -> None:
    skill = (ROOT / ".agents" / "skills" / "manuscript-writing" / "SKILL.md").read_text(encoding="utf-8")
    assert "A bounded task such as drafting the discussion for Figure 3" in skill
    assert "Tavily Search" in skill and "Crossref" in skill and "OpenAlex" in skill
    assert "Worker B" in skill and "do not use model majority vote as truth" in skill.lower()
    assert "must never generate, plot" in skill.lower()
    assert "panel-compose" in skill.lower()


def test_figure_manifest_schema_and_template_are_valid() -> None:
    schema = load_json("schemas/figure_manifest.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(load_json("templates/figure_manifest.example.json"), schema)
