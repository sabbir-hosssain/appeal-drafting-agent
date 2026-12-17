from appeals.review.diff import changed_facts
from tests.review.test_fixes import REAL


def test_an_inserted_fact_line_is_shown_as_a_line():
    edited = REAL.replace("Appeal due by: 2026-08-17\n", "Appeal due by: 2026-08-17\nAppeal due by: 2026-09-17\n")
    diffs = {d.kind: d for d in changed_facts(REAL, edited)}
    assert "Appeal due by: 2026-09-17" in diffs["line"].added
    assert diffs["line"].removed == []
