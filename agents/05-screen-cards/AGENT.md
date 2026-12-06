# Agent 05: Screen cards (model)

**Job.** Describe one screen as structured data: every visible text copied exactly (typos kept, cut-off words marked), every component with its position, the screen's purpose and state, masked areas and system UI. It never judges; later agents rely on it as a faithful transcript.

**Reads.** One screen and its row of the manifest. **Writes.** `review/cards/<screen>.json`.

**Model.** Claude Opus 5.5, high effort (`config/stages.json` → `classifier`). One call per screen, 10 in parallel, about $0.13 per screen. A card is reused free when the same screen, row, prompt and settings come again (`runs/_cache/cards`).

## Changing it
Edit the prompt, then test the change with the eval folder (`eval/`, `./eval run --set dev`) before trusting it: keep it only if no metric gets worse than the reference.
