---
description: Publish approved findings as a report, an HTML page and a Jira CSV (free)
argument-hint: <review folder> [--approvals ~/Downloads/approvals.json]
---
Run `./agent publish $ARGUMENTS`. It checks that an approvals file belongs to this review before using it and keeps the previous rulings as `approvals.previous.json`. If no `--approvals` was given and a newer `~/Downloads/approvals.json` exists, ask me whether to use it.

Then list the four files it wrote, the tally (valid, deliberate, not an issue, not decided), and offer to open `approved_report.html`.
