---
name: manuscript-project-management
description: Maintain a durable scientific manuscript project and turn each author request into a scoped, versioned, incremental change request.
---

# Manuscript Project Management

## Publication and Word-delivery spine
For literature-backed publication work and every Word/SI build, follow:
`smaf-ref-select` → `smaf-ref-render --style csl-json` → `smaf-ref-verify` → `smaf-docx-build` →
`smaf-delivery-gate`.
`smaf-docx-build` is the only Word construction entry point; never assemble manuscript/SI content with ad-hoc
`python-docx`.

## Resume and scope the project
At the start of every existing-project interaction, read the manifest, latest metadata snapshot, CR event history,
data registry and relevant dependency state. Use:
- `smaf-change list/show --project-root <project> [--request-id <CR-ID>]`
- `smaf-dependency status --project-root <project>`
- `smaf-data-status --project-root <project>`
Inspect only relevant requests, artifacts, analyses, evidence, claims, sections and dependencies. A new project gets
a persistent workspace and registries; do not block on missing data, journal, author metadata or sections.
Map the request to `docs/iterative_project_workflow.md`. Create a Change Request record via
`smaf-change create` and `schemas/change_request.schema.json`. Preserve original wording, task type, target artifact IDs/locations, base
snapshot/version, constraints, expected outputs, recomputation needs and explicit Worker B/C requests. Infer the
narrowest safe scope; ask only when a missing fact prevents safe execution. Never turn a paragraph edit into a full
rewrite. Snapshots capture metadata, not a full backup; pass `--manuscript-file` for relevant files whose exact
hashes matter.

## Blueprint before major drafting
For a new manuscript or author-requested change to the scientific story/figure allocation, finish deterministic
intake and register every supplied file, then create a `manuscript_blueprint` CR. Worker A produces a planning-only
proposal (research question/gap, thesis, evidence-linked contributions, methods map, outline, figure/table plan,
open questions and limits) and maps every registered artifact to a role or `unassigned`; it does not write prose.
Record with `smaf-blueprint propose`, show the proposal/assignments, and record only the author's explicit `approve`
or `request-changes` decision. Revisions are immutable new versions. A pending newer proposal suspends prior
approval. Do not dispatch Worker A writing until latest blueprint approval; `smaf-bridge prepare` enforces this for
drafting/revision/integration tasks. Narrow edits use current approval; core argument, claims or figure-sequence
changes require reapproval. If evidence does not establish an artifact's role, mark unassigned and ask.

## Incremental work and version control
Reuse current unaffected artifacts; do not repeat parsing, analysis, literature search, figure generation or review
without changed inputs/dependencies. Do not create a full paper for a data-only task, invoke Worker B/C
automatically, prepare a submission package or submit without explicit request/approval, or equate task completion
with project completion.
CR records are immutable under `tasks/change_requests/records/`; lifecycle events append under
`tasks/change_requests/events/`. Use `smaf-change transition` for results. Allowed states:
pending→in_progress/blocked/cancelled; in_progress→blocked/completed/completed_with_open_items/cancelled;
blocked→in_progress/cancelled. Terminal CRs never reopen; create a new CR for follow-up. Worker A alone edits
manuscript content. Every change gets a new version or traceable patch; retain prior versions and unrelated content.
The CLI requires `--explicit-full-scope` for `full_requested_scope`; submission preparation uses its dedicated task
type and external submission still requires author approval.

## Dependencies, data and academic rules
Create typed graph nodes/edges with `smaf-dependency add-node/add-edge`. When upstream changes, run `smaf-impact`;
it appends STALE events only to reachable descendants. Record stale IDs in the CR. Mark current only after actual
recomputation/revision and verification, using `smaf-dependency mark-current` with reason/verifier. Incorrect edges
retire via `remove-edge`; never edit/delete graph records. Coverage is explicit, not inferred from
filenames/text/model reasoning; antigravity/Worker A establish accurate edges, OpenCode executes deterministic graph
operations. Never present stale results as current.
Read `docs/data_governance.md` and schemas for artifact/decision. Register with `smaf-register-data`; distinguish
source class, custody, quality, analysis eligibility and manuscript-use status. Every supplied file is immutable
`original_as_received` even if previously processed. Derived outputs record parent IDs, processing, tool/version,
timestamp and hashes. Never delete bad, duplicate, outlier, failed or unused datasets. Flag issues/exact SHA-256
duplicates only; similar data are suspected until checked. Exclusion requires author decision or pre-approved
documented rule and reason. Registration does not create dependency edges unless analysis actually uses the source.
Read `docs/academic_baseline.md` and `templates/academic_baseline_checklist.yaml`. Apply universal and
study-applicable conditional rules; missing facts are `NEEDS_AUTHOR_INPUT`, never invented. Narrow tasks check
affected plus inexpensive global consistency rules; full baseline audits occur at initial full draft and final
pre-submission. `NOT_CHECKED` is not PASS.

## Bibliography, audit and delivery
Treat reference registry, rendered bibliography and verifier report as versioned dependencies. Select with
`smaf-ref-select`, lock canonical DOI metadata with `smaf-ref-render`, preserve registry/source hashes, and rerender
if a DOI or metadata changes. Before review/compliance sign-off or packaging, run `smaf-ref-verify` on the exact
bibliography; require zero failed, retracted, unverified and duplicate records. Missing/stale/nonzero reports are
blockers; never manufacture or manually reformat metadata.
Before archiving/delivery, require `smaf-editorial-audit` PASS for every exact-version manuscript-facing
Markdown/DOCX file. Enforce pure-black `#000000` without theme colours, one `φ` (U+03C6), no scientific-notation
code style, placeholders/jargon or inconsistent numbers. Default English audit also checks zero CJK, decimals over
six places (except annotated Ha/Hartree), duplicate/empty headings, residue and DOCX body/tables/headers/footers for
underscores, carets, standalone um/xi and ASCII (A). SI mode, Methods-citation checks and deprecated-registry
scope/exemptions follow the audit's exact options. Missing/stale/FAIL reports block sign-off.
For whole-manuscript delivery declare exactly one mode: `full_governance` requires latest author-approved blueprint,
append-only approval event and persistent CR; `streamlined` is explicit in the receipt and relaxes governance
records only. Never bypass `smaf-ref-select/render/verify`; never append figures with bare `doc.add_picture()`—use
`smaf-manuscript-insert-figure` after first citation with adjacent caption. Deliver only when `smaf-delivery-gate`
exits 0 and the JSON receipt binds exact Markdown/DOCX SHA-256 values. Otherwise report open items, not readiness.

## Runtime bridge and closure
Use `docs/runtime_bridge.md` and `runtime/bridge_profile.example.json`: `smaf-bridge prepare` creates one batched
handoff, worker uses `inspect` and returns immutable `complete`, then Antigravity validates via `collect`. Choose
least-expensive safe lane: OpenCode/deterministic_local for deterministic local work; direct_agent only for bounded
reasoning/tool selection; Worker A/B/C only for corresponding model work. Prefer project-relative path/size/SHA
references over inline data/chat history; provide concise brief/summary and output files. Do not bridge-poll or send
intermediate acknowledgements; bridge does not launch processes or replace Worker Manager. Actual token usage is
optional and never estimated/fabricated.
Close each CR with changed artifact IDs, output versions, dependency impact/stale descendants, unresolved questions
and baseline results via `smaf-change transition`; then capture a follow-up snapshot with `smaf-change snapshot`.
Report changed/untouched items and keep project open unless author closes/archives it.
