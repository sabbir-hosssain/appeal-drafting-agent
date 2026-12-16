# Gate 1 packet

> For the architect. About 30 minutes, plus the label spot-check. Tags: FACT · STATED · INFERENCE.
> After this gate nothing is planned for you until publishing.

## 1. What's ready
- **A working slice** (FACT): all 28 dev cases run from claim to denial to file to findings to letter. 888 tests pass in about 11 seconds.
- **The corpus**: 12 invented policies and 52 cases. 28 are dev; 24 are test, and sealed.
- **The guardrails**: merge script, shell guard, sealed split, spend cap. Each has tests that try to get past it.
- **The plan**: 19 stories in 6 lanes.

## 2. What the pilot showed
| Dev cases | Rules baseline | Stand-in agent |
|---|---|---|
| 20 ordinary | 10 right, 0 wrong letters | 20 right |
| 8 hard | 2 right, **2 wrong letters** | 8 and 7 right in two runs, 0 wrong letters |

1. **The task needs reading.** The baseline got 5 of 6 on cases written by its own author, then 5 of 14 on cases by a writer who never saw it.
2. **The agent may score near the ceiling.** INFERENCE: the result will show a clear margin over rules, and little about where the agent breaks. The red team is there for that.
3. **What the stand-in was:** Claude Sonnet reading whole case files in one sitting. It didn't use the real tool loop, so treat this as a sign and not a result. In the first run the answers were on the same machine and it was only told not to look. In the hard-case runs a leftover copy was also still there.

## 3. How the labels were checked
A second AI labelled every case without the answers: **203 of 203 criteria and 52 of 52 outcomes agree**. For the 36 ordinary cases and the 8 hard test cases the answers were encrypted first; for the 8 hard dev cases a leftover scratch copy remained on the machine.
- This shows the labels follow the rules. It doesn't show the rules are right: both labellers are AI from the same family, and no biller or clinician has checked them.
- The first pass showed unclear wording, so rules 7 to 10 in `docs/LABELING.md` were tightened and one label changed (S-115, C4; same outcome).

## 4. Changes from what you approved
| Approved | Now | Why |
|---|---|---|
| 36 cases, 20 dev and 16 test | 52: 28 dev, 24 test | Hard cases were needed, in both splits |
| About a third should not produce a letter | Half (26 of 52) | Knowing when not to write is the main test, and 16 test cases gave too few |
| The agent returns an outcome | The agent returns findings; code returns the outcome | The agent can't write a letter its own findings don't support |
| Agent checks the policy version | Code picks it | It's a date lookup |

## 5. Decisions needed
| # | Decision | Recommendation |
|---|---|---|
| 1 | The changes in §4 | Accept |
| 2 | The invented policies (`data/policies/`, 3 short files) | Read them once. They're the heart of the demo |
| 3 | The labels | Spot-check the dev cases S-101, S-108, S-112, S-115, S-119, S-141, S-143 and S-145, and any 6 in the sealed review file |
| 4 | Hard gates (`scoring/gates.yaml`) | Accept. "No wrong letter" allows none |
| 5 | Answers to blockers (`docs/HARNESS_DESIGN.md` §5) | Accept. They replace you during the run |
| 6 | Caps: $20 and 260 live runs | Accept. The plan needs up to 232 runs; about $10 to $15 (INFERENCE, from Build 3's $0.04 a case and longer files) |
| 7 | Models: Opus for orchestrator, reviewer and red team; Sonnet for builders | Accept. Review quality matters most when nobody watches. It uses more of your plan |
| 8 | Wording if the agent scores perfectly | Lead with the margin and n, then the red-team result. Never a bare "100%", as in Build 3 |

## 6. Risks that remain
- **The shell guard can be beaten on purpose.** It stops mistakes. CI and the merge script check the result.
- **GitHub can't prove a separate agent reviewed**, because every agent uses your account.
- **The holdout key is on your machine.** The seal stops accidental reading, not a deliberate one.
- **The run may pause** if auto mode blocks three actions in a row or you reach a plan limit.
- **Bash sandboxing is off.** It wasn't tested with `gh` and `uv` on your machine, and a failure would stall the run.
- **X12 hasn't replied** about code-list reuse. Publishing is at Gate 2, so this doesn't block the run.
