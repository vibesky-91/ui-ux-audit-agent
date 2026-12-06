# Agent 12: Checker and zoomed re-check (model)

**Job.** For each finding, look at the screens and answer three questions:
1. Is the evidence visible where the finding says?
2. Is it a real problem for the user, rather than a platform convention, a deliberate product choice, system UI or a masked box?
3. Is the severity justified?

Findings whose evidence it cannot see get one second look (`recheck.md`) with the full screen and a zoomed crop.

**Decision (code).** Evidence not visible after the re-check: drop. Not a real problem: drop. Unsure: keep as a hypothesis. Severity not justified: keep with the checker's severity.

**Reads.** The brief, the rubric's evidence rules, the screen list, the screens and the findings. **Writes.** `review/check.json` and `decisions.json` (kept and dropped, with reasons).

**Model.** Claude Opus 5.5, high effort. Above 30 screens: one call per journey (or per batch of at most 30 screens) plus batches for findings that span journeys; at most 150 findings per call, up to 4 calls at a time.

## Changing it
Edit the prompt, then test the change with the eval folder (`eval/`, `./eval run --set dev`) before trusting it: keep it only if no metric gets worse than the reference.

**Severity.** Question 3 checks severity against the rubric's severity policy. Low contrast on secondary text (unless it is the single pattern finding) and loading or animation states on video frames are answered "no".
