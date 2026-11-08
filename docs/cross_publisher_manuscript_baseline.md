# SMAF Cross-Publisher Manuscript Preparation Baseline v1.0

**Default writing and manuscript-preparation standard when no publisher or target journal has been specified.**

This is the operational default for Worker A and Worker C. It is a conservative, broadly portable scientific-manuscript baseline, not a claim that every publisher or discipline uses identical rules. It prioritises clear scientific communication, reproducibility, traceable evidence, editable source files and easy conversion to a journal's house style.

## 1. Rule hierarchy and operating modes

Apply this hierarchy:
1. Exact journal instructions: current official instructions for the named journal, article type and review model.
2. Publisher instructions: current official publisher guidance where journal instructions are silent.
3. SMAF Cross-Publisher Baseline: this document, used whenever levels 1 and 2 are unspecified or do not resolve a question.
4. Author-confirmed decisions: author choices may determine legitimate scientific content and presentation preferences, but cannot waive research-integrity requirements.

The absence of a target journal is not a reason to stop drafting or repeatedly ask the author to choose a publisher. Use this baseline automatically and label the manuscript GENERAL_BASELINE. Do not claim compliance with a specific journal.

When a target journal is later selected, create a dated journal profile, identify deviations from this baseline and convert the manuscript without changing its scientific meaning or author-confirmed facts.

Rule classes:
- BASELINE_DEFAULT: use unless a journal or author-approved scientific reason requires otherwise.
- UNIVERSAL_INTEGRITY: never waive.
- STUDY_CONDITIONAL: apply only when triggered by the study design or subject.
- JOURNAL_OVERRIDE: presentation/submission detail replaced by an official journal rule when known.
- AUTHOR_CONFIRMATION: fact or decision that must come from the author.

## 2. Default article structure

For original experimental, computational, modelling or data-driven research, use this default order:

1. Title
2. Author and affiliation block (maintained in canonical metadata; separate title page if anonymisation or journal workflow requires)
3. Abstract
4. Keywords
5. Introduction
6. Materials and Methods / Experimental and Computational Methods
7. Results
8. Discussion
9. Conclusions (concise; may be combined with Discussion if appropriate)
10. Author declarations, as applicable: acknowledgements, funding, author contributions, competing interests, data availability, code availability, ethics/consent/permits and other required statements
11. References
12. Tables and figure legends, where a separate end-matter arrangement is useful
13. Supplementary Information / Supporting Information, managed as a separately versioned companion package where appropriate

This is a starting structure, not a requirement to force every paper into five numbered sections. Use unnumbered headings if they improve readability. Keep Results and Discussion separate by default because this distinguishes observations from interpretation; combine them only when the argument is clearer that way or a journal requires it.

### Article-type adaptations
- Review / critical review: Introduction and scope; transparent literature-search and selection method where a systematic or structured review is claimed; thematic synthesis; critical discussion; research gaps/outlook; conclusions. Do not invent a systematic search method for a narrative review.
- Systematic review / meta-analysis: follow the relevant reporting guideline (e.g. PRISMA) and provide search strategy, eligibility criteria, screening/selection flow, extraction and synthesis methods, and protocol/registration where applicable.
- Methods / protocol paper: rationale, design principles, materials/data, detailed procedure, validation/benchmarking, limitations and availability of protocol/code/data.
- Short communication / letter: compress sections but do not omit essential methods or limitations merely to shorten the text.
- Perspective / opinion: distinguish evidence-based synthesis from author viewpoint; do not present opinion as new experimental evidence.
- Case study / field study: explain context, site/sample selection, temporal and spatial coverage, measurement protocol, quality assurance and transferability.
- Computational / theoretical / machine-learning study: describe model/system construction, input data, boundary/initial conditions, approximations, software and versions, parameterisation, convergence/validation, uncertainty, data splitting/leakage controls and reproducibility as applicable.

If article type is unknown, default to original research only when supplied evidence demonstrates original research. Otherwise ask one focused question or label the proposed structure provisional.

