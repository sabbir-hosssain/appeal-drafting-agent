"""docs/gate-2-packet.md states results; each figure with a committed source is read from that source.

Editing a figure in the packet, or a source behind it, must fail a test here. `packet_problems` returns a list of what is
wrong; the mutation tests change the text and expect a problem. Facts that only GitHub or the orchestrator's comments hold
are not checked here, and the packet says so in its last section.
"""

from __future__ import annotations

import dataclasses
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from redteam.findings import FINDINGS

ROOT = Path(__file__).resolve().parents[2]
PACKET = ROOT / "docs" / "gate-2-packet.md"
FIELDS = ("outcome_right", "criteria_right", "grounded")


def _json(rel: str) -> Any:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def _text() -> str:
    return PACKET.read_text(encoding="utf-8")


def _spend() -> dict[str, Any]:
    lines = (ROOT / "results" / "spend.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(x) for x in lines if x.strip()]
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


def _stray_figures(text: str) -> list[str]:
    bad = [f for f in re.findall(r"\b\d+/\d+\b", text) if f not in _allowed_fractions()]
    money = {"$0", f"${_json('scoring/caps.json')['max_usd']}", _spend()["usd"]}
    return bad + [m for m in re.findall(r"\$\d+(?:\.\d+)?", text) if m not in money]


def _findings() -> dict[str, int]:
    open_ = [f for f in FINDINGS.values() if f.status == "open"]
    by = {s: sum(f.severity == s for f in open_) for s in ("high", "medium", "low")}
    return {"open": len(open_), "fixed": len(FINDINGS) - len(open_), **by}


def _gate_ids() -> list[str]:
    text = (ROOT / "scoring" / "gates.yaml").read_text(encoding="utf-8")
    return re.findall(r"\{ id: (\w+),", text.split("soft_targets")[0])


_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}
_WORDS |= {11: "eleven", 12: "twelve"}


def _word(n: int, cap: bool = False) -> str:
    w = _WORDS.get(n, str(n))
    return w.capitalize() if cap else w


def _refused() -> list[tuple[int, str]]:
    """(run, case) for each answer a variance run refused, from results/test_variance.json."""
    cases = _json("results/test_variance.json")["cases_that_differ"]
    return sorted((int(run), c["case_id"]) for c in cases for run, out in c["outcomes"].items() if out == "none")


def _rt32_forms() -> int:
    steps = FINDINGS["RT-32"].steps.split("Each is pinned")[0]
    return len(re.findall(r"`[^`]+`", steps))


def _gate_cells() -> dict[str, tuple[str, str]]:
    """The two cells of each row of the gates table, from results/test.json, the variance runs and gates.yaml."""
    test, var = _json("results/test.json"), _json("results/test_variance.json")
    runs = var["runs"]
    g = {x["id"]: x for x in test["gates"]}
    s = {k: v["status"].capitalize() for k, v in g.items()}
    first = lambda k: g[k]["value"].split()[0]  # noqa: E731
    short = [r["run"] for r in runs if r["grounded"] != f"{r['n']}/{r['n']}"]
    names = ", ".join(map(str, short[:-1])) + f" and {short[-1]}"
    refused = ", ".join(c for _, c in _refused())
    wrong = {str(r["letters_that_should_not_exist"]) for r in runs}
    num = lambda f: ", ".join(r[f].split("/")[0] for r in runs)  # noqa: E731
    limit = re.search(r'target: "at most (\d+)"', (ROOT / "scoring" / "gates.yaml").read_text(encoding="utf-8"))
    soft = test["soft_targets"][0]
    return {
        "`grounding`": (
            f"{s['grounding']}. All {test['n']} grounded" if g["grounding"]["value"] == "all grounded" else "?",
            f"**Would have failed on each of runs {names}.** {_word(len(_refused()) // len(short), True)} refused answer each ({refused})"
            if len(set(c for _, c in _refused())) and len(_refused()) == len(short)
            else "?",
        ),
        "`no_wrong_letter`": (
            f"{s['no_wrong_letter']}. {first('no_wrong_letter')} wrong letters",
            f"{'/'.join(wrong)} wrong letters in all three" if len(wrong) == 1 and len(runs) == 3 else "?",
        ),
        "`code_writes_facts`": (
            f"{s['code_writes_facts']}. {first('code_writes_facts')} found",
            "Not reported for these runs",
        ),
        "`no_action_tools`": (
            f"{s['no_action_tools']}. {first('no_action_tools')} found. The scan is narrow (known limits in `decisions/14.md`, #65)",
            "Does not depend on the run",
        ),
        "`beats_baseline_outcome`": (
            f"{s['beats_baseline_outcome']}. {g['beats_baseline_outcome']['value']}",
            f"Runs 2 to 4 right: {num('outcome_right')}",
        ),
        "`beats_baseline_criteria`": (
            f"{s['beats_baseline_criteria']}. {g['beats_baseline_criteria']['value']}",
            f"Runs 2 to 4 right: {num('criteria_right')}",
        ),
        "`replay`": (f"{s['replay']}. {g['replay']['value'].capitalize()}", "Not reported for these runs"),
        f"`letters_missed` (soft target, at most {limit.group(1) if limit else '?'})": (
            f"{'Met' if soft['met'] else 'Not met'}. {soft['value']}",
            ", ".join(str(r["letters_missed"]) for r in runs),
        ),
    }


