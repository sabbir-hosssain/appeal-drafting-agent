"""The findings register and the attack tests agree: every open finding is pinned by a test, every fixed finding has a
test that its attack is refused, and every pin or refusal names a registered finding.

A pin (`pinned(...)`) or refusal (`fixed(...)`) counts when it meets these static conditions: a call in the AST of a
test function (so a commented-out call does not count) in a module that is not skipped as a whole (no skip, skipif or
xfail in its `pytestmark`, no module-level `pytest.skip` or `importorskip`), whose function carries no skip or xfail
mark and whose every parametrize list is non-empty (so an emptied list, which pytest skips, does not count). Guard and
merge tests pass the finding as a variable; for those, the finding is a key of a non-empty table of attacks.

Limit: this reads the code; it does not run it. A call that is present but never reached still counts, for example
one after an early `return`, inside `if False:`, or after a statement that raises a skip inside the test (review of
round 6 showed `return` before `pinned("RT-04")` still counts). Reviewers look for those.
"""

from __future__ import annotations

import ast
import re
from itertools import count
from pathlib import Path
from types import ModuleType

import pytest

from redteam.findings import FINDINGS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ATTACK_FILES = ("test_redteam_grounding.py", "test_redteam_guards.py")
PIN_FILES = (*ATTACK_FILES, "test_redteam_cases.py")  # the attack cases hold pins but no refusals of fixed findings
SKIPS = ("skip", "skipif", "xfail")
_fresh = count()


def _load(source: str, path: Path) -> ModuleType:
    """A private copy of a test module, built from `source`, so a mutation never touches the module pytest runs."""
    module = ModuleType(f"rt_register_{path.stem}_{next(_fresh)}")
    module.__file__ = str(path)
    exec(compile(source, str(path), "exec"), module.__dict__)  # noqa: S102 - our own test file
    return module


def _marks(owner: object) -> list[object]:
    marks = getattr(owner, "pytestmark", [])
    return list(marks) if isinstance(marks, list | tuple) else [marks]


def _runs(function: object, module: ModuleType) -> bool:
    if any(getattr(m, "name", None) in SKIPS for m in _marks(module) + _marks(function)):
        return False
    return all(len(m.args[1]) > 0 for m in _marks(function) if getattr(m, "name", None) == "parametrize")


def _table_keys(module: ModuleType, name: str) -> set[str]:
    tables: dict[str, set[str]] = {
        "test_open_guard_lets_through": {k for k, cs in getattr(module, "GETS_THROUGH", {}).items() if cs},
        "test_fixed_guard_refuses": {k for k, cs in getattr(module, "FIXED_GUARD", {}).items() if cs},
        "test_open_merge_lets_through": {k for k, _ in getattr(module, "GETS_PAST_MERGE", {})},
    }
    return tables.get(name, set())


def live_calls(source: str, path: Path, helper: str = "pinned", mutate: object = None) -> set[str]:
    """Findings named by a `helper(...)` call in a test in `source` that pytest would run. `mutate` may change the
    module copy first."""
    try:
        module = _load(source, path)
    except pytest.skip.Exception:  # a module-level pytest.skip(..., allow_module_level=True) or importorskip
        return set()
    if callable(mutate):
        mutate(module)
    found: set[str] = set()
    for node in ast.parse(source).body:
        if not (isinstance(node, ast.FunctionDef) and node.name.startswith("test_")):
            continue
        if not _runs(getattr(module, node.name), module):
            continue
        calls = [c for c in ast.walk(node) if isinstance(c, ast.Call) and getattr(c.func, "id", None) == helper]
        for call in calls:
            arg = call.args[0] if call.args else None
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.add(arg.value)
            else:
                found |= _table_keys(module, node.name)
    return found


def live_pins(source: str, path: Path, mutate: object = None) -> set[str]:
    return live_calls(source, path, "pinned", mutate)


def _all(helper: str) -> set[str]:
    return set().union(*(live_calls((HERE / f).read_text(), HERE / f, helper) for f in PIN_FILES))


def test_every_open_finding_is_pinned_by_an_attack_test() -> None:
    assert {k for k, f in FINDINGS.items() if f.status == "open"} <= _all("pinned")


