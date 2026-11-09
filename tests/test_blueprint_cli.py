from __future__ import annotations

import json
from pathlib import Path

from smaf.project.blueprint import BlueprintManager
from test_blueprint import _project


def test_status_command_reports_writing_gate_for_pending_blueprint(tmp_path: Path, monkeypatch, capsys) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    manager.propose(proposal_path)
    monkeypatch.setattr("sys.argv", ["smaf-blueprint", "status", "--project-root", str(root)])
    from smaf.project.blueprint import main
    assert main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["writing_allowed"] is False
    assert "pending_author_approval" in result["writing_gate_reason"]


def test_status_command_reports_writing_allowed_after_author_approval(tmp_path: Path, monkeypatch, capsys) -> None:
    root, proposal_path, _ = _project(tmp_path)
    manager = BlueprintManager(root)
    proposal = manager.propose(proposal_path)
    manager.approve(proposal["blueprint_id"], decided_by="author", author_approval=True,
                    reason="Approved by author.")
    monkeypatch.setattr("sys.argv", ["smaf-blueprint", "status", "--project-root", str(root)])
    from smaf.project.blueprint import main
    assert main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["writing_allowed"] is True
