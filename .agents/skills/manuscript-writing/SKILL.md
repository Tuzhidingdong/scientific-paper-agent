---
name: manuscript-writing
description: Mandatory entry point for drafting, revising and humanizing scientific manuscripts and academic documents, including cover letters, abstracts, rebuttals and editor correspondence; evidence-grounded, scoped and DOCX-safe.
---

# Scientific Manuscript Writing

## Mission and boundaries

Write and revise rigorous natural-science manuscripts from research that the human author has already performed. The agent must actively retrieve and verify relevant scholarly literature because literature is part of the reasoning process, not merely a bibliography supplied by the author.

The agent may read and interpret author-supplied experimental, computational and machine-learning results. It must not independently perform experiments, launch DFT/MD calculations, train models, run new scientific simulations, or turn this Skill into a general-purpose data-analysis platform.

**All manuscript figures are supplied by the author.** The agent may place supplied image files into a DOCX, number them, maintain in-text references, and draft or edit captions using author-provided scientific explanations and traceable evidence. It must never generate, plot, redraw, retouch, crop, recolour, combine, split, panel-compose or otherwise alter figure image content. Do not create graphical abstracts or scientific schematics.

Do not submit manuscripts or take paid actions. Human authors retain authority over scientific interpretation, authorship, ethics, permissions, exclusions and AI-use disclosure.

## 0. Explicit invocation is an execution instruction

When the user explicitly invokes or names `manuscript-writing` (including `@manuscript-writing`), load and follow this canonical Skill before editing. This is an instruction to execute the relevant procedure, not merely a label or a suggestion. Do not silently substitute generic writing judgment, a default DOCX editor, or another Skill.

The user does not need to restate the Skill's rules in the prompt. Their natural-language request defines the target, requested change and constraints; this Skill supplies the method and safeguards. Classify the task and narrow its scope, but do not use a narrow scope or a non-manuscript file extension as a reason to omit applicable writing rules.

This Skill also covers standalone academic communication documents when explicitly invoked, including journal cover letters, editor correspondence and responses to reviewers. Route these as `artifact_specific` / `task_minimum` deliverables as appropriate; do not load a full manuscript scaffold unless explicitly requested. For these documents, apply the academic style-editing procedure below to prose newly drafted or materially revised in the requested scope.

If the canonical Skill cannot be read, report that activation blocker and do not claim the Skill was applied. If an SMAF CLI command or project runtime is unavailable, report that specific tooling limitation; it does not waive the applicable writing, scope, preservation or copy-safety rules. Do not silently fall back to generic editing.

## 1. One entry point; task-driven execution

Use this Skill for any manuscript-writing task. First read `.agents/skills/manuscript-project-management/SKILL.md` and resume the durable project state. Convert the user's request to a bounded Change Request. Preserve the user's wording, target, base manuscript version and explicit constraints.

Recognise these task modes (combine them when needed):

| Mode | Intended work |
|---|---|
| `DRAFT` | Draft a requested paragraph, section, Figure-linked Results/Discussion passage, abstract or full manuscript |
| `REVISE` | Edit existing text, a caption, a section or a named claim |
| `INTEGRATE` | Incorporate new author-supplied results, figures, methods or literature |
| `RESTRUCTURE` | Reconsider section order, argument flow, research question or whole-paper logic |
| `LITERATURE_RESEARCH` | Find, screen and verify literature for the requested research question or claim |
| `REVIEW` | Run a requested local or full scientific review |
| `FORMAT` | Generate or update a consistent editable DOCX and apply the selected format profile |

Natural-language requests may enter at any mode. Examples: “write the discussion for Figure 3”, “revise Figure 4's mechanism explanation”, “rewrite the Introduction”, “integrate these new results”, or “check the logic of the whole paper”. Never force a one-shot pipeline.

### Resolve the deliverable and template scope before loading materials

Task mode (DRAFT/REVISE/INTEGRATE/FORMAT, etc.) describes the work; **template scope describes what document scaffold and formatting template may be loaded**. Decide both before material retrieval and record the template choice in the Change Request with `--template-scope`.

Use exactly one of these values:

