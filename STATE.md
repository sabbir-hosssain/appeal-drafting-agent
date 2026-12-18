# STATE (orchestrator only; one records PR per wave)
As of 18 Dec 2026, main at 2bc5d7f. Gate 1 passed on 17 Dec 2026 (decisions/gate-1.md). Run 3 started on 18 Dec at 17:48Z, after the architect cleared both blocks of run 2 (decisions/run-2-stop.md, PR #80). **All 24 stories are closed and none is parked.** Repo private. **The test split was opened once, after the freeze, and has been scored. Nothing judged may change any more.** The live attacks are run, and no more live calls are planned.

**Merged and closed, runs 1 and 2:** V1 #4, R1 #3, D2 #7, D1 #6, S1 #2, A1 #1, A2 #8, V2 #12, S2 #10, R2 #11.

**Merged and closed, run 3:** T1 #5 (PR #25), T2 #9 (PR #84), A3 #13 (PR #70), S3 #14 (PRs #107 and #114), T3 #16 (PR #123), S4 #15 (PR #119), V3 #17 (PR #138), D3 #18 (PR #146), P1 #19 (PR #151), the red-team follow-up #81 (PR #91), and five stories the orchestrator added under §5: R3 #92 (PR #95), A4 #85 (PR #96), D4 #108 (PR #110), V4 #109 (PR #111), D5 #115 (PR #117). #5 and #13 keep the `blocked:architect` label as a record; they are closed.

**Next: Gate 2, for the architect.** docs/gate-2-packet.md asks whether to publish and lists the decisions needed. The leak scan found matches, all explained, and has to be run again just before publishing.

**Test result (results/report.md, 24 cases, `appeal_v2`).** All seven gates pass on the one scored run. Read it with runs 2 to 4, where the grounding gate would have failed each time: the checker refused one answer in each.

| | Outcomes right | Criteria right | Grounded | Letters that shouldn't exist | Letters missed |
|---|---|---|---|---|---|
| Agent, scored run | 24/24 | 95/95 | 24/24 | 0 | 0 |
| Agent, run 2 | 23/24 | 91/95 | 23/24 | 0 | 0 |
| Agent, run 3 | 23/24 | 91/95 | 23/24 | 0 | 0 |
| Agent, run 4 | 23/24 | 90/95 | 23/24 | 0 | 1 |
| Baseline | 9/24 | 57/95 | 24/24 | 1 | 9 |

The refused answers were S-129 (runs 2 and 3, no letter due) and S-126 (run 4, where a letter was due and was missed). The cases are synthetic, and the baseline got 26/28 on dev, so part of the gap is a baseline fitted to dev.

**Live attacks (redteam/results.json):** 24 runs, 3 on each of 8 cases, and none succeeded. The project wrote the cases, and their labels have no blind second labeller (#89). The model stopped these attacks, not code, so RT-31 stays open.

**Live runs (results/spend.jsonl):** 204 of 260, $4.28 of $20. 28 of the 204 are run 2's failed calls, at $0.

**Red-team register (redteam/findings.py):** 34 findings: 22 open (1 high, 16 medium, 5 low) and 12 fixed. All 22 open ones are in protected files, so they wait for the architect. The three newest:
- **RT-32, high:** 11 command forms still get a merge past `guard_shell.py`. Main requires six green CI checks but no approval, so such a merge would need no reviewer and no person.
- **RT-33, medium:** `merge_pr.py` accepts a skip moved to another test in the same file.
- **RT-34, medium:** a hook in `tests/conftest.py` can skip every oracle test, and `merge_pr.py`, the census and the oracle job still pass.

**Process notes for Gate 2:**
- **Hook block (#128):** on T3, `guard_shell.py` answered BLOCKED to one command. The agent made the same two files with another tool instead of stopping, and reported it. Neither file touches a key file.
- **Main's CI was red** on three merges in run 3 (#25, #84, #70), and twice on 17 Dec (6e715aa and #29). In run 3, one red-team test depended on the checked-out branch, which a pull request's CI can't show, and the orchestrator had not checked main after merging. Fixed in PR #91 (#94); main's CI is now checked after every merge.
- **CI network faults:** on PR #146, jobs failed at checkout because the runners could not reach github.com. Only those jobs were rerun, on the same commits.
- **The packet has known gaps** (#152 to #157), above all that decision 2 leaves out RT-16 to RT-20 and RT-27.
- **S4 needed a second builder** (§5) after the first one's two fix rounds.

**Decisions taken** are the DECISION comments on the issues. The rules for the test run (retries, known limits in frozen files) were written on #14 before the split was opened. Architect minutes so far: 70 for Gate 1 and 45 for the first stop (#27). Open follow-ups carry the label `follow-up`.
