"""merge_pr.py against a fake GitHub: a clean PR merges, and each single defect refuses it."""

from __future__ import annotations

import base64
import importlib.util
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

SPEC = importlib.util.spec_from_file_location("merge_pr", Path(__file__).parents[2] / "scripts" / "merge_pr.py")
assert SPEC and SPEC.loader
merge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(merge)
HEAD, OLD = "a" * 40, "b" * 40


class GitHub:
    def __init__(self) -> None:
        self.pull: dict[str, Any] = {"state": "open", "draft": False, "base": {"ref": "main"}, "head": {"sha": HEAD},
                                     "mergeable_state": "clean", "body": "Part of #7"}
        self.checks = [{"id": i, "name": n, "conclusion": "success"} for i, n in enumerate(merge.REQUIRED)]
        self.comments = [{"id": 1, "body": f"VERDICT: APPROVED {HEAD} tests=900\nLooks right."}]
        self.files: list[dict[str, Any]] = [{"filename": "src/appeals/agent/loop.py", "status": "added", "changes": 1, "patch": "+x"}]
        self.merged_with: tuple[str, ...] | None = None

    def __call__(self, path: str, *args: str) -> Any:
        if path.endswith("/merge"):
            self.merged_with = args
            return {"merged": True, "sha": "c" * 40}
        if "/check-runs" in path:
            return {"check_runs": deepcopy(self.checks)}
        if "/comments" in path:
            return deepcopy(self.comments)
        return deepcopy(self.files) if "/files" in path else deepcopy(self.pull)


def run(hub: GitHub, *extra: str) -> int:
    return merge.main(["12", *extra], api=hub)


def test_a_clean_pull_request_merges_at_the_checked_commit() -> None:
    hub = GitHub()
    assert run(hub) == 0
    assert hub.merged_with and f"sha={HEAD}" in hub.merged_with


def test_a_dry_run_never_merges() -> None:
    hub = GitHub()
    assert run(hub, "--dry-run") == 0 and hub.merged_with is None


def _file(**kw: Any) -> list[dict[str, Any]]:
    return [{"filename": "tests/appeals/test_x.py", "status": "modified", "changes": 2, "patch": "+x", **kw}]


DEFECTS = {
    "draft": lambda h: h.pull.update(draft=True),
    "closed": lambda h: h.pull.update(state="closed"),
    "other base": lambda h: h.pull.update(base={"ref": "dev"}),
    "behind main": lambda h: h.pull.update(mergeable_state="behind"),
    "a red check": lambda h: h.checks[1].update(conclusion="failure"),
    "a missing check": lambda h: h.checks.pop(),
    "a re-run that failed": lambda h: h.checks.append({"id": 99, "name": "test", "conclusion": "failure"}),
    "no verdict": lambda h: h.comments.clear(),
    "a verdict for an older commit": lambda h: h.comments.__setitem__(0, {"id": 1, "body": f"VERDICT: APPROVED {OLD} tests=9"}),
    "a later change request": lambda h: h.comments.append({"id": 2, "body": f"VERDICT: CHANGES_REQUESTED {HEAD}"}),
    "a verdict with no test count": lambda h: h.comments.__setitem__(0, {"id": 1, "body": f"VERDICT: APPROVED {HEAD}"}),
    "a verdict quoted mid-comment": lambda h: h.comments.__setitem__(0, {"id": 1, "body": f"I think\nVERDICT: APPROVED {HEAD} tests=9"}),
    "a protected file": lambda h: h.files.append({"filename": "scoring/gates.yaml", "status": "modified", "changes": 1, "patch": "+x"}),
    "a protected file renamed away": lambda h: h.files.append(
        {"filename": "x.yaml", "previous_filename": "scoring/gates.yaml", "status": "renamed", "changes": 0}),
    "a removed test": lambda h: h.files.extend(_file(patch="-def test_it() -> None:\n+pass")),
    "a skipped test": lambda h: h.files.extend(_file(patch="+@pytest.mark.skip\n def test_it():")),
    "an xfail": lambda h: h.files.extend(_file(patch="+    pytest.xfail('later')")),
    "a deleted test file": lambda h: h.files.extend(_file(status="removed", patch="-def test_it():")),
    "a test diff too big to show": lambda h: h.files.extend(_file(patch=None)),
    "no story": lambda h: h.pull.update(body="Work"),
    "a closing keyword": lambda h: h.pull.update(body="Part of #7. Closes #7"),
}  # fmt: skip


@pytest.mark.parametrize("name", DEFECTS)
def test_one_defect_refuses_the_merge(name: str) -> None:
    hub = GitHub()
    DEFECTS[name](hub)
    assert run(hub) == 1 and hub.merged_with is None


def test_a_rewritten_test_with_the_same_name_is_allowed() -> None:
    hub = GitHub()
    hub.files += _file(patch="-def test_it() -> None:\n+def test_it(tmp_path) -> None:")
    assert run(hub) == 0


def _switch(after: str, before: str = "", name: str = "tests/redteam/test_x.py", status: str = "modified") -> list[str]:
    """What merge_pr says about a test file whose diff matches the skip pattern, given its text before and after."""
    item = {"filename": name, "status": status, "changes": 1, "patch": "+" + after.replace("\n", "\n+")}
    return merge.test_problems(item, lambda path, ref: {"new": after, "old": before}[ref], ("old", "new"))


@pytest.mark.parametrize("text", [
    "ATTACKS = {'a skip': '@pytest.mark.skip', 'b': \"collect_ignore = ['tests']\"}\n",
    "# pytest.skip is never used here\nX = 1\n",
    "try:\n    load()\nexcept pytest.skip.Exception:\n    pass\n",
])  # fmt: skip
def test_text_that_only_names_a_skip_is_allowed(text: str) -> None:
    assert _switch(text) == [] and _switch(text, status="added") == []


@pytest.mark.parametrize("text", [
    "@pytest.mark.skip\ndef test_a(): pass\n", "@pytest.mark.skipif(True, reason='x')\ndef test_a(): pass\n",
    "def test_a():\n    pytest.xfail('later')\n", "pytestmark = pytest.mark.skip\n", "collect_ignore = ['x']  # pytest.skip\n",
    "from pytest import skip  # pytest.skip\n", "S = 'pytest.skip'\ndef test_a(self):\n    self.skipTest('x')\n", "def broken(:  # pytest.skip\n",
    "def test_a():\n    raise pytest.skip.Exception('x')\n",
])  # fmt: skip
def test_a_real_skip_is_refused(text: str) -> None:
    assert _switch(text) and _switch("S = 'pytest.mark.skip'\n" + text)


def test_a_skip_in_conftest_or_an_unreadable_file_is_refused() -> None:
    assert _switch("S = 'pytest.skip'\n", name="tests/conftest.py")
    item = {"filename": "tests/test_x.py", "status": "modified", "changes": 1, "patch": "+S = 'pytest.skip'"}
    assert merge.test_problems(item)


def test_the_files_are_read_at_the_base_and_head_commits() -> None:
    hub, asked = GitHub(), []
    hub.files += _file(patch="+S = 'pytest.skip'")

    def api(path: str, *args: str) -> Any:
        if "/contents/" in path:
            asked.append(path.split("ref=")[1])
            return {"content": base64.b64encode(b"S = 'pytest.skip'\n").decode()}
        return hub(path, *args)

    hub.pull["base"]["sha"] = OLD
    assert merge.main(["12"], api=api) == 0 and sorted(asked) == sorted([HEAD, OLD])
