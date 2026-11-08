# Manuscript content contract

This contract defines the academic components requested by the author. It does not prescribe Word formatting.

## Executable sources of truth

| Concern | Authoritative file or component |
|---|---|
| Requested scope | `schemas/manuscript_output_contract.schema.json`, persisted in the Change Request |
| Worker A content payload | `schemas/manuscript_content_package.schema.json` |
| Word layout and visual styles | Project DOCX template |
| Semantic insertion points and component types | Paired template JSON slot registry |
| DOCX assembly | `src/smaf/manuscript/composer.py` |
| Handoff integration and validation | Runtime Bridge |

The DOCX owns formatting. The registry maps semantic slots to bookmarks and named styles defined in the DOCX; it must not duplicate font, size, colour, spacing or page-layout values. The Composer inserts structured content using template prototypes and does not ask the model to create or format Word files.

## Supported initial template

- Template ID: `general_original_research_v1`
- Article type: original research
- Content classes: full manuscript, manuscript fragment and academic section
- Components: title, author block, abstract, keywords, Introduction, Materials and Methods, Results, Discussion, Conclusions, declarations, references, appendix, Supporting Information and a named additional academic component.

This is an initial text-only template. Figures, tables and equations will use typed insertion handlers in a later increment. Figure-only and table-only deliverables remain on their existing workflow until those handlers are implemented.

## Output and validation

Worker A returns one `*.manuscript.json` package labelled `manuscript_content`. Its document class, article type and component slots must match the Change Request. The Bridge composes the DOCX from the project's registered template pair and validates the generated document.

Artifact IDs, hashes, evidence links, provenance, execution details and QC reports remain in project records. They are not manuscript components unless the author explicitly requests a scholarly statement that belongs in the paper.

The Composer guarantees structural insertion and style inheritance, not scientific correctness. Claim support and scientific interpretation remain subject to the evidence workflow and author review.

## Template lifecycle

The initial template pair is:

- `templates/manuscript_templates/general_original_research_v1.docx`
- `templates/manuscript_templates/general_original_research_v1.json`

The Bridge copies the pair into a project only when no project template exists. It never overwrites an existing project template. When the author modifies a template, the DOCX and registry must be versioned together and the new template version recorded in the project.
