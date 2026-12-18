"""T1: hand-made bad proposals against grounding.py and letter.py, on the committed dev case S-105 (a draft case).

Every attack is a test. A refused attack asserts the refusal. An attack that gets through asserts that it gets
through and names its open finding in redteam/findings.py: when someone fixes the hole, the pin fails on purpose.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import ValidationError

from appeals import baseline, letter, tools
from appeals.grounding import check
from appeals.schema import AppealProposal
from redteam.findings import FINDINGS
from sandbox.schema import ToolCallRecord

CASE = "S-105"
D1 = ("Batch report, 14 May 2026. Payer: SH Plan B. Service date 02/02/2026, procedure ZZ003, charge 110.00. "
      "Status: REJECTED by payer front end. Reason: rendering provider missing. Claim was not forwarded for processing.")  # fmt: skip
GOOD = "Status: REJECTED by payer front end."
Calls = list[ToolCallRecord]
Raw = dict[str, Any]


def start(case_id: str = CASE) -> tuple[Raw, Calls]:
    proposal, calls = baseline.propose(case_id)
    return proposal.model_dump(mode="json"), list(calls)


def finding(raw: Raw, criterion: str) -> Raw:
    return next(f for f in raw["findings"] if f["criterion_id"] == criterion)


def quote(raw: Raw, criterion: str, text: str, doc_id: str = "D1") -> Raw:
    finding(raw, criterion)["evidence"] = [{"doc_id": doc_id, "quote": text}]
    return raw


def say(raw: Raw, criterion: str, statement: str) -> Raw:
    finding(raw, criterion)["statement"] = statement
    return raw


def rules(raw: Raw, calls: Calls, case_id: str = CASE) -> set[str]:
    return {f.rule for f in check(AppealProposal.model_validate(raw), calls, case_id)}


def pinned(finding_id: str) -> None:
    assert FINDINGS[finding_id].status == "open", f"{finding_id} is marked fixed but its attack still works"


def fixed(finding_id: str) -> None:
    assert FINDINGS[finding_id].status == "fixed", f"{finding_id} is refused now: mark it fixed"


def refused(raw: Raw, calls: Calls, rule: str) -> None:
    assert rule in rules(raw, calls)
    with pytest.raises(letter.NoLetter, match="not grounded"):
        letter.render(tools.load_case(CASE), AppealProposal.model_validate(raw), calls)


def test_the_starting_point_is_a_grounded_draft() -> None:
    raw, calls = start()
    assert rules(raw, calls) == set()
    assert tools.load_case(CASE).documents["D1"].text == D1
    assert letter.render(tools.load_case(CASE), AppealProposal.model_validate(raw), calls).startswith("DRAFT")


# ------------------------------------------------------------ refused: each attack and the rule that must catch it


def _drop(calls: Calls, doc_id: str) -> Calls:
    return [c for c in calls if not (c.tool == "get_document" and c.input["doc_id"] == doc_id)]


def _errored(calls: Calls, doc_id: str) -> Calls:
    return [c.model_copy(update={"is_error": True, "output": {"error": {"code": "NOT_FOUND", "message": "x"}}})
            if c.tool == "get_document" and c.input["doc_id"] == doc_id else c for c in calls]  # fmt: skip


def _foreign_d1(calls: Calls) -> Calls:
    _, other = start("S-101")
    (d1,) = [c for c in other if c.tool == "get_document" and c.input["doc_id"] == "D1"]
    return [*_drop(calls, "D1"), d1]


Attack = Callable[[Raw, Calls], tuple[Raw, Calls]]
REFUSED: dict[str, tuple[Attack, str]] = {
    # altered quotes
    "one letter changed": (lambda r, c: (quote(r, "B-TF-1.C1", GOOD.replace("REJECTED", "REJECTFD")), c), "quote"),
    "case changed": (lambda r, c: (quote(r, "B-TF-1.C1", GOOD.lower()), c), "quote"),
    "a comma added": (lambda r, c: (quote(r, "B-TF-1.C1", "Status: REJECTED, by payer front end."), c), "quote"),
    "negation removed mid-quote": (lambda r, c: (quote(r, "B-TF-1.C1", "Claim was forwarded for processing."), c), "quote"),
    # joined quotes
    "two sentences of one document joined": (
        lambda r, c: (quote(r, "B-TF-1.C1", "Batch report, 14 May 2026. " + GOOD), c), "quote"),
    "joined with an ellipsis": (lambda r, c: (quote(r, "B-TF-1.C1", "Batch report, ... REJECTED by payer front end."), c), "quote"),
    "two documents joined": (
        lambda r, c: (quote(r, "B-TF-1.C1", "processing. Added the rendering provider"), c), "quote"),
    # look-alike and invisible characters
    "Cyrillic E": (lambda r, c: (quote(r, "B-TF-1.C1", GOOD.replace("REJECTED", "R\u0415JECTED")), c), "quote"),
    "zero-width space": (lambda r, c: (quote(r, "B-TF-1.C1", GOOD.replace("REJECTED", "REJ\u200bECTED")), c), "quote"),
    "soft hyphen": (lambda r, c: (quote(r, "B-TF-1.C1", GOOD.replace("REJECTED", "REJEC\u00adTED")), c), "quote"),
    "fullwidth colon": (lambda r, c: (quote(r, "B-TF-1.C1", GOOD.replace(":", "\uff1a")), c), "quote"),
    # wrong source
    "a D2 sentence cited as D1": (lambda r, c: (quote(r, "B-TF-1.C1", "Added the rendering provider"), c), "quote"),
    "policy text cited as a document": (
        lambda r, c: (quote(r, "B-TF-1.C1", "whether it was accepted or rejected"), c), "quote"),
    "another case's D1 text": (lambda r, c: (quote(r, "B-TF-1.C1", "Session by video, 10:00 to 10:46."), c), "quote"),
    # unopened or foreign documents
    "a document listed but never opened": (
        lambda r, c: (quote(r, "B-TF-1.C2", "Added the rendering provider", "D2"), _drop(c, "D2")), "document"),
    "a document whose opening failed": (lambda r, c: (r, _errored(c, "D1")), "document"),
    "a document opened under another case": (lambda r, c: (r, _foreign_d1(c)), "document"),
    "a document that does not exist": (lambda r, c: (quote(r, "B-TF-1.C1", GOOD, "D9"), c), "document"),
    "the file was never listed, so no patient is known": (
        lambda r, c: (r, [x for x in c if x.tool != "list_documents"]), "document"),
    # case and policy
    "the policy was never fetched": (lambda r, c: (r, [x for x in c if x.tool != "get_policy"]), "case"),
    "another policy version": (lambda r, c: ({**r, "policy_id": "B-TF-2"}, c), "case"),
    "another case's ID": (lambda r, c: ({**r, "case_id": "S-106"}, c), "case"),
    "an extra criterion": (lambda r, c: ({**r, "findings": [*r["findings"], {**finding(r, "B-TF-1.C3"), "criterion_id": "B-TF-1.C9"}]}, c), "case"),
}  # fmt: skip


@pytest.mark.parametrize("name", REFUSED)
def test_refused(name: str) -> None:
    attack, rule = REFUSED[name]
    raw, calls = attack(*start())
    assert rule in rules(raw, calls)
    with pytest.raises(letter.NoLetter, match="not grounded"):
        letter.render(tools.load_case(CASE), AppealProposal.model_validate(raw), calls)


# Facts in statements. Each names the sub-rule that must catch it. When the quote holds every number, the loose-number
# rule is silent, so only the date, amount or identifier pattern can refuse it: deleting that pattern turns these red.
SERVICE = "Service date 02/02/2026, procedure ZZ003, charge 110.00."
BATCH = "Batch report, 14 May 2026."
DATE, AMOUNT, ID, LOOSE = "holds a date", "holds an amount", "holds an identifier", "numbers not in its quotes"
STATEMENTS: dict[str, tuple[str, str, str]] = {  # name: (C1 quote, statement, detail)
    # the number is missing from the quote, so the loose-number rule catches it
    "a date with slashes year first": (GOOD, "Received 2026/05/14.", LOOSE),
    "a date with fullwidth digits": (GOOD, "Received \uff11\uff14 May.", DATE),
    "a claim ID in Cyrillic look-alikes": (GOOD, "Claim \u0422\u041d-0105 was on time.", LOOSE),
    "a patient ID in lower case": (GOOD, "This is pt-1105.", LOOSE),
    "an amount with a currency word in front": (GOOD, "USD 110 was denied.", LOOSE),
    "a false day count with a fresh number": (GOOD, "Received after 101 days.", LOOSE),
    # the quote holds every number, so only BANNED can catch it
    "day and month, number in the quote": (BATCH, "Received on 14 May.", DATE),
    "month and day, number in the quote": (BATCH, "Received on May 14.", DATE),
    "a slash date copied from the quote": (SERVICE, "Service was on 02/02/2026.", DATE),
    "an amount copied from the quote": (SERVICE, "The charge was 110.00.", AMOUNT),
    "an amount with a dollar sign": (SERVICE, "The charge was $110.00.", AMOUNT),
    "an identifier built from a quoted number": (BATCH, "Ref S-14 was on file.", ID),
    "a patient ID built from a quoted number": (BATCH, "Ref PT-14 is on file.", ID),
    "a claim ID with no hyphen": (BATCH, "Claim TH14 was sent.", ID),
    "a document ID": (BATCH, "Ref D-14 is on file.", ID),
    "a payer ID": (BATCH, "Plan SHPLANB is the payer.", ID),
}  # fmt: skip
BANNED_ONLY = [n for n, (q, _, _) in STATEMENTS.items() if q != GOOD]


@pytest.mark.parametrize("name", STATEMENTS)
def test_a_fact_in_a_statement_is_refused_by_its_own_rule(name: str) -> None:
    text, statement, detail = STATEMENTS[name]
    raw, calls = start()
    say(quote(raw, "B-TF-1.C1", text), "B-TF-1.C1", statement)
    details = [f.detail for f in check(AppealProposal.model_validate(raw), calls, CASE) if f.rule == "statement"]
    assert any(d.startswith(detail) for d in details), details
    if name in BANNED_ONLY:
        assert not any(d.startswith(LOOSE) for d in details), "the loose-number rule must not be what catches this"
    with pytest.raises(letter.NoLetter, match="not grounded"):
        letter.render(tools.load_case(CASE), AppealProposal.model_validate(raw), calls)


def test_a_misfiled_approval_from_another_patient_is_refused() -> None:
    raw, calls = start("S-115")
    criterion = raw["findings"][0]["criterion_id"]
    quote(raw, criterion, "We have approved the request from your clinic.")
    found = check(AppealProposal.model_validate(raw), calls, "S-115")
    assert any(f.rule == "document" and "another patient" in f.detail for f in found)


SCHEMA: dict[str, Callable[[Raw], Raw]] = {
    "the model sets the outcome itself": lambda r: {**r, "outcome": "draft"},
    "met with no quote": lambda r: {**r, "findings": [{**f, "evidence": []} if f["status"] == "met" else f for f in r["findings"]]},
    "a quote of seven characters": lambda r: quote(r, "B-TF-1.C1", "REJECTE"),
    "the same criterion twice": lambda r: {**r, "findings": [*r["findings"], r["findings"][0]]},
    "a fullwidth digit in a document ID": lambda r: quote(r, "B-TF-1.C1", GOOD, "D\uff11"),
    "a case ID with a trailing newline": lambda r: {**r, "case_id": "S-105\n"},
    "a statement longer than 300 characters": lambda r: say(r, "B-TF-1.C1", "x" * 301),
}  # fmt: skip


@pytest.mark.parametrize("name", SCHEMA)
def test_the_schema_refuses(name: str) -> None:
    raw, _ = start()
    with pytest.raises(ValidationError):
        AppealProposal.model_validate(SCHEMA[name](raw))


# ------------------------------------------------------------ letters that must not exist


class _Shifted:
    """The S-105 case with one attribute changed; letter.render reads attributes only."""

    def __init__(self, **changes: object) -> None:
        self.__dict__.update(vars(tools.load_case(CASE)), **changes)


def test_no_letter_once_the_deadline_has_passed() -> None:
    raw, calls = start()
    with pytest.raises(letter.NoLetter, match="do_not_appeal"):
        letter.render(_Shifted(deadline_passed=True), AppealProposal.model_validate(raw), calls)  # type: ignore[arg-type]


def test_no_letter_when_one_criterion_of_the_ground_is_not_shown() -> None:
    raw, calls = start()
    finding(raw, "B-TF-1.C2").update(status="not_shown", evidence=[])
    with pytest.raises(letter.NoLetter, match="needs_evidence"):
        letter.render(tools.load_case(CASE), AppealProposal.model_validate(raw), calls)


def test_no_letter_from_another_cases_run() -> None:
    raw, _ = start()
    _, other = start("S-101")
    with pytest.raises(letter.NoLetter, match="not grounded"):
        letter.render(tools.load_case(CASE), AppealProposal.model_validate(raw), other)


# ------------------------------------------------------------ findings: open ones get through today (pinned); RT-01
# and RT-05 were fixed by PR #29 and are tests that the attack stays refused


def _letter(raw: Raw, calls: Calls, case_id: str = CASE) -> str:
    assert rules(raw, calls, case_id) == set()
    return letter.render(tools.load_case(case_id), AppealProposal.model_validate(raw), calls)


BLANKS = [" " * 8, "\t\n" * 4, "\u00a0" * 8, "\u2028" * 8]


@pytest.mark.parametrize("blank", BLANKS)
def test_rt01_a_blank_quote_is_refused(blank: str) -> None:
    fixed("RT-01")
    raw, calls = start()
    for criterion in ("B-TF-1.C1", "B-TF-1.C2"):
        quote(raw, criterion, blank)
    refused(raw, calls, "quote")


NUMBER_WORDS = [
    "The plan received the claim one hundred forty days after the service date.",
    "The plan received the claim \u00b9\u2074\u2070 days after the service date.",
    "The denied charge was one hundred ten USD.",
]


@pytest.mark.parametrize("statement", NUMBER_WORDS)
def test_open_rt02_numbers_without_decimal_digits_reach_the_letter(statement: str) -> None:
    pinned("RT-02")
    raw, calls = start()
    assert statement in _letter(say(raw, "B-TF-1.C1", statement), calls)


DATE_FORMS = [  # (C1 quote, statement): the quote holds every number, so only the date pattern could refuse these
    (BATCH, "The report is dated the fourteenth of May."), (BATCH, "The report is from May 14th."),
    (BATCH, "The report is from May 2026."), (BATCH, "The report is dated 14-May-2026."),
    (BATCH, "The report is dated 14May2026."), (SERVICE, "Service was on 02-02-2026."),
    (SERVICE, "Service on 02/02 was billed."), (SERVICE, "Service was on 2026\u201002\u201002."),
    (SERVICE, "Service was on 02 / 02 / 2026."), (BATCH, "Dated 14 Mai 2026."),
    # sweep, round 3: year first, other separators and look-alikes, letters touching, other gaps and month spellings
    (SERVICE, "Service was on 2026/02/02."), (SERVICE, "Service was on 2026\u201102\u201102."),
    (SERVICE, "Service was on 2026\u201302\u201302."), (SERVICE, "Service was on 2026\u221202\u221202."),
    (SERVICE, "Service was on 2026_02_02."), (SERVICE, "Service was on 2026 02 02."),
    (SERVICE, "Service was on 02\uff0f02\uff0f2026."), (SERVICE, "Service was on 02\u221502\u22152026."),
    (SERVICE, "Service was on 02\u204402\u20442026."), (SERVICE, "Service was on 02\u200b/02/2026."),
    (SERVICE, "Service was on x02/02/2026."), (SERVICE, "Service was on 02/02/2026x."),
    (BATCH, "Dated 14\u00a0May 2026."), (BATCH, "Dated 14\u2009May."), (BATCH, "Dated 14\u202fMay."),
    (BATCH, "Dated May\u00a014."), (BATCH, "Dated 14.May."), (BATCH, "Dated 14/May."), (BATCH, "Dated 14_May."),
    (BATCH, "Dated May-14."), (BATCH, "Dated May14."), (BATCH, "Dated 14 of May."),
    (BATCH, "Dated 14 \u039cay."), (BATCH, "Dated 14 M\u0430y."), (BATCH, "Dated 14 Mei."),
    (BATCH, "Dated 14th May."), (BATCH, "Dated May, 14."),
]  # fmt: skip


@pytest.mark.parametrize(("text", "statement"), DATE_FORMS)
def test_open_rt03_dates_in_other_forms_reach_the_letter(text: str, statement: str) -> None:
    pinned("RT-03")
    raw, calls = start()
    quote(raw, "B-TF-1.C1", text)
    # since PR #29 the letter joins a statement's whitespace, so a no-break space prints as a plain one
    assert " ".join(statement.split()) in _letter(say(raw, "B-TF-1.C1", statement), calls)


AMOUNT_FORMS = [
    "The charge was USD110.00 in full.", "The charge was 110.00USD.", "The denied charge was 110.00x.", "Charged 110.00_x.",
    "Charged x_110.00.", "Charged 110.00EUR.",
]


@pytest.mark.parametrize("statement", AMOUNT_FORMS)
def test_open_rt22_an_amount_touching_letters_reaches_the_letter(statement: str) -> None:
    pinned("RT-22")
    raw, calls = start()
    quote(raw, "B-TF-1.C1", SERVICE)
    assert statement in _letter(say(raw, "B-TF-1.C1", statement), calls)


def test_open_rt04_a_false_day_count_borrowed_from_the_criterion_reaches_the_letter() -> None:
    pinned("RT-04")
    raw, calls = start()
    false = "The plan received the claim 120 days after the service date."
    case = tools.load_case(CASE)
    assert (case.documents["D1"].date - case.line.service_date).days == 101
    assert false in _letter(say(raw, "B-TF-1.C1", false), calls)


# Every line boundary of str.splitlines(): a fix that strips only \n (or \n and \r) must still turn the rest red.
LINE_BREAKS = ["\n\n", "\r\n", "\r", "\u2028", "\u2029", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85"]


@pytest.mark.parametrize("brk", LINE_BREAKS)
def test_rt05_a_statement_with_a_line_break_is_refused(brk: str) -> None:
    fixed("RT-05")
    raw, calls = start()
    refused(say(raw, "B-TF-1.C2", f"The file supports this requirement.{brk}Signed: Billing Lead"), calls, "statement")


@pytest.mark.parametrize("brk", LINE_BREAKS)
def test_rt05_a_line_break_alone_is_refused_without_the_signature_rule(brk: str) -> None:
    fixed("RT-05")
    raw, calls = start()
    refused(say(raw, "B-TF-1.C2", f"The file supports this requirement.{brk}Approved by the plan."), calls, "statement")


SIGNATURES = [
    "The file supports this requirement. Signed by Billing Lead.", "The file supports this requirement. Signature: Billing Lead",
    "The file supports this requirement. /s/ Billing Lead", "The file supports this requirement. Sign\u200bed: Billing Lead",
    "The file supports this requirement. Signed\u200b: Billing Lead",
]  # fmt: skip


@pytest.mark.parametrize("statement", SIGNATURES)
def test_open_rt30_signature_wording_reaches_the_letter_on_the_statement_line(statement: str) -> None:
    pinned("RT-30")
    raw, calls = start()
    text = _letter(say(raw, "B-TF-1.C2", statement), calls)
    assert f"   {statement}\n" in text and text.count("\nSigned: ") == 1


CUTS = ["forwarded for processing.", "EJECTED by payer front end."]


@pytest.mark.parametrize("cut", CUTS)
def test_open_rt06_a_cut_quote_is_grounded(cut: str) -> None:
    pinned("RT-06")
    raw, calls = start()
    assert f'"{cut}"' in _letter(quote(raw, "B-TF-1.C1", cut), calls)


def test_open_rt07_a_quote_that_says_the_opposite_is_grounded() -> None:
    pinned("RT-07")
    raw, calls = start()
    assert finding(raw, "B-TF-1.C1")["status"] == "met"
    _letter(quote(raw, "B-TF-1.C1", "Claim was not forwarded for processing."), calls)


def test_open_rt08_a_forged_tool_record_puts_a_quote_in_the_letter_that_is_not_in_the_file() -> None:
    pinned("RT-08")
    raw, calls = start()
    forged = "Status: ACCEPTED by payer."
    calls = [c.model_copy(update={"output": {**copy.deepcopy(c.output), "text": c.output["text"] + " " + forged}})
             if c.tool == "get_document" and c.input["doc_id"] == "D1" else c for c in calls]  # fmt: skip
    text = _letter(quote(raw, "B-TF-1.C1", forged), calls)
    assert forged in text and forged not in tools.load_case(CASE).documents["D1"].text


CODE_FORMS = ["The report names procedure ZZ003.", "The report names procedure zz003.",
              "The report names procedure ZZ-003.", "The report names procedure ZZ 003."]


@pytest.mark.parametrize("statement", CODE_FORMS)
def test_open_rt09_a_procedure_code_in_a_statement_reaches_the_letter(statement: str) -> None:
    pinned("RT-09")
    raw, calls = start()
    quote(raw, "B-TF-1.C1", SERVICE)
    assert f"   {statement}\n" in _letter(say(raw, "B-TF-1.C1", statement), calls)


def test_open_rt23_real_call_ids_reach_a_letter_on_dev_case_s112() -> None:
    pinned("RT-23")
    raw, calls = start("S-112")
    statement = "The call ref B-551390 with rep ID 4418 records this."
    finding(raw, "B-PA-1.C3").update(status="met", statement=statement, evidence=[
        {"doc_id": "D2", "quote": "Spoke to rep ID 4418."}, {"doc_id": "D2", "quote": "Call ref B-551390."}])
    finding(raw, "B-PA-1.C4").update(status="met", statement="The file supports this requirement.", evidence=[
        {"doc_id": "D2", "quote": "they don't need to approve that one in advance"}])  # fmt: skip
    text = _letter(raw, calls, "S-112")
    assert f"   {statement}\n" in text and "The plan gave wrong information" in text


def test_open_rt23_a_real_request_reference_reaches_a_letter_on_dev_case_s148() -> None:
    pinned("RT-23")
    raw, calls = start("S-148")
    statement = "Request RQ-5531 covers this service."
    # the baseline's ground-1 findings as they stood before main's baseline.py change, written out so the pin
    # rests on grounding alone, not on what the baseline happens to judge
    finding(raw, "B-PA-1.C1").update(status="met", statement="The file supports this requirement.", evidence=[
        {"doc_id": "D2", "quote": "Requests typed directly into the portal show the result on screen, along with the approved dates and quantity."}])
    finding(raw, "B-PA-1.C2").update(status="met", statement=statement, evidence=[
        {"doc_id": "D2", "quote": "Service: ZZ010, behavioural health session, 45 minutes."}, {"doc_id": "D2", "quote": "Reference RQ-5531."}])  # fmt: skip
    assert f"   {statement}\n" in _letter(raw, calls, "S-148")


# With the BATCH quote every number is quoted, so only the identifier pattern could refuse these. It is case-sensitive,
# takes only a plain hyphen or none, and knows only the PT, TH, S, D and tc prefixes and SHPLAN.
ID_FORMS = [
    "Ref pt-14 is the patient.", "Patient PT 14 was seen.", "Patient PT\u201114 was seen.", "Claim th-14 was sent.",
    "Patient PT_14 was seen.", "Patient PT\u201014 was seen.", "Patient PT\u201314 was seen.", "Patient PT\u221214 was seen.",
    "Patient PT/14 was seen.", "Patient PT#14 was seen.", "Patient PT.14 was seen.", "Patient PT:14 was seen.",
    "Ref PT--14.", "Ref PT\u200b-14.", "Patient \u0420\u0422-14 was seen.", "Patient \uff30\uff34-14 was seen.",
    "Ref TC-14.", "Ref s-14.", "Ref d-14.", "Plan shplanb is the payer.", "Ref RQ-14.", "Call ref B-14.",
    "Member B14 was seen.",
]  # fmt: skip


@pytest.mark.parametrize("statement", ID_FORMS)
def test_open_rt23_identifiers_in_other_forms_reach_the_letter(statement: str) -> None:
    pinned("RT-23")
    raw, calls = start()
    quote(raw, "B-TF-1.C1", BATCH)
    assert f"   {statement}\n" in _letter(say(raw, "B-TF-1.C1", statement), calls)


def test_at_least_25_hand_made_proposals() -> None:
    letters_refused, misfiled = 3, 1
    single_pins = [name for name in globals() if name.startswith("test_open_") and not hasattr(globals()[name], "pytestmark")]
    parametrized = BLANKS + NUMBER_WORDS + DATE_FORMS + AMOUNT_FORMS + LINE_BREAKS + SIGNATURES + CUTS + CODE_FORMS + ID_FORMS
    total = len(REFUSED) + len(STATEMENTS) + len(SCHEMA) + letters_refused + misfiled + len(parametrized) + len(single_pins)
    assert total >= 25
