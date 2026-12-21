# Wave 3 / 4B: publication output and cross-repository contract gates

The publication-output layer is domain-neutral and uses only the Python standard library. `smaf.table_sanitizer` requires explicit publication labels, applies half-up rounding to at most six decimal places, paginates wide tables into logical groups and validates truncation footnotes. Opaque hash cells are not numerically interpreted.

The literature layer normalizes DOI identifiers and merges known Wiley Angew./Anie. bilingual editions when DOI suffixes match. Formal `published-print` dates take priority over online-first dates; the selected field is retained as `year_source`. Known SSRN, arXiv, ChemRxiv, bioRxiv and medRxiv identifiers emit `PREPRINT_CONFIRMATION_REQUIRED`.

The bibliography renderer supports `angew` and `jacs` in addition to `nature`, `acs` and `bibtex`. The Angew renderer uses `[n]` numbering, ISO4 italic journal abbreviations, bold year, italic volume, en-dash page ranges and omits DOI URLs by default.

The built-in journal profiles are `angew`, `jacs` and `nature_comm`; callers can override profile values. The Angew gate checks abstract/body/ToC limits, TOC PNG/TIFF dimensions and DPI, keyword count/alphabetical order and SI page numbering. The single-author voice gate scans manuscript and cover letter while ignoring quoted direct speech.

The versioned `schemas/figure_table_contract.schema.json` contract records figure preflight hashes, caption semantics, tables and SI counts. `smaf-contract-audit` is read-only; `inject_dynamic_si_counts` replaces SI range placeholders from the counts object.

Both new command-line entry points write UTF-8 JSON and escape non-ASCII characters when the active Windows console encoding cannot represent them.
