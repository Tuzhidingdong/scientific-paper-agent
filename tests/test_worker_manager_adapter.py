from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from smaf.project.state import ProjectState
from smaf.runtime.bridge import SMAFBridge
from smaf.runtime.workflow import WorkflowManager
from smaf.runtime.worker_manager_adapter import (
    DispatchPreviewError,
    build_dispatch_preview,
)


def _prepared_worker_c_handoff(tmp_path: Path) -> tuple[Path, str, str]:
    root = tmp_path / "journal-project"
    root.mkdir()
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Audit the exact journal instructions for the selected manuscript.",
        task_type="journal_compliance",
    )
    request_id = request["request_id"]
    state.transition_change_request(
        request_id,
        new_status="in_progress",
        reason="The journal-compliance task is ready for Worker C.",
    )
    prepared = SMAFBridge(root).prepare(
        request_id=request_id,
        target="worker_c",
        objective="Verify the selected journal requirements against official sources.",
    )
    return root, request_id, prepared["handoff_id"]


def _write_model_inventory(root: Path, model_ids: list[str]) -> str:
    inventory_path = root / "state" / "worker_manager" / "model_inventory.json"
    inventory_path.parent.mkdir(parents=True, exist_ok=True)
    inventory = {
        "schema_version": "1.0",
        "source": "opencode_go_inspect",
        "inspected_at": "2026-11-09T10:00:00+08:00",
        "active_models": [{"model_id": item} for item in model_ids],
    }
    inventory_path.write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return inventory_path.relative_to(root).as_posix()


def test_dispatch_preview_is_visible_and_never_starts_worker(tmp_path: Path) -> None:
    root, request_id, handoff_id = _prepared_worker_c_handoff(tmp_path)
    inventory_relative = _write_model_inventory(
        root,
        ["opencode-go/model-fixture-alpha", "opencode-go/model-fixture-beta"],
    )

    receipt = build_dispatch_preview(
        root,
        handoff_id,
        selected_model_id="opencode-go/model-fixture-beta",
        model_inventory_relative_path=inventory_relative,
        session_strategy="new",
    )

    plan_path = root / receipt["plan_relative_path"]
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    schema_root = Path(__file__).resolve().parents[1] / "schemas"
    jsonschema.validate(
        plan,
        json.loads((schema_root / "worker_manager_dispatch_plan.schema.json").read_text(encoding="utf-8")),
    )
    assert receipt["status"] == "AWAITING_EXPLICIT_AUTHOR_CONFIRMATION"
    assert receipt["start_authorized"] is False
    assert plan["worker_role"] == "worker_c"
    assert plan["selected_model_id"] if "selected_model_id" in plan else plan["model_selection"]["selected_model_id"] == "opencode-go/model-fixture-beta"
    assert plan["model_selection"]["inventory_source"] == "opencode_go_inspect"
    assert plan["session"]["strategy"] == "new"
    assert plan["execution_metadata"]["state"] == "NOT_STARTED"
    assert plan["execution_metadata"]["job_id"] is None
    assert plan["execution_metadata"]["session_id"] is None

    workflow = WorkflowManager(root).status(request_id)
    assert workflow["current_stage"]["status"] == "in_progress"
    assert workflow["current_stage"]["active_handoff_id"] == handoff_id


def test_dispatch_preview_rejects_model_absent_from_active_inventory(tmp_path: Path) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    inventory_relative = _write_model_inventory(root, ["opencode-go/model-fixture-alpha"])

    with pytest.raises(DispatchPreviewError, match="not in the inspected active-model inventory"):
        build_dispatch_preview(
            root,
            handoff_id,
            selected_model_id="opencode-go/model-fixture-inactive",
            model_inventory_relative_path=inventory_relative,
            session_strategy="new",
        )

    plans = root / "tasks" / "worker_manager" / "dispatch_plans"
    assert not plans.exists()


def test_dispatch_preview_rejects_invalid_inventory_bytes_or_schema(tmp_path: Path) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    inventory = root / "state" / "worker_manager" / "bad_inventory.json"
    inventory.parent.mkdir(parents=True, exist_ok=True)
    inventory.write_text(
        json.dumps({
            "schema_version": "1.0",
            "source": "manual_guess",
            "inspected_at": "not-a-date",
            "active_models": [],
        }),
        encoding="utf-8",
    )

    with pytest.raises(DispatchPreviewError, match="model inventory violates its schema"):
        build_dispatch_preview(
            root,
            handoff_id,
            selected_model_id="opencode-go/model-fixture-alpha",
            model_inventory_relative_path="state/worker_manager/bad_inventory.json",
            session_strategy="new",
        )


@pytest.mark.parametrize(
    ("strategy", "session_id", "parent_session_id", "valid"),
    [
        ("new", None, None, True),
        ("reuse", "ses-existing", None, True),
        ("fork", None, "ses-parent", True),
        ("new", "ses-existing", None, False),
        ("reuse", None, None, False),
        ("fork", "ses-existing", None, False),
    ],
)
def test_dispatch_preview_validates_session_strategy(
    tmp_path: Path,
    strategy: str,
    session_id: str | None,
    parent_session_id: str | None,
    valid: bool,
) -> None:
    root, _, handoff_id = _prepared_worker_c_handoff(tmp_path)
    inventory_relative = _write_model_inventory(root, ["opencode-go/model-fixture-alpha"])
    kwargs = {
        "session_strategy": strategy,
        "session_id": session_id,
        "parent_session_id": parent_session_id,
    }
    if valid:
        result = build_dispatch_preview(
            root,
            handoff_id,
            selected_model_id="opencode-go/model-fixture-alpha",
            model_inventory_relative_path=inventory_relative,
            **kwargs,
        )
        assert result["start_authorized"] is False
    else:
        with pytest.raises(DispatchPreviewError):
            build_dispatch_preview(
                root,
                handoff_id,
                selected_model_id="opencode-go/model-fixture-alpha",
                model_inventory_relative_path=inventory_relative,
                **kwargs,
            )
