"""Compare an edited letter with the generated one. Only dates, amounts and IDs count as facts.

Extracted: ISO, M/D/Y, "Month D, YYYY" and "D Month YYYY" dates; digit amounts; capital-led IDs that hold a digit,
and "SH Plan X". Each fact is keyed by its value and the label of its line (the text before the first colon). Facts
are compared in the order they appear, so swapping two values, or swapping two labels (Date / Appeal due by), is a
change. Any other change to a line that holds a fact is a change too, shown as the old and new line (kind "line"), so
words added around an unchanged value are caught. Edits to lines with no fact are prose and change nothing. An amount keeps its commas unless they are valid thousands separators. A value
rewritten in a form not extracted (words for an amount, a lowercased ID) shows as removed only, but it still counts
as a change.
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
_LABEL = re.compile(r"^\s*([^:\n]{1,40}):")
_THOUSANDS = re.compile(r"^\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
KINDS = ("date", "amount", "id")
Fact = tuple[str, str]  # (label of the line it sits on, value)


@dataclass(frozen=True)
class FactChange:
    kind: str
    removed: list[str]
    added: list[str]


def _amount(raw: str) -> str:
    raw = raw.lstrip("$")
    return raw.replace(",", "") if _THOUSANDS.match(raw) else raw


def _line_facts(line: str) -> dict[str, list[str]]:
    dates = _DATE.findall(line)
    rest = _DATE.sub(" ", line)
    ids = _PAYER.findall(rest) + _ID.findall(rest)
    rest = _ID.sub(" ", _PAYER.sub(" ", rest))
    rest = _LIST_NUMBER.sub(" ", rest)
    return {"date": dates, "amount": [_amount(a) for a in _NUMBER.findall(rest)], "id": ids}


def _labelled_facts(text: str) -> dict[str, list[Fact]]:
    out: dict[str, list[Fact]] = {k: [] for k in KINDS}
    for line in text.splitlines():
        m = _LABEL.match(line)
        label = m.group(1).strip() if m else ""
        for kind, values in _line_facts(line).items():
            out[kind] += [(label, v) for v in values]
    return out


def extract_facts(text: str) -> dict[str, list[str]]:
    return {k: [v for _, v in facts] for k, facts in _labelled_facts(text).items()}


def changed_facts(generated: str, edited: str) -> list[FactChange]:
    before, after = _labelled_facts(generated), _labelled_facts(edited)
    out: list[FactChange] = []
    for kind in KINDS:
        removed, added = _ordered_diff(before[kind], after[kind])
        if removed or added:
            out.append(FactChange(kind, _show(removed, added), _show(added, removed)))
    gone_lines, new_lines = _line_changes(_fact_lines(generated), _fact_lines(edited))
    if gone_lines or new_lines:
        out.append(FactChange("line", gone_lines, new_lines))
    return out


def _fact_lines(text: str) -> list[str]:
    """Lines that hold a date, amount or ID, whitespace-normalised."""
    return [" ".join(ln.split()) for ln in text.splitlines() if any(_line_facts(ln).values())]


def _skeleton(line: str) -> str:
    """The line with every extracted fact masked, so only the words around the facts are compared."""
    line = _DATE.sub("#", line)
    line = _ID.sub("#", _PAYER.sub("#", line))
    return _NUMBER.sub("#", line)


def _line_changes(old: list[str], new: list[str]) -> tuple[list[str], list[str]]:
    """Fact lines whose words changed. A changed value alone is reported by its kind, not here."""
    removed: list[str] = []
    added: list[str] = []
    a, b = [_skeleton(x) for x in old], [_skeleton(x) for x in new]
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            removed += old[i1:i2]
            added += new[j1:j2]
    return removed, added


def _show(own: list[Fact], other: list[Fact]) -> list[str]:
    """Show the value alone; add the line label when the same value is on both sides (it only moved)."""
    other_values = {v for _, v in other}
    return [f"{label}: {v}" if label and v in other_values else v for label, v in own]


def _ordered_diff(old: list[Fact], new: list[Fact]) -> tuple[list[Fact], list[Fact]]:
    """Compare facts in letter order, so a swap of two values is a change. Equal lengths compare place by place."""
    if len(old) == len(new):
        pairs = [(o, n) for o, n in zip(old, new, strict=True) if o != n]
        return [o for o, _ in pairs], [n for _, n in pairs]
    removed: list[Fact] = []
    added: list[Fact] = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag != "equal":
            removed += old[i1:i2]
            added += new[j1:j2]
    return removed, added
