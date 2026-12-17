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
                    r"(\d{1,2}) (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?: (\d{4}))?|"
                    r"(\d{1,2})/(\d{1,2})/(\d{2})\b", re.IGNORECASE)  # fmt: skip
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
            elif g[9]:
                found.append(date(2000 + int(g[11]), int(g[9]), int(g[10])))
            else:
                found.append(date(int(g[8] or year), MONTHS[g[7].lower()], int(g[6])))
        except ValueError:
            continue
    return found


def split_sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text).strip()
    return [s for s in re.split(r"(?<=[.!?])\s+", flat) if len(s) >= 8]


def sentences(doc: dict[str, Any]) -> list[str]:
    return split_sentences(doc["text"])


def on_date(doc: dict[str, Any]) -> date:
    return date.fromisoformat(doc["date"])


_NEGATION = (r"\b(?:no|not|never|without|nor|none|off|pending|history|father|mother|brother|sister|husband|wife|family)\b"
             r"|\b(?:denies|deny|safe|low|little|minimal|unlikely|negligible|would|only|if)\b"
             r"|n't|\bfail\w*")  # a negation, a hedge, a condition, a failure, or a harm that belongs to someone else
_REFUSAL = r"\b(?:refus|declin|denied|unable|awaiting)"
_CLAUSE = r";|\bbut\b|, so\b"


def affirmed(sentence: str, pattern: str) -> bool:
    """The pattern occurs in a clause that holds no negation (before or after it) and the sentence holds no refusal word.

    A clause ends at a semicolon, "but" or ", so". A rule that cannot tell a statement from its negation stays cautious,
    so a doubtful sentence does not count."""
    if re.search(_REFUSAL, sentence, re.IGNORECASE):
        return False
    return any(re.search(pattern, c, re.IGNORECASE) and not re.search(_NEGATION, re.sub(pattern, " ", c, flags=re.IGNORECASE), re.IGNORECASE)
               for c in re.split(_CLAUSE, sentence, flags=re.IGNORECASE))


def find(docs: list[dict[str, Any]], pattern: str, unless: str = r"(?!)", guard: bool = False) -> Hit | None:
    for doc in docs:
        for s in sentences(doc):
            if re.search(pattern, s, re.IGNORECASE) and not re.search(unless, s, re.IGNORECASE) and (not guard or affirmed(s, pattern)):
                return ("met", doc["doc_id"], s[:400])
    return None


def says_no(docs: list[dict[str, Any]], pattern: str, unless: str = r"(?!)") -> Hit:
    hit = find(docs, pattern, unless)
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
        taken: dict[tuple[str, str], date] = {}  # a later note that only repeats a total does not retake it
        for doc in f.of("progress_note", "intake_form"):
            doc_day = date.fromisoformat(doc["date"])
            for s in sentences(doc):
                for m in re.finditer(r"(?:PHQ-9|GAD-7)[^0-9.]{0,25}(\d{1,2})\b(?! (?:days|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))", s, re.IGNORECASE):
                    key = (m[0][:5].upper(), m[1])
                    retaken = any(affirmed(t, r"\b(?:retook|retaken|repeated the|new questionnaire)\b") for t in sentences(doc))
                    on = (dates_in(s, doc_day.year) or [doc_day if retaken else taken.get(key, doc_day)])[0]
                    taken.setdefault(key, on)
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
            target = any(re.search(r"\b(?:goal|aim|target)\w*", s, re.IGNORECASE) and re.search(r"\d", s.split(":", 1)[-1])
                         for s in sentences(doc))  # fmt: skip
            if signed and on_time and (target or not needs_target):
                return signed
            return ("not_met", doc["doc_id"], (signed[2] if signed else sentences(doc)[-1])[:400])
        return SILENT
    return go


def discharged(f: File) -> Hit:
    for doc in f.of("discharge_summary"):
        last = next((s for s in sentences(doc) if re.search(r"last day|discharged|finished|completed|ended|went home", s, re.IGNORECASE)
                     and dates_in(s, f.service.year)), None)  # fmt: skip
        days = dates_in(last or doc["text"], f.service.year) or [on_date(doc)]
        ok = f.service - timedelta(days=30) <= max(days) < f.service
        return ("met" if ok else "not_met", doc["doc_id"], (last or sentences(doc)[0])[:400])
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
    docs = [d for d in f.of("consent_form", "progress_note", "phone_log") if on_date(d) <= f.service]
    by_patient = r"\b(?:patient|she|he)\b[^.]*\b(?:agreed (?:verbally|to the (?:monitoring|programme|program|plan|treatment))|said\W+yes)\b"
    said = by_patient + r"|\bpatient agreement\b|\bconsent(?:ed)? (?:given|obtained|signed)\b|\bgave consent\b"
    return find(docs, said, r"cancel|\b(?:team|clinician|staff|nurse|doctor)\b", guard=True) \
        or says_no(f.docs, r"declined|consent (?:was )?not")  # fmt: skip