## 3. Title, abstract and keywords

### Title
- Use a concise, informative title that states the system/material/topic and central scientific focus without overstating novelty or causality.
- Prefer sentence case as the portable drafting default. Convert capitalisation only when the journal specifies it.
- Avoid unexplained abbreviations, unnecessary promotional terms, unsupported superlatives and citations.
- Use chemical formulae, symbols and species names accurately; preserve correct subscripts/superscripts in editable source.
- Do not impose a universal word/character limit. Check the target journal when known.
- Keep a running title separate and create one only when requested; never silently truncate the full title.

### Abstract
- Write a self-contained abstract that accurately matches the final manuscript.
- For original research, use this logical sequence: brief problem/context; knowledge gap or objective; approach/method; most important quantitative or otherwise specific findings; conclusion and significance within evidence limits.
- Use an unstructured paragraph by default. Use structured headings only when required by the journal or clearly appropriate to the article type.
- Include representative quantitative results where central and available; include units and comparison context. Do not invent values or report only vague claims such as "significantly improved".
- Avoid citations, footnotes, undefined abbreviations and unexplained symbols unless a journal explicitly permits them.
- Do not add a graphical abstract unless requested by the author or required by the selected journal.

### Keywords
- Provide 4–6 specific keywords as the SMAF drafting default, unless the author or journal sets another number.
- Prefer searchable concepts, materials, methods and phenomena; avoid merely repeating every title word.
- Use established terminology and controlled vocabularies where relevant; do not invent indexing terms.
- Keyword count and placement are journal overrides.

## 4. Introduction

Use a funnel-shaped argument:
1. Establish the research problem and why it matters.
2. Summarise the directly relevant state of knowledge using verified literature.
3. Identify a specific unresolved question, limitation or knowledge gap.
4. Explain the rationale and objective(s) of the present study.
5. State hypotheses only if genuinely formulated and appropriate.

Do not claim a gap merely because a search did not find a paper. Avoid unsupported "first", "novel", "unprecedented" or "never reported" claims. Do not place the study's results or conclusions in the Introduction. The final paragraph should make the objective and scope clear without becoming an abstract.

## 5. Materials and Methods

Describe what was actually done, not what would normally be done. Include, where relevant:
- Materials, chemicals, suppliers, grades, purity and preparation.
- Sample origin, composition, pretreatment, synthesis, storage and identifiers.
- Experimental setup, instrument manufacturer/model, key settings, calibration and measurement protocol.
- Controls, blanks, replicates, sample sizes and definition of independent experimental units.
- Environmental and operating conditions, including temperature, pressure, pH, concentration, flow, current density, loading and duration.
- Computational models, equations, assumptions, boundary/initial conditions, convergence criteria, pseudopotentials/basis sets/functional choices, force fields, model versions and parameters.
- Machine-learning data provenance, preprocessing, feature/label construction, split strategy, leakage prevention, hyperparameter selection, validation/test separation, uncertainty and software/library versions.
- Data processing, fitting, normalisation, baseline correction, image processing and exclusion criteria.
- Statistical tests, assumptions, multiple-comparison corrections, software/version and significance thresholds.
- Ethics approval, consent, permits, safety and registration details when applicable.

Provide enough detail for a competent reader to understand and, where feasible, reproduce the work. If a parameter or method detail is missing, mark it unknown and ask the author; do not fill it with a conventional value. Distinguish procedures planned before the study from post hoc/exploratory analyses.

## 6. Results

- Present results in the logical order of research questions and methods, not the order files were received.
- Start each subsection with the question or result being addressed; report the observation and direct evidence.
- Report exact values, units, sample sizes, uncertainty and statistical outputs where relevant and available.
- Distinguish independent replicates from technical repeats. Define n when ambiguous.
- Report absolute values as well as derived percentages/normalised values when needed.
- Refer to each figure/table in numerical order and explain the main observation in the text.
- Do not narrate every number already visible in a table or figure; highlight patterns, comparisons and exceptions.
- Include negative, null, conflicting and failed results when they materially affect interpretation; explain exclusions transparently.
- Do not insert mechanistic certainty into a purely observational result. Save interpretation for Discussion unless a concise interpretation is needed to orient the reader.

