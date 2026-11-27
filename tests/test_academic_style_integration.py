from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _paragraphs(text: str) -> list[str]:
    return [part for part in re.split(r"\\n\\s*\\n", text) if part.strip()]


def _has_citation_preservation_rule(text: str) -> bool:
    """Recognise equivalent citation-protection wording without pinning one sentence."""
    reference = re.compile(r"\\b(?:citations?|cited sources?|citation coverage)\\b", re.I)
    preservation = re.compile(r"\\b(?:preserv\\w*|retain\\w*|keep\\w*|maintain\\w*)\\b", re.I)
    deletion = re.compile(r"\\b(?:remov\\w*|delet\\w*|dropp?\\w*|discard\\w*|omit\\w*|stripp?\\w*)\\b", re.I)
    prohibition = re.compile(
        r"\\b(?:never|not|cannot|must not|should not|do not|does not|"
        r"prohibit\\w*|forbid\\w*|prevent\\w*)\\b",
        re.I,
    )

    for paragraph in _paragraphs(text):
        if reference.search(paragraph) and preservation.search(paragraph):
            return True
        if (
            reference.search(paragraph)
            and deletion.search(paragraph)
            and prohibition.search(paragraph)
        ):
            return True
    return False


def _has_claim_evidence_guard(text: str) -> bool:
    """Require a prohibition against claim inflation tied to evidence, not a fixed phrase."""
    claim = re.compile(r"\\bclaims?\\b", re.I)
    evidence = re.compile(r"\\beviden(?:ce|t)\\w*\\b", re.I)
    prohibition = re.compile(
        r"\\b(?:never|not|cannot|must not|should not|do not|avoid|prohibit\\w*|forbid\\w*)\\b",
        re.I,
    )
    inflation = re.compile(
        r"\\b(?:strengthen\\w*|overstat\\w*|exaggerat\\w*|exceed\\w*|"
        r"invent\\w*|inflate\\w*|stronger)\\b",
        re.I,
    )

    return any(
        claim.search(paragraph)
        and evidence.search(paragraph)
        and prohibition.search(paragraph)
        and inflation.search(paragraph)
        for paragraph in _paragraphs(text)
    )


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
    assert _has_claim_evidence_guard(writing_skill)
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
        "claim ledger",
    ):
        assert invariant in skill

    assert _has_citation_preservation_rule(skill)
    assert _has_claim_evidence_guard(skill)
    assert re.search(
        r"\\b(?:evad\\w*|bypass\\w*|disguis\\w*)\\b.{0,60}\\b(?:AI|detection|disclosure)\\b",
        skill,
        re.I | re.S,
    )


def test_semantic_guards_accept_equivalent_wording() -> None:
    citation_variants = (
        "The policy does not permit removal of verified citations.",
        "The policy never permits dropping a cited source.",
        "Citation coverage must be preserved.",
    )
    claim_variants = (
        "Never strengthen a claim beyond its linked evidence.",
        "Never invent evidence or strengthen a claim.",
        "Claims must not exceed what the available evidence supports.",
    )

    assert all(_has_citation_preservation_rule(text) for text in citation_variants)
    assert all(_has_claim_evidence_guard(text) for text in claim_variants)
