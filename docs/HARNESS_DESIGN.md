# HARNESS DESIGN v4: one long run between two gates

> Protected after Gate 1. v4 is Build 3's harness plus the changes marked **[v4]**. The experiment: is a build faster with the guardrails intact?

## 1. Gates
| Gate | The architect decides |
|---|---|
| **Gate 1** | Everything that can be decided early: policies, labels, gates, caps, wording rules, stories, and the answers in §5. **[v4]** Build 3's Gate 2 is merged into this one. |
| **Gate 2** | Publish, after the packet, the leak scan and the red-team result. The repo is private until then. |

Between them there are no planned stops. **[v4]**

## 2. Roles (`.claude/agents/`)
| Role | Does | Never does |
|---|---|---|
| orchestrator | Dispatches stories, runs `merge_pr.py`, closes stories, writes STATE.md once per wave | Writes product code, edits protected files, merges any other way |
| builder | One story, one branch, one worktree, tests first | Leaves its lane, weakens a test, comments on issues |
| reviewer | Fresh context, its own worktree, tries to break the change, posts a verdict | Writes code, reviews from a report |
| redteam | Attacks the agent, the checker and the guardrails | Fixes what it finds; it files it |

**[v4]** The model is set per role. Build 3 set none for the builder, and a subagent runs on its parent's model unless one is named (FACT: Claude Code docs), so its builders probably ran on the orchestrator's (INFERENCE).

## 3. The loop
```
every lane with a ready story and closed dependencies -> dispatch at once, in the background
builder -> PR "Part of #N" -> CI -> reviewer verdict for the head commit
  changes requested -> same builder, at most 2 rounds -> else §5
  approved with follow-ups -> merge, then one `follow-up` issue each
  approved -> merge_pr.py -> behind main? the builder merges main in; CI and a short re-review of the new head
```
- Lanes own separate files, so they don't wait for each other. Strict branch protection stays on, so merges happen one at a time. CI takes the hit, so it must stay fast: keep the suite under 2 minutes.
- **[v4] STATE.md is off story PRs.** The orchestrator updates it in one records PR per wave, reviewed like any other.
- **[v4] Metrics come from GitHub.** `scripts/metrics.py` builds the numbers in docs/HARNESS.md. Nobody types them.
- Verdict comment, first line exactly: `VERDICT: APPROVED <full head sha> tests=<count>` or `VERDICT: CHANGES_REQUESTED <full head sha>`.

- **What blocks a merge (ruling of 17 Dec 2026, decisions/run-1-stop.md).** Only these: a task isn't met; an invariant is broken; a test is weakened; a repo file says something false; or a defect changes a result on the repo's own cases, loses spend or a secret, or breaks another story. Each blocking finding names which one it is. Everything else is a follow-up: it gets an issue and doesn't hold the merge. A failure found only on an input the reviewer made up is a follow-up, unless it breaks an invariant.
- **A re-review checks two things:** the blocking findings, and whatever the fix changed. Code that didn't change isn't searched again.
- **A mistake in the PR text** is corrected by the orchestrator. It doesn't cost a round.

## 4. Guardrails
| Guard | Where | Stops |
|---|---|---|
| **[v4]** `scripts/merge_pr.py` | The only way to merge | A red or missing check, no verdict for that exact commit, protected files, removed or skipped tests |
| **[v4]** `guard_shell.py` | Every shell command | Other merges, pushes to main, key files, shell writes to protected paths. It judges what a command does, so a comment may name any of these |
| `scripts/census.py` | CI, after the tests | A test that main has and this branch no longer runs, however it was switched off |
| `protect_paths.py` | Every edit, worktrees included | Edits to protected paths and key files |
| **[v4]** `scripts/holdout.py` | Test split | Reading it early, opening it twice, changing anything judged after it opens |
| **[v4]** `scripts/live.py` | Live calls | Passing the cap ($20, 260 runs); printing a key |
| CI | Every PR | Lint, tests, guards, oracle, redaction, protected paths |
| Branch protection | GitHub | Merging without CI. Turn on "do not allow bypassing" |

**Limits, stated plainly.** The shell guard reads a command the way a shell does; it stops mistakes and cheap tricks, not a determined attacker. It can't see inside scripts, or values it can't work out. If a hook crashes, the command is blocked. The census doesn't notice a weaker assertion, an early return or a dropped parametrize case. Builder, reviewer and orchestrator share one GitHub account, so GitHub can't prove who wrote a verdict. The holdout key is on the architect's machine: the seal stops accidental reading and searching.

## 5. Blockers: the answers are given now **[v4]**
| Situation | Do this |
|---|---|
| A choice the docs don't settle | Take the reversible option, record it in `decisions/<n>.md`, continue |
| 2 fix rounds used up | A new builder starts from the story with the reviewer's findings, for at most 2 more rounds. After that only a broken invariant, a weakened test, or lost spend or a secret can block. The orchestrator tells the reviewer "final review", and the reviewer approves unless one of those is left. Park the story only then |
| A parked story blocks others | Try once more with a new builder before anything behind it is parked |
| A story needs a file in another lane | Open a small story for that lane; don't cross |
| A hard gate fails on dev | New prompt version or a code fix, within the caps |
| A hard gate fails on test | Report it. Never tune, never re-open. The packet leads with it. CI stays green, but fails if the split is open and the results file is missing or doesn't match its replay. The scorer is frozen with the rest, and `scoring.run` exits 1 on a failed gate, which is expected here |
| Live calls fail | `live.py` refuses a batch when the API refuses the key, and stops after two cases in a row fail. Fix a bad request in code and go on. A refused key (HTTP 401 or 403) needs the architect. If the API is busy, wait and try again |
| Spend or run cap reached | Stop live work, finish the rest, say what wasn't run |
| A reviewer and builder disagree | On a blocking finding the stricter reading wins; record it |
| The X12 oracle disagrees with us | Park it with both outputs |
| GitHub, CI or network trouble | Retry 3 times over 15 minutes, then work on what doesn't need it |

**Stop and wait for the architect only when:** a protected file is wrong and other work depends on it; a guardrail would have to be loosened; a licence or real-data question comes up; a secret may have leaked; nothing is left that isn't parked.

## 6. Stop conditions
The exit criteria in `docs/PLAN.md` are met, or §5's list, or 8 hours of wall-clock.

## 7. How the experiment is judged
| Measure | Target | Build 3 |
|---|---|---|
| Unplanned stops for the architect | 0 | 6 `blocked:architect` issues |
| Gate 1 to publish-ready | under 1 day | about 2 days |
| Architect time, all gates | 2 hours or less | 3.5 hours through Gate 3 |
| Hard-gate failures on main | 0 | 0 |
| Product or test defects found after merge | 0 | not measured |
| Guardrails loosened | 0 | 0 |

Faster with more defects is a failure.
