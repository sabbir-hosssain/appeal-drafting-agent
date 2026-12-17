# The first unattended run stopped (17 Dec 2026)

Tags: FACT (source) · STATED (architect) · INFERENCE. Part of #27.

**What happened.** FACT (GitHub): the run merged 3 of 19 stories (#3, #4, #7), then parked 4 (#1, #2, #5, #6) after their fix rounds ran out. The other 12 waited behind those 4. No live call was made.

**Why.**
1. FACT: the shell guard never ran. It crashed on the Mac's older `python3`, and Claude Code lets a command through when a hook exits with anything but 2. An audit of the run's 1,364 shell commands found no protected file changed on main or in any PR commit, and no merge outside merge_pr.py. One builder's `ruff format src` did change `src/sandbox` in its own worktree, and it restored the files (STATED: audit output from the architect; FACT: GitHub history).
2. FACT: with the crash fixed, the old guard would have blocked 22 of the 37 review comments, because it matched words anywhere in a command.
3. INFERENCE: reviewers had no rule for what may block a merge. FACT: #2 scored 27 of 28 on its first commit and 27 of 28 after five more rounds.

| Date | Decision | Why | Reversible? |
|---|---|---|---|
| 2026-12-17 | Rewrite the shell guard to judge what a command does, and block when a hook crashes. STATED, in chat. | Points 1 and 2 | Yes |
| 2026-12-17 | Fix the blank quote (RT-01), the fake signature (RT-05) and the skipped tests (RT-19) now. The rest of the red team's findings are known limits. STATED, in chat. | These three break invariants 3 and 4, or hide a failing test | Yes |
| 2026-12-17 | Only a missed task, a broken invariant, a weakened test or a false record blocks a merge; the rest become follow-ups. After two builders, merge with follow-ups if nothing serious is left. STATED, in chat. Added here, for the architect to confirm by merging: a defect also blocks if it changes a result on the repo's own cases, loses spend or a secret, or breaks another story. | Point 3 | Yes |
| 2026-12-17 | #1: one more builder, for the two defects in the last verdict on PR #23. STATED, in chat. | Both are narrow, and 11 stories wait on it | Yes |
| 2026-12-17 | #2: go back to the round 4 code (`9d534e1`), 26 of 28 on dev. STATED, in chat. | Round 5 added rules that fit single cases | Yes |
| 2026-12-17 | #5 and #6: one small fix each, then merge. STATED, in chat. | | Yes |
| 2026-12-17 | #5 changes its own pinned tests to match: a hole that this PR closed becomes a "now blocked" test. INFERENCE: the pins are only in PR #25, so nothing on main is weakened. | They assert the holes are open, so they fail once the holes are closed | Yes |
| 2026-12-17 | `live.py` uses the main checkout's `.env` when it runs in a lane's worktree. FACT: worktrees have no `.env`, so every live story would have failed. Found by the independent review of this PR. | The agents still never see the key | Yes |
| 2026-12-17 | `letter.py` and `census.py` become protected; tests are retired only through `tests/guards/retired.txt`. INFERENCE: needed for the fixes above to hold. | No lane owns `letter.py`, and the signature fix is in it | Yes |

**Before the restart.** FACT (audit rerun by the architect with the new guard): it would stop 5 of the 1,364 commands that ran, plus 11 that had already failed or been refused. STATED: $0 spent in the Console; 45 architect minutes on this stop.

**Still open by choice** (red team's numbers; they stay in its register): numbers and dates in words, true-looking numbers from the wrong place, cut quotes, trust in the recorded tool output, and codes in statements (RT-02 to RT-04, RT-06 to RT-09); closing keywords with a colon or URL (RT-16), a dropped parametrize case or weaker assertion (RT-18), an approval with `tests=0` (RT-20), `tools.py` and `baseline.py` not protected (RT-21), amounts and IDs in unusual spellings (RT-22, RT-23).
