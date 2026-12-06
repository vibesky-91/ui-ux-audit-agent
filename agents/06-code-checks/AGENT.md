# Agent 06: Code checks (code, no model)

**Job.** Measure what a model should not guess: text contrast (WCAG ratio) inside each text box, touch-target sizes of buttons and chips, prices and repeated labels across screens, cut-off text. It records facts, never verdicts.

**Reads.** The screen cards and the screens. **Writes.** `review/code_facts.json`.

**Why.** The gates drop any contrast or touch-size finding that does not cite one of these measurements.

**Assumes.** Screens scaled to 773 px wide from the device in `config/app.json`; its `scale` sets how many scaled px make 1 dp (Android) or 1 pt (iOS), worked out in `engine/app_config.py`.
