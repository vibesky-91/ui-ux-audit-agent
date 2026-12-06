---
description: Open the approval page for a review (free)
argument-hint: <review folder, e.g. runs/rec_1a2b3c4d/review>
---
Run `./agent approve $ARGUMENTS`. It opens the approval page in my browser.

Then tell me in three short lines: rule each finding as Valid, Deliberate or Not an issue (change the type if needed, add a note); press "Download approvals.json"; then run `/publish $ARGUMENTS --approvals ~/Downloads/approvals.json` (if the browser saved it as "approvals (1).json", use that name in quotes: `--approvals ~/Downloads/"approvals (1).json"`).
Do not rule findings for me and do not edit approvals.json yourself.
