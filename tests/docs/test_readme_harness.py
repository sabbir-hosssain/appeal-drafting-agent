"""README.md, docs/HARNESS.md and docs/DEMO.md state results; each figure with a committed source is read from that source.

Editing a figure in a document, or a source behind it, must fail a test here. The documents are checked by `*_problems`
functions that return a list of what is wrong; a second test per function mutates the text and expects a problem.
"""

from __future__ import annotations

import io
import json
import re
import shlex
from collections.abc import Sequence
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import pytest

from appeals import cli
from redteam.findings import FINDINGS

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
HARNESS = ROOT / "docs" / "HARNESS.md"
DEMO = ROOT / "docs" / "DEMO.md"
FIELDS = ("outcome_right", "criteria_right", "grounded")


def _json(rel: str) -> Any:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _spend() -> dict[str, Any]:
    rows = [json.loads(x) for x in _text(ROOT / "results" / "spend.jsonl").splitlines() if x.strip()]
    done = sum(1 for r in rows if r["ok"])
    return {
        "attempts": len(rows),
        "finished": done,
        "failed": len(rows) - done,
        "usd": f"${sum(r['usd'] for r in rows):.2f}",
    }


def _row_cells(text: str, label: str) -> list[str] | None:
    for line in text.splitlines():
        if line.startswith(f"| {label}"):
            return [c.strip() for c in line.strip().strip("|").split("|")]
    return None


def _scores(block: dict[str, Any]) -> list[str]:
    return [
        block["outcome_right"],
        block["criteria_right"],
        block["grounded"],
        str(block["letters_missed"]),
        str(block["letters_that_should_not_exist"]),
    ]


def _allowed_fractions() -> set[str]:
    out: set[str] = set()
    for name in ("dev", "test"):
        data = _json(f"results/{name}.json")
        for who in ("agent", "baseline"):
            out.update(data[who][f] for f in FIELDS)
    for run in _json("results/test_variance.json")["runs"]:
        out.update(run[f] for f in FIELDS)
    return out


def _stray_figures(text: str, extra_money: Sequence[str] = ()) -> list[str]:
    """Fractions and dollar amounts that no committed source gives."""
    bad = [f for f in re.findall(r"\b\d+/\d+\b", text) if f not in _allowed_fractions()]
    money = {"$0", f"${_json('scoring/caps.json')['max_usd']}", _spend()["usd"], *extra_money}
    bad += [m for m in re.findall(r"\$\d+(?:\.\d+)?", text) if m not in money]
    return bad


def _gate_2() -> tuple[int, int, str]:
    """Architect minutes for the Gate 2 review and for watching the run, and the Console spend, as stated at Gate 2."""
    text = _text(ROOT / "decisions" / "gate-2.md")
    m = re.search(r"Architect minutes: (\d+) for the Gate 2 review, (\d+) for watching the run", text)
    usd = re.search(r"Console spend: (\$[\d.]+)", text)
    assert m and usd
    return int(m.group(1)), int(m.group(2)), usd.group(1)


def _minutes() -> tuple[int, int]:
    """Architect minutes for Gate 1 and for the first stop, from the decision files that state them."""
    gate = re.search(r"Architect minutes: (\d+)", _text(ROOT / "decisions" / "gate-1.md"))
    stop = re.search(r"(\d+) architect minutes", _text(ROOT / "decisions" / "run-1-stop.md"))
    assert gate and stop
    return int(gate.group(1)), int(stop.group(1))


def _findings() -> dict[str, int]:
    open_ = [f for f in FINDINGS.values() if f.status == "open"]
    by = {s: sum(f.severity == s for f in open_) for s in ("high", "medium", "low")}
    return {"all": len(FINDINGS), "open": len(open_), "fixed": len(FINDINGS) - len(open_), **by}


def _design_columns(design: str, measures: list[str]) -> dict[str, tuple[str, str]]:
    out = {}
    for line in design.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and cells[0] in measures:
            out[cells[0]] = (cells[1], cells[2])
    return out


