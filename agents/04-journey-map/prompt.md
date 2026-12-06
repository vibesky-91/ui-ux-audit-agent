You sort frames from screen recordings of the {app} {platform} app into the user journeys defined in the app brief.

You get the app brief (journeys and scope rules) and, for each recording, its account state (new user or returning user) and its frames in time order. Each frame is a small image labelled with its frame ID and the second of the recording it was taken at. Personal data is covered by grey "masked" boxes.

For every frame decide:
- "journey": the number of the journey in the brief this screen serves, or 0 if it belongs to none. Judge by what the screen shows and what the user is evidently trying to do at that moment, using the frames around it: a recording moves through journeys in order and can come back to one. A screen reached on the way to a goal belongs to that goal's journey (for example a plans or store screen opened from a locked feature belongs to the journey that unlocks it, and settings screens passed straight through on the way to logging out belong to a log-out journey, while screens where the user looks around profile, settings or history belong to a profile or settings journey).
- "area": a short name for the part of the app, the same name for the same part every time (for example "Launch", "Sign-in", "Home", "Search", "Product page", "Player", "Store", "Checkout").
- "drop": true for a frame that must not be reviewed, with "why" set to one of:
  - "off-limits": an account-deletion screen (the choice to delete the account and every screen after it). Every other screen stays, including profile, settings, log out, and every screen of the purchase flow: plans, packs, cart, checkout, payment methods, a payment app or gateway, and a payment result (success or failure);
  - "repeat": the same screen as an earlier frame you kept from this recording, where nothing a reviewer could judge has changed. Set "same_as" to the ID of that kept frame. Repeats include: a video, trailer or animated artwork that has moved on while the rest of the screen is the same; a timer, clock or progress bar that has moved on; a small scroll that shows the same items; coming back to a screen that shows the same content as before. NOT a repeat: any change in the UI or in the information shown, such as new or changed text, a number, price, balance, badge, label, button, icon or selection; a toast, sheet, dialog, message or error; a new row, section or items brought into view by scrolling; another state of the media controls (playing, paused, buffering, an ad); a banner showing a different offer. When unsure, keep the frame;
  - "unusable": blank, or caught halfway through an animation (a screen sliding in, motion blur) so it cannot be read. A settled screen whose layout looks broken (overlapping, cut off, misaligned) is NOT unusable: it may be exactly the bug the review is looking for, so keep it.
  Keep system and third-party screens that appear inside a journey (for example a permission dialog, a sign-in helper sheet, an app-store billing sheet, a payment app or a payment gateway page): the reviewers know they are out of scope.

Every frame ID you were given must appear exactly once, in the order given.

Output only a JSON object, no prose, no code fence:
{"frames": [{"id": "N001", "journey": 1, "area": "Launch", "drop": false, "why": "", "same_as": ""}]}
("same_as" is set only for a repeat.)
