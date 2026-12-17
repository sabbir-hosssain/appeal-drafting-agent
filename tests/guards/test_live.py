"""The spend cap and the key handling of live.py. No live call is made."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("live", Path(__file__).parents[2] / "scripts" / "live.py")
assert SPEC and SPEC.loader
live = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(live)
CAPS = {"max_usd": 20, "max_runs": 260, "allowance_per_run_usd": 0.15}


def ledger(tmp_path: Path, runs: int, usd: float) -> Path:
    path = tmp_path / "spend.jsonl"
    path.write_text("".join(json.dumps({"usd": usd}) + "\n" for _ in range(runs)))
    return path


def test_a_batch_inside_both_caps_may_start(tmp_path: Path) -> None:
    assert live.allowed(20, CAPS, tmp_path / "none.jsonl") is None


def test_the_run_cap_and_the_spend_cap_each_refuse(tmp_path: Path) -> None:
    assert "cap of 260" in live.allowed(11, CAPS, ledger(tmp_path, 250, 0.01))
    assert "would pass $20" in live.allowed(10, CAPS, ledger(tmp_path, 100, 0.19))


def test_a_malformed_key_file_is_never_echoed(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY sk-ant-planted-value")
    with pytest.raises(SystemExit) as stop:
        live.read_key(env)
    assert "planted" not in str(stop.value)


def test_key_shapes_are_masked() -> None:
    assert live.KEY.sub("[key]", "bad key sk-ant-api03-abc_DEF") == "bad key [key]"


def test_a_worktree_uses_the_main_checkouts_key_file(tmp_path: Path) -> None:
    main, lane = tmp_path / "main", tmp_path / "main" / ".claude" / "worktrees" / "agent"
    git = ["git", "-c", "user.name=x", "-c", "user.email=x@example.com"]
    subprocess.run([*git, "init", "-q", str(main)], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], cwd=main, check=True)
    subprocess.run([*git, "worktree", "add", "-q", str(lane)], cwd=main, check=True, capture_output=True)
    assert live.key_file(lane).resolve() == (main / ".env").resolve()
    assert live.key_file(main).resolve() == (main / ".env").resolve()
