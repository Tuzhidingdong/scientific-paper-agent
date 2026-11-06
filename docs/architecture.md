# SMAF v0.1 architecture

## Scope
SMAF is a scientific reporting and manuscript-production framework. It starts after the researcher has generated experimental, computational, or ML results. It can perform additional analysis on supplied data, but it is not tasked with independently discovering or generating research results.

## Why three workers

### Worker A: Scientific Analyst & Writer
Analysis and writing remain in one role so the worker interpreting the dataset also constructs the Results and Discussion narrative. This reduces lossy handoffs and preserves continuity between analytical decisions and prose.

### Worker B: Critical Reviewer
An independent reviewer is valuable because Worker A is invested in its own narrative. Worker B reads the manuscript and relevant evidence independently and produces findings; it does not edit manuscript files.

### Worker C: Journal Compliance Editor
Technical submission compliance is separate from scientific quality. Worker C uses current official journal and publisher instructions to audit files and formatting. It does not decide whether the science is correct.

## Orchestrator
Antigravity owns project state, chooses which work to delegate, provides file references rather than chat transcripts, enforces gates, and integrates reports. It should not create unnecessary worker sessions for trivial tasks.

## File ownership
- Researcher owns and supplies original data.
- Worker A owns derived analysis and manuscript files.
- Worker B owns scientific review reports.
- Worker C owns journal profiles and compliance reports.
- Antigravity owns workflow state and final handoff.
- Python validators are read-only with respect to source files and write reports only.

No two workers should modify the same artifact concurrently.

## Evidence model
The claim ledger links manuscript statements to evidence records. A claim may be an observed fact, derived finding, literature statement, mechanistic interpretation, hypothesis, or methodological statement. Evidence records identify the source and precise location. Contradictory evidence and limitations must be preserved.

## Quality gates
Scientific review and journal compliance are independent gates. A package is complete only when required issues are resolved or explicitly surfaced as author decisions. The deterministic submission checker verifies manifest-declared files; Worker C remains responsible for confirming that the manifest reflects current official journal requirements.
