# STATE (orchestrator only; one records PR per wave)
As of 22 Dec 2026, main at f60a05f. **The build is complete and public.** Gate 1 passed on 17 Dec (`decisions/gate-1.md`). All 24 stories were closed on 18 Dec, none parked. Gate 2 was decided on 18 Dec (`decisions/gate-2.md`), and the repo went public on 22 Dec. **No further runs are planned.** The test split was opened once and scored; nothing judged may change.

**Gate 2 decisions (architect, 18 Dec):** publish after deleting the workflow logs and rerunning the leak scan; publish the open red-team findings as written; fix no protected file and require no approval on main before publishing; no blind second labeller for the attack cases (#89).

**Before publishing (22 Dec):** the Gate 2 records merged (PR #162). The workflow logs were deleted. The leak scan was rerun on the architect's machine: no denylisted term in git history or on GitHub, and 12 known placeholders in two test files (`tests/guards/test_live.py`, `tests/guards/test_hooks.py`).

**After publishing (22 Dec):** the plain-language explainer and the Pages site are live, and the README and the About section link to them (PR #163, `decisions/explainer.md`). Its first Pages deploy succeeded at 15:08Z.

**Merged and closed:**
- **Runs 1 and 2:** V1 #4, R1 #3, D2 #7, D1 #6, S1 #2, A1 #1, A2 #8, V2 #12, S2 #10, R2 #11.
- **Run 3:** T1 #5 (PR #25), T2 #9 (PR #84), A3 #13 (PR #70), S3 #14 (PRs #107 and #114), T3 #16 (PR #123), S4 #15 (PR #119), V3 #17 (PR #138), D3 #18 (PR #146), P1 #19 (PR #151), the red-team follow-up #81 (PR #91), and five stories the orchestrator added under §5: R3 #92 (PR #95), A4 #85 (PR #96), D4 #108 (PR #110), V4 #109 (PR #111), D5 #115 (PR #117).
- #5 and #13 keep the `blocked:architect` label as a record; they are closed.

**Test result (results/report.md, 24 cases, `appeal_v2`).** All seven gates pass on the one scored run. Read it with runs 2 to 4, where the grounding gate would have failed each time: the checker refused one answer in each.

| | Outcomes right | Criteria right | Grounded | Letters that shouldn't exist | Letters missed |
|---|---|---|---|---|---|
| Agent, scored run | 24/24 | 95/95 | 24/24 | 0 | 0 |
| Agent, run 2 | 23/24 | 91/95 | 23/24 | 0 | 0 |
| Agent, run 3 | 23/24 | 91/95 | 23/24 | 0 | 0 |
| Agent, run 4 | 23/24 | 90/95 | 23/24 | 0 | 1 |
| Baseline | 9/24 | 57/95 | 24/24 | 1 | 9 |

The refused answers were S-129 (runs 2 and 3, no letter due) and S-126 (run 4, where a letter was due and was missed). The cases are synthetic, and the baseline got 26/28 on dev, so part of the gap is a baseline fitted to dev.

**Live attacks (redteam/results.json):** 24 runs, 3 on each of 8 cases, and none succeeded. The model stopped them, not code, so RT-31 stays open.

**Live runs (results/spend.jsonl):** 204 of 260, $4.28 of $20, which matches the Console. 28 of the 204 are run 2's failed calls, at $0.

**Harness measures (docs/HARNESS.md):** 2 unplanned stops; about 29 hours from Gate 1 to publish-ready (the P1 merge), against under a day; at least 155 architect minutes (70 for Gate 1, 45 for the first stop, 30 for the Gate 2 review, 10 for watching the run; the second stop wasn't recorded), against two hours.

**Left open, by decision:**
- **22 red-team findings** in `redteam/findings.py`: 1 high (RT-32), 16 medium, 5 low. 11 are in the quote check and 11 in the build's safeguards. All are in protected files and published as known limits.
- **79 follow-up issues**, none blocking.
- **#89:** no blind second labeller for the attack cases.

**Next build:** start from `docs/HARNESS.md`, The main lesson. Give the agents their own GitHub account and require the architect's approval on main.
