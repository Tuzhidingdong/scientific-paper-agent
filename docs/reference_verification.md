# Reference metadata verification

SMAF separates three distinct questions:

1. **Structural citation binding:** does each in-text citation resolve to exactly one persistent \`REF-...\` record and one bibliography paragraph? The Composer, Bridge and final reconciliation Gate enforce this deterministically.
2. **Bibliographic metadata consistency:** do supplied DOI/title/year/author/journal/volume/issue/pages fields agree with a DOI registry? The optional Crossref checker provides a report-only comparison.
3. **Scientific source support:** does the original source actually support the sentence to which it is attached? Worker A records the excerpt and locator; Worker B independently assesses it claim by claim. Worker C remains limited to journal and submission compliance. Neither structural links nor Crossref metadata can establish source support.

## Command

Run after manuscript registration has created immutable \`REF-...\` records:

~~~powershell
smaf-reference-verify --project-root "E:\\Research\\Paper1"
~~~

Check selected references only:

~~~powershell
smaf-reference-verify --project-root "E:\\Research\\Paper1" --reference-id REF-smith2020 --reference-id REF-doe2022
~~~

Refresh cached responses:

~~~powershell
smaf-reference-verify --project-root "E:\\Research\\Paper1" --refresh
~~~

An optional contact address may be supplied explicitly or through \`SMAF_CROSSREF_MAILTO\`. SMAF does not invent one. Requests are sequential, use a descriptive User-Agent, and are cached locally for 30 days under \`data/cache/crossref/\`. The cache can be bypassed with \`--refresh\`.

The JSON report is written under \`data/audit/reference_verification_<UTC timestamp>.json\` by default. Use \`--output\` to select another project-local path. Each result contains the resolver response, retrieval timestamp, Crossref metadata, and a field-by-field comparison. The tool verifies stored Reference/package/DOCX integrity before contacting Crossref; it refuses to audit a changed registered document as though it were current.

## Result interpretation

| Outcome | Meaning | Required follow-up |
|---|---|---|
| \`metadata_consistent\` | Supplied title and year match Crossref, with no reported field mismatch | Inspect the original source; metadata consistency is not a source-support verdict |
| \`metadata_partial\` | DOI resolves but title/year coverage is incomplete | Verify against the publisher record or original source |
| \`metadata_mismatch\` | At least one supplied field differs from Crossref | Resolve the discrepancy with the author; never silently edit an immutable Reference |
| \`doi_not_found_in_crossref\` | Crossref returned no work record | Check the DOI and registration agency; this is not proof the DOI is invalid |
| \`not_checked_no_doi\` | No DOI was supplied | Verify through the original source/publisher record |
| \`rate_limited\` | Crossref returned HTTP 429 | Retry later; do not increase request concurrency |
| \`lookup_error\` | Network or non-success HTTP response | Retry after diagnosing access; preserve the report |
| \`malformed_response\` | Response did not contain a valid Crossref work object | Treat as unresolved and verify manually |

Only DOI-bearing records are sent to Crossref. Missing metadata fields are reported as \`not_supplied\` or \`missing_from_crossref\`; the tool does not fill them in. The report never updates \`verification_status\`, author metadata, DOI, or bibliography text. A mismatch is evidence for review, not permission to overwrite a registered Reference.

Crossref is one DOI registration agency, not the universal DOI authority for all records. A Crossref miss must not be reported as “invalid DOI” or “non-existent paper”. The audit is also not a correction/retraction detector and does not evaluate methodological quality, paper accessibility, or whether the source supports the cited claim. Inspect original sources and record access limitations separately.

## Reproducibility and privacy

- The response cache is project-local and is not committed automatically.
- A cached response older than 30 days is refreshed unless \`--refresh\` is used.
- The report records whether each result came from \`network\`, \`cache\`, or \`not_attempted\`.
- The optional \`mailto\` value is sent to Crossref only when provided by the author or the environment variable.
- Reference records remain append-only; corrections require a new Reference ID and a revised manuscript package/DOCX with new Passage IDs.


## Post-publication updates, corrections and retractions

For DOI-bearing References, inspect `update_status` and `update_notices` in each `smaf-reference-verify` result. Crossref exposes update relationships, including publisher- and Retraction Watch-sourced retractions. The report preserves the linked notice DOI, update type, source and update date when supplied. A retraction or expression of concern is a high-priority review item; a correction notice must be read to decide whether it affects the specific claim.

`no_update_recorded` means only that the queried Crossref response contained no `update-to` notice. It is **not** a clearance verdict: Crossref records can be incomplete, other registration agencies may hold the DOI, and notices may not have been deposited or linked. Always inspect the publisher's Crossmark/update page and available original-source notices when the claim is important. The tool does not automatically change Reference verification status or exclude a source.


## Worker B source-support audit

Worker B's structured report records one literature assessment for every reviewed Claim/Literature-EVD pair. It binds the stable REF ID, source ART ID/hash, registered excerpt and locator, and distinguishes full-text from abstract/metadata-only access. The deterministic command `smaf-review-validate` checks coverage and immutable links but does not decide whether Worker B's scientific reasoning is correct.
