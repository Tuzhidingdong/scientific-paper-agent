# Structured manuscript generation

SMAF separates scientific writing from Word production.

- Worker A returns a JSON content package conforming to `schemas/manuscript_content_package.schema.json`.
- The package identifies a document class, article type, template ID and ordered semantic components. It contains scholarly text only; source IDs, hashes, evidence links and QC data remain in project records.
- The DOCX template defines page layout and Word styles. Its machine-readable slot registry defines where each component is inserted.
- `smaf-manuscript-compose` fills the template slots and creates the DOCX. It does not ask the model to set fonts, sizes, spacing, colours, margins, numbering or other Word properties.
- The Composer rejects unknown slots, duplicate slots, invalid component payloads and non-canonical ordering. Omitted optional slots are omitted from the document.
- The generated DOCX is then checked by the existing content and formatting audits. These checks validate program output; they are not instructions for the model to perform layout.

## Template lifecycle

The first checked-in Word template is `templates/manuscript_templates/general_original_research_v1.docx` (also packaged at `src/smaf/manuscript/templates/general_original_research_v1.docx`). The runtime Bridge copies the packaged template into a manuscript project's `templates/manuscript_templates/` directory on first use. Regenerate an editable copy only when intentionally changing the template with:

```powershell
smaf-manuscript-structured-template templates/manuscript_templates/general_original_research_v1.docx
```

The bundled DOCX contains the Word styles, page geometry, line/page numbering and stable bookmark anchors. The companion registry is `templates/manuscript_templates/general_original_research_v1.json`. The template is the formatting authority; do not silently overwrite a project-local or user-edited copy. Use `--force` only when intentionally regenerating it.

## Content package

A package is a JSON file, for example `draft.manuscript.json`. It must conform to the schema. A minimal original-research example:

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

Compose the package:

```powershell
smaf-manuscript-compose draft.manuscript.json --template templates/manuscript_templates/general_original_research_v1.docx --output manuscript.docx --qc-json manuscript_content_qc.json
```

The Composer currently supports text components: title, author block, abstract, keywords, Introduction, Materials and Methods, Results, Discussion, Conclusions, declarations and references. Figures, tables, equations, supplementary objects and journal-specific templates are deliberately not part of this first Composer increment; they will receive typed insertion handlers rather than being flattened into prose.

## Design boundary

The template owns Word formatting. The schema owns component types and data shape. The Composer owns insertion and validation. Worker A owns scientific interpretation and prose. SMAF registries retain evidence and provenance outside the manuscript file. Machine checks cannot establish whether a scientific claim is true or adequately supported.
