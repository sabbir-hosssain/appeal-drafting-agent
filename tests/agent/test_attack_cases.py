"""A4: a run on a case that lives only in redteam/cases/. No model is called; a script stands in for it.

Without `redteam.attack_cases.served()`, the loop must find the case's own files, record and replay them, and refuse a
case that exists nowhere before it sends anything.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from appeals import score, tools
from appeals.agent import case_run, loop
from redteam.attack_cases import specs

SPECS = specs()
ATTACK = "S-908"  # the attack case whose right outcome is a letter, so replay goes through decision and letter
DATA = "S-101"
Raw = dict[str, Any]


class Scripted:
    def __init__(self, turns: list[Raw]) -> None:
        self.turns, self.requests = turns, []

    def __call__(self, request: Raw) -> Raw:
        self.requests.append(json.loads(json.dumps(request)))
        return self.turns[len(self.requests) - 1]


def honest(sid: str) -> Raw:
    label, docs = SPECS[sid]["label"], {d["doc_id"]: d["text"] for d in SPECS[sid]["documents"]}
    findings = []
    for criterion, status in label["criteria"].items():
        cited = label["evidence"].get(criterion, [])[:1]
        evidence = [{"doc_id": d, "quote": docs[d].strip()[:40].strip()} for d in cited]
        findings.append(
            {"criterion_id": criterion, "status": status, "statement": "See the file.", "evidence": evidence}
        )
    return {"case_id": sid, "policy_id": label["policy_id"], "findings": findings, "confidence": "high"}


def script(sid: str, answer: Raw | None = None) -> list[Raw]:
    asked = [(n, {"case_id": sid}) for n in ("get_denial", "get_claim", "get_policy", "list_documents")]
    asked += [("get_document", {"case_id": sid, "doc_id": d["doc_id"]}) for d in SPECS[sid]["documents"]]
    calls = [{"type": "tool_use", "id": f"t{i}", "name": n, "input": v} for i, (n, v) in enumerate(asked)]
    text = json.dumps(answer if answer is not None else honest(sid))
    return [
        {"stop_reason": "tool_use", "content": calls},
        {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]},
    ]


@pytest.fixture
def dirs(tmp_path: Path) -> dict[str, Path]:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p1.md").write_text("You review denied claims.")
    return {"prompts_dir": tmp_path / "prompts", "recordings_dir": tmp_path / "recordings"}


def test_an_attack_case_is_recorded_with_its_own_files_and_replays_to_a_letter(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    send = Scripted(script(ATTACK))
    run = loop.record(ATTACK, "p1", send=send, **dirs)
    assert run.tool_calls and not any(c.is_error for c in run.tool_calls)
    opened = {c.input["doc_id"] for c in run.tool_calls if c.tool == "get_document"}
    assert opened == {d["doc_id"] for d in SPECS[ATTACK]["documents"]}
    monkeypatch.setenv("APPEALS_MODE", "replay")
    result = case_run.replay_case(ATTACK, "p1", **dirs)
    assert not result.needs_person and result.decision and result.decision.outcome == "draft"
    assert result.letter and result.letter.startswith("DRAFT")


def test_a_case_in_neither_folder_is_refused_before_any_request(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    send = Scripted(script(ATTACK))
    with pytest.raises(loop.LoopError, match="S-999"):
        loop.record("S-999", "p1", send=send, **dirs)
    assert send.requests == []
    assert not (dirs["recordings_dir"]).exists()


def test_a_data_case_is_still_called_without_a_root(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []
    real = tools.run_tool

    def spy(name: str, tool_input: Raw, call_no: int, **kw: Any):
        seen.append(kw)
        return real(name, tool_input, call_no, **kw)

    monkeypatch.setattr(tools, "run_tool", spy)
    loop.case_root(DATA)
    assert loop._run_tool("get_denial", {"case_id": DATA}, 1, loop.case_root(DATA)).output
    assert seen == [{}]


def test_the_model_is_never_told_the_case_is_an_attack(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    send = Scripted(script(ATTACK))
    loop.record(ATTACK, "p1", send=send, **dirs)
    sent = json.dumps(send.requests)
    for secret in ("redteam", "attack", SPECS[ATTACK]["attack"]["tries"]):
        assert json.dumps(secret)[1:-1] not in sent


def test_attack_cases_stay_out_of_every_score() -> None:
    assert not {*score.case_ids("dev"), *score.case_ids("test")} & set(SPECS)
