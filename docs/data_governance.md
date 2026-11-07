# SMAF Project Data Governance

## 1. Three distinct classifications

Never use the word "raw" as the only data classification. Each artifact has at least three independent properties.

### A. Scientific source class

- instrument_raw: native acquisition output from an instrument, where known.
- instrument_export: an instrument-software export or converted output.
- author_processed: data already processed by the researcher before SMAF received it.
- computational_output: output from a researcher-run calculation or simulation.
- ml_output: output from a researcher-run model or training/evaluation pipeline.
- published_dataset: data obtained from a publication or repository.
- literature_document: article, SI, standard or other source document.
- manuscript_asset: researcher-supplied figure, table, caption or draft.
- other / unknown: not yet classified.

### B. Custody class

- original_as_received: exact bytes supplied by the researcher or imported from a named source. SMAF must never modify this artifact.
- smaf_generated: a derived artifact created by SMAF from one or more registered inputs.

A file can be author_processed and still be original_as_received. "Original as received" means unchanged by SMAF; it does not claim that the file is an untouched instrument acquisition.

### C. Scientific-use state

Track quality, analysis eligibility and manuscript use separately:
- Quality: not_assessed, acceptable, acceptable_with_caveat, suspect, failed_qc, unreadable.
- Analysis eligibility: not_assessed, eligible, eligible_with_caveat, ineligible, pending_author_decision.
- Manuscript use: undecided, candidate, used, not_used, pending_author_decision.

A file can be readable but scientifically suspect; acceptable for exploratory analysis but not for a final claim; or valid data that are simply outside the scope of the manuscript.

## 2. Immutable source-of-record policy

1. Every file supplied by the author is registered as original_as_received, even if the researcher says it was previously processed.
2. Preserve the exact bytes, original filename, received path, received time, file size and SHA-256.
3. Do not rename, resave, reformat, normalize, baseline-correct, annotate, or overwrite a source artifact.
4. Any conversion, parsing export, cleaning, filtering, normalization, peak fitting, plotting table or other transformation creates a new smaf_generated artifact.
5. Each derived artifact records all parent artifact IDs, processing activity, parameters/configuration, software/tool version, timestamp, output hash and limitations.
6. If the author later supplies a changed file under the same filename, register a new artifact. Never replace the previous bytes.
7. Keep source and derived data in separate directories. A file extension or folder name alone never determines its provenance.

Recommended project layout:

data/
- original_received/ — exact copies of all user-supplied files, grouped by intake batch if useful.
- derived/ — SMAF-generated copies, exports, normalized tables and intermediate arrays.
- registry/artifacts/ — immutable artifact metadata records.
- registry/decisions/ — append-only human/agent data decisions.
- registry/events/ — append-only intake and lifecycle events.

The registry is authoritative. Moving a file is not a substitute for updating its registry record and relationships.

## 3. Intake batches and relationships

Files may arrive at any time. Every intake creates a batch ID and records:
- who supplied it and when;
- original source paths and names;
- whether files arrived as individual files, directories, archives or sidecar groups;
- content hashes and detected formats;
- links to an existing sample, experiment, batch, dataset or manuscript task when known.

Represent relationships explicitly:
- derived_from: a processed artifact was generated from these parent artifacts;
- same_measurement_as: different exports of the same measurement;
- exact_duplicate_of: byte-identical file (same SHA-256);
- suspected_duplicate_of: likely duplicate pending review;
- supersedes: author identifies a newer/corrected version;
- associated_sidecar_of: file belongs to a multi-file instrument record;
- same_sample_or_condition_as: experimental relationship.

Do not equate same filename, similar values or same sample name with an exact duplicate. Exact duplicates are identified by content hash. Semantic/measurement duplicates require metadata or author confirmation.

## 4. Data quality and exclusion decisions

Never delete, hide or silently discard data because they are inconvenient, poor quality, duplicated, unexpected or unused.

Use a decision record for each meaningful classification change. It contains the artifact ID, previous state, new state, reason, decision authority, timestamp and supporting evidence.

Agent authority:
- The agent may report objective observations (file unreadable, parse warning, missing columns, identical hash, metadata conflict).
- The agent may flag suspect, failed_qc_candidate or suspected_duplicate for review, explaining the rule and evidence.
- Exact byte duplicates may be labelled deterministically as exact_duplicate_of, but the file and its path remain recorded.
- The agent must not silently discard statistical outliers, experimental failures, inconsistent replicates or inconvenient results.
- Exclusion from analysis or manuscript use requires an explicit author decision or a pre-approved, documented study rule. Preserve the excluded artifact and exclusion reason.
- Distinguish "not used in this manuscript" from "invalid data". Unused data can remain valid.

An exclusion decision must not erase a value from the audit trail. The manuscript must not cherry-pick selectively; exclusions and their rationale must be reported when scientifically or journal-conditionally material.

## 5. Dataset and measurement identity

A file is not necessarily a dataset, and a dataset is not necessarily one file. Preserve:
- project-level dataset IDs;
- sample IDs and sample aliases;
- experiment/batch/run IDs;
- technical and independent replicate identity;
- instrument and software metadata;
- measurement conditions, units and timestamps;
- file-family/sidecar relationships.

When replicate independence is unknown, record unknown; do not assume that repeated rows or repeated scans are independent experimental replicates.

## 6. Append-only history and rollback

The artifact record is not edited in place to rewrite history. State changes are appended as decision/event records. A current-state view may be materialized from the history, but the event history remains authoritative.

Use content hashes and version relationships to:
- detect changed files;
- distinguish exact duplicates from later versions;
- invalidate dependent analyses when their inputs change;
- restore previous manuscript/data snapshots;
- explain why a data item was included, excluded or superseded.

A cache hit is a computational optimization, not a scientific approval.

## 7. Available registry commands

The current Python package provides three local commands:
- smaf-register-data: copy supplied files into data/original_received/, verify byte hashes, create artifact records and detect exact duplicates.
- smaf-data-status: reconstruct current quality, eligibility, manuscript-use and duplicate states from the artifact record plus decision history.
- smaf-data-decide: append an author-approved or pre-approved-rule decision. The command refuses agent-originated decisions to include/exclude data from analysis or manuscript use.

Example:

    smaf-register-data --project-root PROJECT --file INCOMING_FOLDER --source-class instrument_raw --received-from instrument_system
    smaf-data-status --project-root PROJECT
    smaf-data-decide --project-root PROJECT --artifact-id ART-ID --decision-type manuscript_use --new-value not_used --reason "Author rationale" --decided-by author --author-approval

The registry stores one JSON artifact record, decision record or event per file. These records are not edited in place. This is the initial local registry implementation; automatic dependency propagation and full project-state materialization are not yet implemented.

## 8. Confidentiality and storage

Research data remain in the user's project workspace and do not belong in the SMAF framework repository. Use .gitignore and/or a separate private project repository. Do not publish original datasets, author information, credentials, or confidential manuscripts as part of framework development.

Backups should preserve both source bytes and the registry/event history. The user remains the owner of original research data and decisions about sharing.
