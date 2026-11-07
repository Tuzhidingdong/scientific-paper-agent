from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from smaf.ingestion.cache import ExtractionCache, make_cache_key
from smaf.ingestion.inventory import detect_format, inventory_directory, write_jsonl
from smaf.ingestion.openreadout import OpenReadoutUnavailable, run_openreadout, run_openreadout_batch


def test_detect_origin_magic_signatures(tmp_path: Path) -> None:
    opju = tmp_path / "project.opju"
    opju.write_bytes(b"CPYUA 4.3380 188\n")
    opj = tmp_path / "project.opj"
    opj.write_bytes(b"CPYA 4.3380 188 W64 #\n")

    assert detect_format(opju)["format_id"] == "origin_opju"
    assert detect_format(opj)["format_id"] == "origin_opj"


def test_detect_xdi_and_jcamp_headers(tmp_path: Path) -> None:
    xdi = tmp_path / "scan.dat"
    xdi.write_text("# XDI/1.0 Beamline.name\n# Column.1: energy eV\n", encoding="utf-8")
    jdx = tmp_path / "raman.jdx"
    jdx.write_text("##TITLE=Example\n##JCAMP-DX=5.01\n", encoding="utf-8")

    assert detect_format(xdi)["format_id"] == "xdi"
    assert detect_format(jdx)["format_id"] == "jcamp_dx"


def test_ambiguous_raw_and_spc_are_not_guessed(tmp_path: Path) -> None:
    raw = tmp_path / "sample.raw"
    raw.write_bytes(b"unidentified raw binary")
    spc = tmp_path / "sample.spc"
    spc.write_bytes(b"unidentified spc binary")

    assert detect_format(raw)["confidence"] == "ambiguous"
    assert detect_format(spc)["confidence"] == "ambiguous"


