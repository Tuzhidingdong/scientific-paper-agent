# SMAF Author, Title and Front-Matter Compliance Standard v1.0

**Mandatory SMAF author-metadata standard.** This standard separates verified manuscript facts from publisher-specific presentation rules. It is a cross-publisher framework, not a claim that publishers share one title-page format. The exact target journal, article type, peer-review model and current official instructions control the final layout.

## 1. Governing principles

1. Maintain one canonical, author-confirmed metadata record for the manuscript. Generate publisher-specific title pages and submission metadata from that record; do not maintain conflicting hand-edited copies.
2. Preserve the author's confirmed spelling, name order, author order, affiliation wording, email addresses, ORCID iDs and contribution statements. Formatting transformations must not alter the underlying facts.
3. Never infer or invent authorship, author order, corresponding-author status, equal-contribution status, affiliation, current address, email, ORCID, degree, funding, contribution, conflict-of-interest or ethics declarations.
4. Unknown values remain explicitly unknown and become author queries. Do not fill them with plausible defaults.
5. Publisher and journal instructions are versioned profiles. A publisher-level profile is only a starting point; the exact journal and article type may override it.
6. Before submission, verify that the manuscript title page, anonymised manuscript, submission portal, cover letter and metadata export agree wherever the journal requires them to agree.
7. Any change to author list/order, corresponding authorship, affiliations or contribution declarations after submission requires explicit author confirmation and must follow the journal's change-of-authorship policy. Never make such a change silently.

## 2. Canonical manuscript metadata record

Store a machine-readable record in the manuscript project (recommended path: `metadata/manuscript_metadata.yaml`). The record must distinguish source facts from display choices.

### 2.1 Manuscript identity
- Stable manuscript/project ID and metadata version.
- Full title exactly as approved by the author.
- Optional subtitle and short/running title as separate fields.
- Article type and target journal (publisher, journal name, ISSN if known).
- Submission stage and peer-review model when known (single-anonymised, double-anonymised, open, or journal-specific).
- Language and any title/short-title character or word limits from the target journal.

### 2.2 Author records
For every author, store:
- Stable author ID and confirmed sequence/order.
- Full publishing name, with given name(s), middle name(s)/initial(s), family name and optional native-script form kept separately where supplied.
- Name spelling and preferred publication form, including diacritics and hyphenation.
- ORCID iD, only if supplied/verified.
- Email and institutional email status, where required.
- Confirmed affiliation IDs (one author may have multiple affiliations).
- Explicit roles: corresponding author; equal-contribution/equal-first author; co-corresponding author; deceased author; present-address note; other journal-permitted note.
- Author degree/title only when the target journal explicitly requests it and the author supplies it.
- Authorship approval/consent status and date, if the project workflow records it.

Do not reorder authors alphabetically or by contribution. Author order is an author decision. Do not translate, expand, abbreviate or normalise personal names without author approval.

### 2.3 Affiliation records
For every distinct affiliation, store:
- Stable affiliation ID and exact institution-approved name.
- Department, school/faculty, centre/laboratory and institution as separate hierarchy fields.
- City, state/province/region, postal code and country.
- Optional street address and institutional URL.
- The author IDs associated with the affiliation.
- Whether it represents the institution where the work was performed or a present/current address.
- Author-confirmed official English name, where applicable.

Do not silently replace historical work-location affiliations with an author's current employer. Do not invent postal codes, departments or institutional hierarchy. If the institution has an official English name, prefer the verified official form; otherwise ask the author.

### 2.4 Correspondence and footnotes
Store corresponding-author designation independently from author order. For each corresponding author, capture the confirmed contact email and only those postal/contact fields required by the target journal. Represent equal contribution, equal senior contribution, co-corresponding authorship, present address, deceased author and other notes as typed records linked to exact author IDs. The display symbol (asterisk, dagger, numbered note, etc.) is selected by the journal profile, not embedded as an unstructured character in the author's name.

