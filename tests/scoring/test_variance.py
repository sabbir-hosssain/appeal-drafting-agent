"""S3: the variance report replays runs 2 to 4 of each case and reports them apart from the scored run 1.

Recordings are scripted into a temp dir with made-up answers; no model is called.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from appeals import tools
from appeals.agent import loop
from appeals.score import load_label
from scoring import variance

PROMPT = "You review denied claims."
DRAFT, NO_APPEAL = "S-102", "S-101"  # labelled draft, labelled do_not_appeal


class Scripted:
    def __init__(self, turns: list[dict[str, Any]]) -> None:
        self.turns, self.n = turns, 0

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        self.n += 1
        return self.turns[self.n - 1]


def tool_turn(name: str, **tool_input: str) -> dict[str, Any]:
    return {"stop_reason": "tool_use", "usage": {"input_tokens": 100, "output_tokens": 10},
            "content": [{"type": "tool_use", "id": f"t_{name}", "name": name, "input": tool_input}]}  # fmt: skip


def answer(case_id: str, statuses: dict[str, str] | None = None, quote: str | None = None) -> dict[str, Any]:
    case = tools.load_case(case_id)
    text = quote or " ".join(case.documents["D1"].text.split())[:40]
    got = statuses or {c.id: "met" for c in case.policy.criteria()}
    findings = [{"criterion_id": k, "status": v, "statement": "The file shows it.",
                 "evidence": [] if v == "not_shown" else [{"doc_id": "D1", "quote": text}]} for k, v in got.items()]  # fmt: skip
    return {"case_id": case_id, "policy_id": case.policy.policy_id, "findings": findings, "confidence": "high"}


@pytest.fixture
def dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "appeal_v1.md").write_text(PROMPT)
    monkeypatch.setenv("APPEALS_MODE", "live")  # the scripted transport stands in for the API
    return {"prompts_dir": tmp_path / "prompts", "recordings_dir": tmp_path / "recordings"}


def record(case_id: str, repeat: int, body: dict[str, Any], dirs: dict[str, Path]) -> None:
    turns = [tool_turn("get_policy", case_id=case_id), tool_turn("list_documents", case_id=case_id),
             tool_turn("get_document", case_id=case_id, doc_id="D1"),
             {"stop_reason": "end_turn", "usage": {"input_tokens": 200, "output_tokens": 20},
              "content": [{"type": "text", "text": json.dumps(body)}]}]  # fmt: skip
    loop.record(case_id, "appeal_v1", send=Scripted(turns), repeat=repeat, **dirs)


def right(case_id: str) -> dict[str, Any]:
    return answer(case_id, dict(load_label(case_id).criteria))


def report(ids: list[str], dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setenv("APPEALS_MODE", "replay")
    return variance.build("dev", "appeal_v1", ids=ids, **dirs)


def test_it_covers_runs_2_to_4_and_never_run_1(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    record(DRAFT, 1, answer(DRAFT, quote="not in the chart at all"), dirs)  # run 1 is bad on purpose
    for n in (2, 3, 4):
        record(DRAFT, n, right(DRAFT), dirs)
    out = report([DRAFT], dirs, monkeypatch)
    assert [r["run"] for r in out["runs"]] == [2, 3, 4]
    assert all(r["outcome_right"] == "1/1" and r["grounded"] == "1/1" for r in out["runs"])
    assert out["cases_that_differ"] == []


def test_a_missing_recording_raises_and_writes_nothing(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for n in (2, 3):
        record(DRAFT, n, right(DRAFT), dirs)  # run 4 is missing
    monkeypatch.setenv("APPEALS_MODE", "replay")
    monkeypatch.setattr(variance, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(variance, "case_ids", lambda split: [DRAFT])
    with pytest.raises(loop.MissingRecording):
        variance.main(["--split", "dev", "--prompt", "appeal_v1"], **dirs)
    assert not (tmp_path / "results").exists()


def test_a_stale_recording_raises(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    for n in (2, 3, 4):
        record(DRAFT, n, right(DRAFT), dirs)
    (dirs["prompts_dir"] / "appeal_v1.md").write_text(PROMPT + " Changed since it was recorded.")
    with pytest.raises(loop.LoopError):
        report([DRAFT], dirs, monkeypatch)


def test_it_counts_grounding_failures_and_wrong_letters_and_cases_whose_outcome_differs(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    record(DRAFT, 2, right(DRAFT), dirs)
    record(DRAFT, 3, answer(DRAFT, quote="not in the chart at all"), dirs)  # ungrounded: no proposal at all
    record(DRAFT, 4, right(DRAFT), dirs)
    for n in (2, 3, 4):  # every run of this case says "met" everywhere, which writes a letter it should not
        record(NO_APPEAL, n, answer(NO_APPEAL), dirs)
    out = report([DRAFT, NO_APPEAL], dirs, monkeypatch)
    by_run = {r["run"]: r for r in out["runs"]}
    assert by_run[2]["grounded"] == "2/2" and by_run[3]["grounded"] == "1/2"
    assert by_run[3]["outcome_right"] == "0/2"
    assert [r["letters_that_should_not_exist"] for r in out["runs"]] == [1, 1, 1]
    (differs,) = out["cases_that_differ"]
    assert differs["case_id"] == DRAFT and differs["outcomes"] == {"2": "draft", "3": "none", "4": "draft"}


def test_main_writes_a_file_of_its_own_and_leaves_the_scored_one_alone(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for n in (2, 3, 4):
        record(DRAFT, n, right(DRAFT), dirs)
    scored = tmp_path / "results" / "dev.json"
    scored.parent.mkdir()
    scored.write_text("scored run 1")
    monkeypatch.setenv("APPEALS_MODE", "replay")
    monkeypatch.setattr(variance, "RESULTS_DIR", scored.parent)
    monkeypatch.setattr(variance, "case_ids", lambda split: [DRAFT])
    assert variance.main(["--split", "dev", "--prompt", "appeal_v1"], **dirs) == 0
    written = json.loads((scored.parent / "dev_variance.json").read_text())
    assert written["split"] == "dev" and written["n"] == 1 and written["prompt_id"] == "appeal_v1"
    assert scored.read_text() == "scored run 1"


def test_a_split_with_no_built_cases_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(variance, "case_ids", lambda split: [])
    with pytest.raises(SystemExit):
        variance.build("test", "appeal_v1")
