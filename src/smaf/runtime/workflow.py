"""Deterministic, append-only workflow state machine for SMAF Change Requests.

This module enforces the registered task route. It is not a Worker Manager and
never starts model workers. Worker stages are dispatched by SMAFBridge and are
completed only after the immutable result is collected and verified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import socket
import sysconfig
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import yaml

from smaf.project.state import TASK_TYPES, ProjectState, _read_json
from smaf.runtime.gates import GateEvaluationError, GateEvaluatorRegistry

SAFE_ID = re.compile(r"^CR-[A-Za-z0-9._-]+$")
INTERNAL_ACTORS = {"runtime_bridge", "python"}
MANUAL_ACTORS = {"antigravity", "author"}
HANDOFF_TARGETS = {"opencode", "worker_a", "worker_b", "worker_c"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_new_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())


def _safe_evidence_file(project_root: Path, supplied: str | Path) -> dict[str, Any]:
    candidate = Path(supplied).expanduser()
    if not candidate.is_absolute():
        candidate = project_root / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(f"workflow evidence must be inside the project root: {supplied}") from exc
    if candidate.is_symlink() or not resolved.is_file():
        raise ValueError(f"workflow evidence must be a regular, non-symlink file: {supplied}")
    return {
        "relative_path": resolved.relative_to(project_root).as_posix(),
        "size_bytes": resolved.stat().st_size,
        "sha256": _sha256_file(resolved),
    }


def _registry_path() -> Path:
    """Locate the canonical repository registry or its wheel data-file install."""
    source_root = Path(__file__).resolve().parents[3]
    source_candidate = source_root / "architecture" / "task_workflow_registry.yaml"
    if source_candidate.is_file():
        return source_candidate
    installed_candidate = (
        Path(sysconfig.get_path("data")) / "share" / "smaf" / "architecture"
        / "task_workflow_registry.yaml"
    )
    if installed_candidate.is_file():
        return installed_candidate
    raise FileNotFoundError(
        "The SMAF task workflow registry is unavailable. Install the complete SMAF "
        "distribution or run from a source checkout containing architecture/task_workflow_registry.yaml."
    )


class WorkflowError(RuntimeError):
    """A registered workflow stage cannot be started or advanced."""


class WorkflowManager:
    """Create and advance immutable workflow runs for one project."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.project_state = ProjectState(self.project_root)
        self.registry_path = _registry_path()
        self.registry_bytes = self.registry_path.read_bytes()
        self.registry_sha256 = _sha256_bytes(self.registry_bytes)
        try:
            self.registry = yaml.safe_load(self.registry_bytes)
        except yaml.YAMLError as exc:
            raise WorkflowError(f"cannot parse canonical task workflow registry: {exc}") from exc
        self.gate_evaluators = GateEvaluatorRegistry(self.project_root)
        self._validate_registry()
        self.root = self.project_root / "state" / "workflows"
        self.records_root = self.root / "records"
        self.events_root = self.root / "events"
        self.locks_root = self.root / "locks"

    def _validate_registry(self) -> None:
        if not isinstance(self.registry, dict):
            raise WorkflowError("task workflow registry must be a YAML object")
        if self.registry.get("authority") != "design_time_static":
            raise WorkflowError("workflow registry is not marked as a design-time authority")
        routes = self.registry.get("task_routes")
        workflows = self.registry.get("workflows")
        if not isinstance(routes, dict) or not isinstance(workflows, list):
            raise WorkflowError("workflow registry is missing task_routes or workflows")
        workflow_ids = [item.get("id") for item in workflows if isinstance(item, dict)]
        if len(workflow_ids) != len(set(workflow_ids)):
            raise WorkflowError("workflow registry contains duplicate workflow IDs")
        workflow_map = {item["id"]: item for item in workflows}
        declared_types = set(self.registry.get("change_request_types", []))
        if set(routes) != declared_types or declared_types != TASK_TYPES:
            raise WorkflowError(
                "workflow routes, registry task types and Python TASK_TYPES must match exactly"
            )
        valid_modes = {
            "antigravity": {"control"},
            "author": {"author"},
            "runtime_bridge": {"deterministic"},
            "python": {"deterministic"},
            "worker_a": {"agent"},
            "worker_b": {"agent"},
            "worker_c": {"agent"},
            "opencode": {"deterministic", "agent"},
        }
        for task_type, workflow_id in routes.items():
            if workflow_id not in workflow_map:
                raise WorkflowError(f"task type {task_type!r} references unknown workflow {workflow_id!r}")
            stages = workflow_map[workflow_id].get("stages")
            if not isinstance(stages, list) or not stages:
                raise WorkflowError(f"workflow {workflow_id!r} has no executable stages")
            stage_ids = [stage.get("id") for stage in stages if isinstance(stage, dict)]
            if len(stage_ids) != len(stages) or len(stage_ids) != len(set(stage_ids)):
                raise WorkflowError(f"workflow {workflow_id!r} has missing or duplicate stage IDs")
            for stage in stages:
                if stage.get("actor") not in {
                    "antigravity", "opencode", "worker_a", "worker_b", "worker_c",
                    "author", "runtime_bridge", "python",
                }:
                    raise WorkflowError(
                        f"workflow {workflow_id!r} has unsupported actor {stage.get('actor')!r}"
                    )
                actor = stage["actor"]
                mode = stage.get("mode")
                if mode not in {"control", "deterministic", "agent", "author"}:
                    raise WorkflowError(
                        f"workflow {workflow_id!r} has unsupported mode {mode!r}"
                    )
                if mode not in valid_modes[actor]:
                    raise WorkflowError(
                        f"workflow {workflow_id!r} stage {stage.get('id')!r} has invalid "
                        f"actor/mode pair {actor}/{mode}"
                    )
                required = stage.get("required")
                if type(required) is not bool:
                    raise WorkflowError(
                        f"workflow {workflow_id!r} stage {stage.get('id')!r} requires boolean 'required'"
                    )
                condition = stage.get("when")
                if required is False and (not isinstance(condition, str) or not condition.strip()):
                    raise WorkflowError(
                        f"workflow {workflow_id!r} optional stage {stage.get('id')!r} "
                        "must declare a non-empty 'when' condition"
                    )
                if required is True and condition:
                    raise WorkflowError(
                        f"workflow {workflow_id!r} mandatory stage {stage.get('id')!r} "
                        "must not declare an optional-stage 'when' condition"
                    )
                if not isinstance(stage.get("gate"), str) or not stage["gate"].strip():
                    raise WorkflowError(f"workflow {workflow_id!r} stage {stage.get('id')!r} has no gate")
        try:
            self.gate_evaluators.validate_workflow_registry(workflows)
        except GateEvaluationError as exc:
            raise WorkflowError(str(exc)) from exc

    def _record_path(self, request_id: str) -> Path:
        if not SAFE_ID.fullmatch(request_id):
            raise ValueError(f"invalid Change Request ID: {request_id!r}")
        return self.records_root / f"{request_id}.json"

    def _events_dir(self, request_id: str) -> Path:
        if not SAFE_ID.fullmatch(request_id):
            raise ValueError(f"invalid Change Request ID: {request_id!r}")
        return self.events_root / request_id

    @contextmanager
    def _locked(self, request_id: str) -> Iterator[None]:
        """Acquire an OS-managed exclusive lock for one Change Request.

        The lock file is persistent diagnostic metadata, not the lock itself.
        The operating system releases the advisory/byte-range lock when the
        owning process exits or is terminated, so a stale file cannot strand a
        workflow. Never unlink the file: doing so could let two processes lock
        different inodes under the same path.
        """
        self.locks_root.mkdir(parents=True, exist_ok=True)
        if self.locks_root.is_symlink():
            raise WorkflowError("workflow lock directory must not be a symbolic link")
        lock_path = self.locks_root / f"{request_id}.lock"
        if lock_path.is_symlink():
            raise WorkflowError(f"workflow lock path must not be a symbolic link: {lock_path}")

        descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        acquired = False
        try:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(descriptor, 0, os.SEEK_SET)
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
            except OSError as exc:
                raise WorkflowError(
                    f"workflow {request_id} is locked by another process or the filesystem "
                    "does not support the required OS file-lock operation"
                ) from exc

            metadata = {
                "schema_version": 1,
                "request_id": request_id,
                "pid": os.getpid(),
                "hostname": socket.gethostname(),
                "acquired_at": _now(),
                "lock_backend": "windows_byte_range" if os.name == "nt" else "posix_flock",
            }
            payload = (json.dumps(metadata, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
            os.ftruncate(descriptor, 0)
            os.lseek(descriptor, 0, os.SEEK_SET)
            view = memoryview(payload)
            while view:
                written = os.write(descriptor, view)
                view = view[written:]
            os.fsync(descriptor)
            yield
        finally:
            try:
                if acquired:
                    if os.name == "nt":
                        import msvcrt

                        os.lseek(descriptor, 0, os.SEEK_SET)
                        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)

    def _load_events_unlocked(self, request_id: str) -> list[dict[str, Any]]:
        folder = self._events_dir(request_id)
        if not folder.is_dir():
            return []
        paths = sorted(folder.glob("[0-9][0-9][0-9][0-9]-*.json"))
        return [_read_json(path) for path in paths]

    def _state_unlocked(self, request_id: str) -> dict[str, Any]:
        record_path = self._record_path(request_id)
        if not record_path.is_file():
            raise FileNotFoundError(f"workflow run not started for Change Request {request_id}")
        record = _read_json(record_path)
        pinned_evaluator_hash = record.get("gate_evaluator_registry_sha256")
        if pinned_evaluator_hash and pinned_evaluator_hash != self.gate_evaluators.registry_sha256:
            raise WorkflowError(
                "gate evaluator registry hash differs from the immutable workflow-run snapshot; "
                "do not continue with changed gate semantics"
            )
        events = self._load_events_unlocked(request_id)
        states = {stage["id"]: "pending" for stage in record["stages"]}
        active_handoffs: dict[str, str] = {}
        event_by_handoff: dict[str, dict[str, Any]] = {}
        gate_evaluation_by_stage: dict[str, dict[str, Any]] = {}
        for event in events:
            kind = event.get("event_type")
            # Only terminal collection events make a handoff idempotently complete.
            # stage_dispatched is a reservation, not a collected result.
            if event.get("handoff_id") and kind in {
                "stage_completed", "stage_blocked", "stage_failed"
            }:
                event_by_handoff[event["handoff_id"]] = event
            stage_id = event.get("stage_id")
            if stage_id in states:
                if kind in {"stage_completed", "stage_blocked", "stage_failed"} and isinstance(event.get("gate_evaluation"), dict):
                    gate_evaluation_by_stage[stage_id] = event["gate_evaluation"]
                if kind == "stage_dispatched":
                    states[stage_id] = "in_progress"
                    active_handoffs[stage_id] = event["handoff_id"]
                elif kind == "stage_completed":
                    states[stage_id] = "completed"
                    active_handoffs.pop(stage_id, None)
                elif kind == "stage_skipped":
                    states[stage_id] = "skipped"
                elif kind in {"stage_blocked", "stage_failed"}:
                    states[stage_id] = "blocked" if kind == "stage_blocked" else "failed"
                elif kind == "stage_resumed":
                    states[stage_id] = "pending"
                    active_handoffs.pop(stage_id, None)
        current_stage = next(
            (stage for stage in record["stages"] if states[stage["id"]] not in {"completed", "skipped"}),
            None,
        )
        if current_stage is None:
            run_status = "completed"
        elif states[current_stage["id"]] in {"blocked", "failed"}:
            run_status = states[current_stage["id"]]
        else:
            run_status = "in_progress"
        stage_records = []
        for index, stage in enumerate(record["stages"]):
            stage_records.append({
                **stage,
                "index": index,
                "status": states[stage["id"]],
                "active_handoff_id": active_handoffs.get(stage["id"]),
                "gate_evaluation": gate_evaluation_by_stage.get(stage["id"]),
            })
        return {
            "record": record,
            "events": events,
            "states": states,
            "stage_records": stage_records,
            "current_stage": next(
                (item for item in stage_records if item["status"] not in {"completed", "skipped"}),
                None,
            ),
            "status": run_status,
            "event_by_handoff": event_by_handoff,
        }

    def start(self, request_id: str) -> dict[str, Any]:
        request = self.project_state.get_change_request(request_id)
        if request.get("status") not in {"pending", "in_progress"}:
            raise WorkflowError(
                f"cannot start workflow for a Change Request in status {request.get('status')!r}"
            )
        workflow_id = self.registry["task_routes"].get(request["task_type"])
        if not workflow_id:
            raise WorkflowError(
                f"task type {request['task_type']!r} has no registered workflow; block instead of dispatching"
            )
        workflow = next(item for item in self.registry["workflows"] if item["id"] == workflow_id)
        record_path = self._record_path(request_id)
        with self._locked(request_id):
            if record_path.exists():
                existing = _read_json(record_path)
                if existing.get("task_type") != request["task_type"]:
                    raise WorkflowError("workflow run task type differs from its immutable Change Request")
                return self._status_unlocked(request_id)
            record = {
                "workflow_run_id": f"WFR-{request_id[3:]}",
                "request_id": request_id,
                "task_type": request["task_type"],
                "workflow_id": workflow_id,
                "workflow_registry_version": self.registry["registry_version"],
                "workflow_registry_sha256": self.registry_sha256,
                "gate_evaluator_registry_version": self.gate_evaluators.registry["registry_version"],
                "gate_evaluator_registry_sha256": self.gate_evaluators.registry_sha256,
                "workflow_source": "architecture/task_workflow_registry.yaml",
                "created_at": _now(),
                "stages": [dict(stage) for stage in workflow["stages"]],
            }
            _write_new_json(record_path, record)
            self._append_event_unlocked(
                request_id,
                {
                    "event_type": "workflow_started",
                    "actor": "workflow_gateway",
                    "reason": "Created from the canonical design-time workflow registry.",
                    "workflow_registry_sha256": self.registry_sha256,
                },
            )
            return self._status_unlocked(request_id)

    def _append_event_unlocked(self, request_id: str, event: dict[str, Any]) -> dict[str, Any]:
        folder = self._events_dir(request_id)
        folder.mkdir(parents=True, exist_ok=True)
        existing = sorted(folder.glob("[0-9][0-9][0-9][0-9]-*.json"))
        sequence = len(existing) + 1
        event_id = uuid.uuid4().hex
        payload = {
            "event_id": f"WFE-{event_id}",
            "sequence": sequence,
            "request_id": request_id,
            "recorded_at": _now(),
            **event,
        }
        _write_new_json(folder / f"{sequence:04d}-{event_id}.json", payload)
        return payload

    def _status_unlocked(self, request_id: str) -> dict[str, Any]:
        state = self._state_unlocked(request_id)
        worker_execution_events = [
            event for event in state["events"]
            if event.get("event_type") == "worker_execution_recorded"
        ]
        worker_usage: dict[str, Any] = {}
        for field in (
            "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"
        ):
            values = [
                event["token_usage"].get(field)
                for event in worker_execution_events
                if isinstance(event.get("token_usage"), dict)
                and event["token_usage"].get(field) is not None
            ]
            worker_usage[field] = {
                "total": sum(values) if values else None,
                "reported_jobs": len(values),
            }
        worker_execution_summary = {
            "jobs": len(worker_execution_events),
            "host_execution_states": {
                execution_state: sum(
                    1 for event in worker_execution_events
                    if event.get("execution_state") == execution_state
                )
                for execution_state in ("completed", "failed", "cancelled")
            },
            "token_usage": worker_usage,
            "cache_counters_separate_from_input_output": True,
        }
        return {
            "workflow_run_id": state["record"]["workflow_run_id"],
            "request_id": request_id,
            "task_type": state["record"]["task_type"],
            "workflow_id": state["record"]["workflow_id"],
            "workflow_registry_version": state["record"]["workflow_registry_version"],
            "workflow_registry_sha256": state["record"]["workflow_registry_sha256"],
            "gate_evaluator_registry_version": state["record"].get("gate_evaluator_registry_version"),
            "gate_evaluator_registry_sha256": state["record"].get("gate_evaluator_registry_sha256"),
            "status": state["status"],
            "current_stage": state["current_stage"],
            "stages": state["stage_records"],
            "event_count": len(state["events"]),
            "worker_execution_summary": worker_execution_summary,
            "record_path": self._record_path(request_id).relative_to(self.project_root).as_posix(),
        }

    def status(self, request_id: str) -> dict[str, Any]:
        with self._locked(request_id):
            return self._status_unlocked(request_id)

    def _require_current(self, state: dict[str, Any], stage_id: str) -> dict[str, Any]:
        current = state["current_stage"]
        if current is None:
            raise WorkflowError("workflow is already complete")
        if current["id"] != stage_id:
            raise WorkflowError(
                f"cannot change stage {stage_id!r}; current stage is {current['id']!r} "
                f"({current['actor']}/{current['mode']})"
            )
        return current

    def complete_manual_stage(
        self,
        request_id: str,
        *,
        stage_id: str,
        actor: str,
        reason: str,
        evidence_file: str | Path | None = None,
    ) -> dict[str, Any]:
        if actor not in MANUAL_ACTORS:
            raise WorkflowError("manual stage completion is allowed only for antigravity or author stages")
        if not reason or not reason.strip():
            raise ValueError("a non-empty stage completion reason is required")
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            stage = self._require_current(state, stage_id)
            if stage["actor"] != actor:
                raise WorkflowError(
                    f"stage {stage_id!r} belongs to actor {stage['actor']!r}, not {actor!r}"
                )
            if stage["mode"] not in {"control", "author"}:
                raise WorkflowError("this stage is completed only by its registered runtime/worker route")
            if stage["status"] != "pending":
                raise WorkflowError(f"stage {stage_id!r} is {stage['status']}, not pending")
            evidence_meta = None
            gate_evaluation = None
            gate_evidence = None
            if evidence_file is not None:
                evidence_path = Path(evidence_file).expanduser()
                if not evidence_path.is_absolute():
                    evidence_path = self.project_root / evidence_path
                evidence_meta = _safe_evidence_file(self.project_root, evidence_path)
                try:
                    gate_evidence = _read_json(evidence_path)
                except (OSError, ValueError) as exc:
                    raise WorkflowError(f"cannot read structured gate evidence: {exc}") from exc
            if state["record"].get("gate_evaluator_registry_sha256"):
                if gate_evidence is None:
                    raise WorkflowError(
                        "manual stage completion requires a structured gate-evidence JSON file"
                    )
                try:
                    gate_evaluation = self.gate_evaluators.evaluate_manual(
                        stage,
                        gate_evidence,
                        context={"request_id": request_id, "workflow_events": state["events"]},
                    )
                except GateEvaluationError as exc:
                    raise WorkflowError(str(exc)) from exc
                accepted = gate_evaluation["accepted"]
                if accepted and gate_evaluation.get("evaluator_id") == "evaluate_dependency_reconciliation":
                    reconciliation = gate_evaluation.get("change_request_update")
                    if not isinstance(reconciliation, dict):
                        raise WorkflowError("dependency reconciliation evaluator returned no Change Request update")
                    try:
                        self.project_state.record_dependency_reconciliation(
                            request_id,
                            reason=reason.strip(),
                            **reconciliation,
                        )
                    except (OSError, ValueError) as exc:
                        raise WorkflowError(f"cannot append dependency reconciliation to Change Request: {exc}") from exc
            else:
                # Compatibility for immutable workflow runs created before the evaluator registry.
                accepted = True
                gate_evaluation = {
                    "evaluator_id": "legacy_protocol_compatibility",
                    "evaluator_profile": "legacy",
                    "outcome": "LEGACY_ACCEPTED",
                    "accepted": True,
                    "scientific_validity_assessed": False,
                    "note": "Legacy workflow snapshot predates structured gate-evidence enforcement.",
                }
            self._append_event_unlocked(
                request_id,
                {
                    "event_type": "stage_completed" if accepted else "stage_blocked",
                    "stage_id": stage_id,
                    "actor": actor,
                    "reason": reason.strip(),
                    "evidence_file": evidence_meta,
                    "evidence_note_only": evidence_meta is None,
                    "gate_evidence": gate_evidence,
                    "gate_evaluation": gate_evaluation,
                },
            )
            return self._status_unlocked(request_id)

    def skip_optional_stage(
        self,
        request_id: str,
        *,
        stage_id: str,
        reason: str,
        evidence_file: str | Path | None = None,
        condition_false: bool = False,
    ) -> dict[str, Any]:
        if not condition_false:
            raise WorkflowError("optional-stage skipping requires an explicit --condition-false decision")
        if not reason or not reason.strip():
            raise ValueError("a non-empty skip reason is required")
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            stage = self._require_current(state, stage_id)
            if stage.get("required") is not False or not stage.get("when"):
                raise WorkflowError("only a conditional stage with required=false may be skipped")
            if stage["status"] != "pending":
                raise WorkflowError(f"stage {stage_id!r} is {stage['status']}, not pending")
            if evidence_file is None:
                raise WorkflowError(
                    "conditional stage skipping requires structured condition evidence; "
                    "a reason and --condition-false flag alone are insufficient"
                )
            try:
                evidence = _safe_evidence_file(self.project_root, evidence_file)
            except (OSError, ValueError) as exc:
                raise WorkflowError(f"cannot verify structured condition evidence: {exc}") from exc
            evidence_path = self.project_root / evidence["relative_path"]
            try:
                evaluation = json.loads(evidence_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise WorkflowError(f"cannot read structured condition evidence: {exc}") from exc
            if not isinstance(evaluation, dict):
                raise WorkflowError("condition evidence must be a JSON object")
            required_keys = {"condition_id", "condition_result", "evaluated_by", "basis"}
            allowed_keys = required_keys | {"source_refs"}
            if required_keys - set(evaluation) or set(evaluation) - allowed_keys:
                raise WorkflowError(
                    "condition evidence must contain condition_id, condition_result, evaluated_by, "
                    "basis and optional source_refs only"
                )
            if evaluation.get("condition_result") is not False:
                raise WorkflowError("condition evidence must explicitly record condition_result=false")
            if evaluation.get("evaluated_by") != "antigravity":
                raise WorkflowError("only the registered orchestrator may record a conditional skip decision")
            if not isinstance(evaluation.get("basis"), str) or not evaluation["basis"].strip():
                raise WorkflowError("condition evidence requires a non-empty decision basis")
            if stage["when"] != evaluation.get("condition_id"):
                raise WorkflowError(
                    "condition evidence does not match the exact condition registered for this stage"
                )
            source_refs = evaluation.get("source_refs", [])
            if not isinstance(source_refs, list):
                raise WorkflowError("condition evidence source_refs must be an array")
            verified_refs = []
            for ref in source_refs:
                if (
                    not isinstance(ref, dict)
                    or set(ref) != {"relative_path", "sha256"}
                    or not isinstance(ref.get("relative_path"), str)
                    or not re.fullmatch(r"[a-f0-9]{64}", str(ref.get("sha256", "")))
                ):
                    raise WorkflowError("each condition source_ref requires relative_path and SHA-256")
                try:
                    verified = _safe_evidence_file(self.project_root, ref["relative_path"])
                except (OSError, ValueError) as exc:
                    raise WorkflowError(
                        f"cannot verify condition source reference {ref.get('relative_path')!r}: {exc}"
                    ) from exc
                if verified["sha256"] != ref["sha256"]:
                    raise WorkflowError(
                        f"condition source reference hash does not match: {ref['relative_path']}"
                    )
                verified_refs.append(verified)
            self._append_event_unlocked(
                request_id,
                {
                    "event_type": "stage_skipped",
                    "stage_id": stage_id,
                    "actor": "antigravity",
                    "condition": stage["when"],
                    "condition_result": False,
                    "condition_evaluation": {
                        "evaluated_by": "antigravity",
                        "basis": evaluation["basis"].strip(),
                        "source_refs": verified_refs,
                    },
                    "reason": reason.strip(),
                    "evidence_file": evidence,
                },
            )
            return self._status_unlocked(request_id)

    def _handoff_actor(self, target: str, lane: str) -> tuple[str, str]:
        if target not in HANDOFF_TARGETS:
            raise WorkflowError(f"unsupported workflow handoff target: {target!r}")
        if target == "opencode":
            expected_mode = "deterministic" if lane == "deterministic_local" else "agent"
            if lane not in {"deterministic_local", "direct_agent"}:
                raise WorkflowError(f"unsupported OpenCode workflow lane: {lane!r}")
            return "opencode", expected_mode
        if lane != "model_worker":
            raise WorkflowError("Worker A/B/C workflow stages require model_worker execution lane")
        return target, "agent"

    def authorize_handoff(
        self, request_id: str, *, target: str, execution_lane: str
    ) -> dict[str, Any]:
        actor, mode = self._handoff_actor(target, execution_lane)
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            stage = state["current_stage"]
            if stage is None:
                raise WorkflowError("workflow is complete; no additional handoff is allowed")
            if stage["status"] != "pending":
                raise WorkflowError(
                    f"workflow stage {stage['id']!r} is {stage['status']}; "
                    "a parallel or duplicate handoff is not allowed"
                )
            if stage["actor"] != actor or stage["mode"] != mode:
                raise WorkflowError(
                    f"WORKFLOW_GATE: current stage {stage['id']!r} requires "
                    f"{stage['actor']}/{stage['mode']}; requested {target}/{execution_lane}. "
                    "Complete the current control stage, use the registered target/lane, or record "
                    "a valid conditional skip. Do not bypass the workflow."
                )
            return {
                "workflow_run_id": state["record"]["workflow_run_id"],
                "workflow_id": state["record"]["workflow_id"],
                "workflow_registry_version": state["record"]["workflow_registry_version"],
                "workflow_registry_sha256": state["record"]["workflow_registry_sha256"],
                "stage_id": stage["id"],
                "stage_index": stage["index"],
                "stage_actor": stage["actor"],
                "stage_mode": stage["mode"],
                "stage_gate": stage["gate"],
            }

    def reserve_handoff(
        self, request_id: str, *, workflow_context: dict[str, Any], handoff_id: str, target: str, lane: str
    ) -> None:
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            stage = self._require_current(state, workflow_context["stage_id"])
            actor, mode = self._handoff_actor(target, lane)
            if actor != stage["actor"] or mode != stage["mode"]:
                raise WorkflowError("workflow stage actor/lane changed after authorization")
            if stage["status"] != "pending":
                raise WorkflowError(f"workflow stage {stage['id']!r} is not pending")
            self._append_event_unlocked(
                request_id,
                {
                    "event_type": "stage_dispatched",
                    "stage_id": stage["id"],
                    "actor": actor,
                    "mode": mode,
                    "handoff_id": handoff_id,
                    "workflow_registry_sha256": state["record"]["workflow_registry_sha256"],
                },
            )

    def cancel_handoff_reservation(self, request_id: str, *, stage_id: str, handoff_id: str, reason: str) -> None:
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            stage = self._require_current(state, stage_id)
            if stage["status"] != "in_progress" or stage.get("active_handoff_id") != handoff_id:
                return
            self._append_event_unlocked(
                request_id,
                {
                    "event_type": "stage_resumed",
                    "stage_id": stage_id,
                    "actor": "workflow_gateway",
                    "reason": reason,
                    "cancelled_handoff_id": handoff_id,
                },
            )

    def assert_handoff_current(
        self, request_id: str, *, stage_id: str, handoff_id: str
    ) -> None:
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            stage = self._require_current(state, stage_id)
            if stage["status"] != "in_progress" or stage.get("active_handoff_id") != handoff_id:
                raise WorkflowError(
                    f"handoff {handoff_id} is not the active reservation for workflow stage {stage_id}"
                )

    def complete_handoff_stage(
        self,
        request_id: str,
        *,
        stage_id: str,
        handoff_id: str,
        actor: str,
        result_status: str,
        result_path: str,
        result_sha256: str,
        gate_evidence: dict[str, Any] | None = None,
        verified_outputs: list[dict[str, Any]] | None = None,
        machine_context: dict[str, Any] | None = None,
        enforce_gate_evidence: bool = True,
    ) -> dict[str, Any]:
        if result_status not in {"completed", "blocked", "failed"}:
            raise ValueError(f"unsupported handoff status: {result_status}")
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            # Collection is idempotent for the same immutable handoff.
            prior = state["event_by_handoff"].get(handoff_id)
            if prior:
                return self._status_unlocked(request_id)
            stage = self._require_current(state, stage_id)
            if stage["status"] != "in_progress" or stage.get("active_handoff_id") != handoff_id:
                raise WorkflowError("collected result does not match the active workflow-stage reservation")
            if stage["actor"] != actor:
                raise WorkflowError("collected Worker role does not own the active workflow stage")
            gate_evaluation = None
            final_status = result_status
            if result_status == "completed" and enforce_gate_evidence:
                try:
                    _, evaluator_profile = self.gate_evaluators.definition(stage["gate"])
                    if evaluator_profile["kind"] == "machine":
                        gate_evaluation = self.gate_evaluators.evaluate_machine(
                            stage, {}, context=machine_context or {
                                "verified_outputs": verified_outputs or []
                            }
                        )
                    else:
                        gate_evaluation = self.gate_evaluators.evaluate_worker_evidence(
                            stage, gate_evidence, verified_outputs or []
                        )
                except GateEvaluationError as exc:
                    raise WorkflowError(str(exc)) from exc
                if not gate_evaluation["accepted"]:
                    final_status = "failed" if gate_evaluation["outcome"] == "FAIL" else "blocked"
            elif result_status == "completed":
                gate_evaluation = {
                    "evaluator_id": "legacy_protocol_compatibility",
                    "evaluator_profile": "legacy",
                    "outcome": "LEGACY_ACCEPTED",
                    "accepted": True,
                    "scientific_validity_assessed": False,
                    "note": "Protocol 1.1 handoffs remain readable; gate-evidence enforcement applies to protocol 1.2.",
                }
            event_type = "stage_completed" if final_status == "completed" else (
                "stage_blocked" if final_status == "blocked" else "stage_failed"
            )
            self._append_event_unlocked(
                request_id,
                {
                    "event_type": event_type,
                    "stage_id": stage_id,
                    "actor": actor,
                    "handoff_id": handoff_id,
                    "result_status": result_status,
                    "result_path": result_path,
                    "result_sha256": result_sha256,
                    "gate_evidence": gate_evidence,
                    "gate_evaluation": gate_evaluation,
                },
            )
            return self._status_unlocked(request_id)

    def complete_internal_stage(
        self,
        request_id: str,
        *,
        stage_id: str,
        actor: str,
        gate: str,
        evidence: dict[str, Any],
    ) -> dict[str, Any]:
        if actor not in INTERNAL_ACTORS:
            raise WorkflowError("only runtime_bridge or python may complete an internal workflow stage")
        if not isinstance(evidence, dict) or not evidence:
            raise WorkflowError("internal stage completion requires machine-verifiable evidence")
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            stage = self._require_current(state, stage_id)
            if stage["actor"] != actor or stage["gate"] != gate:
                raise WorkflowError("internal completion does not match the registered actor and gate")
            if stage["status"] != "pending":
                raise WorkflowError(f"internal stage {stage_id!r} is not pending")
            try:
                gate_evaluation = self.gate_evaluators.evaluate_machine(
                    stage,
                    evidence,
                    context={
                        "request_id": request_id,
                        "workflow_events": state["events"],
                    },
                )
            except GateEvaluationError as exc:
                raise WorkflowError(str(exc)) from exc
            self._append_event_unlocked(
                request_id,
                {
                    "event_type": "stage_completed",
                    "stage_id": stage_id,
                    "actor": actor,
                    "gate": gate,
                    "evidence": evidence,
                    "gate_evaluation": gate_evaluation,
                },
            )
            return self._status_unlocked(request_id)

    def resume(
        self, request_id: str, *, reason: str, abandon_inflight: bool = False
    ) -> dict[str, Any]:
        if not reason or not reason.strip():
            raise ValueError("a non-empty resume reason is required")
        with self._locked(request_id):
            state = self._state_unlocked(request_id)
            stage = state["current_stage"]
            if stage is None:
                raise WorkflowError("completed workflow cannot be resumed")
            if stage["status"] in {"blocked", "failed"}:
                pass
            elif stage["status"] == "in_progress" and abandon_inflight:
                pass
            else:
                raise WorkflowError(
                    f"stage {stage['id']!r} is {stage['status']}; only blocked/failed stages "
                    "or an explicitly abandoned in-flight handoff may be resumed"
                )
            self._append_event_unlocked(
                request_id,
                {
                    "event_type": "stage_resumed",
                    "stage_id": stage["id"],
                    "actor": "antigravity",
                    "reason": reason.strip(),
                    "abandoned_handoff_id": stage.get("active_handoff_id"),
                },
            )
            return self._status_unlocked(request_id)


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspect and advance the predefined SMAF workflow for one Change Request."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("start", "Create the immutable workflow run from the canonical task registry."),
        ("status", "Show current stage, stage history and workflow state."),
    ):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("--project-root", required=True, type=Path)
        command.add_argument("--request-id", required=True)

    complete = sub.add_parser("complete-stage", help="Record completion of the current Antigravity/author stage.")
    complete.add_argument("--project-root", required=True, type=Path)
    complete.add_argument("--request-id", required=True)
    complete.add_argument("--stage-id", required=True)
    complete.add_argument("--actor", required=True, choices=sorted(MANUAL_ACTORS))
    complete.add_argument("--reason", required=True)
    complete.add_argument("--evidence-file", help="Structured JSON gate evidence matching schemas/gate_evidence.schema.json; required for new workflow runs.")

    internal = sub.add_parser(
        "complete-internal-stage",
        help="Run the registered deterministic evaluator for a pending Python/Bridge stage.",
    )
    internal.add_argument("--project-root", required=True, type=Path)
    internal.add_argument("--request-id", required=True)
    internal.add_argument("--stage-id", required=True)
    internal.add_argument("--actor", required=True, choices=sorted(INTERNAL_ACTORS))
    internal.add_argument("--gate", required=True)
    internal.add_argument("--evidence-file", required=True, type=Path)

    skip = sub.add_parser("skip-stage", help="Skip one conditional stage only after recording that its condition is false.")
    skip.add_argument("--project-root", required=True, type=Path)
    skip.add_argument("--request-id", required=True)
    skip.add_argument("--stage-id", required=True)
    skip.add_argument("--reason", required=True)
    skip.add_argument("--condition-false", action="store_true")
    skip.add_argument("--evidence-file", required=True)

    resume = sub.add_parser("resume", help="Reopen a blocked/failed stage or abandon an in-flight handoff explicitly.")
    resume.add_argument("--project-root", required=True, type=Path)
    resume.add_argument("--request-id", required=True)
    resume.add_argument("--reason", required=True)
    resume.add_argument("--abandon-inflight", action="store_true")

    args = parser.parse_args()
    manager = WorkflowManager(args.project_root)
    if args.command == "start":
        result = manager.start(args.request_id)
    elif args.command == "status":
        result = manager.status(args.request_id)
    elif args.command == "complete-internal-stage":
        try:
            evidence = json.loads(args.evidence_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise WorkflowError(f"cannot read internal-stage evidence JSON: {exc}") from exc
        if not isinstance(evidence, dict):
            raise WorkflowError("internal-stage evidence must be a JSON object")
        result = manager.complete_internal_stage(
            args.request_id,
            stage_id=args.stage_id,
            actor=args.actor,
            gate=args.gate,
            evidence=evidence,
        )
    elif args.command == "complete-stage":
        result = manager.complete_manual_stage(
            args.request_id, stage_id=args.stage_id, actor=args.actor,
            reason=args.reason, evidence_file=args.evidence_file,
        )
    elif args.command == "skip-stage":
        result = manager.skip_optional_stage(
            args.request_id, stage_id=args.stage_id, reason=args.reason,
            evidence_file=args.evidence_file, condition_false=args.condition_false,
        )
    else:
        result = manager.resume(
            args.request_id, reason=args.reason, abandon_inflight=args.abandon_inflight
        )
    _print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
