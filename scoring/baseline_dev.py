"""Score the rule baseline on the dev split: python -m scoring.baseline_dev. Reads labels through appeals.score."""

from __future__ import annotations

from appeals import baseline
from appeals.grounding import check
from appeals.score import CaseScore, score_case, summary
from appeals.tools import CASES

DEV = [f"S-{n}" for n in (*range(101, 121), *range(141, 149))]


def run_dev(ids: list[str] | None = None) -> list[CaseScore]:
    scores = []
    for case_id in ids or [c for c in DEV if (CASES / c).exists()]:
        proposal, calls = baseline.propose(case_id)
        scores.append(score_case(case_id, proposal, grounded=not check(proposal, calls, case_id)))
    return scores


def main() -> None:
    scores = run_dev()
    print(summary(scores))
    for s in scores:
        if s.wrong or not s.outcome_right:
            print(s.case_id, s.expected, s.proposed, *s.wrong, sep=" | ")


if __name__ == "__main__":
    main()
