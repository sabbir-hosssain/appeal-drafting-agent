#!/usr/bin/env python3
"""PreToolUse hook: block Edit/Write on protected paths. Exit 2 = block (stderr is shown to the agent).
Writes made through Bash are guard_shell.py's job; CI and merge_pr.py are the backstop."""
import fnmatch
import json
import os
import re
import sys
from pathlib import Path

root = Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")).resolve()
payload = json.load(sys.stdin)
target = payload.get("tool_input", {}).get("file_path") or payload.get("tool_input", {}).get("notebook_path")
if not target:
    sys.exit(0)
full = Path(target).resolve()
if full.name in (".env", ".redaction-denylist", ".appeal-holdout-key"):
    print("BLOCKED: agents never touch the key, denylist or holdout-key files.", file=sys.stderr)
    sys.exit(2)
try:
    rel = full.relative_to(root).as_posix()
except ValueError:
    sys.exit(0)
rel = re.sub(r"^\.claude/worktrees/[^/]+/", "", rel)  # a lane's worktree holds the same files

patterns = [line.strip() for line in (root / ".claude/protected-paths.txt").read_text().splitlines()
            if line.strip() and not line.startswith("#")]
if any(fnmatch.fnmatch(rel, p) for p in patterns):
    print(f"BLOCKED: {rel} is a protected path. Open a blocked:architect issue instead "
          f"(see docs/HARNESS_DESIGN.md §4).", file=sys.stderr)
    sys.exit(2)
sys.exit(0)
