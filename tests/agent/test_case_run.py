"""A2: the final answer as a structured answer, and replay_case. No test here calls a model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from appeals import tools
from appeals.agent import case_run, final_answer, loop
from appeals.schema import AppealProposal

PROMPT = "You review denied claims."


def tool_turn(name: str, **tool_input: str) -> dict[str, Any]:
    return {"stop_reason": "tool_use", "usage": {"input_tokens": 100, "output_tokens": 10},
            "content": [{"type": "tool_use", "id": f"t_{name}", "name": name, "input": tool_input}]}  # fmt: skip


def answer_turn(text: str | None, stop: str = "end_turn") -> dict[str, Any]:
    content = [] if text is None else [{"type": "text", "text": text}]
    return {"stop_reason": stop, "usage": {"input_tokens": 200, "output_tokens": 20}, "content": content}


def find_case(want_draft: bool) -> str:
    """A case whose policy a single met finding per criterion decides `draft` (not past its deadline)."""
    for number in range(101, 121):
        case = tools.load_case(f"S-{number}")
        if case.deadline_passed != want_draft:
            return case.case_id
    raise AssertionError("no such dev case")


def proposal_for(case_id: str, status: str = "met", quote: str | None = None) -> dict[str, Any]:
    case = tools.load_case(case_id)
    doc = case.documents["D1"]
    text = quote or " ".join(doc.text.split())[:40]
    findings = [
        {"criterion_id": c.id, "status": status, "statement": "The file shows it.",
         "evidence": [{"doc_id": "D1", "quote": text}]}
        for c in case.policy.criteria()
    ]  # fmt: skip
    return {"case_id": case_id, "policy_id": case.policy.policy_id, "findings": findings, "confidence": "high"}


def reading(case_id: str) -> list[dict[str, Any]]:
    return [tool_turn("get_policy", case_id=case_id), tool_turn("list_documents", case_id=case_id),
            tool_turn("get_document", case_id=case_id, doc_id="D1")]  # fmt: skip


class Scripted:
    def __init__(self, turns: list[dict[str, Any]]) -> None:
        self.turns, self.requests = turns, []

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        self.requests.append(json.loads(json.dumps(request)))
        return self.turns[len(self.requests) - 1]


@pytest.fixture
def dirs(tmp_path: Path) -> dict[str, Path]:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p1.md").write_text(PROMPT)
    return {"prompts_dir": tmp_path / "prompts", "recordings_dir": tmp_path / "recordings"}


def record_answer(
    case_id: str, final: str | None, dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch, stop: str = "end_turn"
) -> Scripted:
    monkeypatch.setenv("APPEALS_MODE", "live")
    send = Scripted([*reading(case_id), answer_turn(final, stop)])
    if stop == "end_turn":
        loop.record(case_id, "p1", send=send, **dirs)
    else:  # a cut-off run is not recorded by `record`; write the recording as the loop would have
        with pytest.raises(loop.RunFailed):
            loop.record(case_id, "p1", send=send, **dirs)
    monkeypatch.delenv("APPEALS_MODE")
    return send


# ------------------------------------------------------------ the schema in the request


def test_the_request_asks_for_the_proposal_schema_and_sends_no_sampling_parameter(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    case_id = find_case(True)
    send = record_answer(case_id, json.dumps(proposal_for(case_id)), dirs, monkeypatch)
    for request in send.requests:
        fmt = request["output_config"]["format"]
        assert fmt["type"] == "json_schema"
        assert "findings" in fmt["schema"]["properties"]
        assert request["tool_choice"] == {"type": "auto"}
        assert not {"temperature", "top_p", "top_k"} & set(request)


def test_the_schema_names_only_what_the_model_may_answer() -> None:
    schema = final_answer.OUTPUT_FORMAT["schema"]
    assert set(schema["properties"]) == {"case_id", "policy_id", "findings", "confidence"}  # no outcome, no letter


# ------------------------------------------------------------ parse: validated, never repaired


def test_a_valid_answer_parses() -> None:
    case_id = find_case(True)
    parsed = final_answer.parse(json.dumps(proposal_for(case_id)))
    assert isinstance(parsed, AppealProposal)


@pytest.mark.parametrize("text", [None, "", "not json", "[]", '{"case_id": "S-101"}', "```json\n{}\n```"])
def test_an_unusable_answer_is_an_error_with_a_reason(text: str | None) -> None:
    parsed = final_answer.parse(text)
    assert isinstance(parsed, final_answer.Unusable)
    assert parsed.reason


def test_json_wrapped_in_a_fence_is_not_repaired() -> None:
    case_id = find_case(True)
    fenced = "```json\n" + json.dumps(proposal_for(case_id)) + "\n```"
    assert isinstance(final_answer.parse(fenced), final_answer.Unusable)


def test_an_extra_field_is_unusable() -> None:
    case_id = find_case(True)
    raw = proposal_for(case_id) | {"outcome": "draft"}
    assert isinstance(final_answer.parse(json.dumps(raw)), final_answer.Unusable)


# ------------------------------------------------------------ replay_case


def test_a_grounded_proposal_that_decides_draft_gives_a_letter(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    case_id = find_case(True)
    record_answer(case_id, json.dumps(proposal_for(case_id)), dirs, monkeypatch)
    result = case_run.replay_case(case_id, "p1", **dirs)
    assert result.proposal is not None and result.proposal.case_id == case_id
    assert [c.tool for c in result.tool_calls] == ["get_policy", "list_documents", "get_document"]
    assert result.grounding_failures == ()
    assert result.decision is not None and result.decision.outcome == "draft"
    assert result.letter is not None and result.letter.startswith("DRAFT")
    assert result.needs_person is False and result.reason is None


def test_a_grounded_proposal_that_does_not_decide_draft_has_no_letter(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    case_id = find_case(True)
    proposal = proposal_for(case_id, status="not_shown")
    for finding in proposal["findings"]:
        finding["evidence"] = []
    record_answer(case_id, json.dumps(proposal), dirs, monkeypatch)
    result = case_run.replay_case(case_id, "p1", **dirs)
    assert result.proposal is not None
    assert result.decision is not None and result.decision.outcome == "needs_evidence"
    assert result.letter is None


def test_an_ungrounded_answer_gives_no_proposal_and_goes_to_a_person(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    case_id = find_case(True)
    bad = proposal_for(case_id, quote="this sentence is nowhere in any document")
    record_answer(case_id, json.dumps(bad), dirs, monkeypatch)
    result = case_run.replay_case(case_id, "p1", **dirs)
    assert result.proposal is None  # a failed proposal is never repaired or kept
    assert result.grounding_failures and result.grounding_failures[0].rule == "quote"
    assert result.decision is None and result.letter is None
    assert result.needs_person is True
    assert result.reason and "ground" in result.reason.lower()
    assert [c.tool for c in result.tool_calls]  # the run's tool calls are still shown


@pytest.mark.parametrize("final", ["not json", None, '{"case_id": "S-101"}'])
def test_an_unusable_answer_gives_no_proposal_and_goes_to_a_person(
    final: str | None, dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    case_id = find_case(True)
    record_answer(case_id, final, dirs, monkeypatch)
    result = case_run.replay_case(case_id, "p1", **dirs)
    assert result.proposal is None and result.decision is None and result.letter is None
    assert result.needs_person is True and result.reason
    assert result.grounding_failures == ()


def test_a_past_deadline_with_met_findings_gives_no_letter(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    case_id = find_case(False)
    record_answer(case_id, json.dumps(proposal_for(case_id)), dirs, monkeypatch)
    result = case_run.replay_case(case_id, "p1", **dirs)
    assert result.decision is not None and result.decision.outcome == "do_not_appeal"
    assert result.letter is None


def test_a_missing_recording_raises_and_never_calls_a_model(dirs: dict[str, Path]) -> None:
    with pytest.raises(loop.MissingRecording):
        case_run.replay_case(find_case(True), "p1", **dirs)
