"""Compare an edited letter with the generated one. Only dates, amounts and IDs count as facts.

Any date, number or ID-looking token is a fact, in any common format, so a reformatted value shows up as a removed
value and an added value. Compared as multisets: prose edits change nothing, a changed fact always shows both sides.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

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
        b, a = Counter(before[kind]), Counter(after[kind])
        removed, added = sorted((b - a).elements()), sorted((a - b).elements())
        if removed or added:
            out.append(FactChange(kind, removed, added))
    return out
