# SMAF Manuscript Content Contract v1.0

**Normative rule:** every file delivered as a manuscript or manuscript fragment must contain only content that belongs in the requested academic paper component(s). This applies to complete manuscripts, individual sections, figure/table documents, captions, abstracts, methods fragments and Supporting Information. The output format being DOCX does not turn an internal work report into manuscript content.

This contract governs **what may appear in the manuscript file**. It is separate from the scientific-integrity rules, figure-production rules and Word-formatting profile.

## 1. Declare the document class before writing

Every manuscript-content task must declare a document_class and the exact requested_components in a manuscript_output_contract that conforms to schemas/manuscript_output_contract.schema.json.

Supported classes:

- full_manuscript: a complete article draft organised for its article type.
- manuscript_fragment: a bounded selection of manuscript components.
- academic_section: one or more explicitly requested sections or subsections.
- figure_and_caption: exactly the requested figure artwork and its editable paper caption; no extra manuscript prose.
- table_and_caption: the requested editable table and its paper caption/footnotes.
- supporting_information: scientific supplementary content and its own captions, tables, equations and references.

For partial work, the declared components are the maximum scope. Do not add an abstract, introduction, results section, methods section, discussion, conclusion, references, declarations or a title page unless requested or strictly necessary to make the requested component intelligible. Explain any necessary addition to the author before integrating it; do not silently expand the DOCX.

## 2. What belongs in a scientific paper

The following are recognised academic-paper content classes. Applicability depends on article type, study design, target journal and author-confirmed facts; this list is not a requirement to include every item in every paper.

### 2.1 Front matter
- Article title.
- Author names in the author-approved order.
- Author affiliations and any verified present-address information.
- Corresponding-author information, ORCID, equal-contribution notes or other author notes only when confirmed and required/appropriate.

### 2.2 Abstract and indexing information
- Abstract, structured or unstructured as appropriate to the article type and target journal.
- Keywords or other journal-requested indexing terms.

### 2.3 Main scholarly narrative
The structure must fit the article type. Do not force one structure onto all papers.

- **Original research:** normally an IMRAD-based narrative (Introduction; Materials/Methods; Results; Discussion), with a conclusion where useful or required. Results and Discussion may be separate or combined. Section names and order are journal-dependent.
- **Review:** a critical, organised synthesis of the literature, with an introduction, thematic/analytical sections, research gaps and a conclusion/outlook. A systematic or scoping review also needs the appropriate search and selection methods.
- **Systematic review/meta-analysis:** methods and results appropriate to the review protocol, eligibility, search, screening, data extraction, risk-of-bias and synthesis; apply the relevant reporting guideline.
- **Methods/protocol/resource paper:** rationale, reproducible method or resource description, validation/benchmarking, limitations and implications as appropriate.
- **Perspective/commentary:** a clearly framed scholarly argument, evidence-based analysis and implications; do not invent original experimental sections.
- **Computational, theoretical or machine-learning research:** use a structure that reports model/system construction, input data, assumptions, computational settings, validation, uncertainty and reproducibility. These are content requirements, not necessarily mandatory section titles.

### 2.4 Scientific objects and scholarly apparatus
- Results figures, schemes, images and their editable captions/legends.
- Editable tables with titles/captions, headings, units, notes and footnotes.
- Equations, mathematical notation, nomenclature and definitions.
- In-text citations and a matching bibliography/reference list.
- Appendices or supplementary-information callouts when they are part of the requested paper.

### 2.5 End matter and research-transparency statements
Include only when applicable, supported and/or required by the target journal:
- Acknowledgements and permissions.
- Funding and grant information.
- Author contributions/CRediT.
- Competing-interest declarations.
- Data availability and code/software availability.
- Ethics approval, consent, permits, trial/registry information and other study-specific statements.
- Generative-AI disclosure where the journal requires it and the author confirms the facts.
- Supplementary-information descriptions and other journal-requested statements.

Never insert generic defaults such as “no funding”, “no conflicts”, “not applicable”, “data available on request” or an ethics approval statement without the required evidence and author confirmation.

## 3. What must never be inserted into a manuscript DOCX

The following are internal workflow, production or audit materials, not academic-paper content. Keep them in project records, handoff results, QC JSON, logs or separate reports—not in the manuscript or manuscript fragment:

- SMAF QC certificates, QC scores, PASS, FAIL, PASS_WITH_VISUAL_REVIEW labels or statements that a figure is “SMAF compliant”.
- Provenance certificates, Artifact IDs, internal registry IDs, SHA-256 hashes, local file paths, source-script paths or internal filenames.
- Lists of exported files/formats, TIFF DPI audit details, font-audit results, dimensions certificates or other production metadata.
- Worker/Agent names, model/provider names used to draft the text, token usage, handoff IDs, Change Request IDs, task status, execution logs, planning notes or progress reports.
- Agent self-assessments, generated-work disclaimers, “what I changed” summaries, unresolved internal to-do lists or implementation notes.
- Generic publisher/house-style compliance claims (for example, “Nature Portfolio House Style”) unless the statement itself is a verified, explicitly requested scholarly fact—which a house-style certificate is not.
- Extra sections or paragraphs that were not requested and do not belong to the declared article component.

