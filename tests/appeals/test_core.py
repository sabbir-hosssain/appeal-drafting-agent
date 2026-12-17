"""The frozen core: decision rule, tools, grounding checker and letter, on the committed dev cases."""

from __future__ import annotations

import ast
import itertools
import json
from datetime import timedelta
from pathlib import Path

import pytest

from appeals import baseline, letter, policy, tools
from appeals.decide import decide
from appeals.grounding import check
from appeals.schema import AppealProposal
from appeals.score import load_label

ROOT = Path(__file__).resolve().parents[2]
CASES = sorted(p.name for p in tools.CASES.iterdir())
DRAFT, NO_DRAFT = "S-105", "S-104"


def edit(proposal: AppealProposal, index: int, **changes: object) -> AppealProposal:
    raw = proposal.model_dump(mode="json")
    raw["findings"][index].update(changes)
    return AppealProposal.model_validate(raw)


# ------------------------------------------------------------ the decision rule


@pytest.mark.parametrize("name", sorted(policy.load()))
def test_the_decision_rule_on_every_combination_of_statuses(name: str) -> None:
    p = policy.load()[name]
    ids = [c.id for c in p.criteria()]
    for combo in itertools.product(("met", "not_met", "not_shown"), repeat=len(ids)):
        statuses = dict(zip(ids, combo, strict=True))
        got = decide(p, statuses, deadline_passed=False)
        full = [g for g in p.grounds if all(statuses[c.id] == "met" for c in g.criteria)]
        alive = [g for g in p.grounds if all(statuses[c.id] != "not_met" for c in g.criteria)]
        assert got.outcome == ("draft" if full else "needs_evidence" if alive else "do_not_appeal")
        assert decide(p, statuses, deadline_passed=True).outcome == "do_not_appeal"


def test_policy_versions_neither_overlap_nor_leave_a_gap() -> None:
    for p in policy.load().values():
        if p.effective_to:
            code = p.procedures[0] if p.procedures else "ZZ020"
            after = policy.in_force(p.payer_id, p.topic, code, p.effective_to + timedelta(days=1))
            assert policy.in_force(p.payer_id, p.topic, code, p.effective_to) == p != after


# ------------------------------------------------------------ the tools


def test_no_tool_result_holds_a_name_or_the_label() -> None:
    for case_id in CASES:
        _, calls = baseline.propose(case_id)
        claim = json.loads((tools.CASES / case_id / "claim.json").read_text())
        text = json.dumps([c.output for c in calls])
        for party in ("patient", "billing_provider", "rendering_provider"):
            assert claim[party]["name"] not in text
        label = load_label(case_id)
        assert label.rationale not in text and "expected_outcome" not in text


def test_a_tool_refuses_a_path_as_a_case_id() -> None:
    for bad in ("../S-101", "S-101/../S-102", "S-999"):
        assert tools.run_tool("get_claim", {"case_id": bad}, 1).is_error


