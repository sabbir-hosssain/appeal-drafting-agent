import json
import subprocess
import sys
from pathlib import Path

import pytest

from appeals.review.audit import AuditLog, verify
from appeals.review.diff import changed_facts, extract_facts
from appeals.review.queue import NeedsAcknowledgement, decide_review

LETTER = (
    "DRAFT\nClaim: CLM-100234 (plan reference PR-77A1)\nMember ID: MBR-5521\n"
    "Denied: 125.50 on 2026-03-02, code CO-50\nAppeal due by: 2026-06-01\nSigned: ____\n"
)


def test_extract_facts_finds_dates_amounts_ids():
    facts = extract_facts(LETTER)
    assert "2026-03-02" in facts["date"] and "2026-06-01" in facts["date"]
    assert "125.50" in facts["amount"]
    assert "CLM-100234" in facts["id"] and "MBR-5521" in facts["id"]
    assert "2026" not in facts["id"]


def test_no_change_in_prose_means_no_changed_facts():
    assert changed_facts(LETTER, LETTER.replace("DRAFT", "DRAFT (reworded)")) == []


@pytest.mark.parametrize(
    ("old", "new", "kind"),
    [("125.50", "152.50", "amount"), ("2026-06-01", "2026-07-01", "date"), ("MBR-5521", "MBR-5522", "id")],
)
def test_changed_fact_is_reported(old, new, kind):
    diffs = changed_facts(LETTER, LETTER.replace(old, new))
    assert [(d.kind, d.removed, d.added) for d in diffs] == [(kind, [old], [new])]


def test_log_chains_and_verifies(tmp_path: Path):
    log = AuditLog(tmp_path / "log.jsonl")
    a = log.append("S-105", "accept", "matches the chart", LETTER)
    b = log.append("S-106", "reject", "wrong ground", LETTER)
    assert b.prev_hash == a.hash
    assert verify(log.path) == 2


def test_tampering_is_detected(tmp_path: Path):
    log = AuditLog(tmp_path / "log.jsonl")
    log.append("S-105", "accept", "ok", LETTER)
    log.append("S-106", "reject", "no", LETTER)
    lines = log.path.read_text().splitlines()
    row = json.loads(lines[0])
    row["decision"] = "reject"
    lines[0] = json.dumps(row)
    log.path.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError, match="entry 1"):
        verify(log.path)


def test_removing_an_entry_is_detected(tmp_path: Path):
    log = AuditLog(tmp_path / "log.jsonl")
    for n in range(3):
        log.append(f"S-10{n}", "accept", "ok", LETTER)
    lines = log.path.read_text().splitlines()
    log.path.write_text("\n".join([lines[0], lines[2]]) + "\n")
    with pytest.raises(ValueError):
        verify(log.path)


def test_reason_is_required_and_decision_limited(tmp_path: Path):
    log = AuditLog(tmp_path / "log.jsonl")
    with pytest.raises(ValueError):
        log.append("S-105", "accept", "  ", LETTER)
    with pytest.raises(ValueError):
        log.append("S-105", "approve", "ok", LETTER)


def test_edit_with_changed_fact_needs_acknowledgement(tmp_path: Path):
    log = AuditLog(tmp_path / "log.jsonl")
    edited = LETTER.replace("125.50", "152.50")
    with pytest.raises(NeedsAcknowledgement) as err:
        decide_review(log, "S-105", "edit", "fixed amount", LETTER, edited)
    assert err.value.diffs[0].kind == "amount"
    assert not log.path.exists()
    entry = decide_review(log, "S-105", "edit", "fixed amount", LETTER, edited, acknowledged=True)
    assert entry.changed_facts[0]["added"] == ["152.50"]


def test_prose_edit_needs_no_acknowledgement(tmp_path: Path):
    log = AuditLog(tmp_path / "log.jsonl")
    entry = decide_review(log, "S-105", "edit", "tone", LETTER, LETTER.replace("DRAFT", "DRAFT, polite"))
    assert entry.changed_facts == []


def test_edit_requires_edited_text(tmp_path: Path):
    with pytest.raises(ValueError):
        decide_review(AuditLog(tmp_path / "l.jsonl"), "S-105", "edit", "x", LETTER, None)


def test_nothing_in_agent_imports_review():
    root = Path(__file__).resolve().parents[2] / "src" / "appeals" / "agent"
    for py in root.rglob("*.py") if root.exists() else []:
        text = py.read_text()
        assert "appeals.review" not in text
        assert "from appeals import review" not in text


def test_review_package_imports_cleanly():
    assert subprocess.run([sys.executable, "-c", "import appeals.review.queue"]).returncode == 0
