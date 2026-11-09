from __future__ import annotations

import hashlib
import json
from pathlib import Path

import jsonschema
import pytest

from smaf.project.state import ProjectState
from smaf.runtime.bridge import SMAFBridge as _SMAFBridge
from smaf.runtime.workflow import WorkflowManager
from smaf.runtime.worker_manager_adapter import (
    authorize_dispatch,
    build_dispatch_preview,
    record_execution,
)

ROOT = Path(__file__).resolve().parents[1]


class SMAFBridge(_SMAFBridge):
    """Test adapter that writes explicit fixture evidence for successful worker results."""

    def complete(self, **kwargs):
        if kwargs.get("status") == "completed" and kwargs.get("gate_evidence_file") is None:
            handoff_id = kwargs["handoff_id"]
            packet = self._load_handoff(handoff_id)
            output_files = list(kwargs.get("output_files") or [])
            if not output_files:
                report = self.project_root / "test-fixtures" / "gate-evidence" / f"{handoff_id}.txt"
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("Fixture output supporting the gate-evidence contract.\n", encoding="utf-8")
                output_files.append(f"other={report.relative_to(self.project_root).as_posix()}")
            references = []
            for supplied in output_files:
                raw_path = supplied.split("=", 1)[1] if "=" in supplied else supplied
                candidate = Path(raw_path)
                if not candidate.is_absolute():
                    candidate = self.project_root / candidate
                if candidate.is_file():
                    resolved = candidate.resolve()
                    references.append({
                        "relative_path": resolved.relative_to(self.project_root).as_posix(),
                        "sha256": hashlib.sha256(resolved.read_bytes()).hexdigest(),
                    })
            evidence = {
                "gate_id": packet["workflow"]["stage_gate"],
                "kind": "worker_evidence",
                "outcome": "EVIDENCE_RECORDED",
                "basis": "Test fixture: output references are supplied to exercise the evidence contract.",
                "evidence_refs": references,
                "limitations": ["The fixture does not make a scientific-validity claim."],
                "author_questions": [],
            }
            evidence_path = self.project_root / "test-fixtures" / "gate-evidence" / f"{handoff_id}.json"
            evidence_path.parent.mkdir(parents=True, exist_ok=True)
            evidence_path.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
            kwargs["gate_evidence_file"] = evidence_path
            kwargs["output_files"] = output_files
        return super().complete(**kwargs)

    def collect(self, handoff_id: str):
        packet = self._load_handoff(handoff_id)
        if (
            packet.get("protocol_version") == "1.2"
            and packet.get("target") in {"worker_a", "worker_b", "worker_c"}
            and packet.get("execution_lane") == "model_worker"
            and packet.get("routing", {}).get("worker_manager_required") is True
        ):
            result_path = self.results_root / f"{handoff_id}.json"
            if result_path.is_file():
                result = json.loads(result_path.read_text(encoding="utf-8"))
                if (
                    result.get("handoff_id") == handoff_id
                    and result.get("request_id") == packet["request_id"]
                    and result.get("worker") == packet["target"]
                    and result.get("execution_lane") == "model_worker"
                    and result.get("status") in {"completed", "blocked", "failed"}
                ):
                    # The test adapter simulates the external host Worker Manager.
                    # Production Bridge code never creates or infers this receipt.
                    usage = result.get("model_usage") or {}
                    model_id = usage.get("model_name") or "opencode-go/smaf-test-fixture"
                    inventory_path = (
                        self.project_root / "state" / "worker_manager" / "model_inventory.json"
                    )
                    inventory_path.parent.mkdir(parents=True, exist_ok=True)
                    inventory = {
                        "schema_version": "1.0",
                        "source": "opencode_go_inspect",
                        "inspected_at": packet["created_at"],
                        "active_models": [{"model_id": model_id}],
                    }
                    inventory_path.write_text(
                        json.dumps(inventory, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    preview = build_dispatch_preview(
                        self.project_root,
                        handoff_id,
                        selected_model_id=model_id,
                        model_inventory_relative_path=(
                            "state/worker_manager/model_inventory.json"
                        ),
                        session_strategy="new",
                    )
                    authorize_dispatch(
                        self.project_root,
                        preview["plan_id"],
                        basis="Test fixture simulates explicit author approval.",
                        confirmed_by_author=True,
                    )
                    input_tokens = usage.get("input_tokens")
                    output_tokens = usage.get("output_tokens")
                    if type(input_tokens) is not int or type(output_tokens) is not int:
                        input_tokens = output_tokens = None
                    cache_read_tokens = usage.get("cache_read_tokens")
                    cache_write_tokens = usage.get("cache_write_tokens")
                    if type(cache_read_tokens) is not int:
                        cache_read_tokens = None
                    if type(cache_write_tokens) is not int:
                        cache_write_tokens = None
                    record_execution(
                        self.project_root,
                        preview["plan_id"],
                        job_id=f"job-test-{handoff_id}",
                        session_id=f"ses-test-{handoff_id}",
                        model_id=model_id,
                        # The test fixture simulates a host job that ended normally;
                        # the Bridge result may still be blocked/failed as a task outcome.
                        state="completed",
                        started_at=packet["created_at"],
                        finished_at=result.get("completed_at") or packet["created_at"],
                        result_summary="Test fixture: host Worker Manager execution completed.",
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        cache_read_tokens=cache_read_tokens,
                        cache_write_tokens=cache_write_tokens,
                    )
        return super().collect(handoff_id)


def _write_test_manuscript_provenance(
    root: Path, request_id: str, package_path: Path,
    *, source_node_id: str = "ART-test-manuscript-source",
) -> Path:
    package = json.loads(package_path.read_text(encoding="utf-8"))
    paragraphs = [
        (component["slot"], index, paragraph)
        for component in package["document"]["components"]
        for index, paragraph in enumerate(component.get("paragraphs", []))
        if paragraph.strip()
    ]
    assert paragraphs, "test manuscript package must contain at least one prose paragraph"
    if "passage_bindings" not in package:
        package["passage_bindings"] = [{
            "passage_id": "TXT-" + hashlib.sha256(
                f"{request_id}:{slot}:{index}".encode("utf-8")
            ).hexdigest()[:20],
            "slot": slot,
            "paragraph_index": index,
            "claim_ids": ["CLM-test-manuscript"],
            "figure_ids": [],
        } for slot, index, _ in paragraphs]
        package_path.write_text(json.dumps(package), encoding="utf-8")
    source_file = root / "test-fixtures" / "manuscript-source.csv"
    source_file.parent.mkdir(parents=True, exist_ok=True)
    artifact_registry = root / "data" / "registry" / "artifacts"
    artifact_registry.mkdir(parents=True, exist_ok=True)
    artifact_path = artifact_registry / f"{source_node_id}.json"
    if not artifact_path.is_file():
        source_file.write_text("x,y\n1,2\n", encoding="utf-8")
        artifact_record = {
            "artifact_id": source_node_id,
            "relative_path": source_file.relative_to(root).as_posix(),
            "size_bytes": source_file.stat().st_size,
            "sha256": hashlib.sha256(source_file.read_bytes()).hexdigest(),
            "custody_class": "original_as_received",
        }
        artifact_path.write_text(json.dumps(artifact_record), encoding="utf-8")
    evidence_id = "EVD-test-manuscript"
    claim_id = "CLM-test-manuscript"
    provenance = {
        "schema_version": "1.0",
        "content_package": {
            "relative_path": package_path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(package_path.read_bytes()).hexdigest(),
        },
        "evidence_records": [{
            "evidence_id": evidence_id,
            "evidence_type": "derived_analysis",
            "description": "Test evidence linked to a registered source artifact.",
            "source": {
                "path_or_identifier": source_node_id,
                "sha256": json.loads(artifact_path.read_text(encoding="utf-8"))["sha256"],
            },
            "verification_status": "verified",
        }],
        "claim_records": [{
            "claim_id": claim_id,
            "statement": paragraphs[0][2],
            "claim_type": "derived_finding",
            "status": "supported",
            "supporting_evidence_ids": [evidence_id],
            "contradictory_evidence_ids": [],
            "analysis_or_reasoning": "Test-only claim/evidence binding.",
            "limitations": ["Test fixture."],
        }],
        "evidence_sources": [{
            "evidence_id": evidence_id,
            "source_node_id": source_node_id,
        }],
        "paragraph_bindings": [{
            "slot": slot,
            "paragraph_index": index,
            "claim_ids": [claim_id],
        } for slot, index, _ in paragraphs],
    }
    sidecar = package_path.with_name(
        package_path.name.removesuffix(".manuscript.json") + ".provenance.json"
    )
    sidecar.write_text(json.dumps(provenance), encoding="utf-8")
    return sidecar


def _blank_baseline_document(template_path: Path):
    from docx import Document
    from docx.oxml.ns import qn
    from smaf.manuscript.formatting import create_template

    template_path.parent.mkdir(parents=True, exist_ok=True)
    create_template(template_path)
    document = Document(template_path)
    for paragraph in list(document.paragraphs):
        paragraph._element.getparent().remove(paragraph._element)
    for table in list(document.tables):
        table._element.getparent().remove(table._element)
    return document


def _project(
    tmp_path: Path,
    manuscript_output_contract: dict | None = None,
    task_type: str = "data_analysis",
) -> tuple[Path, str]:
    root = tmp_path / "paper"
    root.mkdir()
    manager = ProjectState(root)
    request = manager.create_change_request(
        user_request="Analyse the new XRD file and update the requested analysis only.",
        task_type=task_type,
        scope={"artifact_ids": ["ART-XRD-1"], "manuscript_locations": []},
        expected_outputs=["analysis report"],
        constraints=["Do not modify manuscript content."],
        manuscript_output_contract=manuscript_output_contract,
    )
    manager.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Dispatching the requested task."
    )
    if task_type == "register_new_material":
        # A material-registration workflow must start with a real input artifact.
        from smaf.project.registry import DataRegistry

        source = tmp_path / "registered_fixture.csv"
        source.write_text("x,y\n1,2\n", encoding="utf-8")
        DataRegistry(root).register([source], source_class="instrument_export")
    return root, request["request_id"]


def _advance_to_handoff_stage(
    root: Path, request_id: str, *, target: str, lane: str
) -> None:
    """Run only registered control/deterministic prerequisites in a bridge test."""
    bridge = SMAFBridge(root)
    manager = WorkflowManager(root)
    expected_actor = target
    expected_mode = (
        "deterministic" if lane == "deterministic_local"
        else "agent" if lane == "direct_agent" or target != "opencode"
        else "deterministic"
    )
    for _ in range(12):
        try:
            status = manager.status(request_id)
        except FileNotFoundError:
            status = manager.start(request_id)
        stage = status["current_stage"]
        if stage is None:
            raise AssertionError("workflow completed before requested test handoff")
        if stage["actor"] == expected_actor and stage["mode"] == expected_mode:
            return
        if (
            stage["actor"] == "runtime_bridge"
            and stage["gate"] in {
                "latest_blueprint_is_approved_and_pinned",
                "latest_blueprint_is_approved_and_pinned_for_figure_update",
            }
            and target == "worker_a"
        ):
            return
        if stage["actor"] == "antigravity" and stage["mode"] == "control":
            control_evidence = root / "test-fixtures" / "control" / f"{stage['id']}.json"
            control_evidence.parent.mkdir(parents=True, exist_ok=True)
            control_evidence.write_text(json.dumps({
                "gate_id": stage["gate"],
                "kind": "control_attestation",
                "outcome": "RECORDED",
                "basis": "Test fixture records completion of this registered control stage.",
                "evidence_refs": [],
            }), encoding="utf-8")
            manager.complete_manual_stage(
                request_id,
                stage_id=stage["id"],
                actor="antigravity",
                reason="Test fixture completed this registered control stage.",
                evidence_file=control_evidence,
            )
            continue
        if stage["actor"] == "opencode" and stage["mode"] == "deterministic":
            receipt = bridge.prepare(
                request_id=request_id,
                target="opencode",
                execution_lane="deterministic_local",
                objective=f"Complete fixture prerequisite stage {stage['id']}.",
            )
            if stage["gate"] == "every_supplied_file_has_inventory_status_and_unsupported_items_are_reported":
                from smaf.ingestion.inventory import inventory_directory, write_jsonl

                evidence = root / "analysis" / f"workflow_fixture_{stage['id']}.jsonl"
                evidence.parent.mkdir(parents=True, exist_ok=True)
                records = inventory_directory(root, exclude_paths=[evidence])
                write_jsonl(records, evidence)
                output_reference = f"analysis={evidence.relative_to(root).as_posix()}"
            elif stage["gate"] == "script_parameters_software_version_and_output_hashes_are_recorded":
                from smaf.project.computational_provenance import ComputationalRunRegistry
                from smaf.project.registry import DataRegistry
                import sys

                artifacts = DataRegistry(root).list_artifacts()
                if not artifacts:
                    source = root / "test-fixtures" / "computation_input.csv"
                    source.parent.mkdir(parents=True, exist_ok=True)
                    source.write_text("x,y\n1,2\n", encoding="utf-8")
                    artifacts = DataRegistry(root).register([source], source_class="instrument_export")
                script = root / "scripts" / "fixture_computation.py"
                script.parent.mkdir(parents=True, exist_ok=True)
                script.write_text("print('fixture computation')\n", encoding="utf-8")
                result_file = root / "analysis" / "fixture_computation.csv"
                result_file.parent.mkdir(parents=True, exist_ok=True)
                result_file.write_text("x,y\n1,2\n", encoding="utf-8")
                run = ComputationalRunRegistry(root).register({
                    "change_request_id": request_id,
                    "script_relative_path": "scripts/fixture_computation.py",
                    "command_argv": ["python", "scripts/fixture_computation.py"],
                    "input_artifact_ids": [artifacts[0]["artifact_id"]],
                    "parameters": {"fixture": True},
                    "software_versions": {"python": sys.version.split()[0]},
                    "output_paths": ["analysis/fixture_computation.csv"],
                })
                output_reference = f"other={run['relative_path']}"
            else:
                evidence = root / "analysis" / f"workflow_fixture_{stage['id']}.json"
                evidence.parent.mkdir(parents=True, exist_ok=True)
                evidence.write_text(
                    json.dumps({"stage_id": stage["id"], "fixture": True}) + "\n",
                    encoding="utf-8",
                )
                output_reference = f"analysis={evidence.relative_to(root).as_posix()}"
            bridge.complete(
                handoff_id=receipt["handoff_id"],
                status="completed",
                summary=f"Fixture completed {stage['id']}.",
                output_files=[output_reference],
                changed_node_ids=(
                    [run["run_id"], *run["output_artifact_ids"]]
                    if stage["gate"] == "script_parameters_software_version_and_output_hashes_are_recorded"
                    else []
                ),
            )
            bridge.collect(receipt["handoff_id"])
            continue
        raise AssertionError(
            f"cannot reach {target}/{lane}; current stage is "
            f"{stage['id']} ({stage['actor']}/{stage['mode']})"
        )
    raise AssertionError("too many workflow prerequisites while preparing test handoff")





def test_worker_a_structured_content_package_is_composed_to_docx(tmp_path: Path) -> None:
    from smaf.runtime.bridge import _compose_structured_manuscript_outputs

    root = tmp_path / "project"
    package_path = root / "manuscript" / "draft.manuscript.json"
    package_path.parent.mkdir(parents=True)
    package_path.write_text(json.dumps({
        "schema_version": "1.0",
        "document": {
            "document_class": "manuscript_fragment",
            "article_type": "original_research",
            "template_id": "general_original_research_v1",
            "components": [
                {"slot": "title", "text": "Bridge-composed title"},
                {"slot": "results", "paragraphs": ["Verified result text."]}
            ]
        }
    }), encoding="utf-8")
    request = ProjectState(root).create_change_request(
        user_request="Draft a Results section.", task_type="draft_section"
    )
    sidecar = _write_test_manuscript_provenance(root, request["request_id"], package_path)
    outputs = [{
        "kind": "manuscript_content",
        "relative_path": "manuscript/draft.manuscript.json",
        "file_name": package_path.name,
        "size_bytes": package_path.stat().st_size,
        "sha256": "0" * 64,
    }, {
        "kind": "manuscript_provenance",
        "relative_path": sidecar.relative_to(root).as_posix(),
        "file_name": sidecar.name,
        "size_bytes": sidecar.stat().st_size,
        "sha256": hashlib.sha256(sidecar.read_bytes()).hexdigest(),
    }]
    contract = {
        "document_class": "manuscript_fragment",
        "article_type": "original_research",
        "requested_components": ["title", "results"],
        "journal_profile": None,
    }
    composed = _compose_structured_manuscript_outputs(
        root, outputs, "worker_a", contract, request["request_id"]
    )
    docx_record = next(item for item in composed if item["relative_path"].endswith(".docx"))
    assert docx_record["kind"] == "manuscript_content"
    assert docx_record["sha256"] != "0" * 64
    passage_records = list((root / "data/registry/manuscript_records/passages").glob("TXT-*.json"))
    assert passage_records, "Bridge must register persistent passage records for composed DOCX paragraphs"
    assert (root / docx_record["relative_path"]).is_file()
    assert (root / "templates/manuscript_templates/general_original_research_v1.docx").is_file()


def test_worker_a_structured_package_must_match_change_request_scope(tmp_path: Path) -> None:
    from smaf.runtime.bridge import _compose_structured_manuscript_outputs

    root = tmp_path / "project"
    package_path = root / "draft.manuscript.json"
    root.mkdir()
    package_path.write_text(json.dumps({
        "schema_version": "1.0",
        "document": {
            "document_class": "manuscript_fragment",
            "article_type": "original_research",
            "template_id": "general_original_research_v1",
            "components": [{"slot": "results", "paragraphs": ["Result."]}]
        }
    }), encoding="utf-8")
    request = ProjectState(root).create_change_request(
        user_request="Draft a Results section.", task_type="draft_section"
    )
    sidecar = _write_test_manuscript_provenance(root, request["request_id"], package_path)
    outputs = [{
        "kind": "manuscript_content", "relative_path": "draft.manuscript.json",
        "file_name": package_path.name, "size_bytes": package_path.stat().st_size,
        "sha256": "0" * 64,
    }, {
        "kind": "manuscript_provenance",
        "relative_path": sidecar.relative_to(root).as_posix(),
        "file_name": sidecar.name, "size_bytes": sidecar.stat().st_size,
        "sha256": hashlib.sha256(sidecar.read_bytes()).hexdigest(),
    }]
    contract = {
        "document_class": "manuscript_fragment", "article_type": "original_research",
        "requested_components": ["discussion"], "journal_profile": None,
    }
    with pytest.raises(ValueError, match="requested_components"):
        _compose_structured_manuscript_outputs(
            root, outputs, "worker_a", contract, request["request_id"]
        )


def test_protocol_12_requires_matching_gate_evidence_on_completed_handoff(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = _SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="Check that successful protocol 1.2 handoffs cannot omit gate evidence.",
    )

    with pytest.raises(PermissionError, match="GATE_EVIDENCE_REQUIRED"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="This success result has no gate evidence.",
        )

    packet = bridge._load_handoff(receipt["handoff_id"])
    evidence_path = root / "decisions" / "wrong_gate.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps({
        "gate_id": "not-the-current-gate",
        "kind": "worker_evidence",
        "outcome": "EVIDENCE_RECORDED",
        "basis": "Intentionally mismatched evidence for a negative test.",
        "evidence_refs": [],
    }), encoding="utf-8")
    with pytest.raises(PermissionError, match="GATE_EVIDENCE_MISMATCH"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="This success result has mismatched gate evidence.",
            gate_evidence_file=evidence_path,
        )