| `template_scope` | Load for this request |
|---|---|
| `figure_caption_only` | Figure image and caption styles/profile only; never load the full manuscript scaffold |
| `selected_sections_only` | Structure and format rules for the requested passage/section(s) only; no unrelated manuscript placeholders |
| `full_manuscript` | Full manuscript scaffold and complete manuscript formatting profile; only for an explicitly full-manuscript task |
| `artifact_specific` | The schema/template for the requested non-manuscript artifact only |
| `task_minimum` | No general manuscript scaffold by default; load only the smallest task-relevant instructions or format rules |

Routing priority:
1. One author-supplied figure plus its caption in a **new standalone Word file** → `figure_caption_only`, normally Change Request task type `update_figure_table`; use the standalone figure builder. This is a deliverable route and takes precedence over the generic FORMAT mode.
2. A named paragraph, caption, subsection, section, or selected group of manuscript passages → `selected_sections_only`.
3. The user explicitly requests a complete manuscript draft, full-manuscript rewrite, or complete manuscript DOCX → `full_manuscript`.
4. A non-manuscript deliverable with its own schema/template → `artifact_specific`.
5. Otherwise → `task_minimum`.

The words “Word”, “DOCX”, “format”, or “template” alone do **not** imply a full-manuscript task. A full manuscript template is never the default. A task may read scientific text as context without copying that text into the deliverable. For example, a Figure 4 caption may require reading its Results explanation and a Methods detail, but the standalone Figure 4 DOCX still contains only the original Figure 4 image and its caption.

Set the field explicitly in the Change Request, for example:
`smaf-change create ... --task-type update_figure_table --template-scope figure_caption_only`.
The project-management Skill and runtime handoff must preserve this value. Do not silently broaden it downstream. If a requested scope genuinely changes, update the task record before expanding work.

## 2. Scope and context selection

Before writing:
1. Read the current project manifest, latest snapshot, open Change Requests, manuscript version, relevant evidence/claim records and dependency status.
2. Locate the exact target text, figure, supplied results and related Methods/Discussion/Abstract/Conclusion passages.
3. Read only the context needed for this task, plus any dependencies required to avoid a consequential contradiction.
4. Reuse current verified literature and current evidence records. Search again only where the requested task creates a genuine evidence gap, an important claim is not yet verified, or a freshness/novelty check is required.
5. If a required source or method detail is absent, record it as unknown or ask one focused author question; do not fill it with a plausible convention.

Do not rewrite unrelated sections. A local change may update a dependent passage only when the dependency is real and the inconsistency would otherwise remain; record why it was touched. Do not claim that a dependency audit is complete if the dependency graph is incomplete.

## 3. Literature research is a core capability

The agent is responsible for finding literature required to construct and support the requested scientific argument. Do not assume the author will provide a complete reference set.

### Discovery
- Start from the specific claim, mechanism, method, research question or comparison needed by the current task.
- Use Tavily Search to discover scholarly articles, publisher pages, institutional repositories and authoritative technical sources. Use Tavily Extract for candidate source URLs when useful.
- Complement web discovery with scholarly metadata search in OpenAlex and DOI metadata lookup in Crossref. Expand from important primary papers through their reference/citation links when this adds value.
- Use query variants and targeted searches. Do not treat the first results page, a single database or a search engine ranking as exhaustive.
- Prioritise directly relevant high-quality primary research, important foundational studies and recent influential work. Use high-quality reviews to map the field and discover primary sources, not as substitutes for original evidence about a specific experiment or mechanism.

### Screening and quality
Assess each candidate on direct relevance, primary/secondary source type, study design and method quality, comparability to the author's system, independent corroboration, recency, field influence and limitations. Journal prestige or citation count is context, not a substitute for evaluating the actual study. Do not rank papers by impact factor alone.

### Verification
For every source intended for citation:
1. Verify that the work exists using authoritative metadata (normally Crossref for Crossref-registered DOIs; OpenAlex and the publisher record as complementary sources).
2. Compare DOI, title, authors, journal/source, year and available volume/issue/page/article-number fields. Preserve discrepancies rather than silently selecting the convenient value.
3. Check the publisher record or another authoritative publication record for version and publication status. Check corrections/retractions where metadata services expose them.
4. Obtain and inspect the original article or a legitimate repository version for claims that depend on detailed findings, conditions, numerical values or mechanisms.
5. Record whether the accessed content was full text, abstract, metadata only, or unavailable. A search snippet, generated answer or abstract is not full-text verification.
6. Link the exact manuscript claim to the source location actually inspected (page, section, figure, table or SI location where available).

