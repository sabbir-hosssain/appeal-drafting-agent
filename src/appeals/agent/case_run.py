"""One case, end to end, from a recorded run: proposal, tool calls, grounding failures, decision and letter.

The model's answer is validated and grounded (grounding.py); a proposal that fails either is dropped, not repaired,
and the case goes to a person with the reason. Code decides the outcome and writes the letter (invariants 1 and 4).
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from appeals import grounding, letter, tools
from appeals.agent import final_answer, loop
from appeals.decide import decide
from appeals.schema import AppealProposal, Decision
from sandbox.schema import ToolCallRecord


class CaseResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    prompt_id: str
    proposal: AppealProposal | None  # None when the answer was unusable or ungrounded
    tool_calls: tuple[ToolCallRecord, ...]
    grounding_failures: tuple[grounding.Failure, ...]
    decision: Decision | None  # None when there is no proposal
    letter: str | None  # only for a grounded proposal that decides `draft`
    needs_person: bool
    reason: str | None  # why the case goes to a person


def _to_person(run: loop.AgentRun, reason: str,
               failures: tuple[grounding.Failure, ...] = ()) -> CaseResult:  # fmt: skip
    return CaseResult(
        case_id=run.case_id,
        prompt_id=run.prompt_id,
        proposal=None,
        tool_calls=run.tool_calls,
        grounding_failures=failures,
        decision=None,
        letter=None,
        needs_person=True,
        reason=reason,
    )


def interpret(run: loop.AgentRun) -> CaseResult:
    """What a finished run comes to. No model call."""
    if not run.completed:
        return _to_person(run, f"the run did not finish (stop reason: {run.stop_reason})")
    parsed = final_answer.parse(run.final_text)
    if isinstance(parsed, final_answer.Unusable):
        return _to_person(run, parsed.reason)
    failures = grounding.check(parsed, run.tool_calls, run.case_id)
    if failures:
        first = failures[0]
        return _to_person(
            run, f"not grounded: {len(failures)} failure(s), first {first.where}: {first.detail}", failures
        )
    case = tools.load_case(run.case_id, loop.case_root(run.case_id))
    decision = decide(
        case.policy, {f.criterion_id: f.status for f in parsed.findings}, deadline_passed=case.deadline_passed
    )
    text = letter.render(case, parsed, run.tool_calls) if decision.outcome == "draft" else None
    return CaseResult(
        case_id=run.case_id,
        prompt_id=run.prompt_id,
        proposal=parsed,
        tool_calls=run.tool_calls,
        grounding_failures=(),
        decision=decision,
        letter=text,
        needs_person=False,
        reason=None,
    )


def replay_case(
    case_id: str,
    prompt_id: str,
    *,
    repeat: int = 1,
    recordings_dir: Path = loop.RECORDINGS_DIR,
    prompts_dir: Path = loop.PROMPTS_DIR,
) -> CaseResult:
    """Replay a recorded run and interpret it. A missing or stale recording raises."""
    run = loop.run(case_id, prompt_id, repeat=repeat, recordings_dir=recordings_dir, prompts_dir=prompts_dir)
    return interpret(run)