def test_prepare_opencode_handoff_is_reference_only_and_does_not_require_model(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    source = root / "data" / "original_received" / "xrd.csv"
    source.parent.mkdir(parents=True)
    source.write_text("two_theta,intensity\n10,100\n", encoding="utf-8")

    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="Inventory and parse the supplied XRD export.",
        input_files=["data/original_received/xrd.csv"],
        dependency_node_ids=["ART-XRD-1"],
        acceptance_criteria=["Do not modify original input bytes."],
    )
    packet = json.loads((root / receipt["handoff_path"]).read_text(encoding="utf-8"))

    assert receipt["model_call_required"] is False
    assert packet["routing"]["worker_manager_required"] is False
    assert packet["brief"] == ""
    assert packet["change_request_record_path"].endswith(f"{request_id}.json")
    assert packet["communication_policy"]["recommended_brief_chars"] == 2000
    assert packet["communication_policy"]["include_chat_history"] is False
    assert packet["communication_policy"]["inline_file_contents"] is False
    assert packet["input_files"][0]["sha256"]
    assert "two_theta,intensity" not in (root / receipt["handoff_path"]).read_text(encoding="utf-8")
    jsonschema.validate(packet, json.loads((ROOT / "schemas" / "handoff_request.schema.json").read_text()))


