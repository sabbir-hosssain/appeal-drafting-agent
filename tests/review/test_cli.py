"""The command line on replayed runs. A fake replay stands in for recordings; no model, no key, no connection."""

from pathlib import Path

import pytest

from appeals import cli, tools
from appeals.agent import loop
from appeals.agent.case_run import CaseResult
from appeals.decide import decide
from appeals.review.audit import verify
from appeals.schema import AppealProposal, Evidence, Finding

NOTHING = dict.fromkeys(("B-TF-1.C1", "B-TF-1.C2", "B-TF-1.C3", "B-TF-1.C4"), "not_shown")
LETTER = "DRAFT\nClaim: CLM-100234\nDenied: 125.50 on 2026-03-02\nAppeal due by: 2026-08-17\nSigned: ____\n"


def _result(case_id: str, statuses: dict[str, str], with_letter: bool) -> CaseResult:
    case = tools.load_case(case_id)
    findings = tuple(
        Finding(
            criterion_id=c.id,
            status=statuses.get(c.id, "met"),
            statement="stated",
            evidence=(Evidence(doc_id="D1", quote="the exact words"),)
            if statuses.get(c.id, "met") != "not_shown"
            else (),
        )
        for c in case.policy.criteria()
    )
    proposal = AppealProposal(case_id=case_id, policy_id=case.policy.policy_id, findings=findings, confidence="high")
    decision = decide(case.policy, {f.criterion_id: f.status for f in findings}, deadline_passed=False)
    return CaseResult(
        case_id=case_id, prompt_id="p", proposal=proposal, tool_calls=(), grounding_failures=(),
        decision=decision, letter=LETTER if with_letter else None, needs_person=False, reason=None,
    )  # fmt: skip


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> dict[str, CaseResult]:
    results: dict[str, CaseResult] = {}

    def replay_case(case_id: str, prompt_id: str, **_: object) -> CaseResult:
        if case_id not in results:
            raise loop.MissingRecording(f"no recording for {prompt_id}/{case_id}")
        return results[case_id]

    monkeypatch.setattr(cli, "replay_case", replay_case)
    for var in ("ANTHROPIC_API_KEY", "APPEALS_MODE"):
        monkeypatch.delenv(var, raising=False)
    return results


def test_show_prints_findings_outcome_and_the_letter(fake, capsys):
    fake["S-105"] = _result("S-105", {}, with_letter=True)
    assert cli.main(["show", "S-105"]) == 0
    out = capsys.readouterr().out
    assert "S-105" in out and "B-TF-1.C1" in out and "draft" in out
    assert "the exact words" in out and "Signed: ____" in out


def test_show_without_a_letter_says_so(fake, capsys):
    fake["S-105"] = _result("S-105", NOTHING, with_letter=False)
    assert cli.main(["show", "S-105"]) == 0
    out = capsys.readouterr().out
    assert "no letter" in out.lower() and "needs_evidence" in out


def test_show_a_case_that_went_to_a_person_gives_the_reason(fake, capsys):
    fake["S-105"] = CaseResult(
        case_id="S-105", prompt_id="p", proposal=None, tool_calls=(), grounding_failures=(),
        decision=None, letter=None, needs_person=True, reason="not grounded: 1 failure(s)",
    )  # fmt: skip
    assert cli.main(["show", "S-105"]) == 0
    assert "not grounded" in capsys.readouterr().out


def test_a_missing_recording_is_a_clear_failure_not_a_model_call(fake, capsys):
    assert cli.main(["show", "S-105"]) == 1
    assert "no recording" in capsys.readouterr().err


def test_a_bad_case_id_is_refused(fake, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["show", "../x"])
    assert exc.value.code == 2


def test_review_accept_writes_a_chained_audit_entry(fake, tmp_path: Path, capsys):
    fake["S-105"] = _result("S-105", {}, with_letter=True)
    log = tmp_path / "audit.jsonl"
    args = ["review", "S-105", "--decision", "accept", "--reason", "checked", "--log", str(log)]
    assert cli.main(args) == 0
    assert verify(log) == 1


def test_review_of_a_case_with_no_letter_is_refused(fake, tmp_path: Path, capsys):
    fake["S-105"] = _result("S-105", NOTHING, with_letter=False)
    log = tmp_path / "audit.jsonl"
    assert cli.main(["review", "S-105", "--decision", "accept", "--reason", "x", "--log", str(log)]) == 1
    assert not log.exists()


def test_an_edit_that_changes_a_fact_needs_acknowledgement(fake, tmp_path: Path, capsys):
    fake["S-105"] = _result("S-105", {}, with_letter=True)
    edited = tmp_path / "edited.txt"
    edited.write_text(LETTER.replace("125.50", "152.50"))
    log = tmp_path / "audit.jsonl"
    args = ["review", "S-105", "--decision", "edit", "--reason", "fix", "--edited", str(edited), "--log", str(log)]
    assert cli.main(args) == 1
    assert "152.50" in capsys.readouterr().err and not log.exists()
    assert cli.main([*args, "--acknowledge"]) == 0
    assert verify(log) == 1


def test_an_edit_needs_the_edited_file(fake, tmp_path: Path, capsys):
    fake["S-105"] = _result("S-105", {}, with_letter=True)
    args = ["review", "S-105", "--decision", "edit", "--reason", "fix", "--log", str(tmp_path / "a.jsonl")]
    assert cli.main(args) == 2


def test_demo_lists_each_case_and_fails_if_a_recording_is_missing(fake, capsys):
    fake["S-105"] = _result("S-105", {}, with_letter=True)
    assert cli.main(["demo", "--cases", "S-105", "S-106"]) == 1
    out = capsys.readouterr()
    assert "S-105" in out.out and "draft" in out.out
    assert "S-106" in out.out and "no recording" in out.out


def test_demo_succeeds_when_every_case_replays(fake, capsys):
    fake["S-105"] = _result("S-105", {}, with_letter=True)
    assert cli.main(["demo", "--cases", "S-105"]) == 0
