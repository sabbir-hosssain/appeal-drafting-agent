# STATE (orchestrator only; one records PR per wave)
Gate 1 passed on 17 Dec 2026 (decisions/gate-1.md). The unattended run stopped on 17 Dec 2026 under HARNESS_DESIGN §5, "nothing is left that isn't parked": **waiting for the architect, #27 (blocked:architect)**. Main is green; repo private; test split still sealed; no live run made.

**Merged:** V1 #4 (PR #22), R1 #3 (PR #21), D2 #7 (PR #26).
**Parked after a new builder also failed 2 fix rounds** (PR open, unmerged, last verdict on the PR):
- A1 #1 (PR #23): launcher check reads `ps -o args=`, so a crafted parent passes; a save error after paid turns writes no spend line.
- S1 #2 (PR #24): dev 27/28, 107/108 reproduced, but "said yes" consent and comma-split urgency produce wrong `draft`s on hand-built inputs.
- T1 #5 (PR #25): 24 findings (5 high) undisputed; the register still counts a pin under a file-level skip or after an early return.
- D1 #6 (PR #20): redteam dispatches are not timed by the metrics regex.

**Parked behind those:** A2 #8, S2 #10, A3 #13, S3 #14, S4 #15, R2 #11, V2 #12, V3 #17, T2 #9, T3 #16, D3 #18, P1 #19. So no gate in scoring/gates.yaml is evaluated, no results/report.md, no Gate 2 packet.

**Decisions taken** (DECISION comments): §5 read as new builder + its own 2 rounds, then park (#6, 18:01Z); `blocked:architect` is never removed once applied (#6, 18:02Z); the stricter reading keeps S1's dev floors at 27/107/0/0 (#2). The `finding` label came from the round-3 review of PR #20.

**For the architect, most serious first:**
1. A1 blocks 11 other stories (all but T2 of the 12 parked behind). Choose: a third builder on #23 (both defects are narrow), or the stop stands.
2. Guardrail holes from T1: a blank quote is grounded (RT-01, grounding.py, protected); a "Signed:" line can be injected via any line break (RT-05, letter.py, not protected); shell indirection, aliases and quote splits pass guard_shell.py (RT-10, 11, 24); an aliased `pytestmark = m.skip` passes merge_pr.py's skip check (RT-19, last T1 verdict).
3. Branch protection requires no review; merge_pr.py is the only verdict gate.
4. Gate 1 minutes: a comment on #18 states 70; decisions/gate-1.md still says "not yet recorded". Confirm and record.
5. Process: one unattributed cross-PR body edit (#21); out-of-lane writes seen locally and reverted, none committed (#27); the redaction check skips locally without a denylist.
