import ast
import json
from pathlib import Path

import pytest

from appeals import baseline, letter, tools
from appeals.review.audit import AuditLog, _entry_hash, verify
from appeals.review.diff import changed_facts
from appeals.review.queue import NeedsAcknowledgement, decide_review

SRC_AGENT = Path(__file__).resolve().parents[2] / "src" / "appeals" / "agent"


def _rendered() -> str:
    proposal, calls = baseline.propose("S-105")
    return letter.render(tools.load_case("S-105"), proposal, calls)


REAL = _rendered()
REAL_FACTS = [
    "TH-0105", "SHPLANBB9BAAE603185", "B70000105", "ZZ003", "CO-29", "B-TF-1", "D1", "SH Plan B",
    "2026-07-20", "2026-02-02", "2026-06-18", "2026-08-17", "2026-05-14", "110.00",
]  # fmt: skip


@pytest.mark.parametrize("fact", REAL_FACTS)
def test_every_fact_in_a_rendered_letter_is_gated(tmp_path: Path, fact: str):
    assert fact in REAL
    new = "SH Plan C" if fact == "SH Plan B" else fact[:-1] + ("7" if fact[-1] != "7" else "8")
    with pytest.raises(NeedsAcknowledgement):
        decide_review(AuditLog(tmp_path / "l.jsonl"), "S-105", "edit", "x", REAL, REAL.replace(fact, new))


@pytest.mark.parametrize(
    ("old", "new"),
    [("110.00", "1,110"), ("110.00", "110"), ("2026-08-17", "August 17, 2026"), ("2026-08-17", "08/27/2026")],
)
def test_reformatted_value_shows_the_new_value(old: str, new: str):
    diffs = changed_facts(REAL, REAL.replace(old, new))
    assert diffs
    assert all(d.removed and d.added for d in diffs)
    assert any(new.replace(",", "") in d.added or new in d.added for d in diffs)


def test_unchanged_real_letter_has_no_changes_and_prose_edit_is_free():
    assert changed_facts(REAL, REAL) == []
    assert changed_facts(REAL, REAL.replace("We ask the plan", "We respectfully ask the plan")) == []


def _rewrite(path: Path, edit) -> None:
    rows = [json.loads(x) for x in path.read_text().splitlines()]
    edit(rows)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def test_rewriting_an_entry_with_a_fresh_hash_breaks_the_next_link(tmp_path: Path):
    log = AuditLog(tmp_path / "l.jsonl")
    log.append("S-105", "accept", "ok", REAL)
    log.append("S-106", "accept", "ok", REAL)

    def forge(rows):
        rows[0]["decision"] = "reject"
        rows[0]["hash"] = _entry_hash(rows[0])

    _rewrite(log.path, forge)
    with pytest.raises(ValueError, match="entry 2"):
        verify(log.path)


def test_appending_to_a_broken_log_raises(tmp_path: Path):
    log = AuditLog(tmp_path / "l.jsonl")
    log.append("S-105", "accept", "ok", REAL)
    _rewrite(log.path, lambda rows: rows[0].update(reason="changed"))
    with pytest.raises(ValueError):
        log.append("S-106", "accept", "ok", REAL)


@pytest.mark.parametrize("decision", ["accept", "reject"])
def test_accept_and_reject_drop_edited_text(tmp_path: Path, decision: str):
    entry = decide_review(
        AuditLog(tmp_path / "l.jsonl"), "S-105", decision, "ok", REAL, REAL.replace("110.00", "999.00")
    )
    assert entry.edited_sha256 is None
    assert entry.changed_facts == []


def bad_agent_imports(root: Path) -> list[str]:
    """Return 'file: module' for every import under root that reaches appeals.review, relative imports resolved."""
    bad = []
    for py in root.rglob("*.py"):
        package = ["appeals", "agent", *py.relative_to(root).parent.parts]
        for node in ast.walk(ast.parse(py.read_text())):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = package[: len(package) - node.level + 1] if node.level else []
                module = ".".join([*base, *(node.module.split(".") if node.module else [])])
                names = [module, *(f"{module}.{a.name}" for a in node.names)]
            if any(n == "appeals.review" or n.startswith("appeals.review.") for n in names):
                bad.append(f"{py.name}: {names[0]}")
    return bad


@pytest.mark.parametrize(
    "line",
    [
        "from ..review import audit", "from appeals import review", "import appeals.review.audit",
        "from appeals.review.queue import decide_review", "from .. import review",
    ],
)  # fmt: skip
def test_import_check_catches_bad_imports(tmp_path: Path, line: str):
    (tmp_path / "loop.py").write_text(line + "\n")
    assert bad_agent_imports(tmp_path)


def test_import_check_passes_clean_code(tmp_path: Path):
    (tmp_path / "loop.py").write_text("from appeals import schema\nfrom . import tools\nimport json\n")
    assert bad_agent_imports(tmp_path) == []


def test_real_agent_package_is_clean():
    if SRC_AGENT.exists():
        assert bad_agent_imports(SRC_AGENT) == []


def _swap(text: str, a: str, b: str) -> str:
    return text.replace(a, "\0").replace(b, a).replace("\0", b)


@pytest.mark.parametrize(
    ("a", "b"),
    [("2026-07-20", "2026-08-17"), ("2026-02-02", "2026-06-18"), ("TH-0105", "B70000105")],
)
def test_swapping_two_facts_is_gated(tmp_path: Path, a: str, b: str):
    swapped = _swap(REAL, a, b)
    assert swapped != REAL
    assert changed_facts(REAL, swapped)
    with pytest.raises(NeedsAcknowledgement):
        decide_review(AuditLog(tmp_path / "l.jsonl"), "S-105", "edit", "x", REAL, swapped)


def test_swap_shows_old_and_new_values():
    (diff,) = changed_facts(REAL, _swap(REAL, "2026-07-20", "2026-08-17"))
    assert diff.removed != diff.added
    assert diff.removed == ["Date: 2026-07-20", "Appeal due by: 2026-08-17"]
    assert diff.added == ["Date: 2026-08-17", "Appeal due by: 2026-07-20"]


@pytest.mark.parametrize(("old", "new"), [("110.00", "one hundred ten dollars"), ("TH-0105", "th-0106")])
def test_unextractable_replacement_is_still_gated(old: str, new: str):
    diffs = changed_facts(REAL, REAL.replace(old, new))
    assert diffs and old in diffs[0].removed