def test_worker_a_handoff_preserves_explicit_figure_caption_contract(tmp_path: Path) -> None:
    root = tmp_path / "paper"
    root.mkdir()
    contract = {
        "document_class": "figure_and_caption",
        "article_type": "original_research",
        "requested_components": ["figure_and_caption"],
        "explicit_exclusions": ["Results prose", "Methods subsection", "QC certificate"],
        "journal_profile": None,
        "no_unrequested_components": True,
        "no_internal_production_or_audit_material": True,
    }
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Create Figure 4 and its caption in a new Word file only.",
        task_type="manuscript_blueprint",
        scope={"figure_table_ids": ["Figure 4"]},
        manuscript_output_contract=contract,
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Dispatching the scoped figure task."
    )
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(
        root, request["request_id"], target="worker_a", lane="model_worker"
    )
    receipt = bridge.prepare(
        request_id=request["request_id"], target="worker_a",
        objective="Prepare Figure 4 and caption only.",
    )
    packet = bridge.inspect(receipt["handoff_id"])
    assert packet["manuscript_content_contract"]["document_class"] == "figure_and_caption"
    assert packet["manuscript_content_contract"]["requested_components"] == ["figure_and_caption"]
    assert "QC certificate" in packet["manuscript_content_contract"]["explicit_exclusions"]
    jsonschema.validate(
        json.loads((root / receipt["handoff_path"]).read_text(encoding="utf-8")),
        json.loads((ROOT / "schemas" / "handoff_request.schema.json").read_text()),
    )



