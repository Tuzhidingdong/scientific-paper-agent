"""Fail-closed one-command manuscript delivery gate."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Sequence

from smaf.contract_audit import audit_figure_table_contract
from smaf.editorial_gates import (
    audit_docx, bibliography_closure_gate, citation_coverage_gate, citation_order_monotonic_gate,
    citation_superscript_report, cjk_character_gate, deprecated_registry_gate,
    equation_numbering_report, find_code_scientific_notation, heading_structure_gate,
    methods_citation_completeness_gate, phi_glyph_report, raw_float_precision_gate,
    scan_jargon, _docx_visible_parts_text,
)
from smaf.journal_profile_gate import journal_profile_audit


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_ref_verify_report(payload: Any) -> dict[str, Any]:
    """Require the structured result contract produced by smaf-ref-verify."""
    reasons: list[str] = []
    if not isinstance(payload, dict):
        return {"ok": False, "status": "FAIL", "reasons": ["report is not a JSON object"]}
    if payload.get("status") != "PASS":
        reasons.append("status must be PASS")
    if payload.get("format") not in {"markdown", "bibtex", "csl-json"}:
        reasons.append("format must be a supported smaf-ref-verify format")

    items = payload.get("items")
    if not isinstance(items, list) or not items:
        reasons.append("items must be a non-empty array")
    else:
        for index, item in enumerate(items):
            canonical = item.get("canonical_fix") if isinstance(item, dict) else None
            if (not isinstance(item, dict) or item.get("status") != "PASS"
                    or not isinstance(canonical, dict)):
                reasons.append(f"items[{index}] is not a canonical PASS record")
                continue
            if not re.fullmatch(r"10\.\d{4,9}/\S+", str(canonical.get("doi") or ""), re.I):
                reasons.append(f"items[{index}].canonical_fix.doi is missing or invalid")
            if not str(canonical.get("title") or "").strip():
                reasons.append(f"items[{index}].canonical_fix.title is required")
            if not isinstance(canonical.get("authors"), list):
                reasons.append(f"items[{index}].canonical_fix.authors must be an array")
            if not re.fullmatch(r"[0-9a-f]{64}", str(canonical.get("source_sha256") or ""), re.I):
                reasons.append(f"items[{index}].canonical_fix.source_sha256 must be a SHA-256 digest")
            if not str(canonical.get("fetched_at") or "").strip():
                reasons.append(f"items[{index}].canonical_fix.fetched_at is required")
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        reasons.append("summary object is required")
    else:
        for field in ("failed", "retracted", "unverified", "duplicates"):
            if summary.get(field) != 0:
                reasons.append(f"summary.{field} must equal zero")
        if summary.get("total") != len(items or []):
            reasons.append("summary.total must match the number of verified items")
        if summary.get("passed") != len(items or []):
            reasons.append("summary.passed must match the number of canonical PASS items")
    return {"ok": not reasons, "status": "PASS" if not reasons else "FAIL", "reasons": reasons}


def governance_mode_gate(mode: str, project_root: str | Path | None = None) -> dict[str, Any]:
    """Verify full project governance, or record explicit streamlined governance."""
    if mode not in {"full_governance", "streamlined"}:
        raise ValueError("governance_mode must be full_governance or streamlined")
    if mode == "streamlined":
        return {
            "status": "PASS", "governance_mode": mode,
            "checks": {"approved_blueprint": "NOT_REQUIRED", "change_request_record": "NOT_REQUIRED"},
            "note": "Project-governance records are streamlined; all publication and reference gates remain blocking.",
        }
    if project_root is None:
        return {"status": "FAIL", "governance_mode": mode,
                "findings": [{"code": "PROJECT_ROOT_REQUIRED"}]}
    root = Path(project_root).expanduser().resolve()
    records = root / "plans" / "blueprints" / "records"
    events = root / "plans" / "blueprints" / "events"
    latest: tuple[int, str] | None = None
    if records.is_dir():
        for path in records.glob("MBP-*.json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                candidate = (int(payload.get("blueprint_version", 0)),
                             str(payload.get("blueprint_id") or path.stem))
                if latest is None or candidate[0] > latest[0]:
                    latest = candidate
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                continue
    approved = False
    if latest and events.is_dir():
        decisions = []
        for path in events.glob("BPE-*.json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if payload.get("blueprint_id") == latest[1]:
                    decisions.append(payload)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
        decisions.sort(key=lambda x: (str(x.get("recorded_at", "")), str(x.get("event_id", ""))))
        status = "pending_author_approval"
        for event in decisions:
            status = event.get("new_status", status)
        approved = status == "approved"
    requests = root / "tasks" / "change_requests" / "records"
    has_request = requests.is_dir() and any(requests.glob("CR-*.json"))
    findings = []
    if not approved:
        findings.append({"code": "APPROVED_BLUEPRINT_RECORD_MISSING"})
    if not has_request:
        findings.append({"code": "CHANGE_REQUEST_RECORD_MISSING"})
    return {"status": "FAIL" if findings else "PASS", "governance_mode": mode,
            "checks": {"approved_blueprint": approved, "change_request_record": has_request},
            "findings": findings}


def _abstract_from_markdown(markdown: str) -> str:
    match = re.search(r"(?is)^\s*#{1,6}\s*abstract\s*#*\s*(.*?)(?=^\s*#{1,6}\s+|\Z)",
                      markdown, re.M)
    return match.group(1).strip() if match else ""


def run_delivery_gate(
    *, manuscript_path: str | Path, docx_path: str | Path,
    ref_verify_report_path: str | Path, contract_path: str | Path | None = None,
    si_path: str | Path | None = None, cover_letter_path: str | Path | None = None,
    journal: str = "angew", article_type: str = "full_article",
    governance_mode: str = "streamlined", project_root: str | Path | None = None,
    n_authors: int | None = None, deprecated_registry_path: str | Path | None = None,
    toc_image_path: str | Path | None = None, toc_text: str = "",
    keywords: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Run publication gates and bind the receipt to the exact source-file hashes."""
    md_path, docx_file, ref_file = (
        Path(manuscript_path).expanduser().resolve(),
        Path(docx_path).expanduser().resolve(),
        Path(ref_verify_report_path).expanduser().resolve(),
    )
    for path in (md_path, docx_file, ref_file):
        if not path.is_file():
            raise FileNotFoundError(path)
    markdown = md_path.read_text(encoding="utf-8")
    ref_report = json.loads(ref_file.read_text(encoding="utf-8"))
    report: dict[str, Any] = {
        "status": "PASS", "schema_version": "1.0", "governance_mode": governance_mode,
        "inputs": {
            "markdown": {"path": str(md_path), "sha256": _sha256(md_path)},
            "docx": {"path": str(docx_file), "sha256": _sha256(docx_file)},
            "ref_verify_report": {"path": str(ref_file), "sha256": _sha256(ref_file)},
        },
    }
    toc_image_file: Path | None = None
    if toc_image_path is not None:
        toc_image_file = Path(toc_image_path).expanduser().resolve()
        if not toc_image_file.is_file():
            raise FileNotFoundError(toc_image_file)
        report["inputs"]["toc_image"] = {
            "path": str(toc_image_file), "sha256": _sha256(toc_image_file),
        }
    else:
        report["inputs"]["toc_image"] = "SKIPPED_NOT_PROVIDED"

    ref_check = validate_ref_verify_report(ref_report)
    closure = bibliography_closure_gate(markdown)
    coverage = citation_coverage_gate(markdown, article_type=article_type)
    ref_summary = ref_report.get("summary", {}) if isinstance(ref_report, dict) else {}
    verified_total = ref_summary.get("total")
    cited_total = coverage.get("counts", {}).get("total")
    bibliography_total = closure.get("counts", {}).get("bibliography_entries")
    count_mismatch = (
        not isinstance(verified_total, int)
        or not isinstance(cited_total, int)
        or not isinstance(bibliography_total, int)
        or verified_total < cited_total
        or verified_total != bibliography_total
    )
    if count_mismatch:
        ref_check["ok"] = False
        ref_check["status"] = "FAIL"
        ref_check.setdefault("reasons", []).append(
            "REF_VERIFY_COUNT_MISMATCH: summary.total must be >= unique body citations "
            "and equal the number of numbered bibliography entries."
        )
        ref_check.setdefault("findings", []).append({
            "code": "REF_VERIFY_COUNT_MISMATCH",
            "verified_total": verified_total,
            "unique_body_citations": cited_total,
            "bibliography_entries": bibliography_total,
        })
    report["reference_verification"] = ref_check
    report["reference_count_crosscheck"] = {
        "ok": not count_mismatch, "verified_total": verified_total,
        "unique_body_citations": cited_total, "bibliography_entries": bibliography_total,
    }
    if not ref_check["ok"] or not closure["ok"]:
        report["status"] = "FAIL"
    editorial = {
        "jargon": scan_jargon(markdown),
        "phi_glyph": phi_glyph_report(markdown),
        "code_scientific_notation": find_code_scientific_notation(markdown),
        "citation_superscripts": citation_superscript_report(markdown),
        "citation_order": citation_order_monotonic_gate(markdown),
        "equation_numbering": equation_numbering_report(markdown),
        "cjk_characters": cjk_character_gate(markdown),
        "raw_float_precision": raw_float_precision_gate(markdown),
        "heading_structure": heading_structure_gate(markdown),
        "methods_citations": methods_citation_completeness_gate(markdown),
        "citation_coverage": coverage,
        "bibliography_closure": closure,
    }
    si_text = ""
    if si_path:
        si_file = Path(si_path).expanduser().resolve()
        if not si_file.is_file():
            raise FileNotFoundError(si_file)
        si_text = si_file.read_text(encoding="utf-8")
        editorial["si"] = {
            "jargon": scan_jargon(si_text), "cjk_characters": cjk_character_gate(si_text),
            "raw_float_precision": raw_float_precision_gate(si_text),
        }
        report["inputs"]["si"] = {"path": str(si_file), "sha256": _sha256(si_file)}
    for key, value in editorial.items():
        checks = value.values() if key == "si" and isinstance(value, dict) else (value,)
        for check in checks:
            if isinstance(check, list) and check:
                report["status"] = "FAIL"
            elif isinstance(check, dict) and (
                check.get("ok") is False or check.get("status") == "FAIL"
                or (check.get("count", 0) and check.get("ok") is False)
            ):
                report["status"] = "FAIL"
    report["editorial"] = editorial
    try:
        docx_report = audit_docx(docx_file, check_text=markdown)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        docx_report = {"status": "FAIL", "ok": False, "error": str(exc)}
    report["docx_editorial"] = docx_report
    if docx_report.get("status") != "PASS":
        report["status"] = "FAIL"
    cover_text = ""
    if cover_letter_path:
        cover_file = Path(cover_letter_path).expanduser().resolve()
        if not cover_file.is_file():
            raise FileNotFoundError(cover_file)
        cover_text = cover_file.read_text(encoding="utf-8")
        report["inputs"]["cover_letter"] = {"path": str(cover_file), "sha256": _sha256(cover_file)}
    profile = journal_profile_audit(
        {
            "markdown": markdown, "body": markdown,
            "abstract": _abstract_from_markdown(markdown), "cover_letter": cover_text,
            "toc_text": toc_text, "keywords": list(keywords) if keywords is not None else [],
            **({"toc_image_path": str(toc_image_file)} if toc_image_file is not None else {}),
            **({"n_authors": n_authors} if n_authors is not None else {}),
        },
        journal=journal,
        profile_overrides=(
            None if toc_image_file is not None else {
                "toc_width_cm": None, "toc_height_cm": None, "toc_min_dpi": None,
            }
        ),
        article_type=article_type, check_min_length=True,
    )
    if toc_image_file is None:
        profile.setdefault("metrics", {})["toc_image"] = {"status": "SKIPPED_NOT_PROVIDED"}
    report["journal_profile"] = profile
    if profile["status"] != "PASS":
        report["status"] = "FAIL"
    if contract_path:
        contract_file = Path(contract_path).expanduser().resolve()
        if not contract_file.is_file():
            raise FileNotFoundError(contract_file)
        contract = json.loads(contract_file.read_text(encoding="utf-8"))
        contract_report = audit_figure_table_contract(contract, manuscript_text=markdown, si_text=si_text)
        report["figure_table_contract"] = contract_report
        report["inputs"]["contract"] = {"path": str(contract_file), "sha256": _sha256(contract_file)}
        if contract_report["status"] != "PASS":
            report["status"] = "FAIL"
    if deprecated_registry_path:
        registry_file = Path(deprecated_registry_path).expanduser().resolve()
        registry = json.loads(registry_file.read_text(encoding="utf-8"))
        deprecated = deprecated_registry_gate(
            {"manuscript": markdown, "docx": _docx_visible_parts_text(docx_file), "si": si_text},
            deprecated_values=registry.get("deprecated_values", registry.get("values", [])),
            deprecated_modules=registry.get("deprecated_modules", registry.get("modules", [])),
        )
        report["deprecated_registry"] = deprecated
        report["inputs"]["deprecated_registry"] = {
            "path": str(registry_file), "sha256": _sha256(registry_file)}
        if not deprecated["ok"]:
            report["status"] = "FAIL"
    governance = governance_mode_gate(governance_mode, project_root)
    report["governance"] = governance
    if governance["status"] != "PASS":
        report["status"] = "FAIL"
    report["exit_code"] = 0 if report["status"] == "PASS" else 1
    return report


