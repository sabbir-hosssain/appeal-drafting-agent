#!/usr/bin/env python3
"""Every test that main has must still run and pass on this branch. CI's `test` job runs it after pytest:

    python3 scripts/census.py <junit report> <base ref>

merge_pr.py reads a diff, so a test can be switched off in ways it doesn't see: an aliased skip, a new pytest.ini, a
conftest hook, a moved file. This reads what pytest ran instead. It fails when a test function on the base ref has no
result at the same path and name, or when any test was skipped or xfailed. Tests marked `oracle` run in their own job,
so here they only have to exist. To retire a test, the architect adds `<path>::<name>` to tests/guards/retired.txt.
Limits: it doesn't notice a weaker assertion, an early return or a dropped parametrize case, and the report comes from
the branch's own code. Reviewers look for those.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

RETIRED = Path("tests/guards/retired.txt")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def has(node: ast.AST, text: str) -> bool:
    return any(text in ast.unparse(d) for d in getattr(node, "decorator_list", []))


def is_fixture(node: ast.AST) -> bool:
    return any(ast.unparse(d).split("(")[0] in ("fixture", "pytest.fixture") for d in getattr(node, "decorator_list", []))


def marked(body: list[ast.stmt]) -> bool:
    """A `pytestmark = pytest.mark.oracle` in a file or a class."""
    return any(isinstance(n, ast.Assign) and "pytestmark" in ast.unparse(n.targets[0]) and "mark.oracle" in ast.unparse(n.value) for n in body)


def tests_in(path: str, source: str) -> dict[str, bool]:
    """`path::Class::name` for each test function, and whether it is an oracle test."""
    tree, found = ast.parse(source), {}
    whole = marked(tree.body)
    for node in tree.body:
        in_class = isinstance(node, ast.ClassDef) and node.name.startswith("Test")
        if in_class and any(isinstance(n, ast.FunctionDef) and n.name == "__init__" for n in node.body):
            continue  # a helper; pytest doesn't collect it
        group = node.body if in_class else [node]
        for item in group:
            if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef) and item.name.startswith("test") and not is_fixture(item):
                parts = [path, *([node.name] if in_class else []), item.name]
                found["::".join(parts)] = whole or has(node, "mark.oracle") or has(item, "mark.oracle") or in_class and marked(node.body)
    return found


def results(report: str) -> tuple[set[str], list[str]]:
    """The tests that ran, named as above, and the ones that were skipped or xfailed."""
    ran: set[str] = set()
    skipped: list[str] = []
    for case in ET.fromstring(report).iter("testcase"):
        parts = (case.get("classname") or "").split(".")
        at = next((i for i, p in enumerate(parts) if p.startswith("test_") or p.endswith("_test")), len(parts) - 1)
        name = "::".join(["/".join(parts[: at + 1]) + ".py", *parts[at + 1 :], (case.get("name") or "").split("[")[0]])
        if case.find("skipped") is not None:
            skipped.append(f"{name}: {(case.find('skipped').get('message') or '')[:80]}")
        else:
            ran.add(name)
    return ran, skipped


def problems(base: dict[str, bool], here: set[str], report: str, retired: set[str]) -> list[str]:
    ran, skipped = results(report)
    out = [f"skipped or xfailed: {s}" for s in skipped]
    for test, oracle in sorted(base.items()):
        if test in retired:
            continue
        if test not in (here if oracle else ran):
            out.append(f"on main but {'gone' if oracle else 'not run'}: {test}")
    return out


def main(argv: list[str]) -> int:
    report, ref = argv
    base: dict[str, bool] = {}
    for path in git("ls-tree", "-r", "--name-only", ref, "tests/").splitlines():
        if Path(path).name.startswith("test_") and path.endswith(".py"):
            base |= tests_in(path, git("show", f"{ref}:{path}"))
    here = {t for p in Path("tests").rglob("test_*.py") for t in tests_in(p.as_posix(), p.read_text())}
    retired = {ln.strip() for ln in RETIRED.read_text().splitlines() if ln.strip() and not ln.startswith("#")} if RETIRED.exists() else set()
    bad = problems(base, here, Path(report).read_text(), retired)
    print(f"census: {len(base)} test functions on {ref}, {len(bad)} problems")
    for line in bad:
        print(f"  - {line}")
    return 1 if bad or not base else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