## 7. Discussion

Use this sequence:
1. Summarise the main findings in relation to the stated objectives.
2. Interpret what the results mean and how strongly evidence supports each interpretation.
3. Compare with relevant prior studies, explaining agreement and disagreement rather than listing citations.
4. Discuss plausible mechanisms and distinguish direct evidence from inference.
5. State limitations, uncertainty, alternative explanations and scope boundaries.
6. Explain implications and realistic future work without unsupported promises.

Do not repeat Results. Do not claim causality from correlation or mechanism from indirect evidence alone. Do not selectively compare only favourable literature. Explain disagreements with prior work where possible, considering conditions, materials, methods, sample populations, models and uncertainty.

## 8. Conclusions

- Provide a short, direct answer to the research objective.
- State only conclusions supported by results and analysis.
- Do not introduce new data, references or claims not discussed in the paper.
- Distinguish demonstrated findings from proposed mechanisms, hypotheses and future possibilities.
- Avoid generic claims such as "this work opens new avenues" unless followed by a specific, justified implication.
- Do not restate the abstract word for word.

## 9. References and citation workflow

There is no genuinely universal publisher citation style. Numeric, superscript numeric and author–date systems are all common. Therefore:
- During drafting with no target journal, maintain references as structured records with stable citation keys and render readable author–year citations in the working manuscript. This is a provisional working representation, not a claim of journal-style compliance.
- Store complete available metadata: authors, title, journal/book/source, year, volume, issue, pages or article number, publisher where applicable, DOI and source URL/access date for web sources.
- Verify each reference against the original paper, publisher record, DOI registry or trusted bibliographic index. A search snippet alone is insufficient. For registered DOI-bearing references, use `smaf-reference-verify` for a cached Crossref metadata comparison, then resolve mismatches against the original source.
- Cite primary research for specific experimental findings whenever possible; use reviews for synthesis and context, not as substitutes for key original sources.
- Every citation must support the statement it is attached to. Do not cite papers merely because their title appears relevant.
- Mark preprints as preprints and distinguish them from peer-reviewed publications. Check corrections/retractions where discoverable.
- Do not cite inaccessible or unverified sources as though read. If only an abstract was available, record that limitation.
- Ensure every in-text citation resolves to one reference and every reference is cited, unless a journal permits otherwise.
- Do not manually renumber citations during drafting. Use a reference manager or stable citation keys so the bibliography can be converted to the target journal's CSL/style at submission.
- Never invent DOI, page range, volume, issue, author list or publication status. Preserve unavailable fields as unknown.
- Do not use AI-generated text as a bibliographic source.

## 10. Figures and graphical material

Detailed appearance/export requirements are in docs/scientific_figure_standard.md. When no journal is specified, apply the SMAF house style as the default production profile, while preserving editable source data and scripts.

Cross-publisher content rules:
- Each figure must answer a defined scientific question and contribute to the manuscript's argument.
- Number figures in order of first citation; cite every figure in the text.
- Use panel labels consistently (a, b, c...) and explain each panel in the caption.
- Captions should identify the system/sample, conditions needed to interpret the panel, what is plotted or shown, units, symbols, error bars/statistics and abbreviations.
- Make figures interpretable without requiring readers to search Methods for basic labels, but avoid repeating the entire Methods section in captions.
- Do not place a redundant title inside the plot; use the caption for its descriptive title.
- Preserve raw images and processed versions; record transformations. Do not fabricate, selectively erase, splice or materially alter image evidence. Disclose permitted adjustments where required.
- Avoid duplicating the same data in a figure and table unless duplication serves a clear purpose.
- Check legibility at intended print/column size, axis units/scales, error bars, colour accessibility, panel order and consistency.
- Graphical abstracts, TOC graphics and highlights are optional until a journal or author requests them.

