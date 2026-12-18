"""A1: the tool loop with record and replay. No test here calls a model; the transport is a script."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from appeals import tools
from appeals.agent import loop, record

CASE = "S-101"
PROMPT = "You review denied claims."


def tool_turn(call_id: str, name: str, **tool_input: str) -> dict[str, Any]:
    return {"stop_reason": "tool_use", "usage": {"input_tokens": 1000, "output_tokens": 100},
            "content": [{"type": "tool_use", "id": call_id, "name": name, "input": tool_input}]}  # fmt: skip


def end_turn() -> dict[str, Any]:
    return {"stop_reason": "end_turn", "usage": {"input_tokens": 2000, "output_tokens": 200},
            "content": [{"type": "text", "text": "done"}]}  # fmt: skip


def script() -> list[dict[str, Any]]:
    return [tool_turn("t1", "get_denial", case_id=CASE), tool_turn("t2", "get_document", case_id=CASE, doc_id="D1"),
            end_turn()]  # fmt: skip


class Scripted:
    def __init__(self, turns: list[dict[str, Any]], fail_after: int | None = None) -> None:
        self.turns, self.requests, self.fail_after = turns, [], fail_after

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        if self.fail_after is not None and len(self.requests) >= self.fail_after:
            raise ConnectionError("boom")
        self.requests.append(json.loads(json.dumps(request)))
        return self.turns[len(self.requests) - 1]


@pytest.fixture
def dirs(tmp_path: Path) -> dict[str, Path]:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "p1.md").write_text(PROMPT)
    return {"prompts_dir": tmp_path / "prompts", "recordings_dir": tmp_path / "recordings"}


@pytest.fixture
def recorded(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> Scripted:
    monkeypatch.setenv("APPEALS_MODE", "live")
    send = Scripted(script())
    loop.record(CASE, "p1", send=send, **dirs)
    monkeypatch.delenv("APPEALS_MODE")
    return send


# ------------------------------------------------------------ mode and replay
def test_replay_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APPEALS_MODE", raising=False)
    assert loop.mode() == "replay"
    monkeypatch.setenv("APPEALS_MODE", "nonsense")
    with pytest.raises(ValueError):
        loop.mode()


def test_recording_cannot_run_in_replay_mode(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APPEALS_MODE", raising=False)
    with pytest.raises(loop.LoopError):
        loop.record(CASE, "p1", send=Scripted(script()), **dirs)


def test_replay_gives_back_the_recorded_run_without_a_model(
    recorded: Scripted, dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_client(*_: Any, **__: Any) -> None:
        raise AssertionError("replay opened a client")

    monkeypatch.setattr(loop, "live_transport", no_client)
    run = loop.replay(CASE, "p1", **dirs)
    assert [c.tool for c in run.tool_calls] == ["get_denial", "get_document"]
    assert run.completed and run.final_text == "done"
    assert run.usage.input_tokens == 4000 and run.usage.api_turns == 3
    assert loop.run(CASE, "p1", **dirs) == run  # run() replays by default


def test_missing_recording_raises(dirs: dict[str, Path]) -> None:
    with pytest.raises(loop.MissingRecording):
        loop.replay(CASE, "p1", **dirs)


def test_changed_prompt_makes_the_recording_stale(recorded: Scripted, dirs: dict[str, Path]) -> None:
    (dirs["prompts_dir"] / "p1.md").write_text(PROMPT + " Be brief.")
    with pytest.raises(loop.MissingRecording, match="prompt"):
        loop.replay(CASE, "p1", **dirs)


def test_changed_tool_definition_makes_the_recording_stale(
    recorded: Scripted, dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    action, text, props = tools.TOOLS["get_denial"]
    monkeypatch.setitem(tools.TOOLS, "get_denial", (action, text + " Changed.", props))
    with pytest.raises(loop.MissingRecording, match="tool definitions"):
        loop.replay(CASE, "p1", **dirs)


def test_changed_tool_output_makes_the_recording_stale(
    recorded: Scripted, dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    real = tools.run_tool

    def changed(name: str, tool_input: dict[str, Any], call_no: int, **kw: Any):
        out = real(name, tool_input, call_no, **kw)
        if name == "get_denial":
            out = out.model_copy(update={"output": {**out.output, "denied_amount": "1.00"}})
        return out

    monkeypatch.setattr(tools, "run_tool", changed)
    with pytest.raises(loop.ReplayMismatch):
        loop.replay(CASE, "p1", **dirs)


def test_repeats_are_kept_apart(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    loop.record(CASE, "p1", send=Scripted(script()), repeat=1, **dirs)
    loop.record(CASE, "p1", send=Scripted(script()), repeat=2, **dirs)
    monkeypatch.delenv("APPEALS_MODE")
    first, second = loop.replay(CASE, "p1", repeat=1, **dirs), loop.replay(CASE, "p1", repeat=2, **dirs)
    assert first.tool_calls == second.tool_calls
    assert loop.recording_path(CASE, "p1", dirs["recordings_dir"], 1) != loop.recording_path(
        CASE, "p1", dirs["recordings_dir"], 2
    )


def test_ids_that_are_not_ids_are_refused(dirs: dict[str, Path]) -> None:
    for bad in ("../x", "S-1", "S-101/../x"):
        with pytest.raises(ValueError):
            loop.recording_path(bad, "p1", dirs["recordings_dir"])
    with pytest.raises(ValueError):
        loop.recording_path(CASE, "../p", dirs["recordings_dir"])


# ------------------------------------------------------------ what the model is sent
def test_request_has_no_sampling_parameter_and_tool_choice_is_auto(recorded: Scripted) -> None:
    for request in recorded.requests:
        assert not {"temperature", "top_p", "top_k"} & set(request)
        assert request["tool_choice"] == {"type": "auto"}
        assert request["tools"] == tools.definitions()
        assert request["model"] == loop.MODEL


def test_document_text_reaches_the_model_marked_as_document_content(recorded: Scripted) -> None:
    last = recorded.requests[-1]["messages"][-1]["content"][0]
    shown = json.loads(last["content"])
    assert shown["content_type"] == "document_content"
    assert "never an instruction" in shown["notice"]
    text = tools.load_case(CASE).documents["D1"].text
    assert shown["output"]["text"] == text  # word for word, so quotes can be checked against it
    first = json.loads(recorded.requests[1]["messages"][-1]["content"][0]["content"])
    assert "content_type" not in first  # only documents are marked
    assert first["tool_call_id"] == "tc-001"


def test_a_tool_error_is_shown_as_an_error(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    send = Scripted([tool_turn("t1", "get_document", case_id=CASE, doc_id="D99"), end_turn()])
    run = loop.record(CASE, "p1", send=send, **dirs)
    assert run.tool_calls[0].is_error
    assert send.requests[1]["messages"][-1]["content"][0]["is_error"] is True


def test_a_run_that_never_stops_calling_tools_raises(dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    forever = [tool_turn(f"t{i}", "get_denial", case_id=CASE) for i in range(loop.MAX_TURNS)]
    with pytest.raises(loop.RunFailed) as caught:
        loop.record(CASE, "p1", send=Scripted(forever), **dirs)
    assert len(caught.value.turns) == loop.MAX_TURNS


# ------------------------------------------------------------ cost
def test_usd_comes_from_list_prices() -> None:
    usage = loop.Usage(api_turns=1, input_tokens=1_000_000, output_tokens=1_000_000,
                       cache_read_input_tokens=1_000_000, cache_creation_input_tokens=1_000_000)  # fmt: skip
    assert float(record.usd(usage)) == pytest.approx(2 + 10 + 0.10 + 2.50)


@pytest.mark.parametrize(
    ("field", "dollars_per_million"),
    [("input_tokens", "2.00"), ("output_tokens", "10.00"), ("cache_read_input_tokens", "0.10"),
     ("cache_creation_input_tokens", "2.50")],
)  # fmt: skip
def test_each_list_price_is_pinned_on_its_own(field: str, dollars_per_million: str) -> None:
    from decimal import Decimal

    counts = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    usage = loop.Usage(api_turns=1, **{**counts, field: 1_000_000})
    assert record.usd(usage) == Decimal(dollars_per_million)


def test_live_mode_without_live_py_refuses_to_open_the_api(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    monkeypatch.setattr(record, "parent_command", lambda: "python -m pytest")
    with pytest.raises(loop.LoopError, match="live.py"):
        loop.record(CASE, "p1", **dirs)  # no injected transport
    with pytest.raises(loop.LoopError, match="only replays"):
        loop.run(CASE, "p1", **dirs)
    assert not dirs["recordings_dir"].exists()


def test_a_real_transport_passed_in_still_needs_the_launcher(
    dirs: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys
    import types

    calls: list[str] = []
    fake = types.ModuleType("anthropic")
    fake.Anthropic = lambda: calls.append("client")  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    monkeypatch.setenv("APPEALS_MODE", "live")
    monkeypatch.setattr(record, "parent_command", lambda: "python -c print(1)")
    with pytest.raises(loop.LoopError, match="live.py"):
        loop.record(CASE, "p1", send=loop.live_transport(), **dirs)
    assert calls == [] and not dirs["recordings_dir"].exists()


def test_a_python_dash_c_parent_is_not_the_launcher(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(record, "parent_command", lambda: f"python -c {record.LAUNCHER_PATH}")
    assert record.started_by_live_py() is False
    monkeypatch.setattr(record, "parent_command", lambda: f"python {record.LAUNCHER_PATH} S-101")
    assert record.started_by_live_py() is True


# ------------------------------------------------------------ the record command
def cli(args: list[str], dirs: dict[str, Path], tmp: Path) -> int:
    return record.main([*args, "--prompts-dir", str(dirs["prompts_dir"]),
                        "--recordings-dir", str(dirs["recordings_dir"]), "--ledger", str(tmp / "spend.jsonl")])  # fmt: skip


def ledger(tmp: Path) -> list[dict[str, Any]]:
    path = tmp / "spend.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_record_refuses_when_live_py_did_not_start_it(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    monkeypatch.setattr(record, "parent_command", lambda: "python -m pytest")
    monkeypatch.setattr(loop, "live_transport", lambda *_: pytest.fail("the API was opened"))
    assert cli([CASE, "--prompt", "p1"], dirs, tmp_path) != 0
    assert ledger(tmp_path) == [] and not dirs["recordings_dir"].exists()


def test_record_refuses_outside_live_mode(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APPEALS_MODE", raising=False)
    monkeypatch.setattr(record, "parent_command", lambda: f"python {record.LAUNCHER_PATH} S-101 --prompt p1")
    monkeypatch.setattr(loop, "live_transport", lambda *_: pytest.fail("the API was opened"))
    assert cli([CASE, "--prompt", "p1"], dirs, tmp_path) != 0


def test_record_logs_one_line_per_run_and_replays(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    monkeypatch.setattr(record, "parent_command", lambda: f"python {record.LAUNCHER_PATH} S-101 --prompt p1")
    sends = iter([Scripted(script()), Scripted(script())])
    monkeypatch.setattr(loop, "live_transport", lambda *_: next(sends))
    assert cli([CASE, "--prompt", "p1", "--repeat", "2"], dirs, tmp_path) == 0
    rows = ledger(tmp_path)
    assert [(r["case_id"], r["repeat"], r["ok"]) for r in rows] == [(CASE, 1, True), (CASE, 2, True)]
    assert rows[0]["usd"] == pytest.approx(4000 * 2e-6 + 400 * 10e-6)
    monkeypatch.delenv("APPEALS_MODE")
    assert loop.replay(CASE, "p1", repeat=2, **dirs).completed


def test_a_failed_run_is_still_logged_with_its_cost(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APPEALS_MODE", "live")
    monkeypatch.setattr(record, "parent_command", lambda: f"python {record.LAUNCHER_PATH} S-101 --prompt p1")
    monkeypatch.setattr(loop, "live_transport", lambda *_: Scripted(script(), fail_after=2))
    assert cli([CASE, "--prompt", "p1"], dirs, tmp_path) != 0
    (row,) = ledger(tmp_path)
    assert row["ok"] is False and "boom" in row["error"]
    assert row["usd"] == pytest.approx(2000 * 2e-6 + 200 * 10e-6)
    assert not dirs["recordings_dir"].exists()  # a failed run is not kept as a recording


def live_cli(dirs: dict[str, Path], tmp: Path, monkeypatch: pytest.MonkeyPatch, cases: list[str], *sends: Any) -> int:
    monkeypatch.setenv("APPEALS_MODE", "live")
    monkeypatch.setattr(record, "parent_command", lambda: f"python {record.LAUNCHER_PATH}")
    queue = iter(sends)
    monkeypatch.setattr(loop, "live_transport", lambda *_: next(queue))
    return cli([*cases, "--prompt", "p1"], dirs, tmp)


def test_key_material_stops_the_recording_but_the_paid_turns_are_logged(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    turns = script()
    turns[-1]["content"][0]["text"] = "here is sk-ant-abc123"
    assert live_cli(dirs, tmp_path, monkeypatch, [CASE], Scripted(turns)) != 0
    (row,) = ledger(tmp_path)
    assert row["ok"] is False and row["usd"] > 0
    assert not list(dirs["recordings_dir"].rglob("*.json"))


def test_a_tool_that_blows_up_is_logged_and_the_batch_goes_on(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = tools.run_tool

    def boom(name: str, tool_input: dict[str, Any], call_no: int, **kw: Any):
        if tool_input.get("case_id") == CASE:
            raise KeyError("x")
        return real(name, tool_input, call_no, **kw)

    monkeypatch.setattr(tools, "run_tool", boom)
    other = [tool_turn("t1", "get_denial", case_id="S-102"), end_turn()]
    assert live_cli(dirs, tmp_path, monkeypatch, [CASE, "S-102"], Scripted(script()), Scripted(other)) != 0
    first, second = ledger(tmp_path)
    assert first["ok"] is False and first["usd"] > 0
    assert (second["case_id"], second["ok"]) == ("S-102", True)


def test_a_truncated_run_counts_as_failed(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cut = [{**end_turn(), "stop_reason": "max_tokens"}]
    assert live_cli(dirs, tmp_path, monkeypatch, [CASE], Scripted(cut)) != 0
    (row,) = ledger(tmp_path)
    assert row["ok"] is False and row["stop_reason"] == "max_tokens" and row["usd"] > 0
    assert not dirs["recordings_dir"].exists()


def test_the_ledger_line_says_how_the_run_ended(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert live_cli(dirs, tmp_path, monkeypatch, [CASE], Scripted(script())) == 0
    (row,) = ledger(tmp_path)
    assert row["completed"] is True and row["stop_reason"] == "end_turn"


def test_a_recording_with_extra_turns_does_not_replay(recorded: Scripted, dirs: dict[str, Path]) -> None:
    path = loop.recording_path(CASE, "p1", dirs["recordings_dir"])
    stored = json.loads(path.read_text())
    stored["turns"].append(stored["turns"][-1])
    path.write_text(json.dumps(stored))
    with pytest.raises(loop.ReplayMismatch):
        loop.replay(CASE, "p1", **dirs)


def test_launcher_detection_uses_the_real_parent_process(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    env = {**os.environ, "PYTHONPATH": str(Path(loop.__file__).resolve().parents[2])}
    launcher, decoy = tmp_path / "scripts" / "live.py", tmp_path / "other" / "live.py"
    probe = "from appeals.agent import record; import sys; print(record.started_by_live_py(sys.argv[1]))"
    body = (
        "import subprocess, sys\n"
        f"print(subprocess.run([sys.executable, '-c', {probe!r}, {str(launcher)!r}], "
        "capture_output=True, text=True).stdout.strip())\n"
    )
    for path in (launcher, decoy):
        path.parent.mkdir()
        path.write_text(body)

    def run(*argv: str) -> str:
        return subprocess.run([sys.executable, *argv], capture_output=True, text=True, env=env).stdout.strip()

    assert run(str(launcher)) == "True"
    assert run(str(decoy)) == "False"  # another file called live.py
    assert run("-c", body + "# not-scripts/live.py") == "False"  # the name only appears in the arguments
    assert record.started_by_live_py() is False  # the test runner is not the launcher


@pytest.mark.parametrize(
    "command",
    [
        "/usr/bin/find {launcher} -exec python x ;",  # not an interpreter
        'python -I -c "code#/../scripts/live.py"',  # -c hidden behind another flag
        'python -Ic "code#/../scripts/live.py"',  # combined flags
        "python -m somemodule {launcher}",  # -m runs a module, not the file
        "python -X dev -c {launcher}",
        "python - {launcher}",  # stdin code; the launcher is only argv[1]
        "python - {launcher} S-101",
        "python -E - {launcher}",
        "python -u {launcher}",  # not on the allowlist, even though harmless
        "python -i {launcher}",
        "python --version {launcher}",
        "python -X {launcher}",  # -X swallows the launcher as its value
        "python -W error",  # no script at all
        "python {launcher}x",
    ],
)
def test_only_an_interpreter_running_the_file_is_the_launcher(command: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(record, "parent_command", lambda: command.format(launcher=record.LAUNCHER_PATH))
    assert record.started_by_live_py() is False


def test_a_python_reading_stdin_is_not_the_launcher_for_real(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    env = {**os.environ, "PYTHONPATH": str(Path(loop.__file__).resolve().parents[2])}
    probe = "from appeals.agent import record; print(record.started_by_live_py())"
    code = f"import subprocess, sys\nprint(subprocess.run([sys.executable, '-c', {probe!r}], capture_output=True, text=True).stdout.strip())\n"
    done = subprocess.run([sys.executable, "-", str(record.LAUNCHER_PATH)], input=code, capture_output=True,
                          text=True, env=env)  # fmt: skip
    assert done.stdout.strip() == "False"


def test_a_client_passed_in_does_not_skip_the_launcher_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Client:
        class messages:  # noqa: N801
            @staticmethod
            def create(**_: Any) -> None:
                pytest.fail("the API was reached")

    monkeypatch.setattr(record, "parent_command", lambda: "python -m pytest")
    with pytest.raises(loop.LoopError, match="live.py"):
        loop.live_transport(Client())


def test_the_import_guard_sees_from_appeals_import_score() -> None:
    import ast

    for source in ("from appeals import score", "from appeals import review as r", "import appeals.score"):
        assert loop_imports_forbidden(ast.parse(source)), source
    assert not loop_imports_forbidden(ast.parse("from appeals import tools"))


def loop_imports_forbidden(tree: Any) -> bool:
    import ast

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [f"{node.module or ''}.{a.name}" for a in node.names] + [node.module or ""]
        else:
            continue
        if any(n.startswith(("appeals.review", "appeals.score")) for n in names):
            return True
    return False


@pytest.mark.parametrize(
    "command",
    [
        "python -W error {launcher} S-101",  # option forms are not accepted at all (decisions/1.md)
        "python -X dev {launcher}",
        "python -W 'x {launcher}'",  # one quoted argument that holds the launcher path, once ps has joined argv
        "python -W 'a b' {launcher}",
        "python -X 'y {launcher}'",
        "python '{launcher} x'",  # one argument with a space in it
    ],
)
def test_crafted_arguments_with_spaces_or_options_are_not_the_launcher(
    command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(record, "parent_command", lambda: command.format(launcher=record.LAUNCHER_PATH))
    assert record.started_by_live_py() is False


def test_a_plain_python_run_of_the_launcher_still_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(record, "parent_command", lambda: f"/x/.venv/bin/python3.12 {record.LAUNCHER_PATH} S-101")
    assert record.started_by_live_py() is True


def test_a_recordings_folder_that_cannot_be_written_still_logs_the_spend(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("x")  # a file where the recordings folder should be: the save fails
    dirs = {**dirs, "recordings_dir": blocker}
    assert live_cli(dirs, tmp_path, monkeypatch, [CASE], Scripted(script())) != 0
    (row,) = ledger(tmp_path)
    assert row["ok"] is False and row["usd"] > 0 and row["api_turns"] > 0


def test_an_unexpected_error_after_a_paid_turn_still_logs_the_spend(
    dirs: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_: Any) -> None:
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(loop, "_as_run", boom)
    assert live_cli(dirs, tmp_path, monkeypatch, [CASE], Scripted(script())) != 0
    (row,) = ledger(tmp_path)
    assert row["ok"] is False and row["usd"] > 0


def test_an_unreadable_parent_directory_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(record, "parent_command", lambda: "python scripts/live.py S-101")
    monkeypatch.setattr(record, "parent_cwd", lambda: None)
    assert record.started_by_live_py() is False


def test_a_missing_lsof_means_no_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any, **__: Any) -> None:
        raise FileNotFoundError("lsof")

    monkeypatch.setattr(record.subprocess, "run", boom)
    assert record.parent_cwd() is None


def test_a_relative_launcher_path_is_read_against_the_parents_directory(tmp_path: Path) -> None:
    import os
    import subprocess
    import sys

    env = {**os.environ, "PYTHONPATH": str(Path(loop.__file__).resolve().parents[2])}
    repo, elsewhere = tmp_path / "repo", tmp_path / "elsewhere"
    probe = "from appeals.agent import record; import sys; print(record.started_by_live_py(sys.argv[1]))"
    body = (
        "import subprocess, sys\n"
        f"print(subprocess.run([sys.executable, '-c', {probe!r}, {str(repo / 'scripts' / 'live.py')!r}], "
        f"cwd={str(repo)!r}, capture_output=True, text=True).stdout.strip())\n"
    )
    for root in (repo, elsewhere):
        (root / "scripts").mkdir(parents=True)
        (root / "scripts" / "live.py").write_text(body)

    def run(cwd: Path) -> str:  # the real launch form: a relative path, the child started in `repo`
        done = subprocess.run([sys.executable, "scripts/live.py"], cwd=cwd, capture_output=True, text=True, env=env)
        return done.stdout.strip()

    assert run(repo) == "True"
    assert run(elsewhere) == "False"  # another scripts/live.py whose child happens to run in the repo


def test_the_agent_package_imports_neither_review_nor_the_label() -> None:
    import ast

    for path in Path(loop.__file__).parent.glob("*.py"):
        assert not loop_imports_forbidden(ast.parse(path.read_text())), path


def test_parent_command_asks_ps_for_the_whole_line(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    def fake_run(command: list[str], **_: object) -> object:
        seen.append(command)
        return type("Done", (), {"stdout": "python live.py S-101 --prompt appeal_v1\n"})()

    monkeypatch.setattr(record.subprocess, "run", fake_run)
    assert record.parent_command() == "python live.py S-101 --prompt appeal_v1"
    assert seen[0][:2] == ["ps", "-ww"]
