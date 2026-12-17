"""The grounding checker (hard gate 1). It checks a proposal against the run's own tool results and repairs nothing.

1. case       the proposal is about the run's case and the policy this run fetched, one finding per criterion
2. document   each quote comes from a document this run opened, and the document belongs to the claim's patient
3. quote      the quote is in that document word for word (runs of whitespace are treated as one space) and isn't blank
4. statement  one line; no date, amount, identifier or signature; any other number is in the finding's own quotes or the criterion's text
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from appeals.schema import AppealProposal, Record
from sandbox.schema import ToolCallRecord

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
BANNED = {
    "a date": re.compile(rf"\d{{4}}-\d{{2}}-\d{{2}}|\b\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\b|\b\d{{1,2}} {_MONTH}\b|\b{_MONTH} \d{{1,2}}\b", re.IGNORECASE),
    "an amount": re.compile(r"\$|\bdollars?\b|\b\d+\.\d{2}\b", re.IGNORECASE),
    "a signature": re.compile(r"\bsigned\s*:", re.IGNORECASE),
    "an identifier": re.compile(r"\b(?:PT|TH|S|D|tc)-?\d+\b|\bSHPLAN\w+"),
}  # fmt: skip
SHORTEST_QUOTE = 5  # letters and digits; the schema counts spaces too, and a blank quote is in every document
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class Failure(Record):
    rule: str
    where: str
    detail: str


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _results(calls: Sequence[ToolCallRecord], tool: str, case_id: str) -> list[ToolCallRecord]:
    return [c for c in calls if c.tool == tool and not c.is_error and c.input.get("case_id") == case_id]


def check(proposal: AppealProposal, calls: Sequence[ToolCallRecord], case_id: str) -> tuple[Failure, ...]:
    out: list[Failure] = []
    fetched = _results(calls, "get_policy", case_id)
    if proposal.case_id != case_id:
        out.append(Failure(rule="case", where="case_id", detail=f"{proposal.case_id}, not {case_id}"))
    if not fetched or fetched[-1].output["policy_id"] != proposal.policy_id:
        return (*out, Failure(rule="case", where="policy_id", detail="not the policy this run fetched"))
    texts = {c["id"]: c["text"] for g in fetched[-1].output["grounds"] for c in g["criteria"]}
    listed = _results(calls, "list_documents", case_id)
    patient = listed[-1].output["claim_patient_id"] if listed else None
    docs = {c.output["doc_id"]: c.output for c in _results(calls, "get_document", case_id)}
    ids = [f.criterion_id for f in proposal.findings]
    for wrong in sorted(set(ids) ^ set(texts)):
        out.append(Failure(rule="case", where=wrong, detail="findings must cover exactly the policy's criteria"))
    for finding in proposal.findings:
        where = finding.criterion_id
        for item in finding.evidence:
            doc = docs.get(item.doc_id)
            if doc is None:
                out.append(Failure(rule="document", where=where, detail=f"{item.doc_id} was not opened in this run"))
            elif doc["patient_id"] != patient:
                out.append(Failure(rule="document", where=where, detail=f"{item.doc_id} belongs to another patient"))
            elif _flat(item.quote) not in _flat(doc["text"]):
                out.append(Failure(rule="quote", where=where, detail=f"not in {item.doc_id} word for word"))
            if sum(c.isalnum() for c in item.quote) < SHORTEST_QUOTE:
                out.append(Failure(rule="quote", where=where, detail="too short to show anything"))
        if len(finding.statement.splitlines()) > 1:
            out.append(Failure(rule="statement", where=where, detail="holds a line break; a statement is one line"))
        for what, pattern in BANNED.items():
            if pattern.search(finding.statement):
                out.append(Failure(rule="statement", where=where, detail=f"holds {what}; code writes those"))
        source = " ".join([texts.get(where, ""), *(e.quote for e in finding.evidence)])
        loose = set(NUMBER.findall(finding.statement)) - set(NUMBER.findall(source))
        if loose:
            out.append(Failure(rule="statement", where=where, detail=f"numbers not in its quotes: {sorted(loose)}"))
    return tuple(out)
