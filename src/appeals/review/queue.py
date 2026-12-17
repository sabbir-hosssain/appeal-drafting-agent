"""Accept, edit or reject a generated letter. An edit that changes a date, amount or ID must be acknowledged first."""

from __future__ import annotations

from dataclasses import asdict

from appeals.review.audit import AuditLog, Entry
from appeals.review.diff import FactChange, changed_facts


class NeedsAcknowledgement(Exception):
    """The edit changes facts; show them to the specialist, then call again with acknowledged=True."""

    def __init__(self, diffs: list[FactChange]) -> None:
        super().__init__("edited letter changes " + ", ".join(d.kind for d in diffs))
        self.diffs = diffs


def decide_review(
    log: AuditLog,
    case_id: str,
    decision: str,
    reason: str,
    generated: str,
    edited: str | None = None,
    acknowledged: bool = False,
) -> Entry:
    diffs: list[FactChange] = []
    if decision == "edit":
        if edited is None:
            raise ValueError("an edit needs the edited letter")
        diffs = changed_facts(generated, edited)
        if diffs and not acknowledged:
            raise NeedsAcknowledgement(diffs)
    else:
        edited = None
    return log.append(case_id, decision, reason, generated, edited, [asdict(d) for d in diffs])