def test_every_fixed_finding_has_a_test_that_its_attack_is_refused() -> None:
    assert {k for k, f in FINDINGS.items() if f.status == "fixed"} <= _all("fixed")


def test_every_pin_and_refusal_is_a_registered_finding() -> None:
    assert _all("pinned") | _all("fixed") <= set(FINDINGS)


# The register must see each way a pin can stop running. Each is applied to a private copy, never the real file.


def test_the_register_does_not_count_an_emptied_parametrize_list() -> None:
    path = HERE / "test_redteam_grounding.py"
    source = path.read_text()
    assert "RT-06" in live_pins(source, path)
    emptied = source.replace("CUTS = [", "CUTS: list[str] = []\n_UNUSED = [", 1)
    assert emptied != source
    assert "RT-06" not in live_pins(emptied, path)


def test_the_register_does_not_count_a_pin_turned_into_a_comment() -> None:
    path = HERE / "test_redteam_grounding.py"
    source = path.read_text()
    assert "RT-04" in live_pins(source, path)
    commented = source.replace('    pinned("RT-04")', '    pass  # pinned("RT-04")', 1)
    assert commented != source
    assert "RT-04" not in live_pins(commented, path)


def test_the_register_does_not_count_an_emptied_guard_table() -> None:
    path = HERE / "test_redteam_guards.py"
    source = path.read_text()
    assert "RT-28" in live_pins(source, path)
    assert "RT-28" not in live_pins(source, path, lambda m: m.GETS_THROUGH.__setitem__("RT-28", []))


def test_the_register_does_not_count_a_skipped_pin() -> None:
    path = HERE / "test_redteam_grounding.py"
    source = path.read_text()
    skipped = source.replace("def test_open_rt04_", '@pytest.mark.skip(reason="x")\ndef test_open_rt04_', 1)
    assert skipped != source
    assert "RT-04" in live_pins(source, path) and "RT-04" not in live_pins(skipped, path)


IMPORT = "from redteam.findings import FINDINGS\n"
MODULE_SKIPS = {
    "a skip mark": 'pytestmark = pytest.mark.skip(reason="x")\n',
    "a skipif mark in a list": 'pytestmark = [pytest.mark.skipif(True, reason="x")]\n',
    "an xfail mark in a tuple": "pytestmark = (pytest.mark.xfail,)\n",
    "pytest.skip at module level": 'pytest.skip("x", allow_module_level=True)\n',
    "importorskip at module level": 'pytest.importorskip("not_a_module_rt")\n',
}


@pytest.mark.parametrize("name", MODULE_SKIPS)
@pytest.mark.parametrize("file", PIN_FILES)
def test_the_register_does_not_count_pins_under_a_module_level_skip(file: str, name: str) -> None:
    path = HERE / file
    source = path.read_text()
    assert source.count(IMPORT) == 1
    skipped = source.replace(IMPORT, IMPORT + MODULE_SKIPS[name], 1)
    assert live_pins(source, path)
    assert live_calls(source, path, "fixed") or file not in ATTACK_FILES
    assert live_pins(skipped, path) == set() and live_calls(skipped, path, "fixed") == set()


def test_a_module_mark_that_is_not_a_skip_still_counts() -> None:
    path = HERE / "test_redteam_grounding.py"
    source = path.read_text()
    marked = source.replace(IMPORT, IMPORT + "pytestmark = pytest.mark.filterwarnings('ignore')\n", 1)
    assert live_pins(marked, path) == live_pins(source, path)


def test_every_finding_says_where_how_and_how_bad() -> None:
    for key, f in FINDINGS.items():
        assert re.fullmatch(r"RT-\d{2}", key)
        assert (ROOT / f.target).exists(), key
        assert f.severity in ("high", "medium", "low") and f.title and len(f.steps) > 40
        assert f.status in ("open", "fixed")


def test_the_red_team_imports_no_product_internals_into_product_code() -> None:
    """redteam/ is read by tests only: no product module imports it."""
    for path in (ROOT / "src").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom | ast.Import):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                assert not any(n.split(".")[0] == "redteam" for n in names), path
