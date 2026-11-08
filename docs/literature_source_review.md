# Literature source-to-claim review

SMAF separates bibliographic authenticity, original-source access, and scientific support.

1. Reference registration binds each in-text citation to a REF record and exact bibliography paragraph.
2. A Literature EVD binds the REF ID to an immutable ART copy of the inspected original/adequate source, its SHA-256, a verbatim excerpt and a page/section/figure/table/SI locator. Bridge creates a \`documents\` edge from REF to EVD; the EVD's ART source has a \`supports\` edge; EVD then supports a Claim.
3. Worker B independently reads the source and assesses each reviewed Claim/Literature-EVD pair. Worker C remains responsible only for non-scientific journal and submission compliance.
4. \`smaf-review-validate\` checks completeness and structural correspondence only. It cannot judge scientific reasoning or truth.

## Literature Evidence fields

For \`evidence_type: literature\`, the EVD source includes the ART ID, REF ID, matching SHA-256, verbatim quote (at least 15 characters), a precise page/section/figure/table/SI locator, and DOI where available. If the source copy is unavailable, do not present the EVD as verified support.

## Worker B report

Worker B returns \`review_report.json\` using \`schemas/review_report.schema.json\`. It declares all \`reviewed_claim_ids\` and an explicit \`literature_assessments\` array. There must be one assessment per reviewed Claim/Literature-EVD pair, including contradictory, irrelevant or inaccessible source material.

Assessment states:
- \`supports\`: full-text source was read and the registered excerpt supports the exact Claim.
- \`partially_supports\`: the source supports only a narrower part of the Claim; abstract-only access can only receive this or unverifiable.
- \`does_not_support\`: full text was inspected and does not establish the Claim.
- \`contradicts\`: full text provides evidence inconsistent with the Claim.
- \`unverifiable\`: source access/metadata/scope is insufficient; limitations are mandatory.

Each assessment binds Claim, EVD, REF and source ART ID/hash; repeats the registered Evidence excerpt and locator; and records access level, reasoning and limitations. Abstract-only or metadata-only access must not be reported as full-text support.

## Deterministic audit

After collecting the Worker B JSON, run:

~~~powershell
smaf-review-validate --project-root "E:\\Research\\Paper1" --report "data\\reviews\\review_report.json"
~~~

The command verifies schema, identity, complete and unique assessment coverage, REF-to-EVD graph linkage, ART hashes, excerpt agreement and locators. It writes a timestamped JSON audit under \`data/audit/\`.

\`STRUCTURALLY_VALID\` means the report is complete and bound to the registered source chain. \`VALID_WITH_UNVERIFIABLE_SOURCES\` means the report is structurally complete but at least one source could not be assessed; the author must resolve that limitation. The validator always reports \`scientific_verdict: not_assessed\`; it never upgrades Claim status, rewrites records or approves manuscript content.


## Worker B correction/retraction assessment

The reference_update_reviews array must cover every distinct REF used by reviewed Literature EVDs and match the latest local Crossref audit's file hash, outcome, update_status and notice DOI list. The deterministic validator rejects omitted or changed notice metadata. A no-known-update disposition requires an inspected publisher update page; if a linked notice cannot be assessed, retain unresolved.


## Immutable Review registration

The report-only command `smaf-review-validate` is useful for re-checks, but the normal Worker B completion handoff should use:

~~~powershell
smaf-review-register --project-root "E:\Research\Paper1" --change-request-id CR-... --report "data\reviews\worker_b_review.json"
~~~

This runs the deterministic audit and persists an immutable `REV-...` record under `data/registry/manuscript_records/reviews/`. The record binds both the Worker B report and the validation JSON by project-relative path, SHA-256 and file size; records the reviewed Claim/EVD/REF/ART IDs, recommendation and unresolved source/update items; and adds a `reviewed_by` edge from each reviewed source node. Reconciliation re-hashes both files and requires the active incoming `reviewed_by` parents to match the Review record exactly.

A registered Review is an immutable snapshot of what was reviewed. A later review pass must use a new Review ID and new report/validation files. Do not replace or edit files belonging to an earlier Review. `smaf-review-validate` remains the non-registering re-audit command.
