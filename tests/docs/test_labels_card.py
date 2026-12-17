"""The labels card must exist, cover its required parts and match the dev labels."""

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CARD = ROOT / "data" / "labels_card.md"


def _card() -> str:
    return CARD.read_text(encoding="utf-8")


def _dev_labels() -> list[dict]:
    paths = sorted((ROOT / "data" / "cases").glob("S-*/label.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def test_card_has_required_sections() -> None:
    text = _card().lower()
    for heading in ("how labels were written", "how they were checked", "agreement", "coverage", "limits"):
        assert f"## {heading}" in text, heading


def test_card_states_agreement_and_no_expert_certification() -> None:
    text = _card()
    assert "203 of 203" in text
    assert "52 of 52" in text
    assert "no biller or clinician" in text.lower()


def test_card_counts_match_dev_labels() -> None:
    labels = _dev_labels()
    outcomes = Counter(label["expected_outcome"] for label in labels)
    statuses = Counter(v for label in labels for v in label["criteria"].values())
    text = _card()
    assert f"{len(labels)} dev cases" in text
    for name, n in {**outcomes, **statuses}.items():
        assert f"`{name}`: {n}" in text, name


def test_card_is_synthetic_and_has_no_personal_paths() -> None:
    text = _card()
    assert "/Users/" not in text
    assert "synthetic" in text.lower()