def test_prepare_worker_a_handoff_uses_model_lane_but_only_short_brief(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    receipt = bridge.prepare(
        request_id=request_id,
        target="worker_a",
        objective="Interpret the analysis results and revise the requested text.",
        brief="Focus only on the XRD phase assignment and Results paragraph 2.",
    )
    packet = bridge.inspect(receipt["handoff_id"])
    assert receipt["model_call_required"] is True
    assert packet["execution_lane"] == "model_worker"
    assert packet["communication_policy"]["acknowledgement_round_trips"] == 0
    assert len(packet["brief"]) < 200
    assert packet["manuscript_content_contract"]["document_class"] == "manuscript_fragment"
    assert packet["manuscript_content_contract"]["no_unrequested_components"] is True
    assert packet["manuscript_content_contract"]["no_internal_production_or_audit_material"] is True
    jsonschema.validate(
        json.loads((root / receipt["handoff_path"]).read_text(encoding="utf-8")),
        json.loads((ROOT / "schemas" / "handoff_request.schema.json").read_text()),
    )


def test_protocol_12_worker_manager_receipt_is_required_before_collect(
    tmp_path: Path,
) -> None:
    root, request_id = _project(tmp_path)
    fixture_bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    handoff = fixture_bridge.prepare(
        request_id=request_id,
        target="worker_a",
        objective="Verify the Worker Manager audit requirement.",
    )
    fixture_bridge.complete(
        handoff_id=handoff["handoff_id"],
        status="completed",
        summary="The Worker completed the test task.",
        model_name="opencode-go/test-model",
        input_tokens=100,
        output_tokens=25,
    )

    # Bypass the test host simulator: a valid Bridge result alone is insufficient.
    with pytest.raises(PermissionError, match="WORKER_MANAGER_AUDIT_REQUIRED"):
        _SMAFBridge(root).collect(handoff["handoff_id"])


def test_protocol_12_worker_collect_returns_verified_execution_receipt(
    tmp_path: Path,
) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    handoff = bridge.prepare(
        request_id=request_id,
        target="worker_a",
        objective="Verify the complete Worker Manager receipt chain.",
    )
    bridge.complete(
        handoff_id=handoff["handoff_id"],
        status="completed",
        summary="The Worker completed the test task.",
        model_name="opencode-go/test-model",
        input_tokens=100,
        output_tokens=25,
    )

    collected = bridge.collect(handoff["handoff_id"])
    verification = collected["verification"]
    assert verification["worker_manager_execution_verified"] is True
    assert verification["worker_execution_receipt"]["handoff_id"] == handoff["handoff_id"]
    assert verification["worker_execution_receipt"]["model_id"] == "opencode-go/test-model"
    assert verification["worker_execution_receipt"]["token_usage"]["input_tokens"] == 100
    assert verification["ready_for_antigravity_integration"] is True


def test_worker_job_can_complete_normally_while_bridge_outcome_is_blocked(
    tmp_path: Path,
) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    handoff = bridge.prepare(
        request_id=request_id,
        target="worker_a",
        objective="Return a structured blocked outcome without misreporting host job failure.",
    )
    bridge.complete(
        handoff_id=handoff["handoff_id"],
        status="blocked",
        summary="The supplied evidence is insufficient; author input is required.",
        model_name="opencode-go/test-model",
        input_tokens=140,
        output_tokens=35,
    )

    collected = bridge.collect(handoff["handoff_id"])
    verification = collected["verification"]
    assert collected["status"] == "blocked"
    assert verification["worker_manager_execution_verified"] is True
    assert verification["worker_execution_receipt"]["state"] == "completed"
    assert verification["worker_execution_receipt"]["token_usage"]["input_tokens"] == 140
    assert verification["ready_for_antigravity_integration"] is False
    assert verification["workflow_status"] == "blocked"


def test_prepare_rejects_large_brief_and_outside_project_input(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    with pytest.raises(ValueError, match="brief has"):
        bridge.prepare(
            request_id=request_id, target="opencode", objective="Do local work.",
            brief="x" * 10001,
        )
    outside = tmp_path / "outside.csv"
    outside.write_text("secret", encoding="utf-8")
    with pytest.raises(ValueError, match="inside the project root"):
        bridge.prepare(
            request_id=request_id, target="opencode", objective="Do local work.",
            input_files=[outside],
        )


def test_complete_and_collect_verify_result_and_output_hashes(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode", objective="Create a deterministic analysis summary."
    )
    output = root / "analysis" / "xrd_summary.json"
    output.parent.mkdir(parents=True)
    output.write_text('{"phase":"test"}\n', encoding="utf-8")

    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Parsed one XRD file and created one summary.",
        output_files=["analysis=analysis/xrd_summary.json"],
        files_processed=1,
    )
    collected = bridge.collect(receipt["handoff_id"])

    assert collected["verification"]["ready_for_antigravity_integration"] is True
    assert collected["verification"]["output_files_verified"] == 1
    assert collected["verification"]["worker_manager_execution_verified"] is False
    assert collected["worker"] == "opencode"


def test_collect_rejects_changed_result_files_and_duplicate_result_is_immutable(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode", objective="Create one report."
    )
    output = root / "analysis.txt"
    output.write_text("v1", encoding="utf-8")
    bridge.complete(
        handoff_id=receipt["handoff_id"], status="completed", summary="Done.",
        output_files=["analysis=analysis.txt"],
    )
    with pytest.raises(FileExistsError):
        bridge.complete(
            handoff_id=receipt["handoff_id"], status="completed", summary="Overwrite attempt."
        )
    output.write_text("v2", encoding="utf-8")
    with pytest.raises(IOError, match="changed after result creation"):
        bridge.collect(receipt["handoff_id"])


def test_role_capabilities_prevent_opencode_and_reviewer_manuscript_writes(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    opencode = bridge.prepare(request_id=request_id, target="opencode", objective="Local operation.")
    manuscript = root / "manuscript.md"
    manuscript.write_text("changed", encoding="utf-8")
    with pytest.raises(PermissionError, match="cannot return manuscript"):
        bridge.complete(
            handoff_id=opencode["handoff_id"], status="completed", summary="Done.",
            output_files=["manuscript_content=manuscript.md"],
        )

    review_request = ProjectState(root).create_change_request(
        user_request="Run an independent scientific review.",
        task_type="scientific_review",
    )
    ProjectState(root).transition_change_request(
        review_request["request_id"],
        new_status="in_progress",
        reason="Review route fixture is ready.",
    )
    _advance_to_handoff_stage(
        root, review_request["request_id"], target="worker_b", lane="model_worker"
    )
    worker_b = bridge.prepare(
        request_id=review_request["request_id"], target="worker_b", objective="Review only."
    )
    with pytest.raises(PermissionError, match="review_report or other"):
        bridge.complete(
            handoff_id=worker_b["handoff_id"], status="completed", summary="Review done.",
            output_files=["manuscript_content=manuscript.md"],
        )


def test_collect_checks_worker_and_request_correlation(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(request_id=request_id, target="opencode", objective="Local operation.")
    result_path = root / "tasks" / "handoffs" / "results" / f"{receipt['handoff_id']}.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps({
        "protocol_version": bridge._load_handoff(receipt["handoff_id"])["protocol_version"],
        "handoff_id": receipt["handoff_id"],
        "request_id": request_id,
        "worker": "worker_a",
        "summary": "Mismatch",
        "output_files": [],
        "status": "completed"
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="worker result role"):
        bridge.collect(receipt["handoff_id"])


def test_handoff_limits_file_count_and_total_transfer_size(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    files = []
    for index in range(51):
        path = root / f"f{index}.txt"
        path.write_text("x", encoding="utf-8")
        files.append(path.relative_to(root))
    with pytest.raises(ValueError, match="more than 50 distinct input files"):
        SMAFBridge(root).prepare(
            request_id=request_id, target="opencode", objective="Batch.",
            input_files=files,
        )


def test_result_records_actual_token_usage_only_when_provided(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    receipt = bridge.prepare(
        request_id=request_id, target="worker_a", objective="Interpret evidence."
    )
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Completed the scoped interpretation.",
        model_name="model-x",
        input_tokens=1234,
        output_tokens=432,
        duration_ms=25000,
    )
    result_path = root / "tasks" / "handoffs" / "results" / f"{receipt['handoff_id']}.json"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    jsonschema.validate(result, json.loads((ROOT / "schemas" / "handoff_result.schema.json").read_text()))
    assert result["model_usage"]["input_tokens"] == 1234
    assert result["model_usage"]["output_tokens"] == 432


def test_opencode_direct_agent_lane_uses_one_direct_model_handoff_without_worker_manager(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path, task_type="register_new_material")
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(
        root, request_id, target="opencode", lane="direct_agent"
    )
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        execution_lane="direct_agent",
        objective="Interpret an unfamiliar file structure and produce a concise parser plan.",
        brief="Inspect only the listed files; return a parser plan, not manuscript text.",
    )
    packet = json.loads((root / receipt["handoff_path"]).read_text(encoding="utf-8"))

    assert packet["execution_lane"] == "direct_agent"
    assert packet["routing"]["model_call_required"] is True
    assert packet["routing"]["worker_manager_required"] is False
    assert packet["routing"]["scheduler_owner"] == "direct_opencode"

    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Parser plan created.",
        model_name="direct-opencode-model",
        input_tokens=900,
        output_tokens=180,
        cache_read_tokens=700,
        cache_write_tokens=50,
    )
    result = bridge.collect(receipt["handoff_id"])
    assert result["model_usage"]["input_tokens"] == 900
    assert result["model_usage"]["cache_read_tokens"] == 700
    assert result["model_usage"]["cache_write_tokens"] == 50
    assert result["verification"]["worker_manager_execution_verified"] is False


def test_invalid_lane_combinations_and_blocked_requests_are_rejected(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    with pytest.raises(ValueError, match="not valid for target"):
        bridge.prepare(
            request_id=request_id,
            target="worker_a",
            execution_lane="direct_agent",
            objective="Invalid route.",
        )
    state = ProjectState(root)
    state.transition_change_request(request_id, new_status="blocked", reason="Waiting for author input.")
    with pytest.raises(ValueError, match="cannot dispatch a blocked"):
        bridge.prepare(request_id=request_id, target="opencode", objective="Do not start while blocked.")


def test_model_token_usage_must_be_paired_nonnegative_and_not_fabricated_for_local_lane(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path, task_type="register_new_material")
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(
        root, request_id, target="opencode", lane="direct_agent"
    )
    direct = bridge.prepare(
        request_id=request_id,
        target="opencode",
        execution_lane="direct_agent",
        objective="A direct model-assisted OpenCode task.",
    )
    with pytest.raises(ValueError, match="supplied together"):
        bridge.complete(
            handoff_id=direct["handoff_id"],
            status="completed",
            summary="Done.",
            input_tokens=100,
        )
    with pytest.raises(ValueError, match="non-negative"):
        bridge.complete(
            handoff_id=direct["handoff_id"],
            status="completed",
            summary="Done.",
            input_tokens=-1,
            output_tokens=10,
        )

    local_base = tmp_path / "local-project"
    local_base.mkdir()
    local_root, local_request_id = _project(local_base)
    local_bridge = SMAFBridge(local_root)
    local = local_bridge.prepare(
        request_id=local_request_id,
        target="opencode",
        objective="A deterministic local task.",
    )
    with pytest.raises(ValueError, match="deterministic local lane"):
        local_bridge.complete(
            handoff_id=local["handoff_id"],
            status="completed",
            summary="Done.",
            model_name="must-not-be-present",
            input_tokens=10,
            output_tokens=10,
        )


def test_worker_a_writing_handoff_requires_manuscript_output_contract(tmp_path: Path) -> None:
    root, _ = _project(tmp_path)
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Draft the requested Results section.",
        task_type="draft_section",
        scope={"manuscript_locations": ["Results"]},
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Ready for scoped writing."
    )
    with pytest.raises(ValueError, match="declare manuscript_output_contract"):
        SMAFBridge(root).prepare(
            request_id=request["request_id"],
            target="worker_a",
            objective="Draft the Results section.",
        )


def test_worker_a_writing_handoff_requires_and_pins_current_approved_blueprint(tmp_path: Path) -> None:
    root, _ = _project(tmp_path)
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Prepare the first Results section using the approved paper plan.",
        task_type="draft_section",
        scope={"artifact_ids": [], "manuscript_locations": ["Results"]},
        expected_outputs=["manuscript patch"],
        manuscript_output_contract={
            "document_class": "academic_section",
            "article_type": "original_research",
            "requested_components": ["results"],
            "explicit_exclusions": [],
            "journal_profile": None,
            "no_unrequested_components": True,
            "no_internal_production_or_audit_material": True,
        },
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Ready for scoped drafting."
    )
    bridge = SMAFBridge(root)

    with pytest.raises(ValueError, match="no manuscript blueprint"):
        bridge.prepare(
            request_id=request["request_id"],
            target="worker_a",
            objective="Draft only the Results section specified by the blueprint.",
        )

    source_file = root / "test-fixtures" / "manuscript-source.csv"
    source_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.write_text("x,y\n1,2\n", encoding="utf-8")
    from smaf.project.registry import DataRegistry

    artifact_record = DataRegistry(root).register(
        [source_file], source_class="instrument_export"
    )[0]
    artifact_id = artifact_record["artifact_id"]
    proposal = {
        "working_title": "A candidate ML paper",
        "research_question": "Can the model predict the target property?",
        "research_gap": "To be verified against the literature.",
        "proposed_thesis": "The supplied results support a candidate data-driven relationship.",
        "narrative_arc": [{
            "step": "Establish the evidence base.",
            "argument": "The supplied training dataset provides the initial evidence.",
            "supporting_artifact_ids": [artifact_id],
            "limitations": ["The broader validity requires separate testing."]
        }],
        "registered_artifact_ids": [artifact_id],
        "author_selected_artifact_ids": [artifact_id],
        "potential_contributions": [{
            "statement": "Candidate contribution.",
            "status": "requires_literature_verification",
            "supporting_artifact_ids": [artifact_id],
        }],
        "artifact_assignments": [{
            "artifact_id": artifact_id,
            "asset_kind": "dataset",
            "proposed_role": "training_data",
            "rationale": "The author supplied it as the training dataset.",
            "confidence": "medium",
        }],
        "methods_map": [],
        "figure_plan": [],
        "paper_outline": [{"section": "Results", "purpose": "Present model performance."}],
        "unassigned_artifact_ids": [],
        "open_questions": [],
        "limitations": [],
    }
    proposal_path = root / "blueprint_proposal.json"
    proposal_path.write_text(json.dumps(proposal), encoding="utf-8")
    from smaf.project.blueprint import BlueprintManager

    blueprints = BlueprintManager(root)
    proposed = blueprints.propose(proposal_path)
    blueprints.approve(
        proposed["blueprint_id"],
        decided_by="author",
        author_approval=True,
        reason="I approve this manuscript structure.",
    )

    receipt = bridge.prepare(
        request_id=request["request_id"],
        target="worker_a",
        objective="Draft only the Results section specified by the blueprint.",
    )
    packet = bridge.inspect(receipt["handoff_id"])
    assert packet["manuscript_blueprint"]["blueprint_id"] == proposed["blueprint_id"]

    output = root / "manuscript" / "results_patch.manuscript.json"
    output.parent.mkdir(parents=True)
    output.write_text(json.dumps({
        "schema_version": "1.0",
        "document": {
            "document_class": "academic_section",
            "article_type": "original_research",
            "template_id": "general_original_research_v1",
            "components": [{"slot": "results", "paragraphs": ["Approved-scope draft."]}]
        }
    }), encoding="utf-8")
    sidecar = _write_test_manuscript_provenance(
        root, request["request_id"], output, source_node_id=artifact_id
    )
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Created the requested structured Results package.",
        output_files=[
            "manuscript_content=manuscript/results_patch.manuscript.json",
            f"manuscript_provenance={sidecar.relative_to(root).as_posix()}",
        ],
    )
    collected = bridge.collect(receipt["handoff_id"])
    assert collected["verification"]["ready_for_antigravity_integration"] is True

    # A newly proposed blueprint invalidates the previous approval for subsequent integration.
    revised = blueprints.propose(proposal_path)
    assert revised["blueprint_id"] != proposed["blueprint_id"]



