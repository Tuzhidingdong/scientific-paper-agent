"""Safe, optional subprocess wrapper for the OpenReadout CLI.

No MCP server or network call is started here. The wrapper never uses a shell
and returns the tool's JSON payload plus exit code for caller-side handling.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Sequence

ALLOWED_COMMANDS = {"info", "check", "preview", "trace", "table", "scans", "spectrum"}


class OpenReadoutUnavailable(RuntimeError):
    """Raised when the optional OpenReadout executable is not available."""


def run_openreadout(
    path: str | Path,
    *,
    action: str = "info",
    extra_args: Sequence[str] = (),
    strict: bool = False,
    timeout_seconds: int = 120,
    executable: str | None = None,
) -> dict[str, Any]:
    """Run one OpenReadout CLI action and return parsed JSON and process metadata.

    Non-zero exit codes are returned, not hidden. Callers must inspect them:
    OpenReadout uses distinct codes for usage, unknown format, corruption and
    unsupported features. The strict flag is only attached to info/check.
    """
    if action not in ALLOWED_COMMANDS:
        raise ValueError(f"unsupported OpenReadout action: {action}")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if strict and action not in {"info", "check"}:
        raise ValueError("--strict is supported by this wrapper only for info/check")

    binary = executable or shutil.which("openreadout") or shutil.which("openreadout.exe")
    if not binary:
        raise OpenReadoutUnavailable(
            "OpenReadout is optional and was not found on PATH; see docs/third_party_tools_audit.md"
        )

    source = Path(path).expanduser().resolve()
    if not source.exists():
        raise FileNotFoundError(source)

    args = [binary, action, str(source)]
    args.extend(str(item) for item in extra_args)
    if strict:
        args.append("--strict")
    args.append("--json")

    completed = subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        check=False,
        shell=False,
    )
    try:
        payload = json.loads(completed.stdout) if completed.stdout.strip() else None
        parse_error = None
    except json.JSONDecodeError as exc:
        payload = None
        parse_error = str(exc)

    return {
        "command": args,
        "returncode": completed.returncode,
        "ok": completed.returncode == 0 and isinstance(payload, dict) and payload.get("ok", True) is not False,
        "payload": payload,
        "stdout": completed.stdout if payload is None else None,
        "stderr": completed.stderr,
        "json_parse_error": parse_error,
    }



def run_openreadout_batch(
    paths: Sequence[str | Path],
    *,
    action: str = "info",
    extra_args: Sequence[str] = (),
    strict: bool = False,
    timeout_seconds: int = 600,
    executable: str | None = None,
) -> dict[str, Any]:
    """Run one OpenReadout action over many files using its JSONL batch mode.

    Each input file yields one JSON envelope. Non-zero process status and
    per-file errors are preserved. This function does not create an LLM call.
    """
    if action not in ALLOWED_COMMANDS:
        raise ValueError(f"unsupported OpenReadout action: {action}")
    if not paths:
        raise ValueError("at least one input path is required")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    if strict and action not in {"info", "check"}:
        raise ValueError("--strict is supported by this wrapper only for info/check")

    binary = executable or shutil.which("openreadout") or shutil.which("openreadout.exe")
    if not binary:
        raise OpenReadoutUnavailable(
            "OpenReadout is optional and was not found on PATH; see docs/third_party_tools_audit.md"
        )

    resolved_paths: list[str] = []
    for supplied in paths:
        source = Path(supplied).expanduser().resolve()
        if not source.exists():
            raise FileNotFoundError(source)
        resolved_paths.append(str(source))

    args = [binary, action, *resolved_paths]
    args.extend(str(item) for item in extra_args)
    if strict:
        args.append("--strict")
    args.append("--jsonl")

    completed = subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_seconds,
        check=False,
        shell=False,
    )

    payloads: list[dict[str, Any]] = []
    parse_errors: list[str] = []
    for line_number, line in enumerate(completed.stdout.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError("JSONL row must be an object")
            payloads.append(value)
        except (json.JSONDecodeError, ValueError) as exc:
            parse_errors.append(f"line {line_number}: {exc}")

    per_file_ok = all(item.get("ok", True) is not False for item in payloads)
    ok = completed.returncode == 0 and bool(payloads) and per_file_ok and not parse_errors
    return {
        "command": args,
        "returncode": completed.returncode,
        "ok": ok,
        "payloads": payloads,
        "parse_errors": parse_errors,
        "stdout": completed.stdout if parse_errors or not payloads else None,
        "stderr": completed.stderr,
        "requested_files": len(resolved_paths),
        "reported_files": len(payloads),
    }
