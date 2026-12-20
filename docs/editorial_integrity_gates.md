# Editorial Integrity Gates

Version: 1.0.0  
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
