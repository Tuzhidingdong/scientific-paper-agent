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
registration event, then evaluates the typed graph links and source-artifact hashes.
The graph records relationships; it does not decide whether a scientific claim is
true or whether evidence is scientifically sufficient. Those remain author/editor
judgements.

Projects with legacy claim/evidence graph nodes but no persistent records will fail
closed when those nodes enter the reconciliation impact scope. Migrate those records
before attempting to complete that final gate.