def test_blueprint_planning_handoff_cannot_return_manuscript_content(tmp_path: Path) -> None:
    root, _ = _project(tmp_path)
    state = ProjectState(root)
    request = state.create_change_request(
        user_request="Prepare a paper blueprint from the registered materials only.",
        task_type="manuscript_blueprint",
        expected_outputs=["A structured blueprint proposal; no manuscript prose."],
    )
    state.transition_change_request(
        request["request_id"], new_status="in_progress", reason="Planning task is ready."
    )
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(
        root, request["request_id"], target="worker_a", lane="model_worker"
    )
    receipt = bridge.prepare(
        request_id=request["request_id"],
        target="worker_a",
        objective="Map the supplied assets and prepare a structured manuscript blueprint only.",
    )

    prose = root / "premature_draft.md"
    prose.write_text("## Introduction\nPremature manuscript prose.\n", encoding="utf-8")
    with pytest.raises(PermissionError, match="planning-only"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Incorrectly attempted to return prose.",
            output_files=[f"manuscript_content={prose.name}"],
        )

    proposal = root / "blueprint_proposal.json"
    proposal.write_text("{}", encoding="utf-8")
    result = bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Returned a planning proposal, not manuscript text.",
        output_files=[f"blueprint={proposal.name}"],
    )
    assert result["output_file_count"] == 1



