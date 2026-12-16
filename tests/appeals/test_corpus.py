"""The committed cases are a fresh build of the scenario files, and each label agrees with the policy in force."""

from __future__ import annotations

import json
from collections import Counter

import pytest

from appeals import tools
from data.generator import build
from sandbox.sim.rules import load_payers

SPECS = build.load_specs()
PAYERS = load_payers(build.UNIVERSE / "payers")


@pytest.mark.parametrize("sid", SPECS)
def test_the_case_is_a_fresh_build(sid: str) -> None:
    """build_case also checks the label: policy version, statuses, evidence documents, outcome and denial rule."""
    files = build.build_case(SPECS[sid], PAYERS)
    assert {p.name: p.read_text() for p in (tools.CASES / sid).iterdir()} == files


def test_no_case_folder_is_left_over() -> None:
    assert sorted(p.name for p in tools.CASES.iterdir()) == sorted(SPECS)


def test_each_denial_code_leads_to_more_than_one_outcome() -> None:
    found: dict[str, Counter] = {}
    for sid in SPECS:
        label = json.loads((tools.CASES / sid / "label.json").read_text())
        found.setdefault(tools.load_case(sid).adjustment.carc, Counter())[label["expected_outcome"]] += 1
    assert set(found) == {"50", "197", "29"} and all(len(c) == 3 for c in found.values()), found
