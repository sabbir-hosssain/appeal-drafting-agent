"""The findings register and the attack tests agree: every open finding is pinned by a test, every pin is registered."""

from __future__ import annotations

import ast
import importlib.util
import re
from pathlib import Path
from types import ModuleType

from redteam.findings import FINDINGS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def _guards() -> ModuleType:
    spec = importlib.util.spec_from_file_location("rt_register_guards", HERE / "test_redteam_guards.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pins() -> set[str]:
    """Only real pins count: a literal `pinned("RT-nn")` call, or a non-empty table of guard or merge attacks keyed by
    the finding. A comment or an empty list that names a finding does not."""
    calls = {m for p in HERE.glob("test_*.py") for m in re.findall(r'pinned\("(RT-\d{2})"\)', p.read_text())}
    guards = _guards()
    tables = {k for k, cs in guards.GETS_THROUGH.items() if cs} | {k for k, _ in guards.GETS_PAST_MERGE}
    return calls | tables


def test_every_open_finding_is_pinned_by_an_attack_test() -> None:
    assert {k for k, f in FINDINGS.items() if f.status == "open"} <= _pins()


def test_every_pin_is_a_registered_finding() -> None:
    assert _pins() <= set(FINDINGS)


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
