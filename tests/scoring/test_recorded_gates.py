"""CI's `test` job enforces the gates on what is recorded: replay each split that has a results file, no model call.

Before A3 records anything there is no results file and this passes with nothing to check. Once `results/<split>.json`
exists, a missing or stale recording raises here, and any failed gate fails the build.
"""

from __future__ import annotations

import json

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
    failed = [f"{g.id}: {g.value}" for g in gates if g.status == "fail"]
    assert not failed, failed
    assert run.report(scored, committed["prompt_id"], gates) == committed, (
        "results file is out of date; rerun scoring.run"
    )