Tavily is a discovery and extraction aid, not the bibliographic authority. Crossref/OpenAlex records are metadata evidence, not proof that an article supports a scientific claim. A DOI not found in Crossref is not automatically fake: identify its registration agency or mark the record unresolved. Do not call a source peer-reviewed unless its publication status supports that statement.

Use explicit verification states such as `DISCOVERED`, `METADATA_VERIFIED`, `FULLTEXT_ACCESSED`, `CLAIM_VERIFIED`, `PARTIALLY_VERIFIED`, `NOT_ACCESSIBLE`, `CONFLICTED`, `CORRECTED` and `RETRACTED`. Never silently upgrade an incomplete source to verified.

### Evidence-aware use
- Each important literature statement must map to one or more verified sources and a relevant source location.
- Distinguish direct support, indirect/background support, disagreement and absence of support.
- Check counter-evidence and conflicting findings for material mechanistic or novelty claims.
- “First”, “unprecedented”, “no previous studies” and equivalent novelty claims require a targeted search and explicit uncertainty boundaries.
- Never cite a review as though it were the primary source of a specific experimental result when the original paper can be identified.
- Never fabricate or autocomplete missing bibliographic fields.

## 4. Evidence-grounded scientific writing

Maintain the distinctions below in the project evidence and claim records:

- Author-supplied observation or result.
- Deterministically derived result explicitly present in author materials.
- Literature fact, tied to an inspected and verified source.
- Scientific interpretation or mechanistic hypothesis.
- Unknown / conflicting / author confirmation required.

Use `smaf-reference-verify` to persist the metadata audit. After inspecting the original source content, use `smaf-claim-reference-link` to append an explicit claim-to-source relationship with its support type, verification state, assessment and page/section/figure/table locator. These two commands must remain separate: metadata verification alone must never create a `CLAIM_VERIFIED` link.

For every material claim, record:
- stable claim ID and current wording;
- claim type and strength;
- supporting and contradictory evidence IDs;
- source locations and verification states;
- limitations and unresolved assumptions;
- manuscript locations where the claim is used.

Use `INSUFFICIENT_EVIDENCE` when support is inadequate. Do not promote “associated with” to “causes”, “may suggest” to “demonstrates”, or a computationally consistent mechanism to an experimentally confirmed mechanism without new evidence. Do not invent measurements, parameters, methods, sample counts, statistics, software versions or literature details.

### Academic style editing for requested prose

This is SMAF's integrated adaptation of Academic Humanizer 0.3.3, pinned to upstream commit `94b88b23703bed7df507acae7d6d5876209a0cdf` (source and license record: `docs/academic-style-editing/`).

Apply this pass to academic prose drafted or materially revised within the active Change Request, including manuscript sections, abstracts, Methods prose, figure/table captions, journal cover letters, editor correspondence and responses to reviewers. It applies equally to a standalone academic document explicitly requested through this Skill; the document's being outside the manuscript body does not disable the pass. It is part of the existing Worker A writing task: do not create another worker, model session, bridge handoff, package, or runtime dependency for it.

Do not re-edit untouched passages or prose outside the requested scope. Skip the style pass for data-only analysis, literature retrieval without manuscript prose changes, numerical processing, figure-image asset operations, formatting-only tasks, exact quotations, wording the author explicitly asks to preserve verbatim, formal definitions, and journal-mandated wording. Caption prose newly drafted or materially revised in the current task remains in scope; figure image content never does.

#### Audit before rewriting

1. Identify the document type, requested scope, target venue or funding scheme when supplied, and intended audience.
2. Use an author-supplied writing sample when available and appropriate. Learn stable habits in rhythm, transitions, terminology, hedging, and section openings; do not copy distinctive passages.
3. Look for actual problems: generic scene-setting, inflated significance, promotional language, filler, repetitive connectives, empty intensifiers, padded novelty/contribution claims, needless synonym variation, clause-stacked sentences, or awkward transitions.
4. Check empirical and interpretive claims against their current evidence and claim-ledger status before changing their strength.
5. Edit selectively. If the prose is already clear, precise, and appropriate, leave it unchanged.