_MANUAL = r"\b(?:typ(?:e|es|ed|ing)|enter(?:s|ed|ing)?)\b[^.]*\b(?:in|reading|readings|numbers)\b|\bmanual|by hand|\bkeys?\b[^.]*\b(?:in|into)\b"
_AUTOMATIC = r"automatic(?! reminder)|transmit|cellular|\bown SIM\b|without any action"
_REPLACED = r"\bback\b|\binstead\b|\breplaced\b|\bswapped\b"


def device(f: File) -> Hit:
    """A manual-entry device is not_met unless the very next sentence says it was replaced; a sending device is met."""
    docs = f.of("device_log", "progress_note")
    for doc in docs:
        parts = sentences(doc)
        for i, s in enumerate(parts):
            if re.search(_MANUAL, s, re.IGNORECASE) and not (i + 1 < len(parts) and re.search(_REPLACED, parts[i + 1], re.IGNORECASE)):
                return ("not_met", doc["doc_id"], s[:400])
    return find(docs, _AUTOMATIC, guard=True) or SILENT


_EFFECT = r"missed|unable|stopped|late|conflict|argu|cannot|can't|couldn't|fail|skipp|handed|avoid|gave up|dropped|turned down"
_AREA = (r"work|school|job|class|shift|partner|family|friend|meal|shower|bed|manager|colleague|brother|sister|husband|wife"
         r"|spouse|neighbour|children|mother|father")  # fmt: skip


def impact(f: File) -> Hit:
    return find(f.of("progress_note"), rf"\b(?:{_EFFECT})\w*.*\b(?:{_AREA})") or SILENT


_LOWER = r"self-help|self-guided|workbook|coaching|\bcoach\b"


def tried_span(f: File) -> Hit:
    """The lower level ran from its first dated contact to its last: dates in the notes about it, else the note dates."""
    docs = [d for d in f.of("progress_note", "intake_form") if find([d], _LOWER, guard=True)]

    def dated(pattern: str) -> list[tuple[date, dict[str, Any], str]]:
        return [(day, d, s) for d in docs for s in sentences(d) if re.search(pattern, s, re.IGNORECASE)
                for day in dates_in(s, on_date(d).year)]  # fmt: skip

    starts = dated(r"\b(?:began|begin|started|start)\b") or [(on_date(docs[0]), docs[0], sentences(docs[0])[0])] if docs else []
    ends = dated(r"last day|finished|ended|completed") or ([(on_date(docs[-1]), docs[-1], sentences(docs[-1])[0])] if docs else [])
    if not starts or not ends:
        return SILENT
    first, last = min(starts, key=lambda t: t[0]), max(ends, key=lambda t: t[0])
    if first[0] == last[0]:
        return SILENT
    return ("met" if (last[0] - first[0]).days >= 42 else "not_met", last[1]["doc_id"], last[2][:400])


def lower_level(f: File) -> Hit:
    for doc in f.docs:
        for s in sentences(doc):
            m = re.search(r"\b(\d+|six|eight|ten|twelve) weeks\b", s, re.IGNORECASE)
            if m and re.search(r"group|self-guided|app|coaching|course|workbook", s, re.IGNORECASE):
                weeks = {"six": 6, "eight": 8, "ten": 10, "twelve": 12}.get(m[1].lower()) or int(m[1])
                return ("met" if weeks >= 6 else "not_met", doc["doc_id"], s[:400])
    span = tried_span(f)
    if span != SILENT:
        return span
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


_APPROVED = (r"\bwe (?:have )?approved\b|\b(?:has|have) approved\b|\bapproved your\b|\bis approved\b"
             r"|\b(?:request|authori[sz]ation) (?:was |has been )?approved\b|\bstat(?:us)?:? appr(?:oved)?\b")  # fmt: skip
_NO_REQUEST = (r"(?:n't|\bnot|\bnever|\bnobody|\bno one)\W+(?:\w+\W+){0,2}?"
               r"(?:asked|ask|requested|request|sent|send|submitted|submit)\b[^.]*\b(?:plan|approval|authori[sz]ation|request)\b")  # fmt: skip
_COVERS = r"dates? (?:covered|of service|asked)|good for|\bDOS\b|valid"