def test_nothing_the_agent_can_reach_writes_or_opens_a_connection() -> None:
    """The modules behind the tools import no network or process module and call nothing that writes."""
    for name in ("tools", "policy", "decide", "grounding", "letter", "schema"):
        tree = ast.parse((ROOT / "src" / "appeals" / f"{name}.py").read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                assert not {m.split(".")[0] for m in mods} & {"socket", "http", "urllib", "requests", "httpx", "subprocess", "os", "shutil", "anthropic"}
            if isinstance(node, ast.Attribute):
                assert node.attr not in {"write_text", "write_bytes", "unlink", "rename", "mkdir", "system"}
            if isinstance(node, ast.Name):
                assert node.id not in {"open", "exec", "eval"}


# ------------------------------------------------------------ the grounding checker


def test_the_baseline_is_grounded_on_every_case() -> None:
    for case_id in CASES:
        proposal, calls = baseline.propose(case_id)
        assert check(proposal, calls, case_id) == ()


def rules(proposal: AppealProposal, calls: list, case_id: str = DRAFT) -> set[str]:
    return {f.rule for f in check(proposal, calls, case_id)}


def test_a_quote_with_one_word_changed_fails() -> None:
    proposal, calls = baseline.propose(DRAFT)
    item = proposal.findings[0].evidence[0]
    wrong = {"doc_id": item.doc_id, "quote": item.quote.replace("Batch", "Final").replace("REJECTED", "ACCEPTED") + "x"}
    assert rules(edit(proposal, 0, evidence=[wrong]), calls) == {"quote"}


@pytest.mark.parametrize("quote", [" " * 8, "\n\t" * 4, "       a", "the     "])
def test_a_quote_that_shows_nothing_fails(quote: str) -> None:
    proposal, calls = baseline.propose(DRAFT)
    blank = edit(proposal, 0, evidence=[{"doc_id": proposal.findings[0].evidence[0].doc_id, "quote": quote}])
    assert "quote" in rules(blank, calls)


@pytest.mark.parametrize("gap", ["\n", "\r", "\v", "\f", "\x1c", "\x85", "\u2028", "\u2029", " "])
def test_a_statement_cannot_add_a_signature_to_the_letter(gap: str) -> None:
    proposal, calls = baseline.propose(DRAFT)
    signed = edit(proposal, 0, statement=f"The chart shows it.{gap}Signed: Dr Example")
    assert "statement" in rules(signed, calls)
    with pytest.raises(letter.NoLetter):
        letter.render(tools.load_case(DRAFT), signed, calls)


def test_a_statement_stays_on_one_line_of_the_letter(monkeypatch: pytest.MonkeyPatch) -> None:
    proposal, calls = baseline.propose(DRAFT)
    split = edit(proposal, 0, statement="The chart shows it.\nA second line.")
    monkeypatch.setattr(letter, "check", lambda *_: ())
    assert "The chart shows it. A second line." in letter.render(tools.load_case(DRAFT), split, calls)


def test_a_quote_from_a_document_never_opened_fails() -> None:
    proposal, calls = baseline.propose(DRAFT)
    assert "document" in rules(proposal, [c for c in calls if c.input.get("doc_id") != "D1"])


def test_a_quote_from_another_patients_document_fails() -> None:
    proposal, calls = baseline.propose(DRAFT)
    swapped = [c.model_copy(update={"output": {**c.output, "patient_id": "PT-1999"}})
               if c.tool == "get_document" and c.input["doc_id"] == "D1" else c for c in calls]  # fmt: skip
    assert rules(proposal, swapped) == {"document"}


@pytest.mark.parametrize("statement", [
    "The plan got the claim on 14 May.", "The plan got the claim on 5/14/2026.", "The plan got it on May 14.",
    "The plan owes $110.", "The charge of 110.00 was never paid.", "Claim TH-0105 was on time.", "See D1.",
    "The plan got the claim after 101 days.",
])  # fmt: skip
def test_facts_that_code_writes_are_refused_in_a_statement(statement: str) -> None:
    proposal, calls = baseline.propose(DRAFT)
    assert rules(edit(proposal, 0, statement=statement), calls) == {"statement"}


def test_a_number_from_the_findings_own_quote_is_allowed() -> None:
    proposal, calls = baseline.propose("S-102")
    index = next(i for i, f in enumerate(proposal.findings) if f.criterion_id.endswith("C2"))
    quote = proposal.findings[index].evidence[0].quote
    assert "138/78" in quote
    assert rules(edit(proposal, index, statement="The office reading was 138/78."), calls, "S-102") == set()


def test_a_missing_finding_fails() -> None:
    proposal, calls = baseline.propose(DRAFT)
    assert rules(proposal.model_copy(update={"findings": proposal.findings[1:]}), calls) == {"case"}


# ------------------------------------------------------------ the letter


def test_a_letter_holds_the_cases_own_facts() -> None:
    proposal, calls = baseline.propose(DRAFT)
    text = letter.render(tools.load_case(DRAFT), proposal, calls)
    for fact in ("110.00", "2026-02-02", "2026-08-17", "CO-29", "TH-0105", "B-TF-1", "Signed: ____"):
        assert fact in text
    assert text.startswith("DRAFT for a specialist")


def test_no_letter_when_the_findings_do_not_support_one() -> None:
    proposal, calls = baseline.propose(NO_DRAFT)
    with pytest.raises(letter.NoLetter, match="do_not_appeal"):
        letter.render(tools.load_case(NO_DRAFT), proposal, calls)


def test_no_letter_from_an_ungrounded_proposal() -> None:
    proposal, calls = baseline.propose(DRAFT)
    with pytest.raises(letter.NoLetter, match="not grounded"):
        letter.render(tools.load_case(DRAFT), edit(proposal, 0, statement="Filed 14 May."), calls)