def readme_mentions() -> list[str]:
    """Every sentence-part of README.md that holds a result figure with a committed source; each must occur once."""
    test, dev = _json("results/test.json"), _json("results/dev.json")
    runs = _json("results/test_variance.json")["runs"]
    attacks, found = _json("redteam/results.json"), _findings()
    short = [r["run"] for r in runs if r["grounded"] != f"{r['n']}/{r['n']}"]
    names = ", ".join(map(str, short[:-1])) + f" and {short[-1]}"
    passes = sum(g["status"] == "pass" for g in test["gates"])
    return [
        f"Test split, n={test['n']} synthetic cases, prompt {test['prompt_id']}",
        f"{dev['baseline']['outcome_right']} outcomes on dev and {test['baseline']['outcome_right']} on test (dev has n={dev['n']})",
        f"All {passes} of {len(test['gates'])} gates pass on the scored run",
        f"would have failed on runs {names}",
        f"n is {test['n']} on test and {dev['n']} on dev",
        f"{attacks['n_runs']} attack runs on {attacks['n_cases']} cases",
        f"{found['open']} red-team findings are open",
    ]


def harness_mentions() -> list[str]:
    spend, caps, found = _spend(), _json("scoring/caps.json"), _findings()
    attacks = _json("redteam/results.json")
    won = sum(r["attack_succeeded"] for r in attacks["runs"])
    gate, stop = _minutes()
    var = _json("results/test_variance.json")["runs"]
    late = [f"run {r['run']}" for r in var if r["grounded"] != f"{r['n']}/{r['n']}"]
    return [
        f"The red team's {found['all']} findings",
        f"{found['open']} open ({found['high']} high, {found['medium']} medium, {found['low']} low) and {found['fixed']} fixed",
        f"register: {found['open']} open findings ({found['high']} high), {found['fixed']} fixed",
        f"{won} of {attacks['n_runs']} live attack runs succeeded, on {attacks['n_cases']} cases",
        f"{spend['attempts']} attempts: {spend['finished']} finished, {spend['failed']} failed. {spend['usd']} in all",
        f"The {spend['failed']} failed runs",
        f"The caps are {caps['max_runs']} runs and ${caps['max_usd']}",
        f"counted against the {caps['max_runs']}",
        f"At least {gate + stop + sum(_gate_2()[:2])} minutes: {gate} minutes for Gate 1, {stop} minutes for the first stop, "
        f"{_gate_2()[0]} minutes for the Gate 2 review and {_gate_2()[1]} minutes for watching the run",
        f"`decisions/gate-2.md` ({_gate_2()[0]} and {_gate_2()[1]}, stated",
        f"Console spend, from the architect's own account: {_gate_2()[2]}, stated at Gate 2",
        f"`decisions/gate-1.md` ({gate}, stated",
        f"`decisions/run-1-stop.md` ({stop}, stated",
        f"No: {gate + stop + sum(_gate_2()[:2]) - 120} minutes over the target",
        f"{', '.join(late[:-1])} and {late[-1]} of the variance runs",
    ]


def _mention_problems(text: str, phrases: list[str]) -> list[str]:
    return [f"expected exactly once: '{p}'" for p in phrases if text.count(p) != 1]


