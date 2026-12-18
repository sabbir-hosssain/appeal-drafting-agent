"""S4 review fixes: cost shows cached tokens, lost letters are counted from the expected outcome, every miss is explained."""

from __future__ import annotations

from pathlib import Path

from test_report import make, root  # noqa: F401 - the fixture

from scoring import report


def test_cost_shows_the_cached_tokens_and_the_total_the_model_read(root: Path) -> None:  # noqa: F811
    text = make(root)
    assert "cache read" in text and "cache write" in text
    assert "3330" in text  # 100 + 200 uncached, 3000 read from cache, 30 written to it, summed from the ledger


def test_limits_count_lost_letters_from_the_expected_outcome(root: Path) -> None:  # noqa: F811
    limits = make(root).split("## Limits")[1]
    assert "In 3 of those refused answers" in limits
    assert "2 of them cost a letter that was due" in limits  # S-911 twice expected draft; S-913 expected do_not_appeal


def test_every_miss_row_carries_an_explanation_for_its_case(root: Path) -> None:  # noqa: F811
    text = make(root)
    assert "EXPLAIN[dev/agent/S-901]" in text and "EXPLAIN[dev/baseline/S-902]" in text
    assert "EXPLAIN[test/baseline/S-913]" in text
    assert "EXPLAIN[dev/agent/S-903]" not in text


def test_the_real_explainer_for_the_agent_miss_gives_the_label_the_statement_and_the_decision_note() -> None:
    explain = report.make_explainer(report.ROOT, {"dev": "appeal_v2", "test": "appeal_v2"})
    text = explain("dev", "agent", "S-115", ["B-PA-1.C4: not_met, label not_shown"])
    assert "no earlier call for the last criterion to be about" in text  # the label's rationale
    assert "decisions/13.md" in text and "v1" in text  # the note that v1 made the same call
    assert "B-PA-1.C4" in text and "The agent wrote:" in text  # its own statement, replayed


def test_the_real_explainer_for_a_baseline_miss_gives_the_label_and_says_what_is_not_known() -> None:
    explain = report.make_explainer(report.ROOT, {"dev": "appeal_v2", "test": "appeal_v2"})
    text = explain("test", "baseline", "S-123", ["C-BH-1.C1: not_shown, label met", "C-BH-1.C3: not_met, label met"])
    assert "The label says:" in text
    assert "found nothing" in text and "not recorded" in text


def test_a_baseline_miss_with_a_recorded_cause_quotes_it_and_does_not_say_not_recorded() -> None:
    explain = report.make_explainer(report.ROOT, {"dev": "appeal_v2", "test": "appeal_v2"})
    s110 = explain("dev", "baseline", "S-110", ["B-RM-1.C3: not_shown, label met"])
    assert "entered the agreement in the chart" in s110 and "decisions/2.md" in s110
    assert "not recorded" not in s110
    s142 = explain("dev", "baseline", "S-142", ["A-BH-2.C2: not_met, label not_shown"])
    assert "newer questionnaire" in s142 and "decisions/2.md" in s142
    assert "not recorded" not in s142


def test_a_note_about_several_cases_is_not_quoted_as_the_cause_of_one() -> None:
    explain = report.make_explainer(report.ROOT, {"dev": "appeal_v2", "test": "appeal_v2"})
    text = explain("dev", "baseline", "S-110", ["B-RM-1.C3: not_shown, label met"])
    assert "S-142 A-BH-2.C2 is a wrong outcome" not in text


def test_the_committed_report_no_longer_says_not_recorded_for_the_two_dev_baseline_misses() -> None:
    lines = (report.ROOT / "results" / "report.md").read_text().splitlines()
    rows = [x for x in lines if x.startswith(("| S-110", "| S-142"))]
    assert len(rows) == 2 and all("not recorded" not in r for r in rows)


def test_the_stated_sources_include_the_label_files_and_the_decision_notes() -> None:
    decisions = (report.ROOT / "decisions" / "15.md").read_text()
    for text in (report.__doc__ or "", decisions):
        assert "label.json" in text and "decisions/" in text
        assert "No number in the report is typed" not in text
