# SMAF quickstart

## 1. Create a research project workspace

Copy the contents of templates/ into a separate project workspace. Keep private research data out of this framework repository.

Complete project.yaml and create a researcher brief. Record provenance and scope for each supplied result file. Keep original instrument files under data/raw/ and direct all conversions/analyses to data/processed/ or another derived-output directory.

## 2. Connect the agent runtime

- Make this repository root available to Antigravity and OpenCode.
- Ensure both runtimes can discover .agents/skills/.
- Map the three role descriptions in agents/ to Antigravity/OpenCode agent configuration.
- Treat AGENTS.md as shared project-level operating guidance.
- Use the existing Worker Manager as an execution backend; do not duplicate its job/session database in SMAF.

The role Markdown files are portable instructions, not automatic platform configuration. A runtime adapter is still required to launch sessions and pass task contracts.

## 3. Install the SMAF core utilities

Use a supported Python 3.11+ environment:

    python -m pip install -e ".[dev,validation]"
    smaf-inventory --help
    python -m pytest -q

The core package has no mandatory third-party instrument-reader dependencies. Optional readers are registered separately and are not installed automatically.

## 4. Inventory research data

Run the deterministic inventory before asking a model to inspect data:

    smaf-inventory --root "E:\Research\MyProject" --output "E:\Research\MyProject\metadata\data_inventory.jsonl"

This walks files, records file size and SHA-256, identifies conservative format hints, and does not follow symlinks. Ambiguous extensions remain ambiguous. The inventory does not decode scientific data or validate instrument semantics.

## 5. Optional OpenReadout integration

OpenReadout is the recommended general local instrument reader. Install it separately from its official Windows guide, verify the release/checksum, then check:

    openreadout --version
    openreadout self doctor
    openreadout self formats --json

For a representative source file:

    openreadout info "path\to\file" --json
    openreadout check "path\to\file" --json

Inspect the per-file assurance block and known gaps. Do not bulk-convert or rely on values from a reader that refuses the variant or flags critical fields as unvalidated. SMAF's optional Python wrapper returns the tool exit code and JSON; it does not install the tool or start an MCP server.

Official installation and usage: https://openreadout.github.io/openreadout/getting-started/install.html

## 6. Special cases

- Origin .opj/.opju: do not install Origin. Quantized is an optional clean-room reader candidate, but use an isolated Python >=3.11 environment and compare representative worksheet values/metadata with trusted exports before relying on it. Never enable the optional COM bridge.
- XRD: use OpenReadout first; FAIRmat readers-xrd is an optional fallback/cross-check for the variants it documents.
- XANES/XAFS: use Larch for supported XDI/Athena/XAFS work. Its documented Athena reader does not import chi(k) or Artemis projects.
- Raman: use OpenReadout for file inspection first; consider RamanSPy for processing only after compatibility and maintenance are rechecked. pynxtools-raman is limited to its documented WITec/ROD input scope.

See integrations/tool_registry.json, integrations/format_registry.json and docs/third_party_tools_audit.md before installing or implementing any additional parser.

## 7. Cache extraction results

SMAF extraction-cache keys include source SHA-256, adapter identity/version, configuration and schema version. A cache entry is reusable only when all recorded output files still exist within the project root and their hashes match. A cache hit avoids repeating extraction; it does not waive scientific verification.

Keep metadata/extraction_cache/ outside source data. Do not put user research data or derived artifacts into the framework repository.

## 8. Run the manuscript workflow

Start with workflows/manuscript_from_results.yaml. OpenCode handles bounded deterministic ingestion and batch data work. Worker A owns scientific analysis and manuscript writing. Worker B reviews science independently. Worker C activates after a target journal and article type are selected.

Use durable files for every handoff. Do not pass entire chat histories or huge numerical arrays between workers.

## 9. Validate submission file inventory

Create a JSON manifest following schemas/submission_manifest.schema.json, then run:

    python -m smaf.audit_submission --manifest submission_manifest.json --root .

The checker validates file presence, path safety, optional size limits, and optional SHA-256 values. It does not know whether journal requirements are correct or complete.

## 10. Configure Worker C for a journal

After selecting a journal:
1. Find the exact journal's official Guide for Authors.
2. Record article type and submission stage.
3. Retrieve applicable official publisher/journal artwork, declarations, SI, and submission instructions.
4. Create a journal profile using schemas/journal_profile.schema.json.
5. Record dated source URLs and hashes.
6. Have Worker C create the package checklist and audit report.

Do not copy publisher PDFs into this repository unless storage/reuse is permitted. Official links and structured metadata are the default.
