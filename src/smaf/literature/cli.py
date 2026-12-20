"""Command-line entry points for literature selection, rendering and verification."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .canonical import fetch_canonical_record, render_bibliography, save_canonical_registry
from .clients import LiteratureClient
from .selector import select_references
from .verifier import verify_bibliography


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)


def select_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Select screened, high-quality scholarly references")
    parser.add_argument("query")
    parser.add_argument("--top-k", type=int, default=15)
    parser.add_argument("--min-year", type=int)
    parser.add_argument("--include-preprints", action="store_true")
    parser.add_argument("--preferred-issn", action="append", default=[])
    parser.add_argument("--classic-min-citations", type=int, default=100)
    parser.add_argument("--cache-dir")
    args = parser.parse_args(argv)
    client = LiteratureClient(cache_dir=args.cache_dir) if args.cache_dir else LiteratureClient()
    try:
        result = select_references(
            args.query,
            top_k=args.top_k,
            min_year=args.min_year,
            include_preprints=args.include_preprints,
            preferred_issns=args.preferred_issn,
            classic_min_citations=args.classic_min_citations,
            client=client,
        )
        print(_json_dump({"query": args.query, "count": len(result), "references": result}))
        return 0
    except Exception as exc:
        print(_json_dump({"status": "FAIL", "error": str(exc)}), file=sys.stderr)
        return 1


def render_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render bibliography from canonical DOI records")
    parser.add_argument("--doi", action="append", default=[])
    parser.add_argument("--registry", help="Existing canonical registry JSON")
    parser.add_argument("--registry-out", help="Write/lock fetched canonical records to this JSON path")
    parser.add_argument("--style", choices=("nature", "acs", "bibtex"), default="nature")
    parser.add_argument("--output", help="Write bibliography to a file instead of stdout")
    parser.add_argument("--cache-dir")
    args = parser.parse_args(argv)
    if not args.doi and not args.registry:
        parser.error("provide at least one --doi or --registry")
    client = LiteratureClient(cache_dir=args.cache_dir) if args.cache_dir else LiteratureClient()
    try:
        if args.registry:
            payload = json.loads(Path(args.registry).read_text(encoding="utf-8"))
            records = payload.get("records", payload) if isinstance(payload, dict) else payload
        else:
            records = [fetch_canonical_record(doi, client=client) for doi in args.doi]
        if args.registry_out:
            save_canonical_registry(records, args.registry_out)
        rendered = render_bibliography(records, style=args.style)
        if args.output:
            Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        else:
            print(rendered)
        return 0
    except Exception as exc:
        print(_json_dump({"status": "FAIL", "error": str(exc)}), file=sys.stderr)
        return 1


def verify_main(argv: list[str] | None = None, *, client: LiteratureClient | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed bibliography integrity verification")
    parser.add_argument("input", help="Markdown, BibTeX or CSL-JSON bibliography file")
    parser.add_argument("--format", dest="fmt", choices=("auto", "markdown", "bibtex", "csl-json"), default="auto")
    parser.add_argument("--output", help="Write JSON audit report to this path")
    parser.add_argument("--cache-dir")
    args = parser.parse_args(argv)
    api = client or (LiteratureClient(cache_dir=args.cache_dir) if args.cache_dir else LiteratureClient())
    try:
        report = verify_bibliography(args.input, fmt=args.fmt, client=api)
        output = _json_dump(report)
        if args.output:
            Path(args.output).write_text(output + "\n", encoding="utf-8")
        else:
            print(output)
        return 0 if report.get("status") == "PASS" and report.get("summary", {}).get("failed", 0) == 0 else 1
    except Exception as exc:
        print(_json_dump({"status": "FAIL", "error": str(exc)}), file=sys.stderr)
        return 1
