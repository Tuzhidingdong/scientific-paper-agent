# Academic style editing: upstream provenance

- Upstream project: [AIScientists-Dev/academic-humanizer](https://github.com/AIScientists-Dev/academic-humanizer)
- Integrated upstream Skill version: **0.3.3**
- Reviewed upstream commit: [94b88b23703bed7df507acae7d6d5876209a0cdf](https://github.com/AIScientists-Dev/academic-humanizer/commit/94b88b23703bed7df507acae7d6d5876209a0cdf)
- Upstream Skill source: [SKILL.md](https://github.com/AIScientists-Dev/academic-humanizer/blob/94b88b23703bed7df507acae7d6d5876209a0cdf/SKILL.md)
- License: MIT; the original notice is retained in this directory's `LICENSE`.

The upstream README version badge displayed 0.3.2 when reviewed, while the actual Skill front matter and source commit contained 0.3.3. The integration therefore pins the actual Skill content and reviewed commit rather than the stale badge.

## Adaptation in SMAF

SMAF integrates the academic-editing principles directly into the canonical `.agents/skills/manuscript-writing/SKILL.md`. The former `scientific-analysis-writing` entry remains a short compatibility redirect to this canonical Skill; it is not extended with a parallel procedure. There is no second runtime academic-style Skill.

The adaptation retains audit-before-rewrite, selective editing, author-voice calibration, academic prose-pattern recognition, preservation of scholarly conventions, claim/evidence discipline, and a distinct funding-proposal mode. SMAF-specific safeguards include:

1. Run the style pass inside the existing Worker A task, only for prose drafted or materially revised within the active Change Request.
2. Preserve scientific values and notation, methods, identifiers, citations and claim-to-source relationships.
3. Never remove verified citations to reduce citation density.
4. Never strengthen a claim beyond linked evidence or silently turn an interpretation into an observation or causation claim.
5. Preserve author-supplied figure images; newly written or materially revised caption prose may be edited.
6. Do not impose a blanket em-dash ban, arbitrary sentence-length limits, or a generic/casual "human" voice.
7. Do not use the pass to evade AI detection or bypass journal/funder disclosure requirements.

Review future upstream changes before updating this pin. Do not automatically import newer rules without checking compatibility with SMAF's writing scope and scientific safeguards.
