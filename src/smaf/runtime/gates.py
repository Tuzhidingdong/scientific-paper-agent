"""Static gate evaluator registry and evidence-contract enforcement.

Worker evaluators record structurally valid, hash-linked evidence; they do not
make claims about scientific truth. Machine PASS is reserved for deterministic
Python/Bridge checks whose inputs have already been independently verified.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sysconfig
from typing import Any

import yaml


class GateEvaluationError(ValueError):
    """A gate has no valid evaluator or its evidence violates that evaluator contract."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _registry_path() -> Path:
    source_root = Path(__file__).resolve().parents[3]
    source_candidate = source_root / "architecture" / "gate_evaluator_registry.yaml"
    if source_candidate.is_file():
        return source_candidate
    installed_candidate = (
        Path(sysconfig.get_path("data")) / "share" / "smaf" / "architecture"
        / "gate_evaluator_registry.yaml"
    )
    if installed_candidate.is_file():
        return installed_candidate
    raise FileNotFoundError(
        "The SMAF gate evaluator registry is unavailable. Install the complete SMAF "
        "distribution or run from a source checkout containing architecture/gate_evaluator_registry.yaml."
    )


IMPLEMENTATION_KINDS = {
    "evaluate_worker_evidence": "structured_worker_evidence",
    "evaluate_control_attestation": "control_attestation",
    "evaluate_author_decision": "author_decision",
    "evaluate_blueprint_approval": "machine",
    "evaluate_docx_qc": "machine",
    "evaluate_figure_qc": "machine",
    "evaluate_figure_delivery": "machine",
    "evaluate_project_workspace": "machine",
    "evaluate_data_registry_integrity": "machine",
    "evaluate_inventory_completeness": "machine",
    "evaluate_computational_provenance": "machine",
}


