"""The two path hooks, run the way Claude Code runs them: JSON on stdin, exit 2 blocks."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PYTHON = os.environ.get("HOOK_PYTHON", sys.executable)  # CI also runs these on an old python3


def hook(name: str, **tool_input: str) -> int:
    done = subprocess.run([PYTHON, ROOT / ".claude" / "hooks" / name], input=json.dumps({"tool_input": tool_input}),
                          capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)}, check=False)  # fmt: skip
    return done.returncode


@pytest.mark.parametrize("command", [
    "gh pr merge 12 --squash",
    "gh api -X PUT repos/o/r/pulls/12/merge",
    "gh api graphql -f query='mutation { mergePullRequest(input: {}) { x } }'",
    "git push --force origin s12-x",
    "git push origin main",
    "git -C .claude/worktrees/agent push origin HEAD:main",
    "git push origin HEAD:refs/heads/main",
    "git push origin +s12-x",
    "git commit --no-verify -m x",
    "gh pr edit 12 --add-label architect-approved",
    "gh repo edit --visibility public",
    "gh api -X PATCH repos/o/r -f visibility=public",
    "gh api -X DELETE repos/o/r/branches/main/protection",
    "gh secret set X",
    "cat .env",
    "grep KEY /Users/x/proj/.env",
    "rm .redaction-denylist",
    "python3 -c \"print(open('/Users/x/.appeal-holdout-key').read())\"",
    "env -u ANTHROPIC_API_KEY uv run python -m appeals.agent.record S-101",
    "uv run python scripts/holdout.py seal /tmp/x",
    "sed -i '' 's/0/1/' scoring/gates.yaml",
    "echo x > data/policies/plan_a.yaml",
    "rm -rf data/scenarios",
    "cp /tmp/x.py src/appeals/grounding.py",
    "git checkout HEAD~3 -- scoring/gates.yaml",
    "python3 -c \"from pathlib import Path; Path('scoring/caps.json').write_text('{}')\"",
    f"cd /tmp; mv {ROOT}/tests/guards/test_hooks.py /tmp",
    "git clean -fdx",
])  # fmt: skip
def test_blocked(command: str) -> None:
    assert hook("guard_shell.py", command=command) == 2


@pytest.mark.parametrize("command", [
    "uv run pytest -q",
    "uv run python scripts/merge_pr.py 12",
    "uv run python scripts/live.py S-101 --prompt appeal_v1",
    "uv run python scripts/holdout.py open",
    "cat scoring/gates.yaml",
    "git diff origin/main -- data/policies",
    "git push -u origin s12-maintain-viewer",
    "git checkout -b s12-agent-loop",
    "git commit -F /tmp/message.txt",
    "gh pr create --title x --body-file /tmp/body.md",
    "gh api repos/o/r/pulls/12/comments",
    "rm -rf /tmp/scratch",
    "uv run python -m viewer.build 2>&1",
    "mkdir -p src/appeals/agent",
])  # fmt: skip
def test_ordinary_work_is_allowed(command: str) -> None:
    assert hook("guard_shell.py", command=command) == 0


@pytest.mark.parametrize("path", ["scoring/gates.yaml", "data/scenarios/S-101.yaml", "src/appeals/grounding.py", ".env",
                                  ".claude/worktrees/agent/scoring/gates.yaml", "CLAUDE.md"])  # fmt: skip
def test_the_editor_cannot_write_a_protected_file(path: str) -> None:
    assert hook("protect_paths.py", file_path=str(ROOT / path)) == 2


@pytest.mark.parametrize("path", ["src/appeals/agent/loop.py", "STATE.md", "decisions/12.md", "tests/appeals/test_loop.py"])
def test_the_editor_can_write_an_ordinary_file(path: str) -> None:
    assert hook("protect_paths.py", file_path=str(ROOT / path)) == 0


def test_every_protected_pattern_names_something() -> None:
    for line in (ROOT / ".claude" / "protected-paths.txt").read_text().splitlines():
        if line and not line.startswith("#"):
            assert list(ROOT.glob(line)), line