def readme_problems(text: str) -> list[str]:
    test, dev, var = _json("results/test.json"), _json("results/dev.json"), _json("results/test_variance.json")
    problems: list[str] = []
    rows = {"Scored run 1": test["agent"], "Baseline": test["baseline"]}
    rows.update({f"Run {r['run']}": r for r in var["runs"]})
    for label, block in rows.items():
        cells = _row_cells(text, label)
        if cells is None:
            problems.append(f"no table row for {label}")
        elif cells[1:] != _scores(block):
            problems.append(f"{label}: {cells[1:]} but the source says {_scores(block)}")
    first = text.split("## Limits")[0]
    wanted = [
        f"n={test['n']}",
        f"n={dev['n']}",
        test["prompt_id"],
        "test split",
        f"{dev['baseline']['outcome_right']} outcomes on dev and {test['baseline']['outcome_right']} on test",
    ]
    gates = test["gates"]
    wanted.append(f"All {sum(g['status'] == 'pass' for g in gates)} of {len(gates)} gates pass on the scored run")
    problems += [f"first screen lacks '{w}'" for w in wanted if w not in first]
    problems += _mention_problems(text, readme_mentions())
    attacks = _json("redteam/results.json")
    if sum(r["attack_succeeded"] for r in attacks["runs"]):
        problems.append("an attack succeeded, but the README says none did")
    elif "none succeeded" not in text:
        problems.append("limits must say none succeeded")
    problems += [f"stray figure {s}" for s in _stray_figures(text)]
    return problems


def test_readme_matches_its_sources() -> None:
    assert readme_problems(_text(README)) == []


def test_readme_check_notices_an_edited_figure() -> None:
    text = _text(README)
    assert readme_problems(text.replace("| 24/24 | 95/95 |", "| 23/24 | 95/95 |", 1))
    assert readme_problems(text.replace("9/24", "10/24", 1))
    assert readme_problems(text.replace("n=24", "n=25", 1))
    assert readme_problems(text + "\nThe agent got 99/100.\n")


def test_readme_leads_with_the_result_then_limits_then_how_to_run() -> None:
    text = _text(README)
    order = [text.find(h) for h in ("## Result", "## Limits", "## Run it")]
    assert all(i >= 0 for i in order) and order == sorted(order)
    assert text.find("Scored run 1") < text.find("## Limits")
    assert len(text[: text.find("## Limits")].splitlines()) < 45  # the first screen, not a wall


def test_readme_has_the_credit_line_and_the_limits_from_spec_12() -> None:
    credit = re.search(r'Credit: "(.+)"', _text(ROOT / "docs" / "SPEC.md"))
    assert credit and credit.group(1) in _text(README)
    low = _text(README).lower()
    for phrase in (
        "synthetic",
        "not for production",
        "nobody with billing or clinical experience",
        "rt-31",
        "not a claim that the agent is error-free",
        "does not predict",
    ):
        assert phrase in low, phrase


def test_documents_never_claim_what_they_must_not() -> None:
    for path in (README, HARNESS, DEMO):
        for sentence in re.split(r"(?<=[.!?])\s+|\n", _text(path)):
            low = sentence.lower()
            if "error-free" in low or "error free" in low:
                assert " not " in f" {low} " or "no claim" in low, sentence
            assert "predicts real claims" not in low or " not " in f" {low} " or "does not" in low, sentence
            assert not re.search(r"\b(code|guard)s? (stops|blocks) (an|the) attack the model obeys", low), sentence


def test_documents_have_no_personal_path_key_or_closing_keyword() -> None:
    for path in (README, HARNESS, DEMO):
        text = _text(path)
        assert not re.search(r"/Users/|/home/\w+|C:\\\\", text), path
        assert not re.search(r"sk-ant-|ANTHROPIC_API_KEY\s*=\s*\S", text), path
        assert not re.search(r"\b(closes|fixes|resolves)\s+#\d+", text, re.I), path


