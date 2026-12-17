"""The static viewer: one index, one page per case, no script, no outside address, no names, documents as text."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from appeals.tools import CASES
from viewer.build import build, highlight

CASE_IDS = sorted(p.name for p in CASES.iterdir() if (p / "case.json").is_file())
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
