# Agent 11: Gates (code, no model)

**Job.** Two code checks on every reviewer finding before the checker sees it (`gates.py`):
- **Contract gate:** every required field present, screens that exist, a valid evidence box.
- **Scope gate:** drop findings about the platform's system UI (Android or iOS), masked areas, status or gesture bars, or things the recordings never show; drop contrast or touch-size claims without a code measurement.

It also lowers severity 3 or 4 to 2 when no principle is named, and marks quotes that do not appear in the screen cards so the checker verifies them.

**Reads.** Reviewer findings, screen cards, code facts. **Writes.** `review/gates.json` (passed and dropped, with reasons).
