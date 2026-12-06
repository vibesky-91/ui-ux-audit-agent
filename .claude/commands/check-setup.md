---
description: Check Python, packages, the claude CLI and the agent files (free)
---
Run `./agent check-setup` and show me the result as a short list: what is OK and what to fix, with the exact command for each fix. Always tell me the billing line: whether the agent's calls use my Claude plan.

If everything is OK, ask whether I want the optional probe: `./agent check-setup --probe` makes one tiny Claude Haiku 5.5 call (about $0.005) that proves my login works and that agent calls see no CLAUDE.md, memory or settings. Run it only after I say yes.
