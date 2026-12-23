# Editorial Integrity Gates

Version: 2.0.0  
Status: normative for manuscript text and rendered Word output  
Implementation: `src/smaf/editorial_gates.py` (`smaf-editorial-audit`)

These gates are journal-agnostic. They enforce presentation integrity, not
scientific correctness: a manuscript can pass every gate and still be wrong.
The scientific baseline remains `docs/academic_baseline.md`.

## 1. Zero jargon and unresolved placeholders

Manuscript-facing text must not contain internal engineering vocabulary:
stage, branch, job, run or worktree identifiers, internal model codenames,
"lite"/"full" variants, "mass fix" style notes, or bracketed placeholders such
as `[TODO: DOI]`, `[INSERT LINK]` or `[PLACEHOLDER]`.

- Scan every manuscript file and every rendered document, not only the main
  text: captions, table cells, cover letters and response letters are included.
- A public product name that legitimately matches a default pattern is exempt
  through an explicit allow list, never by weakening the pattern.
- A placeholder that must remain until submission (for example a repository
  DOI) is reported as an open author action; it is never silently accepted.

## 2. Single-source numeric consistency

Every quantitative claim derived from a dataset is read from one machine-readable
source of truth, and any restated literal must be byte-identical wherever it
appears: abstract, introduction, results, discussion, cover letter and
supplementary tables.

- When a headline range or ratio changes, search the whole manuscript for the
  old literal and delete or replace every residual mention before rebuilding.
- Never re-round a number by hand in one section: copy the literal from the
  source or generate it from the dataset.
- Check ranges as well as single values; a range is one literal.
- `check_cross_section_consistency` reports every section that misses a
  required literal.

## 3. Honest deviation

- Report measured values, not target values. Never round a result to make it
  match an expected number.
- Timeouts, failed cases, non-converged runs and window-limited values are
  labelled as such in the text, the figure and the dataset. They are never
  written as PASSED.
- A discrepancy between an expected and a measured count is stated explicitly
  (for example "74 of 76 cases" rather than the anticipated "75 of 76").

## 4. Symbols, numbers and references

| Gate | Rule |
|---|---|
| Code-style notation | No `1.5e-08` in prose, tables or figure text; write `1.5 × 10⁻⁸`. A leading mantissa is required, so DOI suffixes such as `e0117722` are not flagged. |
| Phi glyph | One code point only: `φ` U+03C6. `ϕ` U+03D5 is normalized away, including inside OMML text. |
| Citation superscript | No space before the marker; the marker follows punctuation (`word.¹,²`), never precedes it. Numeric exponents (`10⁻³`) are excluded by requiring the preceding character not to be a digit. |
| Citation order | First appearances of reference numbers are monotonic `1, 2, …, N`; later repeats are allowed. The reference list after a `References` heading is excluded, ranges (`1, 3–5`) are expanded, and a jump is reported with its skipped numbers while a late first appearance is reported with the highest number already seen. |
| Journal abbreviations | Standard abbreviated journal titles in italics; full titles only where a journal has no abbreviation. |
| Equation numbering | Displayed equations are numbered `(1)`, `(2)`, … in order; supplementary equations use `(S1)`, `(S2)`, … |
| Constant names | One symbol must not denote two constants (`K` as equilibrium constant and as kelvin is a collision). |

## 5. Word rendering (Pandoc-native OMML)

Math is converted by Pandoc itself (`$...$` and `$$...$$` become `m:oMath` and
`m:oMathPara`). Post-processing may touch layout only, never formula XML.

- **Pure black.** Every style and every explicit run in `word/document.xml` and
  `word/styles.xml` is `#000000`; no `themeColor="accent1"` or other theme
  colour may survive on titles, headings, captions, tables, references,
  headers or footers.
- **Typography profile.** Body text Arial 11 pt with 1.5 line spacing; figure
  and table captions 9.5 pt; table cells 9 pt; references 1.15 line spacing.
  Continuous line numbers in the main manuscript and an automatic page field
  in the footer.
- **Metadata.** The corresponding author block carries the ORCID, and every
  placeholder that cannot be resolved locally is flagged before submission.

## 6. Gate inventory

| Function | Checks |
|---|---|
| `scan_jargon` | jargon, internal identifiers, placeholders |
| `check_cross_section_consistency` | required literal in every named section |
| `find_code_scientific_notation` | code-style exponents |
| `phi_glyph_report` | mixed phi code points |
| `citation_superscript_report` | leading space, citation before punctuation |
| `citation_order_monotonic_gate` | monotonic first appearances, jump-ahead, late first appearance |
| `equation_numbering_report` | continuous display numbering |
| `constant_collision_report` | one symbol, two constants |
| `audit_docx_colours` | non-black or theme colours |
| `audit_docx_typography` | run sizes, line spacing, Normal style |
| `audit_docx` | combined DOCX audit incl. phi glyph and e-notation |

## 7. Failure policy

A failing gate blocks the change that introduced it. Fix the source, rebuild,
and rerun the complete gate set; do not edit the rendered DOCX by hand. When a
gate cannot pass because the underlying value is genuinely unavailable, record
the open action and report it as unresolved instead of weakening the gate.


