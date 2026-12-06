# Rules for Claude Code in the eval folder

This folder tests the agent in the folder above (`..`). Never read, search, quote or summarise `key/`, `rulings/` or `reference/`, and never copy anything from this folder into the agent's `agents/` or `context/`: tuning the agent with answer-key knowledge makes every test result worthless. Never open the original recordings (they hold unmasked personal data); pass their folder to `./eval frontend` only.

`./eval run ... --yes` is paid: run it without `--yes` first, show the estimate, and wait for an explicit OK. It stops with `STOPPED (billing)` unless Claude Code is logged in with the user's Claude plan; never add `--allow-api-billing`. Rulings in `pending_claims.csv` are the user's: write only what the user says. Long runs go in the background; check about once a minute.
