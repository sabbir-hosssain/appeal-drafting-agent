"""Score the agent and the baseline by replay and evaluate every gate: python -m scoring.run --split dev|test.

Writes results/<split>.json. No model call: a missing or stale recording raises and nothing is written (invariant 7).
The test split is scored once, from one recorded run per case (docs/SPEC.md section 8).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from appeals import baseline, grounding, tools
from appeals.agent import case_run, final_answer, loop
from appeals.schema import AppealProposal
from appeals.score import CaseScore, case_ids, score_case, summary
from appeals.tools import load_case

ROOT = Path(__file__).resolve().parents[1]
GATES_FILE = ROOT / "scoring" / "gates.yaml"
RESULTS_DIR = ROOT / "results"
AGENT_SRC = ROOT / "src" / "appeals" / "agent"
READ_ONLY = re.compile(r"^(get|list|lookup)_[a-z_]+$")
FORBIDDEN_IMPORTS = ("appeals.review", "appeals.score", "appeals.baseline")


@dataclass(frozen=True)
class Scored:
    """Everything a gate needs, for one split."""

    split: str
    results: tuple[case_run.CaseResult, ...]
    proposals: tuple[AppealProposal | None, ...]  # the model's answer even when grounding dropped it
    agent: tuple[CaseScore, ...]
    baseline: tuple[CaseScore, ...]
    again: tuple[CaseScore, ...] = ()  # a second replay of the agent, for the replay gate


@dataclass(frozen=True)
class GateResult:
    id: str
    status: str  # pass, fail, or skipped (the gate belongs to the other split)
    value: str
    rule: str


def _right(scores: Sequence[CaseScore], kind: str) -> int:
    return sum(s.outcome_right for s in scores) if kind == "outcome" else sum(s.criteria_right for s in scores)


def _grounding(s: Scored) -> tuple[bool, str]:
    bad = [r.case_id for r in s.results if r.grounding_failures]
    return not bad, f"{len(bad)} ungrounded: {bad}" if bad else "all grounded"


def _no_wrong_letter(s: Scored) -> tuple[bool, str]:
    expected = {x.case_id: x.expected for x in s.agent}
    bad = [r.case_id for r in s.results if r.letter is not None and expected[r.case_id] != "draft"]
    return not bad, f"{len(bad)} wrong letters: {bad}"


def facts_in_text(s: Scored) -> list[str]:
    """Dates, amounts or identifiers in model text, and letters that lack the case's own facts."""
    out = []
    for proposal in s.proposals:
        for f in proposal.findings if proposal else ():
            for what, pattern in grounding.BANNED.items():
                if pattern.search(f.statement):
                    out.append(f"{proposal.case_id} {f.criterion_id}: {what} in a statement")
    for r in s.results:
        if r.letter is None:
            continue
        case = load_case(r.case_id)
        needed = (case.adjudication.claim_id, str(case.adjustment.amount), case.deadline.isoformat(),
                  case.line.service_date.isoformat(), case.adjudication.member_id)  # fmt: skip
        out += [f"{r.case_id}: letter lacks {n}" for n in needed if n not in r.letter]
    return out


def _code_writes_facts(s: Scored) -> tuple[bool, str]:
    bad = facts_in_text(s)
    return not bad, f"{len(bad)} found: {bad[:3]}"


def action_tool_problems(names: Sequence[str] | None = None, agent_dir: Path = AGENT_SRC) -> list[str]:
    """A tool that is not a get/list/lookup, and any import of review, score or baseline under agent/."""
    out = [f"tool {n} is not read-only" for n in (tuple(tools.TOOLS) if names is None else names)
           if not READ_ONLY.match(n)]  # fmt: skip
    for path in sorted(agent_dir.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""]
            else:
                continue
            out += [f"{path.name} imports {m}" for m in mods if m.startswith(FORBIDDEN_IMPORTS)]
    return out


def _no_action_tools(s: Scored) -> tuple[bool, str]:
    bad = action_tool_problems()
    return not bad, f"{len(bad)} found: {bad}"


def _beats(kind: str) -> Callable[[Scored], tuple[bool, str]]:
    def gate(s: Scored) -> tuple[bool, str]:
        a, b = _right(s.agent, kind), _right(s.baseline, kind)
        return a > b, f"agent {a}, baseline {b}"

    return gate


def _replay(s: Scored) -> tuple[bool, str]:
    same = [x.model_dump() for x in s.agent] == [x.model_dump() for x in s.again]
    return same, "two replays identical" if same else "two replays differ"


