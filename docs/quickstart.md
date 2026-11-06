# SMAF quickstart (scaffold)

## 1. Create a research project workspace
Copy the contents of templates/ into a separate project workspace. Keep private research data out of this framework repository.

Complete project.yaml and create a researcher brief. Record provenance and scope for each supplied result file.

## 2. Connect the agent runtime
- Make this repository root available to Antigravity and OpenCode.
- Ensure both runtimes can discover .agents/skills/.
- Map the three role descriptions in agents/ to Antigravity/OpenCode agent configuration.
- Treat AGENTS.md as shared project-level operating guidance.
- Use the existing Worker Manager as an execution backend; do not duplicate its job/session database in SMAF.

The role Markdown files are portable instructions, not automatic platform configuration. A runtime adapter is still required to launch sessions and pass task contracts.

## 3. Run the reporting workflow
Start with workflows/manuscript_from_results.yaml. Worker A owns analysis and manuscript writing. Worker B reviews science independently. Worker C activates after a target journal and article type are selected.

Use durable files for every handoff. Do not pass entire chat histories between workers.

## 4. Validate submission file inventory
Create a JSON manifest following schemas/submission_manifest.schema.json, then run:

```powershell
python -m pip install -e ".[dev]"
python -m smaf.audit_submission --manifest submission_manifest.json --root .
python -m unittest discover -s tests -v
```

The checker validates file presence, path safety, optional size limits, and optional SHA-256 values. It does not know whether a journal requirement is correct or complete.

## 5. Configure Worker C for a journal
After selecting a journal:
1. Find the exact journal's official Guide for Authors.
2. Record article type and submission stage.
3. Retrieve applicable official publisher/journal artwork, declarations, SI, and submission instructions.
4. Create a journal profile using schemas/journal_profile.schema.json.
5. Record dated source URLs and hashes.
6. Have Worker C create the package checklist and audit report.

Do not copy publisher PDFs into this repository unless storage/reuse is permitted. Official links and structured metadata are the default.
