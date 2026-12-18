# STATE (orchestrator only; one records PR per wave)
As of 18 Dec 2026, main at ce81d42. Gate 1 passed on 17 Dec 2026 (decisions/gate-1.md). Run 3 started on 18 Dec at 17:48Z, after the architect cleared both blocks of run 2 (decisions/run-2-stop.md, PR #80). Nothing is parked. Repo private. The freeze is on main (PR #107); the test split is sealed on main, and S3's second pull request opens it.

**Merged and closed, runs 1 and 2:** V1 #4, R1 #3, D2 #7, D1 #6, S1 #2, A1 #1, A2 #8, V2 #12, S2 #10, R2 #11.

**Merged and closed, run 3:** T1 #5 (PR #25), T2 #9 (PR #84), A3 #13 (PR #70), R3 #92 (PR #95), A4 #85 (PR #96), and the red-team follow-up #81 (PR #91). #5 and #13 keep the `blocked:architect` label as a record; they are closed.

**Four stories were added by the orchestrator under §5.** Two had to land before the freeze, because it covers the files they change:
- **A4 #85:** a live run can reach `redteam/cases/`, and recording never overwrites a recording that still replays.
- **R3 #92:** the command line defaults to `appeal_v2`, the prompt that has recordings.

The other two, **D4 #108** and **V4 #109**, make the labels-card and viewer tests count only dev cases. S3's second pull request can't go green without them.

**Open:** S3 #14, D4 #108 and V4 #109 are in progress. Behind S3: S4 #15 and T3 #16, then V3 #17, D3 #18, P1 #19.

**Dev result (decisions/13.md):** `appeal_v2` gets 28/28 outcomes and 107/108 criteria right, all 28 grounded; the baseline gets 26/28 and 106/108. The prompt was tuned on these cases, so this is not the result to report. That comes from the test split.

**Live runs on main (results/spend.jsonl):** 84 of 260, $1.64 of $20. 28 of the 84 are run 2's failed calls, at $0.

**Red team (redteam/findings.py):** 34 findings: 22 open (1 high, 16 medium, 5 low) and 12 fixed. All 22 open ones are in protected files, so they wait for the architect. The three newest:
- **RT-32, high:** 11 command forms still get a merge past `guard_shell.py`.
- **RT-33, medium:** `merge_pr.py` accepts a skip moved to another test in the same file.
- **RT-34, medium:** a hook in `tests/conftest.py` can skip every oracle test, and `merge_pr.py`, the census and the oracle job still pass.

**Main's CI was red** on three merges in run 3 (#25, #84, #70), and twice on 17 Dec (6e715aa and #29). In run 3, one red-team test depended on the checked-out branch, which a pull request's CI can't show. The orchestrator had not checked main after merging. Fixed in PR #91 (#94), and main's CI is now checked after every merge.

**Decisions taken** are the DECISION comments on the issues. The rules for the test run (retries, known limits in frozen files) were written on #14 before the split was opened. Architect minutes so far: 70 for Gate 1 and 45 for the first stop (#27). Open follow-ups carry the label `follow-up`.