## 11. Tables

Use detailed visual rules in docs/scientific_figure_standard.md. In content and structure:
- Number tables in order of first citation and cite every table in the text.
- Give each table a concise, self-contained caption/title.
- Put units in column headings, define non-standard abbreviations and explain symbols/statistics in footnotes.
- Report sample size and statistical definitions where needed.
- Use consistent significant figures and decimal places appropriate to measurement precision; do not imply unjustified precision.
- Keep source data editable (e.g. CSV/XLSX) and retain provenance.
- Do not duplicate figure data without a clear rationale.
- Use a table when exact values or structured comparison are more useful than a plot or prose.

## 12. Equations, units, symbols and abbreviations

- Use SI units by default where scientifically appropriate; retain conventional non-SI units when standard in the field and define conversions consistently.
- Use consistent symbols, italicisation of variables, subscripts/superscripts and equation numbering.
- Define non-standard abbreviations at first use in the abstract and again in the main text if needed for standalone readability. Avoid excessive abbreviation.
- Use standard chemical nomenclature, oxidation-state notation, species names and mathematical symbols. Check formulae and charges carefully.
- Number equations only when referenced later or needed for clarity.
- Define symbols immediately after equations or in a nomenclature list when many are used.
- Keep decimal separators, significant figures, uncertainty notation and unit spacing consistent.
- Do not change numerical precision solely to make values look more impressive.

## 13. Supporting Information (SI)

Treat SI as a companion evidence package, not a dumping ground.
- Keep SI logically organised, clearly titled and cross-referenced from the main text.
- Use stable numbering such as Figure S1, Table S1, Scheme S1 and Section S1; apply one convention consistently.
- Include extended methods, validation, additional controls, supporting results, derivations and parameter tables where they support reproducibility or completeness but interrupt the main narrative.
- Every SI item cited in the main text must exist; every item should have a clear purpose.
- Maintain a separate SI contents inventory and verify cross-references after revision.
- Preserve editable source files and original data. Do not hide essential methods or central evidence in SI.
- Follow journal requirements for a combined SI PDF versus separate source/data/video files when known. Until then, keep content modular and exportable.
- Do not assume SI is peer-reviewed, published, indexed or subject to identical copyright/licensing rules across journals; check the target journal.

## 14. Declarations and research transparency

Maintain canonical, author-confirmed records for funding and grant identifiers; acknowledgements and permission to name individuals; author contributions/CRediT roles; competing interests; data availability and repository identifiers; code/software availability and versions; ethics approval, consent, permits, trial/registry information where applicable; generative-AI declarations when required; and discipline-specific statements.

Keep these statements factual. "No funding", "no conflict", "not applicable" and "data available on request" are not interchangeable defaults; use only when confirmed and appropriate. Never fabricate an ethics committee, approval number, funder, grant, repository accession or author contribution.

## 15. Reporting guidelines and study-specific standards

Identify applicable reporting guidance from the study design and field. Examples include CONSORT, PRISMA, STROBE, STARD, ARRIVE, CARE, TRIPOD, SAGER and EQUATOR resources. These examples are not a checklist to apply indiscriminately. Select the relevant guideline, verify its current version and complete the applicable checklist when the study design triggers it.

For environmental/materials/chemistry/engineering work, identify relevant field-specific expectations where applicable:
- adequate description of material composition, synthesis/pretreatment and characterisation;
- calibration, blanks, controls, replicates and measurement uncertainty;
- complete electrochemical, catalytic, adsorption, degradation or treatment conditions;
- computational settings, convergence, model validation and sensitivity;
- ML dataset provenance, independent splits, leakage checks and external validation;
- mass/charge balance, units, normalisation basis and appropriate controls;
- safety, environmental fate, disposal and permits where relevant.

Do not apply a checklist simply because a keyword appears; assess actual study design and applicability.

## 16. Default manuscript document formatting

