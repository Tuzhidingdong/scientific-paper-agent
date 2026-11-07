---
name: scientific-data-ingestion
description: Inventory, identify, inspect and route researcher-supplied scientific data files through existing local readers and deterministic tools before any LLM analysis.
---

# Scientific Data Ingestion

Use this skill before interpreting researcher-supplied raw or processed data, including Origin projects, spectra, diffraction, microscopy, electrochemistry, spreadsheets, computational outputs and instrument folders.

## Core rules

1. Never modify original inputs. Every conversion, normalization, preview, analysis and cache artifact must be written to a separate derived-output directory.
2. Inventory files and compute SHA-256 before reading scientific content. Preserve relative path, file size, format identification, associated sidecars and directory relationships.
3. Inspect integrations/tool_registry.json and integrations/format_registry.json before choosing a reader.
4. Prefer a suitable existing CLI/Python reader. Do not build a new parser until a third-party tool audit records why reuse/wrapping/extending is unsuitable.
5. Do not install or require Origin. For .opj / .opju, evaluate the optional Quantized clean-room reader; it is a candidate until representative files pass comparison against trusted exports.
6. Use OpenReadout as the default general instrument-file inspection route when it supports the file. It is local and deterministic; call it through CLI from the existing OpenCode execution path unless a concrete need for a separate MCP server is demonstrated.
7. Record reader name/version, format variant, assurance, warnings, assumptions, undecoded fields, calibration status, and export path.
8. For XANES/XAFS, route supported XDI/Athena data to Larch. Do not claim that Athena project import recovers chi(k) or Artemis projects.
9. For Raman, separate raw-file reading from spectral processing. Consider RamanSPy or FAIRmat pynxtools-raman only within their documented scope.
10. Never infer a format solely from an ambiguous extension such as .raw, .spc, .dat, .prj, or numeric file suffixes.
11. If no suitable parser exists, request a vendor-neutral export or author clarification; do not guess binary layouts or ask an LLM to hallucinate numeric arrays.
12. Do not send entire numerical arrays or large spectra to an LLM. Use deterministic code for parsing, statistics, baseline correction, peak detection and numerical comparisons; send compact summaries and only the relevant raw segments to Worker A.
13. Cache results using source SHA-256 + adapter/tool version + configuration + schema version. Reuse only if output files still exist and their hashes match.
14. A cache hit saves parsing work, not scientific validation. Re-check whether the current task requires independent verification of critical values.

## Recommended intake sequence

1. Run smaf-inventory --root <project-root> --output <project-root>/metadata/data_inventory.jsonl.
2. Review ambiguous/unknown formats and sidecar relationships.
3. For OpenReadout-compatible files, batch files with the same action using multiple paths and --jsonl (for example openreadout info FILE1 FILE2 --jsonl); use info/check individually for special cases. Capture one JSON envelope per file and the process exit code. Do not launch one LLM task per file.
4. Review assurance.level; inspect reasons, undecoded, assumed, inferred, and calibrations. Use strict mode where supported and appropriate.
5. Route to specialist tools only when required by the modality or an OpenReadout limitation.
6. Write a machine-readable extraction manifest before downstream analysis.
7. Create an extraction cache entry only after output artifacts have been written and hashed.
8. Produce a short ingestion report containing: inventory counts, formats, unknowns, parse failures, quality warnings, specialist-tool calls and author questions.

## Model and token policy

- Inventory, hashing, file signatures, CSV/Excel parsing, format readers, conversions, deterministic signal processing and figure generation do not require LLM calls.
- Prefer OpenReadout JSONL batch mode over repeated per-file calls when many compatible files share the same operation.
- Use a fast/low-cost coding model only when a script or adapter needs to be written or debugged.
- Call a vision model only for visual information not recoverable from structured source data (for example a scanned annotation or a complex figure).
- Worker A receives compact structured results, source locations, previews and selected raw ranges—not a repeated dump of whole files.
- Record model/provider and token usage separately from local parsing time and CPU cost.

## Required provenance

Every extracted dataset must record:
- source artifact ID, relative path and SHA-256;
- tool/adapter name and exact version;
- detected format ID and variant/version where known;
- extraction command/configuration;
- output artifact paths and SHA-256 values;
- assurance/validation status and known gaps;
- time of extraction and any human verification.

## Stop conditions

Use UNSUPPORTED_FORMAT, AMBIGUOUS_FORMAT, CORRUPT_INPUT, or INSUFFICIENT_METADATA rather than guessing. Stop automated scientific interpretation when key axes, units, sample identity, acquisition mode or calibration cannot be resolved.
