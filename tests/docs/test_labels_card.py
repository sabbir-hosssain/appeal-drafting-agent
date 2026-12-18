"""The labels card must exist, cover its required parts and match the dev labels."""

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CARD = ROOT / "data" / "labels_card.md"


def _card() -> str:
    return CARD.read_text(encoding="utf-8")


def _dev_labels(cases_dir: Path = ROOT / "data" / "cases") -> list[dict]:
    paths = sorted(cases_dir.glob("S-*/label.json"))
    labels = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    return [label for label in labels if label.get("split") == "dev"]


def test_dev_labels_ignores_test_split_cases(tmp_path: Path) -> None:
    for case_id, split in (("S-901", "dev"), ("S-902", "test")):
        folder = tmp_path / case_id
        folder.mkdir()
        (folder / "label.json").write_text(json.dumps({"split": split}), encoding="utf-8")
    assert _dev_labels(tmp_path) == [{"split": "dev"}]


def test_dev_labels_still_finds_the_28_dev_cases() -> None:
    assert len(_dev_labels()) == 28


def _has_line(text: str, line: str) -> bool:
    """True when the exact line (after a list dash) is in the text."""
    return re.search(rf"^- {re.escape(line)}$", text, re.MULTILINE) is not None


def test_card_has_required_sections() -> None:
    text = _card().lower()
    for heading in ("how labels were written", "how they were checked", "agreement", "coverage", "limits"):
        assert f"## {heading}" in text, heading


def test_card_states_agreement_and_no_expert_certification() -> None:
    text = _card()
    assert re.search(r"\b203 of 203\b", text)
    assert re.search(r"\b52 of 52\b", text)
    assert "no biller or clinician" in text.lower()


def test_card_counts_match_dev_labels() -> None:
    labels = _dev_labels()
    outcomes = Counter(label["expected_outcome"] for label in labels)
    statuses = Counter(v for label in labels for v in label["criteria"].values())
    text = _card()
    for name, n in {**outcomes, **statuses}.items():
        assert _has_line(text, f"`{name}`: {n}"), name
    assert re.search(rf"\bThere are {len(labels)} dev cases\.", text)
    assert re.search(rf"\({sum(statuses.values())} labels\)", text)
    assert re.search(rf"\b{len({label['policy_id'] for label in labels})} policy ids\b", text)
    assert re.search(rf"\b{len({label['trap'] for label in labels})} distinct trap types\b", text)
    assert all(label.get("trap") for label in labels)


def test_card_split_sizes_match_repo() -> None:
    manifest = json.loads((ROOT / "data" / "holdout" / "manifest.json").read_text(encoding="utf-8"))
    dev, test = len(_dev_labels()), len(manifest["files"])
    assert re.search(rf"\b{dev + test} cases in total: {dev} dev and {test} test\b", _card())


def test_card_is_synthetic_and_has_no_personal_paths() -> None:
    text = _card()
    assert "/Users/" not in text
    assert "synthetic" in text.lower()


def test_card_does_not_claim_code_derives_the_expected_outcome() -> None:
    assert "Code derives it" not in _card()
    assert "decide()" in _card()


def _test_labels(cases_dir: Path = ROOT / "data" / "cases") -> list[dict]:
    paths = sorted(cases_dir.glob("S-*/label.json"))
    labels = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    return [label for label in labels if label.get("split") == "test"]


def _section(text: str, heading: str) -> str:
    """Text under a `### heading` up to the next heading."""
    match = re.search(rf"^### {re.escape(heading)}\n(.*?)(?=^##)", text + "\n##", re.MULTILINE | re.DOTALL)
    assert match, heading
    return match.group(1)


def test_card_counts_match_test_labels() -> None:
    labels = _test_labels()
    assert len(labels) == 24
    outcomes = Counter(label["expected_outcome"] for label in labels)
    statuses = Counter(v for label in labels for v in label["criteria"].values())
    section = _section(_card(), "Test cases")
    for name, n in {**outcomes, **statuses}.items():
        assert _has_line(section, f"`{name}`: {n}"), name
    assert re.search(rf"\bThere are {len(labels)} test cases\.", section)
    assert re.search(rf"\({sum(statuses.values())} labels\)", section)
    assert re.search(rf"\b{len({label['policy_id'] for label in labels})} policy ids\b", section)
    assert re.search(rf"\b{len({label['trap'] for label in labels})} distinct trap types\b", section)


def test_dev_section_counts_match_dev_labels() -> None:
    labels = _dev_labels()
    outcomes = Counter(label["expected_outcome"] for label in labels)
    statuses = Counter(v for label in labels for v in label["criteria"].values())
    section = _section(_card(), "Dev cases")
    for name, n in {**outcomes, **statuses}.items():
        assert _has_line(section, f"`{name}`: {n}"), name


def test_dev_section_policy_ids_and_traps_match_dev_labels() -> None:
    labels = _dev_labels()
    section = _section(_card(), "Dev cases")
    assert re.search(rf"\bThere are {len(labels)} dev cases\.", section)
    assert re.search(rf"\({sum(len(label['criteria']) for label in labels)} labels\)", section)
    assert re.search(rf"\b{len({label['policy_id'] for label in labels})} policy ids\b", section)
    assert re.search(rf"\b{len({label['trap'] for label in labels})} distinct trap types\b", section)


def test_whole_set_section_matches_labels() -> None:
    dev, test = _dev_labels(), _test_labels()
    section = _section(_card(), "Whole set")
    dev_n = sum(label["expected_outcome"] != "draft" for label in dev)
    test_n = sum(label["expected_outcome"] != "draft" for label in test)
    assert f"{dev_n} of the dev cases and {test_n} of the test cases" in section
    dev_labels = sum(len(label["criteria"]) for label in dev)
    test_labels = sum(len(label["criteria"]) for label in test)
    assert (
        f"The {dev_labels + test_labels} criterion labels are the {dev_labels} dev and {test_labels} test labels"
        in section
    )


def test_card_no_letter_share_is_checked_against_labels() -> None:
    labels = _dev_labels() + _test_labels()
    no_letter = sum(label["expected_outcome"] != "draft" for label in labels)
    text = _card()
    assert re.search(rf"\({no_letter} of {len(labels)}\) should not produce a letter", text)
    assert no_letter * 2 == len(labels)
    assert "not from a test" not in text


def test_card_says_the_test_split_was_opened_once_and_is_spent() -> None:
    text = _card()
    opened = json.loads((ROOT / "data" / "holdout" / "OPENED.json").read_text(encoding="utf-8"))
    assert opened["opened_at_commit"]
    assert "opened once, on 18 Dec 2026" in text
    assert "scored once" in text
    assert "spent" in text
    assert "The test split is sealed" not in text
    assert "and only once" not in text
