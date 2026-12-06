---
description: Review the app from screen recordings, end to end (asks before anything is spent)
argument-hint: --new <new-user recording> [--returning <returning-user recording>]
---
Recordings: $ARGUMENTS

Never open, read or copy the recording files yourself: they hold unmasked personal data. Only pass their paths to `./agent`.

1. Run `./agent prepare $ARGUMENTS` (free: cuts the recordings into screens, masks them and sets aside repeats on this computer; nothing goes to Claude). Show me how many frames were cut, what was masked, how many repeats were set aside, and the estimate for the next step. Tell me I can open `runs/<run>/repeats.html` to see every frame set aside; do not open the frames yourself.
2. Ask me two separate questions and wait for both answers: (a) do I want the privacy check, at the cost and time it printed (it looks for personal data the local masking missed); (b) OK to run the journey map at its cost. Then run the same command with `--yes` and `--privacy-check` if I said yes to (a), or `--skip-privacy-check` otherwise, in the background, and tell me when it finishes: screens per journey, what was left out, what it cost.
3. Run `./agent review <run folder>` without `--yes` (it only prints the estimate). Show me the estimate and ask for my OK. Wait. Then run it with `--yes` in the background; a review takes 5 to 40 minutes and a foreground command times out at 10. Check about once a minute and tell me when each stage finishes, in one line.
4. When it finishes, show the numbers it prints and offer `/approve <run folder>/review`.
If anything prints PAUSED or FAILED, tell me what was saved and the exact command to continue; do not continue without asking. Never add `--yes` or a higher `--max-usd` on your own.
