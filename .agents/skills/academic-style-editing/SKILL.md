---
name: academic-style-editing
description: Improve clarity, natural academic flow, and author-appropriate voice in manuscript prose drafted or materially revised by Worker A, while preserving scientific meaning, evidence, citations, and scholarly conventions.
---

# Academic Style Editing

This is SMAF's integrated adaptation of **Academic Humanizer 0.3.3**. It improves clarity, precision, flow, and author-appropriate voice in AI-assisted academic prose. It is an editing discipline, not an AI-detector evasion tool and not a substitute for scientific review.

Upstream source: https://github.com/AIScientists-Dev/academic-humanizer  
Pinned upstream version: `0.3.3`  
Reviewed upstream commit: `94b88b23703bed7df507acae7d6d5876209a0cdf`  
License and attribution: see this directory's `LICENSE` and `UPSTREAM.md`.

## When this pass applies

Apply this pass by default to manuscript prose that Worker A writes or materially revises in the current Change Request: abstracts, introductions, results, discussion, conclusions, methods prose, captions, rebuttals, and other requested scholarly text.

Do not run it on:
- data-only analysis, literature retrieval, numerical processing, figure generation, or file conversion;
- text outside the requested scope or manuscript passages that were not materially edited;
- exact quotations, supplied wording that the author asks to preserve verbatim, formal definitions, or journal-mandated wording.

This is an in-session stage of the existing Worker A task. Do not create another worker, agent, model session, bridge handoff, or standalone runtime dependency merely to perform the style pass.

## Editing objective

Make the prose read like careful scientific writing by this author, not like generic AI output and not like casual conversation. Prefer direct, specific, economical language. Remove wording that adds volume without adding scientific meaning. Preserve the author's normal degree of formality, sentence rhythm, terminology, and cautiousness.

Naturalness is not a fixed checklist. Do not replace every occurrence of a listed word or sentence form mechanically. A phrase is a problem only when it is generic, inflated, redundant, imprecise, or inconsistent with the author's voice and target venue.

## Audit before rewriting

1. Identify the document type, requested scope, target venue or funding scheme (if supplied), and intended audience.
2. Read an author-supplied writing sample when available and appropriate. Prefer the author's own accepted papers or prior approved manuscript text. Learn rhythm, transitions, terminology, hedging, and section openings; do not copy distinctive passages or another author's wording.
3. Scan the requested prose for actual problems: generic openers, inflated significance, promotional language, filler, repetitive connectives, padded contribution lists, vague intensifiers, needless synonym variation, clause-stacked sentences, or awkward transitions.
4. Check empirical and interpretive claims against the current claim ledger and linked evidence before changing their strength.
5. Edit only where the audit identifies a real improvement. If the existing prose is already clear, precise, and appropriate, leave it unchanged.

## Academic prose patterns to improve

Use these as diagnostic examples, not a mandatory blacklist:

- **Formulaic openings:** replace empty scene-setting such as "In recent years, X has attracted increasing attention" with the actual unresolved problem, limitation, or motivation.
- **Inflated significance:** remove unsupported phrases such as "paves the way", "revolutionary", "groundbreaking", "of paramount importance", and "opens new avenues". State the concrete contribution or implication instead.
- **Generic AI vocabulary:** watch for filler uses of "delve", "underscore", "intricate", "tapestry", "testament", "landscape", "pivotal", "showcase", "foster", "leverage", "realm", and "seamless". Retain a term when it is technically accurate or genuinely the author's preferred wording.
- **Empty intensifiers and boilerplate:** replace "extensive/comprehensive experiments", "various", "numerous", "it is worth noting", "it should be emphasized", and "importantly" with specific information where that information is already available. Never invent a count or magnitude to make a sentence sound concrete.
- **Redundant signposting:** avoid consecutive "Moreover", "Furthermore", and "Additionally" openings when the logical relationship is already clear.
- **Padded novelty and contribution claims:** state what was actually studied or achieved. Do not repeat "novel", "first", or "to the best of our knowledge" as rhetorical emphasis.
- **Unnecessary synonym cycling:** use the same name for the same material, sample, method, variable, or concept unless the distinction is real.
- **Overloaded sentences:** split or restructure sentences when the clause structure obscures the scientific point. Do not impose an arbitrary word-count ceiling; retain longer sentences when they express a precise and coherent technical relationship.
- **Promotional or figurative language:** prefer concrete scientific statements over marketing-like framing.

## Preserve scholarly voice and valid conventions

