---
name: scientific-analysis-writing
description: Analyse researcher-supplied results, interpret evidence and draft or revise requested scientific manuscript content.
---

# Scientific Analysis and Writing

Use this Skill for scientific interpretation, data analysis, manuscript drafting, revision and integration.

## Workflow

1. Start with manuscript-project-management and the active scoped Change Request.
2. Reuse registered source files and cached interpretations. Re-interpret only when source hashes or the required interpretation have changed.
3. Preserve unknown units, conditions, software versions, sample counts and provenance. Never invent data, citations, experimental details or author facts.
4. Use deterministic tools for parsing, processing, fitting, statistics and plotting. Do not send large raw arrays to an LLM.
5. Before drafting or revising prose, prepare a companion `*.provenance.json` for each `*.manuscript.json`. Include complete Schema-valid `evidence_records` and `claim_records`; map every EVD to existing registered ART/analysis source nodes in `evidence_sources`; bind evidence-bearing paragraphs by `slot` and zero-based `paragraph_index` to one or more CLM IDs in `paragraph_bindings`. Record the exact content package SHA-256 in `content_package`.
6. Return the sidecar as an output of kind `manuscript_provenance` alongside the content package. The Bridge automatically validates and registers the pair before accepting the completed writing handoff. Do not run the registration CLI before that same handoff (it would create duplicate immutable IDs), manually create CLM/EVD graph nodes, or claim registration before Bridge success. The `smaf-manuscript-register` CLI is for a separate offline/manual registration workflow only.
7. Only `supported` and `partially_supported` claims with linked evidence may be integrated as manuscript prose. Preserve limitations and contradictory evidence; unresolved or contradicted claims must not be presented as supported findings. Literature/author-statement evidence must not be disguised as project ART ancestry.
8. Do not draft or produce final figures before the latest manuscript blueprint is approved.
9. Work only on the requested components. Preserve unaffected manuscript content and project artifacts.

## Manuscript content output

For supported GENERAL_BASELINE text tasks, return one `*.manuscript.json` package conforming to `schemas/manuscript_content_package.schema.json`. Its semantic slots must match the Change Request exactly. Do not author the final DOCX or specify Word formatting.

The paired DOCX template and slot registry define the document layout and style mapping. The runtime Bridge composes the DOCX using `smaf-manuscript-compose`. Read `docs/structured_manuscript_generation.md` for the package and template pair.

Return academic content only in the package. Artifact provenance, evidence links, hashes, execution notes and QC results belong in project records, not manuscript prose. Scientific validity and evidence support remain subject to the existing claim/evidence workflow and author review.

## Author and front matter

Before creating or revising author metadata, affiliations, correspondence or declarations, use `schemas/manuscript_metadata.schema.json` and `templates/manuscript_metadata.yaml`. Read `docs/author_and_front_matter_standard.md`. Names, author order, affiliations, ORCID, contribution roles and declarations must be author-confirmed; unknown facts remain unresolved.

## Figures and tables

The single-figure drawing and multi-panel composition standards are a separate workflow increment and are not changed by the text Composer. Continue using the existing exporter/QC workflow until those standards are revised.

## Final integration

Return the structured content package and other explicitly requested outputs. The Bridge creates and verifies the DOCX. Do not add unrequested manuscript sections or production/audit material to the academic document.


## Persistent References and in-text citations

For each cited source, assign one stable `REF-...` ID and a unique citation key. Keep exact bibliography text in a dedicated `references` component, and declare a top-level `references` entry containing its paragraph index, exact in-text citation forms and available bibliographic metadata. Every Passage `citation_ids` value must resolve to exactly one Reference record, and the declared in-text form must occur in each bound paragraph. Do not invent DOI, URLs, authors, issue/page data or verification status. Use `unverified` unless the author has explicitly confirmed or independently cross-checked the metadata. Structural registration is not proof of DOI authenticity or literature support.