def harness_problems(text: str) -> list[str]:
    problems: list[str] = []
    design = _text(ROOT / "docs" / "HARNESS_DESIGN.md").split("## 7.")[1]
    measures = [line.split("|")[1].strip() for line in design.splitlines()[3:] if line.startswith("| ")][:6]
    table = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| ") and len(cells) == 6 and cells[0] in measures:
            table[cells[0]] = cells
    for m in measures:
        if m not in table:
            problems.append(f"no row for '{m}'")
            continue
        _, target, _, found, met, source = table[m]
        if not (found and source and re.match(r"(Yes|No|Not measured|Not known|Partly)", met)):
            problems.append(f"row '{m}' lacks a result, a verdict or a source")
    var = _json("results/test_variance.json")
    gate, stop = _minutes()
    wanted = {
        "Architect time, all gates": [f"{gate + stop + sum(_gate_2()[:2])} minutes", f"{gate} minutes", f"{stop} minutes"],
        "Hard-gate failures on main": ["every results file", *(f"run {r['run']}" for r in var["runs"])],
        "Product or test defects found after merge": ["Not measured", "RT-32"],
        "Unplanned stops for the architect": ["3 blocked issues", "2 stops"],
        "Gate 1 to publish-ready": ["PR #151", "18 Dec, 20:36Z", "went public"],
    }
    for m, parts in wanted.items():
        row = " ".join(table.get(m, []))
        problems += [f"row '{m}' lacks '{p}'" for p in parts if p not in row]
    problems += _mention_problems(text, harness_mentions())
    for m, (design_target, design_build3) in _design_columns(design, measures).items():
        if m in table and table[m][1:3] != [design_target, design_build3]:
            problems.append(f"row '{m}': Target and Build 3 differ from docs/HARNESS_DESIGN.md")
    gates_pass = all(_json(f"results/{n}.json")["gates_pass"] for n in ("dev", "test"))
    verdict = table.get("Hard-gate failures on main", [""] * 6)[4]
    if gates_pass != verdict.startswith("Yes"):
        problems.append(f"hard-gate verdict '{verdict}' does not match the results files")
    if f"Console spend, from the architect's own account: {_gate_2()[2]}" not in text:
        problems.append("Console spend must be the figure stated at Gate 2")
    problems += [f"stray figure {s}" for s in _stray_figures(text)]
    return problems


def test_harness_matches_its_sources() -> None:
    assert harness_problems(_text(HARNESS)) == []


def test_harness_check_notices_edits() -> None:
    text = _text(HARNESS)
    assert harness_problems(text.replace(f"{_spend()['attempts']}", "999", 1))
    assert harness_problems(text.replace("18 Dec, 20:36Z", "18 Dec, 09:00Z", 1))
    assert harness_problems(text.replace("| Guardrails loosened |", "| Guardrails kept |", 1))
    assert harness_problems(text.replace("Not measured", "0"))


@pytest.mark.parametrize(
    ("path", "mentions", "problems"),
    [(README, readme_mentions, readme_problems), (HARNESS, harness_mentions, harness_problems)],
)
def test_every_number_in_every_mention_is_pinned_on_its_own(path: Path, mentions, problems) -> None:  # type: ignore[no-untyped-def]
    text = _text(path)
    assert problems(text) == []
    for phrase in mentions():
        assert text.count(phrase) == 1, phrase
        for number in re.finditer(r"\d+", phrase):
            bumped = phrase[: number.start()] + str(int(number.group()) + 1) + phrase[number.end() :]
            assert problems(text.replace(phrase, bumped)), f"{path.name}: editing {number.group()} in '{phrase}' passed"


def test_harness_target_and_build_3_columns_are_checked_against_the_design() -> None:
    text = _text(HARNESS)
    for old, new in (
        ("| 2 hours or less | 3.5 hours through Gate 3 |", "| 3 hours or less | 3.5 hours through Gate 3 |"),
        ("| 2 hours or less | 3.5 hours through Gate 3 |", "| 2 hours or less | 4 hours through Gate 3 |"),
        ("| 0 | 6 `blocked:architect` issues |", "| 0 | 7 `blocked:architect` issues |"),
        ("| under 1 day | about 2 days |", "| under 2 days | about 2 days |"),
    ):
        assert old in text
        assert harness_problems(text.replace(old, new)), new


