# UI/UX audit agent

An AI agent that audits the UI and UX of a mobile app (Android or iOS) and reports inconsistencies, bugs and experience gaps, each with evidence, severity and a recommendation. You approve every finding before anything is shared.

It works in one of two ways:
- **From screen recordings you make** (the default). For privacy, the recordings never leave your computer: personal data is masked locally before Claude sees any screen.
- **By running the app itself** (opt-in, for developers). Claude drives the app on a connected phone and records it. Because the navigating model sees the live, unmasked screen, use a test account: see [docs/automated-capture.md](docs/automated-capture.md).

It runs on [Claude Code](https://claude.com/claude-code): each step is an isolated `claude -p` call on your Claude plan (or, if you choose, your Anthropic API key).

## How it works

```mermaid
flowchart TB
    subgraph PREP["1 · Prepare: ./agent prepare"]
        direction LR
        A["<b>Record</b><br/>capture the app's journeys"] --> B["<b>Frames</b><br/>cut out each settled screen"] --> C["<b>Masking</b><br/>hide personal data locally"] --> D["<b>Repeat filter</b><br/>set aside repeated screens"] --> E["<b>Journey map</b><br/>sort screens into journeys"]
    end
    subgraph REV["2 · Review: ./agent review"]
        direction LR
        F["<b>Screen cards</b><br/>transcribe every screen"] --> G["<b>Code checks</b><br/>measure contrast and touch size"] --> H["<b>Four reviewers</b><br/>UI, copy, flow, whole app"] --> I["<b>Checker</b><br/>keep only evidenced findings"] --> J["<b>Report</b><br/>merge, rank, you approve"]
    end
    PREP --> REV
```

Each agent has a folder in `agents/` with its prompt or code and an `AGENT.md` explaining its job, inputs, outputs and model. Python runs the agents in a fixed order; the model never decides the order. Each model call is an isolated `claude -p` call with no tools, no settings, no CLAUDE.md and an empty working folder, so an agent sees only what the code hands it. Above 30 screens the reviewers and checker work journey by journey, plus one pass across journeys.

## Results

Measured on the version this agent was generalised from, reviewing a real Android app with Claude Opus 5.5 for every model step. The generic prompts differ from it in wording only and have not been re-scored.

**Precision against plain prompts.** The test set was 30 screens with 7 planted bugs, a blind answer key of 14 real issues and 4 known non-issues. Precision is the share of findings that were real problems. The baselines are a single plain review prompt, and the same prompt with the review rubric added.

| Set | System | Precision | Planted bugs found (of 7) | Real issues found (of 14) | Known non-issues flagged (of 4) |
|---|---|---|---|---|---|
| Dev | **This agent** (mean of 3 runs) | **82.1%** | 6.0 | 9.0 | **0** |
| Dev | Plain prompt (3 runs) | 71.8% | 6.3 | 10.0 | 1 |
| Dev | Plain prompt + rubric (3 runs) | 66.9% | 5.7 | 9.0 | 1 |
| Held-out | **This agent** (mean of 3 runs) | **84.8%** | **7.0** | 9.0 | 0 |
| Held-out | Plain prompt (1 run) | 71.4% | 6 | 8 | not scored |
| Held-out | Plain prompt + rubric (1 run) | 78.2% | 5 | 10 | not scored |

Between 82% and 85% of the agent's findings were real, against 67% to 78% for the plain prompts, and it flagged none of the known non-issues. It found all 7 held-out planted bugs in each of its 3 runs.

**Full review.** On all 323 screens of the app, 203 findings reached the product owner after merging. They approved **177 (87%)**, marked 9 as deliberate product choices and 17 as not an issue. 27 approved findings were High and none Critical.

## UI/UX principles behind the review

`context/review_rubric.md` is the background every reviewer and the checker read: the design principles a finding must cite, 21 checks, evidence rules and a severity policy. It is adapted from Elia Alberti's [ux-audit skill](https://github.com/EliaAlberti/ux-audit-skill): its evidence rules and 16 checks are kept, 5 checks for bugs are added, and 6 of its 12 frameworks are cited.

**Design principles cited in findings.** A High or Very high finding must name the principle it breaks.

| Principle | What the agent uses it for |
|---|---|
| [Nielsen's 10 usability heuristics](https://www.nngroup.com/articles/ten-usability-heuristics/) | The default citation: visibility of status, match with the real world, user control, consistency and standards, error prevention, recognition over recall, flexibility, minimalist design, error recovery, help |
| WCAG 2.1 (what static screens can show) | 1.4.1 colour is not the only signal, 1.4.3 text contrast, 1.4.11 contrast of controls, 3.2.3 and 3.2.4 consistent navigation and naming, 3.3.1 to 3.3.3 error identification, labels and suggestions |
| Touch-target size | Android 48 dp, iOS 44 pt, and WCAG 2.2 SC 2.5.8 (24 px); measured in code from the device in `config/app.json`, never by eye |
| Content design heuristics | Front-load the point, plain language, verb-first labels, scannable text, one term per concept, errors that help, honest microcopy, tone that fits the moment, every word earns its place, text that can be translated |
| Fitts's law | Size and reach of the main calls to action |
| Hick's law | How many choices a screen asks the user to weigh |
| Jakob's law | Following conventions users know from other apps |
| Peak-end rule | The worst moment and the last screen of each journey |
| Fogg behaviour model (B = MAP) | Journeys where the user pays: is the prompt, the ability or the motivation why they stop |
| Gestalt principles | Proximity, similarity and common region: does visual grouping match what belongs together |

**Four review lenses.** The reviewers work in parallel and cannot see each other's findings.
- **UI:** visual design and layout. This covers the same component drawn differently, overlap and clipping, misalignment, competing primary actions, things that look tappable but are not, and form layout.
- **Communication:** every word on screen. This covers typos, one concept with several names, the same fact shown differently, internal wording leaking to users, and errors with no cause or remedy.
- **Flow:** the brief's journeys in order. This covers dead ends, missing states, no sense of position in multi-step flows, having to remember earlier screens, money moments without reassurance, and the brief's product rules.
- **Whole app:** everything the other three might miss between them, plus patterns that only show when journeys are compared.

**The 21 checks.** Every finding is tagged with one check, or with `NEW-<name>` when none fits.

| Area | Checks |
|---|---|
| Visual consistency and layout | Pattern drift (one component, several looks), flat hierarchy, layout break (overlap, clipping, truncation, misalignment) |
| Accessibility | Contrast failure and touch target, both measured in code |
| Interaction | Unclear or competing calls to action, overload (no progressive disclosure), fake affordance, form friction (placeholder as label, no inline validation) |
| Content | Copy error, term drift (one concept, several names), jargon leak, vague error |
| Flow and states | Dead end, state gap (missing empty, loading, error or success state), progress blindness, recall tax (must remember an earlier screen), slow state |
| Trust and ethics | Trust gap (money or personal data with no reassurance), dark pattern (false urgency, confirmshaming, hidden renewal, hard exit; always double-checked, never above "likely") |
| Data | Data mismatch: the same price, limit or count shown differently |

**Evidence before opinion.**
- A finding points at something visible on a named screen, with its box. Behaviour that static screens cannot show, such as focus order, screen readers, animation or tap response, is listed as "not assessable" and never guessed.
- Contrast ratios and sizes come from code, never from the model's eye.
- One issue across several screens is one finding.
- A screen that was not recorded is "not captured", never "missing".
- Masked areas and system or third-party screens are not the app's UI.
- "8 strong findings beat 25 padded ones", and every review also reports 2 to 5 strengths.
- The checker asks three yes-or-no questions of every finding: is the evidence visible, is it a real problem rather than a convention or a deliberate choice, and is the severity right? Findings that fail are dropped or downgraded.

## Set up once (about 10 minutes)

1. Install Claude Code (the VS Code extension or the `claude` command) and log in once: run `claude` in a terminal, then `/login`, with your Claude plan.
2. Check Python: the text-recognition package needs Python 3.10, 3.11 or 3.12. Run `python3 --version`. If it shows 3.9 or 3.13 and later, install 3.12 from python.org (or `brew install python@3.12` on a Mac) and use `python3.12` instead of `python3` in the next step.
3. Open this folder in a terminal and install the packages:
   ```bash
   python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
   ```
   The video and text-recognition packages take a few hundred MB.
4. Put the names to mask in `config/private_names.txt` (create it; it is never committed), one per line: your full name, your profile name, anyone else who appears. Each part of a name with 4 or more letters is also masked on its own (a greeting such as "Hi Sam"); list shorter nicknames on their own line.
5. Check the setup (free), then once the tiny login-and-isolation probe (well under $0.01):
   ```bash
   ./agent check-setup
   ./agent check-setup --probe
   ```

## Describe your app

Three files tell the agent which app it is reviewing. The repo ships them filled in for **Example Shop**, a fictional shopping app; replace them with yours.

1. **`config/app.json`**: the app's name, `platform` (`android` or `ios`), what to call its user in reports (`shopper`, `learner`, `rider`...), the phone you record on (`width_px`, `height_px` and `scale`: device pixels per dp on Android, for example 2.625 on a 420 dpi phone; 3 on most iPhones), the currency symbols on its price screens, and `third_party_ui`: short names of screens it hands over to that are not its own (for example `"Google sign-in"`), which are never reviewed.
2. **`context/app_brief.md`**: what the app is, its journeys (numbered `1. Name: steps. Goal: ...`; up to 99), product rules from the product owner, and scope rules (what is off-limits). The journeys decide how screens are grouped and reviewed; the product rules are checked by the flow reviewer.
3. **`config/prepare.json`**: `crop_top_fraction` and `crop_bottom_fraction`, the share of your phone's screen height taken by the status bar and the gesture bar or home indicator (they are cropped away). Example: 150 px and 84 px of a 2400 px screen gives 0.0625 and 0.035.

The platform sets the touch-target minimum (48 dp on Android, 44 pt on iOS) and what counts as system UI. Every prompt reads the app's name, platform and user from `config/app.json`, so nothing else needs editing.

## Record the app

Make one or two screen recordings on the phone, covering the journeys in your brief. Portrait recordings only.
- **New user:** from a fresh install through sign-up and the first uses.
- **Returning user** (optional): the same account later, through the remaining journeys, and log out last.

Move through the app at a normal pace and pause a second on each screen you want reviewed. A payment can be a real purchase; the screens of the payment app or gateway themselves are not reviewed, only how the app hands over and what it shows after. Do not delete the account: the agent drops account-deletion screens. Phones block recording of some secure screens (PIN pads, some payment sheets); they come out black and are left out. Nothing needs renaming.

To try the whole flow first, record a minute of any app and run it with `--dry-run` (below): it costs nothing.

Developers can let Claude drive the phone and make the recording instead: see [docs/automated-capture.md](docs/automated-capture.md) (opt-in; use a test account, because the navigating model sees unmasked screens).

## Run a review

```bash
./agent prepare --new ~/Movies/new_user.mp4 --returning ~/Movies/returning_user.mp4
```
This is free and runs only on your computer. It cuts and masks the screens into `runs/rec_<id>/frames/`, sets aside the frames that repeat an earlier frame of the same recording, and prints how many frames were cut, what was masked, how many repeats were set aside, and the cost of the next step. `runs/rec_<id>/repeats.html` shows every frame set aside beside the frame it repeats.

A frame counts as a repeat only when its text and layout are the same as an earlier frame's and nothing but a playing video, animated artwork, a progress bar or a timer changed. The two recordings are never compared with each other, so each keeps its own copy of a screen.

```bash
./agent prepare --new ~/Movies/new_user.mp4 --returning ~/Movies/returning_user.mp4 --yes
```
First it checks the login that will pay (see Billing below). Then it asks whether to run the privacy check, showing its cost and time; to answer in advance, add `--privacy-check` or `--skip-privacy-check`. Then the journey map runs on the frames that are not repeats; together they cost about $0.02 per frame. If you skip the privacy check, the screens carry local masking only, and the review report, the approval page and the published report say so. The review-ready screens land in `runs/rec_<id>/screens/`.

```bash
./agent review runs/rec_<id>
./agent review runs/rec_<id> --yes
```
The first command prints the estimate; the second runs the review, for about $0.45 to $0.55 per screen. The report goes to `runs/rec_<id>/review/report.md`.

```bash
./agent approve runs/rec_<id>/review
./agent publish runs/rec_<id>/review --approvals ~/Downloads/approvals.json
```
The approval page opens in your browser. Mark each finding Valid, Deliberate or Not an issue, adjust its type, add notes, and download `approvals.json`. Publishing writes `published/approved_report.md`, an HTML version, `jira_import.csv` and `decisions.csv`. Your "Deliberate" and "Not an issue" rulings, with your notes, are the best source of new rules for `context/review_rubric.md`.

From the Claude Code chat, `/review-recording --new <file> --returning <file>` does all of this and asks before anything is spent. `/approve` and `/publish` do the last two steps.

To try every step without spending, add `--dry-run` to `prepare` and `review`. Dry runs produce placeholder output, marked DRY RUN.

## Commands

| Command | Cost | What it does |
|---|---|---|
| `./agent check-setup [--probe]` | free (probe well under $0.01) | Python, packages, `claude` CLI, agent files, names list, and which login pays; the probe proves login and isolation |
| `./agent prepare --new V [--returning V] [--yes] [--privacy-check \| --skip-privacy-check] [--max-usd N] [--dry-run]` | free; about $0.02 per screen with `--yes` | recordings to masked screens, optional privacy check, journey map |
| `./agent estimate <run folder>` | free | review cost by stage |
| `./agent review <run folder> [--yes] [--max-usd N] [--dry-run]` | about $0.45 to $0.55 per screen with `--yes` | the review agents |
| `./agent approve <run folder>` | free | approval page |
| `./agent publish <run folder> [--approvals FILE] [--hide-notes]` | free | approved report, HTML, Jira CSV, decisions |
| `./agent merge <run folder> [--yes]` | about $1 to $3 with `--yes` | merges duplicates across batches of a long review |

Every paid step prints its estimate first and runs only with `--yes`. Before each call it holds that call's expected cost against a budget (default: the high estimate plus 20%) and pauses instead of passing it. It also pauses at your Claude plan's usage limit. Run the same command again to resume: finished steps are reused free.

## Billing: your Claude plan, or your API key on purpose

What pays is the login Claude Code uses. Claude Code prefers a cloud provider (Bedrock, Vertex, Foundry), `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_API_KEY`, a key helper script, another server (`ANTHROPIC_BASE_URL`) or a Console profile over your Claude plan login, and each of those bills elsewhere.

- **Default: Claude plan only.** The agent removes those settings from its own calls, then asks `claude auth status` (free) which login is left. Paid commands stop with `STOPPED (billing)` and the fix unless it is your Claude plan: a `/login` with the Claude account that has the subscription, or a plan token from `claude setup-token`. Nothing is spent when it stops.
- **API mode: pay per token with an Anthropic API key.** Add `--allow-api-billing` to a paid command, or set `APP_REVIEW_BILLING=api` in your shell. The agent then keeps `ANTHROPIC_API_KEY` (or your Console login) for its calls, and prints a `BILLING:` line saying the cost goes to your API account. Cloud providers and other servers stay blocked. The estimates are API prices, so in this mode they are what you pay.

On a Claude plan, the dollar figures are Claude Code's API-price estimates; they measure how much of your plan's usage a run takes.

## Privacy

- The recordings never leave your computer. Frames are cut and masked in memory; only masked screens are written to disk or sent to Claude.
- Local masking covers phone numbers, the names in `config/private_names.txt`, one-time codes, payment, order and transaction IDs, payment handles such as UPI IDs, and emails. Turn a kind off in `config/prepare.json`. It does not cover a profile photo, date of birth or address.
- The repeat filter reads only the masked frames. Frames it sets aside are never sent to Claude.
- Claude's privacy check (agent 03) covers anything local masking missed. It is optional: `prepare --yes` asks each run. If you skip it, whatever local masking missed goes to every later agent and into the screens, the report and the Jira file.
- Recording file names are not written into any output. `runs/`, recordings and `config/private_names.txt` are ignored by Git: never commit them.

## Test changes with the eval

`eval/` is a scorer for this agent: run the agent on a set of screens with known problems (planted bugs and a list of issues it must find) and compare the findings with your answer key, so a prompt change can be measured instead of guessed. It ships without an answer key: build your own for your app, as `eval/README.md` explains. The agent refuses to read any folder marked `.no-agent-access`, where the answer key lives. Never put answer-key knowledge into the prompts: tuning on the answer key makes every score worthless.

## Folders

| Folder | What is in it |
|---|---|
| `agents/` | One folder per agent: prompt or code, and `AGENT.md` |
| `config/` | `app.json` (the app under review), `stages.json` (model and effort per agent), `prepare.json` (frames, cropping, masking and the repeat filter), `private_names.txt` (names to mask; you create it, never committed) |
| `context/` | `app_brief.md` and `review_rubric.md`: the background every agent reads; each run adds its capture notes |
| `engine/` | Commands, preparation, review order, isolated calls, estimate, approval page, publishing, dry run, app settings |
| `eval/` | The scorer and front-end test (bring your own answer key) |
| `runs/` | One folder per set of recordings: `frames/`, `repeats.html`, `screens/`, `review/` (never committed) |

## Limits

- Portrait phone recordings only. A recording shaped unlike the device in `config/app.json` is stretched, and touch-size checks will be off.
- Where the screen never settles (video playing, auto-rotating banners), a frame is kept every 4 s; the repeat filter and the journey map set aside the ones that show nothing new.
- Local text recognition misses some text (stylised fonts, text over images, other scripts). The privacy check is the safety net; for the repeat filter, check `repeats.html`.
- A journey with more than 22 screens is reviewed in parts, so a problem that spans two parts of the same journey can be missed.
- Above about 100 screens the synthesiser works in batches, so two findings about the same problem can reach the approval page; `./agent merge` combines them.
- Cost and time grow with the screen count: about $200 and 3 hours for 400 screens, plus several hundred findings to approve.

## Troubleshooting

- `PAUSED: your Claude plan usage limit was reached`: finished steps are saved. Run the same command again after the limit resets.
- `PAUSED: spent ... of the ... budget`: run the same command with `--max-usd <higher>`.
- `STOPPED (billing): ...`: the login would bill somewhere you did not choose. The message names the cause and the fix; `claude auth status --text` shows the login. Nothing was spent.
- `screens not ready: ... size ..., expected ...`: the screens were made with a different device in `config/app.json`; run `prepare` again.
- `config/app.json is missing ...`: fill in the field it names.
- `PRIVACY STOP`: an input comes from a protected folder (for example the eval's answer key). Use your own recordings or screens.
- `permission denied: ./agent`: run `chmod +x agent` once.
- `claude CLI not found`: install Claude Code, open a new terminal, run `claude` once and log in.

## License

MIT: see `LICENSE`.
