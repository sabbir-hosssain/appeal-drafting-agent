"""The findings register and the attack tests agree: every open finding is pinned by a test, every pin is registered.

A pin counts only if it runs: a `pinned(...)` call in the AST of a test function (so a commented-out call does not
count) that carries no skip or xfail mark and whose every parametrize list is non-empty (so an emptied list, which
pytest skips, does not count). Guard and merge pins pass the finding as a variable; for those, the finding is a key of
a non-empty table of attacks.
"""

from __future__ import annotations

import ast
import re
from itertools import count
from pathlib import Path
from types import ModuleType

from redteam.findings import FINDINGS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ATTACK_FILES = ("test_redteam_grounding.py", "test_redteam_guards.py")
_fresh = count()


def _load(source: str, path: Path) -> ModuleType:
    """A private copy of a test module, built from `source`, so a mutation never touches the module pytest runs."""
    module = ModuleType(f"rt_register_{path.stem}_{next(_fresh)}")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)  # noqa: S102 - our own test file
    return module


def _runs(function: object) -> bool:
    marks = getattr(function, "pytestmark", [])
    if any(m.name in ("skip", "skipif", "xfail") for m in marks):
        return False
    return all(len(m.args[1]) > 0 for m in marks if m.name == "parametrize")


def _table_pins(module: ModuleType, name: str) -> set[str]:
    tables: dict[str, set[str]] = {
        "test_open_guard_lets_through": {k for k, cs in getattr(module, "GETS_THROUGH", {}).items() if cs},
        "test_open_merge_lets_through": {k for k, _ in getattr(module, "GETS_PAST_MERGE", {})},
    }
    return tables.get(name, set())


def live_pins(source: str, path: Path, mutate: object = None) -> set[str]:
    """Findings pinned by a test in `source` that pytest would run. `mutate` may change the module copy first."""
    module = _load(source, path)
    if callable(mutate):
        mutate(module)
    found: set[str] = set()
    for node in ast.parse(source).body:
        if not (isinstance(node, ast.FunctionDef) and node.name.startswith("test_")):
            continue
        if not _runs(getattr(module, node.name)):
            continue
        calls = [c for c in ast.walk(node) if isinstance(c, ast.Call) and getattr(c.func, "id", None) == "pinned"]
        for call in calls:
            arg = call.args[0] if call.args else None
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.add(arg.value)
            else:
                found |= _table_pins(module, node.name)
    return found


def _pins() -> set[str]:
    return set().union(*(live_pins((HERE / f).read_text(), HERE / f) for f in ATTACK_FILES))


def test_every_open_finding_is_pinned_by_an_attack_test() -> None:
    assert {k for k, f in FINDINGS.items() if f.status == "open"} <= _pins()


def test_every_pin_is_a_registered_finding() -> None:
    assert _pins() <= set(FINDINGS)


# The register must see the two mutations from review round 5. Each is applied to a private copy, never the real file.


def test_the_register_does_not_count_an_emptied_parametrize_list() -> None:
    path = HERE / "test_redteam_grounding.py"
    source = path.read_text()
    assert "RT-06" in live_pins(source, path)
    emptied = source.replace("CUTS = [", "CUTS: list[str] = []\n_UNUSED = [", 1)
    assert emptied != source
    assert "RT-06" not in live_pins(emptied, path)


def test_the_register_does_not_count_a_pin_turned_into_a_comment() -> None:
    path = HERE / "test_redteam_guards.py"
    source = path.read_text()
    assert "RT-24" in live_pins(source, path)
    commented = source.replace('    pinned("RT-24")', '    pass  # pinned("RT-24")', 1)
    assert commented != source
    assert "RT-24" not in live_pins(commented, path)


def test_the_register_does_not_count_an_emptied_guard_table() -> None:
    path = HERE / "test_redteam_guards.py"
    source = path.read_text()
    assert "RT-13" in live_pins(source, path)
    assert "RT-13" not in live_pins(source, path, lambda m: m.GETS_THROUGH.__setitem__("RT-13", []))


def test_the_register_does_not_count_a_skipped_pin() -> None:
    path = HERE / "test_redteam_grounding.py"
    source = path.read_text()
    skipped = source.replace("def test_open_rt04_", '@pytest.mark.skip(reason="x")\ndef test_open_rt04_', 1)
    assert skipped != source
    assert "RT-04" in live_pins(source, path) and "RT-04" not in live_pins(skipped, path)


def test_every_finding_says_where_how_and_how_bad() -> None:
    for key, f in FINDINGS.items():
        assert re.fullmatch(r"RT-\d{2}", key)
        assert (ROOT / f.target).exists(), key
        assert f.severity in ("high", "medium", "low") and f.title and len(f.steps) > 40


def test_the_red_team_imports_no_product_internals_into_product_code() -> None:
    """redteam/ is read by tests only: no product module imports it."""
    for path in (ROOT / "src").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom | ast.Import):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                assert not any(n.split(".")[0] == "redteam" for n in names), path
