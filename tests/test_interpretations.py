from __future__ import annotations

import json
from pathlib import Path

import pytest

from smaf.project.interpretations import InterpretationRegistry, interpretation_key


def _project(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "project"
    artifact_dir = root / "data" / "registry" / "artifacts"
    artifact_dir.mkdir(parents=True)
    source = b"representative image bytes"
    import hashlib
    digest = hashlib.sha256(source).hexdigest()
    (artifact_dir / "ART-IMG-001.json").write_text(
        json.dumps({"artifact_id": "ART-IMG-001", "sha256": digest}),
        encoding="utf-8",
    )
    payload = {
        "source_artifact_id": "ART-IMG-001",
        "source_sha256": digest,
        "interpretation_type": "image_description",
        "model_provider": "opencode-go",
        "model_id": "example-vision-model",
        "prompt_version": "figure-triage-v1",
        "schema_version": "1.0.0",
        "interpretation": {
            "visual_type": "SEM",
            "observations": ["Agglomerated particles are visible."],
            "sample_identity": "unknown",
        },
        "confidence": "medium",
        "limitations": ["Scale bar could not be read reliably."],
    }
    payload_path = root / "interpretation.json"
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    return root, payload_path


def test_interpretation_is_recorded_and_reused(tmp_path: Path) -> None:
    root, payload = _project(tmp_path)
    registry = InterpretationRegistry(root)
    first = registry.record(payload)
    assert first["source_artifact_id"] == "ART-IMG-001"
    assert registry.find(first["interpretation_key"])["interpretation_id"] == first["interpretation_id"]
    with pytest.raises(FileExistsError, match="reuse it instead"):
        registry.record(payload)


def test_interpretation_rejects_source_hash_mismatch(tmp_path: Path) -> None:
    root, payload_path = _project(tmp_path)
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["source_sha256"] = "0" * 64
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="does not match"):
        InterpretationRegistry(root).record(payload_path)


def test_interpretation_key_changes_with_prompt_or_model() -> None:
    base = {
        "source_sha256": "a" * 64,
        "interpretation_type": "image_description",
        "model_provider": "opencode-go",
        "model_id": "model-a",
        "prompt_version": "v1",
        "schema_version": "1.0.0",
    }
    key = interpretation_key(**base)
    assert key != interpretation_key(**{**base, "prompt_version": "v2"})
    assert key != interpretation_key(**{**base, "model_id": "model-b"})