def _safe_print(value: Any) -> None:
    ascii_only = (sys.stdout.encoding or "").lower() not in {"utf-8", "utf8"}
    try:
        sys.stdout.write(json.dumps(value, ensure_ascii=ascii_only, indent=2, sort_keys=True) + "\n")
    except UnicodeEncodeError:
        sys.stdout.write(json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed one-command manuscript delivery gate.")
    parser.add_argument("--manuscript", required=True)
    parser.add_argument("--docx", required=True)
    parser.add_argument("--ref-verify-report", required=True)
    parser.add_argument("--contract")
    parser.add_argument("--si")
    parser.add_argument("--cover-letter")
    parser.add_argument("--toc-image", help="Optional TOC image; enforce the journal's size and DPI limits when supplied")
    parser.add_argument("--toc-text", default="")
    parser.add_argument("--keywords", nargs="*", default=None)
    parser.add_argument("--journal", default="angew")
    parser.add_argument("--article-type", choices=("full_article", "communication", "review"), default="full_article")
    parser.add_argument("--governance-mode", choices=("streamlined", "full_governance"), default="streamlined")
    parser.add_argument("--project-root")
    parser.add_argument("--n-authors", type=int)
    parser.add_argument("--deprecated-registry")
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    try:
        result = run_delivery_gate(
            manuscript_path=args.manuscript, docx_path=args.docx,
            ref_verify_report_path=args.ref_verify_report, contract_path=args.contract,
            si_path=args.si, cover_letter_path=args.cover_letter, journal=args.journal,
            article_type=args.article_type, governance_mode=args.governance_mode,
            project_root=args.project_root, n_authors=args.n_authors,
            deprecated_registry_path=args.deprecated_registry,
            toc_image_path=args.toc_image, toc_text=args.toc_text, keywords=args.keywords,
        )
        rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
        if args.output:
            Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        _safe_print(result)
        return result["exit_code"]
    except Exception as exc:
        _safe_print({"status": "FAIL", "exit_code": 1, "error": str(exc)})
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1:]))
