"""Low-overhead filesystem handoff between Antigravity and OpenCode/Workers.

The bridge is a task/result protocol, not a scheduler. The existing Worker
Manager remains responsible for launching and waiting on model workers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from smaf.project.blueprint import BlueprintManager, WRITING_TASK_TYPES
from smaf.project.state import ProjectState, _read_json, _write_json_new

PROTOCOL_VERSION = "1.0"
TARGETS = {"opencode", "worker_a", "worker_b", "worker_c"}
OUTPUT_KINDS = {
    "data", "analysis", "figure", "table", "blueprint", "manuscript_content",
    "review_report", "compliance_report", "script", "log", "other",
}
MAX_BRIEF_CHARS = 10_000
RECOMMENDED_BRIEF_CHARS = 2_000
MAX_OBJECTIVE_CHARS = 1_000
MAX_SUMMARY_CHARS = 4_000
MAX_INPUT_FILES = 50
MAX_TOTAL_INPUT_BYTES = 10 * 1024 * 1024 * 1024
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"HND-{stamp}-{uuid.uuid4().hex[:8]}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_file(root: Path, supplied: str | Path) -> Path:
    candidate = Path(supplied).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"file must be inside the project root: {supplied}") from exc
    if candidate.is_symlink() or not resolved.is_file():
        raise ValueError(f"expected a regular, non-symlink project file: {supplied}")
    return resolved


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _parse_output(value: str) -> tuple[str, str]:
    if "=" not in value:
        return "other", value
    kind, path = value.split("=", 1)
    if kind not in OUTPUT_KINDS or not path:
        raise ValueError(f"output must be KIND=PROJECT_RELATIVE_PATH: {value!r}")
    return kind, path


class SMAFBridge:
    """Create immutable task contracts and verify immutable worker results."""

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).expanduser().resolve()
        if not self.project_root.is_dir():
            raise NotADirectoryError(self.project_root)
        self.state = ProjectState(self.project_root)
        self.requests_root = self.project_root / "tasks" / "handoffs" / "requests"
        self.results_root = self.project_root / "tasks" / "handoffs" / "results"

    def _handoff_path(self, handoff_id: str) -> Path:
        if not isinstance(handoff_id, str) or not handoff_id.startswith("HND-") or not SAFE_ID.fullmatch(handoff_id):
            raise ValueError(f"invalid handoff identifier: {handoff_id!r}")
        return self.requests_root / f"{handoff_id}.json"

    def _load_handoff(self, handoff_id: str) -> dict[str, Any]:
        path = self._handoff_path(handoff_id)
        if not path.is_file():
            raise FileNotFoundError(f"unknown handoff: {handoff_id}")
        return _read_json(path)

    def prepare(
        self,
        *,
        request_id: str,
        target: str,
        objective: str,
        execution_lane: str | None = None,
        brief: str | None = None,
        brief_file: str | Path | None = None,
        input_files: Iterable[str | Path] = (),
        artifact_ids: Iterable[str] = (),
        dependency_node_ids: Iterable[str] = (),
        expected_outputs: Iterable[str] = (),
        acceptance_criteria: Iterable[str] = (),
        constraints: Iterable[str] = (),
        handoff_id: str | None = None,
    ) -> dict[str, Any]:
        if target not in TARGETS:
            raise ValueError(f"unsupported target: {target}")
        if execution_lane is None:
            execution_lane = "deterministic_local" if target == "opencode" else "model_worker"
        allowed_lanes = {"deterministic_local", "direct_agent"} if target == "opencode" else {"model_worker"}
        if execution_lane not in allowed_lanes:
            raise ValueError(f"execution lane {execution_lane!r} is not valid for target {target!r}")
        if not objective or not objective.strip():
            raise ValueError("objective must not be empty")
        if len(objective) > MAX_OBJECTIVE_CHARS:
            raise ValueError(f"objective exceeds {MAX_OBJECTIVE_CHARS} characters; move details to the brief or referenced files")
        if brief is not None and brief_file is not None:
            raise ValueError("provide brief or brief_file, not both")
        if brief_file is not None:
            brief_path = _safe_file(self.project_root, brief_file)
            with brief_path.open("r", encoding="utf-8") as stream:
                brief = stream.read(MAX_BRIEF_CHARS + 1)
        if brief is None:
            # The original wording remains available in the Change Request record.
            # Do not duplicate the full user prompt into every worker handoff.
            brief = ""
        if len(brief) > MAX_BRIEF_CHARS:
            raise ValueError(
                f"brief has {len(brief)} characters; limit is {MAX_BRIEF_CHARS}. "
                "Pass concise task context and reference source files instead."
            )

        request = self.state.get_change_request(request_id)
        if request["status"] not in {"pending", "in_progress"}:
            raise ValueError(
                f"cannot dispatch a {request['status']} Change Request; create a new request for follow-up"
            )

        approved_blueprint = None
        blueprint_required = request.get("execution_policy", {}).get("blueprint_policy", "required") == "required"
        if target == "worker_a" and request["task_type"] in WRITING_TASK_TYPES and blueprint_required:
            approved_blueprint = BlueprintManager(self.project_root).require_approved()

        refs: list[dict[str, Any]] = []
        seen: set[str] = set()
        total_bytes = 0
        selected_asset = request.get("scope", {}).get("selected_source_asset")
        handoff_inputs = list(input_files)
        if selected_asset:
            pinned_path = _safe_file(self.project_root, selected_asset["relative_path"])
            if _sha256(pinned_path) != selected_asset["sha256"]:
                raise ValueError(
                    "selected source asset changed after Change Request creation; "
                    "create a new Change Request or explicitly reselect the source."
                )
            handoff_inputs.append(selected_asset["relative_path"])
        for supplied in handoff_inputs:
            path = _safe_file(self.project_root, supplied)
            relative = _relative(self.project_root, path)
            if relative in seen:
                continue
            if len(refs) >= MAX_INPUT_FILES:
                raise ValueError(f"more than {MAX_INPUT_FILES} distinct input files; split the operation into bounded batches")
            size = path.stat().st_size
            if total_bytes + size > MAX_TOTAL_INPUT_BYTES:
                raise ValueError(
                    f"input files would exceed {MAX_TOTAL_INPUT_BYTES} referenced bytes; "
                    "split the operation into bounded batches"
                )
            seen.add(relative)
            total_bytes += size
            refs.append({
                "relative_path": relative,
                "file_name": path.name,
                "size_bytes": size,
                "sha256": _sha256(path),
            })
        if len(refs) > MAX_INPUT_FILES:
            raise ValueError(f"{len(refs)} input files exceeds the per-handoff limit ({MAX_INPUT_FILES})")
        if total_bytes > MAX_TOTAL_INPUT_BYTES:
            raise ValueError(
                f"input files total {total_bytes} bytes; limit is {MAX_TOTAL_INPUT_BYTES}. "
                "Split the operation into bounded batches."
            )

        handoff_id = handoff_id or _new_id()
        handoff_path = self._handoff_path(handoff_id)
        if handoff_path.exists():
            raise FileExistsError(f"handoff already exists: {handoff_id}")

        if target == "opencode":
            scheduler_owner = "none" if execution_lane == "deterministic_local" else "direct_opencode"
        else:
            scheduler_owner = "existing_worker_manager"
        packet: dict[str, Any] = {
            "protocol_version": PROTOCOL_VERSION,
            "handoff_id": handoff_id,
            "created_at": _now(),
            "request_id": request_id,
            "change_request_record_path": f"tasks/change_requests/records/{request_id}.json",
            "target": target,
            "execution_lane": execution_lane,
            "objective": objective.strip(),
            "brief": brief,
            "scope": request["scope"],
            "template_scope": (
                request.get("execution_policy", {}).get("template_scope", "task_minimum")
            ),
            "artifact_ids": sorted(set(artifact_ids) | set(request["scope"].get("artifact_ids", []))),
            "dependency_node_ids": sorted(set(dependency_node_ids)),
            "input_files": refs,
            "expected_outputs": list(expected_outputs) or list(request.get("expected_outputs", [])),
            "acceptance_criteria": list(acceptance_criteria),
            "constraints": list(constraints) or list(request.get("constraints", [])),
            "manuscript_blueprint": (
                {
                    "blueprint_id": approved_blueprint["blueprint_id"],
                    "blueprint_version": approved_blueprint["blueprint_version"],
                    "record_path": (
                        f"plans/blueprints/records/{approved_blueprint['blueprint_id']}.json"
                    ),
                }
                if approved_blueprint else None
            ),
            "communication_policy": {
                "transport": "project_filesystem",
                "include_chat_history": False,
                "inline_file_contents": False,
                "file_transfer": "path_size_sha256_reference_only",
                "max_brief_chars": MAX_BRIEF_CHARS,
                "recommended_brief_chars": RECOMMENDED_BRIEF_CHARS,
                "max_input_files": MAX_INPUT_FILES,
                "max_total_input_bytes": MAX_TOTAL_INPUT_BYTES,
                "result_summary_max_chars": MAX_SUMMARY_CHARS,
                "batch_related_operations": True,
                "status_polling": False,
                "acknowledgement_round_trips": 0,
            },
            "routing": {
                "model_call_required": execution_lane != "deterministic_local",
                "worker_manager_required": execution_lane == "model_worker",
                "scheduler_owner": scheduler_owner,
            },
            "packet_metrics": {
                "input_file_count": len(refs),
                "referenced_input_bytes": total_bytes,
                "brief_chars": len(brief),
            },
        }
        _write_json_new(handoff_path, packet)
        packet_bytes = handoff_path.stat().st_size
        return {
            "handoff_id": handoff_id,
            "request_id": request_id,
            "target": target,
            "execution_lane": execution_lane,
            "handoff_path": _relative(self.project_root, handoff_path),
            "input_file_count": len(refs),
            "referenced_input_bytes": total_bytes,
            "brief_chars": len(brief),
            "contract_bytes": packet_bytes,
            "model_call_required": execution_lane != "deterministic_local",
        }

    def inspect(self, handoff_id: str) -> dict[str, Any]:
        packet = self._load_handoff(handoff_id)
        return {
            "handoff_id": packet["handoff_id"],
            "request_id": packet["request_id"],
            "change_request_record_path": packet["change_request_record_path"],
            "target": packet["target"],
            "execution_lane": packet["execution_lane"],
            "objective": packet["objective"],
            "brief": packet["brief"],
            "scope": packet["scope"],
            "template_scope": packet.get("template_scope", "task_minimum"),
            "artifact_ids": packet["artifact_ids"],
            "dependency_node_ids": packet["dependency_node_ids"],
            "input_files": packet["input_files"],
            "expected_outputs": packet["expected_outputs"],
            "acceptance_criteria": packet["acceptance_criteria"],
            "constraints": packet["constraints"],
            "manuscript_blueprint": packet.get("manuscript_blueprint"),
            "communication_policy": packet["communication_policy"],
        }

    @staticmethod
    def _validate_output_kind(target: str, kind: str) -> None:
        if target == "opencode" and kind in {"manuscript_content", "review_report", "compliance_report"}:
            raise PermissionError("OpenCode lane cannot return manuscript or reviewer content")
        if target == "worker_b" and kind not in {"review_report", "other"}:
            raise PermissionError("Worker B may return review_report or other outputs only")
        if target == "worker_c" and kind not in {"compliance_report", "other"}:
            raise PermissionError("Worker C may return compliance_report or other outputs only")
        if kind == "blueprint" and target != "worker_a":
            raise PermissionError("only Worker A may return a manuscript blueprint proposal")

    def complete(
        self,
        *,
        handoff_id: str,
        status: str,
        summary: str,
        output_files: Iterable[str] = (),
        changed_node_ids: Iterable[str] = (),
        stale_node_ids: Iterable[str] = (),
        open_items: Iterable[str] = (),
        model_name: str | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cache_read_tokens: int | None = None,
        cache_write_tokens: int | None = None,
        duration_ms: int | None = None,
        files_processed: int | None = None,
    ) -> dict[str, Any]:
        packet = self._load_handoff(handoff_id)
        if status not in {"completed", "blocked", "failed"}:
            raise ValueError(f"unsupported result status: {status}")
        if not summary or not summary.strip():
            raise ValueError("summary must not be empty")
        if len(summary) > MAX_SUMMARY_CHARS:
            raise ValueError(
                f"summary has {len(summary)} characters; limit is {MAX_SUMMARY_CHARS}. "
                "Keep the return message concise and put details in output files."
            )

        request = self.state.get_change_request(packet["request_id"])
        outputs: list[dict[str, Any]] = []
        seen_outputs: set[str] = set()
        for supplied in output_files:
            kind, raw_path = _parse_output(supplied)
            self._validate_output_kind(packet["target"], kind)
            if (
                packet["target"] == "worker_a"
                and request["task_type"] == "manuscript_blueprint"
                and kind == "manuscript_content"
            ):
                raise PermissionError(
                    "a manuscript_blueprint task is planning-only and cannot return manuscript_content"
                )
            path = _safe_file(self.project_root, raw_path)
            relative = _relative(self.project_root, path)
            if relative in seen_outputs:
                continue
            seen_outputs.add(relative)
            outputs.append({
                "kind": kind,
                "relative_path": relative,
                "file_name": path.name,
                "size_bytes": path.stat().st_size,
                "sha256": _sha256(path),
            })

        result_path = self.results_root / f"{handoff_id}.json"
        if result_path.exists():
            raise FileExistsError(f"result already recorded for handoff: {handoff_id}")

        if (input_tokens is None) != (output_tokens is None):
            raise ValueError("input_tokens and output_tokens must be supplied together")
        token_values = (input_tokens, output_tokens, cache_read_tokens, cache_write_tokens)
        if any(value is not None and value < 0 for value in token_values):
            raise ValueError("token usage values must be non-negative")
        if duration_ms is not None and duration_ms < 0:
            raise ValueError("duration_ms must be non-negative")
        if files_processed is not None and files_processed < 0:
            raise ValueError("files_processed must be non-negative")
        if packet["execution_lane"] == "deterministic_local" and any(
            value is not None for value in (model_name, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens)
        ):
            raise ValueError("the deterministic local lane must not report model token usage")

        result: dict[str, Any] = {
            "protocol_version": PROTOCOL_VERSION,
            "handoff_id": handoff_id,
            "request_id": packet["request_id"],
            "worker": packet["target"],
            "execution_lane": packet["execution_lane"],
            "completed_at": _now(),
            "status": status,
            "summary": summary.strip(),
            "output_files": outputs,
            "changed_node_ids": sorted(set(changed_node_ids)),
            "stale_node_ids": sorted(set(stale_node_ids)),
            "open_items": list(open_items),
        }
        usage = {}
        if model_name is not None:
            usage["model_name"] = model_name
        if input_tokens is not None:
            usage["input_tokens"] = input_tokens
        if output_tokens is not None:
            usage["output_tokens"] = output_tokens
        if cache_read_tokens is not None:
            usage["cache_read_tokens"] = cache_read_tokens
        if cache_write_tokens is not None:
            usage["cache_write_tokens"] = cache_write_tokens
        if usage:
            result["model_usage"] = usage
        metrics = {}
        if duration_ms is not None:
            metrics["duration_ms"] = duration_ms
        if files_processed is not None:
            metrics["files_processed"] = files_processed
        if metrics:
            result["execution_metrics"] = metrics

        _write_json_new(result_path, result)
        return {
            "handoff_id": handoff_id,
            "result_path": _relative(self.project_root, result_path),
            "status": status,
            "output_file_count": len(outputs),
            "summary_chars": len(summary),
        }

    def collect(self, handoff_id: str) -> dict[str, Any]:
        packet = self._load_handoff(handoff_id)
        result_path = self.results_root / f"{handoff_id}.json"
        if not result_path.is_file():
            raise FileNotFoundError(f"worker result not found for handoff: {handoff_id}")
        result = _read_json(result_path)
        if result.get("protocol_version") != PROTOCOL_VERSION:
            raise ValueError("worker result protocol version mismatch")
        if result.get("handoff_id") != packet["handoff_id"]:
            raise ValueError("worker result handoff_id mismatch")
        if result.get("request_id") != packet["request_id"]:
            raise ValueError("worker result request_id mismatch")
        if result.get("worker") != packet["target"]:
            raise ValueError("worker result role does not match the handoff target")
        if packet["target"] == "worker_a":
            request = self.state.get_change_request(packet["request_id"])
            blueprint_required = request.get("execution_policy", {}).get("blueprint_policy", "required") == "required"
            if request["task_type"] in WRITING_TASK_TYPES and blueprint_required:
                current_blueprint = BlueprintManager(self.project_root).require_approved()
                packet_blueprint = packet.get("manuscript_blueprint") or {}
                if current_blueprint["blueprint_id"] != packet_blueprint.get("blueprint_id"):
                    raise ValueError(
                        "the approved manuscript blueprint changed after handoff; "
                        "do not integrate this result against a different blueprint"
                    )
        if result.get("execution_lane") != packet["execution_lane"]:
            raise ValueError("worker result execution lane does not match the handoff")
        if result.get("status") not in {"completed", "blocked", "failed"}:
            raise ValueError("worker result has an unsupported status")
        if not isinstance(result.get("summary"), str) or not result["summary"].strip():
            raise ValueError("worker result summary must not be empty")
        if len(result.get("summary", "")) > MAX_SUMMARY_CHARS:
            raise ValueError("worker result summary exceeds the protocol limit")

        usage = result.get("model_usage", {})
        has_input_tokens = "input_tokens" in usage
        has_output_tokens = "output_tokens" in usage
        if has_input_tokens != has_output_tokens:
            raise ValueError("worker result must provide input_tokens and output_tokens together")
        if any(
            value < 0 for key, value in usage.items()
            if key.endswith("_tokens") and isinstance(value, (int, float))
        ):
            raise ValueError("worker result token usage must be non-negative")
        if packet["execution_lane"] == "deterministic_local" and usage:
            raise ValueError("deterministic local result must not report model token usage")
        metrics = result.get("execution_metrics", {})
        if any(value < 0 for value in metrics.values() if isinstance(value, (int, float))):
            raise ValueError("worker result execution metrics must be non-negative")
        verified_outputs = []
        seen_outputs: set[str] = set()
        for output in result.get("output_files", []):
            self._validate_output_kind(packet["target"], output["kind"])
            if output["relative_path"] in seen_outputs:
                raise ValueError("worker result contains duplicate output paths")
            seen_outputs.add(output["relative_path"])
            path = _safe_file(self.project_root, output["relative_path"])
            actual_size = path.stat().st_size
            actual_hash = _sha256(path)
            if actual_size != output["size_bytes"] or actual_hash != output["sha256"]:
                raise IOError(f"worker output changed after result creation: {output['relative_path']}")
            verified_outputs.append(output["relative_path"])
        return {
            **result,
            "verification": {
                "handoff_matches": True,
                "worker_role_matches": True,
                "output_files_verified": len(verified_outputs),
                "verified_output_paths": verified_outputs,
                "ready_for_antigravity_integration": result["status"] == "completed",
            },
        }


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Low-overhead filesystem handoff between Antigravity and OpenCode/Workers."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="Create one immutable task packet for a worker.")
    prepare.add_argument("--project-root", required=True, type=Path)
    prepare.add_argument("--request-id", required=True)
    prepare.add_argument("--target", required=True, choices=sorted(TARGETS))
    prepare.add_argument(
        "--execution-lane",
        choices=["deterministic_local", "direct_agent", "model_worker"],
        help="Defaults to deterministic_local for OpenCode and model_worker for Worker A/B/C.",
    )
    prepare.add_argument("--objective", required=True)
    prepare.add_argument("--brief")
    prepare.add_argument("--brief-file")
    prepare.add_argument("--input-file", action="append", default=[])
    prepare.add_argument("--artifact-id", action="append", default=[])
    prepare.add_argument("--dependency-node-id", action="append", default=[])
    prepare.add_argument("--expect", action="append", default=[])
    prepare.add_argument("--acceptance", action="append", default=[])
    prepare.add_argument("--constraint", action="append", default=[])
    prepare.add_argument("--handoff-id")

    inspect = sub.add_parser("inspect", help="Read a prepared contract.")
    inspect.add_argument("--project-root", required=True, type=Path)
    inspect.add_argument("--handoff-id", required=True)

    complete = sub.add_parser("complete", help="Write one immutable worker result.")
    complete.add_argument("--project-root", required=True, type=Path)
    complete.add_argument("--handoff-id", required=True)
    complete.add_argument("--status", required=True, choices=["completed", "blocked", "failed"])
    complete.add_argument("--summary", required=True)
    complete.add_argument("--output", action="append", default=[], help="KIND=PROJECT_RELATIVE_PATH")
    complete.add_argument("--changed-node-id", action="append", default=[])
    complete.add_argument("--stale-node-id", action="append", default=[])
    complete.add_argument("--open-item", action="append", default=[])
    complete.add_argument("--model-name")
    complete.add_argument("--input-tokens", type=int)
    complete.add_argument("--output-tokens", type=int)
    complete.add_argument("--cache-read-tokens", type=int)
    complete.add_argument("--cache-write-tokens", type=int)
    complete.add_argument("--duration-ms", type=int)
    complete.add_argument("--files-processed", type=int)

    collect = sub.add_parser("collect", help="Verify and collect the worker result.")
    collect.add_argument("--project-root", required=True, type=Path)
    collect.add_argument("--handoff-id", required=True)

    args = parser.parse_args()
    bridge = SMAFBridge(args.project_root)
    if args.command == "prepare":
        result = bridge.prepare(
            request_id=args.request_id,
            target=args.target,
            objective=args.objective,
            execution_lane=args.execution_lane,
            brief=args.brief,
            brief_file=args.brief_file,
            input_files=args.input_file,
            artifact_ids=args.artifact_id,
            dependency_node_ids=args.dependency_node_id,
            expected_outputs=args.expect,
            acceptance_criteria=args.acceptance,
            constraints=args.constraint,
            handoff_id=args.handoff_id,
        )
    elif args.command == "inspect":
        result = bridge.inspect(args.handoff_id)
    elif args.command == "complete":
        if args.input_tokens is not None and args.input_tokens < 0:
            parser.error("--input-tokens must be non-negative")
        if args.output_tokens is not None and args.output_tokens < 0:
            parser.error("--output-tokens must be non-negative")
        result = bridge.complete(
            handoff_id=args.handoff_id,
            status=args.status,
            summary=args.summary,
            output_files=args.output,
            changed_node_ids=args.changed_node_id,
            stale_node_ids=args.stale_node_id,
            open_items=args.open_item,
            model_name=args.model_name,
            input_tokens=args.input_tokens,
            output_tokens=args.output_tokens,
            cache_read_tokens=args.cache_read_tokens,
            cache_write_tokens=args.cache_write_tokens,
            duration_ms=args.duration_ms,
            files_processed=args.files_processed,
        )
    else:
        result = bridge.collect(args.handoff_id)
    _print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
