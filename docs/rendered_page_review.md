# Optional Rendered-Page Review

## Purpose

Rendered-page review is an opt-in quality capability, not a universal prerequisite for every manuscript edit.

SMAF keeps three separate assurance levels:

| Level | What it checks | Scheduling |
|---|---|---|
| L1 — structural DOCX QC | Content scope, typography, paragraph styles, tables, figure/caption links, template conformance and source hashes | Run by the existing manuscript composition gate |
| L2 — rendered-page preflight | Converts the selected DOCX to PDF, rasterizes every PDF page and binds the exact source/PDF/page-image bytes into one report | Trigger only when requested or justified by layout risk |
| L3 — author visual review | Human inspection of page images for clipping, pagination, awkward wrapping, figure/table placement, equations, blank pages and overall readability | Required only when the rendered-page preflight was triggered; recorded through the existing author-review gate |

A successful L1 check is not a claim that the rendered pages are visually correct. Conversely, a small text-only revision does not need to render an entire manuscript just to complete its workflow.

## Scheduling policy

The workflow contains one conditional stage:

- Stage: optional_rendered_page_preflight
- Registered condition: rendered_page_review_is_requested_or_required_by_layout_risk
- Gate: rendered_pages_are_generated_and_bound_to_exact_docx

Antigravity evaluates the condition against the current Change Request, the actual files being changed and the intended deliverable. It must not infer that rendering is required merely because a DOCX exists.

### Trigger L2/L3 when one or more apply

1. The author explicitly requests PDF output, page images, rendered-page inspection or visual layout confirmation.
2. The task changes page geometry, margins, page/section breaks, template styles, heading hierarchy or major section order.
3. The task inserts, replaces, resizes or substantially rearranges figures or tables; this includes wide/multipage tables, large figures or caption/pagination changes.
4. A prior review identified clipping, overflow, split captions, repeated-header problems, unexpected blank pages, broken equations or other unresolved layout risks.
5. The deliverable is specifically intended as a final submission-ready/camera-ready package and the author requests rendered-layout confirmation.

The trigger is recorded with one or more controlled codes:

| CLI trigger code | Use |
|---|---|
| `author_request` | The author explicitly requests page rendering/inspection |
| `page_geometry_or_template_change` | Margins, page size, section breaks, template styles or major layout changed |
| `figure_table_or_caption_change` | Figure/table insertion, resizing, rearrangement or caption-flow change |
| `known_layout_defect` | A prior review found clipping, overflow, split captions, blank pages or similar defects |
| `final_layout_confirmation` | The author requests final submission/camera-ready layout confirmation |
| `other_documented_layout_risk` | Another concrete layout risk is described in the scheduling basis |

### Normally skip L2 for

- Small wording, grammar or terminology edits within existing paragraphs.
- A limited paragraph revision that does not change page geometry or alter figure/table placement.
- Metadata corrections that do not alter front-matter layout.
- Intermediate scientific-content drafts where the author is reviewing content/evidence rather than page presentation.

These are defaults, not rigid rules. A user request overrides the default; a concrete layout risk overrides the small-edit default.

### Recording a skip

When the condition is false, Antigravity writes structured condition evidence and skips the optional stage. It must give a task-specific basis rather than a generic claim that rendering is unnecessary.

Example:

~~~json
{
  "condition_id": "rendered_page_review_is_requested_or_required_by_layout_risk",
  "condition_result": false,
  "evaluated_by": "antigravity",
  "basis": "This Change Request changes wording in two existing Results paragraphs only; it does not alter page geometry, figures, tables, captions or section order."
}
~~~

~~~powershell
smaf-workflow skip-stage --project-root "E:\\Research\\Paper1" --request-id CR-... --stage-id optional_rendered_page_preflight --condition-false --reason "The scoped change has no rendered-layout impact." --evidence-file decisions\\skip_rendered_page_preflight.json
~~~

A skipped stage means rendered-page review was not performed. It must never be reported as a render or visual pass.