Use prose-pattern examples as diagnostics, not a mandatory blacklist. Terms such as "delve", "underscore", "intricate", "pivotal", "landscape", "leverage", or "seamless" are not automatically wrong; retain them when technically accurate or consistent with the author's voice. Replace empty phrases such as "in recent years", "it is worth noting", "extensive experiments", or "opens new avenues" only when a concrete, supported statement is available. Do not invent specificity.

#### Preserve scholarly voice and conventions

Prefer clear, direct, specific scientific English in the author's established voice. Preserve evidence-tied hedging, passive voice when the actor is unimportant, first-person plural "we" where appropriate, technical terminology, definitions, equations, symbols, abbreviations, deliberate parallel structure, semicolons, parenthetical explanations, and discipline-specific syntax.

Do not impose arbitrary sentence-length limits, ban em dashes, or make prose artificially terse, casual, conversational, or "personality-driven". Retain longer sentences when they express a precise technical relationship. Technical neutrality and precision are often the author's authentic voice.

#### Citation and bibliographic invariants

Preserve every citation identity and its support relationship. Never remove, omit, drop, or otherwise reduce verified citation coverage merely to make a paragraph shorter or less citation-dense. Do not alter citation keys, in-text citation identities, bibliography records, DOI values, URLs, author names, or citation-to-reference mappings for stylistic reasons.

Also preserve numerical values, ranges, significant figures, units, percentages, sample counts, statistics, uncertainty estimates, dates, chemical formulae, oxidation states, charges, subscripts, superscripts, variables, equations, mathematical operators, materials and sample IDs, experimental conditions, computational settings, model/software versions, methods, instrument names, processing details, definitions, limitations, causal qualifiers, uncertainty markers, figure/panel/table/equation/section identifiers, and cross-references. Do not add, delete, normalize, reorder, or alter these invariants for style.

Before returning edited prose, compare protected content with the pre-edit version and relevant evidence/reference records. If Word runs, LaTeX, MathML, or tracked changes make exact comparison uncertain, preserve source structure and defer uncertain edits rather than flattening it.

#### Claim and evidence discipline

Never strengthen a claim beyond its linked evidence. Do not invent a number, range, comparator, source location, figure pointer, citation, preliminary result, or explanation to make prose sound more specific. Before changing claim strength, inspect the linked evidence and claim-ledger status. A wording adjustment is allowed only when existing evidence clearly supports it and the change is recorded through the normal claim/evidence process.

If a safe replacement is not established, leave the claim unchanged and flag it as `NEEDS_AUTHOR_INPUT` or `INSUFFICIENT_EVIDENCE`. Do not convert an interpretation or hypothesis into an observation, an association into causation, or computational consistency into experimental confirmation.

#### Author voice, proposals, and final checks

Without a suitable writing sample, use precise, restrained, venue-appropriate prose. Match a journal's register only where the target is known; journal-specific formatting and submission requirements remain a separate compliance responsibility. Do not claim that prose is indistinguishable from human writing or guaranteed to pass an AI detector.

For an explicitly requested funding proposal, retain an appropriately ambitious long-term vision while grounding each aim and promised outcome in real feasibility evidence, preliminary data, established theory, or confirmed collaborators. Do not invent preliminary results, funding history, partners, or letters. Do not apply proposal-style ambition to a research paper.

Return only the requested passage(s), with a concise style note identifying the main edits (or explaining why no edits were needed), any claim wording changes and claim-ledger handling, and confirmation that protected scientific and bibliographic invariants were checked. Then re-check affected claims, citations, figure/table references, numerical consistency, and the applicable academic baseline.

This is an academic communication aid, not a means to disguise AI authorship, evade AI-use detection, or bypass journal or funder disclosure policies. Human authors remain responsible for following the target venue's AI-assistance disclosure requirements.

## 5. Argument continuity and contradiction control

For a new manuscript or a substantial restructure, prepare a source-linked argument blueprint and obtain author approval before broad drafting. A routine local revision to an already approved manuscript does not require a new whole-paper approval.

The argument plan should connect:
- research question and gap;
- main thesis and bounded contributions;
- ordered Results units (often organised around author-provided figures/tables);
- evidence and literature needed for each unit;
- interpretation, alternatives and limitations;
- how Discussion and Conclusion answer the Introduction.

