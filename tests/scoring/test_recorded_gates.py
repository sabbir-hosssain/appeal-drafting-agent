"""CI's `test` job enforces the gates on what is recorded: replay each split that has a results file, no model call.

Before A3 records anything there is no results file and this passes with nothing to check. Once `results/<split>.json`
exists, a missing or stale recording raises here and a file that doesn't match its replay fails the build. A failed gate
fails the build on dev. On test it doesn't: the split is scored once and nothing judged changes afterwards, so an honest
failure must stay in the file and lead the report (docs/HARNESS_DESIGN.md section 5), and CI checks that it's there.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scoring import run


@pytest.mark.parametrize("split", ["dev", "test"])
def test_the_recorded_runs_pass_every_gate(split: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPEALS_MODE", "replay")
    path = run.RESULTS_DIR / f"{split}.json"
    if not path.exists():
        return
    committed = json.loads(path.read_text())
    scored = run.score_split(split, committed["prompt_id"])
    gates = run.evaluate(scored)
    assert problems(split, gates, run.report(scored, committed["prompt_id"], gates), committed) == []


def problems(split: str, gates: list[run.GateResult], replayed: dict, committed: dict) -> list[str]:
    out = [] if replayed == committed else ["the results file doesn't match its replay; rerun scoring.run"]
    if split == "dev":
        out += [f"{g.id}: {g.value}" for g in gates if g.status == "fail"]
    return out


def test_a_failed_gate_fails_the_build_on_dev_and_must_be_reported_on_test() -> None:
    gates = [run.GateResult("no_wrong_letter", "fail", "1 wrong letters", "x")]
    honest = {"gates": [{"id": "no_wrong_letter", "status": "fail"}], "gates_pass": False}
    hidden = {"gates": [{"id": "no_wrong_letter", "status": "pass"}], "gates_pass": True}
    assert problems("dev", gates, honest, honest)
    assert problems("test", gates, honest, honest) == []
    assert problems("test", gates, honest, hidden)


def unreported(root: Path) -> bool:
    """The sealed split was opened, but its result isn't in the repo."""
    return (root / "data" / "holdout" / "OPENED.json").exists() and not (root / "results" / "test.json").exists()


def test_once_the_split_is_opened_its_result_must_be_committed() -> None:
    assert not unreported(run.ROOT), "commit results/test.json in the same pull request as OPENED.json, whatever it says"


def test_an_opened_split_without_a_result_is_noticed(tmp_path: Path) -> None:
    assert not unreported(tmp_path)
    (tmp_path / "data" / "holdout").mkdir(parents=True)
    (tmp_path / "data" / "holdout" / "OPENED.json").write_text("{}")
    assert unreported(tmp_path)
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "test.json").write_text("{}")
    assert not unreported(tmp_path)
