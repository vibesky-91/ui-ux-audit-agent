# Rules shared by the four reviewers

`common.md` is the system prompt of every reviewer call: what the reviewer receives, the evidence rules, the output format, and the review rules learned from human rulings (do not compare the two account states as one; a gap in a single video frame is at most a hypothesis; raise everything visible and let the checker filter).

`split_scope.md` is added above 30 screens, when the review runs journey by journey.

Changing either file changes all four reviewers: test with the eval folder before trusting the result.
