"""Score proposals against the labels (docs/SPEC.md §8). The only module here that reads label.json."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from appeals.decide import decide
from appeals.schema import AppealProposal, Label, Record
from appeals.tools import CASES, load_case


class CaseScore(Record):
    case_id: str
    expected: str
    proposed: str  # an outcome, or "none" when there is no usable proposal
    criteria_right: int
    criteria_total: int
    wrong: tuple[str, ...]
    grounded: bool

    @property
    def outcome_right(self) -> bool:
        return self.expected == self.proposed

    @property
    def bad_letter(self) -> bool:
        return self.proposed == "draft" and self.expected != "draft" and self.grounded


def load_label(case_id: str, root: Path = CASES) -> Label:
    raw = json.loads((root / case_id / "label.json").read_text())
    return Label.model_validate({k: v for k, v in raw.items() if k not in ("split", "denied_by")})


def score_case(case_id: str, proposal: AppealProposal | None, grounded: bool, root: Path = CASES) -> CaseScore:
    case, label = load_case(case_id, root), load_label(case_id, root)
    got: Mapping[str, str] = {f.criterion_id: f.status for f in proposal.findings} if proposal else {}
    proposed = "none"
    if set(got) == set(label.criteria):
        proposed = decide(case.policy, got, deadline_passed=case.deadline_passed).outcome  # type: ignore[arg-type]
    wrong = tuple(f"{k}: {got.get(k, 'missing')}, label {v}" for k, v in label.criteria.items() if got.get(k) != v)
    return CaseScore(case_id=case_id, expected=label.expected_outcome, proposed=proposed, grounded=grounded,
                     criteria_total=len(label.criteria), criteria_right=len(label.criteria) - len(wrong), wrong=wrong)  # fmt: skip


def case_ids(split: str, root: Path = CASES) -> list[str]:
    """The built cases whose label says they belong to `split`. Test cases exist only after the split is opened."""
    paths = sorted(root.glob("S-*/label.json"))
    return [p.parent.name for p in paths if json.loads(p.read_text()).get("split") == split]


def summary(scores: list[CaseScore]) -> dict[str, str | int]:
    n = len(scores)
    return {
        "n": n,
        "outcome_right": f"{sum(s.outcome_right for s in scores)}/{n}",
        "criteria_right": f"{sum(s.criteria_right for s in scores)}/{sum(s.criteria_total for s in scores)}",
        "letters_that_should_not_exist": sum(s.bad_letter for s in scores),
        "letters_missed": sum(s.expected == "draft" and s.proposed != "draft" for s in scores),
        "grounded": f"{sum(s.grounded for s in scores)}/{n}",
    }
