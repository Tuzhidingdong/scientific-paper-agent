# Iterative Manuscript Project Workflow

## 1. A manuscript is a long-lived project, not a one-shot generation task

SMAF maintains a durable project workspace across many independent user requests and sessions. The project remains open until the human author closes or archives it. Finishing one request does not mean the manuscript is complete, reviewed, ready to submit, or submitted.

The project state is stored in files, not in an agent's chat memory. A new session resumes from the project manifest, latest metadata snapshot, immutable Change Request records, append-only task events, data registry, evidence/claim ledgers and dependency state.

## 2. Every user request becomes a scoped Change Request

Create it with smaf-change create. It captures:
- the user's request in their own words;
- the kind of work requested;
- exactly which datasets, analyses, claims, figures, tables, sections or files are in scope;
- the base project snapshot and manuscript version it starts from;
- hashes of explicitly supplied manuscript files and the project manifest (when present);
- expected outputs and constraints;
- whether dependent work should be updated;
- the resulting files, decisions and dependency states.

The request record is immutable. Lifecycle/result updates are separate append-only events. A request may be as small as checking one dataset, calculating one value, drafting one paragraph, replacing two inputs, revising a figure caption or responding to one reviewer comment. It may also explicitly request a full-project draft or review.

Do not infer a full-paper task from a narrow request. Do not start Worker B, Worker C, a full literature review, a full manuscript rewrite or submission preparation unless requested or explicitly required by the scoped dependency impact and agreed with the author.

## 3. Blueprint first for a new manuscript

For a new manuscript, the project first builds a source-linked blueprint rather than drafting prose from a pile of files.

- OpenCode inventories and preserves every supplied file, identifies formats conservatively and extracts content only through registered readers.
- Worker A maps every registered artifact to a proposed role or `unassigned`, and links data, methods, code, model outputs, figures, claims and evidence where supported.
- Worker A proposes the research question/gap, provisional thesis, candidate contributions, methods map, paper outline, figure/table allocation, uncertainties and author questions. This task is planning-only.
- The proposal is stored as an immutable blueprint version. The author must explicitly approve it or request changes.
- Worker A writing tasks are blocked by `smaf-bridge` until the newest blueprint is approved. The approved blueprint ID/version is pinned in the task handoff.

A candidate contribution is not a verified novelty claim. Missing information about preprocessing, dataset splits, validation, hyperparameters, metrics, figure provenance or units becomes an explicit question. Unknown files remain registered and unassigned; they are not silently discarded.

A new blueprint proposal suspends an older approval. A revision to the paper's main argument, claims or figure sequence requires a new blueprint version and approval. Ordinary incremental writing can continue against the current approved blueprint.

## 4. Supported work modes

The user's natural-language requests should be mapped to one or more of these modes:

| Mode | Typical task | Default scope |
|---|---|---|
| PROJECT_INITIALIZATION | Create the paper workspace and project records | Project setup only |
| MANUSCRIPT_BLUEPRINT | Map supplied materials and propose the author-reviewable research story, outline and figure allocation | New manuscript or author-requested story/figure-plan change |
| REGISTER_NEW_MATERIAL | Register newly supplied files | New files only |
| DATA_TRIAGE | Inspect quality, duplicates, relevance and provenance | Selected artifacts or new arrivals |
| DATA_ANALYSIS | Analyse one or more named datasets | Requested datasets and outputs |
| DATA_COMPARISON | Compare datasets, conditions, batches or versions | Requested comparison |
| DRAFT_SECTION | Draft a named section or paragraph | Requested manuscript location |
| REVISE_SECTION | Rewrite or refine named text | Requested text only |
| REPLACE_EVIDENCE | Replace a dataset, analysis, figure or evidence source | Target and its dependants |
| UPDATE_FIGURE_TABLE | Update specified figure/table/caption | Requested assets and dependent references |
| UPDATE_CLAIMS | Reassess named claims or claim groups | Requested claims and their dependants |
| INTEGRATE_CHANGES | Reconcile accumulated project changes | Explicitly named integration scope |
| SCIENTIFIC_REVIEW | Independent scientific review | Full paper or explicitly scoped delta |
| JOURNAL_COMPLIANCE | Worker C audit | Selected journal, article type and package |
| SUBMISSION_PREPARATION | Prepare files and metadata for author approval | Only when explicitly requested |
| FULL_PROJECT_REVIEW | Broad audit of the current project | Whole project |

