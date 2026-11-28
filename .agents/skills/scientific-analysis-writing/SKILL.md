---
name: scientific-analysis-writing
description: Legacy compatibility entry for manuscript requests. Use manuscript-writing as the authoritative task-driven writing Skill.
---

# Legacy compatibility: Scientific Analysis and Writing

This Skill name is retained so existing host configurations and saved instructions do not break.

For all manuscript drafting, revision, literature research, integration, argument restructuring, scientific review coordination and DOCX output, use `.agents/skills/manuscript-writing/SKILL.md` as the authoritative procedure.

The product scope has been narrowed:
- Read and interpret the author's already completed experimental, computational and machine-learning results when they are relevant to writing.
- Do not independently execute new scientific analysis pipelines, DFT/MD calculations, model training, plotting or figure production.
- Do not generate, redraw, edit, combine or panel-compose figures. All figure image content is author-supplied.
- Literature research is a core agent responsibility. Use the discovery, metadata verification and claim-to-source rules in `manuscript-writing`.
- Use `scientific-data-ingestion` only when needed to inventory/read supplied materials; do not turn ingestion into a prerequisite for every paragraph revision.

Do not extend this legacy Skill with new procedures. Update the canonical `manuscript-writing` Skill instead.
