"""Compare an edited letter with the generated one. Only dates, amounts and IDs count as facts.

Extracted: ISO, M/D/Y, "Month D, YYYY" and "D Month YYYY" dates; digit amounts; capital-led IDs that hold a digit,
and "SH Plan X". Facts are compared in the order they appear, so swapping two values is a change. Prose edits change
nothing. A value rewritten in a form not extracted (words for an amount, a lowercased ID) shows as removed only,
but it still counts as a change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_DATE = re.compile(
    rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\b|\b{_MONTH} \d{{1,2}},? \d{{4}}\b|\b\d{{1,2}} {_MONTH},? \d{{4}}\b"
)
_PAYER = re.compile(r"\bSH Plan [A-Z]\b")
# A capital-led token that holds a digit: claim, plan reference, member, procedure code, group-CARC, policy, document IDs.
_ID = re.compile(r"\b(?=[A-Z0-9-]*\d)[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*\b")
_LIST_NUMBER = re.compile(r"^\s*\d+\.(?=\s)", re.M)
_NUMBER = re.compile(r"(?<![\w.-])\$?\d[\d,]*(?:\.\d+)?(?![\w-])")
KINDS = ("date", "amount", "id")


@dataclass(frozen=True)
class FactChange:
    kind: str
    removed: list[str]
    added: list[str]


def extract_facts(text: str) -> dict[str, list[str]]:
    dates = _DATE.findall(text)
    rest = _DATE.sub(" ", text)
    ids = _PAYER.findall(rest) + _ID.findall(rest)
    rest = _ID.sub(" ", _PAYER.sub(" ", rest))
    rest = _LIST_NUMBER.sub(" ", rest)
    amounts = [a.lstrip("$").replace(",", "") for a in _NUMBER.findall(rest)]
    return {"date": dates, "amount": amounts, "id": ids}


def changed_facts(generated: str, edited: str) -> list[FactChange]:
    before, after = extract_facts(generated), extract_facts(edited)
    out: list[FactChange] = []
    for kind in KINDS:
        removed, added = _ordered_diff(before[kind], after[kind])
        if removed or added:
            out.append(FactChange(kind, removed, added))
    return out


def _ordered_diff(old: list[str], new: list[str]) -> tuple[list[str], list[str]]:
    """Compare facts in letter order, so a swap of two values is a change. Equal lengths compare place by place."""
    if len(old) == len(new):
        pairs = [(o, n) for o, n in zip(old, new, strict=True) if o != n]
        return [o for o, _ in pairs], [n for _, n in pairs]
    removed: list[str] = []
    added: list[str] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag != "equal":
            removed += old[i1:i2]
            added += new[j1:j2]
    return removed, added
