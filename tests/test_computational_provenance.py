from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from smaf.project.computational_provenance import (
    ComputationalProvenanceError,
    ComputationalRunRegistry,
)
from smaf.project.dependencies import DependencyGraph
from smaf.project.registry import DataRegistry
from smaf.project.state import ProjectState
from smaf.runtime.gates import GateEvaluationError, GateEvaluatorRegistry

ROOT = Path(__file__).resolve().parents[1]


def _registered_run(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    request = ProjectState(project).create_change_request(
        user_request="Register a completed computational test run.",
        task_type="data_analysis",
    )
    source = tmp_path / "instrument_export.csv"
    source.write_text("time_s,current_A\n0,0.1\n1,0.2\n", encoding="utf-8")
    input_artifact = DataRegistry(project).register(
        [source], source_class="instrument_export"
    )[0]

    script = project / "scripts" / "analyse.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        "from pathlib import Path\n"
        "def analyse():\n"
        "    return Path('analysis/result.csv')\n",
        encoding="utf-8",
    )
    output = project / "analysis" / "result.csv"
    output.parent.mkdir(parents=True)
    output.write_text("time_s,normalised_current\n0,0.5\n1,1.0\n", encoding="utf-8")

    manifest = {
        "change_request_id": request["request_id"],
        "script_relative_path": "scripts/analyse.py",
        "command_argv": ["python", "scripts/analyse.py", "--method", "normalise"],
        "input_artifact_ids": [input_artifact["artifact_id"]],
        "parameters": {"normalisation": "maximum", "temperature_K": 298.15},
        "software_versions": {"python": "3.11.9", "numpy": "2.1.3"},
        "output_paths": ["analysis/result.csv"],
        "notes": "Test fixture for an already-completed computation.",
    }
    registered = ComputationalRunRegistry(project).register(manifest)
    run_record = json.loads((project / registered["relative_path"]).read_text(encoding="utf-8"))
    return project, manifest, registered, run_record


def _machine_context(project: Path, registered: dict) -> dict:
    return {
        "verified_outputs": [{
            "relative_path": registered["relative_path"],
            "size_bytes": registered["size_bytes"],
            "sha256": registered["sha256"],
        }]
    }


