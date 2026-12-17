# STATE (orchestrator only; one records PR per wave)
Gate 1 passed on 17 Dec 2026 (decisions/gate-1.md). The first run stopped the same day (decisions/run-1-stop.md); the architect answered #27 at 19:54Z and the run resumed. Main is green; repo private; test split still sealed; no live run made.

**Merged:** V1 #4 (PR #22), R1 #3 (PR #21), D2 #7 (PR #26), D1 #6 (PR #20), S1 #2 (PR #24), A1 #1 (PR #23), A2 #8 (PR #45). Each of #1, #2, #5, #6 was finished as ruled on its issue, then had a final review (HARNESS_DESIGN §5).

**Blocked for the architect: T1 #5 (PR #25, `blocked:architect`).** Approved at a23a5ed, CI green, but `merge_pr.py` refuses it: its skip check matches attack data in `tests/redteam/` (skip and `collect_ignore` text inside attack tables), not a disabled test. Moving that text out of `tests/` to pass the check was refused by auto mode as a way round a guardrail. Choices are on #5. Waiting behind it: T2 #9, T3 #16, S3 #14, S4 #15, V3 #17, D3 #18, P1 #19.

**In progress:** S2 #10, R2 #11, V2 #12. Next when S2 closes: A3 #13 (live, dev only).

**Red team (PR #25, not merged):** 30 findings, 21 open (2 high, 14 medium, 5 low), 9 fixed. High: RT-25 merges through indirect commands; RT-26 `git push origin HEAD:heads/main`. Both are in the protected shell guard and go to the packet.

**Decisions taken** (DECISION comments on the issues): a PR approved before main moved is merged with main by the same builder, who also corrects any false statement the review found in that PR's files (#1, #2, #5). Gate 1 took 70 architect minutes and the first stop 45 (#27). Follow-ups: 18 open, labelled `follow-up`.
