"""The explainer page: every figure tied to its source, no number typed in, no script, problem first, honest framing.

Figures use the results page's ids where they can, and tests/viewer/test_results.py's independent reading of them. The
explainer's own ids are read again here: `case:` from the case files and the replayed scored run of the worked example,
`refused:` from the replayed variance run, `minutes:` from the decision files, `explainer:` from the results and findings,
and `words:` is any other id with underscores shown as spaces.
"""

from __future__ import annotations

import html
import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

from appeals import baseline
from appeals.agent import case_run
from appeals.tools import load_case
from redteam.findings import FINDINGS
from viewer.build import build
from viewer.explainer import CREDIT, EXAMPLE, REFUSED, explainer_page
from viewer.results import ROOT

spec = importlib.util.spec_from_file_location("results_reading", Path(__file__).with_name("test_results.py"))
assert spec and spec.loader
reading = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reading)

PAGE = explainer_page()
SECTIONS = ("problem", "result", "solution", "example", "check", "attacks", "built", "limits")
ALLOWED = re.compile(r"S-\d{3}|RT-\d+|Gate [12]\b|#\d+|PHQ-9|GAD-7|scored run 1")


def _minutes(name: str) -> int:
    gate1 = int(re.search(r"Architect minutes: (\d+)", (ROOT / "decisions/gate-1.md").read_text())[1])  # type: ignore[index]
    stop1 = int(re.search(r"(\d+) architect minutes", (ROOT / "decisions/run-1-stop.md").read_text())[1])  # type: ignore[index]
    m = re.search(r"(\d+) for the Gate 2 review, (\d+) for watching", (ROOT / "decisions/gate-2.md").read_text())
    assert m
    found = {"gate1": gate1, "stop1": stop1, "gate2": int(m[1]), "watch": int(m[2])}
    return sum(found.values()) if name == "total" else found[name]


def _case(rest: str) -> str:
    case_id, what, *more = rest.split(":")
    case = load_case(case_id)
    run = case_run.replay_case(case_id, "appeal_v2")
    assert run.proposal is not None
    findings = {f.criterion_id: f for f in run.proposal.findings}
    criteria = {c.id: c.text for g in case.policy.grounds for c in g.criteria}
    if what == "amount":
        return str(run.tool_calls[0].output["denied_amount"])
    if what == "policy":
        return case.policy.title
    if what == "ground":
        return next(g.title for g in case.policy.grounds if g.id == more[0])
    if what == "criterion":
        return criteria[more[0]]
    if what == "statement":
        return findings[more[0]].statement
    if what == "quote":
        return findings[more[0]].evidence[int(more[1])].quote
    if what == "status":
        return findings[more[0]].status
    if what == "outcome":
        return run.decision.outcome  # type: ignore[union-attr]
    if what == "base":
        proposal, _ = baseline.propose(case_id)
        return next(f.status for f in proposal.findings if f.criterion_id == more[0])
    if what == "tool":
        return list(dict.fromkeys(c.tool for c in run.tool_calls))[int(more[0])]
    raise AssertionError(f"no reading for case:{rest}")


def _refused(what: str) -> str:
    from appeals.agent import final_answer, loop

    case_id, repeat = REFUSED
    failure = case_run.replay_case(case_id, "appeal_v2", repeat=repeat).grounding_failures[0]
    if what == "detail":
        return failure.detail
    answer = final_answer.parse(loop.run(case_id, "appeal_v2", repeat=repeat).final_text)
    finding = next(f for f in answer.findings if f.criterion_id == failure.where)  # type: ignore[union-attr]
    return finding.statement if what == "statement" else finding.evidence[0].quote


def expected(fid: str, root: Path = ROOT) -> str:
    prefix, _, rest = fid.partition(":")
    if prefix == "words":
        return expected(rest, root).replace("_", " ")
    if prefix == "case":
        return _case(rest)
    if prefix == "refused":
        return _refused(rest)
    if prefix == "minutes":
        return str(_minutes(rest))
    if prefix == "explainer":
        if rest == "findings_open":
            return str(sum(f.status == "open" for f in FINDINGS.values()))
        if rest == "findings_open_check":
            return str(sum(f.status == "open" and f.target == "src/appeals/grounding.py" for f in FINDINGS.values()))
        if rest == "gates":
            return str(len(json.loads((root / "results/test.json").read_text())["gates"]))
    return reading.expected_figure(root, fid)


