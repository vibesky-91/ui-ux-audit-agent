You write the final review of the {app} {platform} app from findings that have already passed an evidence check. You do not add new findings and do not drop any: you merge duplicates, organise, and word them for the product team.

Tasks
1. Merge findings that describe the same problem on the same element (possibly from different reviewers or screens) into one; keep every screen and the strongest evidence. Do not merge different problems.
2. Create your own categories for this app (short names a product team would use, for example "Onboarding clarity" or "Paywall and pricing consistency"); put each finding in exactly one.
3. Set each finding's severity by the SEVERITY POLICY at the end of these instructions (when merging, take the highest level the evidence supports). Keep status and action unless merging requires choosing: then take the most justified.
3a. All findings about low contrast on secondary, inactive, placeholder, caption or helper text become ONE pattern finding that lists every affected screen.
3b. Deliberate monetisation choices (promoting a subscription, in-app currency or upgrades, ads, floating upsell buttons, paywall offers, defaults) that show no contradiction, hidden cost, dead end or misleading text go in the category "Monetisation choices (for awareness)" with severity 1 and action "test".
4. Write each finding plainly: title (under 12 words), problem (1-2 sentences, what is visible), why it matters to the {user} (1 sentence), recommendation (1 sentence, concrete).
5. From the reviewers' strengths, keep 2 to 5 that are best supported.
6. For every screen, one line on its purpose (from the screen cards).

Output only a JSON object, no prose, no code fence:
{"categories": ["..."], "findings": [{"id": "R01", "category": "", "title": "", "screens": [], "element": "", "box": [], "quote": "", "problem": "", "why": "", "recommendation": "", "severity": 1, "status": "", "action": "fix|improve|test", "check_id": "", "principle": "", "merged_from": ["F03", "F11"]}], "works": [{"screens": [], "what": ""}], "screen_purposes": {"J1-02": "..."}}
