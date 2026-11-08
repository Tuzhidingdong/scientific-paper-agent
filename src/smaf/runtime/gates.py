"""Static gate evaluator registry and evidence-contract enforcement.

Worker evaluators record structurally valid, hash-linked evidence; they do not
make claims about scientific truth. Machine PASS is reserved for deterministic
Python/Bridge checks whose inputs have already been independently verified.
"""
from __future__ import annotations

import hashlib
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

    def evaluate_machine(self, stage: dict[str, Any], evidence: Any) -> dict[str, Any]:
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
        if profile["implementation"] == "evaluate_blueprint_approval":
            if not isinstance(evidence.get("blueprint_id"), str) or not evidence["blueprint_id"]:
                raise GateEvaluationError("blueprint approval evidence requires blueprint_id")
            if not isinstance(evidence.get("blueprint_version"), (str, int)):
                raise GateEvaluationError("blueprint approval evidence requires blueprint_version")
        return {
            "evaluator_id": profile["implementation"],
            "evaluator_profile": entry["evaluator_profile"],
            "outcome": "PASS",
            "accepted": True,
            "basis": profile.get("trust_boundary", ""),
            "verified_evidence_refs": verified_paths,
            "scientific_validity_assessed": False,
            "registry_version": self.registry["registry_version"],
            "registry_sha256": self.registry_sha256,
        }
