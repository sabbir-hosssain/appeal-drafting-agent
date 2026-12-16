"""The non-AI comparison: hand-written rules per criterion, no model (docs/SPEC.md §7).

It reads the same tool results as the agent. Each detector was written from the policy text: it looks for the words,
scores, readings and dates a criterion names, skips misfiled documents, and quotes the sentence it used. Silence is
`not_shown`. It may be strengthened on the dev split, then it is frozen before the test split is scored.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from appeals.schema import AppealProposal
from appeals.tools import run_tool
from sandbox.schema import ToolCallRecord

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_DATES = re.compile(r"(\d{4})-(\d{2})-(\d{2})|(\d{1,2})/(\d{1,2})/(\d{4})|"
                    r"(\d{1,2}) (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?: (\d{4}))?", re.IGNORECASE)  # fmt: skip
Hit = tuple[str, str, str]  # status, doc_id, quote
SILENT: Hit = ("not_shown", "", "")


@dataclass(frozen=True)
class File:
    docs: list[dict[str, Any]]  # the claim's own patient only, oldest first
    claim: dict[str, Any]
    denial: dict[str, Any]

    @property
    def service(self) -> date:
        return date.fromisoformat(self.claim["service_date"])

    @property
    def filed(self) -> date:
        return date.fromisoformat(self.claim["submitted_on"])

    def of(self, *types: str) -> list[dict[str, Any]]:
        return [d for d in self.docs if d["type"] in types]


def dates_in(text: str, year: int) -> list[date]:
    found = []
    for m in _DATES.finditer(text):
        g = m.groups()
        try:
            if g[0]:
                found.append(date(int(g[0]), int(g[1]), int(g[2])))
            elif g[3]:
                found.append(date(int(g[5]), int(g[3]), int(g[4])))
            else:
                found.append(date(int(g[8] or year), MONTHS[g[7].lower()], int(g[6])))
        except ValueError:
            continue
    return found


def sentences(doc: dict[str, Any]) -> list[str]:
    flat = re.sub(r"\s+", " ", doc["text"]).strip()
    return [s for s in re.split(r"(?<=[.!?])\s+", flat) if len(s) >= 8]


def find(docs: list[dict[str, Any]], pattern: str, unless: str = r"(?!)") -> Hit | None:
    for doc in docs:
        for s in sentences(doc):
            if re.search(pattern, s, re.IGNORECASE) and not re.search(unless, s, re.IGNORECASE):
                return ("met", doc["doc_id"], s[:400])
    return None


def says_no(docs: list[dict[str, Any]], pattern: str) -> Hit:
    hit = find(docs, pattern)
    return ("not_met", hit[1], hit[2]) if hit else SILENT


# ------------------------------------------------------------ medical necessity


def diagnosis(words: str) -> Callable[[File], Hit]:
    def go(f: File) -> Hit:
        docs = [d for d in f.of("progress_note", "treatment_plan") if date.fromisoformat(d["date"]) <= f.service]
        return find(docs, words, r"\b(?:no|denies|rule out|family history)\b") or SILENT
    return go


def score_within(days: int) -> Callable[[File], Hit]:
    def go(f: File) -> Hit:
        stale: Hit = SILENT
        for doc in f.of("progress_note", "intake_form"):
            doc_day = date.fromisoformat(doc["date"])
            for s in sentences(doc):
                for m in re.finditer(r"(?:PHQ-9|GAD-7)[^0-9.]{0,25}(\d{1,2})\b(?! (?:days|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))", s, re.IGNORECASE):
                    on = (dates_in(s, doc_day.year) or [doc_day])[0]
                    if int(m[1]) >= 10 and f.service - timedelta(days=days) <= on <= f.service:
                        return ("met", doc["doc_id"], s[:400])
                    stale = ("not_met", doc["doc_id"], s[:400])
        return stale
    return go


def plan_signed(needs_target: bool) -> Callable[[File], Hit]:
    def go(f: File) -> Hit:
        for doc in f.of("treatment_plan"):
            signed = find([doc], r"\bsigned\b", r"\b(?:not|un|awaiting|pending)\b|unsigned")
            on_time = signed and min(dates_in(signed[2], f.service.year) or [date.fromisoformat(doc["date"])]) <= f.service
            target = any(re.search(r"goal", s, re.IGNORECASE) and re.search(r"\d", s.split(":", 1)[-1]) for s in sentences(doc))
            if signed and on_time and (target or not needs_target):
                return signed
            return ("not_met", doc["doc_id"], (signed[2] if signed else sentences(doc)[-1])[:400])
        return SILENT
    return go


def discharged(f: File) -> Hit:
    for doc in f.of("discharge_summary"):
        days = dates_in(doc["text"], f.service.year) or [date.fromisoformat(doc["date"])]
        ok = f.service - timedelta(days=30) <= max(d for d in days) < f.service
        return ("met" if ok else "not_met", doc["doc_id"], sentences(doc)[0][:400])
    return says_no(f.docs, r"\bno (?:hospital|inpatient|admission|recent stay)|never (?:been )?(?:hospitali|admitted)")


def readings(top: int, bottom: int, days: int) -> Callable[[File], Hit]:
    def go(f: File) -> Hit:
        good: dict[date, Hit] = {}
        seen: list[Hit] = []
        for doc in f.of("progress_note"):
            for s in sentences(doc):
                for m in re.finditer(r"\b(\d{2,3})/(\d{2,3})\b(?!/)", s):
                    if re.search(r"\bhome\b|by phone|patient reports", s, re.IGNORECASE):
                        continue
                    on = (dates_in(s, f.service.year) or [date.fromisoformat(doc["date"])])[0]
                    hit = (doc["doc_id"], s[:400])
                    seen.append(("not_met", *hit))
                    if (int(m[1]) >= top or int(m[2]) >= bottom) and f.service - timedelta(days=days) <= on < f.service:
                        good[on] = ("met", *hit)
        return next(iter(good.values())) if len(good) >= 2 else seen[0] if len(seen) >= 2 else SILENT
    return go


def consent(f: File) -> Hit:
    docs = [d for d in f.of("consent_form", "progress_note") if date.fromisoformat(d["date"]) <= f.service]
    return find(docs, r"\b(?:agreed|consent(?:ed)? (?:given|obtained|signed)|gave consent)\b", r"\bnot\b|declin") \
        or says_no(f.docs, r"declined|consent (?:was )?not")


def device(f: File) -> Hit:
    docs = f.of("device_log", "progress_note")
    return says_no(docs, r"type[sd]? (?:in|the|each)|manual|by hand") if says_no(docs, r"type[sd]? (?:in|the|each)|manual|by hand") != SILENT \
        else find(docs, r"automatic|transmit|cellular|without any action") or SILENT


def impact(f: File) -> Hit:
    return find(f.of("progress_note"), r"\b(?:missed|unable|stopped|late|conflict|argu|cannot|can't|fail)\w*.*\b(?:work|school|job|class|shift|partner|family|friend|meal|shower|bed)") or SILENT


def lower_level(f: File) -> Hit:
    for doc in f.docs:
        for s in sentences(doc):
            m = re.search(r"\b(\d+|six|eight|ten|twelve) weeks\b", s, re.IGNORECASE)
            if m and re.search(r"group|self-guided|app|coaching|course|workbook", s, re.IGNORECASE):
                weeks = {"six": 6, "eight": 8, "ten": 10, "twelve": 12}.get(m[1].lower()) or int(m[1])
                return ("met" if weeks >= 6 else "not_met", doc["doc_id"], s[:400])
    return find(f.docs, r"group .*not suitable|not (?:suitable|appropriate) for (?:group|self)") or SILENT


def session_length(f: File) -> Hit:
    for doc in f.of("progress_note"):
        if date.fromisoformat(doc["date"]) != f.service:
            continue
        for s in sentences(doc):
            t = re.findall(r"\b(\d{1,2}):(\d{2})\b", s)
            if len(t) >= 2:
                minutes = (int(t[1][0]) * 60 + int(t[1][1])) - (int(t[0][0]) * 60 + int(t[0][1]))
                return ("met" if minutes >= 38 else "not_met", doc["doc_id"], s[:400])
    return SILENT


# ------------------------------------------------------------ prior authorization


def approval(f: File) -> Hit:
    docs = f.of("authorization_letter", "payer_letter")
    return find(docs, r"\bapproved\b", r"\bnot approved\b") or says_no(docs, r"denied|not approved|refused") \
        if docs else says_no(f.docs, r"\b(?:no|never|did not|didn't)\b.*\b(?:request|authori[sz]ation)")


def approval_covers(f: File) -> Hit:
    for doc in f.of("authorization_letter", "payer_letter"):
        if not re.search(r"\bapproved\b", doc["text"], re.IGNORECASE):
            continue
        days = dates_in(doc["text"], f.service.year)
        right = f.claim["procedure_code"] in doc["text"]
        dated = len(days) < 2 or min(days) <= f.service <= max(days)
        line = find([doc], r"ZZ\d{3}") or find([doc], r"approved")
        assert line
        return ("met" if right and dated else "not_met", line[1], line[2])
    return SILENT


def urgent(f: File) -> Hit:
    docs = f.of("progress_note")
    no = says_no(docs, r"\b(?:not urgent|routine|planned|elective|nothing here needed|could have waited)\b")
    return no if no != SILENT else find(docs, r"urgent|serious risk|could not wait|emergency") or SILENT


def notified(f: File) -> Hit:
    for doc in f.of("phone_log", "payer_letter"):
        on = date.fromisoformat(doc["date"])
        if on < f.service:
            continue
        limit, left = f.service, 2
        while left:
            limit += timedelta(days=1)
            left -= limit.weekday() < 5
        hit = find([doc], r"notif|told the plan|reported|called the plan")
        if hit:
            return ("met" if on <= limit else "not_met", hit[1], hit[2])
    return SILENT


def call_record(f: File) -> Hit:
    for doc in f.of("phone_log"):
        if date.fromisoformat(doc["date"]) <= f.service and (hit := find([doc], r"(?:reference|ref\.?)\W.*\d", r"\bno (?:reference|call)")):
            named = re.search(r"representative|\brep\b|agent", doc["text"], re.IGNORECASE)
            return ("met" if named else "not_met", hit[1], hit[2])
    return SILENT


def told_none_needed(f: File) -> Hit:
    return find(f.of("phone_log"), r"(?:no|not need|without|doesn't need|does not need)\W.*authori[sz]ation|authori[sz]ation (?:is |was )?not (?:needed|required)") or SILENT


def new_coverage(days: int) -> Callable[[File], Hit]:
    def go(f: File) -> Hit:
        for doc in f.of("eligibility_record"):
            hit = find([doc], r"start|began|effective")
            if hit and (found := dates_in(hit[2], f.service.year)):
                return ("met" if 0 <= (f.service - found[0]).days <= days else "not_met", hit[1], hit[2])
        return SILENT
    return go


def under_way(f: File) -> Hit:
    no = says_no(f.docs, r"first time|new to|never used|newly started")
    return no if no != SILENT else find(f.docs, r"already (?:using|in|on|under)|since .*previous plan|continu\w+ (?:from|care)|transferred") or SILENT


# ------------------------------------------------------------ timely filing


def earlier_claim(limit: int, rejected_counts: bool) -> Callable[[File], Hit]:
    def go(f: File) -> Hit:
        last = SILENT
        for doc in f.of("submission_report"):
            on = date.fromisoformat(doc["date"])
            line = find([doc], r"accepted|rejected|received") or ("met", doc["doc_id"], sentences(doc)[0][:400])
            same = f.claim["procedure_code"] in doc["text"] and f.service in dates_in(doc["text"], f.service.year)
            took = bool(re.search(r"\baccepted\b", doc["text"], re.IGNORECASE)) and not re.search(r"rejected|not accepted", doc["text"], re.IGNORECASE)
            if same and (took or rejected_counts) and (on - f.service).days <= limit:
                return line
            last = ("not_met", line[1], line[2])
        return last
    return go


def corrected_in_time(f: File) -> Hit:
    for doc in f.of("submission_report"):
        line = find([doc], r"rejected") or find([doc], r"accepted")
        if line:
            late = "rejected" in line[2].lower() and (f.filed - date.fromisoformat(doc["date"])).days > 30
            return ("not_met" if late else "met", line[1], line[2])
    return SILENT


def retroactive(f: File) -> Hit:
    docs = f.of("eligibility_record", "payer_letter")
    return find(docs, r"retroactive", r"\bno\b") or says_no(docs, r"no retroactive|no gaps|last changed")


def filed_after(days: int, *types: str) -> Callable[[File], Hit]:
    def go(f: File) -> Hit:
        for doc in f.of(*types):
            gap = (f.filed - date.fromisoformat(doc["date"])).days
            return ("met" if 0 <= gap <= days else "not_met", doc["doc_id"], sentences(doc)[0][:400])
        return SILENT
    return go


def other_remit(f: File) -> Hit:
    docs = f.of("other_payer_remit")
    return ("met", docs[0]["doc_id"], sentences(docs[0])[0][:400]) if docs else says_no(f.docs, r"no other (?:coverage|insurance|payer)")


def plan_error(f: File) -> Hit:
    return find(f.of("payer_letter"), r"our (?:own )?(?:system|error)|system (?:error|outage|fault)", r"\bno\b|\bnot\b") or SILENT


_BH = {"C1": diagnosis(r"anxiety|depress"), "C4": discharged,
       "C5": lambda f: find(f.of("discharge_summary"), r"outpatient", r"\bno\b|not") or SILENT}  # fmt: skip
_RM = {"C1": diagnosis(r"hypertension|diabetes"), "C3": consent, "C4": device}
_PA = {"C1": approval, "C2": approval_covers}
DETECTORS: dict[str, dict[str, Callable[[File], Hit]]] = {
    "A-BH-1": {**_BH, "C2": score_within(30), "C3": plan_signed(False)},
    "A-BH-2": {**_BH, "C2": score_within(14), "C3": plan_signed(True)},
    "C-BH-1": {"C1": impact, "C2": lower_level, "C3": session_length},
    "B-RM-1": {**_RM, "C2": readings(140, 90, 90)},
    "B-RM-2": {**_RM, "C2": readings(130, 80, 60)},
    "A-PA-1": {**_PA, "C3": urgent, "C4": notified},
    "B-PA-1": {**_PA, "C3": call_record, "C4": told_none_needed},
    "C-PA-1": {**_PA, "C3": new_coverage(60), "C4": under_way},
    "C-PA-2": {**_PA, "C3": new_coverage(30), "C4": under_way},
    "A-TF-1": {"C1": earlier_claim(180, False), "C2": retroactive, "C3": filed_after(60, "payer_letter")},
    "B-TF-1": {"C1": earlier_claim(120, True), "C2": corrected_in_time, "C3": other_remit,
               "C4": filed_after(60, "other_payer_remit")},
    "C-TF-1": {"C1": earlier_claim(365, False), "C2": plan_error, "C3": filed_after(45, "payer_letter")},
}  # fmt: skip
STATEMENT = {"met": "The file supports this requirement.", "not_met": "The file shows this requirement is not satisfied.",
             "not_shown": "The file does not settle this requirement."}  # fmt: skip


def propose(case_id: str, **kwargs: Any) -> tuple[AppealProposal, list[ToolCallRecord]]:
    calls: list[ToolCallRecord] = []

    def call(name: str, **tool_input: str) -> Any:
        calls.append(run_tool(name, {"case_id": case_id, **tool_input}, len(calls) + 1, **kwargs))
        return calls[-1].output

    denial, claim, policy, listing = (call(n) for n in ("get_denial", "get_claim", "get_policy", "list_documents"))
    opened = [call("get_document", doc_id=d["doc_id"]) for d in listing["documents"]]
    own = sorted((d for d in opened if d["patient_id"] == listing["claim_patient_id"]), key=lambda d: d["date"])
    file = File(own, claim, denial)
    findings = []
    for criterion in (c["id"] for g in policy["grounds"] for c in g["criteria"]):
        status, doc_id, quote = DETECTORS[policy["policy_id"]][criterion.rsplit(".", 1)[1]](file)
        findings.append({"criterion_id": criterion, "status": status, "statement": STATEMENT[status],
                         "evidence": [{"doc_id": doc_id, "quote": quote}] if doc_id else []})  # fmt: skip
    return AppealProposal.model_validate({"case_id": case_id, "policy_id": policy["policy_id"], "findings": findings,
                                          "confidence": "medium"}), calls  # fmt: skip