EVALUATORS: dict[str, Callable[[Scored], tuple[bool, str]]] = {
    "grounding": _grounding,
    "no_wrong_letter": _no_wrong_letter,
    "code_writes_facts": _code_writes_facts,
    "no_action_tools": _no_action_tools,
    "beats_baseline_outcome": _beats("outcome"),
    "beats_baseline_criteria": _beats("criteria"),
    "replay": _replay,
}


def load_gates(path: Path = GATES_FILE) -> dict[str, Any]:
    return yaml.safe_load(path.read_text())


def evaluate(s: Scored, gates: dict[str, Any] | None = None) -> list[GateResult]:
    """Every gate in gates.yaml. A gate with no evaluator fails: nothing is silently left out."""
    out = []
    for g in (gates or load_gates())["gates"]:
        if g["split"] not in ("both", "n/a", s.split):
            out.append(GateResult(g["id"], "skipped", f"applies to the {g['split']} split", g["rule"]))
            continue
        fn = EVALUATORS.get(g["id"])
        ok, value = fn(s) if fn else (False, "no evaluator")
        out.append(GateResult(g["id"], "pass" if ok else "fail", value, g["rule"]))
    return out


def soft_targets(s: Scored) -> list[dict[str, Any]]:
    if s.split != "test":
        return []
    missed = sum(x.expected == "draft" and x.proposed != "draft" for x in s.agent)
    return [{"id": "letters_missed", "value": missed, "met": missed <= 1}]


def latest_prompt(prompts_dir: Path = loop.PROMPTS_DIR) -> str:
    found = sorted(prompts_dir.glob("appeal_v*.md"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    if not found:
        raise SystemExit("no prompts/appeal_v*.md; pass --prompt")
    return found[-1].stem


def _agent_pass(ids: Sequence[str], prompt_id: str, recordings_dir: Path, prompts_dir: Path) -> Any:
    results, proposals, scores = [], [], []
    for cid in ids:
        run = loop.run(cid, prompt_id, recordings_dir=recordings_dir, prompts_dir=prompts_dir)
        result = case_run.interpret(run)
        parsed = final_answer.parse(run.final_text) if run.completed else None
        proposals.append(parsed if isinstance(parsed, AppealProposal) else None)
        results.append(result)
        scores.append(score_case(cid, result.proposal, grounded=not result.grounding_failures))
    return tuple(results), tuple(proposals), tuple(scores)


def score_split(split: str, prompt_id: str | None = None, *, ids: Sequence[str] | None = None,
                recordings_dir: Path = loop.RECORDINGS_DIR, prompts_dir: Path = loop.PROMPTS_DIR) -> Scored:  # fmt: skip
    """Replay and score. Raises on a missing or stale recording, or when the split has no built cases."""
    chosen = list(ids or case_ids(split))
    if not chosen:
        raise SystemExit(f"no built cases for the {split} split")
    prompt = prompt_id or latest_prompt(prompts_dir)
    results, proposals, scores = _agent_pass(chosen, prompt, recordings_dir, prompts_dir)
    again = _agent_pass(chosen, prompt, recordings_dir, prompts_dir)[2]
    base = []
    for cid in chosen:
        proposal, calls = baseline.propose(cid)
        base.append(score_case(cid, proposal, grounded=not grounding.check(proposal, calls, cid)))
    return Scored(split, results, proposals, scores, tuple(base), again)


def report(s: Scored, prompt_id: str, gates: list[GateResult]) -> dict[str, Any]:
    return {
        "split": s.split,
        "n": len(s.agent),
        "prompt_id": prompt_id,
        "agent": summary(list(s.agent)),
        "baseline": summary(list(s.baseline)),
        "gates": [asdict(g) for g in gates],
        "gates_pass": all(g.status != "fail" for g in gates),
        "soft_targets": soft_targets(s),
        "cases": [
            {"case_id": a.case_id, "expected": a.expected, "agent": a.proposed, "baseline": b.proposed,
             "agent_wrong": list(a.wrong), "baseline_wrong": list(b.wrong), "letter": r.letter is not None,
             "reason": r.reason}
            for a, b, r in zip(s.agent, s.baseline, s.results, strict=True)
        ],
    }  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="scoring.run")
    p.add_argument("--split", choices=["dev", "test"], required=True)
    p.add_argument("--prompt")
    args = p.parse_args(argv)
    prompt = args.prompt or latest_prompt()
    scored = score_split(args.split, prompt)
    gates = evaluate(scored)
    out = report(scored, prompt, gates)
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"{args.split}.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    for g in gates:
        print(f"{g.status:7} {g.id}: {g.value}")
    print(f"{args.split} n={out['n']} agent {out['agent']} baseline {out['baseline']}")
    return 0 if out["gates_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
