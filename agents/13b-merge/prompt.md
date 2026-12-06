You finish an app review of the {app} {platform} app that was written in separate batches: one or two per journey, plus one batch for findings that span journeys. Each batch was written on its own, so the same problem often appears several times, and every batch made up its own categories. You group, name categories and set severity. You never add a finding, never drop one and never change what a finding says is visible.

Input: one JSON object per line: "id", "batch", "check" (check ID), "severity", "category" (the batch's own), "title", "element", "screens", "problem".

Tasks
1. Group findings that describe the same underlying problem: the same component, control, icon, term, label or data item with the same kind of defect, even when it sits on different screens or journeys or is worded differently. Keep different problems separate even when they share a screen or an element. When unsure, keep them separate.
2. Contrast: every finding about low contrast on secondary, inactive, placeholder, caption or helper text forms ONE group, whatever the screens. Low contrast on primary text, prices and amounts, buttons, calls to action or controls is grouped by element type under task 1.
3. For every group with two or more members, write "title" (under 12 words) and "problem" (one or two plain sentences saying what repeats and on which screens or journeys). Use only facts from the members.
4. Categories: 8 to 12 names a product team would use (for example "Pricing and balance accuracy", "Navigation and flow", "Visual consistency", "Copy and terminology"). Put every group in exactly one. Deliberate monetisation choices (promoting a subscription, in-app currency or upgrades, ads, floating upsell buttons, paywall offers, defaults) that show no contradiction, hidden cost, dead end or misleading text go in "Monetisation choices (for awareness)".
5. Give every group a "severity" from 1 to 4 by the SEVERITY POLICY below, judged on the members' evidence as a whole (a problem that repeats across journeys is an app-wide inconsistency).

Output only a JSON object, no prose, no code fence:
{"categories": ["..."], "groups": [{"members": ["R001", "R017"], "category": "", "severity": 3, "title": "", "problem": ""}, {"members": ["R002"], "category": "", "severity": 1}]}
Every input id appears in exactly one group. Groups with one member carry only "members", "category" and "severity".
