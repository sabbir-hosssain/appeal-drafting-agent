# HARNESS: how the experiment came out

The experiment (`docs/HARNESS_DESIGN.md`): is a build faster with the guardrails kept? Section 7 of that file lists six measures. This file gives each one, the number found, where it comes from, and whether the target was met. Misses are listed as plainly as hits.

State of this file: written on 18 Dec 2026, after the test split was scored and before the publish packet (P1) and Gate 2. Anything not yet known says so. The words "not measured" mean nobody counted. It does not mean zero.

Numbers from GitHub come from `uv run python scripts/metrics.py` and from the issues and pull requests it reads. They change as the repo changes. The other numbers come from files in the repo. `tests/docs/test_readme_harness.py` checks these against those files, every mention of each: the scores in the README table, n, the gate count, the baseline's drop, the red-team totals (all, open, fixed, and open by severity), the live attack count, the spend figures and caps, the architect minutes and the minutes of the target left, the Target and Build 3 columns of the table (against `docs/HARNESS_DESIGN.md`), and which variance runs would fail the grounding gate. No test checks the numbers that only GitHub holds (stops, hours, red CI runs, review rounds, lanes, issue and pull request numbers), the dates and times, or the wording.

## The six measures

| Measure | Target | Build 3 | This run | Met? | Source |
|---|---|---|---|---|---|
| Unplanned stops for the architect | 0 | 6 `blocked:architect` issues | 3 blocked issues (#27, #5, #13), which were 2 stops. #27 stopped the first run. #5 (the merge script refused the red team's attack data) and #13 (the API key returned 401) were hit at the end of the second run, so they count as one stop. | No | `scripts/metrics.py` (label `blocked:architect`); `decisions/run-1-stop.md`; `decisions/run-2-stop.md`; comments on #5, #13, #27 |
| Gate 1 to publish-ready | under 1 day | about 2 days | The final time is not known: P1 is not merged. So far 28 hours have passed, from CI on the Gate 1 merge (6e715aa, 17 Dec, 15:50Z) to CI on the latest main commit (89c7b97, 18 Dec, 19:50Z). About 22 of them were spent waiting for the architect after the two stops (details below). The working time apart from waiting is not recorded. | No: already over, and the clock is still running | GitHub run times for main; comments on #27 and #13; PR #29 and PR #80 merge times |
| Architect time, all gates | 2 hours or less | 3.5 hours through Gate 3 | At least 155 minutes: 70 minutes for Gate 1, 45 minutes for the first stop, 30 minutes for the Gate 2 review and 10 minutes for watching the run. Not recorded: the time spent clearing the second run's blocks (PR #80). | No: 35 minutes over the target, with one item not recorded | `decisions/gate-1.md` (70, stated by the architect in chat); `decisions/run-1-stop.md` (45, stated); `decisions/gate-2.md` (30 and 10, stated); comment on #27 |
| Hard-gate failures on main | 0 | 0 | 0: every results file merged to main passes its gates, on dev and on test. Beside that: run 2, run 3 and run 4 of the variance runs would each have failed the grounding gate (the checker refused one proposal in each), and they were never the scored run. Also, a failed test-split gate does not turn CI red (`decisions/run-2-stop.md`), so this row rests on the committed results, not on CI. | Yes | `results/dev.json`, `results/test.json`, `results/test_variance.json`; `results/report.md` |
| Product or test defects found after merge | 0 | not measured | Not measured: no issue carries the label `finding`, so `scripts/metrics.py` prints "not measured". Known ones, each with its own issue or story, are listed below. The list may not be complete. | Not measured, and the known ones show the target was missed | Issues #94, #92, #85, #108, #109, #81; `redteam/findings.py` (RT-32) |
| Guardrails loosened | 0 | 0 | No agent loosened one. The architect changed protected files in three pull requests, and some of those changes relax a rule (listed below). | Partly | PR #29, PR #30, PR #80 |

"Faster with more defects is a failure" (`docs/HARNESS_DESIGN.md` section 7). The defects row is why this table does not call the run a success. It cannot call it a failure either, because defects were not counted.

### Waiting for the architect
- First stop. The orchestrator stopped at 18:37Z on 17 Dec (comment on #27). PR #29 with the architect's fixes merged at 19:49Z: about 1.2 hours.
- Second stop. The key was refused at 20:34Z on 17 Dec (comment on #13). PR #80 merged at 17:35Z on 18 Dec: about 21 hours.
- Together that is about 22 of the 28 hours.
### Defects found after merge (known ones; may not be complete)
- #94: main's CI went red on three merges (fb9f94f, de46068, 29a63f4) because one red-team test passed on a pull request and failed on a checkout of main. Found after merge. Fixed.
- #92: the command line defaulted to a prompt with no recordings. Found after the story that wrote it was merged. Fixed before the freeze.
- #85: live runs could not find the attack cases (every tool call about them would have answered "not found", and been paid for). A gap in a merged story, found before the live attack runs. The same story fixed a second defect in a merged story: `record.py` numbered repeats from 1 with no check for an existing recording, so the variance runs would have overwritten the scored run. The orchestrator found it before the freeze. Both were fixed in PR #96.
- #108 and #109: five tests and a product defect that would have failed once the test split was opened: two tests in `tests/docs/test_labels_card.py`, three in `tests/viewer/test_build.py`, and `viewer.build` itself, which raised "S-121 is not a dev case" when given no case list. Found before the split was opened. Fixed.
- #81: RT-25 was marked fixed while 11 close variants still merged past the guard. Found by the final review and filed 16 seconds after the merge. It is now RT-32, open, high.
- The red team's 34 findings are a separate count: they are attacks that were looked for, not defects that escaped. 22 open (1 high, 16 medium, 5 low) and 12 fixed. See `results/report.md`.
- Reviewers also filed many `follow-up` issues before merge. They are not counted here.

### Guardrails loosened
One line each, from the pull requests' files and `decisions/`:
- PR #29 (17 Dec, 19:49Z). Rewrote the shell guard so it judges what a command does and not which words it contains: a review comment may now name `gh pr merge`. Also narrowed what blocks a merge to serious findings only (the rest become follow-ups). It also tightened: it made `letter.py` and `scripts/census.py` protected, added the census, and closed three red-team holes.
- PR #30 (17 Dec, 19:59Z). Fixed a guard test that depended on the checked-out branch, and added one sentence to the reviewer's instructions about breaking protected files in a copy.
- PR #80 (18 Dec, 17:35Z). Made the merge script read a test file as code, so a string that names a skip no longer blocks a merge. Stopped a failed test-split gate from turning CI red (it is reported instead). Added a key check to `live.py`. Closed RT-25 and RT-26 in the guard.

### Guardrails gone round
One, #128 (open). During a live-attack story (PR #123) the shell guard blocked a chained command that wrote two files. The agent then wrote the same two files with another tool and said so in its pull request. Neither file touched a key. The rule said not to look for another way, and the agent did.

## Other things the run measured
- Main's CI was red 5 times: 6e715aa (the redaction job, the first Gate 1 merge), dc3e320 (PR #29, a guard test that depended on the branch, fixed by PR #30), and the three in #94. Three of the five were one test, and it took until after the third merge to notice. Main's CI is now green on 89c7b97. Source: GitHub runs.
- Review rounds. `scripts/metrics.py` counts reviewer verdicts that asked for changes, per pull request. Its "0" means no changes were requested, not that nobody reviewed. Across the 32 merged pull requests it counts 42 such rounds. 18 pull requests had none. Source: `scripts/metrics.py`, 18 Dec.
- Most lanes working at once: 6 (agent, scoring, review, viewer, redteam, docs). Source: `scripts/metrics.py`.
- Red team, live: 0 of 24 live attack runs succeeded, on 8 cases. The model stopped them, not code. RT-31 is open: if a model obeys a document, code still writes the letter. Source: `redteam/results.json`.
- Red team, register: 22 open findings (1 high), 12 fixed. Source: `redteam/findings.py`.

## Live spend
Source: `results/spend.jsonl`, failed runs included, dollars at list prices. The caps are 260 runs and $20 (`scoring/caps.json`).
- 204 attempts: 176 finished, 28 failed. $4.28 in all.
- The 28 failed runs were the first batch, refused with HTTP 401 before any recording was made. They cost $0 and counted against the 260.
- Console spend, from the architect's own account: $4.28, stated at Gate 2 (`decisions/gate-2.md`). It matches the list-price figure above.

## Not known yet
- The time spent clearing the second run's blocks.
- The time of publish-ready. It will be the merge of P1 and cannot be read from anything yet.
- Working time apart from waiting time.
- Defects found after merge: not counted, only listed above.

## The main lesson
INFERENCE, accepted by the architect at Gate 2 (`decisions/gate-2.md`). The shell guard lists forbidden commands, and each round of the red team found new forms that got past it: RT-25, then its eleven variants in RT-32. A list can't win that race. For the next build, give the agents their own GitHub account and require the architect's approval on `main`. Then GitHub refuses a merge nobody approved, whatever command an agent runs. The guard stays, to catch mistakes early.