def test_inventory_hashes_files_and_does_not_follow_symlinks(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    raw = project / "sample.xdi"
    raw.write_text("# XDI/1.0\n", encoding="utf-8")
    ignored = project / ".git"
    ignored.mkdir()
    (ignored / "hidden.bin").write_bytes(b"ignore")
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside")
    try:
        (project / "external-link").symlink_to(outside)
    except (OSError, NotImplementedError):
        pass

    records = inventory_directory(project)
    by_path = {record["relative_path"]: record for record in records}

    assert "sample.xdi" in by_path
    assert by_path["sample.xdi"]["format"]["format_id"] == "xdi"
    assert len(by_path["sample.xdi"]["sha256"]) == 64
    assert ".git/hidden.bin" not in by_path
    if "external-link" in by_path:
        assert by_path["external-link"]["status"] == "SYMLINK_NOT_FOLLOWED"


def test_inventory_jsonl_is_stable_and_excludes_its_own_output(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "a.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    output = project / "metadata" / "inventory.jsonl"
    records = inventory_directory(project, exclude_paths=[output])
    write_jsonl(records, output)
    loaded = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert [x["relative_path"] for x in loaded] == ["a.csv"]
    assert output.read_bytes().count(b"\n") == 1


def test_cache_key_changes_with_adapter_version_and_config() -> None:
    base = {
        "source_sha256": "a" * 64,
        "adapter_id": "reader",
        "adapter_version": "1.0",
        "config": {"axis": "energy"},
    }
    key = make_cache_key(**base)
    assert key != make_cache_key(**{**base, "adapter_version": "1.1"})
    assert key != make_cache_key(**{**base, "config": {"axis": "k"}})


def test_cache_requires_existing_hash_matching_outputs(tmp_path: Path) -> None:
    project = tmp_path / "project"
    cache_dir = project / "metadata" / "cache"
    processed = project / "data" / "processed" / "curve.csv"
    processed.parent.mkdir(parents=True)
    processed.write_text("x,y\n1,2\n", encoding="utf-8")
    key = make_cache_key(
        source_sha256="b" * 64,
        adapter_id="test-reader",
        adapter_version="1.0",
        config={"baseline": "none"},
    )
    cache = ExtractionCache(cache_dir, project)
    cache.put(
        key,
        adapter_id="test-reader",
        adapter_version="1.0",
        source_sha256="b" * 64,
        config={"baseline": "none"},
        output_paths=["data/processed/curve.csv"],
        assurance="validated",
    )
    assert cache.get(key)["assurance"] == "validated"

    processed.write_text("x,y\n1,99\n", encoding="utf-8")
    assert cache.get(key) is None


def test_cache_rejects_output_path_outside_project(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("not inside project", encoding="utf-8")
    key = make_cache_key(
        source_sha256="c" * 64,
        adapter_id="reader",
        adapter_version="1",
    )
    cache = ExtractionCache(project / "cache", project)
    with pytest.raises(ValueError):
        cache.put(
            key,
            adapter_id="reader",
            adapter_version="1",
            source_sha256="c" * 64,
            config=None,
            output_paths=[outside],
        )


def test_openreadout_returns_explicit_missing_tool_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = tmp_path / "data.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    monkeypatch.setattr("smaf.ingestion.openreadout.shutil.which", lambda _: None)
    with pytest.raises(OpenReadoutUnavailable):
        run_openreadout(source)


def test_openreadout_uses_no_shell_and_preserves_exit_code(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = tmp_path / "data.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    captured: dict[str, object] = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(
            args=args,
            returncode=6,
            stdout=json.dumps({"ok": False, "error": {"code": "unsupported_feature"}}),
            stderr="",
        )

    monkeypatch.setattr("smaf.ingestion.openreadout.shutil.which", lambda _: "openreadout.exe")
    monkeypatch.setattr("smaf.ingestion.openreadout.subprocess.run", fake_run)
    result = run_openreadout(source, action="info", strict=True)

    assert result["returncode"] == 6
    assert result["ok"] is False
    assert captured["kwargs"]["shell"] is False
    assert captured["args"][-2:] == ["--strict", "--json"]


def test_openreadout_rejects_unknown_action(tmp_path: Path) -> None:
    source = tmp_path / "data.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        run_openreadout(source, action="delete")


def test_openreadout_non_json_output_is_not_silently_accepted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = tmp_path / "data.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="not json", stderr="warning")

    monkeypatch.setattr("smaf.ingestion.openreadout.shutil.which", lambda _: "openreadout")
    monkeypatch.setattr("smaf.ingestion.openreadout.subprocess.run", fake_run)
    result = run_openreadout(source)
    assert result["ok"] is False
    assert result["json_parse_error"]


def test_openreadout_strict_is_limited_to_supported_actions(tmp_path: Path) -> None:
    source = tmp_path / "data.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        run_openreadout(source, action="preview", strict=True)


def test_inventory_cli_refuses_to_write_inside_raw_directory(tmp_path: Path) -> None:
    project = tmp_path / "project"
    raw_dir = project / "data" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "sample.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    from smaf.ingestion.inventory import main

    import sys
    from unittest.mock import patch

    with patch.object(sys, "argv", ["smaf-inventory", "--root", str(project), "--output", str(raw_dir / "sample.csv")]):
        with pytest.raises(SystemExit) as error:
            main()
    assert error.value.code == 2


def test_inventory_cli_refuses_to_overwrite_non_inventory_file(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "data.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    output = project / "metadata" / "inventory.jsonl"
    output.parent.mkdir()
    output.write_text("do not overwrite", encoding="utf-8")
    from smaf.ingestion.inventory import main

    import sys
    from unittest.mock import patch

    with patch.object(sys, "argv", ["smaf-inventory", "--root", str(project), "--output", str(output)]):
        with pytest.raises(SystemExit) as error:
            main()
    assert error.value.code == 2


def test_cache_rejects_empty_output_list(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    key = make_cache_key(source_sha256="d" * 64, adapter_id="reader", adapter_version="1")
    cache = ExtractionCache(project / "cache", project)
    with pytest.raises(ValueError):
        cache.put(
            key,
            adapter_id="reader",
            adapter_version="1",
            source_sha256="d" * 64,
            config=None,
            output_paths=[],
        )


def test_cache_rejects_invalid_source_hash() -> None:
    with pytest.raises(ValueError):
        make_cache_key(source_sha256="not-a-sha", adapter_id="reader", adapter_version="1")


def test_openreadout_batch_rejects_empty_paths() -> None:
    with pytest.raises(ValueError):
        run_openreadout_batch([])


def test_openreadout_batch_parses_jsonl_and_preserves_exit_status(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    first = tmp_path / "first.csv"
    second = tmp_path / "second.csv"
    first.write_text("x,y\n1,2\n", encoding="utf-8")
    second.write_text("x,y\n3,4\n", encoding="utf-8")
    captured: dict[str, object] = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        stdout = (
            json.dumps({"ok": True, "data": {"file": "first.csv"}}) + "\n"
            + json.dumps({"ok": False, "error": {"code": "unsupported_feature"}}) + "\n"
        )
        return subprocess.CompletedProcess(args=args, returncode=6, stdout=stdout, stderr="one file refused")

    monkeypatch.setattr("smaf.ingestion.openreadout.shutil.which", lambda _: "openreadout")
    monkeypatch.setattr("smaf.ingestion.openreadout.subprocess.run", fake_run)
    result = run_openreadout_batch([first, second], action="info", strict=True)

    assert result["returncode"] == 6
    assert result["reported_files"] == 2
    assert result["ok"] is False
    assert captured["kwargs"]["shell"] is False
    assert captured["args"][-2:] == ["--strict", "--jsonl"]


def test_openreadout_batch_reports_malformed_jsonl(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = tmp_path / "file.csv"
    source.write_text("x,y\n1,2\n", encoding="utf-8")

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(args=args, returncode=0, stdout="not json\n", stderr="")

    monkeypatch.setattr("smaf.ingestion.openreadout.shutil.which", lambda _: "openreadout")
    monkeypatch.setattr("smaf.ingestion.openreadout.subprocess.run", fake_run)
    result = run_openreadout_batch([source])

    assert result["ok"] is False
    assert result["parse_errors"]
