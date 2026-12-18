"""Variance of the agent: python -m scoring.variance --split dev|test --prompt <id>.

Replays runs 2 to 4 of every case in a split and writes results/<split>_variance.json, apart from the scored run 1
(docs/SPEC.md section 8: more runs measure variance and never replace the scored one). No model call: a missing or
stale recording raises and nothing is written (invariant 7). Record the runs first with
`scripts/live.py <cases> --prompt <id> --repeat 4`, which keeps run 1.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from appeals.agent import case_run, loop
from appeals.score import CaseScore, case_ids, score_case, summary

RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"
REPEATS = (2, 3, 4)


def _score_run(ids: Sequence[str], prompt_id: str, repeat: int, recordings_dir: Path,
               prompts_dir: Path) -> list[CaseScore]:  # fmt: skip
    scores = []
    for cid in ids:
        result = case_run.replay_case(cid, prompt_id, repeat=repeat, recordings_dir=recordings_dir,
                                      prompts_dir=prompts_dir)  # fmt: skip
        scores.append(score_case(cid, result.proposal, grounded=not result.grounding_failures))
    return scores


def build(split: str, prompt_id: str, *, ids: Sequence[str] | None = None,
          recordings_dir: Path = loop.RECORDINGS_DIR, prompts_dir: Path = loop.PROMPTS_DIR) -> dict[str, Any]:  # fmt: skip
    """Replay runs 2 to 4. Raises on a missing or stale recording, or when the split has no built cases."""
    chosen = list(ids or case_ids(split))
    if not chosen:
        raise SystemExit(f"no built cases for the {split} split")
    per_run = {n: _score_run(chosen, prompt_id, n, recordings_dir, prompts_dir) for n in REPEATS}
    differing = []
    for i, cid in enumerate(chosen):
        outcomes = {str(n): per_run[n][i].proposed for n in REPEATS}
        if len(set(outcomes.values())) > 1:
            differing.append({"case_id": cid, "expected": per_run[REPEATS[0]][i].expected, "outcomes": outcomes})
    return {
        "split": split,
        "n": len(chosen),
        "prompt_id": prompt_id,
        "note": "runs 2 to 4, reported apart from the scored run 1",
        "runs": [{"run": n, **summary(scores)} for n, scores in per_run.items()],
        "cases_that_differ": differing,
    }


def main(argv: Sequence[str] | None = None, *, recordings_dir: Path = loop.RECORDINGS_DIR,
         prompts_dir: Path = loop.PROMPTS_DIR) -> int:  # fmt: skip
    p = argparse.ArgumentParser(prog="scoring.variance")
    p.add_argument("--split", choices=["dev", "test"], required=True)
    p.add_argument("--prompt", required=True)
    args = p.parse_args(argv)
    out = build(args.split, args.prompt, recordings_dir=recordings_dir, prompts_dir=prompts_dir)
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"{args.split}_variance.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    for r in out["runs"]:
        print(f"run {r['run']}: outcomes {r['outcome_right']}, criteria {r['criteria_right']}, grounded {r['grounded']}, "
              f"letters that should not exist {r['letters_that_should_not_exist']}")  # fmt: skip
    print(f"{len(out['cases_that_differ'])} of {out['n']} cases differ in outcome between runs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