A method or research result may legitimately discuss quality assurance, data provenance, software, code or model validation. The prohibition concerns **SMAF's internal production/audit metadata**, not legitimate scientific content.

## 4. Figure and caption are separate scholarly objects

For figure_and_caption:
- The image is the figure artwork.
- The caption begins with the formal figure number (for example, “Figure 4.”), followed by a concise descriptive lead and panel-specific explanation.
- The caption may define samples, conditions, abbreviations, plotted quantities, units, symbols, error bars, sample size and statistical treatment when needed to interpret the figure.
- The caption must not become a Results/Discussion subsection or a second Methods section.
- Do not add an extra blue/bold figure title above the artwork. The figure number and descriptive lead belong in the caption unless the author or exact journal template requests another arrangement.
- Do not insert QC reports, provenance certificates, model-validation narratives, unrequested Methods or Results paragraphs, or a new manuscript section.

For a figure-only deliverable, run:

~~~powershell
smaf-manuscript-content-qc Figure_4.docx --document-class figure_and_caption --component figure_and_caption
~~~

The checker requires one image and one editable Figure caption, with no other body text. Its deterministic report is an internal audit artifact and must not be copied into the DOCX.

## 5. Content and production records must remain separate

| Manuscript deliverable | Internal project/audit record |
|---|---|
| Figure image and editable caption | FigureSpec, source artifact IDs, hashes, source script |
| Methods description of the actual computation | Raw software input files, execution logs, environment manifests |
| A scientific data/code availability statement | Registry paths, internal IDs and file checksums |
| Paper text and references | QC JSON, format audit, Worker result, token metrics |
| Author-approved declarations | Pending author queries and internal task status |

The project may link the paper to these records through its private manifest and dependency graph. They do not become manuscript prose.

## 6. Scope and acceptance rules

Before producing a Word file, the orchestrator must:
1. Preserve the user's exact requested scope in the Change Request.
2. Select the document class and requested components.
3. Read this contract and the article-type baseline.
4. Generate only those academic-paper components.
5. Keep all production and audit material outside the DOCX.
6. Run smaf-manuscript-content-qc with the declared document class.
7. Run smaf-manuscript-normalize and smaf-manuscript-qc for GENERAL_BASELINE typography, then render and inspect the DOCX.
8. Report QC outcomes separately in the conversation or project audit record.

For Worker A DOCX outputs using `journal_profile=null` or `GENERAL_BASELINE`, the runtime bridge independently rejects known internal-only production text, rejects text runs without explicit Times New Roman/black/baseline size, and runs the complete GENERAL_BASELINE layout audit. This gate complements—not replaces—the full document-class and scientific review.

A named journal profile must have its own registered deterministic DOCX normalizer and QC profile. The GENERAL_BASELINE normalizer must never overwrite an exact journal template. SMAF does not yet ship journal-specific DOCX normalizers/auditors; until a requested journal profile is implemented and tested, the bridge blocks DOCX delivery for that profile rather than silently applying the wrong format.

## 7. Standard basis and scope limitation

There is no single universal section order for every scholarly article. ICMJE states that original research is usually organised as Introduction, Methods, Results and Discussion, while other article types may require different structures. The exact journal and article type control the final order and required declarations.

References:
- ICMJE, Recommendations: Preparing a Manuscript for Submission to a Medical Journal, updated January 2026: https://icmje.org/recommendations/browse/manuscript-preparation/preparing-for-submission.html
- Nature, Formatting Guide: https://www.nature.com/nature/for-authors/formatting-guide
- EQUATOR Network reporting-guideline library: https://www.equator-network.org/

These are foundations for the content framework, not a claim that medical-journal rules apply to every field. Field-specific and exact-journal requirements must be checked when applicable.

## 8. Creating the contract in a Change Request

The Change Request CLI supports explicit manuscript output scope. Example for a Figure-and-caption-only document:

~~~powershell
smaf-change create --project-root . --request "Create Figure 4 and its caption in a new Word file only." --task-type update_figure_table --figure-table-id "Figure 4" --expect "New editable DOCX containing Figure 4 and its caption" --document-class figure_and_caption --article-type original_research --manuscript-component figure_and_caption --exclude-manuscript-component "Results prose" --exclude-manuscript-component "Methods subsection" --exclude-manuscript-component "QC and provenance certificate"
~~~

For a Results subsection:

~~~powershell
smaf-change create --project-root . --request "Draft the requested Results subsection." --task-type draft_section --location "Results / subsection 2" --document-class academic_section --article-type original_research --manuscript-component results
~~~

The contract is persisted in the immutable Change Request record and copied into the Worker A handoff. It therefore survives session changes and can be audited independently of the worker's prompt.