Do not over-correct. Preserve:
- evidence-tied hedging such as "suggests", "is consistent with", "may indicate", "appears to", and "we hypothesize" when uncertainty is real;
- passive voice when the actor is unimportant, and first-person plural "we" where appropriate;
- precise definitions, technical terms, named methods and metrics, equations, symbols, abbreviations, and discipline-specific syntax;
- deliberate parallel structure, semicolons, parenthetical explanations, and occasional rhetorical emphasis when they improve readability;
- em dashes when they are grammatically and stylistically appropriate. Unlike the upstream default rule, SMAF does not impose a blanket ban on em dashes;
- the author's own sentence rhythm and terminology when a suitable writing sample is available.

Do not make the writing artificially terse, casual, conversational, or "personality-driven". Technical neutrality and precision are often the author's authentic voice.

## Scientific and bibliographic invariants

The following are protected during style editing. Do not add, delete, normalize, reorder, or alter them merely for stylistic reasons:

- numerical values, ranges, significant figures, units, percentages, sample counts, statistical values, uncertainty estimates, and dates;
- chemical formulae, oxidation states, charges, subscripts, superscripts, variable names, symbols, equations, and mathematical operators;
- materials, sample IDs, experimental conditions, computational settings, model versions, software versions, methods, instrument names, and processing details;
- citation keys, in-text citation identities, bibliography records, DOIs, URLs, author names, and citation-to-reference mappings;
- figure, panel, table, equation, section, and supplementary-information identifiers and cross-references;
- definitions, abbreviations, limitations, causal qualifiers, and uncertainty markers that affect scientific meaning.

Preserve citation coverage even when a paragraph contains several references. The upstream suggestion to reduce citation dumping does not authorise SMAF to remove verified citations. Improve the surrounding explanation if useful, while keeping every cited source and its support relationship intact.

Before returning edited prose, compare these invariants with the pre-edit version and the current evidence/reference records. If a formatting representation makes exact comparison difficult (for example, Word runs, LaTeX markup, MathML, or tracked changes), preserve the source structure and defer uncertain edits rather than flattening it.

## Claim–evidence discipline

- Never strengthen a claim beyond its linked evidence.
- Do not invent a number, range, comparator, source location, figure pointer, citation, preliminary result, or explanation to make prose sound more specific.
- If a claim is too strong, first inspect its current evidence and claim-ledger status. A wording adjustment is allowed only when the existing evidence clearly supports the revised wording; record the claim change through SMAF's normal claim/evidence process.
- If the evidence does not establish a safe replacement, leave the claim unchanged and flag it as `NEEDS_AUTHOR_INPUT` or `INSUFFICIENT_EVIDENCE`. Do not silently resolve a scientific question through copy-editing.
- Do not convert an interpretation or hypothesis into an observation, or an association into causation.

## Author voice and venue

When author samples are supplied, adapt to their stable writing habits without copying text. Use a small representative sample rather than assuming one paper captures every genre. Match the target venue's register only where that target is known; Worker C remains responsible for current journal-specific formatting and submission rules.

Without a sample, use precise, restrained, venue-appropriate scientific prose. Do not claim that the result is indistinguishable from human writing or guaranteed to pass any AI detector.

## Funding-proposal mode

Use this mode only when the current task is explicitly a funding proposal (for example, an NSF Project Summary/Description or NIH Specific Aims page). A proposal has a different register from a paper: retain an appropriately ambitious long-term vision while ensuring each aim and promised outcome has a credible feasibility basis.

For proposal prose:
- make the problem, gap, central idea, aims, and payoff easy to identify early;
- keep aims question- or outcome-led rather than merely naming a technique;
- check dependencies and fallback plans between aims;
- anchor ambitious promises in real preliminary data, prior work, established theory, or confirmed collaborators;
- never invent funding history, preliminary results, partners, or letters.

Do not apply proposal-style ambition language to a research paper simply to make it sound more compelling.

## Output and final checks

Return the edited requested passage(s), not an unsolicited full-manuscript rewrite. Include a concise style note stating:
- the main types of wording improved, or that no style changes were necessary;
- whether any claim wording was changed and how the claim ledger was handled;
- confirmation that protected numerical, chemical, methodological, and bibliographic invariants were preserved.

Then continue the existing scientific-analysis-writing sequence: re-check affected claims, citations, figure/table references, numerical consistency, and the applicable SMAF academic baseline. Style editing never replaces those checks.

## Ethics and disclosure

This skill is for clear, accurate academic communication. It must not be used or described as a way to disguise AI authorship, evade AI-use detection, or bypass venue policies. The human author remains responsible for following the target venue's AI-assistance disclosure requirements.