### 2.5 Author declarations
Keep separate records for:
- CRediT contributor roles, mapped to individual authors and confirmed by the authors.
- Author Contributions narrative, if the journal requests it.
- Acknowledgements and permission to name acknowledged individuals.
- Funding sources and grant identifiers.
- Competing interests / conflict-of-interest declaration.
- Data and code availability.
- Ethics approval, consent, permits, registration and reporting statements where applicable.
- Use of generative AI declaration, only where the journal requires it and based on the actual workflow.
- Any journal-specific declarations or forms.

A declaration may be marked not applicable only after the author confirms that status or a documented study-specific rule establishes it. A blank field is not equivalent to "none".

## 3. Title rules

- The title must accurately describe the work and must not overstate findings or novelty.
- Keep the author-approved full title as the canonical value. Publisher formatting may change capitalisation only where the journal explicitly requires it; it must not rewrite the scientific meaning.
- Check the exact journal's limits and rules for title length, sentence case/title case, subtitles, abbreviations, chemical formulae, symbols, punctuation and trade names.
- Do not assume that one publisher-wide title convention applies to every journal. Some journals discourage abbreviations/formulae; others allow them when necessary.
- Store running title separately and enforce the target journal's character/word limit. Never derive a short title automatically without author approval.
- Do not include citations in the title unless the journal explicitly permits and requires them.

## 4. Publisher-level starting profiles (not substitutes for journal instructions)

These are conservative orientation notes based on official publisher guidance. They are not universal publisher-wide guarantees.

### 4.1 Nature Portfolio / Springer Nature
- Use the exact journal's article-type instructions to determine whether a separate title page, anonymised main text or structured author-information block is required.
- Preserve full author names and complete institutional affiliations; use the journal's required affiliation markers and corresponding-author presentation.
- Check the journal's requirements for equal-contribution notes, corresponding authors, ORCID, author contributions, acknowledgements and declarations. Do not assume every Nature Portfolio journal uses identical wording or placement.
- For double-anonymised review, keep identifying details in the separate title-page file and remove them from the blinded manuscript as instructed.

Official starting points:
- https://www.nature.com/nature/for-authors
- https://www.springernature.com/gp/authors/campaigns/author-tutorials

### 4.2 Elsevier
- Follow the journal-specific Guide for Authors and the article-type template.
- The title page commonly contains title, author names, affiliations and corresponding-author details; some journals additionally request a running title, word counts, figure/table counts, highlights or other fields.
- Verify whether author affiliations should be marked with superscript letters/numbers and whether present-address notes are required.
- Ensure the author names and affiliations entered in the submission system match the manuscript metadata.

Official starting points:
- https://www.elsevier.com/researcher/author
- https://www.elsevier.support/publishing

### 4.3 American Chemical Society (ACS)
- Consult the individual ACS journal guide and ACS Publishing Center requirements.
- ACS guidance commonly asks for author names and affiliation labels beneath the title, complete institutional address information, and a corresponding-author marker/contact email. Exact address fields and footnote handling should be checked against the current ACS author/address instructions.
- Ensure the sequence and spelling of authors in the manuscript match the sequence entered in ACS Publishing Center.
- Obtain all co-authors' consent before submission; changes to authorship are subject to ACS policy and editorial approval.
- ORCID use is encouraged/required according to the journal and submission workflow; verify the exact requirement.

Official starting points:
- https://pubs.acs.org/page/4authors/submission_guide
- https://pubs.acs.org/page/4authors/submission/howtosubmit.html
- https://pubsapp.acs.org/paragonplus/submission/author-address-information.pdf

### 4.4 Wiley
- Follow the exact journal's author guidelines, including the specified order of manuscript components and title-page contents.
- Wiley journal examples vary in running-title limits, whether acknowledgements appear on the title page, and how present addresses are displayed; do not hard-code one limit or layout for all Wiley journals.
- Check whether double-anonymised review requires a separate title page and removal of author-identifying information from the main manuscript.
- Verify full author names, affiliations at which the work was conducted, corresponding-author details, ORCID and declaration placement against the journal's current instructions.

