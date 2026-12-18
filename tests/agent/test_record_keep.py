"""A4: recording never overwrites a recording that still replays. A scripted transport; no live call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from appeals.agent import loop, record

CASE = "S-101"


class Scripted:
    def __init__(self) -> None:
        self.requests: list[Any] = []

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        self.requests.append(json.loads(json.dumps(request)))
        if len(self.requests) == 1:
            call = {"type": "tool_use", "id": "t1", "name": "get_denial", "input": {"case_id": CASE}}
            return {"stop_reason": "tool_use", "usage": {"input_tokens": 10, "output_tokens": 1}, "content": [call]}
        return {"stop_reason": "end_turn", "usage": {"input_tokens": 20, "output_tokens": 2},
                "content": [{"type": "text", "text": "done"}]}  # fmt: skip


@pytest.fixture
def dirs(tmp_path: Path) -> dict[str, Path]:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p1.md").write_text("You review denied claims.")
    return {"prompts_dir": tmp_path / "prompts", "recordings_dir": tmp_path / "recordings"}


def path(dirs: dict[str, Path], repeat: int) -> Path:
    return loop.recording_path(CASE, "p1", dirs["recordings_dir"], repeat)


def rows(tmp: Path) -> list[dict[str, Any]]:
    ledger = tmp / "spend.jsonl"
    return [json.loads(line) for line in ledger.read_text().splitlines()] if ledger.exists() else []


class Batch:
    def __init__(self, dirs: dict[str, Path], tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.dirs, self.tmp, self.sends = dirs, tmp, []
        monkeypatch.setenv("APPEALS_MODE", "live")
        monkeypatch.setattr(record, "parent_command", lambda: f"python {record.LAUNCHER_PATH}")
        monkeypatch.setattr(loop, "live_transport", self.transport)

    def transport(self, *_: Any) -> Scripted:
        self.sends.append(Scripted())
        return self.sends[-1]

    def run(self, repeat: int) -> int:
        self.sends.clear()
        args = [CASE, "--prompt", "p1", "--repeat", str(repeat), "--prompts-dir", str(self.dirs["prompts_dir"]),
                "--recordings-dir", str(self.dirs["recordings_dir"]), "--ledger", str(self.tmp / "spend.jsonl")]  # fmt: skip
        return record.main(args)

    def requested(self) -> int:
        return sum(len(s.requests) for s in self.sends)


@pytest.fixture
def batch(dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Batch:
    return Batch(dirs, tmp_path, monkeypatch)


def test_a_larger_repeat_records_only_the_missing_runs(
    batch: Batch, dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    assert batch.run(1) == 0
    first = path(dirs, 1).read_bytes()
    assert batch.run(4) == 0
    assert path(dirs, 1).read_bytes() == first
    assert len(batch.sends) == 3 and batch.requested() == 6
    assert [r["repeat"] for r in rows(tmp_path)] == [1, 2, 3, 4]
    assert "kept" in capsys.readouterr().out
    monkeypatch.delenv("APPEALS_MODE")
    for n in (1, 2, 3, 4):
        assert loop.replay(CASE, "p1", repeat=n, **dirs).completed


def test_running_it_again_sends_nothing_and_adds_no_row(batch: Batch, tmp_path: Path) -> None:
    assert batch.run(3) == 0
    before = rows(tmp_path)
    assert batch.run(3) == 0
    assert batch.requested() == 0 and rows(tmp_path) == before


def test_a_gap_is_filled_and_the_rest_is_left_alone(batch: Batch, dirs: dict[str, Path], tmp_path: Path) -> None:
    assert batch.run(3) == 0
    kept = {n: path(dirs, n).read_bytes() for n in (1, 3)}
    path(dirs, 2).unlink()
    before = len(rows(tmp_path))
    assert batch.run(3) == 0
    assert path(dirs, 2).is_file() and len(rows(tmp_path)) == before + 1 and batch.requested() == 2
    assert {n: path(dirs, n).read_bytes() for n in (1, 3)} == kept


def test_a_stale_recording_is_refused_with_nothing_sent_and_left_alone(
    batch: Batch, dirs: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert batch.run(1) == 0
    (dirs["prompts_dir"] / "p1.md").write_text("A different prompt.")
    before, count = path(dirs, 1).read_bytes(), len(rows(tmp_path))
    assert batch.run(3) != 0
    assert batch.requested() == 0 and not batch.sends
    assert path(dirs, 1).read_bytes() == before and len(rows(tmp_path)) == count
    assert not path(dirs, 2).exists()
    assert "stale" in capsys.readouterr().err


def test_an_unreadable_recording_is_refused_and_left_alone(batch: Batch, dirs: dict[str, Path], tmp_path: Path) -> None:
    path(dirs, 1).parent.mkdir(parents=True)
    path(dirs, 1).write_text("{not json")
    assert batch.run(2) != 0
    assert not batch.sends and path(dirs, 1).read_text() == "{not json" and rows(tmp_path) == []
