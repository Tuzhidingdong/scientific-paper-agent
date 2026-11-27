from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_academic_style_skill_pins_reviewed_upstream_version() -> None:
    skill = _read(".agents/skills/academic-style-editing/SKILL.md")
    provenance = _read(".agents/skills/academic-style-editing/UPSTREAM.md")

    assert "academic-humanizer" in skill
    assert "0.3.3" in skill
    assert "94b88b23703bed7df507acae7d6d5876209a0cdf" in provenance
    assert (ROOT / ".agents/skills/academic-style-editing/LICENSE").is_file()


def test_style_editing_is_wired_into_worker_a_and_workflow() -> None:
    writing_skill = _read(".agents/skills/scientific-analysis-writing/SKILL.md")
    worker_a = _read("agents/worker-a-scientific-analyst-writer.md")
    workflow = _read("workflows/manuscript_from_results.yaml")

    assert ".agents/skills/academic-style-editing/SKILL.md" in writing_skill
    assert "Integrated academic style editing rules" in writing_skill
    assert "do not require a separate `skill`-tool invocation" in writing_skill
    assert "Never strengthen a claim beyond its linked evidence" in writing_skill
    assert ".agents/skills/academic-style-editing/SKILL.md" in worker_a
    assert "academic_style_editing" in workflow
    assert "runtime_skill_tool_required: false" in workflow
    assert workflow.index("academic_style_editing") < workflow.index("apply_core_academic_baseline")


def test_style_contract_protects_scientific_and_bibliographic_content() -> None:
    skill = _read(".agents/skills/academic-style-editing/SKILL.md")
    for invariant in (
        "citation keys",
        "chemical formulae",
        "sample counts",
        "computational settings",
        "remove verified citations",
        "claim ledger",
        "evade AI-use detection",
    ):
        assert invariant in skill

    # Assert the citation-protection meaning, not one exact sentence formulation.
    assert re.search(r"does not authorise.{0,80}remove verified citations", skill, re.I | re.S)
