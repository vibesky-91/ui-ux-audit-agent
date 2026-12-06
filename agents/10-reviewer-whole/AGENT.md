# Agent 10: Whole-app reviewer (model)

**Job.** Find problems through one lens: everything, across lenses, so nothing falls between the other three: screen by screen, then what repeats across screens. Above 30 screens it also runs a cross-journey pass (`cross_pass.md`) on all screen cards, without screenshots, for problems that span journeys. Above about 180 screens the full cards no longer fit one call (the model reads up to 1M tokens), so the pass gets shortened cards: from about 180 screens without text IDs and layers, from about 250 also without positions (styles are kept); above about 320 screens it runs as several calls, each with every second (or third...) screen of every journey, so a pattern that recurs across journeys still meets in one call. A one-off pair of screens in different calls is then not compared.

**Reads.** The app brief with this run's capture notes, the review rubric, the screen list, every screen card, the code facts and the screens. Above 30 screens the review runs journey by journey (a journey of more than 22 screens is split into parts), each call getting that part's screens, cards and facts plus the full screen list.
**Writes.** `review/review_<lens>.json` (or one file per journey part).

**Model.** Claude Opus 5.5, high effort (`config/stages.json` → `reviewer`). The four reviewers run in parallel and never see each other's output. About $1.4 per call on an 18-screen journey.

**Shared rules** are in `agents/_reviewer-shared/common.md`.

## Changing it
Edit the prompt, then test the change with the eval folder (`eval/`, `./eval run --set dev`) before trusting it: keep it only if no metric gets worse than the reference.
