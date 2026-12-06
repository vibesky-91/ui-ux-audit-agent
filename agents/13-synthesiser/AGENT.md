# Agent 13: Synthesiser (model)

**Job.** Turn the kept findings into the report. It:
- merges findings about the same problem on the same element;
- creates categories a product team would use;
- keeps each finding's severity and status unless a merge requires otherwise;
- writes each finding for the product team: title, what is wrong, why it matters to the user, recommendation, and action (fix, improve or test);
- lists what works well.

It is told to add nothing and drop nothing. A code guard that puts back any kept finding the synthesiser left out exists but is off by default (`config/stages.json` → `synth_guard`).

**Reads.** The kept findings, the reviewers' strengths, each screen's purpose. **Writes.** `review/synth.json` and `review/report.md`.

**Model.** Claude Opus 5.5, high effort. One call; above 30 screens, if the reply cannot be parsed or there are more than 380 checked findings (about 100 screens and more), it works in batches by journey of at most 150 findings, up to 3 at a time. Two batches of one journey cannot merge each other's duplicates, so the approval page can show two findings about the same problem: mark one Not an issue with a note.

## Changing it
Edit the prompt, then test the change with the eval folder (`eval/`, `./eval run --set dev`) before trusting it: keep it only if no metric gets worse than the reference.

**Severity.** The synthesiser receives the severity policy from `context/review_rubric.md` (the engine appends it) and sets every finding's severity by it. It folds low-contrast findings on secondary text into one pattern finding and puts deliberate monetisation choices under "Monetisation choices (for awareness)". Above about 380 checked findings it works in batches; agent 13b then merges duplicates across the batches.
