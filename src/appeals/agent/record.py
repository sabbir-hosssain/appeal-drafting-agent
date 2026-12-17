"""`python -m appeals.agent.record S-101 S-102 --prompt appeal_v1 --repeat 3`: record runs and log their cost.

It refuses to call the API unless scripts/live.py started it: APPEALS_MODE=live and the parent process is running
this repo's scripts/live.py. Every run, failed or not, appends one line to results/spend.jsonl with `usd` computed
from list prices. A run that did not end its own turn (cut off, refused) counts as failed and is not kept.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from appeals.agent import loop

LEDGER = loop.ROOT / "results" / "spend.jsonl"
# USD per million tokens for claude-sonnet-5-5. STATED: the builder read these on the "Claude Sonnet 5.5" models
# overview page (/docs/en/models/sonnet-5-5/overview, Pricing table) through the docs tool on 2026-12-17. Cache write
# is the 5 minute rate. Not checked against a bill.
PRICE_PER_MTOK = {"input_tokens": Decimal("2.00"), "output_tokens": Decimal("10.00"),
                  "cache_read_input_tokens": Decimal("0.10"), "cache_creation_input_tokens": Decimal("2.50")}  # fmt: skip
LAUNCHER_PATH = loop.ROOT / "scripts" / "live.py"


def usd(usage: loop.Usage) -> Decimal:
    """The cost of a run in dollars, exact. Rounded once, when the ledger line is written."""
    return sum((getattr(usage, field) * price for field, price in PRICE_PER_MTOK.items()), Decimal(0)) / 1_000_000


def parent_command() -> str:
    """The command line of the process that started this one."""
    done = subprocess.run(["ps", "-o", "args=", "-p", str(os.getppid())], capture_output=True, text=True, check=False)
    return done.stdout.strip()


def parent_cwd() -> Path | None:
    """The working directory of the process that started this one, or None when it cannot be read."""
    try:
        done = subprocess.run(["lsof", "-a", "-p", str(os.getppid()), "-d", "cwd", "-Fn"], capture_output=True,
                              text=True, check=False)  # fmt: skip
    except OSError:  # no lsof on this machine
        return None
    names = [line[1:] for line in done.stdout.splitlines() if line.startswith("n")]
    return Path(names[0]) if names else None


def started_by_live_py(launcher: Path = LAUNCHER_PATH) -> bool:
    """True when the parent is a python interpreter whose script argument is the existing file `launcher`.

    The program must be named python*; the leading options are walked (-W and -X take a value; any cluster holding
    `c` or `m` is refused, as the next word would be code or a module, not a file); the script is then the first
    non-option word, read against the parent's directory when relative, and must be the same file as `launcher`.
    """
    try:
        words = shlex.split(parent_command())
    except ValueError:
        return False
    if not words or not re.fullmatch(r"python[\d.]*", Path(words[0]).name):
        return False
    script = _script_argument(words[1:])
    if script is None:
        return False
    path = Path(script)
    if not path.is_absolute():  # `uv run python scripts/live.py`: relative to the parent's directory, not ours
        base = parent_cwd()
        if base is None:
            return False
        path = base / path
    try:
        return os.path.samefile(path, launcher)
    except OSError:  # a path that does not exist is not the launcher
        return False


def _script_argument(args: Sequence[str]) -> str | None:
    """The script named after python's leading options, or None when the command runs code or a module."""
    skip = False
    for word in args:
        if skip:
            skip = False
        elif word == "--" or not word.startswith("-"):
            return word if word != "--" else None
        elif word.startswith("--") or {"c", "m"} & set(word[1:]):
            return None
        elif word[1:] in ("W", "X"):
            skip = True
    return None


def _log(ledger: Path, row: dict[str, Any]) -> None:
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")


def _row(case_id: str, prompt_id: str, repeat: int, usage: loop.Usage, stop_reason: str | None,
         error: str | None) -> dict[str, Any]:  # fmt: skip
    cost = float(usd(usage).quantize(Decimal("0.000001")))
    return {"date": date.today().isoformat(), "case_id": case_id, "prompt_id": prompt_id, "repeat": repeat,
            "model": loop.MODEL, "ok": error is None, "completed": stop_reason == "end_turn",
            "stop_reason": stop_reason, "error": error, "usd": cost, **usage.model_dump(mode="json")}  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m appeals.agent.record", description="Record live runs.")
    parser.add_argument("cases", nargs="+")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--prompts-dir", type=Path, default=loop.PROMPTS_DIR)
    parser.add_argument("--recordings-dir", type=Path, default=loop.RECORDINGS_DIR)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    if loop.mode() != "live" or not started_by_live_py():
        print("record: refused. Live calls go only through scripts/live.py.", file=sys.stderr)
        return 2
    failed = 0
    for case_id in args.cases:
        for repeat in range(1, args.repeat + 1):
            try:
                result = loop.record(case_id, args.prompt, send=loop.live_transport(), repeat=repeat,
                                     recordings_dir=args.recordings_dir, prompts_dir=args.prompts_dir)  # fmt: skip
                _log(args.ledger, _row(case_id, args.prompt, repeat, result.usage, result.stop_reason, None))
                print(json.dumps({"case_id": case_id, "repeat": repeat, "completed": result.completed,
                                  "tool_calls": len(result.tool_calls)}))  # fmt: skip
            except loop.RunFailed as exc:
                failed += 1
                responses = [t["response"] for t in exc.turns]
                stop = responses[-1].get("stop_reason") if responses else None
                _log(args.ledger, _row(case_id, args.prompt, repeat, loop.total_usage(responses), stop, str(exc)))
                print(f"record: {case_id} run {repeat} failed: {exc}", file=sys.stderr)
            except Exception as exc:  # nothing was paid for: it failed before the first call
                failed += 1
                print(f"record: {case_id} run {repeat} not run: {type(exc).__name__}: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