A request can combine modes, for example register new XRD data, compare it with an earlier scan, replace Figure 4, and revise two named paragraphs. Each subtask retains its own inputs and outputs.

## 5. Incremental execution is the default

The default execution policy is INCREMENTAL:
1. Read the current project state and relevant prior artifacts.
2. Create an immutable Change Request and a metadata snapshot.
3. Identify the smallest sufficient task boundary.
4. Reuse unaffected, current artifacts.
5. Execute only the requested work.
6. Recompute or mark stale only downstream artifacts that depend on changed inputs.
7. Preserve unrelated manuscript sections, figures and decisions.
8. Append the task result and capture a follow-up snapshot.

Use RECOMPUTE_DEPENDENTS when a changed input affects downstream analyses, figures, claims or text. Use FULL_REQUESTED_SCOPE only when the user explicitly requests a full-project operation; the CLI requires an explicit scope flag.

## 6. Dependency and staleness management

SMAF's dependency manager stores typed nodes and explicit directed edges:
- source artifacts -> derived artifacts/analysis runs;
- analysis runs -> evidence records;
- evidence records -> claims;
- claims -> figures/tables and manuscript passages.

Use smaf-dependency add-node and smaf-dependency add-edge to establish relationships. The graph rejects unknown endpoints and cycles. Use smaf-impact when an upstream node changes; the command appends STALE events to reachable descendants and leaves unrelated nodes unchanged. Use smaf-dependency mark-current only after a descendant is actually recomputed or revised and checked. Incorrect edges can be retired by tombstone event; historical records are retained.

**The graph is explicit and does not auto-discover scientific dependencies.** Data registration does not create dependency nodes by itself. The impact report is complete only to the extent that the project graph has accurate, maintained edges. If the graph is incomplete, stop and record that the impact assessment is incomplete rather than claiming no further dependants exist.

A stale artifact is not automatically deleted or overwritten. Worker A decides, within the author's request, whether to recompute, replace, retain with a limitation or ask the author.

## 7. Versioning and safe manuscript edits

- Every task records the base project snapshot and manuscript version.
- A snapshot records metadata and hashes, not a full copy of the project or rollback archive. Provide the exact manuscript files to capture their hashes.
- Every revision creates a new version or a traceable patch; never silently replace the only copy of a prior draft.
- Worker A is the only role that edits manuscript content.
- A local paragraph revision must preserve unrelated text and verify transitions around the changed passage.
- A data replacement must preserve the old artifact and record supersession/relationship information.
- Review and compliance results refer to exact artifact/version hashes. A PASS on an older file does not transfer automatically to a modified file.
- Use append-only lifecycle and dependency events to reconstruct history. Automatic rollback is not currently implemented.

## 8. Figure production, quality gate and manuscript placement

After the latest manuscript blueprint is approved, every new or revised Matplotlib figure must follow the same enforced production path:

1. Read the Scientific Figure Standard and QC workflow.
2. Load the shared Matplotlib style before creating artists.
3. Export using `smaf.figures.quality.export_figure`; direct `savefig` output is not an acceptable deliverable.
4. Run `smaf-figure-qc`, inspect the preview, and include PDF/SVG/TIFF/PNG, the QC report and source script in the worker result.
5. Rely on the bridge's hard QC gate: `complete` and `collect` reject figure-like outputs without a passing, matching report, exports, provenance and TIFF checks. Relabelling a figure as `other` does not bypass the gate.
6. Insert the figure in the manuscript immediately after its first in-text citation using `smaf-manuscript-insert-figure`. Keep the inline image paragraph with its caption and keep the caption paragraph together so Word can move the pair to the next page when needed.
7. Run manuscript DOCX QC and render/visually inspect the updated pages. If the image-plus-caption block is taller than the printable area, make a proportional layout adjustment; never distort or detach the caption.

