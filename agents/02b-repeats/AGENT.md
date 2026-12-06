# Agent 02b: Repeat filter (code, no model)

**Job.** Set aside frames that repeat an earlier frame of the same recording, before anything is sent to Claude, so no one pays for or approves the same screen twice.

**How.** Local text recognition reads each masked frame. A frame is a repeat of an earlier kept frame from the same recording only when all three hold:
- **Same text.** Every word read with confidence on either frame is also on the other. Clocks and timers (12:40, -03:05, 00:12 / 45:00) are ignored. A new or changed word, number, percentage, price, balance, badge, toast or error keeps the frame.
- **Same layout.** Each of those words sits in the same place. A scroll moves them, so a scrolled frame is never a repeat here; the journey map (agent 04) judges small scrolls.
- **Only media changed.** Every patch that differs (in colour, not only brightness) is a large block that changed unevenly, as a new video frame or other artwork does, with the same text on it if any (a playing video, a trailer, animated artwork behind an unchanged title); or a thin line with no text on it (a progress or seek bar moving on); or an ignored timer. Any other change keeps the frame: an icon, a toggle, a play/pause button, a button turning grey, a selection outline or fill, a badge, a tab indicator moving.

The first frame of each screen state is kept; later ones point to it. Frames of different recordings are never compared, so each recording (for example a new user and a returning user) keeps their own copy of a screen. When in doubt, the frame is kept.

**Reads.** The masked frames in `runs/<run>/frames/`, on your Mac; nothing is sent anywhere. **Writes.** `runs/<run>/repeats.json` (each repeat and the frame it repeats) and `runs/<run>/repeats.html`, a page showing every frame left out beside the frame it repeats. After the journey map, the page also shows the frames that agent 04 left out.

**Settings.** `config/prepare.json` → `repeats`: `on` (false turns the filter off), `text_confidence` (0.8), `position_tolerance` (0.004 of the screen height, about 6 px), `cell_threshold` (colour change that counts as a changed patch), `media_min_area` (0.03: a media block covers at least 3% of the screen) and `media_min_density` (0.4). Changing a setting reads every frame again (about 1 s each, free); the privacy check and the journey map then pay only for frames they have not seen.

**Known limits.** Text recognition misses some text (stylised fonts, text on images), so a change only in such text looks like artwork changing; an icon that changes inside a playing video or artwork counts as part of it. A smooth, even animation (a fade) counts as a UI change, so such frames are kept for the journey map to judge. Nothing is deleted: every frame set aside is on `repeats.html`, and the eval folder's `./eval frontend` reports whether any hand-picked screen was set aside.
