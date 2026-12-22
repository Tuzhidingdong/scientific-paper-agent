---
name: scientific-data-ingestion
description: Register and inspect researcher-supplied scientific files, preserve immutable source artifacts, identify formats and route them through local readers before LLM analysis.
---

# Scientific Data Ingestion

Use this skill whenever new files arrive in an existing manuscript project or the user asks to inspect previously unregistered material.

## Core rules

1. Read manuscript-project-management and docs/data_governance.md before intake.
2. Register every author-supplied file as custody_class original_as_received. This means SMAF must preserve the exact bytes; it does not mean the file is necessarily an instrument acquisition raw file.
3. Classify the scientific source independently: instrument_raw, instrument_export, author_processed, computational_output, ml_output, published_dataset, literature_document, manuscript_asset, other or unknown.
4. Never overwrite, rename, resave, reformat or process a source artifact in place. Every conversion, normalization, preview, analysis and cache artifact must be written to a separate derived-output location and registered as smaf_generated.
5. Inventory files and compute SHA-256 before reading scientific content. Preserve original filename/path, file size, receipt time, detected format, sidecars and directory relationships.
6. Inspect integrations/tool_registry.json and integrations/format_registry.json before choosing a reader.
7. Prefer a suitable existing CLI/Python reader. Do not build a new parser until a third-party tool audit records why reuse/wrapping/extending is unsuitable.
8. Do not install or require Origin. For .opj/.opju, evaluate the optional Quantized clean-room reader; do not claim full project/figure restoration until the exact capability has been evaluated.
9. Use OpenReadout as the default general instrument-file inspection route when it supports the file. Call it through the existing OpenCode execution path; do not add a separate MCP orchestration layer by default.
10. Record reader name/version, format variant, assurance, warnings, assumptions, undecoded fields, calibration status, extraction config and output hashes.
11. Never infer a format solely from ambiguous extensions such as .raw, .spc, .dat, .prj or numeric suffixes.
12. If no suitable parser exists, request a vendor-neutral export or author clarification; do not guess binary layouts or ask an LLM to hallucinate numeric arrays.
13. Do not send entire numerical arrays or large spectra to an LLM. Use deterministic code for parsing, statistics, baseline correction, peak detection and numerical comparisons; send compact summaries and selected ranges to Worker A.
14. Cache results using source SHA-256 + adapter/tool version + configuration + schema version. Reuse only when output files still exist and their hashes match.
15. A cache hit saves computation, not scientific approval or a data inclusion decision.

## Intake sequence

1. Identify new files or directories and create an intake batch ID.
2. Register new inputs through smaf-register-data. The command copies bytes into data/original_received/ without moving/deleting the author's supplied files, verifies source and stored-copy SHA-256 values, and creates one immutable artifact record per file.
   - One `smaf-register-data` invocation applies one `--source-class` value to every file in that batch. For a mixed folder containing datasets, figures, code and method documents, use `--source-class unknown` rather than assigning one scientific class to all files. The later manuscript blueprint provides a separate semantic role for each artifact.
3. Directories are traversed recursively. Exact byte duplicates receive an exact_duplicate relationship while their source copies and intake records are retained. A changed file with the same name receives a new artifact ID.
4. Inspect current records using smaf-data-status. Use smaf-data-decide only for an explicit author decision or an approved study rule.
5. Do not set quality, analysis eligibility or manuscript-use status to accepted merely because a file parsed successfully.
6. Run deterministic inventory and conservative format identification.
7. For OpenReadout-compatible files, batch files with the same action using multiple paths and --jsonl. Preserve per-file reports and non-zero exit codes.
8. Route specialist formats only through registered tools. If parsing is partial or ambiguous, retain the source and create an author-action item.
9. Create derived artifacts for exports/conversions and record all parent artifact IDs, methods, tool versions, configs and output hashes.
10. Write an ingestion report showing new files, duplicates, changed files, unknowns, parse failures, warnings and metadata gaps.
11. Leave data eligibility and manuscript inclusion undecided until the applicable quality review and author decisions are recorded.

## Duplicate and exclusion policy

- Same SHA-256 means byte-identical; keep a record of every received location and identify the canonical artifact/duplicate relationship.
- Same filename or similar values do not prove duplication.
- The agent may flag suspected duplicates, failures and outliers for review; it must not delete data or silently mark data ineligible.
- Exclusion from analysis or manuscript use requires an author decision or an approved, recorded study rule. Preserve the file and reason.

## Model and token policy

- Inventory, hashing, file signatures, copying, format readers, deterministic signal processing and figure generation do not require LLM calls.
- Prefer JSONL batch mode over repeated per-file calls.
- Worker A receives compact structured summaries and source-linked ranges, not repeated dumps of full files.
- Record model/provider and token use separately from local parsing time and CPU cost.

## Stop conditions

Use UNSUPPORTED_FORMAT, AMBIGUOUS_FORMAT, CORRUPT_INPUT, INSUFFICIENT_METADATA or AUTHOR_DECISION_REQUIRED rather than guessing. Stop interpretation when critical axes, units, sample identity, acquisition mode or calibration cannot be resolved.


## Wave 6 — mandatory delivery and governance hard gates

Declare exactly one project governance mode:
- \`full_governance\` requires the latest author-approved blueprint record in \`plans/blueprints/records/\`, its append-only approval event in \`plans/blueprints/events/\`, and at least one persistent Change Request record in \`tasks/change_requests/records/\`.
- \`streamlined\` must be explicitly recorded as \`"governance_mode": "streamlined"\` in the delivery receipt. It relaxes only project-governance records; all publication, bibliography, editorial, DOCX placement, completeness and contract gates remain mandatory.

Never replace \`smaf-ref-select\`, \`smaf-ref-render\` or \`smaf-ref-verify\` with a self-written Crossref/OpenAlex script or hand-authored reference JSON. The delivery verifier receipt must contain the standard structured \`status\`, \`format\`, \`items[].canonical_fix\`, and zero-failure/zero-retraction summary.

Never use bare \`doc.add_picture()\` to append or cluster figures at the end. Use \`smaf-manuscript-insert-figure\` to place each figure after its first in-text citation with an adjacent caption.

A whole-manuscript handoff is complete only when \`smaf-delivery-gate\` exits with code \`0\` and its JSON receipt is archived against the exact Markdown and DOCX SHA-256 values. Otherwise, do not claim completion or submission readiness.