def _make_qc_passed_figure_outputs(root: Path) -> list[str]:
    from PIL import Image

    figure_dir = root / "figures"
    figure_dir.mkdir(parents=True, exist_ok=True)
    stem = figure_dir / "Figure_1"
    width_mm, height_mm, dpi = 89.0, 30.0, 600
    (stem.with_suffix(".pdf")).write_bytes(b"%PDF-1.4\n% placeholder for bridge gate test")
    (stem.with_suffix(".svg")).write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>', encoding="utf-8"
    )
    expected_px = (round(width_mm / 25.4 * dpi), round(height_mm / 25.4 * dpi))
    Image.new("RGB", expected_px, "white").save(stem.with_suffix(".tif"), dpi=(dpi, dpi))
    Image.new("RGB", (120, 80), "white").save(stem.with_suffix(".png"))
    script = figure_dir / "plot_1.py"
    script.write_text(
        "import matplotlib.pyplot as plt\n"
        "from smaf.figures.quality import export_figure\n"
        "plt.style.use('styles/smaf_publication.mplstyle')\n"
        "fig, ax = plt.subplots()\n"
        "export_figure(fig, 'figures/Figure_1')\n",
        encoding="utf-8",
    )

    report = {
        "status": "PASS_WITH_VISUAL_REVIEW",
        "profile": "single_column",
        "width_mm": width_mm,
        "height_mm": height_mm,
        "font_family": "Arial",
        "text_pt": 7.0,
        "panel_label_pt": 8.0,
        "text_colour": "#000000",
        "raster_dpi": dpi,
        "source_artifact_ids": ["ART-TEST-001"],
        "source_hashes": ["a" * 64],
        "figure_spec": {"figure_id": "Figure_1", "panels": ["a"]},
        "source_script": "figures/plot_1.py",
        "source_script_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
        "files": {
            "pdf": "figures/Figure_1.pdf",
            "svg": "figures/Figure_1.svg",
            "tif": "figures/Figure_1.tif",
            "png": "figures/Figure_1.png",
        },
        "output_hashes": {
            extension: {
                "sha256": hashlib.sha256(stem.with_suffix(f".{extension}").read_bytes()).hexdigest(),
                "size_bytes": stem.with_suffix(f".{extension}").stat().st_size,
            }
            for extension in ("pdf", "svg", "tif", "png")
        },
        "pdf_font_audit": {
            "status": "PASS",
            "tool": "pdffonts",
            "reason": "Unit-test fixture declares its embedded Arial TrueType font audit.",
            "fonts": [{
                "name": "ABCDEF+Arial",
                "type": "TrueType",
                "embedded": True,
                "is_arial": True,
                "is_truetype": True,
            }],
        },
        "visual_review": "NEEDS_VISUAL_REVIEW",
    }
    stem.with_suffix(".qc.json").write_text(json.dumps(report), encoding="utf-8")
    return [
        "figure=figures/Figure_1.pdf",
        "figure=figures/Figure_1.svg",
        "figure=figures/Figure_1.tif",
        "figure=figures/Figure_1.png",
        "other=figures/Figure_1.qc.json",
        "script=figures/plot_1.py",
    ]


def test_structured_figure_output_cannot_omit_its_effective_policy_record(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    outputs = _make_qc_passed_figure_outputs(root)
    report_path = root / "figures" / "Figure_1.qc.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["figure_spec"] = {
        "schema_version": "1.0",
        "figure_id": "FIG-modern-policy-required",
    }
    report_path.write_text(json.dumps(report), encoding="utf-8")

    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="A structured FigureSpec must not bypass immutable policy provenance.",
    )
    with pytest.raises(PermissionError, match="must include its immutable effective policy snapshot"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Test a structured figure without policy provenance.",
            output_files=outputs,
        )


