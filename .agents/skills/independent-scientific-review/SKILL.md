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

## Output
Write a structured report with unique issue IDs, severity, manuscript location, finding, evidence/reason, and actionable recommendation. Separate major and minor issues. State overall recommendation and unavailable evidence.

Do not edit manuscript files. Do not perform journal formatting checks. Do not invent results or imply recommended future work has already been performed.


## Corrections, expressions of concern and retractions

For every DOI-bearing source, inspect the latest cached Crossref audit's `update_status` and `update_notices`. A retraction, partial retraction, withdrawal or expression of concern must be reported explicitly and its linked notice inspected. For a correction/erratum/corrigendum, determine whether the corrected material affects the exact cited statement, figure, table or result. `no_update_recorded` is not a clearance verdict; consult publisher notices and state any unresolved source access. Never keep a citation as unqualified support merely because Crossref returned no update notice.


## Required structured literature assessment

Every review report must include \`reviewed_claim_ids\` and \`literature_assessments\` (use an empty array when the reviewed claims have no Literature-type Evidence). For every reviewed Claim and each Literature EVD in its supporting or contradictory Evidence IDs, include exactly one assessment with the Claim ID, Evidence ID, REF ID, source ART ID and SHA-256; an assessment state (\`supports\`, \`partially_supports\`, \`does_not_support\`, \`contradicts\`, or \`unverifiable\`); source access (\`full_text\`, \`abstract_only\`, \`metadata_only\`, or \`unavailable\`); the registered source locator; the verbatim Evidence excerpt; concise reasoning; and limitations.

Do not report \`supports\` from an abstract or metadata alone. Abstract-only access can at most be \`partially_supports\` or \`unverifiable\`; metadata-only/unavailable access must be \`unverifiable\` with an explicit limitation. Report contradictory and non-supporting sources rather than hiding them. If one source is unverifiable but the Claim has other support, assess the sources separately.

Return machine-readable \`review_report.json\` conforming to \`schemas/review_report.schema.json\`. After collection, the deterministic OpenCode stage runs:

~~~powershell
smaf-review-validate --project-root <project> --report <project-relative-review_report.json>
~~~

This audit verifies complete Claim/EVD assessment coverage, REF and ART identity, source file hashes, graph links, excerpt consistency and exact locators. It reports structural validity only; it never upgrades an assessment to scientifically correct or changes the Worker B recommendation.


For each distinct REF used by the reviewed Literature EVDs, include one reference_update_reviews item. Copy the latest Crossref audit file hash, outcome, update status and notice DOI list exactly. Record whether the publisher update page was checked and whether a notice changes Claim support. An inaccessible notice remains unresolved.


## Persist the completed Review

After producing `review_report.json` inside the project, the deterministic OpenCode stage runs:

~~~powershell
smaf-review-register --project-root <project> --change-request-id <CR-ID> --report data/reviews/review_report.json
~~~

This validates the report and creates an immutable `REV-...` record linked to every reviewed Claim, Evidence, Reference and source ART node using `reviewed_by` edges. It preserves the report and validation-report SHA-256 hashes. Never edit a registered review report or its validation report; issue a new review ID for a new review pass. Use `smaf-review-validate` only when you need a non-registering re-audit.
