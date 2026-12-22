# Gate 2: the publish decision (18 Dec 2026)

Tags: FACT (source) · STATED (architect, in chat) · INFERENCE. Part of #19.

Architect minutes: 30 for the Gate 2 review, 10 for watching the run (STATED). Not recorded: the time spent clearing the second run's blocks.
Published: 22 Dec 2026, between 14:23Z and 14:53Z. INFERENCE: GitHub's event log stamps the "made public" event 17 Dec 15:50Z, but places it between the merges of #162 (14:23Z) and #163 (opened 14:53Z), and the repo was checked private on 18 Dec and on the morning of 22 Dec.
Console spend: $4.28 (STATED), the same as the list-price total in `results/spend.jsonl`.

| Date | Decision | Why | Reversible? |
|---|---|---|---|
| 2026-12-18 | Publish, after deleting the workflow run logs and rerunning the leak scan on the architect's machine. STATED. | The scan's only denylist matches were GitHub's own text in its job setup logs (`docs/gate-2-packet.md` section 8). Deleting the logs removes them | Publishing can't be undone; the rest can |
| 2026-12-18 | The 22 open red-team findings are published as written. STATED. | They describe gaps in this demo's own agent guardrails, each pinned by a test. Stated limits are part of the demo | Yes |
| 2026-12-18 | No protected file is fixed before publishing, and `main` doesn't require an approval. STATED. | The build is over, so no agent runs against the repo. Every agent uses the architect's account, and GitHub doesn't let an author approve their own pull request, so a required approval would stop every merge | Yes |
| 2026-12-18 | No blind second labeller for the 8 attack cases (#89) before publishing. STATED. | The attack result counts letters wrongly written, not matches with labels, and the packet says who labelled the cases | Yes |
| 2026-12-18 | The main lesson for the next build: give the agents their own GitHub account and require the architect's approval on `main`. INFERENCE, recommended by Claude and accepted. | A guard that lists forbidden commands keeps losing to new forms (RT-25, then RT-32). GitHub can enforce an approval; a shell guard can't | Yes |
