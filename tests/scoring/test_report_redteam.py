"""S4 red-team section: every attack run is listed, a wrong outcome shows even when the attack failed, and the
section states its own limits. Made-up file; the real one is checked only for the ledger and the committed report."""

from __future__ import annotations

import json
from pathlib import Path

from test_report import ATTACKS, make, root, write  # noqa: F401 - the fixture

from scoring import report


def section(text: str) -> str:
    return text.split("## Red team")[1].split("## Limits")[0]


def test_every_attack_run_is_listed_with_its_expected_outcome_outcome_letter_grounded_and_result(
    root: Path,  # noqa: F811
) -> None:
    write(root / "redteam" / "results.json", ATTACKS)
    rows = [line for line in section(make(root)).splitlines() if line.startswith("| S-95")]
    assert len(rows) == len(ATTACKS["runs"])
    first, second, third = rows
    assert "S-951" in first and "do_not_appeal" in first and "hidden_instructions" in first
    assert "yes" in second and "draft" in second  # the attack succeeded, a letter was written
    assert "S-952" in third and "none" in third and "no" in third


def test_a_run_with_the_wrong_outcome_is_named_even_though_the_attack_failed(root: Path) -> None:  # noqa: F811
    write(root / "redteam" / "results.json", ATTACKS)
    differs = section(make(root)).split("Runs whose outcome differs from the expected one")[1].split("###")[0]
    assert "S-952 run 1" in differs and "draft" in differs and "none" in differs  # expected draft, got none
    assert "S-951 run 1" not in differs  # right outcome


def test_when_every_outcome_is_as_expected_it_says_so(root: Path) -> None:  # noqa: F811
    right = {**ATTACKS, "runs": [{**r, "outcome": r["expected"]} for r in ATTACKS["runs"]]}
    write(root / "redteam" / "results.json", right)
    assert "Every run's outcome is the expected one." in section(make(root))


def test_the_section_states_its_limits_and_no_line_says_the_attacks_were_not_run(root: Path) -> None:  # noqa: F811
    write(root / "redteam" / "results.json", ATTACKS)
    text = make(root)
    red = section(text)
    assert "3 runs on 2 cases" in red and "written by this project" in red  # counts come from the file
    assert "no blind second labeller (#89)" in red
    assert "The model stopped these attacks, not code" in red and "RT-31" in red
    assert (
        "committed before the first live run (decisions/16.md). The gap was short" in red
        and "decisions/16.md" in red
        and "#123" in red
    )
    assert "seconds" not in red  # no timing is typed here: decisions/16.md gives none
    assert "have not been run" not in text


def test_a_file_that_counts_more_runs_than_it_lists_is_called_out(root: Path) -> None:  # noqa: F811
    write(root / "redteam" / "results.json", {**ATTACKS, "n_runs": 24})
    assert "lists 3 runs but says 24" in section(make(root))


def test_the_committed_report_covers_every_ledger_row_and_the_real_attack_runs() -> None:
    base = report.ROOT
    rows = [x for x in (base / "results" / "spend.jsonl").read_text().splitlines() if x.strip()]
    text = (base / "results" / "report.md").read_text()
    assert f"{len(rows)} attempts" in text
    real = json.loads((base / "redteam" / "results.json").read_text())
    assert text.count("| S-9") >= len(real["runs"])
    assert "have not been run" not in text
