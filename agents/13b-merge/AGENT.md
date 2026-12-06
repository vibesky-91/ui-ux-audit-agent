# Agent 13b: Merge (model)

**Job.** Runs only when the synthesiser had to work in batches (more than about 380 checked findings, roughly 100+ screens). Batches cannot see each other, so the same problem comes back once per batch and each batch invents its own categories. This agent groups duplicates across batches into one finding (all screens kept), makes one set of 8 to 12 categories, folds all low-contrast findings on secondary text into one pattern finding, and sets every finding's severity by the rubric's severity policy. It never adds or drops a finding and never changes the evidence.

**Reads.** One short line per final finding (id, batch, check ID, severity, category, title, element, screens, problem) and the severity policy section of `context/review_rubric.md`. No screenshots. **Writes.** `review/merge.json` (the groups), `review/synth_unmerged.json` (the batched output before merging) and the merged `review/synth.json`.

**Model.** Claude Opus 5.5, high effort (`config/stages.json` → `merge`). One call; about $1 to $3 for 400 findings.

**On a run that was already approved.** `./agent merge runs/<run>` writes a merged copy to `runs/<run>/review_merged/` and carries your rulings: when you ruled every member of a merged finding the same way, it takes that ruling, with each member's note kept under its old id; when you ruled members differently, it is left undecided, with each member's ruling in its note, for you to rule again (also listed in `carry_report.json`). Rerunning the merge on the same review reuses the saved `merge.json` at no cost.

## Changing it
Edit the prompt, run `./agent merge` on a run you have already ruled, and compare the groups with your own "repeat" notes. The dev eval (30 screens) never batches, so it does not exercise this agent.
