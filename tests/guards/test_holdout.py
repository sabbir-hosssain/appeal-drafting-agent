"""The sealed split on a toy repo: it opens once, only after a merged freeze, and then nothing frozen may change."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("holdout", Path(__file__).parents[2] / "scripts" / "holdout.py")
assert SPEC and SPEC.loader
holdout = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(holdout)


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=root, check=True, capture_output=True)


def commit(root: Path) -> None:
    git(root, "add", "-A")
    git(root, "commit", "-qm", "x")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, Path]:
    root, held, key = tmp_path / "repo", tmp_path / "held", tmp_path / "key"
    for folder in ("prompts", "src/appeals", "data/scenarios"):
        (root / folder).mkdir(parents=True)
    (root / "prompts" / "p.md").write_text("prompt")
    (root / "src" / "appeals" / "baseline.py").write_text("x = 1")
    held.mkdir()
    (held / "S-901.yaml").write_text("secret: hospital discharge")
    git(tmp_path, "init", "-q", "-b", "main", "repo")
    holdout.seal(held, root, key)
    commit(root)
    return root, key


def test_the_sealed_file_does_not_hold_the_text(repo: tuple[Path, Path]) -> None:
    assert b"hospital" not in (repo[0] / "data/holdout/test.sealed").read_bytes()
    assert holdout.check(repo[0]) == "holdout: sealed"


def test_it_will_not_open_without_a_freeze_on_main(repo: tuple[Path, Path]) -> None:
    root, key = repo
    with pytest.raises(SystemExit, match="nothing is frozen"):
        holdout.open_once(root, key)
    holdout.freeze(root)
    with pytest.raises(SystemExit, match="not on origin/main"):
        holdout.open_once(root, key)


def test_it_opens_once(repo: tuple[Path, Path]) -> None:
    root, key = repo
    holdout.freeze(root)
    commit(root)
    holdout.open_once(root, key)
    assert "hospital" in (root / "data/scenarios/S-901.yaml").read_text()
    assert "nothing frozen has changed" in holdout.check(root)
    with pytest.raises(SystemExit, match="already opened"):
        holdout.open_once(root, key)


@pytest.mark.parametrize("path", ["prompts/p.md", "src/appeals/baseline.py", "data/scenarios/S-901.yaml"])
def test_after_opening_ci_fails_on_any_change(repo: tuple[Path, Path], path: str) -> None:
    root, key = repo
    holdout.freeze(root)
    commit(root)
    holdout.open_once(root, key)
    (root / path).write_text("tuned")
    with pytest.raises(SystemExit):
        holdout.check(root)


def test_a_change_after_the_freeze_stops_the_opening(repo: tuple[Path, Path]) -> None:
    root, key = repo
    holdout.freeze(root)
    commit(root)
    (root / "prompts" / "p2.md").write_text("new version")
    with pytest.raises(SystemExit, match="changed since"):
        holdout.open_once(root, key)


def test_test_files_in_the_repo_before_opening_fail_ci(repo: tuple[Path, Path]) -> None:
    (repo[0] / "data/scenarios/S-901.yaml").write_text("x")
    with pytest.raises(SystemExit, match="before the split was opened"):
        holdout.check(repo[0])
