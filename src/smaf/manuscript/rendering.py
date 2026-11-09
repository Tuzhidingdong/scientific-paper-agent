"""Opt-in DOCX rendering and rendered-page bundle capture.

Rendering is deliberately separate from ordinary manuscript composition/QC.
A successful render creates a hash-bound PDF and page-image bundle; it does
not claim that the pages have been visually approved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPORT_SCHEMA_VERSION = "1.0"
RENDER_STAGE_ID = "optional_rendered_page_preflight"
RENDER_GATE_ID = "rendered_pages_are_generated_and_bound_to_exact_docx"
DEFAULT_DPI = 120
MAX_DPI = 300
MAX_PAGES = 250
RENDER_TRIGGER_CODES = (
    "author_request",
    "page_geometry_or_template_change",
    "figure_table_or_caption_change",
    "known_layout_defect",
    "final_layout_confirmation",
    "other_documented_layout_risk",
)


class RenderReviewError(RuntimeError):
    """An opt-in rendered-page bundle could not be safely generated."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative_path(root: Path, value: str, *, must_exist: bool) -> Path:
    supplied = Path(value)
    if not value or supplied.is_absolute() or ".." in supplied.parts or "\\" in value:
        raise RenderReviewError(f"expected a safe project-relative path: {value!r}")
    candidate = root.joinpath(*supplied.parts)
    cursor = root
    for part in supplied.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise RenderReviewError(f"render path must not traverse symlinks: {value}")
    try:
        resolved = candidate.resolve(strict=must_exist)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise RenderReviewError(f"render path is missing or outside project: {value}") from exc
    if must_exist and not resolved.is_file():
        raise RenderReviewError(f"render input is not a regular file: {value}")
    return resolved


