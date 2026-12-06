# Agent 03: Privacy check (model)

**Job.** Look at every masked screen and report any phone number, person's name, one-time code, payment, order or payment-handle ID, or email that is still readable. Code then covers each reported box.

**Optional.** `./agent prepare --yes` asks each run whether to run it, with its cost and time (about $0.014 per frame; 4 calls of 20 frames at a time, so about 10 s per 80 frames). `--privacy-check` or `--skip-privacy-check` answers in advance. When skipped, the screens carry local masking only, and the review report, the approval page and the published report say so.

**Reads.** The masked screens that the repeat filter let through, 20 per call. Frames set aside as repeats are never sent to Claude, so they are never privacy-checked; they stay on your Mac with local masking only. **Writes.** `runs/<run>/privacy.json` (counts only), each frame's result in `privacy_frames.json` (so a retry, or a change in which frames go on, pays only for new frames) and updated masks in `frames/` and `frames.json`. The model is told never to write the personal data itself, and its raw reply is not saved.

**Model.** Claude Opus 5.5, medium effort (`config/stages.json` → `privacy`). About $0.25 to $0.30 per 20 screens.

**Why it matters, and its limit.** It catches what local text recognition missed. It is also the first call to see a screen, so anything local masking missed reaches this one call before being covered.

## Changing it
Edit the prompt, run `./agent prepare ... --yes` on a recording you know, and check the masks by eye in `frames/`. The eval folder's `./eval frontend` covers agents 01, 02 and 02b only; there is no automated test for this agent yet.