## Running the optional renderer

The renderer is invoked only when the optional stage is current:

~~~powershell
smaf-manuscript-render-review --project-root "E:/Research/Paper1" --request-id CR-... --document manuscript/MainText.docx --output-dir manuscript/rendered_page_review --trigger author_request --trigger-basis "The author explicitly requested a PDF and page-image layout check."
~~~

Repeat --document to review more than one DOCX in the same stage. Repeat --trigger for multiple applicable reasons. The trigger basis is required and limited to 2,000 characters. Use forward-slash project-relative paths in machine-generated manifests. Optional --dpi accepts 72–300 (default 120); --timeout-seconds accepts 30–600 (default 180).

The command requires LibreOffice (soffice or libreoffice) and Poppler (pdfinfo and pdftoppm) to be available on PATH. These external tools are not added to the mandatory SMAF installation dependencies. They are needed only when the feature is requested. A missing executable or failed conversion is an explicit error; it cannot produce a passing gate.

Each reviewed DOCX produces an immutable bundle:

- PDF converted from the exact DOCX bytes.
- One PNG image for every PDF page.
- render_review.json, which records the source DOCX hash, PDF hash/page count, every page-image hash, renderer versions, DPI and review state.

The report status is RENDERED_VISUAL_REVIEW_PENDING. The machine gate re-opens and re-hashes the DOCX, PDF and page images, confirms that the source matches the preceding composition/QC gate, and validates that page numbers are complete and ordered. It does not decide whether a page looks good.

## Author review binding

When the optional render stage completes, the subsequent author-review gate requires a structured `rendered_page_review` object inside the author gate-evidence JSON. It must reference every rendered-page report with the exact SHA-256, attest that review was performed, and record a disposition plus any page-specific findings.

Example for a clean bundle:

~~~json
{
  "rendered_page_review": {
    "reviewed": true,
    "report_refs": [
      {
        "relative_path": "manuscript/rendered_page_review/MainText/render_review.json",
        "sha256": "<64-character SHA-256>"
      }
    ],
    "disposition": "acceptable",
    "findings": [],
    "reviewer_note": "All pages were inspected; no layout defects were found."
  }
}
~~~

Each finding identifies its report, page number, category, severity, disposition (`accepted` or `needs_revision`) and observation. Minor/informational findings may be accepted with the overall disposition `acceptable_with_limitations`. Blocker/major findings cannot be accepted. Any finding marked `needs_revision` prevents approval; revise the DOCX through a new bounded revision cycle, rerun structural QC and render the new exact DOCX before approving.

The author gate re-hashes the report, PDF and every page image against the preflight evidence at the time of author review; changing any bundle byte after preflight blocks the review. The runtime validates the structured record and its hash bindings. It does not authenticate the person who typed the decision or independently judge visual quality.

When the optional stage is skipped, the existing author-review gate continues to cover the changed scientific content; it does not demand a PDF or page images.

## Status vocabulary

| State | Meaning |
|---|---|
| NOT_SCHEDULED | The optional condition was evaluated false and the stage was skipped with evidence |
| RENDERED_VISUAL_REVIEW_PENDING | PDF and page images were generated and hash-verified; human inspection is pending |
| VISUAL_REVIEW_RECORDED | The author-review event references the render report and explicitly records page inspection |
| RENDER_BLOCKED / command error | A requested render could not be completed; no render pass is recorded |

SMAF does not collapse missing tooling, a failed render, a skipped review and a completed visual inspection into one status.

## Boundaries

- L1 DOCX composition and structural QC remain separate from rendering.
- L2 is deterministic output capture plus byte-integrity validation, not a visual-quality verdict.
- L3 remains a human judgement. Page images are evidence for that judgement, not a replacement for it.
- The optional stage does not change the Change Request scope, create a second scheduler or start a model Worker.
- It does not modify the source DOCX. It writes a separate review bundle under the project root.
