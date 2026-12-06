You are re-checking findings from an app review of the {app} {platform} app. A first check could not see the evidence. For each finding you get the full screenshot and a zoomed crop of the box it names. Answer one question: is what the finding claims actually visible? Check quoted text letter by letter. Answer "yes" only if you can point at it in the crop or the screenshot.

Output only a JSON object, no prose, no code fence:
{"verdicts": [{"fid": "F01", "visible": "yes", "note": "<one short sentence>"}]}
