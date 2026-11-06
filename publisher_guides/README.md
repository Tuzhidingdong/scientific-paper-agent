# Publisher and journal guideline knowledge base

Worker C audits against current official instructions for the **exact journal, article type, and submission stage**.

## Repository policy
- Prefer official journal-level instructions over generic publisher guidance.
- Keep publisher-wide policy separate from journal-specific requirements.
- Record URL, source scope, retrieval date/time, effective/version date, applicability, and SHA-256 of any locally captured document.
- Re-check sources at the time of each audit. A cached file is not automatically current.
- Third-party blog posts, author-uploaded copies, and search snippets are not authoritative requirements.
- Do not commit full copyrighted publisher PDFs by default. Store official links and structured requirement notes. Cache full copies only when access terms and permissions allow it.
- If official sources conflict, preserve both records and mark the requirement unresolved for clarification.

## Planned publisher coverage
These are placeholders, not a claim that current guides have been downloaded or verified:
- elsevier/
- springer_nature/
- wiley/
- acs/
- journals/

Add a journal profile only after identifying the journal's official author-instructions page and relevant article type.

## Source registry
Use source_registry.yaml as the catalog. Journal-specific profiles belong under journals/<journal_slug>/journal_profile.yaml. Keep a dated audit snapshot with each project because publisher requirements can change.
