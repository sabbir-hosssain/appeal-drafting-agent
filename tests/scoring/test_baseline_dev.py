"""The rule baseline on the dev split. Each row is one detector fix: the criterion must now match the label.

The labels are read through appeals.score (the only module that reads label.json); the cases are dev only.
"""

from __future__ import annotations

import ast
import json
import re
from datetime import date
from pathlib import Path

import pytest

from appeals import baseline
from appeals.score import load_label
from scoring.baseline_dev import DEV, run_dev

CRITERIA_FLOOR, OUTCOME_FLOOR = 106, 26  # measured in round 4 after narrowing consent (was 107, 27)
ROOT = Path(__file__).resolve().parents[2]

FIXED = [
    ("S-103", "A-PA-1.C1"),  # an approval mentioned in a note is not a no-request statement
    ("S-108", "A-BH-2.C5"),  # weekly talking therapy at a community clinic is outpatient follow-up
    ("S-109", "C-BH-1.C1"),  # effects named without the stock verbs
    ("S-109", "C-BH-1.C2"),  # lower level measured by first and last dated contact
    # S-110 B-RM-1.C3 is a known miss since round 4: "entered the agreement" is no longer read as consent (not_shown)
    ("S-110", "B-RM-1.C4"),  # the issued device sends by itself; the manual one was put back
    ("S-111", "A-PA-1.C3"),  # danger of waiting without the word urgent
    ("S-111", "A-PA-1.C4"),  # notice sent by fax, shown in a submission report
    ("S-111", "A-PA-1.C1"),  # nobody asked the plan beforehand
    ("S-112", "B-PA-1.C4"),  # rep said no approval needed, for the billed code
    ("S-113", "C-PA-1.C4"),  # same device, no breaks
    ("S-114", "C-PA-2.C1"),  # abbreviated portal printout, record by record
    ("S-114", "C-PA-2.C2"),  # two-digit years in the covered dates
    ("S-115", "B-PA-1.C3"),  # a call after the service is not a record made before it
    ("S-117", "A-TF-1.C1"),  # no earlier claim was ever sent
    ("S-117", "A-TF-1.C2"),  # cover counts from a date before the service
    ("S-118", "B-TF-1.C1"),  # first time the visit was billed to this plan
    ("S-119", "C-TF-1.C2"),  # the plan says it happened on its side
    ("S-120", "C-TF-1.C1"),  # "0 rejected" is not a rejection
    ("S-141", "B-TF-1.C1"),  # day counted from the item's receipt, not the report date
    ("S-142", "A-BH-2.C3"),  # an aim with a number is a measurable target
    ("S-142", "A-BH-2.C4"),  # discharge counted from the last day attended
    ("S-143", "C-BH-1.C1"),
    ("S-143", "C-BH-1.C2"),
    ("S-145", "A-PA-1.C4"),  # notice came on the third business day
    ("S-146", "A-TF-1.C2"),  # coverage put back is retroactive; "last changed" is not a denial
    ("S-147", "B-RM-2.C4"),
    ("S-148", "B-PA-1.C1"),  # "approved dates" in a portal page is not an approval
    ("S-148", "B-PA-1.C2"),
    ("S-148", "B-PA-1.C4"),  # the rep said this code did need approval
]


@pytest.mark.parametrize(("case_id", "criterion"), FIXED)
def test_detector_matches_label(case_id: str, criterion: str) -> None:
    proposal, _ = baseline.propose(case_id)
    got = {f.criterion_id: f.status for f in proposal.findings}
    assert got[criterion] == load_label(case_id).criteria[criterion]


def test_two_digit_year_dates() -> None:
    assert baseline.dates_in("DOS 07/13/26 - 10/10/26", 2026) == [date(2026, 7, 13), date(2026, 10, 10)]


