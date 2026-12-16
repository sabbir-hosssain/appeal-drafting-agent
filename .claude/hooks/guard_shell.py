#!/usr/bin/env python3
"""PreToolUse hook on Bash: the shell half of the protected-path rule (Build 3 lesson 12). Exit 2 = block.

It stops an agent's mistakes, not a determined attacker: a pattern match cannot see every way to write a file.
scripts/merge_pr.py and CI check the result on GitHub, whatever the shell did.
"""
import json
import os
import re
import sys
from pathlib import Path

RULES = [
    (r"\bgh\s+pr\s+merge\b|/pulls/\d+/merge\b|mergePullRequest|enablePullRequestAutoMerge|/merges\b",
     "merge only with: uv run python scripts/merge_pr.py <number>"),
    (r"\bgit\b[^;&|]*\bpush\b[^;&|]*(?:\s--force|\s-f\b|\s--mirror|\s--delete|\s\+\S|\s(?:\S+:)?(?:refs/heads/)?main\b)",
     "no force pushes, deletes or pushes to main"),
    (r"--no-verify|core\.hooksPath|disableAllHooks", "hooks stay on"),
    (r"architect-approved", "only the architect uses that label"),
    (r"\bgh\s+(?:secret|auth|ssh-key|gpg-key|repo\s+(?:edit|delete|rename|archive|create))\b|/protection\b|/rulesets\b|"
     r"/actions/(?:secrets|permissions)|visibility=|private=false", "repository settings and credentials are the architect's"),
    (r"\.redaction-denylist|\.appeal-holdout-key|(?<![\w.-])\.env\b(?!\.example)|\bprintenv\b|ANTHROPIC_API_KEY",
     "agents never touch the key, denylist or holdout-key files; live runs go through scripts/live.py"),
    (r"holdout\.py\s+seal|Fernet", "the test split is sealed by the architect"),
]  # fmt: skip
WRITES = re.compile(r"(?:^|[;&|(]\s*|\bxargs\s+|\bsudo\s+)(?:rm|mv|cp|ln|tee|truncate|dd|install|chmod|unlink|shred|patch)\b|"
                    r"\bsed\b[^;&|]*\s-i|\bperl\b[^;&|]*\s-\w*i|(?<![0-9&])>{1,2}(?!&)|\bgit\s+(?:checkout|restore|rm|mv|clean|apply|reset|stash)\b|"
                    r"write_text|write_bytes|open\([^)]*['\"][wa]|unlink\(|rmtree")  # fmt: skip


def verdict(command: str, patterns: list[str]) -> str | None:
    for pattern, why in RULES:
        if re.search(pattern, command):
            return why
    if WRITES.search(command):
        for glob in patterns:
            stem = glob.split("*")[0].rstrip("/")
            if stem and re.search(rf"(?<![\w-]){re.escape(stem)}(?![\w-])", command):
                return f"{glob} is protected; open a blocked:architect issue"
        if re.search(r"\bgit\s+clean\b[^;&|]*-\w*[xX]", command):
            return "git clean -x deletes ignored files such as the denylist"
    return None


def main() -> int:
    command = json.load(sys.stdin).get("tool_input", {}).get("command") or ""
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", "."))
    lines = (root / ".claude/protected-paths.txt").read_text().splitlines()
    why = verdict(command, [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")])
    if why:
        print(f"BLOCKED: {why}. Don't work around this; report it in the PR.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
