from __future__ import annotations

from pathlib import Path

import json
import yaml
from jsonschema import Draft202012Validator

from smaf.project.state import TASK_TYPES

ROOT = Path(__file__).resolve().parents[1]


def _load_yaml(relative: str):
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


def _validate_yaml_registry(document: dict, schema_path: str) -> None:
    schema = json.loads((ROOT / schema_path).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(
        Draft202012Validator(schema).iter_errors(document),
        key=lambda error: list(error.path),
    )
    assert not errors, "\n".join(error.message for error in errors)


def test_static_registries_conform_to_their_schemas():
    component_registry = _load_yaml("architecture/component_registry.yaml")
    workflow_registry = _load_yaml("architecture/task_workflow_registry.yaml")
    rule_registry = _load_yaml("policies/rule_authority.yaml")

    _validate_yaml_registry(component_registry, "schemas/component_registry.schema.json")
    _validate_yaml_registry(workflow_registry, "schemas/task_workflow_registry.schema.json")
    _validate_yaml_registry(rule_registry, "schemas/rule_authority.schema.json")


def test_workflow_registry_covers_exactly_the_python_change_request_types():
    registry = _load_yaml("architecture/task_workflow_registry.yaml")
    assert set(registry["change_request_types"]) == TASK_TYPES
    assert set(registry["task_routes"]) == TASK_TYPES
    request_schema = json.loads(
        (ROOT / "schemas/change_request.schema.json").read_text(encoding="utf-8")
    )
    assert set(request_schema["properties"]["task_type"]["enum"]) == TASK_TYPES


def test_every_workflow_and_stage_actor_is_registered():
    components = _load_yaml("architecture/component_registry.yaml")
    registry = _load_yaml("architecture/task_workflow_registry.yaml")
    component_ids = {item["id"] for item in components["components"]}
    workflow_map = {item["id"]: item for item in registry["workflows"]}
    layer_ids = {item["id"] for item in components["layers"]}

    for component in components["components"]:
        assert component["layer"] in layer_ids
    assert len(component_ids) == len(components["components"])

    for task_type, workflow_id in registry["task_routes"].items():
        assert workflow_id in workflow_map, f"{task_type} references unknown workflow {workflow_id}"

    actor_components = {
        "antigravity": "workflow_orchestrator",
        "opencode": "deterministic_local_execution",
        "worker_a": "worker_a_role",
        "worker_b": "worker_b_role",
        "worker_c": "worker_c_role",
        "author": "research_author",
        "runtime_bridge": "runtime_bridge",
        "python": "deterministic_local_execution",
    }
    for workflow in registry["workflows"]:
        for stage in workflow["stages"]:
            assert actor_components[stage["actor"]] in component_ids
            assert stage["gate"].strip()


def test_registered_component_source_paths_exist():
    registry = _load_yaml("architecture/component_registry.yaml")
    for component in registry["components"]:
        for source in component["sources"]:
            if source.endswith("/"):
                assert (ROOT / source).is_dir(), f"missing source directory: {source}"
            elif source == "schemas/":
                assert (ROOT / source).is_dir()
            else:
                assert (ROOT / source).is_file(), (
                    f"component {component['id']} references missing source: {source}"
                )


def test_architecture_registries_are_design_time_authorities_not_agent_generated():
    component_registry = _load_yaml("architecture/component_registry.yaml")
    workflow_registry = _load_yaml("architecture/task_workflow_registry.yaml")
    rule_registry = _load_yaml("policies/rule_authority.yaml")

    assert component_registry["authority"] == "design_time_static"
    assert component_registry["agent_can_reassign_responsibilities"] is False
    assert workflow_registry["authority"] == "design_time_static"
    assert workflow_registry["agent_can_create_or_skip_stages"] is False
    assert rule_registry["authority"] == "design_time_static"
    assert rule_registry["agent_may_relax_hard_rules"] is False


def test_workflow_run_event_and_condition_evidence_schemas_are_valid():
    for path in (
        "schemas/workflow_run.schema.json",
        "schemas/workflow_event.schema.json",
        "schemas/workflow_condition_evidence.schema.json",
    ):
        schema = json.loads((ROOT / path).read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)


def test_one_model_worker_call_is_not_split_into_adjacent_stages():
    registry = _load_yaml("architecture/task_workflow_registry.yaml")
    for workflow in registry["workflows"]:
        for previous, current in zip(workflow["stages"], workflow["stages"][1:]):
            assert not (
                previous["mode"] == current["mode"] == "agent"
                and previous["actor"] == current["actor"]
            ), (
                f"{workflow['id']} splits consecutive work for {current['actor']} "
                "into multiple model handoffs"
            )
