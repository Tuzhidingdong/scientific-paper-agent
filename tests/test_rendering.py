from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from smaf.manuscript import rendering


def _fake_render_tools(monkeypatch) -> None:
    def fake_which(name: str):
        return f"/test-tools/{name}"

    def fake_run(command, *, timeout, label):
        if label == "LibreOffice DOCX-to-PDF conversion":
            output_dir = Path(command[command.index("--outdir") + 1])
            source = Path(command[-1])
            (output_dir / f"{source.stem}.pdf").write_bytes(
                b"%PDF-1.4\n% SMAF fixture PDF bytes\n"
            )
        elif label == "Poppler PDF metadata inspection":
            return subprocess.CompletedProcess(command, 0, "Pages: 2\nPage size: 595 x 842 pts\n", "")
        elif label == "Poppler PDF page rasterization":
            prefix = Path(command[-1])
            for number in (1, 2):
                (prefix.parent / f"{prefix.name}-{number}.png").write_bytes(
                    b"\x89PNG\r\n\x1a\n" + (b"fixture-page" * 80)
                )
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(rendering.shutil, "which", fake_which)
    monkeypatch.setattr(rendering, "_run", fake_run)
    monkeypatch.setattr(rendering, "_version", lambda *args, **kwargs: "fixture 1.0")


def test_opt_in_renderer_creates_hash_bound_pdf_and_page_images(tmp_path: Path, monkeypatch) -> None:
    _fake_render_tools(monkeypatch)
    root = tmp_path / "project"
    root.mkdir()
    document_dir = root / "manuscript"
    document_dir.mkdir()
    docx = document_dir / "draft.docx"
    docx.write_bytes(b"PK\x03\x04fixture-docx")

    receipt = rendering.render_docx_to_pages(
        root, "manuscript/draft.docx", "manuscript/rendered-review/draft",
        dpi=120,
    )

    assert receipt["status"] == "RENDERED_VISUAL_REVIEW_PENDING"
    assert receipt["page_count"] == 2
    report_path = root / receipt["report_relative_path"]
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["source_document"]["sha256"] == hashlib.sha256(docx.read_bytes()).hexdigest()
    assert report["pdf"]["page_count"] == 2
    assert [item["page_number"] for item in report["rendered_pages"]] == [1, 2]
    assert all((root / item["relative_path"]).is_file() for item in report["rendered_pages"])
    assert report["visual_review"]["status"] == "PENDING"
    assert report["visual_review"]["automated_visual_verdict"] is False


def test_opt_in_renderer_fails_clearly_when_render_tools_are_missing(
    tmp_path: Path, monkeypatch
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    (root / "draft.docx").write_bytes(b"PK\x03\x04fixture-docx")
    monkeypatch.setattr(
        rendering.shutil, "which",
        lambda name: None if name == "pdftoppm" else f"/test-tools/{name}",
    )

    with pytest.raises(rendering.RenderReviewError, match="pdftoppm"):
        rendering.render_docx_to_pages(
            root, "draft.docx", "rendered/review",
        )
    assert not (root / "rendered").exists()


def test_renderer_refuses_to_overwrite_an_existing_bundle(tmp_path: Path, monkeypatch) -> None:
    _fake_render_tools(monkeypatch)
    root = tmp_path / "project"
    root.mkdir()
    (root / "draft.docx").write_bytes(b"PK\x03\x04fixture-docx")
    output = root / "rendered" / "review"
    output.mkdir(parents=True)
    (output / "keep.txt").write_text("existing user file", encoding="utf-8")

    with pytest.raises(FileExistsError, match="must be new or empty"):
        rendering.render_docx_to_pages(root, "draft.docx", "rendered/review")