def approved_records(f: File) -> list[tuple[dict[str, Any], str]]:
    """Each approval statement from the plan, with the stretch of the document it belongs to (one request per line in a list)."""
    found = []
    for doc in f.of("authorization_letter", "payer_letter"):
        parts = re.split(r"(?=\bREQ \d)", doc["text"]) if len(re.findall(r"\bREQ \d", doc["text"])) > 1 else [doc["text"]]
        found += [(doc, p) for p in parts if re.search(_APPROVED, p, re.IGNORECASE)]
    return sorted(found, key=lambda t: f.claim["procedure_code"] not in t[1])  # the request for the billed code first


def approval(f: File) -> Hit:
    docs = f.of("authorization_letter", "payer_letter")
    for doc, part in approved_records(f):
        return ("met", doc["doc_id"], next(s for s in split_sentences(part) if re.search(_APPROVED, s, re.IGNORECASE))[:400])
    if docs:
        return says_no(docs, r"denied|not approved|refused|unable to approve|\bno approval\b")
    return says_no(f.docs, _NO_REQUEST, r"approved|authori[sz]ed")


def approval_covers(f: File) -> Hit:
    records = approved_records(f)
    for doc, part in sorted(records, key=lambda t: f.claim["procedure_code"] not in t[1]):  # the request for the billed code first
        line = next(s for s in split_sentences(part) if re.search(_APPROVED, s, re.IGNORECASE))
        span = next((d[-2:] for s in split_sentences(part) if re.search(_COVERS, s, re.IGNORECASE)
                     and len(d := dates_in(s, f.service.year)) >= 2), None)  # fmt: skip
        right = f.claim["procedure_code"] in part
        dated = span is None or min(span) <= f.service <= max(span)
        return ("met" if right and dated else "not_met", doc["doc_id"], line[:400])
    return SILENT


def urgent(f: File) -> Hit:
    docs = f.of("progress_note")
    no = says_no(docs, r"\b(?:not urgent|routine|planned|elective|could have waited)\b|\bnothing\b[^.]*\bneeded\b")
    if no != SILENT:
        return no
    for doc in docs:
        for s in sentences(doc):
            if affirmed(s, r"urgent|serious risk|could not wait|emergency"):
                return ("met", doc["doc_id"], s[:400])
            for clause in re.split(_CLAUSE + "|,", s, flags=re.IGNORECASE):  # a harm counts only with a delay in the same piece
                if re.search(r"\b(?:wait\w*|delay\w*|week\w*|days)\b", clause, re.IGNORECASE) and affirmed(clause, r"stroke|dangerous|serious harm"):
                    return ("met", doc["doc_id"], s[:400])
    return SILENT


def notified(f: File) -> Hit:
    for doc in f.of("phone_log", "payer_letter", "submission_report"):
        on = date.fromisoformat(doc["date"])
        if on < f.service:
            continue
        limit, left = f.service, 2
        while left:
            limit += timedelta(days=1)
            left -= limit.weekday() < 5
        told = r"\b(?:notified|told|informed|called|contacted|phoned)\s+(?:the\s+)?plan\b[^.]*\b(?:visit|admission|admitted|stay|service|setup|set-up|monitoring)\b"
        sent = told + ("" if doc["type"] == "payer_letter" else r"|notice (?:form|of)")
        hit = find([doc], sent, guard=True)  # the plan's own notice is not ours
        if hit:
            return ("met" if on <= limit else "not_met", hit[1], hit[2])
    return SILENT


def call_record(f: File) -> Hit:
    """The call about the billed code, if any; a call made after the service is not a record made before it."""
    code = f.claim["procedure_code"]
    calls = [(d, h) for d in f.of("phone_log") if code in d["text"] and (h := find([d], r"(?:reference|ref\.?)\W.*\d", r"\bno (?:reference|call)"))]
    for doc, hit in calls:
        named = re.search(r"representative|\brep\b|agent", doc["text"], re.IGNORECASE)
        return ("met" if named and on_date(doc) <= f.service else "not_met", hit[1], hit[2])
    return SILENT


_NO_AUTH = (r"(?:don't|do not|doesn't|does not|no) need (?:to )?(?:approv|authori[sz])"
            r"|no (?:approval|authori[sz]ation) (?:is |was )?(?:needed|required)|authori[sz]ation (?:is |was )?not (?:needed|required)")