class GateEvaluatorRegistry:
    """Load, validate and execute the fixed gate-to-evaluator mapping."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        self.registry_path = _registry_path()
        self.registry_bytes = self.registry_path.read_bytes()
        self.registry_sha256 = hashlib.sha256(self.registry_bytes).hexdigest()
        try:
            self.registry = yaml.safe_load(self.registry_bytes)
        except yaml.YAMLError as exc:
            raise GateEvaluationError(f"cannot parse gate evaluator registry: {exc}") from exc
        self._validate_registry_shape()

    def _validate_registry_shape(self) -> None:
        if not isinstance(self.registry, dict):
            raise GateEvaluationError("gate evaluator registry must be a YAML object")
        if self.registry.get("authority") != "design_time_static":
            raise GateEvaluationError("gate evaluator registry must be design_time_static")
        profiles = self.registry.get("profiles")
        gates = self.registry.get("gates")
        if not isinstance(profiles, dict) or not isinstance(gates, list):
            raise GateEvaluationError("gate evaluator registry requires profiles and gates")
        ids = [item.get("gate_id") for item in gates if isinstance(item, dict)]
        if len(ids) != len(gates) or any(not isinstance(item, str) or not item for item in ids):
            raise GateEvaluationError("gate evaluator registry contains an invalid gate entry")
        if len(ids) != len(set(ids)):
            raise GateEvaluationError("gate evaluator registry contains duplicate gate IDs")
        for item in gates:
            profile_id = item.get("evaluator_profile")
            profile = profiles.get(profile_id)
            if not isinstance(profile, dict):
                raise GateEvaluationError(
                    f"gate {item['gate_id']!r} references unknown evaluator profile {profile_id!r}"
                )
            if not isinstance(profile.get("implementation"), str) or not profile["implementation"]:
                raise GateEvaluationError(f"gate {item['gate_id']!r} has no evaluator implementation")
            if not isinstance(profile.get("kind"), str) or not profile["kind"]:
                raise GateEvaluationError(f"gate {item['gate_id']!r} has no evaluator kind")
            if IMPLEMENTATION_KINDS.get(profile["implementation"]) != profile["kind"]:
                raise GateEvaluationError(
                    f"gate {item['gate_id']!r} references an unknown or incompatible evaluator implementation"
                )

    def validate_workflow_registry(self, workflows: list[dict[str, Any]]) -> None:
        workflow_gates: dict[str, tuple[str, str, str]] = {}
        for workflow in workflows:
            for stage in workflow.get("stages", []):
                gate_id = stage["gate"]
                if gate_id in workflow_gates:
                    raise GateEvaluationError(f"workflow registry reuses gate ID {gate_id!r}")
                workflow_gates[gate_id] = (
                    workflow["id"], stage["id"], stage["actor"], stage["mode"]
                )
        gate_map = {item["gate_id"]: item for item in self.registry["gates"]}
        missing = sorted(set(workflow_gates) - set(gate_map))
        orphaned = sorted(set(gate_map) - set(workflow_gates))
        if missing or orphaned:
            raise GateEvaluationError(
                f"workflow/gate registry mismatch; missing evaluators={missing}, orphaned evaluators={orphaned}"
            )
        for gate_id, (workflow_id, stage_id, actor, mode) in workflow_gates.items():
            entry = gate_map[gate_id]
            if entry.get("workflow_id") != workflow_id or entry.get("stage_id") != stage_id:
                raise GateEvaluationError(
                    f"gate {gate_id!r} is attached to a different workflow/stage in the evaluator registry"
                )
            profile = self.registry["profiles"][entry["evaluator_profile"]]
            if actor not in profile.get("allowed_actors", []) or mode not in profile.get("allowed_modes", []):
                raise GateEvaluationError(
                    f"gate {gate_id!r} evaluator profile does not permit {actor}/{mode}"
                )
            if profile["kind"] == "author_decision" and not entry.get("allowed_decisions"):
                raise GateEvaluationError(f"author gate {gate_id!r} has no allowed decisions")
            if profile["kind"] != "author_decision" and entry.get("allowed_decisions"):
                raise GateEvaluationError(f"non-author gate {gate_id!r} declares author decisions")

    def definition(self, gate_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        entry = next((item for item in self.registry["gates"] if item["gate_id"] == gate_id), None)
        if entry is None:
            raise GateEvaluationError(f"gate {gate_id!r} has no registered evaluator")
        return entry, self.registry["profiles"][entry["evaluator_profile"]]

    def _verify_reference(
        self, reference: Any, *, verified_outputs: dict[str, str] | None = None
    ) -> dict[str, Any]:
        if not isinstance(reference, dict) or set(reference) != {"relative_path", "sha256"}:
            raise GateEvaluationError("each evidence reference must contain only relative_path and sha256")
        relative = reference["relative_path"]
        expected_hash = reference["sha256"]
        if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
            raise GateEvaluationError("evidence reference path must be project-relative")
        if not isinstance(expected_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_hash):
            raise GateEvaluationError(f"evidence reference has an invalid SHA-256: {relative!r}")
        candidate = self.project_root / relative
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(self.project_root)
        except (OSError, ValueError) as exc:
            raise GateEvaluationError(f"evidence reference is missing or escapes the project: {relative}") from exc
        if candidate.is_symlink() or not resolved.is_file():
            raise GateEvaluationError(f"evidence reference is not a regular project file: {relative}")
        actual_hash = _sha256(resolved)
        if actual_hash != expected_hash:
            raise GateEvaluationError(f"evidence reference SHA-256 mismatch: {relative}")
        if verified_outputs is not None and verified_outputs.get(relative) != actual_hash:
            raise GateEvaluationError(
                f"worker evidence must reference a verified handoff output with the same hash: {relative}"
            )
        return {"relative_path": relative, "sha256": actual_hash}

    def _validate_common_evidence(self, gate_id: str, evidence: Any, kind: str) -> dict[str, Any]:
        if not isinstance(evidence, dict):
            raise GateEvaluationError("gate evidence must be a JSON object")
        if evidence.get("gate_id") != gate_id:
            raise GateEvaluationError("gate evidence gate_id does not match the registered stage gate")
        if evidence.get("kind") != kind:
            raise GateEvaluationError(f"gate evidence kind must be {kind!r}")
        allowed_fields = {
            "gate_id", "kind", "outcome", "decision", "basis",
            "evidence_refs", "limitations", "author_questions",
        }
        unknown_fields = sorted(set(evidence) - allowed_fields)
        if unknown_fields:
            raise GateEvaluationError(f"gate evidence contains unsupported fields: {unknown_fields}")
        if kind in {"worker_evidence", "control_attestation"} and "outcome" not in evidence:
            raise GateEvaluationError(f"{kind} evidence requires an outcome")
        if kind == "author_decision" and "decision" not in evidence:
            raise GateEvaluationError("author_decision evidence requires a decision")
        basis = evidence.get("basis")
        if not isinstance(basis, str) or not basis.strip():
            raise GateEvaluationError("gate evidence requires a non-empty basis")
        if "evidence_refs" not in evidence:
            raise GateEvaluationError("gate evidence requires an explicit evidence_refs array")
        refs = evidence["evidence_refs"]
        if not isinstance(refs, list):
            raise GateEvaluationError("gate evidence evidence_refs must be an array")
        limitations = evidence.get("limitations", [])
        if not isinstance(limitations, list) or any(not isinstance(v, str) for v in limitations):
            raise GateEvaluationError("gate evidence limitations must be an array of strings")
        questions = evidence.get("author_questions", [])
        if not isinstance(questions, list) or any(not isinstance(v, str) for v in questions):
            raise GateEvaluationError("gate evidence author_questions must be an array of strings")
        return {"basis": basis.strip(), "refs": refs, "limitations": limitations, "questions": questions}

    def evaluate_worker_evidence(
        self,
        stage: dict[str, Any],
        evidence: Any,
        verified_outputs: list[dict[str, Any]],
    ) -> dict[str, Any]:
        gate_id = stage["gate"]
        entry, profile = self.definition(gate_id)
        if profile["kind"] != "structured_worker_evidence":
            raise GateEvaluationError(f"gate {gate_id!r} is not a worker-evidence gate")
        fields = self._validate_common_evidence(gate_id, evidence, "worker_evidence")
        outcome = evidence.get("outcome")
        allowed = {"EVIDENCE_RECORDED", "NEEDS_AUTHOR", "UNVERIFIABLE", "FAIL"}
        if outcome not in allowed:
            raise GateEvaluationError(f"worker gate outcome must be one of {sorted(allowed)}")
        if not fields["refs"]:
            raise GateEvaluationError("worker gate evidence must reference at least one verified output")
        output_hashes = {
            item["relative_path"]: item["sha256"] for item in verified_outputs
        }
        verified_refs = [
            self._verify_reference(ref, verified_outputs=output_hashes) for ref in fields["refs"]
        ]
        if outcome == "NEEDS_AUTHOR" and not fields["questions"]:
            raise GateEvaluationError("NEEDS_AUTHOR requires at least one explicit author question")
        if outcome == "UNVERIFIABLE" and not fields["limitations"]:
            raise GateEvaluationError("UNVERIFIABLE requires an explicit limitation")
        accepted = outcome == profile.get("accepted_outcome")
        return {
            "evaluator_id": profile["implementation"],
            "evaluator_profile": entry["evaluator_profile"],
            "outcome": outcome,
            "accepted": accepted,
            "basis": fields["basis"],
            "verified_evidence_refs": verified_refs,
            "limitations": fields["limitations"],
            "author_questions": fields["questions"],
            "scientific_validity_assessed": False,
            "registry_version": self.registry["registry_version"],
            "registry_sha256": self.registry_sha256,
        }

    def evaluate_manual(self, stage: dict[str, Any], evidence: Any) -> dict[str, Any]:
        gate_id = stage["gate"]
        entry, profile = self.definition(gate_id)
        kind = profile["kind"]
        if kind not in {"control_attestation", "author_decision"}:
            raise GateEvaluationError(f"gate {gate_id!r} is not a manual-evidence gate")
        fields = self._validate_common_evidence(
            gate_id, evidence, "control_attestation" if kind == "control_attestation" else "author_decision"
        )
        verified_refs = [self._verify_reference(ref) for ref in fields["refs"]]
        if kind == "control_attestation":
            outcome = evidence.get("outcome")
            if outcome not in {"RECORDED", "NEEDS_AUTHOR", "UNVERIFIABLE"}:
                raise GateEvaluationError("control attestation outcome must be RECORDED, NEEDS_AUTHOR or UNVERIFIABLE")
            if outcome == "NEEDS_AUTHOR" and not fields["questions"]:
                raise GateEvaluationError("NEEDS_AUTHOR control attestation requires an author question")
            if outcome == "UNVERIFIABLE" and not fields["limitations"]:
                raise GateEvaluationError("UNVERIFIABLE control attestation requires an explicit limitation")
            accepted = outcome == "RECORDED"
        else:
            decision = evidence.get("decision")
            allowed = entry.get("allowed_decisions", [])
            if not isinstance(decision, str) or not decision:
                raise GateEvaluationError("author decision evidence requires a decision value")
            accepted = decision in allowed
            outcome = "DECISION_RECORDED" if accepted else "DECISION_NOT_ACCEPTED"
        return {
            "evaluator_id": profile["implementation"],
            "evaluator_profile": entry["evaluator_profile"],
            "outcome": outcome,
            "accepted": accepted,
            "basis": fields["basis"],
            "decision": evidence.get("decision"),
            "verified_evidence_refs": verified_refs,
            "limitations": fields["limitations"],
            "author_questions": fields["questions"],
            "scientific_validity_assessed": False,
            "registry_version": self.registry["registry_version"],
            "registry_sha256": self.registry_sha256,
        }

    def _safe_project_path(self, relative_path: Any, label: str) -> Path:
        if not isinstance(relative_path, str) or not relative_path:
            raise GateEvaluationError(f"{label} must be a non-empty project-relative path")
        supplied = Path(relative_path)
        if supplied.is_absolute() or ".." in supplied.parts:
            raise GateEvaluationError(f"{label} must not be absolute or traverse outside the project")
        candidate = self.project_root / supplied
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(self.project_root)
        except (OSError, ValueError) as exc:
            raise GateEvaluationError(f"{label} is missing or outside the project: {relative_path}") from exc
        cursor = self.project_root
        for part in supplied.parts:
            cursor = cursor / part
            if cursor.is_symlink():
                raise GateEvaluationError(f"{label} must not traverse symlinks: {relative_path}")
        return resolved

    def _evaluate_project_workspace(self) -> dict[str, Any]:
        candidates = [
            self.project_root / name
            for name in ("project.yaml", "project.yml", "project_manifest.yaml")
            if (self.project_root / name).is_file()
        ]
        if len(candidates) != 1:
            raise GateEvaluationError(
                "project workspace requires exactly one canonical project manifest "
                "(project.yaml, project.yml or project_manifest.yaml)"
            )
        manifest_path = candidates[0]
        try:
            manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise GateEvaluationError(f"cannot read project manifest: {exc}") from exc
        if not isinstance(manifest, dict):
            raise GateEvaluationError("project manifest must contain a YAML object")
        for key in ("project_id", "title"):
            if not isinstance(manifest.get(key), str) or not manifest[key].strip():
                raise GateEvaluationError(f"project manifest requires a non-empty {key}")
        if not isinstance(manifest.get("research_materials"), list):
            raise GateEvaluationError("project manifest research_materials must be an array")
        scope = manifest.get("scope")
        required_scope = (
            "analyse_supplied_results", "conduct_literature_review", "write_manuscript"
        )
        if not isinstance(scope, dict) or any(type(scope.get(key)) is not bool for key in required_scope):
            raise GateEvaluationError("project manifest scope must declare the three required boolean fields")
        if manifest.get("submission_requires_explicit_author_approval", True) is not True:
            raise GateEvaluationError("project manifest must require explicit author approval before submission")
        material_types = {
            "experimental_data", "computational_result", "ml_result", "figure", "table",
            "manuscript", "literature", "supporting_information", "notes", "other",
        }
        for index, material in enumerate(manifest["research_materials"]):
            if not isinstance(material, dict) or material.get("material_type") not in material_types:
                raise GateEvaluationError(f"research_materials[{index}] has an invalid material_type")
            self._safe_project_path(material.get("path"), f"research_materials[{index}].path")
        registry_config = manifest.get("data_registry", {})
        if not isinstance(registry_config, dict):
            raise GateEvaluationError("project manifest data_registry must be an object")
        registry_paths = {
            "artifact_records": "data/registry/artifacts/",
            "decision_records": "data/registry/decisions/",
            "event_records": "data/registry/events/",
            "original_storage": "data/original_received/",
            "derived_storage": "data/derived/",
        }
        verified_directories: set[str] = set()
        for key, default in registry_paths.items():
            relative = registry_config.get(key, default)
            resolved = self._safe_project_path(relative, f"data_registry.{key}")
            if not resolved.is_dir():
                raise GateEvaluationError(f"project workspace directory is missing: {relative}")
            verified_directories.add(Path(relative).as_posix().rstrip("/"))
        for key in ("change_request_log", "dependency_graph"):
            relative = manifest.get(key)
            resolved = self._safe_project_path(relative, key)
            if not resolved.is_dir():
                raise GateEvaluationError(f"project workspace directory is missing: {relative}")
            verified_directories.add(Path(relative).as_posix().rstrip("/"))
        required_directories = (
            "tasks/change_requests/records",
            "tasks/change_requests/events",
            "state/snapshots",
            "state/workflows/records",
            "state/workflows/events",
            "state/workflows/locks",
            "state/dependencies/nodes",
            "state/dependencies/edges",
            "state/dependencies/events",
        )
        for relative in required_directories:
            resolved = self._safe_project_path(relative, "required state directory")
            if not resolved.is_dir():
                raise GateEvaluationError(f"required state directory is missing: {relative}")
            verified_directories.add(relative)
        return {
            "manifest_path": manifest_path.relative_to(self.project_root).as_posix(),
            "manifest_sha256": _sha256(manifest_path),
            "verified_directory_count": len(verified_directories),
            "verified_directories": sorted(verified_directories),
            "research_material_count": len(manifest["research_materials"]),
        }

    def _evaluate_data_registry_integrity(self) -> dict[str, Any]:
        root = self.project_root / "data" / "registry"
        artifacts_dir = root / "artifacts"
        decisions_dir = root / "decisions"
        events_dir = root / "events"
        original_root = self.project_root / "data" / "original_received"
        for directory in (artifacts_dir, decisions_dir, events_dir, original_root):
            if not directory.is_dir() or directory.is_symlink():
                raise GateEvaluationError(f"data registry directory is missing or unsafe: {directory.relative_to(self.project_root)}")
        artifact_paths = sorted(artifacts_dir.glob("ART-*.json"))
        if not artifact_paths:
            raise GateEvaluationError("data registry integrity requires at least one registered artifact")
        artifacts: dict[str, dict[str, Any]] = {}
        registry_digest = hashlib.sha256()
        for path in artifact_paths:
            try:
                artifact = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read artifact record {path.name}: {exc}") from exc
            artifact_id = path.stem
            if not isinstance(artifact, dict) or artifact.get("artifact_id") != artifact_id:
                raise GateEvaluationError(f"artifact record ID does not match its filename: {path.name}")
            custody = artifact.get("custody_class")
            relative = artifact.get("relative_path")
            if custody == "original_as_received":
                expected_prefix = "data/original_received/"
            elif custody == "smaf_generated":
                expected_prefix = "data/derived/"
                derivation = artifact.get("derivation")
                if not isinstance(derivation, dict) or not isinstance(derivation.get("computational_run_id"), str):
                    raise GateEvaluationError(f"generated artifact has no computational derivation record: {artifact_id}")
                if artifact.get("source_class") != "computational_output" or artifact.get("processing_stage") != "smaf_derived":
                    raise GateEvaluationError(f"generated artifact has an invalid source_class or processing_stage: {artifact_id}")
                parents = artifact.get("derived_from_artifact_ids")
                if (
                    not isinstance(parents, list) or not parents
                    or any(not isinstance(parent, str) or not parent for parent in parents)
                    or len(parents) != len(set(parents))
                ):
                    raise GateEvaluationError(f"generated artifact has invalid registered parent artifact IDs: {artifact_id}")
            else:
                raise GateEvaluationError(f"artifact has an unsupported custody_class: {artifact_id}")
            if not isinstance(relative, str) or not relative.startswith(expected_prefix):
                raise GateEvaluationError(f"artifact copy is outside its custody storage: {artifact_id}")
            copied = self._safe_project_path(relative, f"registered artifact copy {artifact_id}")
            if not copied.is_file() or copied.is_symlink():
                raise GateEvaluationError(f"registered artifact copy is not a regular file: {artifact_id}")
            expected_hash = artifact.get("sha256")
            expected_size = artifact.get("size_bytes")
            actual_hash = _sha256(copied)
            actual_size = copied.stat().st_size
            if not isinstance(expected_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_hash):
                raise GateEvaluationError(f"artifact record contains an invalid SHA-256: {artifact_id}")
            if actual_hash != expected_hash or actual_size != expected_size:
                raise GateEvaluationError(f"registered artifact copy hash/size mismatch: {artifact_id}")
            provenance = artifact.get("provenance", {})
            source_value = provenance.get("original_path_or_uri") if isinstance(provenance, dict) else None
            if custody == "original_as_received" and isinstance(source_value, str) and source_value:
                source_path = Path(source_value).expanduser()
                if source_path.exists():
                    if source_path.is_symlink() or not source_path.is_file():
                        raise GateEvaluationError(f"original source is no longer a regular file: {artifact_id}")
                    if _sha256(source_path) != expected_hash or source_path.stat().st_size != expected_size:
                        raise GateEvaluationError(f"original source no longer matches its registered copy: {artifact_id}")
            artifacts[artifact_id] = artifact
            registry_digest.update(path.name.encode("utf-8"))
            registry_digest.update(_sha256(path).encode("ascii"))
        for artifact_id, artifact in artifacts.items():
            if artifact.get("custody_class") != "smaf_generated":
                continue
            parents = artifact.get("derived_from_artifact_ids", [])
            if any(parent not in artifacts for parent in parents):
                raise GateEvaluationError(f"generated artifact references an unregistered parent: {artifact_id}")
            derivation = artifact["derivation"]
            run_id = derivation["computational_run_id"]
            run_path = self._safe_project_path(
                f"data/registry/computations/runs/{run_id}.json",
                f"computational run for generated artifact {artifact_id}",
            )
            try:
                run_record = json.loads(run_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read computational run for {artifact_id}: {exc}") from exc
            matching_outputs = [
                item for item in run_record.get("outputs", [])
                if isinstance(item, dict) and item.get("artifact_id") == artifact_id
            ] if isinstance(run_record, dict) else []
            if len(matching_outputs) != 1:
                raise GateEvaluationError(f"generated artifact is not uniquely linked from its run record: {artifact_id}")
            output = matching_outputs[0]
            if (
                output.get("relative_path") != artifact.get("relative_path")
                or output.get("sha256") != artifact.get("sha256")
                or output.get("size_bytes") != artifact.get("size_bytes")
                or run_record.get("run_id") != run_id
                or derivation.get("parent_artifact_ids") != parents
            ):
                raise GateEvaluationError(f"generated artifact differs from its computational run record: {artifact_id}")
        event_paths = sorted(events_dir.glob("EVT-*.json"))
        events: list[dict[str, Any]] = []
        for path in event_paths:
            try:
                event = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read registry event {path.name}: {exc}") from exc
            if not isinstance(event, dict) or event.get("event_id") != path.stem:
                raise GateEvaluationError(f"registry event ID does not match its filename: {path.name}")
            events.append(event)
            registry_digest.update(path.name.encode("utf-8"))
            registry_digest.update(_sha256(path).encode("ascii"))
        registrations: dict[str, list[dict[str, Any]]] = {}
        for event in events:
            event_type = event.get("event_type")
            if event_type == "artifact_registered":
                artifact_id = event.get("artifact_id")
                if artifact_id not in artifacts:
                    raise GateEvaluationError(f"registry event references an unknown artifact: {artifact_id}")
                registrations.setdefault(artifact_id, []).append(event)
            elif event_type == "data_decision_recorded":
                if not isinstance(event.get("decision_id"), str):
                    raise GateEvaluationError("data-decision event has no decision_id")
            else:
                raise GateEvaluationError(f"unsupported data registry event type: {event_type!r}")
        for artifact_id, artifact in artifacts.items():
            matching = registrations.get(artifact_id, [])
            if len(matching) != 1:
                raise GateEvaluationError(f"artifact must have exactly one registration event: {artifact_id}")
            event = matching[0]
            if (
                event.get("source_sha256") != artifact["sha256"]
                or event.get("intake_batch_id") != artifact.get("intake_batch_id")
            ):
                raise GateEvaluationError(f"artifact registration event hash/batch mismatch: {artifact_id}")
        decision_paths = sorted(decisions_dir.glob("DEC-*.json"))
        decision_ids: set[str] = set()
        for path in decision_paths:
            try:
                decision = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read data decision {path.name}: {exc}") from exc
            if not isinstance(decision, dict) or decision.get("decision_id") != path.stem:
                raise GateEvaluationError(f"decision ID does not match its filename: {path.name}")
            if decision.get("artifact_id") not in artifacts:
                raise GateEvaluationError(f"decision references an unknown artifact: {path.name}")
            if not isinstance(decision.get("reason"), str) or not decision["reason"].strip():
                raise GateEvaluationError(f"decision has no auditable reason: {path.name}")
            decision_ids.add(path.stem)
        for event in events:
            if event.get("event_type") == "data_decision_recorded":
                if event.get("decision_id") not in decision_ids:
                    raise GateEvaluationError("data-decision event references a missing decision record")
        return {
            "artifact_count": len(artifacts),
            "decision_count": len(decision_ids),
            "event_count": len(events),
            "registry_sha256": registry_digest.hexdigest(),
            "registered_copies_verified": len(artifacts),
        }

    def _evaluate_inventory_completeness(self, context: Any) -> dict[str, Any]:
        if not isinstance(context, dict):
            raise GateEvaluationError("inventory machine evaluation requires Bridge context")
        packet = context.get("packet")
        outputs = context.get("verified_outputs")
        if not isinstance(packet, dict) or not isinstance(outputs, list):
            raise GateEvaluationError("inventory machine evaluation requires packet inputs and verified outputs")
        inventory_paths = [
            item.get("relative_path") for item in outputs
            if isinstance(item, dict)
            and isinstance(item.get("relative_path"), str)
            and item["relative_path"].lower().endswith(".jsonl")
        ]
        if not inventory_paths:
            raise GateEvaluationError("handoff did not produce a verified JSONL inventory")
        inventory_records: dict[str, dict[str, Any]] = {}
        inventory_files = []
        output_map = {
            item["relative_path"]: item for item in outputs
            if isinstance(item, dict) and isinstance(item.get("relative_path"), str)
        }
        for relative in inventory_paths:
            output = output_map[relative]
            inventory_file = self._safe_project_path(relative, "inventory output")
            if not inventory_file.is_file():
                raise GateEvaluationError(f"inventory output is not a regular file: {relative}")
            if (
                inventory_file.stat().st_size != output.get("size_bytes")
                or _sha256(inventory_file) != output.get("sha256")
            ):
                raise GateEvaluationError(f"inventory output changed after Bridge verification: {relative}")
            inventory_files.append(relative)
            try:
                lines = inventory_file.read_text(encoding="utf-8").splitlines()
                records = [json.loads(line) for line in lines if line.strip()]
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"inventory JSONL is invalid: {relative}: {exc}") from exc
            for record in records:
                if not isinstance(record, dict):
                    raise GateEvaluationError(f"inventory record must be an object: {relative}")
                item_path = record.get("relative_path")
                if not isinstance(item_path, str) or not item_path:
                    raise GateEvaluationError(f"inventory record has no relative_path: {relative}")
                if item_path in inventory_records:
                    raise GateEvaluationError(f"inventory contains duplicate path records: {item_path}")
                status = record.get("status")
                fmt = record.get("format")
                if status not in {"HASHED", "INVENTORIED", "READ_ERROR", "SYMLINK_NOT_FOLLOWED"}:
                    raise GateEvaluationError(f"inventory record has no recognized status: {item_path}")
                if not isinstance(fmt, dict) or not all(
                    isinstance(fmt.get(key), str) and fmt.get(key)
                    for key in ("format_id", "confidence", "method")
                ):
                    raise GateEvaluationError(f"inventory record has incomplete format metadata: {item_path}")
                notes = fmt.get("notes")
                if not isinstance(notes, list) or any(not isinstance(note, str) for note in notes):
                    raise GateEvaluationError(f"inventory format notes are invalid: {item_path}")
                if (
                    fmt["confidence"] in {"unknown", "ambiguous"}
                    or fmt["format_id"] == "unknown"
                    or fmt["format_id"].endswith("_ambiguous")
                ) and not notes:
                    raise GateEvaluationError(f"unknown/ambiguous format is not explicitly reported: {item_path}")
                if status in {"HASHED", "INVENTORIED"}:
                    if not isinstance(record.get("size_bytes"), int) or record["size_bytes"] < 0:
                        raise GateEvaluationError(f"inventory record has invalid size_bytes: {item_path}")
                    digest = record.get("sha256")
                    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
                        raise GateEvaluationError(f"inventory record has no valid SHA-256: {item_path}")
                elif status == "READ_ERROR" and not notes:
                    raise GateEvaluationError(f"read-error inventory record has no explanation: {item_path}")
                inventory_records[item_path] = record
        expected_paths = set()
        for item in packet.get("input_files", []):
            if isinstance(item, dict) and isinstance(item.get("relative_path"), str):
                expected_paths.add(item["relative_path"])
        artifacts_dir = self.project_root / "data" / "registry" / "artifacts"
        if artifacts_dir.is_dir():
            for path in artifacts_dir.glob("ART-*.json"):
                try:
                    artifact = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise GateEvaluationError(f"cannot read artifact while checking inventory coverage: {path.name}") from exc
                relative = artifact.get("relative_path") if isinstance(artifact, dict) else None
                if isinstance(relative, str):
                    expected_paths.add(relative)
        if not expected_paths:
            raise GateEvaluationError("inventory has no registered or handoff-supplied input files to cover")
        missing = sorted(expected_paths - set(inventory_records))
        if missing:
            raise GateEvaluationError(f"inventory omitted supplied/registered files: {missing}")
        for relative in sorted(expected_paths):
            record = inventory_records[relative]
            if record.get("kind") != "file" or record.get("status") not in {"HASHED", "INVENTORIED", "READ_ERROR"}:
                raise GateEvaluationError(f"supplied input has no usable inventory status: {relative}")
        return {
            "inventory_files": inventory_files,
            "inventory_record_count": len(inventory_records),
            "supplied_file_count": len(expected_paths),
            "covered_supplied_files": sorted(expected_paths),
            "unsupported_or_ambiguous_items_reported": True,
        }

    def _evaluate_computational_provenance(self, context: Any) -> dict[str, Any]:
        if not isinstance(context, dict):
            raise GateEvaluationError("computational provenance evaluation requires Bridge context")
        outputs = context.get("verified_outputs")
        if not isinstance(outputs, list):
            raise GateEvaluationError("computational provenance requires verified handoff outputs")
        run_refs = [
            item for item in outputs
            if isinstance(item, dict)
            and isinstance(item.get("relative_path"), str)
            and item["relative_path"].startswith("data/registry/computations/runs/")
            and item["relative_path"].endswith(".json")
        ]
        if not run_refs:
            raise GateEvaluationError("handoff must include at least one registered computational run record")

        artifacts_dir = self.project_root / "data" / "registry" / "artifacts"
        artifact_records: dict[str, dict[str, Any]] = {}
        for path in artifacts_dir.glob("ART-*.json"):
            if path.is_symlink():
                raise GateEvaluationError(f"artifact record must not be a symlink: {path.name}")
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read artifact record {path.name}: {exc}") from exc
            if not isinstance(item, dict) or item.get("artifact_id") != path.stem:
                raise GateEvaluationError(f"artifact record ID does not match filename: {path.name}")
            artifact_records[path.stem] = item

        events_root = self.project_root / "data" / "registry" / "computations" / "events"
        if not events_root.is_dir() or events_root.is_symlink():
            raise GateEvaluationError("computational run event directory is missing or unsafe")
        run_events: dict[str, list[dict[str, Any]]] = {}
        for event_path in events_root.glob("EVT-*.json"):
            if event_path.is_symlink():
                raise GateEvaluationError(f"computational run event must not be a symlink: {event_path.name}")
            try:
                event = json.loads(event_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read computational run event {event_path.name}: {exc}") from exc
            if not isinstance(event, dict) or event.get("event_id") != event_path.stem:
                raise GateEvaluationError(f"computational run event ID mismatch: {event_path.name}")
            if event.get("event_type") != "computational_run_registered":
                raise GateEvaluationError(f"unsupported computational run event type: {event.get('event_type')!r}")
            run_id = event.get("run_id")
            if not isinstance(run_id, str):
                raise GateEvaluationError("computational run event has no run_id")
            run_events.setdefault(run_id, []).append(event)

        from smaf.project.dependencies import DependencyGraph
        graph = DependencyGraph(self.project_root)
        nodes = {item["node_id"]: item for item in graph.list_nodes()}
        edges = {
            (item["upstream_id"], item["downstream_id"], item["edge_type"])
            for item in graph.list_edges()
        }

        verified_run_ids: list[str] = []
        verified_output_count = 0
        verified_input_count = 0
        for reference in run_refs:
            relative = reference["relative_path"]
            run_path = self._safe_project_path(relative, "computational run record")
            actual_run_hash = _sha256(run_path)
            if (
                reference.get("sha256") != actual_run_hash
                or reference.get("size_bytes") != run_path.stat().st_size
            ):
                raise GateEvaluationError(f"computational run record differs from verified handoff manifest: {relative}")
            try:
                run_record = json.loads(run_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot parse computational run record {relative}: {exc}") from exc
            if not isinstance(run_record, dict):
                raise GateEvaluationError(f"computational run record is not an object: {relative}")
            run_id = run_record.get("run_id")
            if run_id != run_path.stem or run_record.get("schema_version") != "1.0" or run_record.get("status") != "completed":
                raise GateEvaluationError(f"computational run identity/schema/status is invalid: {relative}")
            script = run_record.get("script")
            if not isinstance(script, dict):
                raise GateEvaluationError(f"computational run has no script reference: {run_id}")
            script_path = self._safe_project_path(script.get("relative_path"), f"script for {run_id}")
            if not isinstance(script.get("sha256"), str) or _sha256(script_path) != script["sha256"]:
                raise GateEvaluationError(f"computational script hash mismatch: {run_id}")
            command = run_record.get("command_argv")
            if not isinstance(command, list) or not command or any(not isinstance(v, str) or not v.strip() for v in command):
                raise GateEvaluationError(f"computational command_argv is missing or invalid: {run_id}")
            if not isinstance(run_record.get("parameters"), dict):
                raise GateEvaluationError(f"computational parameters must be an object: {run_id}")
            versions = run_record.get("software_versions")
            if (
                not isinstance(versions, dict) or not versions
                or any(not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip() for k, v in versions.items())
            ):
                raise GateEvaluationError(f"computational software versions are missing or invalid: {run_id}")

            input_records = run_record.get("input_artifacts")
            if not isinstance(input_records, list) or not input_records:
                raise GateEvaluationError(f"computational run has no registered inputs: {run_id}")
            input_ids: list[str] = []
            for item in input_records:
                if not isinstance(item, dict):
                    raise GateEvaluationError(f"invalid input reference in computational run: {run_id}")
                artifact_id = item.get("artifact_id")
                artifact = artifact_records.get(artifact_id)
                if artifact is None:
                    raise GateEvaluationError(f"computational run references an unknown input artifact: {artifact_id}")
                path = self._safe_project_path(item.get("relative_path"), f"input artifact {artifact_id}")
                if (
                    item.get("relative_path") != artifact.get("relative_path")
                    or item.get("sha256") != artifact.get("sha256")
                    or item.get("size_bytes") != artifact.get("size_bytes")
                    or _sha256(path) != artifact.get("sha256")
                    or path.stat().st_size != artifact.get("size_bytes")
                ):
                    raise GateEvaluationError(f"computational input hash/metadata mismatch: {artifact_id}")
                input_ids.append(artifact_id)
                expected_type = "derived_artifact" if artifact.get("custody_class") == "smaf_generated" else "source_artifact"
                if nodes.get(artifact_id, {}).get("node_type") != expected_type:
                    raise GateEvaluationError(f"computational input has no correctly typed dependency node: {artifact_id}")
                if (artifact_id, run_id, "derived_from") not in edges:
                    raise GateEvaluationError(f"dependency graph is missing input-to-run edge: {artifact_id} -> {run_id}")
            if len(input_ids) != len(set(input_ids)):
                raise GateEvaluationError(f"computational run contains duplicate input artifacts: {run_id}")

            output_records = run_record.get("outputs")
            if not isinstance(output_records, list) or not output_records:
                raise GateEvaluationError(f"computational run has no output artifacts: {run_id}")
            output_ids: list[str] = []
            for item in output_records:
                if not isinstance(item, dict):
                    raise GateEvaluationError(f"invalid output reference in computational run: {run_id}")
                artifact_id = item.get("artifact_id")
                artifact = artifact_records.get(artifact_id)
                if artifact is None or artifact.get("custody_class") != "smaf_generated":
                    raise GateEvaluationError(f"computational output is not a registered generated artifact: {artifact_id}")
                stored = self._safe_project_path(item.get("relative_path"), f"derived output {artifact_id}")
                source = self._safe_project_path(item.get("source_relative_path"), f"source output {artifact_id}")
                derivation = artifact.get("derivation", {})
                if (
                    not item["relative_path"].startswith("data/derived/")
                    or artifact.get("relative_path") != item.get("relative_path")
                    or artifact.get("sha256") != item.get("sha256")
                    or artifact.get("size_bytes") != item.get("size_bytes")
                    or _sha256(stored) != item.get("sha256")
                    or stored.stat().st_size != item.get("size_bytes")
                    or _sha256(source) != item.get("sha256")
                    or source.stat().st_size != item.get("size_bytes")
                    or derivation.get("computational_run_id") != run_id
                    or derivation.get("script_relative_path") != script.get("relative_path")
                    or derivation.get("script_sha256") != script.get("sha256")
                    or derivation.get("command_argv") != command
                    or derivation.get("parameters") != run_record.get("parameters")
                    or derivation.get("software_versions") != versions
                    or derivation.get("parent_artifact_ids") != input_ids
                    or artifact.get("derived_from_artifact_ids") != input_ids
                ):
                    raise GateEvaluationError(f"computational output provenance/hash mismatch: {artifact_id}")
                if nodes.get(artifact_id, {}).get("node_type") != "derived_artifact":
                    raise GateEvaluationError(f"computational output has no derived-artifact dependency node: {artifact_id}")
                if (run_id, artifact_id, "derived_from") not in edges:
                    raise GateEvaluationError(f"dependency graph is missing run-to-output edge: {run_id} -> {artifact_id}")
                output_ids.append(artifact_id)
            if len(output_ids) != len(set(output_ids)):
                raise GateEvaluationError(f"computational run contains duplicate output artifacts: {run_id}")
            matching_events = run_events.get(run_id, [])
            if len(matching_events) != 1:
                raise GateEvaluationError(f"computational run must have exactly one completion event: {run_id}")
            event = matching_events[0]
            if (
                event.get("run_record_sha256") != actual_run_hash
                or event.get("input_artifact_ids") != input_ids
                or event.get("output_artifact_ids") != output_ids
            ):
                raise GateEvaluationError(f"computational run completion event does not match its record: {run_id}")
            if nodes.get(run_id, {}).get("node_type") != "analysis":
                raise GateEvaluationError(f"computational run has no analysis dependency node: {run_id}")
            verified_run_ids.append(run_id)
            verified_input_count += len(input_ids)
            verified_output_count += len(output_ids)

        return {
            "run_ids": verified_run_ids,
            "run_count": len(verified_run_ids),
            "input_artifact_count": verified_input_count,
            "derived_output_count": verified_output_count,
            "script_hashes_verified": True,
            "software_versions_recorded": True,
            "parameters_recorded": True,
            "dependency_edges_verified": True,
            "input_manifest_completeness_assessed": False,
            "execution_authenticity_assessed": False,
            "scientific_validity_assessed": False,
        }

    def evaluate_machine(
        self, stage: dict[str, Any], evidence: Any, *, context: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        gate_id = stage["gate"]
        entry, profile = self.definition(gate_id)
        if profile["kind"] != "machine":
            raise GateEvaluationError(f"gate {gate_id!r} is not a machine-evaluated gate")
        if not isinstance(evidence, dict):
            raise GateEvaluationError("machine gate evidence must be a JSON object")
        missing = [key for key in profile.get("required_fields", []) if key not in evidence]
        if missing:
            raise GateEvaluationError(f"machine gate evidence is missing required fields: {missing}")
        false_fields = [key for key in profile.get("true_fields", []) if evidence.get(key) is not True]
        if false_fields:
            raise GateEvaluationError(f"machine gate evidence did not satisfy required true fields: {false_fields}")
        verified_paths = []
        for field in profile.get("path_fields", []):
            values = evidence.get(field)
            if not isinstance(values, list) or not values:
                raise GateEvaluationError(f"machine gate evidence field {field!r} must be a non-empty path array")
            suffixes = profile.get("required_path_suffixes", {}).get(field, [])
            for value in values:
                if not isinstance(value, str) or not value or Path(value).is_absolute():
                    raise GateEvaluationError(f"machine gate {gate_id!r} has an invalid project-relative path")
                candidate = self.project_root / value
                try:
                    resolved = candidate.resolve(strict=True)
                    resolved.relative_to(self.project_root)
                except (OSError, ValueError) as exc:
                    raise GateEvaluationError(f"machine gate evidence path is missing or outside project: {value}") from exc
                if candidate.is_symlink() or not resolved.is_file():
                    raise GateEvaluationError(f"machine gate evidence path is not a regular file: {value}")
                if suffixes and not any(value.endswith(suffix) for suffix in suffixes):
                    raise GateEvaluationError(f"machine gate evidence path has an unsupported extension: {value}")
                verified_paths.append({"relative_path": value, "sha256": _sha256(resolved)})
        details: dict[str, Any] = {}
        implementation = profile["implementation"]
        if implementation == "evaluate_project_workspace":
            details = self._evaluate_project_workspace()
        elif implementation == "evaluate_data_registry_integrity":
            details = self._evaluate_data_registry_integrity()
        elif implementation == "evaluate_inventory_completeness":
            details = self._evaluate_inventory_completeness(context)
        elif implementation == "evaluate_computational_provenance":
            details = self._evaluate_computational_provenance(context)
        elif implementation == "evaluate_blueprint_approval":
            if not isinstance(evidence.get("blueprint_id"), str) or not evidence["blueprint_id"]:
                raise GateEvaluationError("blueprint approval evidence requires blueprint_id")
            if not isinstance(evidence.get("blueprint_version"), (str, int)):
                raise GateEvaluationError("blueprint approval evidence requires blueprint_version")
        return {
            "evaluator_id": implementation,
            "evaluator_profile": entry["evaluator_profile"],
            "outcome": "PASS",
            "accepted": True,
            "basis": profile.get("trust_boundary", ""),
            "verified_evidence_refs": verified_paths,
            "machine_checks": details,
            "scientific_validity_assessed": False,
            "registry_version": self.registry["registry_version"],
            "registry_sha256": self.registry_sha256,
        }
