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

import jsonschema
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
    "evaluate_docx_render_review": "machine",
    "evaluate_figure_qc": "machine",
    "evaluate_figure_delivery": "machine",
    "evaluate_figure_record": "machine",
    "evaluate_project_workspace": "machine",
    "evaluate_data_registry_integrity": "machine",
    "evaluate_inventory_completeness": "machine",
    "evaluate_computational_provenance": "machine",
    "evaluate_dependency_reconciliation": "control_attestation",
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
            "evidence_refs", "limitations", "author_questions", "rendered_page_review",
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
        if "rendered_page_review" in evidence:
            raise GateEvaluationError("rendered_page_review is allowed only on the manuscript author-review gate")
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

    def evaluate_manual(
        self, stage: dict[str, Any], evidence: Any, *, context: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        gate_id = stage["gate"]
        entry, profile = self.definition(gate_id)
        kind = profile["kind"]
        if kind not in {"control_attestation", "author_decision"}:
            raise GateEvaluationError(f"gate {gate_id!r} is not a manual-evidence gate")
        fields = self._validate_common_evidence(
            gate_id, evidence, "control_attestation" if kind == "control_attestation" else "author_decision"
        )
        verified_refs = [self._verify_reference(ref) for ref in fields["refs"]]
        rendered_page_review_recorded = False
        rendered_review_summary: dict[str, Any] | None = None
        manuscript_author_review_gate = (
            kind == "author_decision"
            and gate_id == "author_has_reviewed_changed_content_before_final_acceptance"
        )
        if not manuscript_author_review_gate and "rendered_page_review" in evidence:
            raise GateEvaluationError(
                "rendered_page_review is allowed only on the manuscript author-review gate"
            )
        if manuscript_author_review_gate:
            events = context.get("workflow_events", []) if isinstance(context, dict) else []
            render_events = [
                item for item in events
                if isinstance(item, dict)
                and item.get("event_type") == "stage_completed"
                and item.get("stage_id") == "optional_rendered_page_preflight"
            ]
            if render_events:
                if len(render_events) != 1:
                    raise GateEvaluationError("author review found duplicate rendered-page preflight events")
                gate_result = render_events[0].get("gate_evaluation")
                render_refs = (
                    gate_result.get("verified_evidence_refs")
                    if isinstance(gate_result, dict) else None
                )
                if (
                    not isinstance(render_refs, list)
                    or not render_refs
                    or any(
                        not isinstance(item, dict)
                        or not isinstance(item.get("relative_path"), str)
                        or not isinstance(item.get("sha256"), str)
                        for item in render_refs
                    )
                ):
                    raise GateEvaluationError(
                        "rendered-page preflight event has no complete verified report references"
                    )
                expected_reports = {
                    item["relative_path"]: item["sha256"] for item in render_refs
                }
                supplied_reports = {
                    item["relative_path"]: item["sha256"] for item in verified_refs
                }
                if len(expected_reports) != len(render_refs) or len(supplied_reports) != len(verified_refs):
                    raise GateEvaluationError("author review evidence contains duplicate rendered-page report paths")
                for relative_path, expected_hash in expected_reports.items():
                    if supplied_reports.get(relative_path) != expected_hash:
                        raise GateEvaluationError(
                            "author review must reference every rendered-page report with "
                            f"the exact hash recorded by preflight: {relative_path}"
                        )

                review_record = evidence.get("rendered_page_review")
                if not isinstance(review_record, dict):
                    raise GateEvaluationError(
                        "author review requires a structured rendered_page_review record when page rendering was scheduled"
                    )
                required_review_fields = {
                    "reviewed", "report_refs", "disposition", "findings", "reviewer_note"
                }
                if set(review_record) != required_review_fields:
                    raise GateEvaluationError(
                        "rendered_page_review must contain reviewed, report_refs, disposition, findings and reviewer_note only"
                    )
                if review_record.get("reviewed") is not True:
                    raise GateEvaluationError("rendered_page_review.reviewed must be true")
                reviewer_note = review_record.get("reviewer_note")
                if not isinstance(reviewer_note, str) or not reviewer_note.strip():
                    raise GateEvaluationError("rendered-page review requires a non-empty reviewer_note")

                nested_refs = review_record.get("report_refs")
                if not isinstance(nested_refs, list) or not nested_refs:
                    raise GateEvaluationError("rendered-page review must identify every inspected report")
                verified_nested_refs = [self._verify_reference(item) for item in nested_refs]
                nested_report_map = {
                    item["relative_path"]: item["sha256"] for item in verified_nested_refs
                }
                if len(nested_report_map) != len(verified_nested_refs) or nested_report_map != expected_reports:
                    raise GateEvaluationError(
                        "rendered_page_review.report_refs must match every preflight report path and SHA-256 exactly"
                    )

                # Re-verify the exact PDF and every page image at author-review time:
                # a bundle modified after preflight must not inherit the earlier pass.
                render_stage_evidence = render_events[0].get("evidence")
                if (
                    not isinstance(render_stage_evidence, dict)
                    or render_stage_evidence.get("verified_render_review_reports") is None
                ):
                    raise GateEvaluationError(
                        "rendered-page preflight event has no original machine evidence for revalidation"
                    )
                stage_report_paths = render_stage_evidence.get("verified_render_review_reports")
                if (
                    not isinstance(stage_report_paths, list)
                    or any(not isinstance(item, str) for item in stage_report_paths)
                    or set(stage_report_paths) != set(expected_reports)
                ):
                    raise GateEvaluationError(
                        "rendered-page preflight event evidence differs from its verified report references"
                    )
                bundle_checks = self._evaluate_docx_render_review(
                    render_stage_evidence,
                    context,
                )
                pages_by_report = bundle_checks["pages_by_report"]

                findings = review_record.get("findings")
                if not isinstance(findings, list) or len(findings) > 1000:
                    raise GateEvaluationError("rendered-page review findings must be an array of at most 1000 items")
                allowed_categories = {
                    "clipping", "overflow", "pagination", "figure_table_placement",
                    "caption", "equation", "blank_page", "typography", "readability", "other",
                }
                allowed_severities = {"blocker", "major", "minor", "informational"}
                allowed_finding_dispositions = {"accepted", "needs_revision"}
                accepted_findings = 0
                revision_findings = 0
                finding_keys: set[tuple[str, int, str, str]] = set()
                for index, finding in enumerate(findings):
                    required_finding_fields = {
                        "report_relative_path", "page_number", "category",
                        "severity", "disposition", "observation",
                    }
                    if not isinstance(finding, dict) or set(finding) != required_finding_fields:
                        raise GateEvaluationError(
                            f"rendered-page finding {index} has missing or unsupported fields"
                        )
                    report_path = finding.get("report_relative_path")
                    page_number = finding.get("page_number")
                    category = finding.get("category")
                    severity = finding.get("severity")
                    finding_disposition = finding.get("disposition")
                    observation = finding.get("observation")
                    if not isinstance(report_path, str) or report_path not in pages_by_report:
                        raise GateEvaluationError(
                            f"rendered-page finding {index} references a report outside this preflight"
                        )
                    if (
                        type(page_number) is not int
                        or not 1 <= page_number <= pages_by_report[report_path]
                    ):
                        raise GateEvaluationError(
                            f"rendered-page finding {index} has a page number outside its referenced report"
                        )
                    if not isinstance(category, str) or category not in allowed_categories:
                        raise GateEvaluationError(f"rendered-page finding {index} has an unsupported category")
                    if not isinstance(severity, str) or severity not in allowed_severities:
                        raise GateEvaluationError(f"rendered-page finding {index} has an unsupported severity")
                    if not isinstance(finding_disposition, str) or finding_disposition not in allowed_finding_dispositions:
                        raise GateEvaluationError(f"rendered-page finding {index} has an unsupported disposition")
                    if not isinstance(observation, str) or not observation.strip():
                        raise GateEvaluationError(f"rendered-page finding {index} requires an observation")
                    finding_key = (report_path, page_number, category, observation.strip())
                    if finding_key in finding_keys:
                        raise GateEvaluationError(f"rendered-page finding {index} duplicates an earlier finding")
                    finding_keys.add(finding_key)
                    if severity in {"blocker", "major"} and finding_disposition == "accepted":
                        raise GateEvaluationError(
                            f"{severity} rendered-page finding cannot be accepted without revision: page {page_number}"
                        )
                    if finding_disposition == "accepted":
                        accepted_findings += 1
                    else:
                        revision_findings += 1

                expected_disposition = (
                    "needs_revision" if revision_findings
                    else "acceptable_with_limitations" if accepted_findings
                    else "acceptable"
                )
                if review_record.get("disposition") != expected_disposition:
                    raise GateEvaluationError(
                        f"rendered-page review disposition must be {expected_disposition!r} for its findings"
                    )
                if revision_findings:
                    raise GateEvaluationError(
                        "rendered-page review found unresolved layout issues; revise the DOCX and create a new render preflight before approval"
                    )
                rendered_page_review_recorded = True
                rendered_review_summary = {
                    "disposition": expected_disposition,
                    "finding_count": len(findings),
                    "accepted_findings": accepted_findings,
                    "unresolved_findings": revision_findings,
                    "report_paths": sorted(expected_reports),
                    "reviewer_note": reviewer_note.strip(),
                    "bundle_revalidated_at_author_review": True,
                }
            elif "rendered_page_review" in evidence:
                raise GateEvaluationError(
                    "rendered_page_review cannot be supplied when the optional rendered-page stage was not completed"
                )
        if profile["implementation"] == "evaluate_dependency_reconciliation":
            return self._evaluate_dependency_reconciliation(
                stage, evidence, fields, verified_refs, context
            )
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
            "rendered_page_review_status": (
                "VISUAL_REVIEW_RECORDED" if rendered_page_review_recorded
                else "NOT_SCHEDULED" if manuscript_author_review_gate else None
            ),
            "rendered_page_review": rendered_review_summary,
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
                or derivation.get("change_request_id") != run_record.get("change_request_id")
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

        # Validate every registered run, not only the newest handoff. This
        # closes the reverse lineage chain when a derived artifact becomes an
        # input to a later computation.
        runs_root = root / "computations" / "runs"
        computational_provenance: dict[str, Any] | None = None
        if runs_root.exists() or runs_root.is_symlink():
            if runs_root.is_symlink() or not runs_root.is_dir():
                raise GateEvaluationError("computational run registry directory is unsafe")
            run_refs = []
            for run_path in sorted(runs_root.glob("RUN-*.json")):
                if run_path.is_symlink():
                    raise GateEvaluationError(f"computational run record must not be a symlink: {run_path.name}")
                relative = run_path.relative_to(self.project_root).as_posix()
                run_refs.append({
                    "relative_path": relative,
                    "sha256": _sha256(run_path),
                    "size_bytes": run_path.stat().st_size,
                })
            if run_refs:
                computational_provenance = self._evaluate_computational_provenance(
                    {"verified_outputs": run_refs}
                )
        elif any(item.get("custody_class") == "smaf_generated" for item in artifacts.values()):
            raise GateEvaluationError("generated artifacts exist but the computational run registry is missing")

        return {
            "artifact_count": len(artifacts),
            "decision_count": len(decision_ids),
            "event_count": len(events),
            "registry_sha256": registry_digest.hexdigest(),
            "registered_copies_verified": len(artifacts),
            "computational_run_provenance": computational_provenance,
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
            if run_id != run_path.stem or run_record.get("schema_version") != "1.1" or run_record.get("status") != "completed":
                raise GateEvaluationError(f"computational run identity/schema/status is invalid: {relative}")
            change_request_id = run_record.get("change_request_id")
            if not isinstance(change_request_id, str) or not re.fullmatch(r"CR-[A-Za-z0-9._-]+", change_request_id):
                raise GateEvaluationError(f"computational run has no valid Change Request binding: {run_id}")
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
                    or derivation.get("change_request_id") != run_record.get("change_request_id")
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
                or event.get("change_request_id") != run_record.get("change_request_id")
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

    def _evaluate_dependency_reconciliation(
        self,
        stage: dict[str, Any],
        evidence: dict[str, Any],
        fields: dict[str, Any],
        verified_refs: list[dict[str, Any]],
        context: Any,
    ) -> dict[str, Any]:
        if not isinstance(context, dict):
            raise GateEvaluationError("dependency reconciliation requires workflow context")
        request_id = context.get("request_id")
        events = context.get("workflow_events")
        if not isinstance(request_id, str) or not re.fullmatch(r"CR-[A-Za-z0-9._-]+", request_id):
            raise GateEvaluationError("dependency reconciliation has no valid Change Request ID")
        if not isinstance(events, list):
            raise GateEvaluationError("dependency reconciliation requires collected workflow events")
        if evidence.get("outcome") != "RECORDED":
            raise GateEvaluationError("dependency reconciliation control evidence must record RECORDED")
        if not fields["refs"]:
            raise GateEvaluationError("dependency reconciliation must reference every registered run record")

        result_outputs: dict[str, dict[str, Any]] = {}
        claimed_changed: set[str] = set()
        claimed_stale: set[str] = set()
        completed_result_count = 0
        computation_gate_seen = False
        for event in events:
            if event.get("event_type") != "stage_completed" or not event.get("handoff_id"):
                continue
            relative_result = event.get("result_path")
            result_path = self._safe_project_path(relative_result, "collected handoff result")
            actual_hash = _sha256(result_path)
            if actual_hash != event.get("result_sha256"):
                raise GateEvaluationError(f"collected handoff result hash mismatch: {relative_result}")
            try:
                result = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read collected handoff result {relative_result}: {exc}") from exc
            if not isinstance(result, dict) or result.get("request_id") != request_id:
                raise GateEvaluationError(f"collected handoff result is not bound to {request_id}: {relative_result}")
            if result.get("handoff_id") != event.get("handoff_id") or result.get("status") != "completed":
                raise GateEvaluationError(f"workflow result/event identity or status mismatch: {relative_result}")
            if not isinstance(result.get("changed_node_ids"), list) or not isinstance(result.get("stale_node_ids"), list):
                raise GateEvaluationError(f"handoff result has invalid changed/stale node declarations: {relative_result}")
            for key, values, destination in (
                ("changed_node_ids", result["changed_node_ids"], claimed_changed),
                ("stale_node_ids", result["stale_node_ids"], claimed_stale),
            ):
                if any(not isinstance(value, str) or not value for value in values):
                    raise GateEvaluationError(f"{key} contains an invalid node ID: {relative_result}")
                if len(values) != len(set(values)):
                    raise GateEvaluationError(f"{key} contains duplicate node IDs: {relative_result}")
                destination.update(values)
            outputs = result.get("output_files")
            if not isinstance(outputs, list):
                raise GateEvaluationError(f"handoff output_files is not an array: {relative_result}")
            for output in outputs:
                if not isinstance(output, dict) or not isinstance(output.get("relative_path"), str):
                    raise GateEvaluationError(f"handoff contains an invalid output manifest item: {relative_result}")
                result_outputs[output["relative_path"]] = output
            gate_evaluation = event.get("gate_evaluation")
            if isinstance(gate_evaluation, dict) and gate_evaluation.get("evaluator_id") == "evaluate_computational_provenance":
                if gate_evaluation.get("outcome") != "PASS":
                    raise GateEvaluationError("computational provenance gate was not passed in the collected workflow event")
                computation_gate_seen = True
            completed_result_count += 1

        if completed_result_count == 0 or not computation_gate_seen:
            raise GateEvaluationError("no successfully collected computational handoff exists for this Change Request")

        runs_root = self.project_root / "data" / "registry" / "computations" / "runs"
        run_events_root = self.project_root / "data" / "registry" / "computations" / "events"
        if not runs_root.is_dir() or runs_root.is_symlink() or not run_events_root.is_dir() or run_events_root.is_symlink():
            raise GateEvaluationError("computational run registry directories are missing or unsafe")

        runs: dict[str, tuple[Path, dict[str, Any]]] = {}
        run_refs: list[dict[str, Any]] = []
        expected_changed: set[str] = set()
        output_artifact_ids: set[str] = set()
        output_paths: set[str] = set()
        for path in sorted(runs_root.glob("RUN-*.json")):
            if path.is_symlink():
                raise GateEvaluationError(f"computational run record must not be a symlink: {path.name}")
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read computational run record {path.name}: {exc}") from exc
            if not isinstance(record, dict) or record.get("run_id") != path.stem:
                raise GateEvaluationError(f"computational run ID does not match filename: {path.name}")
            if record.get("change_request_id") != request_id:
                continue
            relative = path.relative_to(self.project_root).as_posix()
            digest = _sha256(path)
            size = path.stat().st_size
            handed_off = result_outputs.get(relative)
            if (
                not isinstance(handed_off, dict)
                or handed_off.get("sha256") != digest
                or handed_off.get("size_bytes") != size
            ):
                raise GateEvaluationError(f"registered run record was not included in a collected Bridge result: {relative}")
            runs[path.stem] = (path, record)
            run_refs.append({"relative_path": relative, "sha256": digest, "size_bytes": size})
            expected_changed.add(path.stem)
            outputs = record.get("outputs")
            if not isinstance(outputs, list) or not outputs:
                raise GateEvaluationError(f"computational run has no output artifacts: {path.stem}")
            for output in outputs:
                if not isinstance(output, dict) or not isinstance(output.get("artifact_id"), str):
                    raise GateEvaluationError(f"computational run has an invalid output record: {path.stem}")
                artifact_id = output["artifact_id"]
                output_artifact_ids.add(artifact_id)
                expected_changed.add(artifact_id)
                output_paths.add(output.get("relative_path", ""))

        if not runs:
            raise GateEvaluationError(f"no computational run is registered to {request_id}")
        expected_ref_set = {
            (item["relative_path"], item["sha256"]) for item in run_refs
        }
        supplied_ref_set = {
            (item["relative_path"], item["sha256"]) for item in verified_refs
        }
        if len(verified_refs) != len(expected_ref_set) or supplied_ref_set != expected_ref_set:
            raise GateEvaluationError("control evidence references must match every and only registered run record for this Change Request")

        run_event_index: dict[str, list[dict[str, Any]]] = {}
        for event_path in sorted(run_events_root.glob("EVT-*.json")):
            if event_path.is_symlink():
                raise GateEvaluationError(f"computational run event must not be a symlink: {event_path.name}")
            try:
                item = json.loads(event_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read computational run event {event_path.name}: {exc}") from exc
            if not isinstance(item, dict) or item.get("event_id") != event_path.stem:
                raise GateEvaluationError(f"computational run event ID mismatch: {event_path.name}")
            if item.get("change_request_id") == request_id:
                run_event_index.setdefault(item.get("run_id"), []).append(item)
        for run_id, (path, record) in runs.items():
            matching = run_event_index.get(run_id, [])
            if len(matching) != 1:
                raise GateEvaluationError(f"run {run_id} must have exactly one registration event")
            event = matching[0]
            if (
                event.get("run_record_sha256") != _sha256(path)
                or event.get("input_artifact_ids") != [item.get("artifact_id") for item in record.get("input_artifacts", [])]
                or event.get("output_artifact_ids") != [item.get("artifact_id") for item in record.get("outputs", [])]
            ):
                raise GateEvaluationError(f"run registration event differs from the immutable record: {run_id}")

        self._evaluate_computational_provenance({"verified_outputs": run_refs})
        if not expected_changed.issubset(claimed_changed):
            missing = sorted(expected_changed - claimed_changed)
            raise GateEvaluationError(f"Bridge results do not declare all computed run/output nodes as changed: {missing}")

        from smaf.project.dependencies import DependencyGraph
        graph = DependencyGraph(self.project_root)
        for folder in (graph.nodes_root, graph.edges_root, graph.events_root):
            if folder.is_dir() and any(item.is_symlink() for item in folder.glob("*.json")):
                raise GateEvaluationError(f"dependency graph contains a symlink record: {folder.relative_to(self.project_root)}")
        node_records = {item["node_id"]: item for item in graph.list_nodes()}
        if any(node_id not in node_records for node_id in claimed_changed):
            missing = sorted(node_id for node_id in claimed_changed if node_id not in node_records)
            raise GateEvaluationError(f"Bridge results declare changed nodes absent from the dependency graph: {missing}")
        status_records = {item["node_id"]: item for item in graph.list_status()}
        request_node_events: set[str] = set()
        request_stale_events: set[str] = set()
        for event_path in graph.events_root.glob("EVT-*.json"):
            try:
                graph_event = json.loads(event_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(f"cannot read dependency event {event_path.name}: {exc}") from exc
            if graph_event.get("change_request_id") != request_id:
                continue
            if graph_event.get("event_type") in {"dependency_node_registered", "dependency_marked_current"}:
                request_node_events.add(graph_event.get("node_id"))
            elif graph_event.get("event_type") == "dependency_marked_stale" and graph_event.get("status") == "stale":
                request_stale_events.add(graph_event.get("node_id"))
        for node_id in claimed_changed:
            if node_id not in request_node_events:
                raise GateEvaluationError(f"changed node has no registration/CURRENT event bound to this Change Request: {node_id}")
            if status_records.get(node_id, {}).get("status") != "current":
                raise GateEvaluationError(f"changed dependency node is not CURRENT after integration: {node_id}")

        adjacency: dict[str, set[str]] = {}
        for edge in graph.list_edges():
            adjacency.setdefault(edge["upstream_id"], set()).add(edge["downstream_id"])
        descendants: set[str] = set()
        # Walk downstream from each changed root independently. This retains
        # descendants that were themselves recomputed later in the same CR:
        # they remain part of the dependency impact, but are excluded from
        # the final STALE set below.
        for root_node in sorted(claimed_changed):
            frontier = list(sorted(adjacency.get(root_node, ())))
            visited = {root_node}
            while frontier:
                current = frontier.pop(0)
                if current in visited:
                    continue
                visited.add(current)
                descendants.add(current)
                frontier.extend(sorted(adjacency.get(current, ())))
        dependency_impact = descendants - output_artifact_ids
        expected_stale = dependency_impact - claimed_changed
        # A node that was stale earlier in this Change Request but was later
        # recomputed and declared changed is CURRENT at the end of the request.
        claimed_stale.difference_update(claimed_changed)
        for node_id in expected_stale:
            if status_records.get(node_id, {}).get("status") != "stale" or node_id not in request_stale_events:
                raise GateEvaluationError(f"dependent node was not marked STALE by this Change Request after an upstream change: {node_id}")
        if claimed_stale != expected_stale:
            missing = sorted(expected_stale - claimed_stale)
            extra = sorted(claimed_stale - expected_stale)
            raise GateEvaluationError(
                f"Bridge stale-node declarations differ from the dependency graph; missing={missing}, extra={extra}"
            )

        try:
            from smaf.project.claim_provenance import (
                ClaimEvidenceProvenanceError,
                evaluate_claim_evidence_figure_provenance,
            )
            from smaf.project.records import (
                ManuscriptRecordError,
                verify_registered_manuscript_records,
            )
            relevant_provenance_nodes = dependency_impact | claimed_changed
            claim_provenance_checks = evaluate_claim_evidence_figure_provenance(
                self.project_root,
                node_records=node_records,
                status_records=status_records,
                active_edges=graph.list_edges(),
                relevant_node_ids=relevant_provenance_nodes,
            )
            manuscript_record_checks = verify_registered_manuscript_records(
                self.project_root,
                node_records=node_records,
                relevant_node_ids=relevant_provenance_nodes,
                active_edges=graph.list_edges(),
            )
            claim_provenance_checks["persistent_record_checks"] = manuscript_record_checks
        except (ClaimEvidenceProvenanceError, ManuscriptRecordError) as exc:
            raise GateEvaluationError(
                f"claim/evidence/figure provenance reconciliation failed: {exc}"
            ) from exc

        artifact_ids = set(output_artifact_ids)
        artifact_dir = self.project_root / "data" / "registry" / "artifacts"
        stale_artifact_ids = sorted(
            node_id for node_id in expected_stale
            if (artifact_dir / f"{node_id}.json").is_file()
        )
        return {
            "evaluator_id": "evaluate_dependency_reconciliation",
            "evaluator_profile": "dependency_reconciliation",
            "outcome": "RECORDED",
            "accepted": True,
            "basis": fields["basis"],
            "verified_evidence_refs": verified_refs,
            "machine_checks": {
                "request_id": request_id,
                "completed_handoff_count": completed_result_count,
                "computational_run_ids": sorted(runs),
                "registered_output_artifact_ids": sorted(artifact_ids),
                "changed_node_ids_verified": sorted(claimed_changed),
                "stale_node_ids_verified": sorted(expected_stale),
                "dependency_impact_count": len(dependency_impact),
                "run_records_and_edges_verified": True,
                "change_request_binding_verified": True,
                "claim_evidence_figure_provenance": claim_provenance_checks,
                "scientific_validity_assessed": False,
            },
            "change_request_update": {
                "changed_artifact_ids": sorted(artifact_ids),
                "stale_artifact_ids": stale_artifact_ids,
                "changed_node_ids": sorted(claimed_changed),
                "stale_node_ids": sorted(expected_stale),
                "dependency_impact": sorted(dependency_impact),
                "registered_run_ids": sorted(runs),
                "output_paths": sorted(path for path in output_paths if path),
            },
            "scientific_validity_assessed": False,
            "registry_version": self.registry["registry_version"],
            "registry_sha256": self.registry_sha256,
        }

    def _evaluate_figure_records(
        self, evidence: dict[str, Any], context: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Re-audit registered Figures and bind them to the active workflow Change Request."""
        figure_ids = evidence.get("verified_figure_record_ids")
        if (
            not isinstance(figure_ids, list)
            or not figure_ids
            or any(
                not isinstance(item, str)
                or not re.fullmatch(r"FIG-[A-Za-z0-9._-]+", item)
                for item in figure_ids
            )
            or len(figure_ids) != len(set(figure_ids))
        ):
            raise GateEvaluationError(
                "verified_figure_record_ids must be a non-empty array of unique Figure IDs"
            )

        from smaf.project.dependencies import DependencyGraph
        from smaf.project.records import verify_registered_manuscript_records

        request_id = context.get("request_id") if isinstance(context, dict) else None
        if not isinstance(request_id, str) or not re.fullmatch(r"CR-[A-Za-z0-9._-]+", request_id):
            raise GateEvaluationError(
                "immutable Figure record gate requires the active workflow Change Request ID"
            )
        event_root = self.project_root / "data" / "registry" / "manuscript_records" / "events"
        if event_root.is_symlink() or not event_root.is_dir():
            raise GateEvaluationError(
                "immutable Figure record gate requires a regular manuscript registration-event directory"
            )
        for figure_id in figure_ids:
            matches = []
            for event_path in sorted(event_root.glob("EVT-*.json")):
                if event_path.is_symlink():
                    raise GateEvaluationError(
                        f"Figure registration event must not be a symlink: {event_path.name}"
                    )
                try:
                    event = json.loads(event_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise GateEvaluationError(
                        f"cannot read Figure registration event {event_path.name}: {exc}"
                    ) from exc
                if (
                    isinstance(event, dict)
                    and event.get("event_type") == "figure_record_registered"
                    and event.get("record_id") == figure_id
                ):
                    matches.append(event)
            if len(matches) != 1 or matches[0].get("change_request_id") != request_id:
                raise GateEvaluationError(
                    f"Figure record {figure_id} is not registered under active Change Request {request_id}"
                )

        graph = DependencyGraph(self.project_root)
        node_records = {item["node_id"]: item for item in graph.list_nodes()}
        for figure_id in figure_ids:
            node = node_records.get(figure_id)
            if node is None or node.get("node_type") != "figure_table":
                raise GateEvaluationError(
                    f"Figure record gate references a missing or non-Figure dependency node: {figure_id}"
                )
        try:
            result = verify_registered_manuscript_records(
                self.project_root,
                node_records=node_records,
                relevant_node_ids=set(figure_ids),
                active_edges=graph.list_edges(),
            )
        except Exception as exc:
            raise GateEvaluationError(f"immutable Figure record audit failed: {exc}") from exc

        verified = result.get("figure_record_ids_verified", [])
        if not set(figure_ids).issubset(set(verified)):
            raise GateEvaluationError(
                f"immutable Figure record audit did not verify every requested Figure ID: {verified}"
            )
        required_checks = (
            "record_schemas_verified",
            "registration_events_verified",
            "evidence_source_hashes_verified",
        )
        failed_checks = [key for key in required_checks if result.get(key) is not True]
        if failed_checks:
            raise GateEvaluationError(
                f"immutable Figure record audit returned incomplete checks: {failed_checks}"
            )
        return {
            "verified_figure_record_ids": verified,
            "record_schemas_verified": True,
            "registration_events_verified": True,
            "evidence_source_hashes_verified": True,
            "figure_dependency_graph_reconciled": True,
            "active_change_request_binding_verified": True,
        }

    def _evaluate_docx_render_review(
        self, evidence: dict[str, Any], context: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Re-open and hash-check the optional PDF/page-image bundle against composed DOCX bytes."""
        reports = evidence.get("verified_render_review_reports")
        if (
            not isinstance(reports, list) or not reports
            or any(not isinstance(item, str) or not item for item in reports)
        ):
            raise GateEvaluationError("render review requires non-empty string report paths")
        if len(reports) != len(set(reports)):
            raise GateEvaluationError("render review report paths must be unique")
        allowed_triggers = {
            "author_request",
            "page_geometry_or_template_change",
            "figure_table_or_caption_change",
            "known_layout_defect",
            "final_layout_confirmation",
            "other_documented_layout_risk",
        }
        trigger_codes = evidence.get("trigger_codes")
        trigger_basis = evidence.get("trigger_basis")
        if (
            not isinstance(trigger_codes, list)
            or not trigger_codes
            or any(not isinstance(item, str) or item not in allowed_triggers for item in trigger_codes)
            or len(trigger_codes) != len(set(trigger_codes))
        ):
            raise GateEvaluationError(
                f"render review trigger_codes must be a non-empty unique subset of {sorted(allowed_triggers)}"
            )
        if (
            not isinstance(trigger_basis, str)
            or not trigger_basis.strip()
            or len(trigger_basis.strip()) > 2000
        ):
            raise GateEvaluationError("render review requires a non-empty trigger_basis of at most 2000 characters")

        events = context.get("workflow_events") if isinstance(context, dict) else None
        if not isinstance(events, list):
            raise GateEvaluationError("render review requires the workflow's prior composition event")
        composition_events = [
            item for item in events
            if isinstance(item, dict)
            and item.get("event_type") == "stage_completed"
            and item.get("stage_id") == "deterministic_docx_composition"
        ]
        if len(composition_events) != 1:
            raise GateEvaluationError(
                "render review requires exactly one completed DOCX composition/QC stage"
            )
        composition_evaluation = composition_events[0].get("gate_evaluation")
        source_refs = (
            composition_evaluation.get("verified_evidence_refs")
            if isinstance(composition_evaluation, dict) else None
        )
        if not isinstance(source_refs, list) or not source_refs:
            raise GateEvaluationError(
                "the composition gate did not record verified DOCX source references"
            )
        composed_docs: dict[str, str] = {}
        for item in source_refs:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("relative_path"), str)
                or not item["relative_path"].lower().endswith(".docx")
                or not isinstance(item.get("sha256"), str)
            ):
                raise GateEvaluationError("composition event has an invalid verified DOCX reference")
            composed_docs[item["relative_path"]] = item["sha256"]

        reviewed_sources: set[str] = set()
        verified_report_paths: list[str] = []
        total_pages = 0
        pages_by_report: dict[str, int] = {}
        for report_relative in reports:
            if (
                not isinstance(report_relative, str)
                or "\\" in report_relative
                or not report_relative.lower().endswith(".json")
            ):
                raise GateEvaluationError("render review reports must be project-relative JSON files")
            report_path = self._safe_project_path(report_relative, "render review report")
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise GateEvaluationError(
                    f"cannot read rendered-page report {report_relative}: {exc}"
                ) from exc
            if not isinstance(report, dict):
                raise GateEvaluationError(f"rendered-page report is not an object: {report_relative}")
            try:
                from smaf.project.records import _schema_root

                report_schema = json.loads(
                    (_schema_root() / "rendered_page_review.schema.json").read_text(encoding="utf-8")
                )
                jsonschema.Draft202012Validator(
                    report_schema,
                    format_checker=jsonschema.FormatChecker(),
                ).validate(report)
            except jsonschema.ValidationError as exc:
                location = ".".join(str(item) for item in exc.absolute_path) or "<root>"
                raise GateEvaluationError(
                    f"rendered-page report violates its canonical schema at {location}: {exc.message}"
                ) from exc
            except (OSError, ValueError) as exc:
                raise GateEvaluationError(f"cannot load rendered-page report schema: {exc}") from exc
            if (
                report.get("schema_version") != "1.0"
                or report.get("status") != "RENDERED_VISUAL_REVIEW_PENDING"
            ):
                raise GateEvaluationError(
                    f"rendered-page report has an unsupported schema or status: {report_relative}"
                )

            source = report.get("source_document")
            if not isinstance(source, dict):
                raise GateEvaluationError(f"rendered-page report has no source DOCX: {report_relative}")
            source_relative = source.get("relative_path")
            if (
                not isinstance(source_relative, str)
                or "\\" in source_relative
                or source_relative not in composed_docs
            ):
                raise GateEvaluationError(
                    f"rendered-page source DOCX was not approved by the composition stage: {source_relative}"
                )
            if source_relative in reviewed_sources:
                raise GateEvaluationError(f"DOCX was rendered more than once in this review stage: {source_relative}")
            source_path = self._safe_project_path(source_relative, "rendered source DOCX")
            source_hash = _sha256(source_path)
            if (
                source_hash != composed_docs[source_relative]
                or source_hash != source.get("sha256")
                or source_path.stat().st_size != source.get("size_bytes")
            ):
                raise GateEvaluationError(
                    f"render review is not bound to the exact composed DOCX bytes: {source_relative}"
                )
            reviewed_sources.add(source_relative)

            pdf = report.get("pdf")
            if not isinstance(pdf, dict):
                raise GateEvaluationError(f"rendered-page report has no PDF reference: {report_relative}")
            pdf_relative = pdf.get("relative_path")
            if (
                not isinstance(pdf_relative, str)
                or "\\" in pdf_relative
                or not pdf_relative.lower().endswith(".pdf")
            ):
                raise GateEvaluationError(f"rendered PDF path is invalid: {report_relative}")
            pdf_path = self._safe_project_path(pdf_relative, "rendered PDF")
            with pdf_path.open("rb") as stream:
                if stream.read(5) != b"%PDF-":
                    raise GateEvaluationError(f"rendered PDF signature is invalid: {pdf_relative}")
            if (
                _sha256(pdf_path) != pdf.get("sha256")
                or pdf_path.stat().st_size != pdf.get("size_bytes")
            ):
                raise GateEvaluationError(f"rendered PDF hash/size mismatch: {pdf_relative}")

            page_count = pdf.get("page_count")
            page_records = report.get("rendered_pages")
            if (
                type(page_count) is not int or not 1 <= page_count <= 250
                or not isinstance(page_records, list) or len(page_records) != page_count
            ):
                raise GateEvaluationError(f"rendered page count/manifest mismatch: {report_relative}")
            page_numbers = []
            page_paths: set[str] = set()
            for page in page_records:
                if not isinstance(page, dict):
                    raise GateEvaluationError(f"invalid page record in {report_relative}")
                number = page.get("page_number")
                relative = page.get("relative_path")
                if (
                    type(number) is not int or not isinstance(relative, str)
                    or "\\" in relative or not relative.lower().endswith(".png")
                ):
                    raise GateEvaluationError(f"invalid rendered page reference in {report_relative}")
                if relative in page_paths:
                    raise GateEvaluationError(f"rendered page image path is duplicated: {relative}")
                page_paths.add(relative)
                page_path = self._safe_project_path(relative, "rendered page image")
                with page_path.open("rb") as stream:
                    if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                        raise GateEvaluationError(f"rendered page is not a PNG: {relative}")
                if (
                    _sha256(page_path) != page.get("sha256")
                    or page_path.stat().st_size != page.get("size_bytes")
                ):
                    raise GateEvaluationError(f"rendered page hash/size mismatch: {relative}")
                page_numbers.append(number)
            if page_numbers != list(range(1, page_count + 1)):
                raise GateEvaluationError(f"rendered page numbers are missing, duplicated or unordered: {report_relative}")

            tools = report.get("render_tools")
            if (
                not isinstance(tools, dict)
                or any(
                    not isinstance(tools.get(name), str)
                    or not tools[name].strip()
                    or tools[name].strip().casefold() in {"unavailable", "version not reported"}
                    for name in ("libreoffice", "pdfinfo", "pdftoppm")
                )
                or type(tools.get("dpi")) is not int
                or not 72 <= tools["dpi"] <= 300
            ):
                raise GateEvaluationError(f"render tool versions/DPI are incomplete: {report_relative}")
            review = report.get("visual_review")
            if (
                not isinstance(review, dict)
                or review.get("status") != "PENDING"
                or review.get("automated_visual_verdict") is not False
            ):
                raise GateEvaluationError(
                    "render reports must preserve visual review as pending; automated rendering is not visual approval"
                )
            verified_report_paths.append(report_relative)
            pages_by_report[report_relative] = page_count
            total_pages += page_count

        return {
            "report_count": len(verified_report_paths),
            "report_paths": verified_report_paths,
            "source_docx_paths": sorted(reviewed_sources),
            "page_count": total_pages,
            "pages_by_report": pages_by_report,
            "trigger_codes": trigger_codes,
            "trigger_basis": trigger_basis.strip(),
            "pdf_and_page_image_hashes_verified": True,
            "rendered_pages_visual_approval": "PENDING",
            "automated_visual_verdict": False,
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
        if implementation == "evaluate_docx_render_review":
            details = self._evaluate_docx_render_review(evidence, context)
        elif implementation == "evaluate_figure_record":
            details = self._evaluate_figure_records(evidence, context)
        elif implementation == "evaluate_project_workspace":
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
