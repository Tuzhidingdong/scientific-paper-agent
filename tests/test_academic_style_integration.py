from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _heading_section(markdown: str, heading: str) -> str:
    lines = markdown.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == heading)
    except StopIteration as exc:
        raise AssertionError(f"Missing required heading: {heading}") from exc

    level = len(heading) - len(heading.lstrip("#"))
    end = len(lines)
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.startswith("#"):
            candidate = len(line) - len(line.lstrip("#"))
            if candidate and candidate <= level:
                end = i
                break
    return "\n".join(lines[start + 1:end])


def _sentences(text: str) -> list[str]:
    return [
        item.strip()
        for item in re.split(r"(?<=[.!?])\s+|[;\n]+", text)
        if item.strip()
    ]


def _has_in_session_worker_a_rule(text: str) -> bool:
    """Check the in-session Worker A boundary without requiring one sentence."""
    role_scope = re.search(
        r"\b(?:existing|same|current)\s+Worker A(?:'s)?\s+(?:writing\s+)?task\b"
        r"|\bWorker A\b.{0,80}\b(?:within|inside|as part of)\b.{0,30}"
        r"\b(?:same|existing|current)\b.{0,20}\btask\b"
        r"|\bWorker A\b.{0,80}\bin[- ]session\b",
        text,
        re.I | re.S,
    )
    no_extra_runtime = re.search(
        r"\b(?:do not|must not|never|without|no)\b.{0,60}"
        r"\b(?:(?:a|an)\s+)?(?:another|additional|separate|extra)?\s*"
        r"(?:worker|agent|model session|session)\b",
        text,
        re.I,
    )
    return bool(role_scope and no_extra_runtime)

def _has_citation_guard(text: str) -> bool:
    permission = re.compile(
        r"(?:\b(?:citations?|cited sources?|citation coverage)\b.{0,60}"
        r"\b(?:may|can|could|are allowed to|is allowed to|are permitted to|is permitted to)\b"
        r".{0,40}\b(?:be\s+)?(?:removed|deleted|dropped|omitted|discarded|stripped)\b)"
        r"|(?:\b(?:may|can|could|are allowed to|is allowed to|are permitted to|is permitted to)\b"
        r".{0,40}\b(?:remove|delete|drop|omit|discard|strip)\b.{0,50}"
        r"\b(?:citations?|cited sources?|citation coverage)\b)",
        re.I,
    )
    if permission.search(text):
        return False

    preserve = re.compile(
        r"\b(?:citation coverage|citations?|cited sources?)\b.{0,80}"
        r"\b(?:must|should|shall|is to be)\b.{0,30}\b(?:preserved|retained|kept|maintained)\b",
        re.I,
    )
    prohibit_removal = re.compile(
        r"\b(?:never|do not|must not|should not|cannot|does not permit|does not allow|prohibits?)\b"
        r".{0,80}\b(?:remov\w*|delet\w*|drop\w*|omit\w*|discard\w*|strip\w*)\b"
        r".{0,80}\b(?:citations?|cited sources?|citation coverage)\b",
        re.I,
    )
    return any(
        preserve.search(sentence) or prohibit_removal.search(sentence)
        for sentence in _sentences(text)
    )


def _has_claim_evidence_guard(text: str) -> bool:
    permission = re.compile(
        r"(?:\b(?:claims?)\b.{0,60}\b(?:may|can|could|are allowed to|is allowed to)\b"
        r".{0,30}\b(?:be\s+)?(?:strengthened|overstated|exaggerated|inflated)\b)"
        r"|(?:\b(?:may|can|could|are allowed to|is allowed to)\b.{0,40}"
        r"\b(?:strengthen|overstate|exaggerate|inflate)\b.{0,40}\bclaims?\b)",
        re.I,
    )
    if permission.search(text):
        return False

    claim = re.compile(r"\bclaims?\b", re.I)
    evidence = re.compile(r"\beviden(?:ce|t)\w*\b", re.I)
    prohibition = re.compile(
        r"\b(?:never|not|cannot|must not|should not|do not|avoid|prohibit\w*|forbid\w*)\b",
        re.I,
    )
    inflation = re.compile(
        r"\b(?:strengthen\w*|overstat\w*|exaggerat\w*|exceed\w*|"
        r"invent\w*|inflate\w*|stronger)\b",
        re.I,
    )
    return any(
        claim.search(sentence)
        and evidence.search(sentence)
        and prohibition.search(sentence)
        and inflation.search(sentence)
        for sentence in _sentences(text)
    )


def test_upstream_version_and_license_are_pinned() -> None:
    skill = _read(".agents/skills/manuscript-writing/SKILL.md")
    provenance = _read("docs/academic-style-editing/UPSTREAM.md")

    assert "Academic Humanizer 0.3.3" in skill
    assert "94b88b23703bed7df507acae7d6d5876209a0cdf" in provenance
    assert (ROOT / "docs/academic-style-editing/LICENSE").is_file()


def test_canonical_skill_contains_scoped_style_editing_policy() -> None:
    skill = _read(".agents/skills/manuscript-writing/SKILL.md")
    style = _heading_section(skill, "### Academic style editing for requested prose")

    assert "active Change Request" in style
    assert _has_in_session_worker_a_rule(style)
    assert "author-supplied writing sample" in style
    assert "arbitrary sentence-length limits" in style
    assert "em dashes" in style
    assert "AI-use detection" in style


