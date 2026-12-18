"""CLI defaults (#92): the committed appeal_v2 recordings, real, with no --prompt and no key."""

from pathlib import Path

import pytest

from appeals import cli
from appeals.review.audit import verify


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for var in ("ANTHROPIC_API_KEY", "APPEALS_MODE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def test_the_default_prompt_is_appeal_v2():
    assert cli.DEFAULT_PROMPT == "appeal_v2"


def test_demo_replays_every_dev_case_from_the_real_recordings(capsys):
    assert cli.main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "no recording" not in out
    assert all(f"S-{n}" in out for n in (101, 105, 120, 141, 148))


def test_show_replays_the_real_recording(capsys):
    assert cli.main(["show", "S-105"]) == 0
    assert "Case S-105  (prompt appeal_v2)" in capsys.readouterr().out


def test_review_writes_the_log_outside_the_repo(tmp_path: Path, capsys):
    for n in range(101, 121):  # find a case whose real recording decides a letter
        code = cli.main(["show", f"S-{n}"])
        if code == 0 and "--- letter ---" in capsys.readouterr().out:
            case = f"S-{n}"
            break
    else:
        pytest.fail("no dev case has a letter")
    assert cli.main(["review", case, "--decision", "accept", "--reason", "reads right"]) == 0
    log = cli.default_log()
    assert log == tmp_path / "state" / "appeals" / "review_log.jsonl"
    assert verify(log) == 1
    assert not log.is_relative_to(cli.ROOT)


def test_the_default_log_is_not_in_the_repo(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("XDG_STATE_HOME")
    assert not cli.default_log().is_relative_to(cli.ROOT)


def test_live_mode_names_the_real_cause(monkeypatch, capsys):
    monkeypatch.setenv("APPEALS_MODE", "live")
    assert cli.main(["show", "S-105"]) == 1
    err = capsys.readouterr().err
    assert "APPEALS_MODE=live" in err and "scripts/live.py" in err
    assert "no recording" not in err


def test_demo_in_live_mode_stops_with_the_same_message(monkeypatch, capsys):
    monkeypatch.setenv("APPEALS_MODE", "live")
    assert cli.main(["demo", "--cases", "S-105", "S-106"]) == 1
    assert "scripts/live.py" in capsys.readouterr().err


def test_an_unknown_mode_is_a_message_not_a_traceback(monkeypatch, capsys):
    monkeypatch.setenv("APPEALS_MODE", "bogus")
    assert cli.main(["show", "S-105"]) == 2
    err = capsys.readouterr().err
    assert "APPEALS_MODE" in err and "bogus" in err and "Traceback" not in err


def test_a_missing_edited_file_is_a_message_not_a_traceback(tmp_path: Path, capsys):
    args = ["review", "S-105", "--decision", "edit", "--reason", "fix", "--edited", str(tmp_path / "nope.txt")]
    assert cli.main([*args, "--log", str(tmp_path / "log.jsonl")]) == 2
    err = capsys.readouterr().err
    assert "nope.txt" in err and "Traceback" not in err
    assert not (tmp_path / "log.jsonl").exists()