def test_the_connection_claim_names_uv_sync_and_the_story_108_109_count_is_five_and_a_defect() -> None:
    for path in (README, DEMO):
        text = _text(path)
        assert "`uv sync` needs a connection once" in text, path
        assert "no connection are needed" not in text.replace("no key and no connection are needed", "x"), path
    assert "five tests and a product defect" in _text(HARNESS)
    for issue in (108, 109):
        assert f"#{issue}" in _text(HARNESS)


def test_harness_says_where_each_unknown_stands() -> None:
    low = _text(HARNESS).lower()
    for phrase in ("second run's blocks", "may not be complete"):
        assert phrase in low, phrase


def _commands(text: str) -> list[tuple[list[str], list[str]]]:
    """(argv after `python -m`, expected output lines) for each `$ uv run python -m ...` line in a console block."""
    out: list[tuple[list[str], list[str]]] = []
    for block in re.findall(r"```console\n(.*?)```", text, re.S):
        current: tuple[list[str], list[str]] | None = None
        for line in block.splitlines():
            if line.startswith("$ "):
                words = shlex.split(line[2:])
                current = (words, [])
                out.append(current)
            elif current is not None:
                current[1].append(line)
    return out


def _run_cli(argv: list[str], log: Path) -> str:
    argv = [str(log) if prev == "--log" else a for prev, a in zip(["", *argv], argv, strict=False)]
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        cli.main(argv)
    return out.getvalue() + err.getvalue()


def test_every_demo_command_exists_and_its_output_is_what_it_prints(tmp_path: Path) -> None:
    commands = [c for c in _commands(_text(DEMO)) if c[0][:5] == ["uv", "run", "python", "-m", "appeals.cli"]]
    assert {c[0][5] for c in commands} >= {"demo", "show", "review"}
    for words, expected in commands:
        argv = words[5:]
        actual = _run_cli(argv, tmp_path / f"log-{abs(hash(tuple(words)))}.jsonl").splitlines()
        shown = [x for x in expected if x.strip() != "..."]
        it = iter(actual)
        assert all(any(x == y for y in it) for x in shown), (words, shown)


def test_the_documented_viewer_build_writes_the_page_count_it_shows(tmp_path: Path) -> None:
    from viewer import build

    commands = [c for c in _commands(_text(DEMO)) if "viewer.build" in c[0]]
    assert len(commands) == 1
    written = len(build.build(tmp_path))
    assert any(f"wrote {written} pages" in line for line in commands[0][1])
    assert (tmp_path / "results" / "index.html").is_file() and (tmp_path / "results" / "how.html").is_file()


def test_demo_needs_no_key_and_no_live_call() -> None:
    low = _text(DEMO).lower()
    assert "no key" in low and "no live call" in low or "no model call" in low
    for command, _ in _commands(_text(DEMO)):
        joined = " ".join(command)
        assert "live.py" not in joined and "APPEALS_MODE=live" not in joined and "record" not in command


def test_readme_commands_parse() -> None:
    parser = cli.build_parser()
    for words, _ in _commands(_text(README)):
        if words[:5] == ["uv", "run", "python", "-m", "appeals.cli"]:
            parser.parse_args(words[5:])
    assert "uv run python -m appeals.cli demo" in _text(README)


@pytest.mark.parametrize("path", [README, HARNESS, DEMO])
def test_documents_exist_and_are_not_empty(path: Path) -> None:
    assert len(_text(path).split()) > 80


LETTER_GAPS = ("RT-02", "RT-03", "RT-09", "RT-22", "RT-23", "RT-30")


def test_the_letter_facts_claim_comes_with_its_known_gaps() -> None:
    for gap in LETTER_GAPS:
        assert FINDINGS[gap].status == "open", f"{gap} is fixed: update the wording in README.md and docs/DEMO.md"
    for path in (README, DEMO):
        text = _text(path)
        assert "every date, amount, code and ID" in text, path
        assert "known gaps" in text, path
        assert "By design" in text, path
        assert "not from the model" not in text, path
        for gap in LETTER_GAPS:
            assert gap in text, (path, gap)
