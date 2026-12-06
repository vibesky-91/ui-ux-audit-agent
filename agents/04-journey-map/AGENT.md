# Agent 04: Journey map (model)

**Job.** Put each screen into one of the journeys in the app brief, name its area of the app, and drop screens that must not be reviewed: account-deletion screens (the only off-limits area), repeats of a kept screen, and frames caught mid-animation. Profile, settings, log-out and payment screens are kept; third-party payment screens (an app-store billing sheet, a payment app, a gateway page) stay in their journey and the reviewers know they are out of scope. A settled screen that looks broken is kept: it may be the bug.

**Repeats.** It sees only the frames the free repeat filter (agent 02b) let through, and drops what that filter cannot judge: a small scroll showing the same items, a video frame with subtitles, a return to a screen showing the same content. A repeat must name the kept frame it repeats (`same_as`); one that does not is kept. Any change in the UI or the information shown (text, number, price, button, icon, selection, toast, a new row, another media state, a banner with a different offer) is not a repeat.

**Reads.** The app brief and small thumbnails of the masked screens, one call per recording, in time order with their seconds. A recording with more than 250 frames is sent in consecutive parts; each later part is told the journey and area names used so far, and a repeat can then only point to a frame of its own part. **Writes.** `runs/<run>/journeys.json`; then code gives the kept screens their IDs (J1-01...) in journey and time order and writes `screens/manifest.csv` and `screens/capture_notes.md`.

**Model.** Claude Opus 5.5, medium effort (`config/stages.json` → `journeys`). About $0.07 for a short recording, growing by roughly $0.004 per screen.

## Changing it
Edit the prompt, run `./agent prepare ... --yes` on a recording you know, and check the result by eye: `frames/` (masks), `repeats.html` (every frame left out, beside the frame it repeats) and `journeys.json` (journeys and drops). The eval folder's `./eval frontend` covers agents 01, 02 and 02b only; there is no automated test for this agent yet.
