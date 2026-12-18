"""A3: prompt versions. No model call."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from appeals import tools
from appeals.agent import loop

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = sorted((ROOT / "prompts").glob("appeal_v*.md"))
DEV = [f"S-{n}" for n in (*range(101, 121), *range(141, 149))]


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def grams(tokens: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def test_a_first_version_exists_and_loads() -> None:
    assert PROMPTS, "prompts/appeal_v1.md is missing"
    assert loop.load_prompt("appeal_v1").strip()


@pytest.mark.parametrize("path", PROMPTS, ids=lambda p: p.stem)
def test_a_version_builds_on_the_pilot(path: Path) -> None:
    pilot = grams(words((ROOT / "prompts" / "pilot_v0.md").read_text()), 6)
    mine = grams(words(path.read_text()), 6)
    assert len(pilot & mine) >= 0.5 * len(pilot)


@pytest.mark.parametrize("path", PROMPTS, ids=lambda p: p.stem)
def test_no_prompt_copies_a_dev_document(path: Path) -> None:
    prompt = grams(words(path.read_text()), 8)
    for case_id in DEV:
        for doc_id, doc in tools.load_case(case_id).documents.items():
            shared = prompt & grams(words(doc.text), 8)
            assert not shared, f"{path.name} shares 8 words in a row with {case_id}/{doc_id}"


def test_every_version_has_its_result_in_a_decision_file() -> None:
    notes = (ROOT / "decisions" / "13.md").read_text()
    for path in PROMPTS:
        assert path.stem in notes
