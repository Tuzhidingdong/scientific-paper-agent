---
name: manuscript-logic-design
description: Turn author-selected research assets into an evidence-linked, editable manuscript argument and figure plan before any manuscript drafting or figure production.
---

# Manuscript Logic Design

This Skill governs the most important author-facing stage of a new paper: deciding what the supplied evidence can support and how to arrange it into a coherent scientific argument. It is an interactive design process, not an automatic paper generator.

## Author and front-matter intake

- At project setup, create or update `metadata/manuscript_metadata.yaml` from the template and schema in the framework. Collect the author-approved title, exact author order and publishing names, affiliation mappings, corresponding-author/equal-contribution roles, ORCID and required contact details. Keep unknowns null/pending; ask rather than infer.
- Record the target publisher, exact journal, article type and peer-review model when known. Do not delay evidence mapping solely because submission metadata is incomplete, but mark the front matter provisional until confirmed.
- Never infer author order, corresponding-author status, equal contribution, affiliation-at-work, present address or authorship consent from the data or author seniority.

## Default writing standard when no journal is specified

If the author has not named a publisher or journal, use docs/cross_publisher_manuscript_baseline.md and docs/manuscript_formatting_standard.md automatically in GENERAL_BASELINE mode. Do not block logic design or writing while waiting for a journal choice. For original research, propose an IMRaD-based structure by default, adapted to the actual study type; use the baseline rules for title, abstract, keywords, section logic, SI and file organisation. Keep citation rendering provisional and references stored with stable keys so a later journal style can be applied without rewriting scientific content. Never claim compliance with a named journal until its official instructions have been checked.

## Non-negotiable sequence

1. Resume the project and read its manifest, artifact registry, saved interpretations, current blueprint and author decisions.
2. Ask the author to identify the intended paper and the assets to consider. Accept artifact IDs, paths, folders, datasets, named samples/experiments, or an explicit "all registered assets" instruction.
3. Resolve the selection to registered artifact IDs and store it in author_selected_artifact_ids. Show the resolved selection and flag ambiguous matches. Do not silently expand the author's selected scope. The blueprint still accounts for every registered artifact, but assets outside this explicit selection remain unassigned for this manuscript and must not be sent for semantic interpretation.
4. Reuse valid saved interpretations and deterministic extraction outputs. Interpret only selected assets that have no valid reusable record.
5. Build a compact evidence map: what each asset contains, source/raw/processed relationships, relevant methods and conditions, candidate claims, uncertainty and provenance.
6. Propose a manuscript logic blueprint. Do not create publication figures or draft manuscript prose yet.
7. Present the blueprint in readable prose and tables, not only JSON. Explain the role and rationale of every figure, panel and section.
8. Invite author feedback. Translate each requested change into an updated proposal and explain downstream effects on the argument, other figures, claims and sections.
9. Save every revised proposal as a new immutable blueprint version. Never overwrite an earlier version.
10. Only an explicit author approval of the latest version opens the writing/production stage.

## Asset interpretation: once, then reuse