def _run(command: list[str], *, timeout: int, label: str) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=timeout
        )
    except subprocess.TimeoutExpired as exc:
        raise RenderReviewError(f"{label} timed out after {timeout} seconds") from exc
    except OSError as exc:
        raise RenderReviewError(f"cannot execute {label}: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RenderReviewError(f"{label} failed (exit {result.returncode}): {detail[:1200]}")
    return result


def _version(executable: str, args: list[str], *, timeout: int) -> str:
    try:
        result = subprocess.run(
            [executable, *args], capture_output=True, text=True,
            check=False, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"
    if result.returncode != 0:
        return "unavailable"
    value = (result.stdout or result.stderr).strip().splitlines()
    return value[0][:240] if value else "unavailable"


def _create_output_directory(root: Path, relative: str) -> Path:
    if not relative:
        raise RenderReviewError("output directory must be project-relative")
    supplied = Path(relative)
    if supplied.is_absolute() or ".." in supplied.parts or "\\" in relative:
        raise RenderReviewError("output directory must be a safe project-relative path")
    target = root.joinpath(*supplied.parts)
    cursor = root
    for part in supplied.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise RenderReviewError("output directory must not traverse symlinks")
    if target.exists():
        if not target.is_dir() or any(target.iterdir()):
            raise FileExistsError(f"render output directory must be new or empty: {relative}")
    else:
        target.mkdir(parents=True, exist_ok=False)
    return target.resolve(strict=True)


def render_docx_to_pages(
    project_root: str | Path,
    document_relative_path: str,
    output_relative_directory: str,
    *,
    dpi: int = DEFAULT_DPI,
    timeout_seconds: int = 180,
) -> dict[str, Any]:
    """Render one DOCX into a PDF and one PNG per page, then write a hash-bound report."""
    root = Path(project_root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    if type(dpi) is not int or not 72 <= dpi <= MAX_DPI:
        raise ValueError(f"dpi must be an integer between 72 and {MAX_DPI}")
    if type(timeout_seconds) is not int or not 30 <= timeout_seconds <= 600:
        raise ValueError("timeout_seconds must be an integer between 30 and 600")

    document = _safe_relative_path(root, document_relative_path, must_exist=True)
    if document.suffix.lower() != ".docx":
        raise RenderReviewError("render review input must be a .docx file")
    source_size = document.stat().st_size
    source_hash = _sha256(document)

    tools = {
        "libreoffice": shutil.which("soffice") or shutil.which("libreoffice"),
        "pdfinfo": shutil.which("pdfinfo"),
        "pdftoppm": shutil.which("pdftoppm"),
    }
    missing = [name for name, path in tools.items() if path is None]
    if missing:
        raise RenderReviewError(
            "optional DOCX rendering tools are unavailable: "
            + ", ".join(missing)
            + ". Install/configure LibreOffice and Poppler only when this review is requested."
        )

    output_dir = _create_output_directory(root, output_relative_directory)
    with tempfile.TemporaryDirectory(prefix="smaf-docx-render-") as temporary:
        temp_root = Path(temporary)
        pdf_temp_dir = temp_root / "pdf"
        profile_dir = temp_root / "lo-profile"
        pdf_temp_dir.mkdir()
        profile_dir.mkdir()
        profile_uri = profile_dir.as_uri()
        _run(
            [
                tools["libreoffice"], "--headless",
                f"-env:UserInstallation={profile_uri}",
                "--convert-to", "pdf:writer_pdf_Export",
                "--outdir", str(pdf_temp_dir), str(document),
            ],
            timeout=timeout_seconds,
            label="LibreOffice DOCX-to-PDF conversion",
        )
        temporary_pdf = pdf_temp_dir / f"{document.stem}.pdf"
        if not temporary_pdf.is_file() or temporary_pdf.stat().st_size < 8:
            raise RenderReviewError("LibreOffice did not create a usable PDF")
        with temporary_pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise RenderReviewError("LibreOffice output does not have a valid PDF signature")

        info = _run(
            [tools["pdfinfo"], str(temporary_pdf)],
            timeout=timeout_seconds,
            label="Poppler PDF metadata inspection",
        )
        page_match = re.search(r"(?m)^Pages:\s*(\d+)\s*$", info.stdout)
        if not page_match:
            raise RenderReviewError("pdfinfo did not report a page count")
        page_count = int(page_match.group(1))
        if not 1 <= page_count <= MAX_PAGES:
            raise RenderReviewError(
                f"rendered page count {page_count} is outside the supported range 1–{MAX_PAGES}"
            )

        pdf_name = f"{document.stem}.pdf"
        pdf_path = output_dir / pdf_name
        shutil.copy2(temporary_pdf, pdf_path)
        pages_dir = output_dir / "pages"
        pages_dir.mkdir()
        page_prefix = temp_root / "page"
        _run(
            [
                tools["pdftoppm"], "-png", "-r", str(dpi),
                "-f", "1", "-l", str(page_count),
                str(temporary_pdf), str(page_prefix),
            ],
            timeout=timeout_seconds,
            label="Poppler PDF page rasterization",
        )
        rendered = sorted(
            temp_root.glob("page-*.png"),
            key=lambda item: int(re.search(r"-(\d+)\.png$", item.name).group(1)),
        )
        if len(rendered) != page_count:
            raise RenderReviewError(
                f"Poppler rendered {len(rendered)} page images; PDF reports {page_count} pages"
            )

        page_records = []
        for number, temporary_page in enumerate(rendered, 1):
            with temporary_page.open("rb") as stream:
                if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise RenderReviewError(f"rendered page {number} is not a valid PNG")
            if temporary_page.stat().st_size < 256:
                raise RenderReviewError(f"rendered page {number} is unexpectedly small")
            relative_page = f"{Path(output_relative_directory).as_posix().rstrip('/')}/pages/page-{number:04d}.png"
            final_page = root / relative_page
            shutil.copy2(temporary_page, final_page)
            page_records.append({
                "page_number": number,
                "relative_path": relative_page,
                "size_bytes": final_page.stat().st_size,
                "sha256": _sha256(final_page),
            })

    if document.stat().st_size != source_size or _sha256(document) != source_hash:
        raise RenderReviewError("source DOCX changed during rendered-page review")

    relative_pdf = f"{Path(output_relative_directory).as_posix().rstrip('/')}/{pdf_name}"
    relative_report = f"{Path(output_relative_directory).as_posix().rstrip('/')}/render_review.json"
    final_pdf = root / relative_pdf
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "status": "RENDERED_VISUAL_REVIEW_PENDING",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_document": {
            "relative_path": document_relative_path,
            "size_bytes": source_size,
            "sha256": source_hash,
        },
        "pdf": {
            "relative_path": relative_pdf,
            "size_bytes": final_pdf.stat().st_size,
            "sha256": _sha256(final_pdf),
            "page_count": len(page_records),
        },
        "rendered_pages": page_records,
        "render_tools": {
            "libreoffice": _version(tools["libreoffice"], ["--version"], timeout=timeout_seconds),
            "pdfinfo": _version(tools["pdfinfo"], ["-v"], timeout=timeout_seconds),
            "pdftoppm": _version(tools["pdftoppm"], ["-v"], timeout=timeout_seconds),
            "dpi": dpi,
        },
        "visual_review": {
            "status": "PENDING",
            "automated_visual_verdict": False,
            "instruction": (
                "Open the rendered page images and inspect pagination, clipping, "
                "wrapping, tables, figures, equations and blank pages. Rendering alone "
                "does not constitute visual approval."
            ),
        },
    }
    report_path = root / relative_report
    with report_path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        stream.flush()
        import os
        os.fsync(stream.fileno())
    return {
        "report_relative_path": relative_report,
        "pdf_relative_path": relative_pdf,
        "page_count": len(page_records),
        "status": report["status"],
        "source_sha256": source_hash,
    }


def render_review_main() -> int:
    parser = argparse.ArgumentParser(
        description="Opt-in DOCX rendering to a hash-bound PDF and page-image review bundle."
    )
    parser.add_argument("--project-root", required=True, type=Path)
    parser.add_argument("--request-id", required=True)
    parser.add_argument(
        "--document", action="append", required=True,
        help="Project-relative DOCX path. Repeat for multiple documents.",
    )
    parser.add_argument("--output-dir", required=True, help="New project-relative output directory.")
    parser.add_argument(
        "--trigger", action="append", choices=RENDER_TRIGGER_CODES, required=True,
        help="Why rendered-page review was scheduled. Repeat for multiple grounded triggers.",
    )
    parser.add_argument(
        "--trigger-basis", required=True,
        help="Task-specific explanation (maximum 2000 characters) for scheduling rendered-page review.",
    )
    parser.add_argument("--dpi", type=int, default=DEFAULT_DPI)
    parser.add_argument("--timeout-seconds", type=int, default=180)
    args = parser.parse_args()

    from smaf.runtime.workflow import WorkflowError, WorkflowManager

    try:
        manager = WorkflowManager(args.project_root)
        status = manager.status(args.request_id)
        stage = status.get("current_stage")
        if (
            not isinstance(stage, dict)
            or stage.get("id") != RENDER_STAGE_ID
            or stage.get("actor") != "python"
            or stage.get("mode") != "deterministic"
        ):
            raise WorkflowError(
                f"render review is not the current authorized workflow stage; "
                f"current stage is {stage.get('id') if isinstance(stage, dict) else None!r}"
            )
        if not args.trigger_basis.strip() or len(args.trigger_basis.strip()) > 2000:
            raise ValueError("--trigger-basis must contain 1–2000 non-whitespace characters")
        reports = []
        project_root = Path(args.project_root).expanduser().resolve()
        output_root = Path(args.output_dir)
        render_batch_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        seen_documents: set[str] = set()
        for document_relative in args.document:
            normalized_document = document_relative.replace(chr(92), "/")
            source = _safe_relative_path(
                project_root,
                normalized_document,
                must_exist=True,
            )
            source_relative = source.relative_to(project_root).as_posix()
            if source_relative in seen_documents:
                raise ValueError(f"duplicate DOCX in render request: {source_relative}")
            seen_documents.add(source_relative)
            document_hash = _sha256(source)[:10]
            directory = (
                output_root / render_batch_id / f"{source.stem}-{document_hash}"
            ).as_posix()
            receipt = render_docx_to_pages(
                project_root, source_relative, directory,
                dpi=args.dpi, timeout_seconds=args.timeout_seconds,
            )
            reports.append(receipt["report_relative_path"])


        manager.complete_internal_stage(
            args.request_id,
            stage_id=RENDER_STAGE_ID,
            actor="python",
            gate=RENDER_GATE_ID,
            evidence={
                "verified_render_review_reports": reports,
                "trigger_codes": sorted(set(args.trigger)),
                "trigger_basis": args.trigger_basis.strip(),
            },
        )
        print(json.dumps({
            "request_id": args.request_id,
            "rendered_document_count": len(reports),
            "reports": reports,
            "workflow_status": manager.status(args.request_id)["status"],
            "visual_review_status": "PENDING",
            "trigger_codes": sorted(set(args.trigger)),
            "trigger_basis": args.trigger_basis.strip(),
        }, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, RenderReviewError, WorkflowError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(render_review_main())
