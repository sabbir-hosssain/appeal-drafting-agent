from pathlib import Path

import pytest

from appeals.review.audit import AuditLog
from appeals.review.diff import changed_facts
from appeals.review.queue import NeedsAcknowledgement, decide_review
from tests.review.test_fixes import REAL


def _swap(text: str, a: str, b: str) -> str:
    return text.replace(a, "\0").replace(b, a).replace("\0", b)


@pytest.mark.parametrize(
    ("a", "b"),
    [("Date:", "Appeal due by:"), ("Claim:", "Member ID:"), ("Service:", "Denied:")],
)
def test_swapping_labels_is_gated(tmp_path: Path, a: str, b: str):
    swapped = _swap(REAL, a, b)
    assert swapped != REAL
    assert changed_facts(REAL, swapped)
    with pytest.raises(NeedsAcknowledgement):
        decide_review(AuditLog(tmp_path / "l.jsonl"), "S-105", "edit", "x", REAL, swapped)


def test_label_swap_shows_the_new_label():
    diffs = changed_facts(REAL, _swap(REAL, "Date:", "Appeal due by:"))
    shown = [s for d in diffs for s in d.added]
    assert "Appeal due by: 2026-07-20" in shown


def test_replacement_inside_an_edit_that_also_drops_a_fact_is_reported():
    edited = REAL.replace("2026-08-17", "2026-09-17").replace("- D1: submission report, 2026-05-14\n", "")
    assert edited != REAL
    diffs = {d.kind: d for d in changed_facts(REAL, edited)}
    assert "2026-09-17" in diffs["date"].added
    assert "2026-08-17" in diffs["date"].removed
    assert "2026-05-14" in diffs["date"].removed


@pytest.mark.parametrize("new", ["11,0.00", "1,10.00", "1,1,0.00"])
def test_misplaced_commas_in_an_amount_are_a_change(new: str):
    diffs = changed_facts(REAL, REAL.replace("110.00", new))
    assert any(d.kind == "amount" and new in d.added for d in diffs)


def test_valid_thousands_separator_is_not_a_change():
    assert changed_facts("Denied: 1,110.00 on 2026-06-18", "Denied: 1110.00 on 2026-06-18") == []