- Preserve source files unchanged and use their registered SHA-256 identity.
- Every Blueprint record carries an immutable ART snapshot: ART ID, project-relative source path, byte size, source SHA-256, custody/source class, selected-for-this-manuscript flag, and the ART registry JSON path and SHA-256.
- Snapshot integrity is checked when the proposal is approved and again before writing/figure handoff and collection. Direct manuscript package and Figure/Passage/Reference registration entry points enforce the same approved-Blueprint gate. A changed/missing source file or changed ART registry record blocks the operation; do not treat an unchanged ART ID as proof that its bytes are unchanged.
- Text, spreadsheets, tables, code, notebooks and numerical exports should be extracted with deterministic readers first. Use Python for numerical operations, statistics and plotting.
- For images, generate a preview only when needed. A vision-capable OpenCode Go model may be used for a concise visual description of selected SEM/TEM/optical/microscopy/plot images. Do not send every image by default if the author selected only a subset.
- The model must distinguish visible observations from inferred sample identity, scale, phase, mechanism or quantitative measurements. Never claim exact values from a low-resolution image when source data exist.
- Save the completed model interpretation with smaf-interpretation record. Before calling a model, query smaf-interpretation status or the registry using the source hash, interpretation type, model, prompt version and schema version. Reuse a valid match; do not repeat the model call.
- If model or prompt version changes, the cache key changes. Do not silently overwrite old interpretations. Reinterpret only when needed or explicitly requested.
- If the user corrects an interpretation, preserve the model result and record the human correction/verification in a separate derived record or interpretation version; do not misrepresent it as the original model output.
- Record provider/model, prompt/schema version, confidence, limitations and token counters when available. Missing usage counters remain unknown, never estimated.
- Do not install local models, add provider keys, subscribe, top up credits or invoke pay-as-you-go services. Use only models already available through the author's configured OpenCode Go account. If a task requires a model capability not available in Go, explain the limitation and ask before using another provider.
- Default model recommendation within Go: Claude Haiku 5.5 for selected image descriptions and lightweight classification because it accepts image input and is designed for high-volume extraction; Qwen3.8 Flash for bulk text classification/summarization; use GPT 6 Luna or Gemini 4 Argon only when the initial model cannot produce a coherent evidence-linked logic proposal. The orchestrator must first confirm the model is present in the user's Go selector and that its current capability metadata includes the required modality. These are defaults, not hard-coded availability assumptions.

## How to reason about the selected evidence

For each selected asset, identify:
- what the file actually is, based on extraction or visible evidence;
- what scientific information it contains and what it does not establish;
- whether it is raw, processed, derived, a rendered figure, a method record or an existing manuscript asset;
- relevant sample, condition, replicate, units and acquisition/computation details, marking unknowns;
- links to source data, plotting scripts, notebooks, configurations and other assets only when supported by explicit provenance or author confirmation;
- possible role in the manuscript and confidence in that assignment.

Do not assume that an attractive image is suitable evidence. Do not confuse an existing rendered figure with the numerical source data used to generate it. If raw data are supplied, prefer them for new plots and preserve the rendered original as a reference asset.

## Blueprint design requirements

The proposal must explain:
- the intended research question and provisional central message;
- the proposed narrative arc: each logical step, the claim it is intended to establish, the supporting artifact IDs and limitations;
- the contribution candidates and whether each is supported by supplied evidence or still needs literature verification;
- the methods map and source files supporting each method/parameter;
- a section-by-section paper outline with purpose, expected claims and evidence;
- a figure/table sequence, including for each figure its main message, why it belongs at that point, source artifact IDs and unresolved issues;
- each subpanel (e.g. Figure 1a, 1b, 2c): proposed content, exact source artifact IDs, intended observation/claim, rationale and confidence;
- unassigned assets, evidence gaps, contradictory results, missing controls, unresolved sample/condition identity and author questions.

The figure sequence must support the argument rather than merely group files by instrument. A figure panel must not be assigned just to fill a layout. It is acceptable to recommend fewer figures, move a result to Supporting Information, or leave an asset unused in this manuscript. "Not selected for this paper" is not equivalent to "invalid data".

## Interactive revision protocol

When the author requests a change:
1. Restate the concrete change briefly and identify affected figure panels, claims, narrative steps, sections and downstream outputs.
2. Check whether the replacement asset supports the same claim or requires a changed claim.
3. Check for new contradictions, duplicated evidence, missing controls or a broken logical transition.
4. Produce a revised blueprint version with a change summary and rationale. Preserve unchanged decisions.
5. Ask for approval only when presenting the revised proposal; never infer approval from silence or a request to make changes.

If a requested substitution weakens the evidence, say so and propose alternatives. The author's choice controls inclusion, but the system must not falsely state that the new asset proves a claim it does not support.

