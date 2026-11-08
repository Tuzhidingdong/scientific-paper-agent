# Structured manuscript evidence integration

Every Worker A structured manuscript content package has a companion
`*.provenance.json` sidecar. The prose schema remains unchanged; the sidecar
contains canonical Claim and Evidence records and explicit graph bindings.

## Registration

```powershell
smaf-manuscript-register --project-root <project> --change-request-id <CR-ID> --content-package <relative-path-to-file.manuscript.json> --provenance-package <relative-path-to-file.provenance.json> --docx <relative-path-to-final.docx>
```

The content package also contains `passage_bindings`: stable Passage IDs, slot/index, Claim IDs, Figure/Table IDs and optional citation keys. The sidecar's `paragraph_bindings` must match those slot/index/Claim ID relationships exactly.

The sidecar contains:
- `content_package`: exact project-relative package path and SHA-256;
- `evidence_records` and `claim_records`: complete records validated against canonical schemas;
- `evidence_sources`: mapping from each EVD to existing registered ART/analysis nodes;
- `paragraph_bindings`: zero-based paragraph positions mapped to one or more CLM IDs.

The Bridge calls the same deterministic registration API after the structured DOCX
has been composed and before it accepts the completed writing handoff. It checks
package hashes, schemas, ID references, source-node types and paragraph bindings,
then registers EVD/CLM records, typed `supports` edges and immutable TXT Passage
records bound to the composed DOCX paragraph bookmarks, exact text, content-package
hash and final DOCX hash. Claim/Figure-to-Passage edges are Change Request-owned
`described_by` relationships. The content JSON is not modified during registration. The CLI above is reserved for offline/manual
registration outside a Bridge writing handoff; do not run it for a package already
registered by the Bridge, because record IDs are immutable.

This first integration profile only accepts `supported` or `partially_supported`
claims and requires supporting EVD records. Those EVD records must trace to registered
project ART/analysis nodes. Literature and author-statement evidence remain valid
canonical record types, but this project-data integration profile does not pretend
they are ART ancestry; do not fabricate ART nodes for them.

A graph edge means a relationship was declared and recorded; it does not prove the
scientific interpretation is correct. Scientific validity, proportional wording,
uncertainty and author approval remain human-review responsibilities. Provenance
IDs stay outside manuscript prose unless the author requests otherwise.

## Handoff outputs

Return both files:
- `*.manuscript.json` with kind `manuscript_content`;
- `*.provenance.json` with kind `manuscript_provenance`.

The Bridge requires and registers the pair before accepting the structured writing
handoff and composing the DOCX.


For cited literature, the Worker A content package also carries one `references` record per citation ID. Each item binds a stable `REF-...` ID and citation key to exact in-text forms and one exact bibliography paragraph. The Composer bookmarks bibliography paragraphs; Bridge registers immutable References and `cited_by` edges automatically. The deterministic gate verifies structural citation linkage and byte integrity only; it does not resolve DOIs or judge literature support.


For literature-derived support, do not use a DOI string alone as an Evidence source. Register the inspected source PDF as an immutable ART copy, then create a literature EVD with `source.reference_id`, that ART ID in `path_or_identifier`, the matching ART SHA-256, a verbatim excerpt, and a page/section/figure/table/SI locator. Map the ART ID in the provenance sidecar's `evidence_sources`. Bridge adds the Reference-to-Evidence `documents` edge and validates that the REF DOI matches the source DOI when both are available. If the original or adequate source copy is not accessible, do not claim the literature EVD is verified support.