When no target journal is specified, apply `docs/manuscript_formatting_standard.md` and generate the editable manuscript using the `smaf-manuscript-template` command. Its mandatory defaults are Times New Roman 12 pt black (14 pt bold title), A4 portrait, single column, 1-inch margins, double line spacing, defined paragraph before/after spacing and first-line/hanging indents, three semantic heading levels, continuous line numbering and automatic page numbering. Do not allow theme-blue headings or hyperlinks. Use named Word styles rather than ad-hoc direct formatting.

This working-draft typography is distinct from publication-ready figure artwork (Arial 7 pt) and standalone publication tables (Arial 7 pt). Tables embedded in the double-spaced review manuscript use Times New Roman 12 pt so they remain consistent with the manuscript text. The exact journal's official Word/LaTeX template overrides these defaults when a journal is selected.

Run `smaf-manuscript-qc` after each full-document generation or formatting revision. Any mechanical failure blocks a GENERAL_BASELINE formatting pass; visual inspection of pagination, wrapping, table splits and equation rendering remains mandatory.

## 17. File and submission package defaults

When no journal is specified, keep a clean, portable, editable working package:
- Main manuscript: editable DOCX or LaTeX source (use the project's existing author workflow; avoid unnecessary conversion).
- Figures: individual numbered source exports plus editable plotting scripts and source data; follow the SMAF figure standard.
- Tables: editable Word/LaTeX tables plus CSV/XLSX source for data-heavy tables.
- Supporting Information: separate modular source package and readable PDF preview.
- References: structured reference-manager library/export plus stable citation keys.
- Author metadata: metadata/manuscript_metadata.yaml.
- Journal profile: separate dated record; do not mix journal display choices into canonical author facts.
- Submission checklist: generate only after a journal is selected.

Use descriptive, stable working names such as Manuscript_MainText_v01.docx, Figure_01.pdf, Figure_01.tif, Table_01.xlsx and Supporting_Information_v01.pdf. These are SMAF working names only; rename to the exact journal upload convention when known. Do not invent a required file extension, size limit or upload slot.

For a review-ready working manuscript, use a readable, editable layout with consistent heading styles, page numbers and line numbers where useful. Avoid imitating a publisher's final typeset layout before the journal is selected.

## 18. Cross-document quality checks

Before a full draft is called internally complete, check:
- Title and abstract match the final research question, methods and results.
- Every objective in the Introduction is addressed or explicitly left unresolved.
- Methods describe the actual work behind all reported results.
- Every important claim maps to data, reproducible analysis or a verified source.
- Results values match figures, tables, SI and analysis records.
- Figure/table numbering follows first citation and all citations resolve.
- SI cross-references resolve and no central evidence has been hidden there.
- All citations resolve to verified references; no orphan or duplicate references remain.
- Units, symbols, abbreviations, sample IDs, conditions and significant figures are consistent.
- Conclusions do not exceed the evidence.
- Author metadata and declarations are author-confirmed.
- Applicable reporting guidelines and study-specific requirements are addressed.
- Unknowns and limitations are visible; no placeholder or fabricated information is silently left in the final draft.

A baseline audit reports PASS, FAIL, NEEDS_AUTHOR_INPUT, NOT_APPLICABLE or NOT_CHECKED. NOT_CHECKED is never a pass.

## 19. Official foundations and scope

This baseline draws on cross-disciplinary principles rather than treating one publisher's house style as universal. Reference foundations include:
- ICMJE Recommendations (updated January 2026; biomedical in scope but useful for general principles of IMRaD structure, methods, results, references, tables, figures, units and abbreviations): https://www.icmje.org/recommendations/
- AGU Publications, Text & Graphics Requirements (an example of a major geoscience publisher society's manuscript order and Supporting Information workflow): https://www.agu.org/publications/authors/journals/text-graphics-requirements
- EQUATOR Network reporting-guideline library: https://www.equator-network.org/
- CRediT contributor roles: https://credit.niso.org/

These references inform the baseline; they do not override field-specific or journal-specific instructions. Worker C must verify current official instructions whenever a journal is selected.
