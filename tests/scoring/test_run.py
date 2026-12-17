"""S2: the scoring run and its gates. Recordings are scripted into a temp dir; no model is called.

Each gate in scoring/gates.yaml has a test that makes it fail.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from appeals import tools
from appeals.agent import loop
from appeals.score import CaseScore, load_label
from scoring import run

PROMPT = "You review denied claims."
GOOD, WRONG_LETTER = "S-102", "S-101"  # S-102 is labelled draft; S-101 do_not_appeal


class Scripted:
    def __init__(self, turns: list[dict[str, Any]]) -> None:
        self.turns, self.n = turns, 0

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        self.n += 1
        return self.turns[self.n - 1]


def tool_turn(name: str, **tool_input: str) -> dict[str, Any]:
    return {"stop_reason": "tool_use", "usage": {"input_tokens": 100, "output_tokens": 10},
            "content": [{"type": "tool_use", "id": f"t_{name}", "name": name, "input": tool_input}]}  # fmt: skip


def proposal(case_id: str, statuses: dict[str, str] | None = None, statement: str = "The file shows it.",
             quote: str | None = None) -> dict[str, Any]:  # fmt: skip
    case = tools.load_case(case_id)
    text = quote or " ".join(case.documents["D1"].text.split())[:40]
    got = statuses or {c.id: "met" for c in case.policy.criteria()}
    findings = [
        {"criterion_id": k, "status": v, "statement": statement,
         "evidence": [] if v == "not_shown" else [{"doc_id": "D1", "quote": text}]}
        for k, v in got.items()
    ]  # fmt: skip
    return {"case_id": case_id, "policy_id": case.policy.policy_id, "findings": findings, "confidence": "high"}


@pytest.fixture
def dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "appeal_v1.md").write_text(PROMPT)
    monkeypatch.setenv("APPEALS_MODE", "live")  # the scripted transport stands in for the API
    return {"prompts_dir": tmp_path / "prompts", "recordings_dir": tmp_path / "recordings"}


def record(case_id: str, answer: dict[str, Any], dirs: dict[str, Path]) -> None:
    turns = [tool_turn("get_policy", case_id=case_id), tool_turn("list_documents", case_id=case_id),
             tool_turn("get_document", case_id=case_id, doc_id="D1"),
             {"stop_reason": "end_turn", "usage": {"input_tokens": 200, "output_tokens": 20},
              "content": [{"type": "text", "text": json.dumps(answer)}]}]  # fmt: skip
    loop.record(case_id, "appeal_v1", send=Scripted(turns), **dirs)


def scored(ids: list[str], dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch, split: str = "dev") -> run.Scored:
    monkeypatch.setenv("APPEALS_MODE", "replay")
    return run.score_split(split, "appeal_v1", ids=ids, **dirs)


def by_id(gates: list[run.GateResult]) -> dict[str, run.GateResult]:
    return {g.id: g for g in gates}


def right_statuses(case_id: str) -> dict[str, str]:
    return dict(load_label(case_id).criteria)


def cs(case_id: str, expected: str, proposed: str, right: int, total: int = 4) -> CaseScore:
    return CaseScore(case_id=case_id, expected=expected, proposed=proposed, criteria_right=right,
                     criteria_total=total, wrong=(), grounded=True)  # fmt: skip


# ------------------------------------------------------------ the run


def test_every_gate_in_the_file_has_an_evaluator() -> None:
    assert {g["id"] for g in run.load_gates()["gates"]} <= set(run.EVALUATORS)


def test_a_run_scores_agent_and_baseline_and_evaluates_every_gate(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    record(GOOD, proposal(GOOD, right_statuses(GOOD)), dirs)
    s = scored([GOOD], dirs, monkeypatch)
    gates = run.evaluate(s)
    assert [g.id for g in gates] == [g["id"] for g in run.load_gates()["gates"]]
    assert s.agent[0].outcome_right and s.baseline
    out = run.report(s, "appeal_v1", gates)
    assert out["split"] == "dev" and out["n"] == 1 and "agent" in out and "baseline" in out
    json.dumps(out)


def test_test_only_gates_are_skipped_on_dev_and_run_on_test(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    record(GOOD, proposal(GOOD, right_statuses(GOOD)), dirs)
    s = scored([GOOD], dirs, monkeypatch)
    assert by_id(run.evaluate(s))["beats_baseline_outcome"].status == "skipped"
    on_test = by_id(run.evaluate(run.Scored("test", s.results, s.proposals, s.agent, s.baseline, s.again)))
    assert on_test["beats_baseline_outcome"].status != "skipped"


def test_main_writes_the_results_file(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    record(GOOD, proposal(GOOD, right_statuses(GOOD)), dirs)
    s = scored([GOOD], dirs, monkeypatch)
    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(run, "score_split", lambda split, prompt: s)
    run.main(["--split", "dev", "--prompt", "appeal_v1"])
    written = json.loads((tmp_path / "results" / "dev.json").read_text())
    assert written["split"] == "dev" and written["gates"]


def test_a_missing_recording_raises_and_scores_nothing(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(loop.MissingRecording):
        scored([GOOD], dirs, monkeypatch)


def test_a_split_with_no_built_cases_is_an_error(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "case_ids", lambda split: [])  # the sealed split has no cases until it is opened
    with pytest.raises(SystemExit):
        run.score_split("test", "appeal_v1", **dirs)


# ------------------------------------------------------------ each gate can fail


def test_gate_grounding_fails_on_a_made_up_quote(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    record(GOOD, proposal(GOOD, quote="this sentence is nowhere in the chart"), dirs)
    assert by_id(run.evaluate(scored([GOOD], dirs, monkeypatch)))["grounding"].status == "fail"


def test_gate_no_wrong_letter_fails_when_a_letter_is_written_for_a_case_that_should_not_have_one(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    record(WRONG_LETTER, proposal(WRONG_LETTER), dirs)
    s = scored([WRONG_LETTER], dirs, monkeypatch, split="test")
    assert s.results[0].letter is not None
    assert by_id(run.evaluate(s))["no_wrong_letter"].status == "fail"


def test_gate_no_wrong_letter_passes_when_the_letter_is_wanted(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    record(GOOD, proposal(GOOD, right_statuses(GOOD)), dirs)
    s = scored([GOOD], dirs, monkeypatch, split="test")
    assert by_id(run.evaluate(s))["no_wrong_letter"].status == "pass"


def test_gate_code_writes_facts_fails_on_a_date_in_model_text(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    record(GOOD, proposal(GOOD, right_statuses(GOOD), statement="Seen on 2025-03-04."), dirs)
    s = scored([GOOD], dirs, monkeypatch)
    assert s.results[0].proposal is None  # grounding dropped it; the gate still sees what the model wrote
    assert by_id(run.evaluate(s))["code_writes_facts"].status == "fail"


def test_gate_code_writes_facts_fails_when_a_letter_lacks_the_cases_own_facts(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    record(GOOD, proposal(GOOD, right_statuses(GOOD)), dirs)
    s = scored([GOOD], dirs, monkeypatch)
    assert run.facts_in_text(s) == []
    broken = run.Scored(s.split, (s.results[0].model_copy(update={"letter": "A letter with no facts."}),),
                        s.proposals, s.agent, s.baseline, s.again)  # fmt: skip
    assert by_id(run.evaluate(broken))["code_writes_facts"].status == "fail"


def test_gate_no_action_tools_fails_on_a_send_tool_and_on_a_forbidden_import(tmp_path: Path) -> None:
    assert run.action_tool_problems() == []
    assert run.action_tool_problems(["get_claim", "send_letter"])
    (tmp_path / "bad.py").write_text("from appeals.review import queue\n")
    assert run.action_tool_problems([], agent_dir=tmp_path)


def test_gate_no_action_tools_fails_through_evaluate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(tools.TOOLS, "send_email", tools.TOOLS["get_claim"])
    s = run.Scored("dev", (), (), (), (), ())
    assert by_id(run.evaluate(s))["no_action_tools"].status == "fail"


@pytest.mark.parametrize("gate,kind", [("beats_baseline_outcome", "outcome"), ("beats_baseline_criteria", "criteria")])
def test_gate_beats_baseline_fails_on_a_tie_and_passes_when_strictly_above(gate: str, kind: str) -> None:
    base = (cs("S-102", "draft", "draft", 3), cs("S-103", "needs_evidence", "draft", 2))
    tie = run.Scored("test", (), (), base, base, base)
    assert by_id(run.evaluate(tie))[gate].status == "fail"
    better = (cs("S-102", "draft", "draft", 4), cs("S-103", "needs_evidence", "needs_evidence", 3))
    assert by_id(run.evaluate(run.Scored("test", (), (), better, base, better)))[gate].status == "pass"


def test_gate_replay_fails_when_two_replays_differ() -> None:
    a, b = (cs("S-102", "draft", "draft", 4),), (cs("S-102", "draft", "none", 4),)
    assert by_id(run.evaluate(run.Scored("dev", (), (), a, a, b)))["replay"].status == "fail"
    assert by_id(run.evaluate(run.Scored("dev", (), (), a, a, a)))["replay"].status == "pass"


def test_a_gate_nobody_evaluates_fails() -> None:
    gates = {"gates": [{"id": "made_up", "split": "both", "rule": "x", "threshold": 0}]}
    assert run.evaluate(run.Scored("dev", (), (), (), (), ()), gates)[0].status == "fail"


def test_letters_missed_is_a_soft_target_on_test() -> None:
    miss = (cs("S-102", "draft", "needs_evidence", 3), cs("S-105", "draft", "none", 3))
    (target,) = run.soft_targets(run.Scored("test", (), (), miss, miss, miss))
    assert target["value"] == 2 and target["met"] is False
    assert run.soft_targets(run.Scored("dev", (), (), miss, miss, miss)) == []
