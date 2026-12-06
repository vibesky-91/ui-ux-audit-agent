# Eval: measure a change before you trust it

This folder tests the agent in the folder above. It scores the agent's review against an answer key you build for your app, so a change to a prompt, a model or an effort setting can be measured instead of guessed.

**It ships without an answer key.** The key, your rulings and the reference scores are specific to one app and must stay out of the repo (they are ignored by Git). The agent refuses any input from a folder marked `.no-agent-access`, so put that empty file in `key/`, `rulings/`, `reference/` and `scorer/` (scorer already has it). Never copy anything from these folders into the agent's `agents/` or `context/`: tuning the prompts on the answer key makes every score worthless.

## What it tests

| Test | Command | Cost | What it tells you |
|---|---|---|---|
| Review quality | `./eval run --set dev --runs 3` | about $12 per run of 30 screens, with `--yes` | Runs the agent's review on a test set with planted bugs. Scores plants found, must-find real issues found, precision and known non-issues flagged, and compares with your reference scores. Stops with `STOPPED (billing)` under the same billing rules as the agent. |
| Re-score | `./eval score results/<folder>` | free | Recomputes the scorecard after you rule the claims the answer key does not cover (`pending_claims.csv`). |
| Front end | `./eval frontend --recordings <folder> --truth <file>` | free | Runs the agent's frame picking, local masking and repeat filter on your original recordings and checks them against screens you picked by hand. Runs only on your computer, no model calls, no frames written to disk. |

Without `--yes`, `./eval run` only prints the estimate. `--resume results/<folder> --yes` continues a stopped run; finished parts are reused free.

**Rule for keeping a change:** run the dev set 3 times and keep the change only if no metric is worse than the reference.

## Build your own test set and key

1. **Screens (`sets/dev/`, `sets/heldout/`).** Run `./agent prepare` on your recordings and copy about 30 review-ready screens per set, with their `manifest.csv` and `capture_notes.md`. Dev is for tuning; held-out is a one-time test. Plant a handful of bugs: edit a copy of a screen (a wrong price, a typo, a mismatched label) and let it replace the original. These are agent inputs: no marker file here.
2. **Key (`key/`).**
   - `bug_key.csv`: one row per planted bug, with `plant_id` and `split` (`dev` or `heldout`).
   - `gold_labels.csv`: the real issues you know about, with `gold_id`, `kind` (must-find, unsure or known non-issue), `sure`, `scored_in` (which set).
   - `key_dev.txt`, `key_heldout.txt`: the same, written out as plain text for the matcher to read.
3. **Rulings (`rulings/`).** Start empty. After each run, rule the claims listed in `pending_claims.csv` (valid, not an issue or deliberate); the scorer carries your rulings to repeated claims in later runs.
4. **Reference (`reference/reference_scorecard.json`).** Run the unchanged agent 3 times and save its scorecard as the reference every change is compared with.
5. **Front-end truth.** A JSON file listing, for each hand-picked screen, the recording file name and the second, and any boxes you masked by hand; pass it with `--truth`. Keep it outside the repo if the file names hold personal details.

`scorer/evaluate.py` shows exactly which fields each file needs. Keep the three scorer prompts unchanged once you have reference scores, or scores stop being comparable.

## Folders

| Folder | What is in it |
|---|---|
| `sets/` | Your test screens (agent inputs). Not committed. |
| `key/`, `rulings/`, `reference/` | Your answer key, rulings and reference scores, each marked `.no-agent-access`. Not committed. |
| `scorer/` | `evaluate.py` and the three scorer prompts (split a report into claims, match claims to the key, carry rulings to repeated claims). |
| `frontend/` | `test.py`, the front-end test. |
| `results/` | One folder per test run. Not committed. |