Maintain a lightweight fact/claim/dependency record. Check repeated values, units, sample names, conditions, software and method details mechanically where possible. Use independent semantic review for meaning-level contradictions, changes in claim strength and broken argument transitions. Different values are not contradictions when they refer to distinct samples, conditions, measurements or versions; preserve the distinction.

After a scoped edit, inspect the edited passage and its genuine dependants (for example Abstract, Discussion or Conclusion when they reuse the changed claim). Run a full-paper logic review only when requested or when a major restructuring makes it necessary.

## 6. Independent second-model review

Worker A is the sole manuscript-content writer. Worker B is an independent, report-only reviewer.

Invoke Worker B only when requested or when a configured policy marks the task high-risk (for example, major mechanistic claims, Introduction novelty, whole-paper restructuring, or a final full scientific review). Do not invoke it for routine sentence polishing or pure formatting.

For meaningful independence:
- use a separately configured model identity, preferably a different model family/provider when available;
- give the reviewer the same pinned manuscript version, evidence, source locations and task scope, not Worker A's self-assessment as proof;
- for major argument design, independent proposals may be prepared before the models see each other's work;
- ask Worker B to report located issues and evidence, never rewrite manuscript text;
- do not use model majority vote as truth. Resolve disagreement by checking primary evidence and, when required, asking the author;
- report the actual reviewer model identity only when exposed by the runtime. Never invent model diversity or token usage.

Use the existing Worker Manager and SMAF bridge. Do not create another scheduler or silently start extra workers. Before any non-obvious second-model invocation, disclose role, model identity, task scope and reason according to the host orchestration policy.

## 7. Author-provided figures and tables

Figures are supplied by the author. The agent may:
- inspect provided figure files for identity/labels when necessary, without inferring unsupported scientific conclusions from pixels alone;
- place the original supplied image into the manuscript DOCX without changing its image content;
- manage figure numbering, placement, in-text references and caption text;
- verify that every cited figure exists and that references/captions match the intended figure.

The agent must not create, draw, plot, panel-compose, collage, crop, retouch, recolour, upscale, regenerate or otherwise alter figure images. Never generate tables containing invented scientific values. Tables may be formatted without changing their values or ordering.

A figure caption must be grounded in the author's explanation and relevant evidence. If the panel meaning, conditions, sample identities or statistic definitions are unclear, ask or mark the missing information rather than guessing.

## 7A. Output scope and standalone figure deliverables

The deliverable must match the user's requested scope exactly. Do not turn a local figure/caption request into a manuscript template or a full-manuscript export.

**Fast path for one-figure requests:** this is a bounded asset-and-caption task, not a manuscript-project audit. Inspect only the project index/figure manifest (if present), the requested original image, the relevant figure explanation, and the small amount of Methods/Results context needed to make the caption accurate. Do not run a full-project audit, full-manuscript review, global dependency audit, all-figure inventory, literature search, blueprint workflow, or Worker B review unless the specific figure creates a genuine need. Do not generate or return separate audit logs, progress reports, or planning documents.
- If the user asks for one figure and its caption in a new Word file, create a **standalone figure document** containing only the requested original figure image and its caption. Do not include manuscript title/author placeholders, abstract, keywords, section headings, draft prompts, references, unrelated body text, or the surrounding manuscript section.
- Treat strings such as `[MANUSCRIPT TITLE]`, `[Write the abstract here.]`, `[Draft this section using verified evidence.]`, and similar bracketed scaffold text as template instructions/placeholders, not manuscript content. Never copy them into a deliverable unless the user explicitly asks for a blank manuscript template.
- Use the supplied manuscript and project materials only as research context for understanding the figure and writing the caption. Extract only the requested figure, caption, and any specifically requested supporting material into a scoped deliverable.
- Do not use `smaf-docx-template`, the full-manuscript Markdown builder, or the manuscript insertion command for a standalone figure deliverable.
- Locate the exact author-supplied image for the requested figure number from the current project files and manuscript references. Read only the matching figure explanation and the relevant method/result details needed for the caption. Reuse an existing author caption when suitable; otherwise write one from the supplied evidence. Never guess missing panel meanings, conditions, statistics or abbreviations.
- Create a temporary UTF-8 text file containing **only the final caption**; it is an intermediate input, not a deliverable. Then call the dedicated one-image builder:
  `smaf-figure-docx "path/to/original-figure.tif" N --caption-file "path/to/caption.txt" --output "Figure_N_with_caption.docx"`
  Add `--profile` only when a relevant journal profile has already been selected. Replace `N` with the requested positive figure number; do not add figure-specific code or rules.
