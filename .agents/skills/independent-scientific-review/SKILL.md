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