## Figure production and manuscript placement gates

After the author approves the latest blueprint, every planned figure is produced only from its mapped source assets and saved plotting script. Before writing a plotting script, read `docs/scientific_figure_standard.md` and `docs/scientific_figure_qc.md`; load `styles/smaf_publication.mplstyle` before creating plot artists. Deliverable Matplotlib figures must use `smaf.figures.quality.export_figure`; raw `savefig` exports are prohibited. After export, create a canonical Figure/Table record with `smaf-manuscript-record register-figure` using `schemas/figure_record.schema.json`. The record must bind the exact source ART IDs, illustrated Claim IDs, plotting script and SHA-256, PDF/SVG/TIFF/PNG exports, and QC JSON. Do not complete or hand off a Figure/Table dependency node without this immutable record. The runtime bridge re-hashes every recorded file and verifies the QC/source/Claim bindings.

When drafting the manuscript, insert each figure directly after the first paragraph that cites it by using `smaf-manuscript-insert-figure`. The picture paragraph must be kept with its caption and the caption kept together; do not place a detached list of captions or move every figure to the end. Run `smaf-manuscript-qc` and visually inspect the rendered pages after insertion.

## Approval and production boundary

Before approval, permitted outputs are inventories, extraction/interpretation records, evidence maps, proposed blueprint versions and planning reports. Do not draft paper paragraphs or create final publication figures as if the plan were approved.

After explicit approval:
- pin the approved blueprint ID/version in every writing/production Change Request;
- create plots from selected source data with scripts, parameters, software versions and output hashes;
- write and revise text against the approved claim/evidence mapping;
- include `passage_bindings` in the manuscript content package for every argument-bearing paragraph, mapping its slot/index to stable Claim and Figure/Table IDs; any in-text literature citation must also be mapped to a stable `REF-...` ID;
- track figure, claim and passage dependencies;
- if a change alters the central message, argument, claim structure or figure sequence, create a new blueprint version and obtain approval before dependent writing continues;
- ordinary wording edits that do not change the argument may proceed under the current approved blueprint.

## Presentation style

Use concise, scientific prose. The author should be able to understand and edit the logic without opening source code or JSON. Present a human-readable figure map such as:

| Position | Proposed content | Source assets | Why it is here | Evidence status |
|---|---|---|---|---|
| Figure 1a | XRD phase comparison | ART-... | Establishes phase composition before morphology/performance interpretation | Supported / needs check |

Never invent artifact IDs, figure results, experimental values, citations or model usage. Declare bibliography entries only from supplied or independently verified source material; use `unverified` for unresolved metadata, not guessed details.

## Manuscript-only output contract

Before dispatching an approved figure/table production task that also requests a Word deliverable, declare a manuscript_output_contract using docs/manuscript_content_contract.md and schemas/manuscript_output_contract.schema.json. A request for a figure and caption in a new Word file must use document_class=figure_and_caption and requested_components=[figure_and_caption]. The resulting DOCX must contain only the figure artwork and the editable caption. Do not add a separate figure title, Results paragraph, Discussion, Methods subsection, QC certificate, provenance summary or file list. Store figure QC/provenance in the project audit package and report its status outside the manuscript. The runtime bridge and smaf-manuscript-content-qc enforce this boundary.

## Passage provenance handoff

The content package's `passage_bindings` are the authoritative paragraph-to-Claim/Figure map. Do not rely on prose parsing or infer links from nearby text. The provenance sidecar's `paragraph_bindings` must match the content package by slot/index/Claim IDs. The Composer embeds stable bookmarks; the Bridge composes the final DOCX, runs content/format/template QC, then automatically registers immutable Passage records and graph edges before accepting the handoff. A bound paragraph is not complete until the Bridge reports successful registration and the reconciliation gate verifies exact text, DOCX/package hashes and parent links. Use `smaf-manuscript-record register-passages` only for standalone DOCX files composed outside the Bridge.