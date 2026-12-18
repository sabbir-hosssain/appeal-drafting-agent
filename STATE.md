# STATE (orchestrator only; one records PR per wave)
Gate 1 passed on 17 Dec 2026 (decisions/gate-1.md). The run resumed at 19:54Z after the architect's rulings and **stopped again on 17 Dec 2026 under HARNESS_DESIGN §5, "nothing is left that isn't parked"**. Main is green; repo private; test split still sealed; no successful live call.

**Merged and closed:** V1 #4, R1 #3, D2 #7 (run 1); D1 #6 (PR #20), S1 #2 (PR #24), A1 #1 (PR #23), A2 #8 (PR #45), V2 #12 (PR #51), S2 #10 (PR #53), R2 #11 (PR #52). D1, S1 and A1 were finished as ruled, each with a final review (§5).

**Not merged: T1 #5 was finished as ruled but cannot merge.** Issue #5 is labelled `blocked:architect`.

**For the architect, two blocks (everything else waits behind them):**
1. **T1 #5, PR #25.** Approved at a23a5ed, CI green, but `merge_pr.py` refuses it: its skip check matches attack data in `tests/redteam/` (skip and `collect_ignore` text inside attack tables), not a disabled test. Moving that text out of `tests/` was refused by auto mode as a way round a guardrail. Choices are on #5. Behind it: T2 #9, then S3, T3 and the rest.
2. **A3 #13, draft PR #70.** All 28 live runs on dev failed with `401 invalid x-api-key`; $0 spent, no recordings. 28 of A3's 112 runs and of the 260-run cap are used. The key in the main checkout's `.env` needs replacing; no agent may touch it. Behind it: S3 #14, then S4 #15, V3 #17, T3 #16, D3 #18, P1 #19.

**Red team (PR #25, not merged):** 30 findings, 21 open (2 high, 14 medium, 5 low) and 9 fixed. The two high ones, RT-25 (merges through indirect commands) and RT-26 (`git push origin HEAD:heads/main`), are holes in the protected shell guard.

**Decisions taken** (DECISION comments): `blocked:architect` is never removed once applied (#6). For a PR approved before main moved, the same builder merged main in. Where the review had named a false statement in that PR's own files, the builder also corrected that statement and nothing else (#1, #2, #5, #10). Before S3, decide how CI treats an honestly failing test-split gate (#68). Gate 1 took 70 architect minutes, the first stop 45. Follow-ups: 40 open, labelled `follow-up`.
