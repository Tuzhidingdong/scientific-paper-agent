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

ALLOWED_COMMANDS = {
    "info", "check", "preview", "trace", "table", "scans", "spectrum",
    "analyze", "export", "batch", "summarize", "compare", "report",
}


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

    source = Path(path).expanduser()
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
