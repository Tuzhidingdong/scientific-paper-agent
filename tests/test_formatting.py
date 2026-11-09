from __future__ import annotations

from pathlib import Path

import pytest
pytest.importorskip("docx")

from smaf.manuscript.formatting import audit_document, create_template


def test_general_baseline_template_passes_mechanical_audit(tmp_path: Path) -> None:
    target = create_template(tmp_path / "manuscript.docx")
    report = audit_document(target)
    assert report["status"] == "PASS_WITH_VISUAL_REVIEW"
    assert report["summary"]["failed"] == 0
    assert any("visual" in item.lower() for item in report["limitations"])


def test_template_refuses_overwrite_without_force(tmp_path: Path) -> None:
    target = create_template(tmp_path / "manuscript.docx")
    with pytest.raises(FileExistsError):
        create_template(target)
