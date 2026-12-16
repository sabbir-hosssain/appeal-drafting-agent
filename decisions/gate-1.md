# Gate 1 decisions

Tags: FACT (source) · STATED (architect) · INFERENCE. The packet is `docs/gate-1-packet.md`.

| Date | Decision | Why | Reversible? |
|---|---|---|---|
| 2026-12-16 | Build 4 is an appeal-drafting agent with fictional policies, in a new repo that reuses Build 3's sandbox. STATED, in chat. | Continues Build 3 | Yes |
| 2026-12-16 | Scope P1 to P8 approved. STATED, in chat. Amended below. | | Yes |
| 2026-12-16 | Two gates, not three. STATED, in chat. | Labels and gates are text; they can be settled before the code | Yes |
| 2026-12-16 | Agents merge through `scripts/merge_pr.py` without the architect while the repo is private. STATED, in chat. | No one is watching the run | Yes |
| 2026-12-16 | The model judges criteria; code decides the outcome, picks the policy version and writes the letter. | Found in the pilot: it removes whole kinds of error | Yes, before Gate 1 |
| 2026-12-16 | Corpus grows from 36 to 52 (amends P4), with 8 hard cases in each split; half the cases should not produce a letter, not a third. | FACT: in the pilot a stand-in agent got all 20 ordinary dev cases right, and the rules baseline wrote wrong letters only on hard cases | Yes, before Gate 1 |
| PENDING | The decisions listed in the packet | | |
