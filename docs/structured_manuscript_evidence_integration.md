# Structured manuscript evidence integration

Every Worker A structured manuscript content package has a companion
`*.provenance.json` sidecar. The prose schema remains unchanged; the sidecar
contains canonical Claim and Evidence records and explicit graph bindings.

## Registration

```powershell
smaf-manuscript-register --project-root <project> --change-request-id <CR-ID> --content-package <relative-path-to-file.manuscript.json> --provenance-package <relative-path-to-file.provenance.json>
```

The sidecar contains:
- `content_package`: exact project-relative package path and SHA-256;
- `evidence_records` and `claim_records`: complete records validated against canonical schemas;
- `evidence_sources`: mapping from each EVD to existing registered ART/analysis nodes;
- `paragraph_bindings`: zero-based paragraph positions mapped to one or more CLM IDs.

The Bridge calls the same deterministic registration API after the structured DOCX
has been composed and before it accepts the completed writing handoff. It checks
package hashes, schemas, ID references, source-node types and paragraph bindings,
then registers EVD records, CLM records, typed `supports` edges and deterministic
manuscript-passage nodes. The content JSON is not modified, so the existing DOCX
Composer contract remains stable. The CLI above is reserved for offline/manual
registration outside a Bridge writing handoff; do not run it before the Bridge for the
same package, because record IDs are immutable.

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
