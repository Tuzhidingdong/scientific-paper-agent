# Reference Integrity, Selection and Canonical Rendering

## Mandatory sequence

SMAF uses a fail-closed, source-backed reference pipeline:

1. **Select:** use smaf-ref-select to discover and rank candidates. Inspect DOI, year, source journal, retraction flag, core-source flag and the recommendation tier. Extend preferred_issns with discipline-specific ISSNs for each project.
2. **Lock:** resolve each DOI through Crossref REST metadata, with DOI Content Negotiation as the CSL-JSON fallback. OpenAlex supplements source identity and retraction status. Persist the canonical record and source SHA-256.
3. **Render:** generate Nature, ACS or BibTeX output from canonical records. Never hand-compose, copy from memory or let an LLM fill missing reference fields.
4. **Verify:** run the bibliography verifier against the exact reference section that will be reviewed or submitted. Archive the JSON report with the exact manuscript version.

A manuscript cannot pass review, compliance or submission handoff unless the report is available, version-matched, and has both summary.failed == 0 and summary.retracted == 0.

## Candidate selection

~~~bash
smaf-ref-select "research question or concept" --top-k 15 --min-year 2018
smaf-ref-select "research question" --preferred-issn 1234-5678 --preferred-issn 8765-4321
~~~

The default seed list spans widely used cross-disciplinary journals (Nature, Science, PNAS, Cell, Nature Communications, Science Advances, JACS, Angewandte Chemie, Advanced Materials, Physical Review Letters and Reviews of Modern Physics). It is a transparent starting point, not a universal definition of quality. Callers should supply their own field-leading ISSNs.

OpenAlex work/source metadata is used to screen retracted records, suspected hijacked sources, DOI absence, preprints and non-journal works. Preprints are excluded by default. --include-preprints explicitly allows them as separately labelled preprint candidates; it does not convert them into peer-reviewed journal articles.

The two recommendation lanes are:
- classic_foundational: high-citation foundational papers in sources marked core by OpenAlex;
- high_impact_recent: papers from the most recent five publication years in core sources, ranked using paper citations and source-level two-year citedness and h-index.

Scores are ranking aids, not a claim that journal indicators prove the quality or correctness of an individual paper.

## Canonical metadata and rendering

~~~bash
smaf-ref-render --doi 10.xxxx/example --style nature \
  --registry-out references/canonical_registry.json \
  --output references/references.md
smaf-ref-render --registry references/canonical_registry.json --style acs
smaf-ref-render --registry references/canonical_registry.json --style bibtex \
  --output references/references.bib
~~~

The canonical record stores DOI, exact title, ordered author names, journal and abbreviation, year, volume, issue, pages/article number, retraction and preprint flags, retrieval timestamp and a SHA-256 digest of the source metadata. Canonical records should be treated as immutable snapshots; fetch and archive a new version when upstream metadata changes.

## Zero-tolerance verification

~~~bash
smaf-ref-verify references/references.md --format auto \
  --output reports/reference-integrity.json
smaf-ref-verify references/references.bib --format bibtex
smaf-ref-verify references/references.json --format csl-json
~~~

Supported inputs:
- Markdown bibliography/reference sections (including numbered entries);
- BibTeX;
- CSL-JSON objects or arrays.

Each item is checked for DOI existence, exact title equality after HTML/JATS tag removal, HTML entity decoding, NFKC normalization and whitespace folding; ordered author surnames and counts; year, journal/full-title or abbreviation, volume, issue and page/article-number metadata where available; and retraction/preprint signals. Title differences include character-level and word-level diffs. Missing DOIs may produce a suggested_doi, but remain FAIL.

Any single check failure sets the item to FAIL. Fix the bibliography from the canonical record, rerender it and rerun the verifier. Never edit the audit report to silence a failure. A failed or retracted item blocks sign-off.

## Environment, cache and network policy

- SMAF_CROSSREF_MAILTO: contact address used in the Crossref Polite Pool User-Agent.
- OPENALEX_API_KEY: optional OpenAlex API key.
- SMAF_LITERATURE_CACHE: optional JSON cache directory; callers can also pass cache_dir to LiteratureClient.

The client uses Python standard-library HTTP/JSON facilities, a local JSON cache, bounded exponential retries for transient failures and a polite Crossref request interval. All API access is read-only. Credentials and mailto values must never be hard-coded or committed.

For fully offline tests, inject a transport or fetcher into LiteratureClient. Unit tests should not depend on live API responses.

## Evidence limitations and conflict handling

Crossref and OpenAlex are external metadata registries. They can be incomplete, delayed or inconsistent, and a DOI's existence alone does not prove that a cited scientific claim is supported. The verifier therefore fails closed when supplied metadata differs from the canonical record; unresolved source conflicts require manual investigation and must not be marked PASS. Human reviewers remain responsible for checking source relevance, article content and claim-to-source support.
