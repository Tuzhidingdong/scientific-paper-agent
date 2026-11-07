# Manuscript Blueprint and Author-Approval Gate

## Purpose

A new manuscript must not jump from file intake directly into prose generation. SMAF first creates a structured, evidence-linked blueprint for the author to inspect and change. The blueprint is a planning artifact, not a draft manuscript.

The required sequence is:

1. Inventory and preserve all supplied files.
2. Extract readable content and technical metadata using deterministic local tools where possible.
3. Build a semantic map of data, methods, code, model outputs, existing figures and documents.
4. Propose the scientific story, candidate contributions, section outline and figure/table allocation.
5. Stop and ask the author to approve or request changes.
6. Allow manuscript-writing tasks only after the newest blueprint is approved.

## What is deterministic and what requires scientific reasoning

### Deterministic local work (OpenCode/Python)

- Recursively inventory folders and supported archive contents where the configured intake tool supports them.
- Preserve supplied bytes as immutable `original_as_received` artifacts.
- Record paths, sizes, SHA-256 hashes, exact duplicates and conservative file-format hints.
- Read supported text, tables, notebooks, configuration files and scientific formats through the tools registered in `integrations/tool_registry.json` and `integrations/format_registry.json`.
- Extract file metadata, table schemas, units when explicitly present, code references and figure filenames without inventing missing information.
- Build previews/thumbnails for image review when an available local tool supports it.

`smaf-inventory` is a file inventory and conservative format detector. It does not, by itself, understand what a graph means, interpret a model's scientific contribution, or establish that a file is a training/validation/test dataset. A format hint is not scientific interpretation.

**Mixed-folder intake:** one `smaf-register-data` command applies the same `--source-class` value to every file in that intake batch. When a folder contains mixed datasets, figures, code and method documents, register the folder with `--source-class unknown` (or split it into genuinely homogeneous batches). Use the blueprint's per-artifact `asset_kind` and `proposed_role` for the later semantic mapping; do not mislabel the whole folder based on its dominant contents.

### Scientific interpretation (Worker A, coordinated by Antigravity)

Worker A receives compact extracted content, file references and selected visual previews. It proposes:
- what each registered artifact appears to contain and its likely role;
- relationships among raw/processed data, train/validation/test sets, code, notebooks, model checkpoints, configurations, method descriptions and figures;
- which actual methods and model settings are documented, and which remain unknown;
- the central research question and candidate narrative;
- possible contributions, clearly separating supplied-evidence support from literature novelty verification;
- a section-by-section outline;
- a proposed figure/table sequence, including panel assignments and source artifacts;
- inconsistencies, ambiguities, missing evidence and author questions.

Worker A must not write manuscript paragraphs in this stage. It produces a blueprint proposal and evidence map only.

## Required blueprint contents

Each proposal must contain:

- Working title, research question, research gap and proposed thesis.
- The complete set of currently registered artifact IDs.
- Exactly one proposed assignment for every registered artifact. Use `proposed_role: unassigned` when the role cannot yet be established; this is not an exclusion.
- Methods map linking method descriptions, code/notebooks, configurations and datasets.
- Candidate contributions with a status such as `candidate`, `supported_by_supplied_evidence` or `requires_literature_verification`.
- Paper outline describing each section's purpose, anticipated claims and supporting artifacts.
- Figure plan identifying each proposed figure's main message, intended section, source artifacts, panel contents and unresolved questions.
- Unassigned files, open questions and limitations.

A figure may depend on several source files, analyses and code outputs. Do not infer a source relationship merely from similar filenames. Mark uncertain relationships with low/unknown confidence and state what would confirm them.

A potential contribution is not a verified novelty claim. A field-wide novelty statement requires a separate literature search and comparison with prior work. Do not upgrade a candidate novelty claim merely because no contradiction appears in the supplied files.

## Machine-learning paper-specific mapping

For a machine-learning manuscript, the blueprint should normally distinguish, where applicable:

- Raw source data, cleaned/processed data, feature tables and labels.
- Training, validation, internal test and external test datasets.
- Splits, random seeds, preprocessing fitted on training data, leakage controls and replicate/group-level separation.
- Code/notebooks, package/environment files, model configurations, checkpoints and prediction outputs.
- Baseline models, ablations, hyperparameter search, cross-validation and uncertainty/statistical analysis.
- Performance metrics and their calculation sources.
- Interpretability outputs, feature importance, SHAP/attribution results and their underlying analysis files.
- Each figure's rendered image, plotting source, numerical source data and the claim it is intended to support.

These are mapping questions, not assumptions. If the supplied materials do not establish a split strategy, data leakage control, metric definition or random seed, record it as unknown and ask the author. Never infer the answer from common practice.

## Proposal and approval commands

Create the JSON proposal under the project workspace, then record it:

```powershell
smaf-blueprint propose --project-root . --file plans/blueprints/proposal_v1.json
smaf-blueprint status --project-root .
smaf-blueprint show --project-root . --blueprint-id MBP-...
```

After reviewing the proposal, the author explicitly approves it:

```powershell
smaf-blueprint approve --project-root . --blueprint-id MBP-... --decided-by author --author-approval --reason "Approved the research story and figure allocation."
```

Or requests changes:

```powershell
smaf-blueprint request-changes --project-root . --blueprint-id MBP-... --decided-by author --author-approval --reason "Move the external validation before feature interpretation."
```

A revised proposal is a new immutable version. The previous proposal and decision history remain available. Once a newer proposal exists, an older approval no longer authorizes new writing work.

## Executable writing gate

For Worker A tasks of type `draft_section`, `revise_section`, `update_figure_table`, `update_claims` or `integrate_changes`, `smaf-bridge prepare` checks that the newest blueprint is approved. Otherwise dispatch fails closed.

The handoff pins the approved blueprint ID and version. On collection, the bridge checks that the same blueprint is still the newest approved version. If the plan changed while the worker was running, the result is not cleared for integration against a different plan.

A narrow revision of an existing paper still uses the project's current approved blueprint. A change to the scientific story, central claims or figure allocation should create a revised blueprint and receive approval before dependent writing continues.

This guard applies to tasks routed through the SMAF bridge. A platform-specific Antigravity/Worker Manager adapter is still needed to ensure every host-side writing dispatch uses this route; do not claim that an unconfigured host is technically intercepted.

## Important limits

- No parser is assumed to support every proprietary format. Unsupported or ambiguous files remain registered and require a suitable export or author clarification.
- A visual preview or model interpretation is not proof that an image is a scientifically correct plot. Numeric source data, axes, units and plotting provenance must be checked separately.
- A file can be correctly inventoried but semantically unassigned. Keep it in the project and ask rather than silently omit it.
- This stage does not approve data exclusions, validate every scientific conclusion, prove model generalization or certify novelty.
- Worker B and Worker C are not automatically started during blueprint planning.
