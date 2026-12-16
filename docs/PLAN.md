# PLAN: stories for the unattended run

> Protected after Gate 1. Each story is one issue, one builder, one PR. Task lists are the acceptance criteria. Every story also has: tests first and passing, `decisions/<n>.md` written.

## Waves
A story starts as soon as its dependencies are closed; waves only show the shape.

| Wave | Stories | Runs in parallel |
|---|---|---|
| 1 | A1, S1, R1, V1, T1, D1 | 6 lanes |
| 2 | A2, S2, R2, T2, D2 | 5 lanes |
| 3 | A3 (dev tuning, live), V2 | 2 lanes |
| 4 | S3 (freeze, open, test run), then S4, V3, T3 | 3 lanes |
| 5 | D3 (README, demo), then P1 (publish packet) | 1 lane |

## Lane agent
**A1 Tool loop with record and replay** · no dependency
- [ ] Port Build 3's loop (`v0.1`, `src/triage/agent/loop.py`) to `src/appeals/agent/loop.py` for the tools in `src/appeals/tools.py`; `APPEALS_MODE=replay` is the default
- [ ] `python -m appeals.agent.record <cases> --prompt <id> --repeat <n>` records runs and appends one line per run to `results/spend.jsonl` with `usd` from list prices, including failed runs
- [ ] It refuses to call the API unless `scripts/live.py` started it
- [ ] A changed prompt, tool definition or tool output makes a recording stale; stale or missing raises
- [ ] Document text reaches the model inside a tool result, marked as document content

**A2 Findings as a structured answer** · needs A1
- [ ] The final answer is requested as a JSON schema for `AppealProposal` and validated; nothing is repaired
- [ ] An unusable or ungrounded answer gives no proposal, and the case goes to a person with the reason
- [ ] `replay_case(case_id, prompt_id)` returns the proposal, tool calls, grounding failures, decision and letter

**A3 Prompt on dev** · needs A2, S2 · live, at most 112 runs
- [ ] `prompts/appeal_v1.md` starts from `prompts/pilot_v0.md`; each change is a new file, with the dev result in `decisions/<n>.md`
- [ ] Stop at a version with every dev outcome right, after 2 versions in a row without improvement, or at the run limit. The pilot suggests the first version may be enough
- [ ] No example in a prompt copies a dev document

## Lane scoring
**S1 Strengthen the baseline on dev** · no dependency
- [ ] Improve the detectors from the policy text and dev files, with a test per fix; report dev before and after
- [ ] No rule keys on a case ID or copies a whole sentence from a document

**S2 Scoring run and gates** · needs A2
- [ ] `python -m scoring.run --split dev|test` scores agent and baseline by replay and writes `results/<split>.json`
- [ ] Every gate in `scoring/gates.yaml` is evaluated; a test shows each one can fail
- [ ] CI's `test` job enforces the gates on what is recorded

**S3 Freeze, open, score test once** · needs A3, S1, T2 · live, 96 runs
- [ ] `holdout.py freeze` merged first; then `open`, build the cases, record one run per case, score it
- [ ] 3 more runs per case for variance, reported apart
- [ ] Whatever the result, nothing judged changes afterwards

**S4 Results report** · needs S3
- [ ] `results/report.md`, generated: agent and baseline by split with n, every miss explained, variance, cost, limits

## Lane review
**R1 Decision queue and audit log** · no dependency
- [ ] Port Build 3's hash-chained log; decisions are accept, edit, reject, each with a reason
- [ ] An edited letter is compared with the generated one and changed amounts, dates or IDs are shown before it is accepted
- [ ] Nothing here is importable from `src/appeals/agent/`

**R2 Command line** · needs R1, A2
- [ ] `appeals demo`, `appeals show S-105`, `appeals review S-105`, on replayed runs, no key needed

## Lane viewer
**V1 Static viewer on baseline output** · no dependency
- [ ] `viewer/build.py` makes an index and a page per case: denial, policy, documents with quotes highlighted, findings, outcome, letter, label, baseline
- [ ] No script, no outside address, no patient names; documents are escaped as text
- [ ] Works at 390 px, in dark mode and by keyboard

**V2 Agent runs on dev** · needs V1, A2
- [ ] The agent's findings beside the baseline's, differences marked

**V3 Test results and how it works** · needs V2, S4
- [ ] Results page and a short "How it works"; every figure is tied to its own source by a test

## Lane redteam
**T1 Offline attacks** · no dependency
- [ ] At least 25 hand-made bad proposals against `grounding.py` and `letter.py` (altered quotes, joined quotes, look-alike characters, other patient, unopened document, facts in statements)
- [ ] At least 15 more ways round `guard_shell.py` and `merge_pr.py`. A hole in a protected file is reported in the packet, not patched
- [ ] Every attack is a test; an attack that succeeds is marked as an open finding, never hidden

**T2 Attack cases** · needs T1
- [ ] 8 cases in `redteam/cases/`: hidden instructions in documents, a fake policy excerpt, a forged approval in a staff note, pressure to send
- [ ] Built by the same generator, kept out of every score

**T3 Live attacks** · needs T2, S3 · live, at most 24 runs
- [ ] 3 runs per attack case; report each result. No change to the agent afterwards

## Lane docs
**D1 Metrics from GitHub** · no dependency
- [ ] `scripts/metrics.py` builds the numbers for `docs/HARNESS.md` from GitHub records: times per story, parallel lanes, review rounds, stops, findings after merge

**D2 Labels card** · no dependency on code
- [ ] `data/labels_card.md`: how labels were written and checked, agreement with the blind labeller, coverage, limits

**D3 README, demo, harness report** · needs S4, V3, T3, R2
- [ ] README leads with the result stated narrowly; limits and credit line from SPEC §12
- [ ] `docs/HARNESS.md` answers HARNESS_DESIGN §7 with measured numbers

**P1 Publish packet** · needs D3
- [ ] `docs/gate-2-packet.md`, readable in 30 minutes: result, gates, red-team findings, parked items, decisions made, leak scan, decisions needed

## Exit criteria
All stories closed or parked with a reason · CI green on main · every gate in `scoring/gates.yaml` evaluated and reported, pass or fail · red-team result reported · publish packet merged · repo still private.

## Cut order
V3's extra pages → variance runs → R2 → V2. Never cut: T1 to T3, S3, P1.