def test_figure_output_with_tampered_export_is_blocked_by_qc_hash(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    outputs = _make_qc_passed_figure_outputs(root)
    (root / "figures" / "Figure_1.png").write_bytes(b"tampered after QC")
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="Return a figure bundle whose output bytes must match its QC report.",
    )
    with pytest.raises(ValueError, match="PNG bytes do not match the QC report"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Figure bundle intentionally modified after QC.",
            output_files=outputs,
        )


def test_figure_output_with_incomplete_pdf_font_audit_is_blocked(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    outputs = _make_qc_passed_figure_outputs(root)
    report_path = root / "figures" / "Figure_1.qc.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["pdf_font_audit"]["status"] = "NEEDS_EXTERNAL_CHECK"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id,
        target="opencode",
        objective="Return a figure bundle with an incomplete font audit.",
    )
    with pytest.raises(PermissionError, match="embedded Arial TrueType PDF font audit"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Figure font audit is incomplete.",
            output_files=outputs,
        )


def test_figure_output_without_qc_report_is_blocked_even_when_labelled_other(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode",
        objective="Produce the requested Figure 4 for the paper.",
    )
    figure = root / "figures" / "Figure_4.png"
    figure.parent.mkdir(parents=True)
    figure.write_bytes(b"raw savefig result")
    with pytest.raises(PermissionError, match="FIGURE_QC_GATE"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Created Figure 4.",
            output_files=[f"other=figures/{figure.name}"],
        )
    result_path = root / "tasks" / "handoffs" / "results" / f"{receipt['handoff_id']}.json"
    assert not result_path.exists()


def test_figure_output_requires_complete_matching_qc_bundle(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode",
        objective="Produce one validated publication figure.",
    )
    outputs = _make_qc_passed_figure_outputs(root)
    completed = bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Created Figure 1 with a passing QC report.",
        output_files=outputs,
    )
    collected = bridge.collect(receipt["handoff_id"])
    assert completed["output_file_count"] == len(outputs)
    assert collected["verification"]["figure_qc_reports_verified"] == ["figures/Figure_1.qc.json"]
    assert collected["verification"]["ready_for_antigravity_integration"] is True


def test_figure_qc_gate_rejects_a_failed_report(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode",
        objective="Produce one invalid figure for the gate regression test.",
    )
    outputs = _make_qc_passed_figure_outputs(root)
    report_path = root / "figures" / "Figure_1.qc.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["status"] = "FAIL"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(PermissionError, match="status must be PASS_WITH_VISUAL_REVIEW"):
        bridge.complete(
            handoff_id=receipt["handoff_id"], status="completed",
            summary="Attempted to return a failed figure.",
            output_files=outputs,
        )


def test_worker_handoff_exposes_mandatory_figure_quality_gate(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    receipt = bridge.prepare(
        request_id=request_id, target="worker_a",
        objective="Draft the requested Results update.",
    )
    packet = bridge.inspect(receipt["handoff_id"])
    assert packet["quality_gates"]["figure_qc_report_required"] is True
    assert packet["quality_gates"]["no_direct_savefig_delivery"] is True
    assert packet["quality_gates"]["shared_style"] == "styles/smaf_publication.mplstyle"
    assert packet["quality_gates"]["shared_style_before_artists"] is True
    assert packet["quality_gates"]["source_script_must_call_export_figure"] is True


def test_figure_filename_is_detected_even_outside_figures_folder_and_labelled_other(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode",
        objective="Produce a Figure 4 image in the project root.",
    )
    figure = root / "Figure_4.png"
    figure.write_bytes(b"raw savefig result")
    with pytest.raises(PermissionError, match="FIGURE_QC_GATE"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Created Figure 4.",
            output_files=["other=Figure_4.png"],
        )


def test_failed_figure_task_can_record_partial_image_without_qc_delivery(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode",
        objective="Try to create Figure 5, but report failure if the quality checks cannot be passed.",
    )
    partial = root / "Figure_5_preview.png"
    partial.write_bytes(b"debug preview only")
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="failed",
        summary="Figure generation failed QC; this is a debug preview only.",
        output_files=["other=Figure_5_preview.png"],
    )
    collected = bridge.collect(receipt["handoff_id"])
    assert collected["status"] == "failed"
    assert collected["verification"]["ready_for_antigravity_integration"] is False
    assert collected["verification"]["figure_qc_reports_verified"] == []


def test_figure_qc_gate_rejects_a_plot_script_that_calls_raw_savefig(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode",
        objective="A figure script tries to bypass the shared exporter.",
    )
    outputs = _make_qc_passed_figure_outputs(root)
    script_path = root / "figures" / "plot_1.py"
    script_path.write_text(
        "import matplotlib.pyplot as plt\n"
        "from smaf.figures.quality import export_figure\n"
        "plt.style.use('styles/smaf_publication.mplstyle')\n"
        "fig, ax = plt.subplots()\n"
        "export_figure(fig, 'figures/Figure_1')\n"
        "fig.savefig('figures/Figure_1.png')\n",
        encoding="utf-8",
    )
    with pytest.raises(PermissionError, match="raw Matplotlib savefig"):
        bridge.complete(
            handoff_id=receipt["handoff_id"], status="completed",
            summary="Attempted direct savefig after declaring export_figure.",
            output_files=outputs,
        )


def test_figure_qc_gate_rejects_style_loaded_after_plot_creation(tmp_path: Path) -> None:
    root, request_id = _project(tmp_path)
    bridge = SMAFBridge(root)
    receipt = bridge.prepare(
        request_id=request_id, target="opencode",
        objective="Try to apply the shared style after constructing the figure.",
    )
    outputs = _make_qc_passed_figure_outputs(root)
    script_path = root / "figures" / "plot_1.py"
    script_path.write_text(
        "import matplotlib.pyplot as plt\n"
        "from smaf.figures.quality import export_figure\n"
        "fig, ax = plt.subplots()\n"
        "plt.style.use('styles/smaf_publication.mplstyle')\n"
        "export_figure(fig, 'figures/Figure_1')\n",
        encoding="utf-8",
    )
    with pytest.raises(PermissionError, match="before creating plot artists"):
        bridge.complete(
            handoff_id=receipt["handoff_id"], status="completed",
            summary="Applied the publication style too late.",
            output_files=outputs,
        )



def test_worker_a_text_docx_is_rejected_even_when_labelled_other(tmp_path: Path) -> None:
    from docx import Document

    contract = {
        "document_class": "academic_section", "article_type": "original_research",
        "requested_components": ["results"],
        "explicit_exclusions": [], "journal_profile": None,
        "no_unrequested_components": True, "no_internal_production_or_audit_material": True,
    }
    root, request_id = _project(tmp_path, contract)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    receipt = bridge.prepare(
        request_id=request_id, target="worker_a", objective="Create a scoped manuscript fragment."
    )
    output = root / "manuscript" / "Figure_4.docx"
    output.parent.mkdir(parents=True)
    document = Document()
    document.add_paragraph("Figure 4. Machine-learning validation and metadynamics results.")
    document.add_paragraph("SMAF Figure Quality Control & Provenance Certificate")
    document.add_paragraph("PASS_WITH_VISUAL_REVIEW")
    document.save(output)

    with pytest.raises(PermissionError, match="MANUSCRIPT_COMPOSER_GATE"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Created the requested Word figure.",
            output_files=["other=manuscript/Figure_4.docx"],
        )


