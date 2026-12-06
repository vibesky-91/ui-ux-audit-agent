# Agent 01: Frames (code, no model)

**Job.** Cut each screen recording into the distinct screens a person would screenshot.

**How.** The video is sampled 5 times a second and compared frame to frame on a coarse grid. A screen that has stayed still for 0.6 s is kept once (the settled state after a tap, a transition or a scroll). Where the screen never settles, such as a video playing in the player, one frame is kept every 4 s. A frame matching a screen already kept from the same recording is skipped; a new toast, sheet, message or toggle state is kept. Black frames are skipped. The repeat filter (agent 02b) then sets aside kept frames that show nothing new, such as a video that has only moved on.

**Then.** Each kept frame is cropped (status bar and gesture bar) and scaled to 773 px wide and as tall as the device in `config/app.json` after cropping, the size the code checks expect.

**Reads.** The recording file. **Writes.** Nothing by itself: frames stay in memory and go straight to masking.

**Settings.** `config/prepare.json`: `sample_fps`, `stable_seconds`, `still_fraction`, `fallback_every_seconds`, `duplicate_fraction`, `blank_std`, and the crop fractions: the share of the screen height taken by the status bar (top) and the gesture bar or home indicator (bottom) on your phone. Example: 150 px and 84 px of a 2400 px screen gives 0.0625 and 0.035.