## 8. Zero-leak language, precision and structure

English manuscripts require zero CJK Unified Ideographs unless --allow-cjk is
explicitly selected. The jargon scanner blocks editorial/pipeline residue:
sealed, patched, smoke test, TO BE COMPLETED, Verified against, in the Markdown
view, isolated - none entries and code-style underscore identifiers. Inline or
display math and URL/DOI spans are excluded from identifier matching. Global
allow entries must exactly match a token; methods_allow applies only in Methods,
Computational Methods or SI Methods sections.

The CJK gate reports each character with line and context. The raw-float gate
rejects unannotated decimal literals with more than six decimal places; explicit
Ha/Hartree total energies and hexadecimal hashes are excluded. The heading gate
rejects body-less consecutive/end headings and duplicate titles ignoring case.

## 9. DOCX rich-text fallback

DOCX audit covers body paragraphs, tables, headers and footers. It additionally
applies CJK and raw-float checks and rejects unapproved raw underscores, carets,
standalone um/xi and ASCII (A) unit residue. URL/DOI spans and exact allow
entries are exempt. Set english_only=False in the API, or pass --allow-cjk,
only for a deliberately non-English document.

## 10. Deprecated-value and module registry

A JSON registry contains deprecated_values and deprecated_modules string
arrays. load_deprecated_registry validates it; deprecated_registry_gate scans
every supplied artifact, including main text, SI, tables and provenance
records. Retired values/modules in content, or a retired module in a filename,
are FAIL findings with file, line and context. CLI option: --deprecated-registry.

## 11. Main/SI numbering and Methods references

SI mode accepts <sup>S1,S2</sup>, [S1], [S1-S3] and [S1–S3]. First appearances
must be S1, S2, …, SK. If an SI source cites an unprefixed main-text reference,
--si-mode requires a sentence under ## References explaining the separate
main-text/SI numbering. Methods citation completeness requires at least one
citation in an existing Methods section and a citation in the same paragraph as
every detected methodology keyword. Callers may pass a custom keyword list.



## Wave 3 / 4B publication-output and cross-repository gates

- SI tables must pass `smaf.table_sanitizer.sanitize_table`: every programmatic field has an explicit display label, numeric output is limited to six decimal places (except opaque hash values), wide tables split by logical groups, and truncation annotations agree with emitted cells.
- Normalize DOI records before counting references. Wiley `10.1002/ange.*` and `10.1002/anie.*` records with the same suffix are translated-edition aliases. Use the formal print year when present and preserve `year_source`; known preprint DOI prefixes/domains require explicit author confirmation.
- Render bibliography styles with `nature`, `acs`, `bibtex`, `angew` or `jacs`. Angew output uses bracketed upright numbering, ISO4 italic journal name, bold year, italic volume, en-dash page ranges and no redundant DOI URL.
- Run `smaf-journal-profile-audit` on structured manuscript and cover-letter content. For a single author, unquoted first-person plural pronouns are a hard fail. Run `smaf-contract-audit` read-only against figure/table evidence; panel letters, entity colours, atom-legend panel, coordinate system and displayed values must match.
- Generate SI ranges from contract counts using `{{SI_FIG_RANGE}}`, `{{SI_TABLE_RANGE}}` and `{{SI_REF_RANGE}}`; do not hand-maintain numeric endpoints.


## 12. Wave 7 — bidirectional references and parameter-level Methods evidence

The default full_article citation-coverage minimum is 30 unique references;
communication remains 15 and review remains 60. The default Methods minimum
is six references, with three permitted for a communication. The
bibliography_closure_gate verifies that body citations and numbered entries
under ## References match in both directions and that numbering is unique
and gap-free. Missing entries, never-cited entries, duplicate numbers and
numbering gaps are hard FAIL findings. --skip-coverage-gate skips both
coverage and closure checks for deliberately partial/local drafts; the
delivery gate never skips closure.

Reference verification normalizes DOI URL/case variants and Wiley
10.1002/ange.* / 10.1002/anie.* translated-edition aliases, and rejects
same-title duplicates with DUPLICATE_REFERENCE. HTTP 404 is a definitive
MISSING_OR_INVALID_DOI / suspected-hallucination finding. A network error,
timeout, HTTP 429 or HTTP 5xx must instead be labelled UNVERIFIED /
UNVERIFIED_NEEDS_REVIEW, with manual_review_required: true. Unverified
entries are not silently accepted: delivery requires zero unverified and zero
duplicate entries and reconciles the verifier count against both body citation
coverage and bibliography entry count.

Methods citation binding is sentence-local. Every detected software,
functional, force field, solvent model, thermostat/barostat, electrostatics,
sampling/convergence/solvation approach, experimental preparation or fitting
method must carry an inline citation in its own sentence. An immediately
following sentence's citation does not satisfy the requirement. Sentences with
three or more distinct method keywords and only one citation produce an
under_cited_method_sentence warning for editorial review. Protocol-transfer
phrases such as "adapted from", "modified from", "according to", "following
the procedure" and "previously reported" also require a citation in that same
sentence.
