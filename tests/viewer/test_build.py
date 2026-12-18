"""The static viewer: one index, one page per case, no script, no outside address, no names, documents as text."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from appeals.tools import CASES
from viewer.build import build, highlight


def _is_dev(case_dir: Path) -> bool:
    return json.loads((case_dir / "label.json").read_text()).get("split") == "dev"


CASE_IDS = sorted(p.name for p in CASES.iterdir() if (p / "case.json").is_file() and _is_dev(p))
SAMPLE = CASE_IDS[:6]


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site")
    build(out, cases=SAMPLE)
    return out


def pages(site: Path) -> list[Path]:
    return sorted(site.glob("*.html"))


def test_index_and_one_page_per_case(site: Path) -> None:
    assert (site / "index.html").is_file()
    index = (site / "index.html").read_text()
    for case_id in SAMPLE:
        assert (site / f"{case_id}.html").is_file()
        assert f'href="{case_id}.html"' in index


def test_case_page_has_every_section(site: Path) -> None:
    text = (site / f"{SAMPLE[0]}.html").read_text()
    for section in ("denial", "policy", "documents", "findings", "outcome", "letter", "label", "baseline"):
        assert f'id="{section}"' in text


def test_no_script_no_outside_address(site: Path) -> None:
    for page in pages(site):
        text = page.read_text().lower()
        assert "<script" not in text
        assert not re.search(r"https?:|//\w|\bsrc=|@import|url\(", text)
        assert not re.search(r"\son[a-z]+=", text)


def test_no_patient_names(site: Path) -> None:
    names = set()
    for case_id in SAMPLE:
        claim = json.loads((CASES / case_id / "claim.json").read_text())
        names |= {claim["patient"]["name"], claim["rendering_provider"]["name"]}
    assert names
    blob = "".join(p.read_text() for p in pages(site))
    for name in names:
        assert name not in blob


def test_documents_are_escaped_as_text() -> None:
    html = highlight("<script>alert(1)</script> & the quote here", ["the quote here"])
    assert "<script" not in html
    assert "&lt;script&gt;" in html
    assert "&amp;" in html
    assert "<mark" in html


def test_highlight_survives_whitespace_and_misses_quietly() -> None:
    assert "<mark" in highlight("one  two\nthree four", ["one two three"])
    assert "<mark" not in highlight("one two", ["absent words"])


def test_baseline_quotes_are_highlighted(site: Path) -> None:
    text = "".join(p.read_text() for p in pages(site))
    assert "<mark" in text


def test_mobile_dark_and_keyboard(site: Path) -> None:
    text = (site / f"{SAMPLE[0]}.html").read_text()
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in text
    assert "prefers-color-scheme: dark" in text
    assert ":focus-visible" in text
    assert 'class="skip"' in text
    assert "max-width" in text and "overflow-wrap" in text


def test_letter_only_for_a_draft_and_marked(site: Path) -> None:
    for page in pages(site):
        text = page.read_text()
        if page.name == "index.html":
            continue
        letter = re.search(r'id="letter".*?</section>', text, re.S)
        assert letter
        if "DRAFT for a specialist" in letter.group(0):
            assert "Signed: ____" in letter.group(0)


def test_label_is_shown_and_unknown_case_is_refused(site: Path, tmp_path: Path) -> None:
    assert "Expected outcome" in (site / f"{SAMPLE[0]}.html").read_text()
    with pytest.raises(ValueError):
        build(tmp_path, cases=["S-999"])


@pytest.fixture(scope="module")
def full_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("full")
    build(out)
    return out


def test_letter_exactly_when_baseline_drafts_and_is_grounded(full_site: Path) -> None:
    with_letter, without = [], []
    for case_id in CASE_IDS:
        text = (full_site / f"{case_id}.html").read_text()
        letter = re.search(r'id="letter".*?</section>', text, re.S)
        outcome = re.search(r'id="outcome".*?</section>', text, re.S)
        assert letter and outcome
        drafts = 'class="tag draft">draft' in outcome.group(0)
        grounded = "Quotes grounded</dt><dd>yes" in outcome.group(0)
        if drafts and grounded:
            assert "DRAFT for a specialist" in letter.group(0)
            with_letter.append(case_id)
        else:
            assert "DRAFT for a specialist" not in letter.group(0)
            assert "No letter." in letter.group(0)
            without.append(case_id)
    assert with_letter and without


def test_no_patient_names_in_any_dev_page(full_site: Path) -> None:
    blob = "".join(p.read_text() for p in full_site.glob("*.html"))
    for case_id in CASE_IDS:
        claim = json.loads((CASES / case_id / "claim.json").read_text())
        for name in (claim["patient"]["name"], claim["rendering_provider"]["name"]):
            assert name not in blob


def _fixture_root(tmp_path: Path, split: str = "dev", markup: bool = False) -> Path:
    root = tmp_path / "cases"
    shutil.copytree(CASES / "S-102", root / "S-102")
    label_file = root / "S-102" / "label.json"
    label = json.loads(label_file.read_text())
    label["split"] = split
    if markup:
        label["rationale"] = "<script>alert(1)</script> & <img src=x onerror=alert(2)>"
        label["trap"] = "<b onclick=alert(3)>trap</b>"
        docs_file = root / "S-102" / "documents.json"
        docs = json.loads(docs_file.read_text())
        for doc in docs:
            doc["text"] = "<script>alert(4)</script> & " + doc["text"].replace(". ", ". <img src=x onerror=alert(5)> & ")
            doc["text"] += " <b onclick=alert(6)>end</b>"
        docs[0]["author"] = "<img src=x onerror=alert(8)>"
        docs.append({**docs[0], "doc_id": "D9", "text": "<script>alert(7)</script> unquoted & <i onmouseover=x>"})
        docs_file.write_text(json.dumps(docs))
    label_file.write_text(json.dumps(label))
    return root


def test_markup_in_documents_quotes_and_labels_is_escaped(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path, markup=True)
    out = tmp_path / "out"
    build(out, root=root)
    text = (out / "S-102.html").read_text()
    assert "<mark>" in text
    for raw in ("<script", "<img", "<b ", "<i ", "onerror=alert(2)>", "onclick=alert(3)>"):
        assert raw not in text
    assert "&lt;script&gt;alert(1)" in text
    assert "&lt;script&gt;alert(7)" in text
    assert "&lt;img src=x onerror=alert(5)&gt;" in text
    assert "&lt;b onclick=alert(6)&gt;end" in text
    assert "&lt;img src=x onerror=alert(8)&gt;" in text
    assert "<img src=x onerror=alert(8)>" not in text


def test_misfiled_document_is_flagged(tmp_path: Path) -> None:
    out = tmp_path / "out"
    build(out, cases=["S-115"])
    text = (out / "S-115.html").read_text()
    assert text.count("another patient</span>") == 1
    build(out, cases=["S-101"])
    assert "another patient</span>" not in (out / "S-101.html").read_text()


def test_every_page_has_no_script_or_outside_address(full_site: Path) -> None:
    for page in full_site.glob("*.html"):
        text = page.read_text().lower()
        assert "<script" not in text
        assert not re.search(r"https?:|//\w|\bsrc=|@import|url\(", text)
        assert not re.search(r"\son[a-z]+=", text)


def test_a_case_that_is_not_dev_is_refused(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path, split="test")
    with pytest.raises(ValueError, match="not a dev case"):
        build(tmp_path / "out", root=root)
    with pytest.raises(ValueError, match="not a dev case"):
        build(tmp_path / "out", cases=["S-102"], root=root)
    assert not (tmp_path / "out" / "S-102.html").exists()


def test_no_case_list_builds_dev_cases_and_leaves_test_cases_out(tmp_path: Path) -> None:
    root = _fixture_root(tmp_path)
    shutil.copytree(root / "S-102", root / "S-998")
    label_file = root / "S-998" / "label.json"
    label_file.write_text(json.dumps({**json.loads(label_file.read_text()), "split": "test"}))
    written = build(tmp_path / "out", root=root)
    assert tmp_path / "out" / "S-102.html" in written
    assert not (tmp_path / "out" / "S-998.html").exists()
    assert "S-998" not in (tmp_path / "out" / "index.html").read_text()
    with pytest.raises(ValueError, match="not a dev case"):
        build(tmp_path / "out2", cases=["S-998"], root=root)


# --- V2: the agent's findings beside the baseline's ---------------------------------------------------------------

from appeals import baseline  # noqa: E402
from appeals.agent.case_run import CaseResult  # noqa: E402
from appeals.decide import decide  # noqa: E402
from appeals.tools import load_case  # noqa: E402
from viewer.build import case_page  # noqa: E402


def _agent_result(case_id: str, flip: bool) -> CaseResult:
    base, calls = baseline.propose(case_id)
    findings = list(base.findings)
    if flip:
        first = findings[0]
        other = "not_shown" if first.status != "not_shown" else "met"
        findings[0] = first.model_copy(update={"status": other, "evidence": ()})
    prop = base.model_copy(update={"findings": tuple(findings)})
    case = load_case(case_id)
    decision = decide(case.policy, {f.criterion_id: f.status for f in prop.findings}, deadline_passed=case.deadline_passed)
    return CaseResult(case_id=case_id, prompt_id="appeal_v1", proposal=prop, tool_calls=tuple(calls),
                      grounding_failures=(), decision=decision, letter=None, needs_person=False, reason=None)  # fmt: skip


def _agent_section(html: str) -> str:
    match = re.search(r'id="agent".*?</section>', html, re.S)
    assert match
    return match.group(0)


def test_identical_agent_and_baseline_show_no_difference() -> None:
    html, facts = case_page("S-101", agent=_agent_result("S-101", flip=False))
    section = _agent_section(html)
    assert "0 of" in section and 'class="diff"' not in section
    assert facts["agent"] == facts["baseline"]


def test_a_changed_status_is_marked_as_a_difference() -> None:
    html, _ = case_page("S-101", agent=_agent_result("S-101", flip=True))
    section = _agent_section(html)
    assert section.count('<span class="diff">differs</span>') >= 1
    assert "1 of" in section


def test_agent_quotes_are_highlighted_in_documents() -> None:
    html, _ = case_page("S-101", agent=_agent_result("S-101", flip=False))
    assert "<mark>" in html


def test_ungrounded_agent_goes_to_a_person_with_the_reason() -> None:
    _, calls = baseline.propose("S-101")
    result = CaseResult(case_id="S-101", prompt_id="appeal_v1", proposal=None, tool_calls=tuple(calls),
                        grounding_failures=(), decision=None, letter=None, needs_person=True,
                        reason="not grounded: <b>x</b>")  # fmt: skip
    html, facts = case_page("S-101", agent=result)
    section = _agent_section(html)
    assert "No agent findings" in section and "not grounded: &lt;b&gt;x&lt;/b&gt;" in section
    assert "<b>x" not in section
    assert facts["agent"] == "needs_person"


def test_missing_recording_is_stated_not_hidden(tmp_path: Path) -> None:
    out = tmp_path / "out"
    build(out, cases=["S-101"], recordings_dir=tmp_path / "none")
    section = _agent_section((out / "S-101.html").read_text())
    assert "no usable recording" in section
    assert "no recording" in (out / "index.html").read_text()
