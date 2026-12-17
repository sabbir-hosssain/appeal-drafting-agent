from pathlib import Path

import pytest

from appeals.review.audit import AuditLog
from appeals.review.diff import changed_facts
from appeals.review.queue import NeedsAcknowledgement, decide_review
from tests.review.test_fixes import REAL

CASES = [
    ("Appeal due by: 2026-08-17", "Appeal due by: one month after 2026-08-17"),
    ("Appeal due by: 2026-08-17", "Appeal due by: no later than a week before 2026-08-17"),
    ("Denied: 110.00 on 2026-06-18", "Denied: 110.00 x10 on 2026-06-18"),
    ("Member ID: B70000105", "Member ID: B70000105 (old b70000106)"),
    ("(ZZ003) on 2026-02-02", "(ZZ003), billed on 2026-02-02 for a visit the week before"),
]


@pytest.mark.parametrize(("old", "new"), CASES)
def test_words_around_an_unchanged_value_are_gated_and_shown(tmp_path: Path, old: str, new: str):
    assert old in REAL
    edited = REAL.replace(old, new)
    diffs = changed_facts(REAL, edited)
    assert any(d.kind == "line" and any(new in a for a in d.added) and d.removed for d in diffs)
    with pytest.raises(NeedsAcknowledgement):
        decide_review(AuditLog(tmp_path / "l.jsonl"), "S-105", "edit", "x", REAL, edited)


def test_whitespace_and_prose_only_edits_stay_free():
    assert changed_facts(REAL, REAL.replace("Date: 2026", "Date:   2026")) == []
    assert changed_facts(REAL, REAL.replace("The file supports", "The file clearly supports")) == []


def test_a_value_change_is_not_also_reported_as_a_line():
    diffs = changed_facts(REAL, REAL.replace("110.00", "999.00"))
    assert [d.kind for d in diffs] == ["amount"]
