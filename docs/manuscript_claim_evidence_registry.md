# Append-only manuscript claim and evidence records

SMAF stores manuscript claim/evidence content separately from dependency-graph
nodes. The canonical contracts remain:

- `schemas/claim_record.schema.json`
- `schemas/evidence_record.schema.json`

Register a JSON record against an existing Change Request:

```powershell
smaf-manuscript-record --project-root <project> --change-request-id <CR-ID> register-evidence --record-json <evidence.json>
smaf-manuscript-record --project-root <project> --change-request-id <CR-ID> register-claim --record-json <claim.json>
```

The registry validates the complete JSON object against its canonical Draft 2020-12
Schema, writes it once under `data/registry/manuscript_records/{evidence,claims}/`,
and appends a registration event containing the record SHA-256 and Change Request ID.
It also registers the matching `evidence` or `claim` dependency node. Existing IDs
cannot be replaced; corrections require a new record ID and explicit graph updates.

The final dependency-reconciliation gate reopens every affected claim/evidence
record, validates its Schema again, verifies the event-to-record hash and unique
registration event, checks that the record and dependency-node registration share
the same Change Request, then evaluates the typed graph links and source-artifact
hashes. For every touched claim, `supporting_evidence_ids` must match every and
only the active incoming `supports` edges from evidence nodes. Those linked
evidence records are also validated even when they are outside the downstream
impact set.
The graph records relationships; it does not decide whether a scientific claim is
true or whether evidence is scientifically sufficient. Those remain author/editor
judgements.

Projects with legacy claim/evidence graph nodes but no persistent records will fail
closed when those nodes enter the reconciliation impact scope. Migrate those records
before attempting to complete that final gate.


### Evidence-to-ART source binding

For evidence types derived from project data (`supplied_data`, `derived_analysis`,
`computational_output`, and `ml_output`), `source.path_or_identifier` must
resolve exactly to a registered ART ID or its exact project-relative path.
The record must include `source.sha256`, which must match the ART record; the
actual stored bytes are re-hashed and their size checked during final
reconciliation. File-name-only matching is deliberately unsupported.

Literature, author-statement and interpretation sources may retain external
identifiers (for example DOI or URL). If they explicitly identify an ART ID or
registered ART path, the same hash binding is enforced. This structural check
does not assess whether the cited source scientifically supports the claim.

### Change Request ownership of provenance edges

Every active edge used by the Claim/Evidence/Figure/Manuscript provenance
validator must carry the Change Request ID that registered its downstream
node. This is an ownership rule for the relationship, not a requirement that
both endpoint records were created in the same task.

Consequently, a new Change Request may reuse an older registered Evidence
record in a new Claim, provided the new Evidence-to-Claim edge is registered
under the new Claim's Change Request. The evidence's original source links
remain bound to the Evidence record's own Change Request. This preserves
cross-task reuse without silently reassigning ownership of older records.


### Persistent Figure/Table records

Every Figure/Table dependency node must have one immutable `FIG-...` record under `data/registry/manuscript_records/figures/`. Register it through `smaf-manuscript-record register-figure` after the figure export and QC report are complete. The record binds:

- version, kind, caption and approved FigureSpec;
- exact source ART IDs and Claim IDs;
- plotting script path, SHA-256 and byte size;
- PDF, SVG, TIFF, PNG and QC JSON paths, SHA-256 hashes and byte sizes.

Final reconciliation re-hashes the script and every export, validates source ART bytes, checks that the QC report names the same source ART IDs, source hashes and script hash, and requires recorded Claim IDs to match active incoming `illustrates` edges. A correction creates a new Figure record ID/version; registered records are never overwritten. This structural binding does not assess visual quality or scientific correctness; the figure QC gate and author visual review remain separate requirements.

### Persistent Manuscript Passage records

Argument-bearing manuscript paragraphs are represented by `TXT-...` records under `data/registry/manuscript_records/passages/`. The content package declares `passage_bindings` (slot, zero-based paragraph index, Claim IDs, Figure/Table IDs and optional `REF-...` citation IDs). The Composer writes a deterministic bookmark into each bound paragraph. After the final DOCX has passed content and formatting QC, use:

```powershell
smaf-manuscript-record --project-root <project> --change-request-id <CR-ID> register-passages --content-package <package.json> --docx <final.docx>
```

The command creates the immutable passage records and `described_by` edges from each declared Claim/Figure to its passage. Each record stores the exact text and text hash, content-package and DOCX paths/hashes/sizes, bookmark, paragraph coordinates and declared links. Reconciliation re-hashes the package and DOCX, verifies the bookmark resolves to exactly one paragraph with the same text, and requires `claim_ids` and `figure_ids` to match every and only active incoming graph links. The passage's parent Claim/Figure records are also revalidated. A document edit requires a new DOCX/package version and new passage IDs; never overwrite registered records.

`citation_ids` are no longer free-form metadata: each value must resolve to one persistent `REF-...` record. Both the Bridge handoff and standalone `register-passages` command register References together with Passages. Structural linkage and byte integrity do not establish DOI authenticity or prove that a source supports the sentence.

### Bridge registration and standalone registration

For a Worker A structured manuscript handoff, the Bridge registers the content/provenance pair after it composes the DOCX and completes deterministic content, formatting and template QC. The content package's `passage_bindings` must match the provenance sidecar's `paragraph_bindings` for every bound paragraph. The Bridge then creates immutable Passage records bound to the final DOCX and adds the graph links. Do not manually register the same Bridge-generated package a second time.

For standalone/manual integration, `smaf-manuscript-register` also requires the final DOCX path (`--docx`) so Passage records are tied to the actual document. For a DOCX composed without the provenance sidecar workflow, use `smaf-manuscript-record register-passages`.


### Persistent bibliographic Reference records

When a passage contains citations, the content package declares a top-level `references` array. Each item has a stable `REF-...` ID, a unique `citation_key`, exact `in_text_forms`, source type, exact bibliography text and its zero-based index in the `references` component, plus an explicit `verification_status`. Optional metadata includes authors, year, title, container, volume, issue, pages, DOI and URL. Every used citation ID must have exactly one Reference record; unused Reference records and unbound bibliography paragraphs are rejected.

The Composer writes a stable Word bookmark into each bibliography paragraph. The shared Passage registration path creates immutable records under `data/registry/manuscript_records/references/` and `cited_by` edges from each Reference to every passage that cites it; this applies to both Bridge and standalone registration. Reconciliation checks package/DOCX hashes, exact bibliography text/index/bookmark, declared in-text forms in every citing passage, and exact agreement between passage `citation_ids` and active graph edges. A changed reference or manuscript requires a new package/DOCX and new IDs; never edit a registered package or DOCX in place.

`verification_status` is author-supplied metadata (`unverified`, `author_confirmed`, or `metadata_crosschecked`); registration never promotes it automatically. The optional `smaf-reference-verify` command compares supplied DOI metadata with Crossref and saves a timestamped report without changing immutable Reference records. Crossref misses do not prove an invalid DOI or absence from another registration agency, and metadata matches do not prove that a source supports the attached claim.


### Literature Evidence must bind to a locally registered source copy

A literature-type EVD is not just a DOI or bibliography item. It must carry:

- `source.reference_id`: the stable REF record used by the manuscript;
- `source.path_or_identifier`: the registered ART ID or exact project-relative path of the inspected source copy;
- `source.sha256`: the exact ART source-file hash;
- `source.quote`: a verbatim source excerpt of at least 15 characters;
- at least one precise locator: page, section, figure, table or Supporting Information location.

The Bridge requires the ART source to appear in the provenance sidecar's evidence-source mapping and creates a `REF -> EVD` `documents` edge. The graph therefore distinguishes a cited bibliography item from the actual local source copy used as evidence. Reconciliation verifies the REF record, DOI agreement when present, ART registration/hash, quote metadata and graph edge. A literature EVD without an accessible source copy is not accepted as evidence supporting an integrated manuscript Claim; leave the claim unresolved or record it as an author question rather than treating metadata as source evidence.

The excerpt and locator are author/Worker A supplied transcription metadata. The hash proves which file was registered, not that the excerpt was transcribed correctly or that it supports the claim; Worker B performs the independent source reading and scientific assessment.
