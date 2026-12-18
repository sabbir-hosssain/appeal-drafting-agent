# The second run stopped (17 Dec 2026)

Tags: FACT (source) · STATED (architect) · INFERENCE. Part of #5. Also settles #13 and #68.

**What happened.** FACT (GitHub): 7 more stories merged, 10 of 19 in all. The run stopped after 37 minutes because the other 9 waited behind two blocks. No protected file was changed. No money was spent.

**Why.**
1. FACT: `merge_pr.py` refused the red team's PR #25, because its skip check read text. The red team's attack tables contain strings such as `@pytest.mark.skip`. No test was turned off.
2. FACT: the API refused the key in `.env` (HTTP 401). `live.py` didn't notice, so all 28 runs of the first batch failed. They cost $0 but count against the caps.

The architect approves these by merging this pull request.

| Date | Decision | Why | Reversible? |
|---|---|---|---|
| 2026-12-17 | `merge_pr.py` parses the test file before and after. A skip in code is refused; a string or comment that names one is not. `conftest.py`, config files and anything it can't read or parse are still refused on text alone. | Block 1. `scripts/census.py` still fails CI if any test stops running | Yes |
| 2026-12-17 | `live.py` checks the key with a free call before every batch and stops after two failed cases in a row. `--check-key` runs only the check. | Block 2. A bad request now costs 2 cases, not 28 | Yes |
| 2026-12-17 | The caps stay as they are. A3 has 84 of its 112 runs left: three rounds on the 28 dev cases. | Enough for its stop rule, and a cap shouldn't move because it was reached | Yes |
| 2026-12-17 | A failed gate on the test split is reported and doesn't turn CI red. Dev gates still do. CI fails if a results file doesn't match its replay, or if the split is open and `results/test.json` is missing. `scoring/run.py` joins the frozen files. Settles #68. | Nothing judged may change after the split is opened, so a red CI could never be fixed. HARNESS_DESIGN §5 already says to report it | Yes |
| 2026-12-17 | The guard closes RT-25 and RT-26 (both high), RT-29, and the token part of RT-28. | Merging, pushing to main and the architect's label are the actions the guard is for | Yes |
| 2026-12-17 | #5 gets one more round: merge main in, and turn the 12 pins this closes into "now blocked" tests. | They're only in PR #25, so nothing on main is weakened | Yes |
