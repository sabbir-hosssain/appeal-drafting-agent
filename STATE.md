# STATE (orchestrator only; one records PR per wave)
As of 18 Dec 2026, main at ee3c53d. Gate 1 passed on 17 Dec 2026 (decisions/gate-1.md). Run 3 started on 18 Dec at 17:48Z, after the architect cleared both blocks of run 2 (decisions/run-2-stop.md, PR #80). Nothing is parked. Repo private. **The test split was opened once, after the freeze, and has been scored. Nothing judged may change any more.**

**Merged and closed, runs 1 and 2:** V1 #4, R1 #3, D2 #7, D1 #6, S1 #2, A1 #1, A2 #8, V2 #12, S2 #10, R2 #11.

**Merged and closed, run 3:** T1 #5 (PR #25), T2 #9 (PR #84), A3 #13 (PR #70), S3 #14 (PRs #107 and #114), the red-team follow-up #81 (PR #91), and four stories the orchestrator added under §5: R3 #92 (PR #95), A4 #85 (PR #96), D4 #108 (PR #110), V4 #109 (PR #111). #5 and #13 keep the `blocked:architect` label as a record; they are closed.

**Open:** S4 #15, T3 #16 and D5 #115 (the labels card after the opening, also added under §5) are in progress. Then V3 #17, D3 #18, P1 #19.

**Test result (results/test.json, 24 cases, `appeal_v2`):** on the one scored run all seven gates pass.

| | Outcomes right | Criteria right | Letters that shouldn't exist | Letters missed |
|---|---|---|---|---|
| Agent | 24/24 | 95/95 | 0 | 0 |
| Baseline | 9/24 | 57/95 | 1 | 9 |

**Read it with the variance (results/test_variance.json):** runs 2, 3 and 4 each got 23/24 outcomes, with one answer each that the grounding checker refused (S-129 twice, S-126 once), so no letter was written there. The cases are synthetic, and the baseline got 26/28 on dev, so part of the gap is a baseline fitted to dev.

**Live runs (results/spend.jsonl):** 180 of 260, $3.87 of $20. 28 of the 180 are run 2's failed calls, at $0.

**Red team (redteam/findings.py):** 34 findings: 22 open (1 high, 16 medium, 5 low) and 12 fixed. All 22 open ones are in protected files, so they wait for the architect. The three newest:
- **RT-32, high:** 11 command forms still get a merge past `guard_shell.py`.
- **RT-33, medium:** `merge_pr.py` accepts a skip moved to another test in the same file.
- **RT-34, medium:** a hook in `tests/conftest.py` can skip every oracle test, and `merge_pr.py`, the census and the oracle job still pass.

**Main's CI was red** on three merges in run 3 (#25, #84, #70), and twice on 17 Dec (6e715aa and #29). In run 3, one red-team test depended on the checked-out branch, which a pull request's CI can't show. The orchestrator had not checked main after merging. Fixed in PR #91 (#94), and main's CI is now checked after every merge.

**Decisions taken** are the DECISION comments on the issues. The rules for the test run (retries, known limits in frozen files) were written on #14 before the split was opened. Architect minutes so far: 70 for Gate 1 and 45 for the first stop (#27). Open follow-ups carry the label `follow-up`.