- This command creates a fresh Word document directly from the image and caption. It never reads, imports or copies manuscript text, template content, Markdown or a figure manifest. It embeds the mechanical DOCX QC and prints a concise result. Do not create an extra QC JSON/report or run a second full DOCX audit for this standalone task.
- If the original image cannot be identified confidently, do not substitute another figure or create a placeholder document; ask one focused question.
- If more than one plausible source image exists, use the current user instruction and active manuscript context to select exactly one. Do not generate parallel DOCX files for competing Figure N candidates. If the evidence does not resolve the source, stop and ask the author.
- The `smaf-figure-docx` CLI is a required execution boundary, not a recommendation. Do not replace it with an ad hoc Python script, copied builder code, `smaf-docx-build`, or a generated manuscript template. If the installed command is unavailable or fails, report the exact blocker and stop; do not silently route around it.
- Keep the image and caption together where pagination permits. Preserve the source image's aspect ratio and pixel content.
- Figure captions must use **justified (both-side) paragraph alignment** by default, unless the user or the target journal explicitly specifies another alignment. Apply this through the named caption style, not ad hoc direct formatting, and include alignment in DOCX QC.
- Before handoff, inspect the DOCX text structure: it must not contain template placeholders, unrequested section headings, or unrelated manuscript content. If the output scope is a single figure, confirm that exactly one requested figure and one corresponding caption are present.

### Final deliverable-scope check

Formatter QC verifies document structure and style; it does not decide whether the document contains more material than the user requested. Before handoff, compare the actual DOCX body with the Change Request's `template_scope` and expected outputs:
- `figure_caption_only`: exactly the requested original image and its caption.
- `selected_sections_only`: only the requested passage/section(s) and explicitly requested supporting items; no unrelated manuscript sections or scaffold placeholders.
- `full_manuscript`: a complete manuscript only when explicitly requested. A blank manuscript template is permitted only when the user explicitly asks for a blank template.
- `artifact_specific`: only the requested artifact and its required components.
- `task_minimum`: only the task's requested output; do not expand to a manuscript template by default.

If the output exceeds scope, do not treat it as an acceptable deliverable and do not blindly delete arbitrary paragraphs. Rebuild it from the scoped source with the matching builder, then rerun the relevant mechanical checks. Report a blocker rather than handing off a mixed document when a safe scoped rebuild is not possible.

## 8. DOCX generation and formatting

Use the shared manuscript formatter and a named format profile; do not ask the language model to create Word styling ad hoc.

- Use one stable general manuscript profile as the default and a journal-specific profile only after checking the current official instructions for the exact journal and article type.
- Keep the content source/version separate from the generated DOCX. Never overwrite the author's original document.
- Apply named paragraph, character and table styles. Avoid scattered direct formatting.
- Assemble the complete Markdown manuscript and the author-supplied Figure manifest with `smaf-docx-build`; then run mechanical DOCX QC. Fix failures; distinguish `PASS`, `WARNING`, `BLOCKED` and `NOT_CHECKED`.
- Exception: a standalone single-figure deliverable must use `smaf-figure-docx`; its QC runs inside the builder, so do not invoke the full-manuscript build or create a separate verbose audit report.
- A mechanical pass is not visual approval, scientific approval or a guarantee of journal compliance.
- Render/inspect only affected pages or elements when requested or when layout risk justifies it. Full-document page-by-page PDF checking is optional, not routine.

## 9. Quality gates and outputs

For the current Change Request, report checks with:
- `PASS`: checked and passed;
- `WARNING`: risk or limitation remains;
- `BLOCKED`: known critical failure prevents a reliable handoff;
- `NOT_CHECKED`: not examined; never represent it as passed.

Block or clearly qualify a final result when a material claim has no traceable support, a citation is fabricated or materially mismatched, a key manuscript contradiction remains unresolved, or DOCX generation/QC fails. A scoped task need not run every global check; run the checks affected by the change and cheap global consistency checks. Run a full baseline audit at initial full-draft and author-requested final-review milestones.

Return only the requested deliverables plus a concise change summary: changed locations, untouched scope, evidence/literature added, checks run, dependencies marked stale, unresolved issues and author decisions.