def test_in_session_worker_a_guard_accepts_equivalent_wording() -> None:
    equivalents = (
        "The existing Worker A writing task includes this style pass; do not create another worker or model session.",
        "Worker A performs this editing within the current task, without a separate agent or session.",
        "Worker A runs this pass in-session; no additional model session is required.",
    )
    violations = (
        "Start a separate worker and model session for the style pass.",
        "This pass is executed outside the current Worker A task.",
    )

    assert all(_has_in_session_worker_a_rule(item) for item in equivalents)
    assert not any(_has_in_session_worker_a_rule(item) for item in violations)


def test_style_pass_is_wired_into_existing_worker_and_workflow() -> None:
    worker = _read("agents/worker-a-scientific-analyst-writer.md")
    workflow = _read("workflows/manuscript_from_results.yaml")
    legacy = _read(".agents/skills/scientific-analysis-writing/SKILL.md")

    assert "embedded in `.agents/skills/manuscript-writing/SKILL.md`" in worker
    assert _has_in_session_worker_a_rule(worker)
    assert "academic_style_editing" in workflow
    assert "mode: in_session_within_existing_worker_a_task" in workflow
    assert workflow.index("academic_style_editing") < workflow.index("independent_second_model_review")
    assert ".agents/skills/manuscript-writing/SKILL.md" in legacy
    assert "Integrated academic style editing rules" not in legacy
    assert not (ROOT / ".agents/skills/academic-style-editing/SKILL.md").exists()


def test_citation_guard_is_checked_only_in_normative_subsection() -> None:
    skill = _read(".agents/skills/manuscript-writing/SKILL.md")
    style = _heading_section(skill, "### Academic style editing for requested prose")
    citations = _heading_section(style, "#### Citation and bibliographic invariants")

    assert _has_citation_guard(citations)
    assert "citation keys" in citations.lower()
    assert "DOI" in citations


def test_claim_evidence_guard_is_checked_in_normative_subsection() -> None:
    skill = _read(".agents/skills/manuscript-writing/SKILL.md")
    style = _heading_section(skill, "### Academic style editing for requested prose")
    claims = _heading_section(style, "#### Claim and evidence discipline")

    assert _has_claim_evidence_guard(claims)
    assert "claim-ledger" in claims
    assert "INSUFFICIENT_EVIDENCE" in claims


def test_semantic_guards_accept_equivalent_wording_and_reject_violations() -> None:
    citation_equivalents = (
        "The policy does not permit removal of verified citations.",
        "The policy never permits dropping a cited source.",
        "Citation coverage must be preserved.",
    )
    citation_violations = (
        "Citations may be removed when shortening prose.",
        "The editor is allowed to drop verified citations.",
    )
    claim_equivalents = (
        "Never strengthen a claim beyond its linked evidence.",
        "Never invent evidence or strengthen a claim.",
        "Claims must not exceed what the available evidence supports.",
    )
    claim_violations = (
        "Claims may be strengthened beyond the available evidence.",
        "The editor may overstate claims when evidence is weak.",
    )

    assert all(_has_citation_guard(item) for item in citation_equivalents)
    assert not any(_has_citation_guard(item) for item in citation_violations)
    assert all(_has_claim_evidence_guard(item) for item in claim_equivalents)
    assert not any(_has_claim_evidence_guard(item) for item in claim_violations)


def test_contradictory_permissions_fail_even_when_a_positive_rule_remains() -> None:
    citation_text = """Verified citations must be preserved.
    The editor is allowed to drop verified citations when shortening prose."""
    claim_text = """Never strengthen claims beyond the available evidence.
    The editor may overstate claims when evidence is weak."""

    assert not _has_citation_guard(citation_text)
    assert not _has_claim_evidence_guard(claim_text)


def test_front_matter_cannot_mask_missing_or_contradictory_citation_rule() -> None:
    text = """---
description: Preserve citations and scientific meaning.
---

#### Citation and bibliographic invariants

Citations may be removed when shortening prose.
"""
    subsection = _heading_section(text, "#### Citation and bibliographic invariants")
    assert not _has_citation_guard(subsection)


def test_explicit_skill_invocation_is_mandatory_and_covers_standalone_letters() -> None:
    skill = _read(".agents/skills/manuscript-writing/SKILL.md")
    agents = _read("AGENTS.md")
    worker = _read("agents/worker-a-scientific-analyst-writer.md")
    style = _heading_section(skill, "### Academic style editing for requested prose")

    activation = _heading_section(skill, "## 0. Explicit invocation is an execution instruction")
    assert "explicitly invokes or names" in activation
    assert "Do not silently substitute generic writing judgment" in activation
    assert "journal cover letters" in activation
    assert "SMAF CLI command or project runtime is unavailable" in activation
    assert "explicitly invokes or names" in agents
    assert "mandatory" in agents.lower()
    assert "explicit user invocation" in worker.lower()
    assert "cover letters" in worker.lower()
    assert "journal cover letters" in style
    assert "editor correspondence" in style


def test_standalone_academic_artifact_uses_narrow_scope_not_full_manuscript() -> None:
    skill = _read(".agents/skills/manuscript-writing/SKILL.md")
    activation = _heading_section(skill, "## 0. Explicit invocation is an execution instruction")
    assert "artifact_specific" in activation
    assert "task_minimum" in activation
    assert "do not load a full manuscript scaffold" in activation.lower()