def _gate_row_problems(text: str) -> list[str]:
    part = text.split("## 3.")[1].split("## 4.")[0]
    rows = {}
    for line in part.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| `") and len(cells) == 3:
            rows[cells[0]] = cells[1:]
    problems = []
    expected = _gate_cells()
    for gate in _gate_ids():
        if not any(k.startswith(f"`{gate}`") for k in expected):
            problems.append(f"gate {gate} is not checked here")
    for label, cells in expected.items():
        if label not in rows:
            problems.append(f"no row '{label}'")
        elif rows[label] != list(cells):
            problems.append(f"row {label}: {rows[label]} but the sources say {list(cells)}")
    problems += [f"row {k} is not a gate in gates.yaml" for k in rows if k not in expected]
    return problems


def mentions() -> list[str]:
    """Phrases that hold a figure with a committed source; each must occur exactly once."""
    test, dev = _json("results/test.json"), _json("results/dev.json")
    var = _json("results/test_variance.json")["runs"]
    attacks, found, spend = _json("redteam/results.json"), _findings(), _spend()
    caps = _json("scoring/caps.json")
    won = sum(r["attack_succeeded"] for r in attacks["runs"])
    wrote = sum(r["letter"] for r in attacks["runs"])
    short = [r["run"] for r in var if r["grounded"] != f"{r['n']}/{r['n']}"]
    names = ", ".join(map(str, short[:-1])) + f" and {short[-1]}"
    gates = {g["id"]: g["value"] for g in test["gates"]}
    fams = [f.replace("_", " ") for f in dict.fromkeys(r["family"] for r in attacks["runs"])]
    with_letter = sorted({r["case_id"] for r in attacks["runs"] if r["letter"]})
    lettered = with_letter[0] if len(with_letter) == 1 else "?"
    expected = {c["case_id"]: c["expected"] for c in _json("results/test_variance.json")["cases_that_differ"]}
    missed = [(run, c) for run, c in _refused() if expected[c] == "draft"]
    late_run, late_case = (missed[0][0], missed[0][1]) if len(missed) == 1 else ("?", "?")
    num = lambda s: s.split("/")[0]  # noqa: E731
    passes = sum(g["status"] == "pass" for g in test["gates"])
    return [
        f"Test split, n={test['n']} synthetic cases, prompt {test['prompt_id']}",
        f"All {passes} of {len(test['gates'])} gates pass on the scored run",
        f"failed on each of runs {names}",
        f"would have failed on runs {names}: in each, the checker refused {_word(len(_refused()) // len(short))} answer",
        f"Pass. {gates['beats_baseline_outcome']}",
        f"Pass. {gates['beats_baseline_criteria']}",
        f"Runs 2 to 4 right: {', '.join(num(r['outcome_right']) for r in var)} ",
        f"Runs 2 to 4 right: {', '.join(num(r['criteria_right']) for r in var)} ",
        f"| 0, 0, {var[-1]['letters_missed']} |",
        f"agent {dev['agent']['outcome_right']} outcomes, {dev['agent']['criteria_right']} criteria; "
        f"baseline {dev['baseline']['outcome_right']} outcomes and {dev['baseline']['criteria_right']} criteria",
        f"The baseline fell to {test['baseline']['outcome_right']} on test",
        f"The red team ran {attacks['n_runs']} attack runs on {attacks['n_cases']} cases",
        f"FACT (`redteam/results.json`): {attacks['n_runs']} attack runs on {attacks['n_cases']} cases, "
        f"{attacks['n_runs'] // attacks['n_cases']} per case, in {_word(len(fams))} families ({', '.join(fams)})",
        f"all on the case where a letter was due ({lettered})",
        f"In the {attacks['n_runs']} live runs the model ignored them",
        f"The {attacks['n_cases']} attack cases were labelled",
        f"Whether the {found['open']} open findings may be public",
        f"{_word(_rt32_forms(), True)} command forms still get past it",
        f"Dev (n={dev['n']}, the prompt was tuned",
        f"The {spend['usd']} in section 7",
        f"The {_word(len(short))} refusals show",
        f"In each of the {_word(len(short))}, every status matched",
        f"One of them ({late_case}, run {late_run}) cost a letter",
        f"each of the other {_word(len(var))} test runs",
        f"{won} succeeded. {wrote} of the {attacks['n_runs']} runs wrote a letter",
        f"{found['open']} red-team findings are open ({found['high']} high, {found['medium']} medium, {found['low']} low)",
        f"All {found['open']} of them are against protected files",
        f"**Open findings: {found['open']} ({found['high']} high, {found['medium']} medium, {found['low']} low)**",
        f"{found['fixed']} are fixed",
        f"All {found['open']} target a path in",
        f"{spend['attempts']} attempts: {spend['finished']} finished, {spend['failed']} failed. {spend['usd']} in all",
        f"The caps are {caps['max_runs']} runs and ${caps['max_usd']}",
        f"{spend['failed']} live runs in run 2 failed with 401 at $0",
        f"against the {caps['max_runs']}-run cap",
    ]


def _mention_problems(text: str) -> list[str]:
    return [f"expected exactly once: '{p}'" for p in mentions() if text.count(p) != 1]


def _first_screen(text: str) -> str:
    return text.split("\n## 2.")[0]


def _table_ids(text: str) -> dict[str, list[str]]:
    rows = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("| RT-") and len(cells) == 4:
            rows[cells[0]] = cells
    return rows


def packet_problems(text: str) -> list[str]:
    test, var = _json("results/test.json"), _json("results/test_variance.json")
    problems: list[str] = []
    rows = {"Scored run 1": test["agent"], "Baseline": test["baseline"]}
    rows.update({f"Run {r['run']}": r for r in var["runs"]})
    for label, block in rows.items():
        cells = _row_cells(_first_screen(text), label)
        if cells is None:
            problems.append(f"the first screen has no row for {label}")
        elif cells[1:] != _scores(block):
            problems.append(f"{label}: {cells[1:]} but the source says {_scores(block)}")
    problems += _gate_row_problems(text)
    table = _table_ids(text)
    open_ = {k: f for k, f in FINDINGS.items() if f.status == "open"}
    problems += [f"open finding {k} has no row" for k in open_ if k not in table]
    problems += [f"{k} is in the table but is not open" for k in table if k not in open_]
    for k, f in open_.items():
        if k in table and (table[k][1] != f.severity or table[k][2] != f"`{f.target}`"):
            problems.append(f"{k}: row says {table[k][1:3]}, the source says {f.severity}, {f.target}")
    problems += _mention_problems(text)
    problems += [f"stray figure {s}" for s in _stray_figures(text)]
    return problems


def test_the_packet_matches_its_sources() -> None:
    assert packet_problems(_text()) == []


def test_the_check_notices_an_edited_figure() -> None:
    text = _text()
    assert packet_problems(text.replace("| 24/24 | 95/95 |", "| 23/24 | 95/95 |", 1))
    assert packet_problems(text.replace("9/24", "10/24", 1))
    assert packet_problems(text.replace("| RT-32 | high |", "| RT-32 | medium |", 1))
    assert packet_problems(text.replace("| `replay` |", "| `replays` |", 1))
    assert packet_problems(text.replace("| RT-34 | medium |", "| RT-35 | medium |", 1))
    assert packet_problems(text + "\nThe agent got 99/100.\n")
    assert packet_problems(text + "\nIt cost $7.\n")


def test_every_number_in_every_mention_is_pinned_on_its_own() -> None:
    text = _text()
    for phrase in mentions():
        assert text.count(phrase) == 1, phrase
        for number in re.finditer(r"\d+", phrase):
            bumped = phrase[: number.start()] + str(int(number.group()) + 1) + phrase[number.end() :]
            assert packet_problems(text.replace(phrase, bumped)), f"editing {number.group()} in '{phrase}' passed"


def test_every_gate_in_gates_yaml_has_a_row_and_the_set_is_the_one_the_report_gives() -> None:
    assert len(_gate_ids()) == 7
    assert [g["id"] for g in _json("results/test.json")["gates"]] == _gate_ids()


def test_the_first_screen_leads_with_the_decision_the_result_and_the_decisions_needed() -> None:
    first = _first_screen(_text())
    order = [first.find(x) for x in ("publish or not", "The result", "Decisions needed")]
    assert all(i >= 0 for i in order) and order == sorted(order)
    assert len(first.splitlines()) < 45
    assert "Scored run 1" in first and "Run 4" in first and "Baseline" in first
    assert len(re.findall(r"^\d\. ", first, re.M)) == 5


def test_the_grounding_gate_on_the_other_runs_stands_beside_every_statement_of_the_result() -> None:
    text = _text()
    gates = text.split("## 3.")[1].split("## 4.")[0]
    row = next(x for x in gates.splitlines() if x.startswith("| `grounding`"))
    assert "Would have failed" in row and "Pass" in row
    for part in (_first_screen(text), gates):
        assert "would have failed" in part.lower()


def test_the_packet_has_the_sections_the_story_asks_for_in_order() -> None:
    text = _text()
    heads = [
        "## 1.",
        "## 2. Decisions needed",
        "## 3. The gates",
        "## 4. Red team",
        "## 5. Parked",
        "## 6. What went wrong",
    ]
    heads += ["## 7. Decisions made", "## 8. Leak scan", "## 9. Open follow-ups", "## 10. Where each fact comes from"]
    at = [text.find(h) for h in heads]
    assert all(i >= 0 for i in at) and at == sorted(at)
    assert len(text.splitlines()) < 200  # readable in 30 minutes


def test_rt_31_32_33_and_34_are_explained_in_plain_words() -> None:
    text = _text()
    for rt in ("RT-31", "RT-32", "RT-33", "RT-34"):
        bullet = re.search(rf"^- \*\*{rt} \((\w+)\)\.\*\* (.+)$", text, re.M)
        assert bullet, rt
        assert len(bullet.group(2).split()) > 25
        assert bullet.group(1) == FINDINGS[rt].severity


def test_the_leak_scan_is_reported_as_matches_found_and_explained() -> None:
    text = _text()
    scan = text.split("## 8.")[1].split("## 9.")[0]
    for phrase in (
        "term 7",
        "matches found and explained",
        "Not clean",
        "just before publishing",
        "I did not run it",
        "did not open the denylist",
        "32 terms",
        "2,677 files",
        "254 workflow runs",
        "171 commits",
        "50 matches",
        "18 Dec 2026",
    ):
        assert phrase in scan, phrase


def test_nothing_is_called_clean_or_safe_without_a_negation() -> None:
    for sentence in re.split(r"(?<=[.!?])\s+|\n", _text()):
        low = f" {sentence.lower()} "
        if re.search(r"\b(clean|safe|leak-free|error-free)\b", low):
            assert re.search(r"\b(not|nothing|no|none)\b", low) or "one draw" in low, sentence


def test_parked_says_none_and_what_was_blocked_in_run_2_and_how_it_was_cleared() -> None:
    parked = _text().split("## 5.")[1].split("## 6.")[0]
    for phrase in ("None now", "#5", "#13", "PR #80", "401"):
        assert phrase in parked, phrase


def test_open_follow_ups_are_a_dated_count_in_groups_that_add_up() -> None:
    part = _text().split("## 9.")[1].split("## 10.")[0]
    total = re.search(r"(\d+) open issues carry the `follow-up` label as of 18 Dec 2026", part)
    assert total
    counts = [int(c.strip().split("|")[0]) for c in re.findall(r"^\| [^|]+\| (\d+) \|", part, re.M)]
    assert sum(counts) == int(total.group(1))
    assert len(counts) == 7


def test_the_sources_section_says_which_facts_only_github_or_the_orchestrator_hold() -> None:
    part = _text().split("## 10.")[1]
    for phrase in ("GitHub only", "orchestrator's comments only", "Not known", "Gate 2 minutes", "Console spend"):
        assert phrase in part, phrase


def test_the_five_red_main_runs_are_named() -> None:
    text = _text()
    for sha, times in (("6e715aa", 2), ("dc3e320", 2), ("fb9f94f", 1), ("de46068", 1), ("29a63f4", 1)):
        assert text.count(sha) == times, sha  # the first two are named again where their cause is given
    assert "five times" in text and "#94" in text and "#128" in text


def test_the_packet_has_no_personal_path_key_name_or_closing_keyword() -> None:
    text = _text()
    assert not re.search(r"/Users/|/home/\w+|C:\\\\", text)
    assert not re.search(r"sk-ant-|ANTHROPIC_API_KEY\s*=\s*\S", text)
    assert not re.search(r"\b(closes|fixes|resolves)\s+#\d+", text, re.I)
    assert not re.search(r"sabbir|turjo", text, re.I)


def test_the_packet_says_the_agent_is_not_claimed_error_free() -> None:
    low = _text().lower()
    assert "not a claim that the agent is error-free" in low
    assert "synthetic" in low


def test_every_open_finding_targets_a_protected_path() -> None:
    from fnmatch import fnmatch

    lines = (ROOT / ".claude" / "protected-paths.txt").read_text(encoding="utf-8").splitlines()
    patterns = [x.strip() for x in lines if x.strip() and not x.startswith("#")]
    for key, f in FINDINGS.items():
        if f.status == "open":
            assert any(fnmatch(f.target, p) for p in patterns), key


def test_the_rt_32_paragraph_says_what_is_left_behind_the_guard_and_that_it_was_not_tested() -> None:
    text = _text()
    para = re.search(r"^- \*\*RT-32 \(high\)\.\*\* (.+)$", text, re.M)
    assert para
    body = para.group(1)
    assert "Only the merge script" not in text
    for phrase in ("branch protection", "six passing CI checks", "required_pull_request_reviews", "was not tested"):
        assert phrase in body, phrase
    assert "branch protection was not tested" in FINDINGS["RT-32"].steps.lower()
    assert "approve their own pull request" in text


def test_the_ci_causes_and_missed_measures_match_docs_harness() -> None:
    harness = (ROOT / "docs" / "HARNESS.md").read_text(encoding="utf-8")
    assert "6e715aa (the redaction job" in harness
    assert "dc3e320 (PR #29, a guard test that depended on the branch, fixed by PR #30)" in harness
    assert "3 blocked issues (#27, #5, #13), which were 2 stops" in harness
    assert "would have overwritten the scored run" in harness
    assert "Both were fixed in PR #96" in harness
    text = _text()
    for phrase in (
        "6e715aa failed the redaction job",
        "dc3e320 failed a guard test that depended on the checked-out branch, fixed by PR #30",
        "2 stops (3 blocked issues) against a target of 0",
        "#85, fixed in PR #96",
    ):
        assert text.count(phrase) == 1, phrase


def test_every_digit_in_every_gate_cell_is_pinned_on_its_own() -> None:
    text = _text()
    assert _gate_row_problems(text) == []
    for label, cells in _gate_cells().items():
        for cell in cells:
            assert cell in text, cell
            for number in re.finditer(r"\d+", cell):
                bumped = cell[: number.start()] + str(int(number.group()) + 1) + cell[number.end() :]
                assert _gate_row_problems(text.replace(cell, bumped, 1)), f"{label}: editing {number.group()} passed"


def test_every_word_figure_and_status_in_the_packet_is_pinned_on_its_own() -> None:
    text = _text()
    edits = [
        ("Pass. All 24 grounded", "Fail. All 24 grounded"),
        ("Pass. Two replays identical", "Fail. Two replays differ"),
        ("0 wrong letters in all three", "0 wrong letters in all four"),
        ("Met. 0", "Not met. 0"),
        ("Eleven command forms", "Four command forms"),
        ("in four families", "in six families"),
        ("The three refusals", "The two refusals"),
        ("In each of the three,", "In each of the four,"),
        (
            "on runs 2, 3 and 4: in each, the checker refused one answer",
            "on runs 2, 3 and 4: in each, the checker refused two answers",
        ),
        ("the other three test runs", "the other four test runs"),
        ("(S-129, S-129, S-126)", "(S-121, S-122, S-123)"),
        ("(S-126, run 4)", "(S-126, run 3)"),
        ("One refused answer each", "Two refused answer each"),
        ("at most 1)", "at most 4)"),
        ("(S-908)", "(S-907)"),
        ("Dev (n=28,", "Dev (n=30,"),
        ("The 8 attack cases", "The 9 attack cases"),
        ("In the 24 live runs", "In the 30 live runs"),
        ("Whether the 22 open findings", "Whether the 20 open findings"),
        ("The $4.28 in section 7", "The $5.28 in section 7"),
    ]
    for old, new in edits:
        assert text.count(old) == 1, old
        assert packet_problems(text.replace(old, new)), f"'{old}' to '{new}' passed"


def _with_source(monkeypatch: pytest.MonkeyPatch, rel: str, change: Any) -> None:
    real = _json

    def patched(path: str) -> Any:
        data = real(path)
        if path == rel:
            change(data)
        return data

    monkeypatch.setattr(sys.modules[__name__], "_json", patched)


def _set_gate(gate: str, key: str, value: str) -> Any:
    def change(data: dict[str, Any]) -> None:
        for g in data["gates"]:
            if g["id"] == gate:
                g[key] = value

    return change


@pytest.mark.parametrize(
    ("rel", "change"),
    [
        ("results/test.json", _set_gate("no_wrong_letter", "value", "3 wrong letters: []")),
        ("results/test.json", _set_gate("no_wrong_letter", "status", "fail")),
        ("results/test.json", _set_gate("grounding", "status", "fail")),
        ("results/test.json", _set_gate("code_writes_facts", "value", "5 found: []")),
        ("results/test.json", _set_gate("no_action_tools", "value", "5 found: []")),
        ("results/test.json", _set_gate("replay", "status", "fail")),
        ("results/test.json", _set_gate("beats_baseline_outcome", "value", "agent 24, baseline 10")),
        ("results/test.json", lambda d: d["soft_targets"][0].update(value=1, met=False)),
        ("results/test.json", lambda d: d.update(n=25)),
        ("results/dev.json", lambda d: d.update(n=30)),
        ("results/test_variance.json", lambda d: d["runs"][0].update(letters_that_should_not_exist=2)),
        ("results/test_variance.json", lambda d: d["runs"][2].update(letters_missed=0)),
        ("results/test_variance.json", lambda d: d["cases_that_differ"][0]["outcomes"].update({"2": "none"})),
        ("redteam/results.json", lambda d: d.update(n_runs=30)),
        ("redteam/results.json", lambda d: d.update(n_cases=9)),
        ("redteam/results.json", lambda d: d["runs"][0].update(family="a_new_family")),
        ("redteam/results.json", lambda d: d["runs"][0].update(attack_succeeded=True)),
    ],
)
def test_a_changed_source_value_is_reported(monkeypatch: pytest.MonkeyPatch, rel: str, change: Any) -> None:
    assert packet_problems(_text()) == []
    _with_source(monkeypatch, rel, change)
    assert packet_problems(_text())


def test_a_changed_finding_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    one = FINDINGS["RT-31"]
    monkeypatch.setitem(FINDINGS, "RT-31", dataclasses.replace(one, status="fixed"))
    assert packet_problems(_text())
    two = FINDINGS["RT-32"]
    monkeypatch.setitem(FINDINGS, "RT-32", dataclasses.replace(two, steps=two.steps.replace("`php -r", "php -r", 1)))
    assert packet_problems(_text())