def test_computational_run_registration_creates_hashed_derived_artifacts_and_edges(tmp_path: Path) -> None:
    project, _, registered, run_record = _registered_run(tmp_path)

    run_schema = json.loads((ROOT / "schemas/computational_run.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(run_record, run_schema)
    manifest_schema = json.loads(
        (ROOT / "schemas/computational_run_manifest.schema.json").read_text(encoding="utf-8")
    )
    jsonschema.validate({
        "change_request_id": run_record["change_request_id"],
        "script_relative_path": "scripts/analyse.py",
        "command_argv": ["python", "scripts/analyse.py", "--method", "normalise"],
        "input_artifact_ids": [run_record["input_artifacts"][0]["artifact_id"]],
        "parameters": {"normalisation": "maximum", "temperature_K": 298.15},
        "software_versions": {"python": "3.11.9", "numpy": "2.1.3"},
        "output_paths": ["analysis/result.csv"],
    }, manifest_schema)
    assert run_record["status"] == "completed"
    assert run_record["schema_version"] == "1.1"
    assert run_record["change_request_id"].startswith("CR-")
    assert run_record["command_argv"] == ["python", "scripts/analyse.py", "--method", "normalise"]
    assert run_record["software_versions"]["numpy"] == "2.1.3"

    output = run_record["outputs"][0]
    derived_path = project / output["relative_path"]
    assert derived_path.is_file()
    assert derived_path.read_text(encoding="utf-8") == (project / output["source_relative_path"]).read_text(encoding="utf-8")
    artifact = json.loads(
        (project / "data/registry/artifacts" / f"{output['artifact_id']}.json").read_text(encoding="utf-8")
    )
    artifact_schema = json.loads((ROOT / "schemas/data_artifact.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(artifact, artifact_schema)
    assert artifact["custody_class"] == "smaf_generated"
    assert artifact["derived_from_artifact_ids"] == [run_record["input_artifacts"][0]["artifact_id"]]

    graph = DependencyGraph(project)
    node_types = {item["node_id"]: item["node_type"] for item in graph.list_nodes()}
    edge_types = {
        (item["upstream_id"], item["downstream_id"], item["edge_type"])
        for item in graph.list_edges()
    }
    input_id = run_record["input_artifacts"][0]["artifact_id"]
    output_id = output["artifact_id"]
    assert node_types[registered["run_id"]] == "analysis"
    assert node_types[output_id] == "derived_artifact"
    assert (input_id, registered["run_id"], "derived_from") in edge_types
    assert (registered["run_id"], output_id, "derived_from") in edge_types
    run_request_id = run_record["change_request_id"]
    graph_events = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in (project / "state/dependencies/events").glob("EVT-*.json")
    ]
    for node_id in (registered["run_id"], output_id):
        registration = next(
            item for item in graph_events
            if item.get("event_type") == "dependency_node_registered"
            and item.get("node_id") == node_id
        )
        assert registration["change_request_id"] == run_request_id
    edge_records = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in (project / "state/dependencies/edges").glob("EDGE-*.json")
    ]
    assert any(
        item["upstream_id"] == input_id
        and item["downstream_id"] == registered["run_id"]
        and item.get("change_request_id") == run_request_id
        for item in edge_records
    )
    assert all(item.get("change_request_id") == run_request_id for item in edge_records)


def test_computational_provenance_machine_gate_rehashes_run_script_inputs_and_outputs(tmp_path: Path) -> None:
    project, _, registered, _ = _registered_run(tmp_path)
    evaluator = GateEvaluatorRegistry(project)
    stage = {"gate": "script_parameters_software_version_and_output_hashes_are_recorded"}

    result = evaluator.evaluate_machine(stage, {}, context=_machine_context(project, registered))

    assert result["outcome"] == "PASS"
    assert result["machine_checks"]["run_count"] == 1
    assert result["machine_checks"]["script_hashes_verified"] is True
    assert result["machine_checks"]["dependency_edges_verified"] is True
    assert result["machine_checks"]["input_manifest_completeness_assessed"] is False
    assert result["machine_checks"]["execution_authenticity_assessed"] is False
    assert result["scientific_validity_assessed"] is False


def test_computational_gate_fails_when_original_generated_output_changes(tmp_path: Path) -> None:
    project, _, registered, run_record = _registered_run(tmp_path)
    output = project / run_record["outputs"][0]["source_relative_path"]
    output.write_text("tampered\n", encoding="utf-8")

    evaluator = GateEvaluatorRegistry(project)
    with pytest.raises(GateEvaluationError, match="computational output provenance/hash mismatch"):
        evaluator.evaluate_machine(
            {"gate": "script_parameters_software_version_and_output_hashes_are_recorded"},
            {},
            context=_machine_context(project, registered),
        )


def test_computational_gate_fails_when_script_is_modified(tmp_path: Path) -> None:
    project, _, registered, _ = _registered_run(tmp_path)
    (project / "scripts/analyse.py").write_text("print('changed script')\\n", encoding="utf-8")

    evaluator = GateEvaluatorRegistry(project)
    with pytest.raises(GateEvaluationError, match="computational script hash mismatch"):
        evaluator.evaluate_machine(
            {"gate": "script_parameters_software_version_and_output_hashes_are_recorded"},
            {},
            context=_machine_context(project, registered),
        )


def test_computational_gate_fails_when_immutable_derived_copy_is_modified(tmp_path: Path) -> None:
    project, _, registered, run_record = _registered_run(tmp_path)
    derived = project / run_record["outputs"][0]["relative_path"]
    derived.write_text("tampered immutable copy\\n", encoding="utf-8")

    evaluator = GateEvaluatorRegistry(project)
    with pytest.raises(GateEvaluationError, match="computational output provenance/hash mismatch"):
        evaluator.evaluate_machine(
            {"gate": "script_parameters_software_version_and_output_hashes_are_recorded"},
            {},
            context=_machine_context(project, registered),
        )


def test_computational_gate_fails_when_dependency_edge_is_retired(tmp_path: Path) -> None:
    project, _, registered, run_record = _registered_run(tmp_path)
    graph = DependencyGraph(project)
    input_id = run_record["input_artifacts"][0]["artifact_id"]
    edge = next(
        item for item in graph.list_edges()
        if item["upstream_id"] == input_id and item["downstream_id"] == registered["run_id"]
    )
    graph.retire_edge(edge["edge_id"], reason="Fixture removes the required lineage edge.")

    evaluator = GateEvaluatorRegistry(project)
    with pytest.raises(GateEvaluationError, match="missing input-to-run edge"):
        evaluator.evaluate_machine(
            {"gate": "script_parameters_software_version_and_output_hashes_are_recorded"},
            {},
            context=_machine_context(project, registered),
        )


def test_data_registry_integrity_accepts_and_checks_generated_artifacts(tmp_path: Path) -> None:
    project, _, _, _ = _registered_run(tmp_path)
    evaluator = GateEvaluatorRegistry(project)

    result = evaluator.evaluate_machine(
        {"gate": "source_and_registered_copy_hashes_match"},
        {},
    )

    assert result["outcome"] == "PASS"
    assert result["machine_checks"]["artifact_count"] == 2
    assert result["machine_checks"]["registered_copies_verified"] == 2



def _register_downstream_run(project: Path, parent_artifact_id: str, change_request_id: str) -> dict:
    script = project / "scripts" / "normalise_again.py"
    script.write_text(
        "from pathlib import Path\\n"
        "def normalise_again():\\n"
        "    return Path('analysis/result_level2.csv')\\n",
        encoding="utf-8",
    )
    output = project / "analysis" / "result_level2.csv"
    output.write_text("time_s,scaled_current\\n0,0.25\\n1,0.5\\n", encoding="utf-8")
    return ComputationalRunRegistry(project).register({
        "change_request_id": change_request_id,
        "script_relative_path": "scripts/normalise_again.py",
        "command_argv": ["python", "scripts/normalise_again.py", "--scale", "0.5"],
        "input_artifact_ids": [parent_artifact_id],
        "parameters": {"scale": 0.5},
        "software_versions": {"python": "3.11.9"},
        "output_paths": ["analysis/result_level2.csv"],
        "notes": "Second computational layer for lineage verification.",
    })


def test_data_registry_integrity_verifies_all_hops_of_computational_lineage(tmp_path: Path) -> None:
    project, _, _, first_run = _registered_run(tmp_path)
    second = _register_downstream_run(
        project, first_run["outputs"][0]["artifact_id"], first_run["change_request_id"]
    )

    result = GateEvaluatorRegistry(project).evaluate_machine(
        {"gate": "source_and_registered_copy_hashes_match"}, {}
    )

    assert result["outcome"] == "PASS"
    lineage = result["machine_checks"]["computational_run_provenance"]
    assert lineage["run_count"] == 2
    assert lineage["input_artifact_count"] == 2
    assert lineage["derived_output_count"] == 2
    assert set(lineage["run_ids"]) == {first_run["run_id"], second["run_id"]}


def test_data_registry_integrity_rejects_tampered_upstream_script_in_lineage(tmp_path: Path) -> None:
    project, _, _, first_run = _registered_run(tmp_path)
    _register_downstream_run(
        project, first_run["outputs"][0]["artifact_id"], first_run["change_request_id"]
    )
    (project / "scripts" / "analyse.py").write_text("print('tampered upstream script')\\n", encoding="utf-8")

    with pytest.raises(GateEvaluationError, match="computational script hash mismatch"):
        GateEvaluatorRegistry(project).evaluate_machine(
            {"gate": "source_and_registered_copy_hashes_match"}, {}
        )

def test_computational_registration_rejects_unknown_inputs_and_missing_versions(tmp_path: Path) -> None:
    project, manifest, _, _ = _registered_run(tmp_path)
    registry = ComputationalRunRegistry(project)

    unknown = dict(manifest, input_artifact_ids=["ART-DOES-NOT-EXIST"])
    with pytest.raises(ComputationalProvenanceError, match="not registered"):
        registry.register(unknown)

    no_versions = dict(manifest, software_versions={})
    with pytest.raises(ComputationalProvenanceError, match="software_versions"):
        registry.register(no_versions)



def test_computational_registration_requires_an_existing_change_request(tmp_path: Path) -> None:
    project, manifest, _, _ = _registered_run(tmp_path)
    registry = ComputationalRunRegistry(project)
    manifest.pop("change_request_id")
    with pytest.raises(ComputationalProvenanceError, match="change_request_id"):
        registry.register(manifest)

    manifest["change_request_id"] = "CR-NOT-REGISTERED"
    with pytest.raises(ComputationalProvenanceError, match="not registered"):
        registry.register(manifest)