Official starting points:
- https://authorservices.wiley.com/
- https://authors.wiley.com/help/submitting-your-manuscript.html

## 5. Journal profile and override record

Before formatting, Worker C must create or refresh a journal profile containing:
- Publisher, exact journal name, ISSN/eISSN, article type and peer-review model.
- Official author-instructions URL(s), access date and, where available, page/PDF version or last-updated date.
- Title requirements and short-title limit.
- Author-name display convention and required fields.
- Affiliation hierarchy/address requirements and marker style.
- Corresponding-author number, marker, email and address requirements.
- Rules for equal-contribution/co-corresponding/present-address/deceased-author notes.
- ORCID requirements.
- Author-contribution/CRediT requirements.
- Acknowledgement, funding, competing-interest, data/code, ethics and AI-use declaration requirements.
- Title-page, blinded-manuscript and submission-portal consistency requirements.
- Required supplementary forms or author approvals.
- Every deviation from SMAF defaults, with the exact official source and rationale.

Each rule must be classified as REQUIRED, OPTIONAL, NOT_ALLOWED, or NOT_STATED. Do not interpret NOT_STATED as NOT_ALLOWED. If the official instructions are ambiguous, contradictory, inaccessible or unavailable, mark NEEDS_AUTHOR_CONFIRMATION; do not guess.

## 6. Required workflow

1. At project setup, collect the canonical metadata record from the author. Ask only for missing fields relevant to the current manuscript and target journal.
2. Resolve target publisher, journal, article type and review model before formatting.
3. Worker C checks current official journal instructions and records a dated profile. Search-result snippets and generic publisher pages are not sufficient where a journal-specific instruction is available.
4. Generate title page, author/affiliation block, footnotes and declarations from the canonical metadata record.
5. Generate a blinded manuscript when required, removing author-identifying information from all locations specified by the journal (including acknowledgements, file properties and self-identifying text where applicable).
6. Run deterministic cross-file checks: author count/order/name spelling, affiliation IDs and markers, corresponding-author markers/emails, footnote targets, ORCID syntax, title consistency, required declarations, and agreement with submission metadata where an export is available.
7. Present all missing, conflicting or unverified items to the author. Do not mark the package submission-ready while required author facts or journal rules remain unresolved.
8. Any change to author identity/order/roles/affiliations/declarations after approval creates a metadata revision and triggers re-generation and re-validation of dependent files.

## 7. Hard prohibitions

- Never invent an author, remove an author, reorder authors or alter author contribution claims.
- Never assign corresponding-author or equal-contribution status based on email ownership, seniority, author order or model inference.
- Never fabricate institutional affiliations, official English names, postal codes, email addresses, ORCID iDs, degrees or grant identifiers.
- Never silently convert a present address into the affiliation where the work was performed, or vice versa.
- Never copy a publisher's sample names, addresses or footnote symbols into a real manuscript.
- Never claim compliance based only on a generic publisher profile when exact journal instructions are available.
- Never submit or approve authorship changes without explicit author confirmation.

## 8. Official reference examples used to establish publisher differences

- Wiley author-guidelines example: https://advanced.onlinelibrary.wiley.com/hub/author-guidelines
- ACS manuscript submission and author-list guidance: https://pubs.acs.org/pages/manuscript-submission
- ACS author/address information (affiliation labels, address fields, corresponding author, dual authorship and present address): https://pubsapp.acs.org/paragonplus/submission/author-address-information.pdf
- Elsevier submission-file metadata order: https://www.elsevier.support/publishing/answer/how-do-i-prepare-my-files-for-submission-in-editorial-manager
- Wiley double-anonymised title-page guidance: https://authors.wiley.com/help/submitting-your-manuscript.html

Publisher policies and journal instructions change. Re-check the exact journal before every initial submission and resubmission.