Captions and reference entries are single-spaced in GENERAL_BASELINE; body prose remains double-spaced. This is a document layout rule, separate from the Arial typography used inside publication figures.

Previously, the workflow relied on Skill instructions and an optional QC command. The bridge accepted output files by path/hash without checking figure QC, so raw image exports could pass through. The runtime gate now makes the QC report a required acceptance artifact.

## 9. Completion is task-specific, not paper-specific

At the end of a request report:
- what was changed;
- what was left untouched;
- which outputs are current;
- which dependants became stale;
- what assumptions or author decisions remain;
- whether any hard academic baseline checks were affected.

Transition the Change Request with smaf-change transition. Do not state that the paper is complete or ready to submit unless a full-project review and requested journal-specific checks support that status. Never submit without explicit human instruction and final approval.

## 10. Orchestration and model-cost discipline

- Antigravity classifies the request, creates the snapshot/Change Request, maintains graph semantics and owns integration.
- OpenCode handles deterministic inventory, copying, hashing, parsing, batch processing, transformations, graph events and tests.
- Worker A handles scientific reasoning and writing continuously within the requested scope.
- Worker B is invoked for requested or scheduled independent scientific review; it never rewrites.
- Worker C is invoked only when a journal/compliance task is requested or explicitly included in a project milestone. Its existing exclusion of AI-use/disclosure assessment is unchanged.
- Pass artifact IDs, file paths, concise summaries and exact task contracts rather than large arrays or entire chat histories.
- Do not open new model sessions for deterministic per-file operations.
- Keep the existing Worker Manager as the only worker execution backend.


## 11. Author-selected assets and interactive logic revisions (v0.7)

For the complete author-facing interaction protocol, follow the manuscript-logic-design Skill and docs/interactive_manuscript_logic_workflow.md.

The author selects which registered assets are in scope for the proposed paper. Resolve the selection to artifact IDs and show it before semantic interpretation. Do not silently include every registered asset when the author named a subset.

Before any model-assisted image/document interpretation, check the persistent interpretation registry. Reuse a valid record when the source hash, interpretation type, provider/model, prompt version and schema version match. Only interpret selected assets without a valid record. Persist new outputs through smaf-interpretation record. This cache is separate from deterministic extraction cache and does not itself invoke or select a model.

Present the blueprint as a readable scientific argument and a figure/panel map. Every panel needs its proposed source asset(s), intended observation or claim, rationale, confidence and unresolved questions. For each revision requested by the author, explain which claims, narrative steps, figures, captions, methods and manuscript sections are affected, then store a new immutable blueprint version.

Do not produce final publication figures or manuscript prose before explicit approval of the latest blueprint. After approval, use deterministic code for numerical processing and plotting, preserve plotting scripts and provenance, and draft only against the approved evidence map. If the central argument or figure sequence changes, return to blueprint review and approval.

## 11. Academic-paper-only content and deterministic DOCX enforcement

Every Worker A DOCX manuscript deliverable is governed by docs/manuscript_content_contract.md and schemas/manuscript_output_contract.schema.json. Before dispatch, record a document_class and exact requested_components in the Change Request. A complete manuscript follows the appropriate article-type structure; a partial manuscript contains only the requested paper components. Do not equate "Word file" with permission to generate an internal report.

The DOCX must not contain SMAF QC certificates, QC statuses, Artifact IDs, hashes, local paths, source-script paths, exported-file lists, DPI/font audit details, worker/model/token details, handoff or Change Request IDs, task summaries or other internal production records. These remain separate project audit outputs.

For a Figure-and-caption Word output, use document_class=figure_and_caption: one requested figure artwork followed by one editable caption, and no other body text. Results/Discussion/Methods paragraphs and QC/provenance certificates are prohibited unless separately requested as distinct academic components.

Before a Worker A DOCX can be integrated, the bridge checks for known internal-only text and audits every text run in the DOCX package (including hyperlinks) for explicit Times New Roman, pure black RGB and the expected size. The worker must normalise the DOCX with smaf-manuscript-normalize, run smaf-manuscript-content-qc with the declared class, run smaf-manuscript-qc, and visually inspect the rendered pages. This is deterministic enforcement; it does not establish that the scientific prose is correct.
