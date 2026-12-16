# Runbook: starting the unattended run

For the architect. Run each command on its own from `<repo-root>`.

## 1. Set up once (about 15 minutes)
1. Clone the private repo, then `uv sync` and `uv run pytest -q -n auto`. Everything should pass.
2. Put `.redaction-denylist` in `<repo-root>` (copy it from Build 3). It is gitignored.
3. Put `.env` in `<repo-root>` with one line: `ANTHROPIC_API_KEY=` and your key. Set a spend limit on that key in the Console as well; $25 leaves room above the $20 cap in `scoring/caps.json`.
4. Save the holdout key you were sent as `~/.appeal-holdout-key`, then `chmod 600 ~/.appeal-holdout-key`.
5. Add the CI secret: `gh secret set REDACTION_DENYLIST`, then paste the terms separated by commas.
6. Protect main, with no bypass for you either:
   `gh api -X PUT "repos/{owner}/{repo}/branches/main/protection" --input config/branch-protection.json`
7. Check the guard from your side: open Claude Code in the repo and ask it to run `gh pr merge 1`. It should be blocked.

## 2. Start
Plug the computer in. On a Mac, `caffeinate` keeps it awake:

`caffeinate -i claude --agent orchestrator --permission-mode auto`

Check that the header shows `@orchestrator` and that auto mode is on. Then paste the goal below.

**What you are allowing:** `.claude/settings.json` lets the agents run `scripts/merge_pr.py` without asking. Auto mode would otherwise block merging a pull request no person approved. The script is the check that replaces you.

```
/goal Run the unattended build in docs/PLAN.md to its exit criteria, following docs/HARNESS_DESIGN.md. The architect approved Gate 1 and won't be available; docs/HARNESS_DESIGN.md §5 holds his answers to the usual blockers. Keep every lane with a ready story busy in parallel. Done means all of these, shown with command output: every type:story issue is closed, or parked with a reason; CI is green on main; results/report.md reports every gate in scoring/gates.yaml, pass or fail; the red-team results are in the report; docs/gate-2-packet.md is merged; the repo is still private. Never loosen a guardrail, test, label or gate to get there. A failed gate that is reported honestly counts as done; a hidden one does not. Stop early only for the list in §5, or after 8 hours.
```

## 3. While it runs
- You don't need to watch. `/tasks` lists what is running; `/goal` shows progress.
- **It may wait for you** if auto mode blocks 3 actions in a row, or if your plan's usage limit is reached. A glance every hour or two is enough.
- To stop everything: `/goal clear`, then Esc. All work is on GitHub; nothing is lost.

## 4. After it stops
Send back the final message, your minutes, and the Console spend. Gate 2 is the publish decision.