def told_none_needed(f: File) -> Hit:
    """A call before the service about the billed code: what the plan said about needing approval."""
    code = f.claim["procedure_code"]
    for doc in f.of("phone_log"):
        if on_date(doc) > f.service or code not in doc["text"]:
            continue
        for s in sentences(doc):
            if code not in s:
                if re.search(_NO_AUTH, s, re.IGNORECASE):
                    return ("met", doc["doc_id"], s[:400])
                continue
            for clause in (c for c in re.split(r",|;| but ", s) if code in c):
                if re.search(r"n't need|not need|no need|go ahead", clause, re.IGNORECASE):
                    return ("met", doc["doc_id"], s[:400])
                if re.search(r"\b(?:do|does|did|need|needs|needed|must|required)\b|has to|have to", clause, re.IGNORECASE):
                    return ("not_met", doc["doc_id"], s[:400])
    return SILENT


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
    return no if no != SILENT else find(f.docs, r"already (?:using|in|on|under)|since .*previous plan|continu\w+ (?:from|care)|transferred|no breaks|same (?:device|course|care)", guard=True) or SILENT


# ------------------------------------------------------------ timely filing


def earlier_claim(limit: int, rejected_counts: bool) -> Callable[[File], Hit]:
    def go(f: File) -> Hit:
        last = SILENT
        for doc in f.of("submission_report"):
            for item in report_items(doc):
                if f.claim["procedure_code"] not in item or f.service not in dates_in(item, f.service.year):
                    continue
                status = [s for s in split_sentences(item) if re.search(r"\baccepted\b|(?<!\b0 )\brejected\b", s, re.IGNORECASE)]
                status = [s for s in status if dates_in(s, f.service.year)] or status  # a dated line outranks the notes
                refused = any(re.search(r"(?<!\b0 )\brejected\b|not accepted", s, re.IGNORECASE) for s in status)
                took = bool(status) and not refused
                key = r"\breceived\b" if rejected_counts else r"\baccepted\b"
                line = next((s for s in split_sentences(item) if re.search(key, s, re.IGNORECASE) and dates_in(s, f.service.year)), None)
                on = dates_in(line, f.service.year)[0] if line else on_date(doc)
                quote = (line or split_sentences(item)[0])[:400]
                if (took or rejected_counts) and 0 <= (on - f.service).days <= limit:
                    return ("met", doc["doc_id"], quote)
                last = ("not_met", doc["doc_id"], quote)
            if last == SILENT:
                last = ("not_met", doc["doc_id"], sentences(doc)[0][:400])
        return last if last != SILENT else says_no(f.of("billing_note"), _NEVER_BILLED)
    return go


_NEVER_BILLED = (r"\bno claim\b[^.]*\bever\b|first time [^.]*billed|\b(?:never|not) (?:been )?(?:billed|submitted|filed)\b"
                 r"|no (?:earlier|prior|previous) (?:claim|submission)")  # fmt: skip


def report_items(doc: dict[str, Any]) -> list[str]:
    """One report entry per claim (a list of claims numbers its entries)."""
    return [p for p in re.split(r"(?=\b(?:Item|Claim|Line) \d+)", doc["text"]) if p.strip()]


def corrected_in_time(f: File) -> Hit:
    for doc in f.of("submission_report"):
        rejected = [s for s in sentences(doc) if re.search(r"(?<!\b0 )\brejected\b", s, re.IGNORECASE)]
        if rejected:
            dated = next((s for s in rejected if dates_in(s, f.filed.year)), rejected[0])
            late = (f.filed - (dates_in(dated, f.filed.year) or [on_date(doc)])[-1]).days > 30
            return ("not_met" if late else "met", doc["doc_id"], dated[:400])
        if line := find([doc], r"accepted"):
            return ("met", line[1], line[2])
    return SILENT


_RETRO = r"retroactiv\w*|backdat\w*|counts from|put back|restored"


def retroactive(f: File) -> Hit:
    """A notice sent after the service that adds cover from a date on or before it; a negated or refused one does not count."""
    docs = f.of("eligibility_record", "payer_letter")
    for doc in (d for d in docs if on_date(d) > f.service):
        for s in sentences(doc):
            starts = dates_in(s, f.service.year)
            if affirmed(s, _RETRO) and not re.search(r"\b(?:if|could|would|may|might|should|unless)\b", s, re.IGNORECASE) \
                    and (not starts or min(starts) <= f.service):  # fmt: skip
                return ("met", doc["doc_id"], s[:400])
    return says_no(docs, r"no retroactive|no gaps")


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
    own = r"\bour (?:own )?(?:system|computer)s?\b[^.]*\b(?:error|fault|mistake|outage)\b|\bon our (?:side|end)\b"
    return find(f.of("payer_letter"), own, r"\byour (?:office|clinic|practice)\b|\byou (?:sent|submitted)\b", guard=True) or SILENT


_BH = {"C1": diagnosis(r"anxiety|depress"), "C4": discharged,
       "C5": lambda f: find(f.of("discharge_summary"), r"outpatient|\btherapy\b",
                            r"\bno\b|\bnot\b") or SILENT}  # fmt: skip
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
