# The explainer page (22 Dec 2026)

Tags: FACT (source) · STATED (architect, in chat) · INFERENCE. Part of #19.

| Date | Decision | Why | Reversible? |
|---|---|---|---|
| 2026-12-22 | Add a plain-language explainer to the Pages site, at `explainer/`, in eight sections: problem, result, what it does, worked example, the quote check, attacks, how it was built, limits. STATED: outline approved, with the problem before the result. | Readers who are not engineers, like the explainer of Build 3 | Yes |
| 2026-12-22 | No script: CSS animation that stops under reduced motion, and a stepper made of radio buttons. STATED. | The viewer's tests refuse scripts on every page | Yes |
| 2026-12-22 | Built by Claude in the architect's chat, not by the orchestrator, then reviewed by an independent agent. STATED. | Fewer architect minutes, the measure that went over target | Yes |
| 2026-12-22 | Worked example: S-156, where the baseline would have drafted its one wrong letter. Refusal example: S-126 in variance run four. STATED (outline). | Both show what matters most: no letter the chart doesn't support, and what strictness costs | Yes |
| 2026-12-22 | `pages.yml` now builds the site and publishes `viewer/dist`. FACT: before, it published the viewer's source folder, which holds no pages, and Pages had never been deployed. | Without it the explainer can't be reached | Yes |
| 2026-12-22 | The page lives at `explainer/index.html`, not beside the case pages. INFERENCE: `tests/viewer/test_build.py` treats every page at the top level as a case page. | Avoids changing an existing test | Yes |
| 2026-12-22 | Fixes from the independent review: the open findings are named as gaps in the quote check and the safeguards, with the quote-check count; no run is said to reach "the finish"; minutes say "at least"; plain words for the terms; a working link to the open findings; the chart readable by screen readers; a named group for the stepper; the animation no longer dims text and stops after three rounds; counts written in words are checked by a test. | The review found them in claims, links and accessibility | Yes |
| 2026-12-22 | The page names Sabbir as the architect, besides the credit line. INFERENCE: he is the author, and it names no employer and no job search. For the architect to confirm by merging. | "Sabbir decided" is clearer than "the architect" for a general reader | Yes |
| 2026-12-22 | `pages.yml` is a protected file, so the architect adds the label and merges. Before the first deploy, Settings > Pages > Source must be "GitHub Actions". | Protected paths and GitHub's setup | Yes |
