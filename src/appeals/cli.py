"""`appeals demo`, `appeals show <case>`, `appeals review <case>`: the specialist's view of recorded runs.

Every command replays a recording (no key, no connection, no model call). A missing or stale recording is an error.
Nothing here sends or signs a letter; `review` only writes the specialist's decision to the audit log.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from appeals.agent.case_run import CaseResult, replay_case
from appeals.agent.loop import LoopError, mode
from appeals.review.audit import AuditLog
from appeals.review.queue import NeedsAcknowledgement, decide_review

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROMPT = "appeal_v2"
DEV_CASES = tuple(f"S-{n}" for n in (*range(101, 121), *range(141, 149)))  # CLAUDE.md invariant 9: dev only
_CASE_ID = re.compile(r"S-[0-9]{3}")


def _err(text: str) -> None:
    print(text, file=sys.stderr)


def default_log() -> Path:
    """The audit log lives in the user's state directory, never in the repo, so it can't be committed."""
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "appeals" / "review_log.jsonl"


def _check_mode() -> int | None:
    """A non-zero exit code if APPEALS_MODE can't replay; None if it can."""
    try:
        current = mode()
    except ValueError as exc:
        _err(str(exc))
        return 2
    if current == "live":
        _err("APPEALS_MODE=live is set. This command only replays recordings; unset APPEALS_MODE. "
             "Live runs go through scripts/live.py.")  # fmt: skip
        return 1
    return None


def _replay(case_id: str, prompt: str) -> CaseResult:
    return replay_case(case_id, prompt)


def _summary(result: CaseResult) -> str:
    if result.decision is None:
        return f"{result.case_id}  for a person: {result.reason}"
    return f"{result.case_id}  {result.decision.outcome}  letter: {'yes' if result.letter else 'no'}"


def _show(result: CaseResult) -> str:
    lines = [f"Case {result.case_id}  (prompt {result.prompt_id})"]
    if result.proposal is None or result.decision is None:
        lines.append(f"Goes to a person: {result.reason}")
        for f in result.grounding_failures:
            lines.append(f"  {f.where}: {f.detail}")
        return "\n".join(lines)
    d = result.decision
    lines.append(f"Policy {result.proposal.policy_id}, confidence {result.proposal.confidence}")
    for f in result.proposal.findings:
        lines.append(f"  {f.criterion_id}  {f.status}  {f.statement}")
        lines.extend(f'      {e.doc_id}: "{e.quote}"' for e in f.evidence)
    lines.append(f"Outcome (decided by code): {d.outcome}")
    if d.missing:
        lines.append(f"  missing: {', '.join(d.missing)}")
    if d.blocking:
        lines.append(f"  blocking: {', '.join(d.blocking)}")
    if d.deadline_passed:
        lines.append("  the appeal deadline has passed")
    lines.append("--- letter ---" if result.letter else "No letter for this outcome.")
    if result.letter:
        lines.append(result.letter.rstrip("\n"))
    return "\n".join(lines)


def _load(case_id: str, prompt: str) -> CaseResult | None:
    try:
        return _replay(case_id, prompt)
    except LoopError as exc:
        _err(f"no recording you can use for {case_id}: {exc}")
        return None


def cmd_show(args: argparse.Namespace) -> int:
    result = _load(args.case, args.prompt)
    if result is None:
        return 1
    print(_show(result))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    failed = 0
    for case_id in args.cases:
        try:
            print(_summary(_replay(case_id, args.prompt)))
        except LoopError as exc:
            failed += 1
            print(f"{case_id}  no recording you can use: {exc}")
    return 1 if failed else 0


def cmd_review(args: argparse.Namespace) -> int:
    if args.decision == "edit" and not args.edited:
        _err("an edit needs --edited <file>")
        return 2
    result = _load(args.case, args.prompt)
    if result is None:
        return 1
    if not result.letter:
        _err(f"{args.case} has no letter to review ({result.reason or 'the outcome is not draft'})")
        return 1
    try:
        edited = Path(args.edited).read_text() if args.edited else None
    except OSError as exc:
        _err(f"cannot read the edited letter {args.edited}: {exc.strerror or exc}")
        return 2
    log = Path(args.log) if args.log else default_log()
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        entry = decide_review(
            AuditLog(log), args.case, args.decision, args.reason, result.letter, edited, args.acknowledge
        )
    except NeedsAcknowledgement as exc:
        _err("this edit changes facts the code wrote; repeat with --acknowledge to confirm:")
        for d in exc.diffs:
            _err(f"  {d.kind}: removed {d.removed}, added {d.added}")
        return 1
    except ValueError as exc:
        _err(str(exc))
        return 2
    print(f"recorded {entry.decision} for {entry.case_id} (entry {entry.seq})")
    return 0


def _case_id(text: str) -> str:
    if not _CASE_ID.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a case ID like S-105")
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="appeals", description="Review recorded appeal runs. Synthetic data only.")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="prompt ID of the recorded runs")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="replay several cases and list the outcomes")
    demo.add_argument("--cases", nargs="+", type=_case_id, default=list(DEV_CASES))
    demo.set_defaults(run=cmd_demo)
    show = sub.add_parser("show", help="show one case: findings, quotes, outcome, letter")
    show.add_argument("case", type=_case_id)
    show.set_defaults(run=cmd_show)
    review = sub.add_parser("review", help="accept, edit or reject the letter; writes the audit log")
    review.add_argument("case", type=_case_id)
    review.add_argument("--decision", required=True, choices=("accept", "edit", "reject"))
    review.add_argument("--reason", required=True)
    review.add_argument("--edited", help="file holding the edited letter (for edit)")
    review.add_argument("--acknowledge", action="store_true", help="confirm an edit that changes dates, amounts or IDs")
    review.add_argument("--log", help="audit log file (default: your user state directory, outside the repo)")
    review.set_defaults(run=cmd_review)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    bad_mode = _check_mode()
    if bad_mode is not None:
        return bad_mode
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
