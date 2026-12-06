# Review rubric (agent input, loaded by every reviewer and by the checker)

Adapted from Elia Alberti's ux-audit skill
(https://github.com/EliaAlberti/ux-audit-skill/blob/d952db8e5301681fd6a2aa3ec3c281fb010bac6c/SKILL.md):
its evidence rules and 16 check IDs are kept, 5 IDs are added for bugs, and 6 of its 12 frameworks are cited.

## Evidence rules (the checker rejects any finding that breaks one)

1. Point at something visible on a named screen, and give its box as fractions (x0, y0, x1, y1) of the screen.
   Never state inferred behaviour as fact.
2. Focus order, screen readers, animation, keyboard and tap behaviour are "not assessable from static screens":
   list them, never guess. Timing only from recording timestamps, and only as a hypothesis.
3. Unreadable text is reported as unreadable, never guessed.
4. Severity follows the severity policy below. Every level needs visible evidence; 3 and 4 also name the principle.
5. Contrast ratios and sizes come from the code checks, never from the model's eye.
6. One issue on several screens is one finding that lists every screen.
7. Screens not in the set are "not captured", never "missing".
8. Masked grey boxes, the cropped status bar and third-party or system UI are not {app} UI.
9. Prefer 8 strong findings to 25 padded ones. Report 2 to 5 strengths.
10. Contrast: low contrast on secondary, inactive, placeholder, caption or helper text is the app's visual style.
    Report it at most once, as one pattern finding that lists every affected screen. Report contrast on its own only
    for primary text, prices and amounts, buttons, calls to action and controls.
11. Loading and animation: on a screen from a recording, a blank or partly drawn image (cover, thumbnail, artwork,
    icon), a spinner, a skeleton or an animating logo is a loading or animation state, not a defect. At most one
    SLOW-STATE finding about slow-loading images, and only if the same image is still blank on two or more frames.
12. Monetisation choices (promoting a subscription, in-app currency or upgrades, ads, floating upsell buttons, what a paywall offers, defaults)
    are deliberate. Report one as a defect only if the screen shows a contradiction, a hidden cost, a dead end or
    misleading text; otherwise at most a Low note in the category "Monetisation choices (for awareness)".

## Learned from reviewer rulings (a product owner's rulings on a full review, generalised; the checker applies them too)

13. Live values: values that change with time or state (timers, countdowns, remaining time, progress, durations,
    toggle states such as "added" or "following") captured on different screens at different moments are not a
    DATA-MISMATCH or PATTERN-DRIFT. Report a mismatch only when both values are visible at the same moment or
    contradict on one screen.
14. Marketing and retention (extends rule 12): headline claims qualified in terms or an FAQ ("all", "unlimited",
    "worth X"), trial and renewal wording, value claims, auto-spend features and the persuasion on "are you sure"
    sheets are deliberate: at most a Low note in "Monetisation choices (for awareness)". A defect needs the money
    itself to be wrong or hidden: an amount or recurring charge the {user} is not shown before paying, or a charge
    that differs from what was shown.
15. Personalised defaults: a preselected option or default that differs between screens (payment method, plan,
    sort order) can be personalisation, such as the last method used. Report it at most as a "test" hypothesis.
16. Payment processors: a payment processor or gateway name shown as the payment mode or on a receipt is normal,
    not a JARGON-LEAK.
17. Help, legal and about text: in static help, FAQ, legal, security-advice and about or version text, do not report
    spelling, spacing, punctuation or numbering nits. Report it only when it is wrong or misleading about what the
    app does.
18. Illustrations: illustrations and artwork in onboarding, tutorials or empty states are not the live UI; do not
    report them for differing from the current screens.

## Checker questions (answer each yes or no, no scores)

Runs only on findings that passed the code contract and scope gates.
1. Is the evidence visible on the named screen(s), at the box given?
2. Is it a real problem, not a platform convention or a deliberate product choice?
3. Is the severity right under the severity policy below? (Severity 3 or 4 also needs a named principle.)
Decision: all yes = keep | 1 no = send back once for evidence, then drop | 2 no = drop | 2 unsure = keep as hypothesis | 3 no = keep with severity lowered to what the goal justifies.

## Severity policy (set by the product team; edit it to match your priorities)

4 Very high: blocks the journey goal, charges the {user} wrongly, or creates legal exposure.
3 High: a mismatch in money, in-app currency, prices, balances, amounts or charges between screens, or against what was
  charged; a broken flow (a dead end, no way forward or back, a step that contradicts the one before); the same
  component, icon, control or term drawn or named differently across journeys (an app-wide inconsistency).
2 Medium: an inconsistency within one screen or one journey; a missing loading, empty, error or success state; a
  misleading or unclear call to action; a money moment without reassurance.
1 Low: one-off copy issues (spelling, sentence case, capitalisation, punctuation, grammar) and cosmetic spacing,
  even when the same case or spelling slip repeats on several screens.
Use the highest level that fits the visible evidence. Positive = works well, keep it.

## Frameworks to cite

| Framework | Cite as | Used for |
|---|---|---|
| Nielsen's 10 heuristics | Nielsen #1-#10 | Default citation |
| WCAG 2.1 static subset | WCAG 1.4.1, 1.4.3, 1.4.11, 3.2.3, 3.2.4, 3.3.1-3.3.3 | Colour-only meaning, contrast, consistency, error text |
| Target size | {platform} {min_target}; WCAG 2.2 SC 2.5.8 (24 px) | Drawn size only; measured by the code checks from the device in config/app.json |
| Content design heuristics | Content #1-#10 (front-load, plain language, verb-first labels, scannable, one term per concept, errors that help, honest microcopy, tone fits the moment, every word earns its place, localisable) | Copy |
| Behavioural laws | Fitts, Hick, Jakob, Peak-End | CTA size and reach; choice count; conventions; worst moment and last screen per journey |
| Fogg B=MAP | Fogg: prompt / ability / motivation | Journeys where the {user} pays only: why they stop before or while paying |
| Gestalt | Gestalt: proximity / similarity / common region | Does visual grouping match what belongs together |

## Check IDs

| ID | Catches | Run by | Default status |
|---|---|---|---|
| PATTERN-DRIFT | Same component looks or behaves differently across screens | code + UX lens | confirmed if measured, else likely |
| CONTRAST-FAIL | Text or UI below WCAG ratio | code | confirmed |
| TOUCH-TARGET | Drawn size under {min_target}, or crowded | code | hypothesis |
| CTA-AMBIGUITY | Primary action unclear or competing equal-weight CTAs | UX lens | likely |
| HIERARCHY-FLAT | No clear visual priority | UX lens | likely |
| OVERLOAD | Everything at once, no progressive disclosure | UX lens | hypothesis |
| FAKE-AFFORDANCE | Looks tappable but is not, or the reverse | UX lens | hypothesis |
| FORM-FRICTION | Placeholder as label, unclear format, no inline validation | UX lens (sign-in) | likely |
| JARGON-LEAK | Internal, system or legal wording shown to {user}s | Content lens | likely |
| ERROR-VAGUE | Error without cause and remedy | Content lens | confirmed if both absent |
| DARK-PATTERN | False urgency, confirmshaming, hidden renewal, hard exit | Content + Flow lens, always checker-reviewed | likely at most; severity >= 3 |
| TRUST-GAP | Money or personal-data moment without reassurance | Flow lens (journeys with money or personal data) | likely |
| DEAD-END | No way forward or out, incl. error and empty states | Flow Mapper + Flow lens | confirmed if structural |
| STATE-GAP | Empty, loading, error or success state missing where the flow shows it | Flow lens | likely |
| PROGRESS-BLIND | Multi-step flow with no sense of position | Flow lens | likely |
| RECALL-TAX | Must remember something from an earlier screen | Flow lens | likely |
| LAYOUT-BREAK (new) | Overlap, clipping, truncation, misalignment, element sized unlike its siblings | code + UX lens | confirmed if visible |
| COPY-ERROR (new) | Typos, grammar, broken strings | Content lens | confirmed |
| TERM-DRIFT (new) | One concept, several names | code + Content lens | confirmed if one action has different labels |
| DATA-MISMATCH (new) | Same fact shown differently: prices, limits, counts | Content + Flow lens | confirmed if both values visible |
| SLOW-STATE (new) | Loading or blank state lasting long in a recording | code (timestamps) | hypothesis |

No ID fits: tag NEW-<short-name>. An unnamed issue seen in two runs gets proposed as a new ID.

Check IDs are internal tags for consistency and scoring. The report's categories are created by the agent.
