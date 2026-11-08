# Structured manuscript generation

SMAF separates scholarly content from Word document production.

- Worker A returns one JSON package conforming to `schemas/manuscript_content_package.schema.json`.
- The package contains semantic components and academic text, not Word formatting instructions.
- The paired DOCX template is the source of paragraph, character, section and page-layout formatting.
- The adjacent JSON slot registry maps semantic components to bookmarks and named styles already defined inside that DOCX.
- The Composer reads the registry, locates the template prototypes and inserts content using the prototype paragraphs' styles. It does not apply a second global formatting pass after insertion.
- The Bridge creates the DOCX and validates the package against the Change Request. The final DOCX is a deterministic program output, not a Worker A deliverable.

## Template files

The initial template pair is:

- `templates/manuscript_templates/general_original_research_v1.docx`
- `templates/manuscript_templates/general_original_research_v1.json`

The DOCX owns visual formatting. The JSON owns slot names, component types, order and the mapping from slots to styles in the DOCX. It must not duplicate font sizes, colours, spacing or page dimensions.

A project receives a copy of the bundled template pair when the first structured manuscript is composed. The project copy is not overwritten on later runs. Users may edit the DOCX styles/layout and update the registry's semantic slot mapping. Increment the template version when changing the pair. The generator `smaf-manuscript-structured-template` can create a fresh default pair for experimentation; it is not used to overwrite a project template.

## Content package

A package is a JSON file such as `draft.manuscript.json`. Example:

```json
{
  "schema_version": "1.0",
  "document": {
    "document_class": "manuscript_fragment",
    "article_type": "original_research",
    "template_id": "general_original_research_v1",
    "components": [
      {"slot": "title", "text": "A verified manuscript title"},
      {"slot": "abstract", "paragraphs": ["The abstract text."]},
      {"slot": "introduction", "paragraphs": ["The first paragraph.", "The second paragraph."]},
      {"slot": "results", "paragraphs": ["The result paragraph."]}
    ]
  }
}
```

The Bridge runs the Composer after Worker A returns the package:

```powershell
smaf-manuscript-compose draft.manuscript.json --template templates/manuscript_templates/general_original_research_v1.docx --output manuscript.docx --qc-json manuscript_content_qc.json
```

## Scope of this increment

The Composer currently supports text components, author/affiliation strings, keywords and reference strings. Figure/table/equation insertion and exact-journal template profiles are not included here; they will be handled as typed content objects in the later figure/table workflow.

The template and Composer control document structure and formatting. They do not establish scientific validity or whether a claim is adequately supported. Evidence and provenance remain in SMAF project records, outside academic prose.