def test_worker_a_docx_rejects_blue_or_non_tnr_runs(tmp_path: Path) -> None:
    from docx import Document
    from docx.shared import RGBColor

    contract = {
        "document_class": "academic_section", "article_type": "original_research",
        "requested_components": ["results"],
        "explicit_exclusions": [], "journal_profile": None,
        "no_unrequested_components": True, "no_internal_production_or_audit_material": True,
    }
    root, request_id = _project(tmp_path, contract)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    receipt = bridge.prepare(
        request_id=request_id, target="worker_a", objective="Create a scoped manuscript fragment."
    )
    source = root / "manuscript" / "source_blue_fragment.docx"
    source.parent.mkdir(parents=True, exist_ok=True)
    document = Document()
    document.add_paragraph("Results", style="Heading 1")
    paragraph = document.add_paragraph("A result that was incorrectly formatted blue.")
    paragraph.runs[0].font.color.rgb = RGBColor(0, 0, 255)
    document.save(source)
    output = root / "manuscript" / "blue_fragment.docx"
    source.replace(output)

    with pytest.raises(PermissionError, match="MANUSCRIPT_COMPOSER_GATE"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Created the requested Word fragment.",
            output_files=["manuscript_content=manuscript/blue_fragment.docx"],
        )


def test_worker_a_composes_structured_academic_package_and_records_both_gates(tmp_path: Path) -> None:
    contract = {
        "document_class": "academic_section", "article_type": "original_research",
        "requested_components": ["results"],
        "explicit_exclusions": [], "journal_profile": None,
        "no_unrequested_components": True, "no_internal_production_or_audit_material": True,
    }
    root, request_id = _project(tmp_path, contract)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    receipt = bridge.prepare(
        request_id=request_id, target="worker_a", objective="Create a scoped manuscript fragment."
    )
    package = root / "manuscript" / "results.manuscript.json"
    package.parent.mkdir(parents=True, exist_ok=True)
    package.write_text(json.dumps({
        "schema_version": "1.0",
        "document": {
            "document_class": "academic_section",
            "article_type": "original_research",
            "template_id": "general_original_research_v1",
            "components": [{"slot": "results", "paragraphs": ["The requested result is reported here."]}]
        }
    }), encoding="utf-8")
    sidecar = _write_test_manuscript_provenance(root, request_id, package)
    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Returned the structured Results content package.",
        output_files=[
            "manuscript_content=manuscript/results.manuscript.json",
            f"manuscript_provenance={sidecar.relative_to(root).as_posix()}",
        ],
    )
    collected = bridge.collect(receipt["handoff_id"])
    assert collected["verification"]["manuscript_content_docx_verified"] == [
        "manuscript/results.manuscript.docx"
    ]
    assert (root / "manuscript/results.manuscript.docx").is_file()



def test_worker_a_figure_caption_docx_passes_exact_content_and_typography_gates(tmp_path: Path) -> None:
    from PIL import Image
    from smaf.manuscript.formatting import normalise_document_file

    contract = {
        "document_class": "figure_and_caption",
        "article_type": "original_research",
        "requested_components": ["figure_and_caption"],
        "explicit_exclusions": ["Results prose", "Methods subsection", "QC certificate"],
        "journal_profile": None,
        "no_unrequested_components": True,
        "no_internal_production_or_audit_material": True,
    }
    root, request_id = _project(tmp_path, contract)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    receipt = bridge.prepare(
        request_id=request_id, target="worker_a",
        objective="Create Figure 4 and its caption only.",
    )

    image_path = root / "manuscript" / "Figure_4.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (160, 100), "white").save(image_path)
    source_path = root / "manuscript" / "Figure_4_source.docx"
    document = _blank_baseline_document(root / "manuscript" / "baseline_template.docx")
    image_paragraph = document.add_paragraph(style="SMAF Figure Image")
    image_paragraph.paragraph_format.keep_with_next = True
    image_paragraph.paragraph_format.keep_together = True
    image_paragraph.add_run().add_picture(str(image_path))
    caption = document.add_paragraph(
        "Figure 4. MACE validation and metadynamics results. a, Energy parity; "
        "b, energy conservation; c,d, free-energy surfaces.",
        style="SMAF Figure Caption",
    )
    caption.paragraph_format.keep_together = True
    document.save(source_path)
    output_path = normalise_document_file(source_path, root / "manuscript" / "Figure_4.docx")

    bridge.complete(
        handoff_id=receipt["handoff_id"],
        status="completed",
        summary="Created the requested Figure 4 and editable caption only.",
        output_files=["manuscript_content=manuscript/Figure_4.docx"],
    )
    collected = bridge.collect(receipt["handoff_id"])
    assert collected["verification"]["manuscript_content_docx_verified"] == [
        "manuscript/Figure_4.docx"
    ]
    assert output_path.is_file()



def test_worker_a_docx_blocks_unregistered_journal_format_profile(tmp_path: Path) -> None:
    from smaf.manuscript.formatting import normalise_document_file

    contract = {
        "document_class": "academic_section", "article_type": "original_research",
        "requested_components": ["results"],
        "explicit_exclusions": [], "journal_profile": "Example Journal",
        "no_unrequested_components": True, "no_internal_production_or_audit_material": True,
    }
    root, request_id = _project(tmp_path, contract)
    bridge = SMAFBridge(root)
    _advance_to_handoff_stage(root, request_id, target="worker_a", lane="model_worker")
    receipt = bridge.prepare(
        request_id=request_id, target="worker_a",
        objective="Prepare the requested journal-specific section.",
    )
    source = root / "manuscript" / "source_journal_profile.docx"
    source.parent.mkdir(parents=True, exist_ok=True)
    document = _blank_baseline_document(root / "manuscript" / "baseline_template.docx")
    document.add_paragraph("Results", style="Heading 1")
    document.add_paragraph("The requested result is reported here.")
    document.save(source)
    output = normalise_document_file(source, root / "manuscript" / "journal_profile.docx")

    with pytest.raises(PermissionError, match="JOURNAL_DOCX_PROFILE_GATE"):
        bridge.complete(
            handoff_id=receipt["handoff_id"],
            status="completed",
            summary="Created a journal-specific manuscript section.",
            output_files=["manuscript_content=manuscript/journal_profile.docx"],
        )
    assert output.is_file()

def test_worker_a_structured_package_requires_companion_provenance_sidecar(tmp_path: Path) -> None:
    from smaf.runtime.bridge import _compose_structured_manuscript_outputs

    root = tmp_path / "project"
    root.mkdir()
    package = root / "draft.manuscript.json"
    package.write_text(json.dumps({
        "schema_version": "1.0",
        "document": {
            "document_class": "manuscript_fragment",
            "article_type": "original_research",
            "template_id": "general_original_research_v1",
            "components": [{"slot": "results", "paragraphs": ["A result paragraph."]}],
        },
    }), encoding="utf-8")
    request = ProjectState(root).create_change_request(
        user_request="Draft the Results paragraph.", task_type="draft_section"
    )
    outputs = [{
        "kind": "manuscript_content",
        "relative_path": "draft.manuscript.json",
        "file_name": package.name,
        "size_bytes": package.stat().st_size,
        "sha256": hashlib.sha256(package.read_bytes()).hexdigest(),
    }]
    with pytest.raises(PermissionError, match="MANUSCRIPT_PROVENANCE_GATE"):
        _compose_structured_manuscript_outputs(
            root, outputs, "worker_a",
            {
                "document_class": "manuscript_fragment",
                "article_type": "original_research",
                "requested_components": ["results"],
                "journal_profile": None,
            },
            request["request_id"],
        )
