from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_tool_registry_matches_its_json_schema() -> None:
    registry = json.loads((ROOT / "integrations" / "tool_registry.json").read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "schemas" / "tool_registry.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(registry, schema)


def test_tool_ids_are_unique_and_tool_decisions_are_explicit() -> None:
    registry = json.loads((ROOT / "integrations" / "tool_registry.json").read_text(encoding="utf-8"))
    ids = [tool["tool_id"] for tool in registry["tools"]]
    assert len(ids) == len(set(ids))
    assert all(tool["decision"] in {"REUSE", "WRAP", "EXTEND", "BUILD"} for tool in registry["tools"])
    assert all(tool["installation_required"] is False for tool in registry["tools"])


def test_format_registry_routes_only_to_registered_tools_or_explicit_manual_review() -> None:
    tools = json.loads((ROOT / "integrations" / "tool_registry.json").read_text(encoding="utf-8"))
    formats = json.loads((ROOT / "integrations" / "format_registry.json").read_text(encoding="utf-8"))
    known = {tool["tool_id"] for tool in tools["tools"]}
    for item in formats["formats"]:
        for key in ("preferred_tool", "secondary_tool"):
            tool_id = item.get(key)
            if tool_id is not None:
                assert tool_id in known, (item["format_id"], key, tool_id)


def test_workflow_is_request_first_and_incremental() -> None:
    workflow = yaml.safe_load((ROOT / "workflows" / "manuscript_from_results.yaml").read_text(encoding="utf-8"))
    entry_ids = [entry["id"] for entry in workflow["entry"]]
    assert entry_ids[0] == "resume_project_state"
    assert entry_ids[1] == "classify_user_request"
    assert workflow["project_model"]["default_execution_mode"] == "incremental"
    assert workflow["execution_policy"]["model_calls_for_inventory_and_hashing"] is False
    assert workflow["execution_policy"]["auto_invoke_worker_b"] is False
    assert workflow["execution_policy"]["auto_invoke_worker_c"] is False
    assert workflow["execution_policy"]["auto_prepare_submission"] is False


def test_registry_and_format_profiles_are_snapshotted_with_audit_date() -> None:
    tools = json.loads((ROOT / "integrations" / "tool_registry.json").read_text(encoding="utf-8"))
    formats = json.loads((ROOT / "integrations" / "format_registry.json").read_text(encoding="utf-8"))
    assert tools["audit_date"] == formats["audit_date"]
    assert formats["policy"]["raw_inputs_immutable"] is True
    assert formats["policy"]["model_reading_default"] is False


def test_format_registry_matches_its_json_schema() -> None:
    formats = json.loads((ROOT / "integrations" / "format_registry.json").read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "schemas" / "format_registry.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(formats, schema)


def test_format_ids_are_unique_and_extensions_are_explicit() -> None:
    formats = json.loads((ROOT / "integrations" / "format_registry.json").read_text(encoding="utf-8"))
    ids = [item["format_id"] for item in formats["formats"]]
    assert len(ids) == len(set(ids))
    assert all(item["extensions"] for item in formats["formats"])
    assert all(item["validation_requirements"] for item in formats["formats"])