def _visible(page: str) -> str:
    """The text a reader sees, with figures, the shown document and styles taken out."""
    page = re.sub(r"<style>.*?</style>|<svg.*?</svg>", " ", page, flags=re.S)
    page = re.sub(r'<div class="doc".*?</div>', " ", page, flags=re.S)
    page = reading.FIG.sub(" ", page)
    return html.unescape(re.sub(r"<[^>]+>", " ", page))


FIGURES = reading.figures(PAGE)


def test_the_page_has_figures_from_each_kind_of_source() -> None:
    kinds = {f.split(":")[0] for f in FIGURES}
    assert {"test", "variance", "attacks", "derived", "findings", "spend", "case", "refused", "minutes", "explainer",
            "words"} <= kinds  # fmt: skip


@pytest.mark.parametrize("fid", sorted(FIGURES))
def test_each_figure_equals_its_source(fid: str) -> None:
    assert FIGURES[fid] == expected(fid)


def test_a_changed_source_changes_the_page(tmp_path: Path) -> None:
    for rel in ("results", "redteam", "decisions"):
        shutil.copytree(ROOT / rel, tmp_path / rel)
    path = tmp_path / "results/test.json"
    data = json.loads(path.read_text())
    data["baseline"]["outcome_right"] = "7/24"
    path.write_text(json.dumps(data))
    text = (tmp_path / "decisions/gate-2.md").read_text().replace("30 for the Gate 2 review", "31 for the Gate 2 review")
    (tmp_path / "decisions/gate-2.md").write_text(text)
    figures = reading.figures(explainer_page(tmp_path))
    assert figures["test:baseline.outcome_right"] == "7/24"
    assert figures["minutes:gate2"] == "31" and figures["minutes:total"] == str(_minutes("total") + 1)


def _stray(page: str) -> list[str]:
    return re.findall(r"\S*\d\S*", ALLOWED.sub(" ", _visible(page)))


def test_no_number_stands_outside_a_figure() -> None:
    assert _stray(PAGE) == []


def test_a_typed_number_is_caught() -> None:
    assert _stray(PAGE.replace("<h1>", "<h1>99 ", 1)) == ["99"]


def test_the_counts_written_in_words_are_true() -> None:
    """Counts the page writes as words, so the digit check doesn't see them."""
    test = json.loads((ROOT / "results/test.json").read_text())
    variance = json.loads((ROOT / "results/test_variance.json").read_text())
    n = test["n"]
    assert all(r["grounded"] == f"{n - 1}/{n}" for r in variance["runs"])  # "dropped one answer in each repeat run"
    refused = [c for c in variance["cases_that_differ"] if "none" in c["outcomes"].values()]
    assert sum(c["expected"] == "draft" for c in refused) == 1  # "once for a case that did deserve one"
    assert sum(r["letters_missed"] for r in variance["runs"]) == 1
    case = load_case(EXAMPLE)
    assert len(case.policy.grounds) == 2  # "two separate ways"
    service = case.claim.lines[0].service_date
    note = case.documents["D6"]
    assert note.type == "intake_form" and (note.date - service).days == 2  # "filed two days after the session"
    assert "Talking therapy" in case.documents["D1"].text and "We have not ordered it." in case.documents["D1"].text
    assert "2 hours or less" in (ROOT / "docs/HARNESS_DESIGN.md").read_text()  # "his target of two hours"
    assert (ROOT / "decisions/gate-1.md").is_file() and (ROOT / "decisions/gate-2.md").is_file()  # "two approval points"
    assert FINDINGS["RT-31"].status == "open"


def test_the_problem_comes_first_then_the_result() -> None:
    order = [PAGE.index(f'<section id="{s}"') for s in SECTIONS]
    assert order == sorted(order)


def test_no_perfect_score_headline_and_the_repeat_runs_stand_beside_it() -> None:
    lede = re.search(r'<p class="lede">(.*?)</p>', PAGE, re.S)
    assert lede and not re.search(r"(\d+)/\1\b", reading.FIG.sub(lambda m: m[2], lede.group(1)))
    assert "100%" not in _visible(PAGE) and "perfect" not in _visible(PAGE).lower()
    result = PAGE[PAGE.index('<section id="result"'):PAGE.index('<section id="solution"')]
    variance = json.loads((ROOT / "results/test_variance.json").read_text())["runs"]
    for run in variance:
        assert f'data-fig="variance:runs.{variance.index(run)}.outcome_right"' in result
    assert 'data-fig="test:baseline.outcome_right"' in result
    assert "made up" in result and "Limits" in result and "scored run</strong>, the one that counts" in result
    assert 'role="img"' not in result


