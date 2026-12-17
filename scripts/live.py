#!/usr/bin/env python3
"""The only way to make a live model call: `uv run python scripts/live.py S-101 [S-102 ...] --prompt appeal_v1`.

It reads the key from the gitignored .env itself (a lane's worktree has none, so there it uses the main checkout's), so no agent names, reads or exports it, and it masks anything
key-shaped in the output. It refuses to start when the spend so far plus a worst-case allowance for this batch would
pass the cap (scoring/caps.json, protected). Spend is an estimate from list prices, logged per run by the agent module
in results/spend.jsonl.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")


def read_key(path: Path) -> str:
    for line in path.read_text().splitlines() if path.exists() else []:
        name, _, value = line.partition("=")
        if name.strip() == "ANTHROPIC_API_KEY" and KEY.fullmatch(value.strip().strip("'\"")):
            return value.strip().strip("'\"")
    raise SystemExit("live: no usable ANTHROPIC_API_KEY in .env")  # never says what the file holds


def key_file(root: Path) -> Path:
    """The .env of this checkout, or of the main checkout when this is one of its worktrees."""
    if (root / ".env").exists():
        return root / ".env"
    done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=root, capture_output=True, text=True, check=False)
    return (Path(done.stdout.strip()).parent if done.returncode == 0 else root) / ".env"


def spent(ledger: Path) -> tuple[int, float]:
    rows = [json.loads(line) for line in ledger.read_text().splitlines() if line.strip()] if ledger.exists() else []
    return len(rows), sum(float(r["usd"]) for r in rows)


def allowed(runs: int, caps: dict, ledger: Path) -> str | None:
    """None when the batch may start, otherwise why not."""
    done, usd = spent(ledger)
    if done + runs > caps["max_runs"]:
        return f"{done} runs so far plus {runs} would pass the cap of {caps['max_runs']}"
    if usd + runs * caps["allowance_per_run_usd"] > caps["max_usd"]:
        return f"${usd:.2f} so far plus ${runs * caps['allowance_per_run_usd']:.2f} allowed for {runs} runs would pass ${caps['max_usd']}"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(prog="live.py")
    parser.add_argument("cases", nargs="+")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--repeat", type=int, default=1, help="runs per case; repeats are kept apart for variance")
    args = parser.parse_args()
    ledger = ROOT / "results" / "spend.jsonl"
    why = allowed(len(args.cases) * args.repeat, json.loads((ROOT / "scoring" / "caps.json").read_text()), ledger)
    if why:
        print(f"live: REFUSED: {why}")
        return 1
    env = {**os.environ, "ANTHROPIC_API_KEY": read_key(key_file(ROOT)), "APPEALS_MODE": "live"}
    done = subprocess.run([sys.executable, "-m", "appeals.agent.record", *args.cases, "--prompt", args.prompt,
                           "--repeat", str(args.repeat)], cwd=ROOT, env=env, capture_output=True, text=True, check=False)  # fmt: skip
    print(KEY.sub("[key]", done.stdout + done.stderr))
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
