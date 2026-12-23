---
name: independent-scientific-review
description: Independently assess scientific reasoning, analysis, interpretation, evidence, and limitations in a natural-science manuscript.
---

# Independent Scientific Review

Review as a critical but constructive domain peer reviewer.

## Inputs
Read the exact manuscript version, relevant supplied results, methods/execution records, evidence records, claim ledger, and cited sources that are available. Record unavailable material.

## Review questions
- Does the manuscript accurately describe work actually performed?
- Are Methods and supplied metadata sufficient to understand the reported work?
- Are analysis, statistics, comparisons, and uncertainty treatment appropriate?
- Does each important conclusion follow from results?
- Are causal/mechanistic statements stronger than the evidence allows?
- Are alternatives, contradictions, and limitations considered?
- Are literature statements accurate and supported by primary sources?
- Are novelty and significance claims proportionate?
- Do abstract, results, discussion, figures, and conclusion agree?

## Mandatory editorial-integrity evidence
Before recommending submission readiness, confirm that the exact reviewed manuscript version has a passing `smaf-editorial-audit` report (implementation `smaf.editorial_gates`; normative rules `docs/editorial_integrity_gates.md`). The gate covers zero jargon/placeholders, cross-section numeric consistency, pure black `#000000` fonts, a single `φ` code point and the absence of code-style notation. A missing, stale or failing report is a blocking issue: record it with the report path and failing items. Do not edit the manuscript to fix gate failures.

## Output
Write a structured report with unique issue IDs, severity, manuscript location, finding, evidence/reason, and actionable recommendation. Separate major and minor issues. State overall recommendation and unavailable evidence.

Do not edit manuscript files. Do not perform journal formatting checks. Do not invent results or imply recommended future work has already been performed.

## Mandatory reference-integrity evidence

Before recommending scientific submission readiness, inspect the bibliography integrity JSON for the exact reviewed manuscript version. The references must have been generated from canonical DOI records and checked with smaf-ref-verify. Require summary.failed == 0 and summary.retracted == 0. A missing, stale, non-zero or unavailable report is a blocking review finding. A suggested DOI or a citation that merely looks plausible is not evidence of verification. Do not silently repair references; report discrepancies for Worker A to resolve from canonical source metadata.


## Mandatory Wave 2 editorial zero-leak and citation gates

Run smaf-editorial-audit on the exact manuscript version before sign-off.
Default English mode requires zero CJK characters, rejects raw decimals with
more than six places (except explicitly annotated Ha/Hartree energies), empty
or case-insensitive duplicate headings, and pipeline/editorial residue. The
DOCX fallback scans body text, tables, headers and footers for raw underscores,
carets, standalone um/xi, and ASCII (A) residue.

For Supporting Information, use --si-mode: first citation appearances must be
S1…SK; any main-text citation must have a separate-numbering explanation under
## References. Use --check-methods-citations to require citations in Methods
and beside each detected methodology keyword. A configured deprecated
registry scans the main text, SI, tables and provenance/traceability artifacts;
any retired value/module hit is a mandatory FAIL. Exemptions must be exact and
narrowly scoped; methods_allow applies only inside Methods sections.


## Wave 6 — mandatory delivery and governance hard gates

Declare exactly one project governance mode:
- `full_governance` requires the latest author-approved blueprint record in `plans/blueprints/records/`, its append-only approval event in `plans/blueprints/events/`, and at least one persistent Change Request record in `tasks/change_requests/records/`.
- `streamlined` must be explicitly recorded as `"governance_mode": "streamlined"` in the delivery receipt. It relaxes only project-governance records; all publication, bibliography, editorial, DOCX placement, completeness and contract gates remain mandatory.

Never replace `smaf-ref-select`, `smaf-ref-render` or `smaf-ref-verify` with a self-written Crossref/OpenAlex script or hand-authored reference JSON. The delivery verifier receipt must contain the standard structured `status`, `format`, `items[].canonical_fix`, and zero-failure/zero-retraction summary.

Never use bare `doc.add_picture()` to append or cluster figures at the end. Use `smaf-manuscript-insert-figure` to place each figure after its first in-text citation with an adjacent caption.

A whole-manuscript handoff is complete only when `smaf-delivery-gate` exits with code `0` and its JSON receipt is archived against the exact Markdown and DOCX SHA-256 values. Otherwise, do not claim completion or submission readiness.


## Wave 7 — reference closure and Methods evidence review

A passing reference-verification report must explicitly show
summary.failed == 0, summary.retracted == 0, summary.unverified == 0 and
summary.duplicates == 0. Check duplicate_pairs and item-level
manual_review_required/suspected_hallucination flags as part of the review;
a temporary lookup failure is not proof of hallucination, but remains a
blocking UNVERIFIED_NEEDS_REVIEW item. A definitive DOI HTTP 404 is a
MISSING_OR_INVALID_DOI suspected-hallucination finding.

Verify bidirectional closure: every numeric in-text citation resolves to a
numbered ## References entry, every numbered entry is cited, and numbering
is unique, ordered and gap-free from 1. A full research article ordinarily
requires at least 30 unique references (communication: 15; review: 60) and at
least six cited Methods sources (communication: three). The verifier's total
must be at least the unique body-citation count and equal the bibliography
entry count.

Independently inspect Methods sentences for source support of every reported
software and full parameter/protocol choice: force fields and water models,
thermostats/barostats, electrostatics, sampling/convergence and solvation,
experimental preparation and data/spectral fitting. A citation in the next
sentence does not support an uncited method sentence. Protocol-transfer
phrases such as "adapted from", "modified from", "according to", "following
the procedure" and "previously reported" need a same-sentence citation.
Treat under_cited_method_sentence warnings (three or more distinct method
keywords with one citation) as an author/source-recovery query, not as proof
that the cited paper supports every parameter.
