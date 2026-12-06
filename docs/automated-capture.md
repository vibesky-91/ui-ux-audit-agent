# Automated capture: let Claude drive the phone (optional, for developers)

The agent reviews screen recordings that a person makes. That stays the default. This page is for developers who would rather let Claude navigate the app and make the recording itself.

> **Privacy first.** To decide where to tap, the navigating model sees the live screen, **before** the agent's local masking runs. Anything on screen (phone number, name, email, address, payment details) goes to the model. Use a **test account with dummy details**, never a real customer's account or real personal data. If you cannot use a test account, record by hand as the README describes.

## How it fits

```text
Claude Code session (outside this folder)  --adb-->  phone or emulator  <--  screen recorder
                                                                                  |
                                                         new_user.mp4  -->  ./agent prepare --new new_user.mp4  -->  review as usual
```

Nothing in the agent changes. Automated capture only replaces the person holding the phone; its output is an ordinary recording.

## Android (recommended, about 15 minutes)

1. **Install Android's platform tools (`adb`).** With Homebrew: `brew install --cask android-platform-tools`. Without it: download "SDK Platform-Tools" from developer.android.com/tools/releases/platform-tools, unzip it, and add the folder to your PATH. Or use Android Studio, which also gives you an emulator.
2. **Connect the phone.** On the phone: Settings > About phone > tap "Build number" 7 times; then Settings > System > Developer options > turn on **USB debugging**. Plug it in, accept the prompt on the phone, and check:
   ```bash
   adb devices          # the phone should be listed as "device"
   ```
3. **Prepare the app.** Install the app from the store, and sign in with your test account if the journey does not start at sign-up. Fill in `config/app.json` and `context/app_brief.md` for the app as usual, and set the crop fractions in `config/prepare.json` for this phone.
4. **Start recording** (in its own terminal), with one of:
   - `scrcpy --record=new_user.mp4`: mirrors the phone to a window and records it, with no length limit. Install: `brew install scrcpy`, or a release from github.com/Genymobile/scrcpy.
   - `adb shell screenrecord /sdcard/new_user.mp4`: records on the phone, but stops after 3 minutes. Stop it with Ctrl+C and copy it over with `adb pull /sdcard/new_user.mp4 .`.
5. **Start a separate Claude Code session in another folder** (for example `~/capture`), not inside this repo. The agent's rules forbid opening recordings or controlling a device from this folder, and the recordings must stay out of the repo. Claude drives the phone with `adb` through its terminal:
   | To | Command |
   |---|---|
   | read the screen (text, buttons, positions) | `adb shell uiautomator dump /sdcard/ui.xml && adb pull /sdcard/ui.xml .` |
   | see the screen when the element list is not enough | `adb exec-out screencap -p > screen.png` |
   | tap, swipe | `adb shell input tap X Y`, `adb shell input swipe X1 Y1 X2 Y2 300` |
   | type (spaces as `%s`) | `adb shell input text "running%sshoes"` |
   | back, home | `adb shell input keyevent 4`, `adb shell input keyevent 3` |

   The element list is cheaper and more exact than a screenshot; prefer it. A mobile-automation MCP server can do the same job if you already use one.
6. **Paste the driver prompt** below into that session, with your app brief's journeys.
7. **Stop the recording** when Claude says it is done, then review it as usual from this folder:
   ```bash
   ./agent prepare --new ~/capture/new_user.mp4
   ```
   For a returning-user recording, run steps 4 to 7 again later with the same account and pass it as `--returning`.

## Driver prompt (paste into the capture session)

```text
You are capturing a screen recording of the <APP NAME> Android app for a UX review. The phone is connected over adb
and is being recorded. Use a test account only. Cover these journeys, in order:

<paste the "## Journeys" section of context/app_brief.md>

How to work:
- Read each screen with `adb shell uiautomator dump /sdcard/ui.xml && adb pull /sdcard/ui.xml .`; take a screenshot
  (`adb exec-out screencap -p > screen.png`) only when the element list does not tell you enough.
- Act with `adb shell input tap/swipe/text/keyevent`. After every action, wait until the screen has settled, then wait
  about 1.5 seconds more before the next action, so the recording holds each screen long enough to be kept.
- Move at the pace of a normal user. Visit each screen a journey needs once; scroll long pages slowly, one screen at a time.
- Where it helps the review and is harmless, also show states: an empty search, a wrong one-time code, a field left empty.

Stop and ask me before going on when:
- a one-time code, password, CAPTCHA or any verification is needed (I will type it or tell you),
- you reach any payment confirmation. Never confirm or complete a payment: stop on the payment screen,
- anything asks for real personal data.

Never, under any circumstances:
- delete the account or any data, cancel a subscription or an order, send a message, review or invite to anyone,
- change passwords, security, privacy or notification settings,
- accept terms on my behalf beyond what the sign-up journey needs.

Finish by logging out, then tell me which journeys you covered, which you could not, and why.
```

## iOS (heavier setup)

- **Real iPhone only.** App Store apps cannot be installed on the iOS Simulator.
- You need full Xcode, Appium with its XCUITest driver, and WebDriverAgent signed with an Apple developer account. The iPhone also needs developer mode on (Settings > Privacy & Security > Developer Mode).
- Claude then drives the phone through Appium (or a mobile-automation MCP server that supports iOS), with the same driver prompt and the same rules.
- Record with the iPhone's own screen recording (Control Centre), then AirDrop the file to the Mac and run `./agent prepare` on it.
- In `config/app.json`, set `"platform": "ios"` and the iPhone's screen size and scale (3 on most iPhones).

## Limits

- Secure screens (PIN pads, some payment sheets) record black, as they do by hand.
- Some apps detect automation or forbid it in their terms of use: check them first.
- Cost: every navigation step is a model call on top of the review. Covering 7 journeys might take 150 to 400 steps; this has not been measured.
- Coverage is only as good as the journeys in the brief. Watch the first run and refine the brief and the driver prompt.
