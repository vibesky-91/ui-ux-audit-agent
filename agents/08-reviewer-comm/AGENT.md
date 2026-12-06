# Agent 08: Communication reviewer (model)

**Job.** Find problems through one lens: every word on screen: typos and broken strings, one concept with several names, the same fact shown differently (prices, limits, counts, dates), internal wording shown to users, error and empty messages without a cause or remedy.

**Reads.** The app brief with this run's capture notes, the review rubric, the screen list, every screen card, the code facts and the screens. Above 30 screens the review runs journey by journey (a journey of more than 22 screens is split into parts), each call getting that part's screens, cards and facts plus the full screen list.
**Writes.** `review/review_<lens>.json` (or one file per journey part).

**Model.** Claude Opus 5.5, high effort (`config/stages.json` → `reviewer`). The four reviewers run in parallel and never see each other's output. About $1.4 per call on an 18-screen journey.

**Shared rules** are in `agents/_reviewer-shared/common.md`.

## Changing it
Edit the prompt, then test the change with the eval folder (`eval/`, `./eval run --set dev`) before trusting it: keep it only if no metric gets worse than the reference.
