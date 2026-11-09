# SMAF Manuscript Formatting Standard v1.1

**Operational Word manuscript format when no exact journal template has been selected (\`GENERAL_BASELINE\`).**

This standard governs manuscript text and the editable review draft. It is intentionally separate from \`docs/scientific_figure_standard.md\`: figures may use Arial 7 pt under the figure standard, while manuscript prose uses Times New Roman 12 pt. The journal's current instructions and mandatory official template override this baseline when a journal is selected.

## 1. Official basis and what it does (and does not) establish

The following official publisher/journal materials were checked on 7 November 2026:

| Publisher / society | Official material | Relevant instruction | How SMAF uses it |
|---|---|---|---|
| ACS | [ACS Biomaterials Science & Engineering Author Guidelines](https://researcher-resources.acs.org/publish/author_guidelines?coden=abseba) | Single-column, double-spaced manuscript text; a manuscript template may be used but is not required; section order is described. | Supports the single-column, double-spaced working draft and a conventional research-paper structure. ACS journal-specific rules still control when selected. |
| ACS | [ACS journal manuscript-template information](https://pubs.acs.org/page/jceda8/submission/authors.html) | Most ACS journals provide templates; use is optional for most, mandatory for some; the specific journal guide controls. The linked instructions specify US Letter for that template route. | Demonstrates why SMAF must check the exact ACS journal before using its template or page size. |
| Royal Society of Chemistry (RSC) | [RSC Article Templates](https://www.rsc.org/publishing/publish-with-us/publish-a-journal-article/article-templates) and its [Word-template user guide](https://www.rsc.org/getContentAsset/622d8878-90ae-4a0b-9416-b3b0b38f3289/f4c91d86-ac3e-4675-bdf3-f8325ded9710/using-the-template.pdf) | RSC supplies Word and LaTeX templates; use is optional for most journals, with a stated ChemComm Communication exception. Its guide maps manuscript elements to named Word styles (title, author, body, three heading styles, captions, tables and references), and warns not to alter template margins/spacing. | Supports named semantic styles and demonstrates that a publisher template's exact layout is a separate journal-preparation mode, not a universal draft format. |
| Springer Nature | [Springer Nature template and style-file guidance](https://support.nature.com/en/support/solutions/articles/6000081241-templates-and-style-files-for-journal-article-preparation) | Templates/macros are supplied when available and are found through the exact journal's Submission Guidelines. | Requires journal-level lookup; SMAF must not assume one Springer/Nature template covers the whole portfolio. |
| Springer journal example | [Official Instructions for Authors (Applied Computing and ...)](https://media.springer.com/full/springer-instructions-for-authors-assets/pdf/ACPS40596InstructionsForAuthorsAugust2021.pdf) | Example journal instructions prefer 12 pt Times New Roman, double-spacing and 1-inch margins. | Supports the selected general-baseline typography as an example, not as a universal Springer rule. |
| Wiley journal example | [OTO Open Author Guidelines](https://aao-hnsfjournals.onlinelibrary.wiley.com/hub/journal/2473974x/author-guidelines) | 12 pt Arial, Times New Roman or Century; double-spaced text including references, figure legends and tables; minimum 1-inch margins; page numbers and continuous line numbering. | Supports the common review-manuscript conventions while demonstrating that Wiley may permit several fonts. SMAF narrows the default to Times New Roman for consistency. |
| AGU | [AGU Text & Graphics Requirements](https://www.agu.org/publications/authors/journals/text-graphics-requirements) | AGU specifies numbered sections and permits up to four heading levels, along with AGU-specific manuscript order and figure/SI handling. | Used as evidence that section numbering, number of heading levels and end-matter placement are journal-specific overrides. SMAF uses three semantic heading levels by default. |
| Elsevier | [Elsevier submission support: manuscript templates](https://www.elsevier.support/publishing/answer/is-there-a-template-available-for-my-manuscript-file) | Whether a specific template is required is determined by the exact journal's Guide for Authors. | Worker C must inspect the exact journal's current guide; no Elsevier-wide layout is assumed. |

These examples establish a **conservative and portable working convention**, not a format claimed to be accepted unchanged by every journal. In particular, RSC templates are publisher-designed layouts, and ACS, Springer Nature, Wiley and Elsevier instructions differ by journal and article type.

## 2. GENERAL_BASELINE: mandatory defaults

Unless an exact journal instruction or an author-approved, justified accessibility requirement overrides it, the generated working manuscript must follow every value below.

### 2.1 Page and document layout

| Property | Required default |
|---|---|
| File | Editable \`.docx\`; do not use a PDF as the only manuscript source. |
| Paper | A4 portrait (210 × 297 mm). A named journal/template may replace this (for example, an ACS template may specify US Letter). |
| Columns | One column throughout. No newspaper/multicolumn layout in a review draft. |
| Margins | 2.54 cm (1.00 in) on all four sides. |
| Header/footer | Plain; no coloured bars, logos, decorative lines or theme graphics. |
| Page numbers | Automatic Word PAGE field, centred in the footer; continuous through the document. |
| Line numbers | Continuous Arabic line numbering in every section. If the journal instructs otherwise, follow the journal profile. |
| Page breaks | Use page/section-break controls, not repeated blank paragraphs. |
| Background | White. Page colour must not be set. |
| Language | Set document proofing language to the author-approved manuscript language when known; do not silently mix English variants. |

### 2.2 Global type and colour

- **Font family: Times New Roman throughout the manuscript text.** Set all font slots (\`ascii\`, \`hAnsi\`, \`eastAsia\`, \`cs\`) explicitly to Times New Roman; do not rely on theme fonts or fallback fonts.
- **Body size: 12 pt.** Default manuscript title: 14 pt bold. All section headings, abstract, keywords, body paragraphs, table text, figure captions, table captions, references and declarations: 12 pt unless a named style below says otherwise. Running page numbers may be 10 pt.
- **Text colour: RGB \`#000000\` throughout.** This includes title, authors, affiliations, headings of every level, body, captions, references, header/footer and hyperlinks. No blue/teal theme headings, coloured hyperlinks, coloured emphasis or decorative text.
- Hyperlinks may remain clickable but must display in black (underline may be retained). A hyperlink's theme colour must never make manuscript text blue.
- No decorative typography: no Word theme heading colours, text effects, shadows, gradients, WordArt, text boxes or coloured title bands.
- Bold and italic are semantic emphasis only. Do not use colour to encode heading hierarchy.

### 2.3 Paragraph and line spacing

| Paragraph class | Line spacing | Space before | Space after | Indentation |
|---|---:|---:|---:|---|
| Body text (\`Normal\`) | Double (2.0) | 0 pt | 0 pt | First line 0.50 in (1.27 cm); left/right 0 |
| Abstract text | Double (2.0) | 0 pt | 0 pt | No first-line indent |
| Keywords | Double (2.0) | 0 pt | 0 pt | No first-line indent |
| Heading 1 | Double (2.0) | 18 pt | 6 pt | No indent |
| Heading 2 | Double (2.0) | 12 pt | 6 pt | No indent |
| Heading 3 | Double (2.0) | 6 pt | 3 pt | No indent |
| Figure/table caption | Single (1.0) | 6 pt | 6 pt | No indent |
| Native list paragraph | Double (2.0) | 0 pt | 0 pt | Indentation comes from Word numbering definitions; no manual tabs/spaces |
| Reference entry | Single (1.0) | 0 pt | 0 pt | Hanging indent 0.50 in; no first-line indent |
| Author/affiliation lines | Double (2.0) | 0 pt | 0 pt | Centred; no first-line indent |
| Declaration text | Double (2.0) | 0 pt | 0 pt | First line 0.50 in |

Additional rules:
- Do not add empty paragraphs to create visual gaps. Paragraph spacing must be controlled through the named paragraph style.
- Do not use multiple spaces, tabs or manual line breaks to align paragraphs. Use paragraph indents, tabs defined by style, tables only for genuinely tabular data, and page/section breaks.
- Do not insert manual blank lines between body paragraphs. The 0 pt paragraph-after value plus double line spacing is the default.
- Double spacing applies to body prose, title/front matter, abstract, keywords, headings, declarations and editable table contents.
- **Figure captions, table captions and reference entries are single-spaced (1.0)**. Their before/after spacing remains controlled by the values in the table above.
- Do not use 1.15 or 1.5 spacing. Do not add paragraph-after spacing to body text to imitate double spacing; line spacing and paragraph spacing are separate settings.

### 2.4 Title, author and front matter styles

| Element | Required style |
|---|---|
| Manuscript title | Times New Roman, 14 pt, bold, black, centred; 0 pt before, 12 pt after; double-spaced. Preserve author-approved title text exactly. |
| Authors | Times New Roman, 12 pt, black, centred; double-spaced; use only author-confirmed names and order. |
| Affiliations | Times New Roman, 12 pt, black, centred; double-spaced; retain stable affiliation-to-author mapping. |
| Abstract label | Heading 1 visual family, 12 pt bold black, left-aligned. Do not number by default. |
| Abstract paragraph | Times New Roman, 12 pt, black, double-spaced, no first-line indent. |
| Keywords line | Times New Roman, 12 pt, black, double-spaced, left-aligned; \`Keywords:\` may be bold, terms remain regular. |

Do not invent ORCID, email addresses, academic degrees, contribution roles, corresponding-author markers or affiliation wording. Author metadata rules remain governed by \`docs/author_and_front_matter_standard.md\`.

### 2.5 Heading hierarchy and numbering

Use Word's semantic paragraph styles, not manual visual formatting:

| Level | Word style | Appearance | Spacing | Use |
|---|---|---|---|---|
| Level 1 | \`Heading 1\` | Times New Roman 12 pt, bold, black, left-aligned | 18 pt before / 6 pt after | Main sections (Introduction, Methods, Results, Discussion, Conclusions, References, etc.) |
| Level 2 | \`Heading 2\` | Times New Roman 12 pt, bold, black, left-aligned | 12 pt before / 6 pt after | Major subsections |
| Level 3 | \`Heading 3\` | Times New Roman 12 pt, bold italic, black, left-aligned | 6 pt before / 3 pt after | Sub-subsections |

- Maximum: **three displayed heading levels** in the general working draft. Avoid deeper nesting; reorganise the argument instead.
- Default numbering: **no manually typed section numbers**. Use semantic Word heading styles. When the selected journal requires numbered headings (AGU is one example), apply automatic multilevel numbering in the journal profile; never type numbers into heading text by hand.
- Do not skip a level (for example, Heading 1 directly to Heading 3).
- Do not use bold/blue body paragraphs as fake headings. Do not use Heading 1–3 for ordinary paragraphs.
- Use sentence case for headings. Keep heading text concise; do not end with a period. Do not put figure/table callouts or citations in headings.
- Keep each heading with the following paragraph (\`keep with next\`) to avoid an orphaned heading at the bottom of a page.

### 2.6 Body paragraphs, lists, equations and references

- Body paragraphs use \`Normal\`; Times New Roman 12 pt, black, double-spaced, 0/0 pt paragraph spacing, first-line indent 0.50 in, left-aligned. Do not use full justification unless the journal requires it.
- Lists use Word's built-in list definitions and the named `List Paragraph` style; Times New Roman 12 pt, black, double-spaced, 0/0 pt paragraph spacing. List indentation comes from native numbering definitions, not hand-inserted tabs/spaces. Do not type bullet symbols or manual numbering into text.
- Equations must be editable Word equations or retained LaTeX source, not screenshots. Equation paragraph is centred with no first-line indent; equation numbering, if used, is automatically aligned and sequential.
- References use Times New Roman 12 pt, black, **single-spaced**, hanging indent 0.50 in, 0/0 pt paragraph spacing. Citation system and punctuation remain provisional until the journal is selected; preserve stable citation keys in the reference records.
- Table contents in the manuscript draft remain editable and use the `SMAF Table Text` style: Times New Roman 12 pt, black, double-spaced, with no first-line indent. This is distinct from publication-ready standalone tables or plotted figure labels, which follow their separate production standard.

### 2.7 Figures and tables inside the manuscript

- Figure and table captions use Times New Roman 12 pt, black, **single-spaced**; no coloured labels or styles.
- Figure and table numbers/labels may be bold, but remain black. Keep captions as editable manuscript paragraphs, not embedded as text inside the image.
- Manuscript-embedded tables must remain editable Word tables. Their source CSV/XLSX and provenance remain in the project package.
- Each manuscript table must have an immediately preceding editable `SMAF Table Caption` beginning `Table N.`; the caption is kept with the table. Use fixed table layout with explicit positive grid/column widths whose total (including indentation) does not exceed the printable page width.
- Mark the first row as a repeating header and prevent individual rows from splitting across pages. Set explicit top/bottom/inside cell margins to 40–240 twips (approximately 0.03–0.17 in). `configure_editable_table` in `smaf.manuscript.table_quality` applies these structural defaults; `smaf-manuscript-qc` rejects missing or inconsistent settings.
- Structural table QC does not replace rendered-page inspection when layout risk justifies it. Schedule PDF/page-image review for requested final-layout checks, substantial table/figure/layout changes or unresolved pagination risks; do not render every routine wording revision. See [Optional Rendered-Page Review](rendered_page_review.md) for the trigger policy and evidence contract.
- Figure artwork continues to follow \`docs/scientific_figure_standard.md\`: Arial 7 pt black labels (8 pt panel labels), not Times New Roman. Do not apply the manuscript prose font requirement to artwork.
- Do not insert figures through coloured Word picture frames or theme effects. Keep the figure itself unchanged; layout and wrapping may follow the selected journal template.

## 3. Official-template mode when a journal is selected

When a journal is named, Worker C must retrieve the current official Guide for Authors and the current journal/article-type template (Word/LaTeX) from the journal or publisher website. Record:

- exact journal name, publisher, article type, peer-review/anonymisation model;
- official source URL(s), retrieval date, version/date of the template, and local template file hash;
- mandatory vs optional template status;
- page size, margins, font family/size, line spacing, paragraph spacing, heading levels/numbering, line/page numbering;
- title page/blinding, abstract/keyword rules, section order, reference style, table/figure/caption/SI rules;
- every departure from \`GENERAL_BASELINE\`, plus unresolved instructions requiring author/editor confirmation.

Use the official template rather than approximating its formatting when use is mandatory or when it materially controls the submission. Preserve the canonical manuscript content and author-confirmed facts while changing only display/layout. Do not silently import a template's sample text, sample authors, affiliations, acknowledgements or declarations.

Do not assume publisher-wide uniformity. RSC's general templates, for example, are optional for most article types and have an explicit ChemComm Communication exception. Springer Nature directs authors to the exact journal's Submission Guidelines to find templates. Elsevier likewise says template requirements are determined by the journal's Guide for Authors.

## 4. Executable implementation and acceptance gate

The normative profile is implemented by:

- \`smaf-manuscript-template\`: generate a clean editable Word template using these exact defaults;
- \`smaf-manuscript-qc\`: mechanically inspect a DOCX for page geometry, line/page numbering, paragraph styles, Times New Roman, font sizes, black text, line spacing, paragraph spacing and heading depth.

Install the optional dependency with \`python -m pip install -e ".[manuscript]"\`.

Generate a template:

\`\`\`powershell
smaf-manuscript-template Manuscript_General_Baseline.docx
\`\`\`

Audit a manuscript:

\`\`\`powershell
smaf-manuscript-qc Manuscript_MainText_v01.docx --json manuscript_formatting_qc.json
\`\`\`

A QC failure is a hard failure for \`GENERAL_BASELINE\` formatting approval. Do not call a manuscript format-compliant merely because it was drafted from this document or because a template file exists. Repair the DOCX, rerun QC, and report the exact failing paragraph/style. Never overwrite a user file without explicit \`--force\`.

PDF conversion and page-image inspection are an optional, risk-scheduled L2/L3 capability; they are not implicit requirements of this L1 DOCX structural gate. Mechanical QC does not establish visual quality, scientific correctness, reference correctness or complete journal compliance. A human must still inspect page breaks, awkward line wraps, blank pages, caption placement, equation rendering, table splits and overall readability in Word/LibreOffice. A target journal's official template is audited against its own dated journal profile rather than incorrectly forced through GENERAL_BASELINE values.

## 5. Revision/change control

If the manuscript is generated or edited by an AI agent:
1. load this standard and the current journal profile before creating or modifying a DOCX;
2. create/update through named styles, not ad-hoc run formatting;
3. run \`smaf-manuscript-qc\` after every full-document generation and after any style-changing revision;
4. fail the task when any baseline check fails; do not silently relax rules to make the file pass;
5. preserve the prior manuscript version and record the changed file hash;
6. state separately the machine QC result and the remaining visual-review items.

## 6. Deterministic DOCX typography enforcement

Typography is not an LLM preference. It is a fixed document-generation rule implemented in Python and WordprocessingML.

The template generator and DOCX normaliser explicitly write:
- Times New Roman into ascii, hAnsi, eastAsia and complex-script font slots;
- pure black RGB (000000), with theme colour attributes removed;
- the profile size into every text run (14 pt Title, 10 pt Header/Footer, 12 pt other manuscript text);
- no theme font references, theme-colour references or text highlighting/shading;
- no theme paragraph borders or paragraph shading.

The XML-level pass covers all Word story parts and nested runs, including hyperlinks. This matters because python-docx Paragraph.runs does not expose all runs nested inside w:hyperlink elements. Setting the Hyperlink style alone is therefore not an adequate acceptance check.

Commands:

~~~powershell
# Write a normalised copy; the source DOCX is never overwritten.
smaf-manuscript-normalize Draft.docx --output Draft_Normalized.docx

# Check the manuscript-content boundary and document class.
smaf-manuscript-content-qc Draft_Normalized.docx --document-class manuscript_fragment

# Check the GENERAL_BASELINE layout and typography.
smaf-manuscript-qc Draft_Normalized.docx --json Draft_formatting_qc.json
~~~

The runtime bridge independently rejects Worker A DOCX manuscript outputs when any text run is not explicitly Times New Roman, pure black and correctly sized. It also rejects known internal QC/provenance/production text. Do not rely on a style name or a successful save operation as evidence that the final document is compliant.

The content checker is deliberately conservative: it blocks known internal report material and can enforce the exact body shape of a figure_and_caption fragment. It cannot decide whether arbitrary prose is scientifically appropriate; article-type/scope checks and author review remain necessary.
