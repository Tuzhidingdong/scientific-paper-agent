# Upstream provenance

- Project: [AIScientists-Dev/academic-humanizer](https://github.com/AIScientists-Dev/academic-humanizer)
- Integrated upstream version: **0.3.3**
- Reviewed upstream commit: [94b88b23703bed7df507acae7d6d5876209a0cdf](https://github.com/AIScientists-Dev/academic-humanizer/commit/94b88b23703bed7df507acae7d6d5876209a0cdf)
- Upstream Skill file: [SKILL.md](https://github.com/AIScientists-Dev/academic-humanizer/blob/94b88b23703bed7df507acae7d6d5876209a0cdf/SKILL.md)
- Upstream license: MIT; the complete notice is retained in this directory's `LICENSE`.

The upstream repository's README version badge still displayed 0.3.2 when inspected, while the actual `SKILL.md` front matter and main-branch commit contained version 0.3.3. SMAF pins the actual Skill file version and commit, not the stale README badge.

## Adaptations made for SMAF

This is an integration, not a blind copy. It retains the upstream concepts of audit-before-rewrite, academic AI-tell recognition, author-voice calibration, scholarly-convention preservation, claim/evidence discipline, and a distinct proposal mode.

SMAF-specific changes:
1. The pass runs inside the existing Worker A writing task; it creates no new worker, model session, bridge handoff, or runtime dependency.
2. It is limited to newly drafted or materially revised prose within the active Change Request.
3. It preserves SMAF's stricter evidence, data-provenance, citation, and author-approval governance.
4. It does not impose a blanket ban on em dashes or arbitrary sentence-length limits.
5. It does not remove verified citations to reduce citation density.
6. It requires claim-ledger/evidence review before changing claim strength; unsupported changes are escalated rather than guessed.
7. It explicitly protects scientific notation, chemistry, methods, identifiers, and cross-references in addition to numbers and citations.

Review upstream changes before updating this pin. Do not automatically sync a newer upstream revision without checking its rules against SMAF's academic baseline and workflow.

## Runtime discovery and fallback

For OpenCode, the directory form `.agents/skills/academic-style-editing/SKILL.md` is a documented project-compatibility source. The skill ID is path-derived from the folder name: `academic-style-editing`. See the [official OpenCode Skills documentation](https://opencode.ai/docs/skills).

Project-local discovery walks from the active working directory toward the project root. Run the agent with this repository (or a descendant directory) as the active project; launching it from a parent workspace does not make it search down into sibling repositories. After adding a new skill directory, restart the active OpenCode session/service before retesting discovery. Check the active agent's skill permissions and duplicate skill IDs if discovery still fails.

SMAF does **not** require the companion skill to load through a separate `skill` tool call: the operational style rules are embedded in `.agents/skills/scientific-analysis-writing/SKILL.md`, which is the primary Worker A skill. The companion file is a detailed reference. Do not copy this skill into a global skills directory merely to bypass project-root or session-caching problems.