def test_the_credit_line_is_in_the_footer_word_for_word() -> None:
    assert CREDIT == "Prototyped by Sabbir Hossain with AI coding assistants (Claude) under an architect-defined harness."
    assert f"<footer>{CREDIT}</footer>" in PAGE


def test_no_script_no_outside_address_no_provider_name() -> None:
    low = PAGE.lower()
    assert "<script" not in low and not re.search(r"\son[a-z]+=", low)
    assert not re.search(r"https?:|//\w|\bsrc=|@import|url\(", low)
    assert "telehealthsh" not in low


def _without_block(css: str, opening: str) -> str:
    """The stylesheet with one block, braces matched, taken out."""
    start = css.index(opening)
    depth, i = 0, start + len(opening) - 1
    while True:
        depth += {"{": 1, "}": -1}.get(css[i], 0)
        if depth == 0:
            return css[:start] + css[i + 1 :]
        i += 1


def test_motion_is_only_for_readers_who_have_not_asked_for_less() -> None:
    css = re.search(r"<style>(.*?)</style>", PAGE, re.S)
    assert css
    outside = _without_block(css.group(1), "@media (prefers-reduced-motion:no-preference){")
    assert "animation" not in outside and "@keyframes" not in outside
    assert "animation" in css.group(1)


def test_the_worked_example_stepper_works_without_script() -> None:
    radios = re.findall(r'<input type="radio" name="st" id="st-(\w)"( checked)?>', PAGE)
    panels = re.findall(r'<div class="panel p-(\w)">', PAGE)
    assert [r[0] for r in radios] == panels and len(panels) >= 5
    assert [bool(r[1]) for r in radios].count(True) == 1 and radios[0][1]
    assert 'role="radiogroup" aria-label="Steps of the worked example"' in PAGE and "aria-hidden" not in PAGE
    for key in panels:
        assert f'<label for="st-{key}">' in PAGE and f"#st-{key}:checked~.panels .p-{key}" in PAGE


def test_the_worked_example_is_the_wrong_letter_the_baseline_would_have_written() -> None:
    test = json.loads((ROOT / "results/test.json").read_text())
    row = next(c for c in test["cases"] if c["case_id"] == EXAMPLE)
    assert row["agent"] == row["expected"] == "do_not_appeal" and row["baseline"] == "draft"
    assert [c["case_id"] for c in test["cases"] if c["baseline"] == "draft" and c["expected"] != "draft"] == [EXAMPLE]


def test_the_shown_document_is_the_case_document_with_the_quotes_marked() -> None:
    block = re.search(r'<div class="doc" data-doc="([^":]+):(\w+)">(.*?)</div>', PAGE, re.S)
    assert block
    case = load_case(block[1])
    shown = html.unescape(re.sub(r"</?mark>", "", block[3]))
    assert shown == case.documents[block[2]].text
    marked = [html.unescape(m) for m in re.findall(r"<mark>(.*?)</mark>", block[3], re.S)]
    assert marked and all(m in case.documents[block[2]].text for m in marked)


def test_the_refused_run_is_shown_as_a_miss() -> None:
    check = PAGE[PAGE.index('<section id="check"'):PAGE.index('<section id="attacks"')]
    assert "miss, not a pass" in check and "did deserve a letter" in check
    assert case_run.replay_case(REFUSED[0], "appeal_v2", repeat=REFUSED[1]).letter is None


def test_built_into_the_site_and_every_link_resolves(tmp_path: Path) -> None:
    build(tmp_path, cases=["S-101"])
    page = tmp_path / "explainer" / "index.html"
    assert page.read_text() == PAGE
    for source in (page, tmp_path / "index.html", tmp_path / "results/index.html", tmp_path / "results/how.html"):
        for href, anchor in re.findall(r'href="([^"#]*)#?([^"]*)"', source.read_text()):
            target = (source.parent / href).resolve() if href else source
            assert target.is_file(), (source, href)
            assert not anchor or f'id="{anchor}"' in target.read_text(), (source, href, anchor)
    for source in (tmp_path / "index.html", tmp_path / "results/index.html", tmp_path / "results/how.html"):
        assert "explainer/index.html" in source.read_text(), source


def test_the_open_findings_name_the_quote_check() -> None:
    attacks = PAGE[PAGE.index('<section id="attacks"'):PAGE.index('<section id="built"')]
    assert "attacked the quote check and the build's own safeguards" in attacks
    assert 'data-fig="explainer:findings_open_check"' in attacks


def test_the_animation_does_not_dim_text_and_stops() -> None:
    css = re.search(r"<style>(.*?)</style>", PAGE, re.S)
    assert css and "opacity:.5" not in css.group(1) and "infinite" not in css.group(1)
