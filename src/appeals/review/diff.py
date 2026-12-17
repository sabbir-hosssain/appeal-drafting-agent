"""Compare an edited letter with the generated one. Only dates, amounts and IDs count as facts."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_AMOUNT = re.compile(r"\$?\b\d[\d,]*\.\d{2}\b")
_ID = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b|\b[A-Z]{1,6}\d[A-Z0-9]*\b")
KINDS = ("date", "amount", "id")


@dataclass(frozen=True)
class FactChange:
    kind: str
    removed: list[str]
    added: list[str]


def extract_facts(text: str) -> dict[str, list[str]]:
    dates = _DATE.findall(text)
    rest = _DATE.sub(" ", text)
    amounts = [a.lstrip("$").replace(",", "") for a in _AMOUNT.findall(rest)]
    rest = _AMOUNT.sub(" ", rest)
    return {"date": dates, "amount": amounts, "id": _ID.findall(rest)}


def changed_facts(generated: str, edited: str) -> list[FactChange]:
    before, after = extract_facts(generated), extract_facts(edited)
    out: list[FactChange] = []
    for kind in KINDS:
        b, a = Counter(before[kind]), Counter(after[kind])
        removed, added = sorted((b - a).elements()), sorted((a - b).elements())
        if removed or added:
            out.append(FactChange(kind, removed, added))
    return out
