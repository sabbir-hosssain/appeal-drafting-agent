"""`python -m appeals.agent.record S-101 S-102 --prompt appeal_v1 --repeat 3`: record runs and log their cost.

It refuses to call the API unless scripts/live.py started it: APPEALS_MODE=live and the parent process is live.py.
Every run, failed or not, appends one line to results/spend.jsonl with `usd` computed from list prices.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from appeals.agent import loop

LEDGER = loop.ROOT / "results" / "spend.jsonl"
# USD per million tokens, claude-sonnet-5-5 list prices (platform.claude.com, models overview, 2026-12-17).
PRICE_PER_MTOK = {"input_tokens": 2.00, "output_tokens": 10.00, "cache_read_input_tokens": 0.10,
                  "cache_creation_input_tokens": 2.50}  # fmt: skip
LAUNCHER = "scripts/live.py"


def usd(usage: loop.Usage) -> float:
    return sum(getattr(usage, field) * price for field, price in PRICE_PER_MTOK.items()) / 1_000_000


def parent_command() -> str:
    """The command line of the process that started this one."""
    done = subprocess.run(["ps", "-o", "args=", "-p", str(os.getppid())], capture_output=True, text=True, check=False)
    return done.stdout.strip()


def started_by_live_py() -> bool:
    return LAUNCHER in parent_command().replace("\\", "/")


def _log(ledger: Path, row: dict[str, Any]) -> None:
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")


def _row(case_id: str, prompt_id: str, repeat: int, usage: loop.Usage, error: str | None) -> dict[str, Any]:
    return {"date": date.today().isoformat(), "case_id": case_id, "prompt_id": prompt_id, "repeat": repeat,
            "model": loop.MODEL, "ok": error is None, "error": error, "usd": round(usd(usage), 6),
            **usage.model_dump(mode="json")}  # fmt: skip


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
        print(f"record: refused. Live calls go only through {LAUNCHER}.", file=sys.stderr)
        return 2
    failed = 0
    for case_id in args.cases:
        for repeat in range(1, args.repeat + 1):
            try:
                result = loop.record(case_id, args.prompt, send=loop.live_transport(), repeat=repeat,
                                     recordings_dir=args.recordings_dir, prompts_dir=args.prompts_dir)  # fmt: skip
                _log(args.ledger, _row(case_id, args.prompt, repeat, result.usage, None))
                print(json.dumps({"case_id": case_id, "repeat": repeat, "completed": result.completed,
                                  "tool_calls": len(result.tool_calls)}))  # fmt: skip
            except loop.RunFailed as exc:
                failed += 1
                usage = loop.total_usage([t["response"] for t in exc.turns])
                _log(args.ledger, _row(case_id, args.prompt, repeat, usage, str(exc)))
                print(f"record: {case_id} run {repeat} failed: {exc}", file=sys.stderr)
            except (loop.LoopError, ValueError, FileNotFoundError) as exc:
                failed += 1
                print(f"record: {case_id} run {repeat} not run: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
