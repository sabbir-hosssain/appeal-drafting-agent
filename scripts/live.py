#!/usr/bin/env python3
"""The only way to make a live model call: `uv run python scripts/live.py S-101 [S-102 ...] --prompt appeal_v1`.

It reads the key from the gitignored .env itself (a lane's worktree has none, so there it uses the main checkout's), so no agent names, reads or exports it, and it masks anything
key-shaped in the output. Before a batch it checks the key with a free call, and it stops after two cases in a row fail,
so a bad key or a bad request can't use up the runs. `--check-key` does only the free check. It refuses to start when the spend so far plus a worst-case allowance for this batch would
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
from collections.abc import Callable
from pathlib import Path
from typing import Any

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


def key_problem(key: str, client: Callable[..., Any] | None = None) -> str | None:
    """None when the API accepts the key for this model. Looking up a model is free. Never repeats the key."""
    import anthropic

    from appeals.agent.loop import MODEL

    try:
        (client or anthropic.Anthropic)(api_key=key, max_retries=2).models.retrieve(MODEL)
    except anthropic.APIStatusError as exc:
        if exc.status_code in (401, 403):
            return f"the API refused the key in .env (HTTP {exc.status_code}); the architect must replace it"
        if exc.status_code == 404:
            return f"the API doesn't know the model {MODEL}"
        return f"the API is busy or failing (HTTP {exc.status_code}); the key may be fine, so try again in a few minutes"
    except anthropic.APIError as exc:
        return f"the API can't be reached ({type(exc).__name__}); try again later"
    return None


def run_cases(cases: list[str], one: Callable[[str], int]) -> int:
    """Runs each case. Stops after two failures in a row and says what wasn't run."""
    failed = row = 0
    for i, case in enumerate(cases):
        row = row + 1 if one(case) else 0
        failed += bool(row)
        if row == 2 and cases[i + 1 :]:
            print(f"live: STOPPED after two failures in a row. Not run: {' '.join(cases[i + 1 :])}")
            return 1
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="live.py")
    parser.add_argument("cases", nargs="*")
    parser.add_argument("--prompt")
    parser.add_argument("--repeat", type=int, default=1, help="runs per case; repeats are kept apart for variance")
    parser.add_argument("--check-key", action="store_true", help="only check that the API accepts the key; free")
    args = parser.parse_args()
    if not args.check_key and not (args.cases and args.prompt):
        parser.error("give at least one case and --prompt")
    if args.check_key:
        why = key_problem(read_key(key_file(ROOT)))
        print(f"live: {why}" if why else "live: the API accepts the key")
        return 1 if why else 0
    ledger = ROOT / "results" / "spend.jsonl"
    why = allowed(len(args.cases) * args.repeat, json.loads((ROOT / "scoring" / "caps.json").read_text()), ledger)
    if why:
        print(f"live: REFUSED: {why}")
        return 1
    key = read_key(key_file(ROOT))
    if why := key_problem(key):
        print(f"live: REFUSED, nothing was run: {why}")
        return 1
    env = {**os.environ, "ANTHROPIC_API_KEY": key, "APPEALS_MODE": "live"}

    def one(case: str) -> int:
        done = subprocess.run([sys.executable, "-m", "appeals.agent.record", case, "--prompt", args.prompt,
                               "--repeat", str(args.repeat)], cwd=ROOT, env=env, capture_output=True, text=True, check=False)  # fmt: skip
        print(KEY.sub("[key]", done.stdout + done.stderr), flush=True)
        return done.returncode

    return run_cases(args.cases, one)


if __name__ == "__main__":
    sys.exit(main())
