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

## Persistent paragraph provenance

For every argument-bearing paragraph that must be auditable, add a `passage_bindings` entry to the content package. The binding maps a stable `TXT-...` ID to a component slot and zero-based paragraph index, and declares the supporting `claim_ids`, cited `figure_ids`, and optional Reference IDs in `citation_ids`. A paragraph must link to at least one Claim or Figure/Table; neutral prose may remain unbound. Each `citation_ids` value must resolve to a Reference item in the package's top-level `references` array.

Example:

```json
"passage_bindings": [
  {
    "passage_id": "TXT-results_01",
    "slot": "results",
    "paragraph_index": 0,
    "claim_ids": ["CLM-result_01"],
    "figure_ids": ["FIG-figure_02"],
    "citation_ids": ["REF-literature_01"]
  }
]
```

The Composer inserts a stable Word bookmark into each bound paragraph. In the normal Worker A Bridge workflow, the provenance sidecar's `paragraph_bindings` must match the content package's `passage_bindings` by slot, paragraph index and Claim IDs. The Bridge composes the DOCX, runs content/format/template QC, then automatically creates immutable `TXT-...` records and Change Request-owned `described_by` graph edges from the declared Claims and Figure/Tables before accepting the writing handoff. Do not run a second registration command for the same Bridge handoff.

For a standalone DOCX composed outside the Bridge, register all bound paragraphs and any declared References after QC:

```powershell
smaf-manuscript-record --project-root <project> --change-request-id <CR-ID> register-passages --content-package <project-relative-package.json> --docx <project-relative-final.docx>
```

Each Passage record binds the exact paragraph text and SHA-256, package file and SHA-256, final DOCX file and SHA-256, stable bookmark, slot and paragraph coordinates. The same command also creates one immutable Reference record and bibliography bookmark per top-level reference item and adds the corresponding `cited_by` edges. The final reconciliation gate rechecks all files/locations and requires the record IDs to match every and only incoming graph links. Any later package or DOCX edit invalidates the record; compose and QC the revised document, then register new passage IDs rather than overwriting old records.

### Persistent bibliographic References

For every reference ID used in `passage_bindings`, Worker A declares exactly one top-level `references` record. The record's `in_text_forms` must match the actual citation string in every bound paragraph. Its `bibliography_text` must exactly match one paragraph in the `references` component, and `bibliography_paragraph_index` identifies that paragraph (zero-based). Each reference component paragraph must map to exactly one record.

Example top-level reference entry:

```json
{
  "references": [
    {
      "reference_id": "REF-literature_01",
      "citation_key": "Smith2020",
      "in_text_forms": ["(Smith et al., 2020)"],
      "source_type": "journal_article",
      "bibliography_text": "Smith J, Doe A. Example paper. Journal of Tests. 2020;1:1-5.",
      "bibliography_paragraph_index": 0,
      "verification_status": "unverified"
    }
  ]
}
```

The Composer bookmarks the bibliography paragraph; Bridge registers the immutable Reference record and `cited_by` graph edge automatically. The reconciliation Gate detects missing references, uncited bibliography entries, paragraph misbinding, changed DOCX/package bytes and disagreement between declared citation IDs and graph edges. `verification_status` is author-supplied metadata, not a machine-verification result. Run `smaf-reference-verify` for the optional cached Crossref metadata comparison; its report does not change Reference records, establish registration at other DOI agencies or prove that the cited source supports the associated claim. See `docs/reference_verification.md`.