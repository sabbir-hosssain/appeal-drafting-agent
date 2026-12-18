"""The spend cap and the key handling of live.py. No live call is made."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import anthropic
import pytest

SPEC = importlib.util.spec_from_file_location("live", Path(__file__).parents[2] / "scripts" / "live.py")
assert SPEC and SPEC.loader
live = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(live)
CAPS = {"max_usd": 20, "max_runs": 260, "allowance_per_run_usd": 0.15}


def ledger(tmp_path: Path, runs: int, usd: float) -> Path:
    path = tmp_path / "spend.jsonl"
    path.write_text("".join(json.dumps({"usd": usd}) + "\n" for _ in range(runs)))
    return path


def test_a_batch_inside_both_caps_may_start(tmp_path: Path) -> None:
    assert live.allowed(20, CAPS, tmp_path / "none.jsonl") is None


def test_the_run_cap_and_the_spend_cap_each_refuse(tmp_path: Path) -> None:
    assert "cap of 260" in live.allowed(11, CAPS, ledger(tmp_path, 250, 0.01))
    assert "would pass $20" in live.allowed(10, CAPS, ledger(tmp_path, 100, 0.19))


def test_a_malformed_key_file_is_never_echoed(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY sk-ant-planted-value")
    with pytest.raises(SystemExit) as stop:
        live.read_key(env)
    assert "planted" not in str(stop.value)


def test_key_shapes_are_masked() -> None:
    assert live.KEY.sub("[key]", "bad key sk-ant-api03-abc_DEF") == "bad key [key]"


def test_a_worktree_uses_the_main_checkouts_key_file(tmp_path: Path) -> None:
    main, lane = tmp_path / "main", tmp_path / "main" / ".claude" / "worktrees" / "agent"
    git = ["git", "-c", "user.name=x", "-c", "user.email=x@example.com"]
    subprocess.run([*git, "init", "-q", str(main)], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], cwd=main, check=True)
    subprocess.run([*git, "worktree", "add", "-q", str(lane)], cwd=main, check=True, capture_output=True)
    assert live.key_file(lane).resolve() == (main / ".env").resolve()
    assert live.key_file(main).resolve() == (main / ".env").resolve()


class Refuses:
    def __init__(self, **_: object) -> None:
        self.models = self

    def retrieve(self, model: str) -> None:
        error = anthropic.AuthenticationError.__new__(anthropic.AuthenticationError)
        error.args, error.status_code = ("sk-ant-planted",), 401
        raise error


def test_a_refused_key_is_reported_without_repeating_it() -> None:
    why = live.key_problem("sk-ant-planted", client=Refuses)
    assert why and "401" in why and "planted" not in why


@pytest.mark.parametrize("status,says", [(403, "must replace"), (404, "doesn't know the model"), (429, "try again"), (500, "try again"), (529, "try again")])
def test_only_a_refused_key_asks_for_a_new_one(status: int, says: str) -> None:
    class Fails(Refuses):
        def retrieve(self, model: str) -> None:
            error = anthropic.APIStatusError.__new__(anthropic.APIStatusError)
            error.args, error.status_code = ("x",), status
            raise error

    why = live.key_problem("sk-ant-planted", client=Fails)
    assert why and says in why and (("must replace" in why) == (status == 403))


def test_an_accepted_key_is_no_problem() -> None:
    class Accepts(Refuses):
        def retrieve(self, model: str) -> None:
            return None

    assert live.key_problem("sk-ant-planted", client=Accepts) is None


def test_a_refused_key_stops_the_batch_before_any_run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("sys.argv", ["live.py", "S-101", "--prompt", "appeal_v1"])
    monkeypatch.setattr(live, "read_key", lambda _: "sk-ant-planted")
    monkeypatch.setattr(live, "key_problem", lambda _: "refused")
    monkeypatch.setattr(live, "run_cases", lambda *_: pytest.fail("a case was run"))
    assert live.main() == 1 and "nothing was run" in capsys.readouterr().out


@pytest.mark.parametrize("results,ran,code", [([0, 0, 0], 3, 0), ([1, 1, 0], 2, 1), ([1, 0, 1], 3, 1), ([0, 1, 1], 3, 1)])
def test_two_failures_in_a_row_stop_the_batch(results: list[int], ran: int, code: int) -> None:
    seen: list[str] = []
    assert live.run_cases(["S-101", "S-102", "S-103"], lambda case: seen.append(case) or results[len(seen) - 1]) == code
    assert len(seen) == ran
