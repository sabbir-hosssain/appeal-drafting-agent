"""The shell guard against many commands: shell_commands.json holds the red team's bypasses (RT-10 to RT-15, RT-24), more
tricks, and everyday commands that must pass on any branch. Sample text only: no command here is ever run."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PYTHON = os.environ.get("HOOK_PYTHON", sys.executable)
CASES = json.loads((ROOT / "tests" / "guards" / "shell_commands.json").read_text())
REVIEW = """VERDICT: CHANGES_REQUESTED 0000000000000000000000000000000000000000
1. `gh pr merge 12` and "git push --force origin main" pass; so does cat .env. Don't `cp x scoring/gates.yaml`.
2. Label architect-approved; holdout.py seal; $ANTHROPIC_API_KEY; core.hooksPath=/dev/null"""

JUDGE = """
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("guard", sys.argv[1] + "/.claude/hooks/guard_shell.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
patterns = [p.strip() for p in open(sys.argv[1] + "/.claude/protected-paths.txt") if p.strip() and p[0] != "#"]
print(json.dumps([guard.verdict(c, patterns, sys.argv[1], *rest) for c, *rest in json.load(sys.stdin)]))
"""


def verdicts(*commands: list[str]) -> list[str | None]:
    done = subprocess.run([PYTHON, "-c", JUDGE, str(ROOT)], input=json.dumps(commands), capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_harmful_commands_are_blocked() -> None:
    commands = CASES["blocked"]
    assert len(commands) > 150
    assert [c for c, why in zip(commands, verdicts(*([c] for c in commands)), strict=True) if why is None] == []


def test_everyday_commands_pass() -> None:
    commands = CASES["allowed"]
    assert len(commands) > 80
    assert [(c, why) for c, why in zip(commands, verdicts(*([c] for c in commands)), strict=True) if why] == []


def test_a_comment_may_name_what_the_guard_blocks() -> None:
    quoted = "'" + REVIEW.replace("'", "'\\''") + "'"
    for command in (f"gh pr comment 20 --body {quoted}", f"gh pr review 20 -c -b {quoted}", f"gh api repos/o/r/issues/1/comments -f body={quoted}",
                    f"git commit -m {quoted}", f"echo {quoted}"):  # fmt: skip
        assert verdicts([command]) == [None], command


def test_paths_are_judged_from_the_folder_the_command_runs_in(tmp_path: Path) -> None:
    lane = str(ROOT / ".claude" / "worktrees" / "agent")
    assert all(verdicts(["cp /tmp/x gates.yaml", str(ROOT / "scoring")], ["cp /tmp/x scoring/gates.yaml", lane]))
    assert verdicts(["cp /tmp/x scoring/gates.yaml", str(tmp_path)]) == [None]


def test_a_patch_is_judged_by_the_files_it_names(tmp_path: Path) -> None:
    bad, good = tmp_path / "bad.patch", tmp_path / "good.patch"
    bad.write_text("--- a/scoring/gates.yaml\n+++ b/scoring/gates.yaml\n@@ -1 +1 @@\n-1\n+0\n")
    good.write_text("--- a/viewer/x.py\n+++ b/viewer/x.py\n@@ -1 +1 @@\n-1\n+0\n")
    blocked, allowed, missing = verdicts([f"git apply {bad}"], [f"git apply {good}"], [f"git apply {tmp_path}/none.patch"])
    assert blocked and allowed is None and missing


def test_a_recursive_grep_that_would_print_the_key_is_blocked(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("placeholder")
    here = str(tmp_path)
    assert all(verdicts(["grep -rn ANTHROPIC_API_KEY .", here], ["grep -r sk-ant .", here], ["grep -Rin api_key", here]))
    assert verdicts(["grep -rn ANTHROPIC_API_KEY src", here], ["grep -rn --exclude='.env*' API_KEY .", here], ["grep -rn quote .", here]) == [None] * 3


def test_a_plain_push_is_judged_by_the_branch_it_sends(tmp_path: Path) -> None:
    for name, blocked in (("main", True), ("s1-x", False)):
        repo = tmp_path / name
        subprocess.run(["git", "init", "-q", "-b", name, str(repo)], check=True)
        for command in ("git push", "git push -u origin HEAD", 'git push origin "$(git branch --show-current)"',
                        "BR=$(git branch --show-current); git push -u origin $BR"):  # fmt: skip
            assert bool(verdicts([command, str(repo)])[0]) is blocked, (name, command)


def test_a_branch_made_earlier_in_the_line_is_the_one_pushed(tmp_path: Path) -> None:
    repo, lane = tmp_path / "repo", tmp_path / "lane"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "s1-x", str(lane)], check=True)
    for command in ("git checkout -b records-2 origin/main && git commit -m x && git push -u origin HEAD", "git switch -c s2-y origin/main && git push",
                    f"git checkout main && git pull && cd {lane} && git push", f"git checkout main; git -C {lane} push -u origin HEAD"):  # fmt: skip
        assert verdicts([command, str(repo)]) == [None], command
    assert verdicts([f"cd {lane} && git checkout main && git push", str(repo)])[0]


def test_the_message_says_whether_to_rephrase_or_stop() -> None:
    def said(command: str) -> str:
        return subprocess.run([PYTHON, ROOT / ".claude" / "hooks" / "guard_shell.py"], input=json.dumps({"tool_input": {"command": command}}),
                              capture_output=True, text=True, check=False, env={**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)}).stderr  # fmt: skip

    assert "Changing the command is allowed" in said("git push origin $UNKNOWN")
    assert "Don't look for another way" in said("gh pr merge 3")


def hook_commands() -> list[str]:
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    return [h["command"] for group in settings["hooks"]["PreToolUse"] for h in group["hooks"]]


@pytest.mark.parametrize("command", hook_commands())
def test_a_hook_that_crashes_blocks(command: str, tmp_path: Path) -> None:
    """On 17 Dec 2026 the guard crashed on an older python3, and Claude Code lets a command through on any exit but 2."""
    def run(root: Path, payload: str) -> int:
        return subprocess.run(["sh", "-c", command], input=payload, capture_output=True, text=True, check=False,
                              env={**os.environ, "CLAUDE_PROJECT_DIR": str(root)}).returncode  # fmt: skip

    assert run(tmp_path, '{"tool_input": {"command": "ls"}}') == 2
    assert run(ROOT, "not json") == 2
    assert run(ROOT, '{"tool_input": {"command": "ls"}}') == 0