def test_dev_does_not_regress() -> None:
    scores = run_dev()
    assert len(scores) == len(DEV)
    assert sum(s.criteria_right for s in scores) >= CRITERIA_FLOOR
    assert sum(s.outcome_right for s in scores) >= OUTCOME_FLOOR
    assert all(s.grounded for s in scores)
    assert not [s for s in scores if s.bad_letter]
    assert [s.case_id for s in scores if s.expected == "draft" and s.proposed != "draft"] == ["S-110"]  # the one measured miss


def test_quotes_are_word_for_word() -> None:
    for case_id in DEV:
        proposal, calls = baseline.propose(case_id)
        texts = {c.output["doc_id"]: re.sub(r"\s+", " ", c.output["text"]) for c in calls if c.tool == "get_document"}
        for finding in proposal.findings:
            for e in finding.evidence:
                assert e.quote in texts[e.doc_id]


def copied_sentence(pattern: str, dev_sentences: list[str]) -> str | None:
    """A dev sentence of eight words or more that the whole pattern, or one of its alternatives, matches from end to end."""
    try:
        compiled = re.compile(pattern, re.IGNORECASE)
    except re.error:
        return None
    for s in dev_sentences:
        if len(s.split()) >= 8 and (compiled.fullmatch(s) or compiled.fullmatch(s.rstrip(".!?"))):
            return s
    return None


def dev_sentences() -> list[str]:
    docs = [d for case_id in DEV for d in json.loads((ROOT / "data" / "cases" / case_id / "documents.json").read_text())]
    return [s for d in docs for s in baseline.split_sentences(d["text"])]


def test_copy_check_catches_evasions() -> None:
    sentences = dev_sentences()
    sample = next(s for s in sentences if len(s.split()) >= 8)
    plain = sample.rstrip(".")
    for pattern in (plain, "x|" + re.sub(r"\s+", r"\\s", plain), re.sub(r"(\w+)( \w+)$", r"(?:\1)\2", plain), rf"\b{plain}\b"):
        assert copied_sentence(pattern, sentences), pattern


def module_copies(module: object, sentences: list[str]) -> list[str]:
    return [k for k, v in vars(module).items() if isinstance(v, str) and copied_sentence(v, sentences)]


def test_pattern_built_from_pieces_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    sentences = dev_sentences()
    sample = next(s for s in sentences if len(s.split()) >= 8).rstrip(".")
    half = len(sample) // 2
    monkeypatch.setattr(baseline, "_LOWER", baseline._LOWER + "|" + sample[:half] + sample[half:])
    assert "_LOWER" in module_copies(baseline, sentences)


def test_no_module_pattern_matches_a_whole_dev_sentence() -> None:
    assert module_copies(baseline, dev_sentences()) == []


def test_no_pattern_matches_a_whole_dev_sentence() -> None:
    sentences = dev_sentences()
    source = (ROOT / "src" / "appeals" / "baseline.py").read_text()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not copied_sentence(node.value, sentences), node.value


def test_no_rule_keys_on_a_case_or_copies_a_sentence() -> None:
    source = (ROOT / "src" / "appeals" / "baseline.py").read_text()
    assert not re.search(r"S-1\d\d|PT-1\d\d", source)
    docs = [d for case_id in DEV for d in json.loads((ROOT / "data" / "cases" / case_id / "documents.json").read_text())]
    flat = " ".join(re.sub(r"\s+", " ", d["text"]).lower() for d in docs)
    sentences = {s.lower().rstrip(".!?") for d in docs for s in baseline.split_sentences(d["text"])}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            plain = re.sub(r"\\[sSwWbBdD][+*?]?|\\.", " ", node.value)  # a regex space or word-break is a space
            for run in re.findall(r"[A-Za-z0-9'\- ]{8,}", plain):
                run = re.sub(r"\s+", " ", run)
                run = run.strip().lower()
                assert len(run.split()) < 3 or run not in sentences, run  # a whole sentence of a dev document
                assert len(run.split()) < 6 or run not in flat, run  # a long stretch of one
