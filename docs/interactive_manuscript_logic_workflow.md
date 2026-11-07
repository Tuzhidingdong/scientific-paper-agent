# Interactive Manuscript Logic Workflow (SMAF v0.7)

## Purpose

SMAF is organized around an author-approved scientific argument. Data identification, model selection, plotting and prose drafting support that argument; none of them should independently dictate it.

The full lifecycle is:

1. **Select and register assets** — the author chooses which images, datasets, raw exports, processed tables, code, methods and existing figures may be considered.
2. **Interpret once and persist** — deterministic extraction is cached; limited model-assisted image/document interpretation is saved against source SHA-256, model, prompt and schema versions.
3. **Design the argument** — Worker A proposes the research question, narrative arc, evidence-to-claim map, section outline and figure/panel allocation.
4. **Discuss and revise** — the author can replace Figure 2c, reorder figures, change the central claim or exclude an asset. Each revision is a new immutable blueprint version.
5. **Approve** — only explicit author approval of the latest blueprint opens production.
6. **Produce** — deterministic analysis, plotting and manuscript writing follow the approved plan.
7. **Review and finalize** — author comments trigger scoped revisions and dependency-aware updates; review and journal-compliance workers run only when requested.

## Author-selected scope

The author may identify assets by registered artifact ID, filename/path, directory/intake batch, dataset/sample/experiment identity, or explicitly request all registered assets. Resolve names to artifact IDs, persist the exact selection in author_selected_artifact_ids, and show the resolution. Ambiguous matches require clarification. The system must not silently expand a selected subset to the whole registry. The blueprint still accounts for every registered artifact, but non-selected assets are marked unassigned for this manuscript and are not semantically interpreted or used in its argument.

Every supplied file remains preserved in the data registry. A file not selected for a particular paper is not deleted, marked invalid or automatically excluded from future projects.

## One-time interpretation cache

The deterministic extraction cache and the model-assisted interpretation registry are distinct:

- The configured extraction cache stores deterministic parser outputs keyed by source hash, adapter/tool version, configuration and schema.
- data/interpretations/records/ stores model interpretation records keyed by source hash, interpretation type, provider/model, prompt version and schema version.

The new command smaf-interpretation provides:
- record: persist a completed model interpretation and reject an exact duplicate;
- show: retrieve by interpretation key;
- list: inspect saved interpretations;
- status: list interpretations for an artifact.

Example:

    smaf-interpretation status --project-root . --artifact-id ART-IMG-001
    smaf-interpretation record --project-root . --file data/interpretations/incoming/ART-IMG-001.json
    smaf-interpretation list --project-root . --artifact-id ART-IMG-001

The command does not call a model. The orchestration Skill checks for a reusable record before any model call and records the returned interpretation afterwards. A different model or prompt version creates a different cache identity. Old records are retained. The source hash must match the registered artifact.

For a small number of selected SEM/TEM/optical images, use a vision-capable model already available in OpenCode Go. Do not install a local model. The model describes visible morphology and uncertainty; it does not replace raw numerical data or perform reliable quantitative metrology from an image when original data exist.

## Blueprint is the author-facing collaboration surface

The blueprint must be readable without inspecting JSON or source code. It contains:

- research question, provisional thesis and central message;
- narrative arc, one logical step at a time;
- evidence map from artifact -> analysis -> observation -> claim;
- methods and parameters with source references;
- proposed section sequence and purpose;
- figure/table sequence and each panel's source IDs, message, rationale and confidence;
- unassigned assets, missing evidence, contradictions and open questions.

For example, the system should be able to say: "Figure 1a: use ART-XRD-001 to compare phase composition; this establishes the material identity before Figure 1b introduces morphology. Figure 2c: use ART-XPS-004 to support the surface-chemistry discussion; it does not independently establish the proposed reaction pathway."

The exact panel allocation is a scientific proposal, not a layout command. If the evidence does not support a panel or claim, recommend leaving it out or moving it to Supporting Information.

## Interactive revision and versioning

Every author-requested change is checked for its effect on:
- panel source and intended observation;
- figure-level and paper-level claims;
- narrative sequence and section placement;
- methods/parameters and evidence gaps;
- downstream analyses, figures, captions and manuscript passages.

Save a revised blueprint as a new version; never mutate a prior proposal. A new pending proposal suspends the previous approval. Approval is explicit and applies only to the latest version and exact current artifact set.

## Production and revision

After approval, generate publication figures from source data when available, retaining source-to-plot provenance and executable plotting scripts. Draft text only against approved claims and mapped evidence. Each derived output records parents, method, parameters, software version and hash.

Author manuscript comments become scoped Change Requests. A figure replacement or changed result invalidates only explicitly linked downstream analyses, claims, captions and passages; the system must not silently claim automatic dependency discovery. If the core argument or figure sequence changes, return to blueprint revision and approval.

## Model and cost policy

- Parsing, hashing, metadata extraction, numerical analysis and plotting are deterministic/local operations with no model-token charge.
- Model calls are limited to selected assets whose semantic interpretation is not already cached, plus the requested reasoning/writing tasks.
- Batch selected visual previews where that materially reduces calls; do not send the full project repeatedly.
- Use only the user's existing OpenCode Go subscription. Prefer a low-cost model suitable for the task; for image interpretation, first verify the selected model supports image input. Do not assume every Go model is multimodal.
- Current practical defaults: Claude Haiku 5.5 for selected image interpretation; Qwen3.8 Flash for bulk text classification/summarization; start with a low-cost model for blueprint synthesis and escalate to GPT 6 Luna or Gemini 4 Argon only if the evidence-linked reasoning is inadequate. The runtime must confirm the model remains available in the user's Go selector and use its current capability metadata.
- The current OpenCode Go price table lists Claude Haiku 5.5 at USD 0.10/MTok input and 0.50/MTok output, and Qwen3.8 Flash at USD 0.15/MTok input and 0.47/MTok output (subject to the applicable context-length tier and current Go terms). These are usage-accounting rates within the Go allowance, not a new SMAF subscription. The Go plan itself is listed at USD 10/month; model-specific 5-hour, weekly and monthly allowances apply. See the official Go model/usage table.
- Claude Haiku 5.5 accepts image input. For a 1000 × 1000 image, Anthropic's vision documentation estimates about 1,296 visual tokens before any accompanying prompt/response tokens. A handful of SEM/TEM images should therefore be a small fraction of the model budget; actual usage must be taken from provider counters rather than assumed.
- No local model installation, new API key, subscription, credit top-up or pay-as-you-go fallback without explicit author approval.
- Record actual token counters when returned. If unavailable, report "not exposed"; do not fabricate costs or token totals.
- The Go subscription fee is a fixed existing plan cost, not an incremental SMAF fee. Incremental use consumes the model-specific included allowance; any overage/top-up is a separate user-controlled billing decision.

## Current implementation boundary

The new interpretation registry stores completed model outputs and blocks exact duplicate records. The orchestration Skill is responsible for cache lookup before model invocation; the registry does not intercept arbitrary host model calls. Blueprint storage and writing gates already exist. Automatic scientific dependency inference, automatic model invocation and automatic end-to-end host interception remain out of scope.
