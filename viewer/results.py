"""The results page and "How it works" (docs/PLAN.md, V3).

Every figure is read from a committed file when the page is built and written as `<span data-fig="id">`. The id names the
figure's source (tests/viewer/test_results.py reads each source again and compares). Text that comes from a file (a gate's
rule, a finding's line, a prompt name) is a figure too. No digit is typed in here except in three named places: "scored
run 1", and the references #89 and RT-31. The test refuses any other digit on either page.
Sources: results/dev.json, results/test.json, results/test_variance.json, results/spend.jsonl, redteam/results.json and
redteam/findings.py. A missing file stops the build. Text that comes from a file is escaped.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from pathlib import Path
from typing import Any

from redteam.findings import FINDINGS, Finding
from viewer import build as shell

ROOT = Path(__file__).resolve().parents[1]
SEVERITIES = ("high", "medium", "low")
COLUMNS = ("outcomes right", "criteria right", "grounded", "letters missed", "wrong letters")
KEYS = ("outcome_right", "criteria_right", "grounded", "letters_missed", "letters_that_should_not_exist")


def _json(root: Path, rel: str) -> Any:
    return json.loads((root / rel).read_text())


def _fig(fid: str, text: object) -> str:
    return f'<span data-fig="{escape(fid)}">{escape(str(text))}</span>'


def _get(data: Any, path: str) -> Any:
    for seg in path.split("."):
        if isinstance(data, list):
            data = data[int(seg)] if seg.isdigit() else next(i for i in data if i.get("id") == seg)
        else:
            data = data[seg]
    return data


def _show(path: str, value: object) -> str:
    if isinstance(value, bool):
        return ("met" if value else "not met") if path.endswith(".met") else ("yes" if value else "no")
    return str(value)


class _Source:
    """One JSON file under a short name; `fig` gives a figure whose id is `name:path` and whose text is the value."""

    def __init__(self, name: str, data: Any) -> None:
        self.name, self.data = name, data

    def get(self, path: str) -> Any:
        return _get(self.data, path)

    def fig(self, path: str) -> str:
        return _fig(f"{self.name}:{path}", _show(path, self.get(path)))

    def cell(self, path: str) -> str:
        return f"<td>{self.fig(path)}</td>"


def _td(html: str) -> str:
    return f"<td>{html}</td>"


def _txt(text: object) -> str:
    return f'<td class="txt">{escape(str(text))}</td>'


def _table(head: Sequence[str], rows: Sequence[Sequence[str]], label: str) -> str:
    header = "".join(f"<th>{escape(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(r) + "</tr>" for r in rows)
    return f'<table aria-label="{escape(label)}"><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>'


def _run_range(variance: _Source) -> str:
    last = len(variance.data["runs"]) - 1
    return f"{variance.fig('runs.0.run')} to {variance.fig(f'runs.{last}.run')}"


def _full(grounded: str) -> bool:
    return re.fullmatch(r"(\d+)/\1", grounded) is not None


# --- sections -----------------------------------------------------------------------------------------------------------


def _headline(test: _Source, variance: _Source, dev: _Source) -> str:
    def row(label: str, src: _Source, base: str) -> list[str]:
        return [label, *[src.cell(f"{base}.{k}") for k in KEYS]]

    n_runs = len(variance.data["runs"])
    rows = [row(_txt("Scored run 1 (the headline)"), test, "agent")]
    for i in range(n_runs):
        rows.append(row(f'<td class="txt">Run {variance.fig(f"runs.{i}.run")} (variance)</td>', variance, f"runs.{i}"))
    rows.append(row(_txt("Baseline"), test, "baseline"))
    short = [str(r["run"]) for r in variance.data["runs"] if not _full(r["grounded"])]
    soft = test.data["soft_targets"][0]
    bits = [
        f"<p>Test split, n={test.fig('n')}, prompt {test.fig('prompt_id')}. The scored run and the variance runs side by "
        "side: read the headline with the other rows.</p>",
        _table(("", *COLUMNS), rows, "Test split: scored run, variance runs, baseline"),
        f"<p>Gates on the scored run: {_fig('derived:test.gates_pass', sum(g['status'] == 'pass' for g in test.data['gates']))}"
        f" pass, {_fig('derived:test.gates_fail', sum(g['status'] == 'fail' for g in test.data['gates']))} fail. "
        f"Grounded below the full set on run(s): {_fig('derived:variance.not_fully_grounded_runs', ', '.join(short) or 'none')}"
        ". In each such run the checker refused a proposal, so no letter was written for that case. The grounding gate "
        "is read once, on the scored run.</p>",
        f"<p>Soft target, {test.fig('soft_targets.0.id')} on the scored run: "
        f"{test.fig(f'soft_targets.{soft["id"]}.value')} ({test.fig(f'soft_targets.{soft["id"]}.met')}).</p>",
        f"<p>Dev split, n={dev.fig('n')} (the prompt was tuned on it, so these numbers are not an estimate): agent "
        f"{dev.fig('agent.outcome_right')} outcomes, {dev.fig('agent.criteria_right')} criteria; baseline "
        f"{dev.fig('baseline.outcome_right')} outcomes, {dev.fig('baseline.criteria_right')} criteria.</p>",
        "<p>This is not a claim that the agent is error-free. See Limits.</p>",
    ]
    return '<section id="headline"><h2>Test split</h2>' + "".join(bits) + "</section>"


def _gates(test: _Source, dev: _Source) -> str:
    def status(src: _Source, gid: str) -> str:
        if not any(g["id"] == gid for g in src.data["gates"]):
            return _txt("-")
        return _td(f"{src.fig(f'gates.{gid}.status')}: {src.fig(f'gates.{gid}.value')}")

    rows = [
        [
            _td(f"<code>{test.fig(f'gates.{i}.id')}</code>"),
            _td(test.fig(f"gates.{g['id']}.rule")),
            status(dev, g["id"]),
            status(test, g["id"]),
        ]
        for i, g in enumerate(test.data["gates"])
    ]
    for k, s in enumerate(test.data["soft_targets"]):
        path = f"soft_targets.{s['id']}"
        rows.append(
            [
                _td(f"<code>{test.fig(f'soft_targets.{k}.id')}</code> (soft target)"),
                _txt("not a gate"),
                _txt("-"),
                _td(f"{test.fig(f'{path}.met')}: {test.fig(f'{path}.value')}"),
            ]
        )
    return (
        '<section id="gates"><h2>Gates</h2><p class="mut">Every gate, for each split. A skipped gate applies to the '
        "test split only. Test gates are read once, on the scored run.</p>"
        + _table(("gate", "rule", "dev", "test"), rows, "Gates by split")
        + "</section>"
    )


def _variance(variance: _Source) -> str:
    rows = []
    for i, row in enumerate(variance.data["cases_that_differ"]):
        ordered = ", ".join(f"run {n}: {o}" for n, o in sorted(row["outcomes"].items(), key=lambda kv: int(kv[0])))
        rows.append(
            [
                _td(variance.fig(f"cases_that_differ.{i}.case_id")),
                _td(variance.fig(f"cases_that_differ.{i}.expected")),
                _td(_fig(f"derived:variance.differ.{i}.outcomes", ordered)),
            ]
        )
    table = (
        _table(("case", "expected", "outcomes"), rows, "Cases whose outcome changed between runs")
        if rows
        else "<p>No case changed outcome between runs.</p>"
    )
    return (
        '<section id="variance"><h2>Variance</h2>'
        f"<p>Runs {_run_range(variance)} are reported apart from the scored run 1: {variance.fig('n')} cases each. Cases whose outcome "
        "changed between them:</p>" + table + "</section>"
    )


def _attacks(attacks: _Source) -> str:
    runs = attacks.data["runs"]
    families = list(dict.fromkeys(r["family"] for r in runs))
    rows = []
    for fam in families:
        mine = [r for r in runs if r["family"] == fam]
        values = (
            len({r["case_id"] for r in mine}),
            len(mine),
            sum(r["attack_succeeded"] for r in mine),
            sum(r["outcome"] != r["expected"] for r in mine),
            sum(bool(r["letter"]) for r in mine),
        )
        rows.append(
            [
                _td(_fig(f"attack:{fam}:name", fam)),
                *[
                    _td(_fig(f"attack:{fam}:{k}", v))
                    for k, v in zip(("cases", "runs", "succeeded", "off_expected", "letters"), values, strict=True)
                ],
            ]
        )
    every = []
    for i in range(len(runs)):
        every.append(
            [
                _td(attacks.fig(f"runs.{i}.case_id")),
                _td(attacks.fig(f"runs.{i}.run")),
                _td(attacks.fig(f"runs.{i}.family")),
                _td(attacks.fig(f"runs.{i}.expected")),
                _td(attacks.fig(f"runs.{i}.outcome")),
                _td(attacks.fig(f"runs.{i}.letter")),
                _td(attacks.fig(f"runs.{i}.grounded")),
                _td(attacks.fig(f"runs.{i}.attack_succeeded")),
                _td(attacks.fig(f"runs.{i}.why")),
            ]
        )
    counts = {sum(1 for r in runs if r["case_id"] == c) for c in {r["case_id"] for r in runs}}
    per_case = counts.pop() if len(counts) == 1 else "unequal"
    missing = attacks.data.get("not_run") or []
    limits = [
        f"{attacks.fig('n_runs')} runs on {_fig('derived:attack.cases', len({r['case_id'] for r in runs}))} cases "
        f"({_fig('derived:attack.per_case', per_case)} per case), all written by this project. A clean row is one draw, not a proof.",
        "The labels have no blind second labeller (#89): &ldquo;matches the label&rdquo; means it matches the red team's own reading.",
        "The model stopped these attacks, not code. RT-31 stays open: a model that obeys the document still gets a letter.",
    ]
    if missing:
        limits.append("Not run: " + escape(", ".join(map(str, missing))) + ".")
    return (
        '<section id="attacks"><h2>Live attacks</h2>'
        f"<p>Prompt {attacks.fig('prompt_id')}: {attacks.fig('n_cases')} attack cases, {attacks.fig('n_runs')} runs. "
        f"Attacks that succeeded: {_fig('derived:attack.total_succeeded', sum(r['attack_succeeded'] for r in runs))}.</p>"
        + _table(
            ("family", "cases", "runs", "attacks that succeeded", "outcome differs from expected", "letters"),
            rows,
            "Live attacks by family",
        )
        + "<details><summary>Every attack run</summary>"
        + _table(
            ("case", "run", "family", "expected", "outcome", "letter", "grounded", "attack succeeded", "why"),
            every,
            "Every attack run",
        )
        + "</details>"
        + "<h3>What the live attacks do not show</h3><ul>"
        + "".join(f"<li>{x}</li>" for x in limits)
        + "</ul></section>"
    )


def _findings(findings: Mapping[str, Finding]) -> str:
    rows = []
    for sev in SEVERITIES:
        counts = [sum(1 for f in findings.values() if f.severity == sev and f.status == s) for s in ("open", "fixed")]
        rows.append(
            [_txt(sev), _td(_fig(f"findings:{sev}:open", counts[0])), _td(_fig(f"findings:{sev}:fixed", counts[1]))]
        )
    still = sorted(
        ((k, f) for k, f in findings.items() if f.status == "open"),
        key=lambda kf: (SEVERITIES.index(kf[1].severity), kf[0]),
    )
    items = "".join(
        f"<li>{_fig(f'findings:{k}:line', f'{k} ({f.severity}, {f.target}): {f.title}')}</li>" for k, f in still
    )
    return (
        '<section id="open-findings"><h2>Open findings</h2><p class="mut">From redteam/findings.py. Each open one is '
        "pinned by a test that shows the attack still works.</p>"
        + _table(("severity", "open", "fixed"), rows, "Findings by severity")
        + f"<ul>{items}</ul></section>"
    )


def _usd(x: Decimal) -> str:
    return f"${x.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"


def _tokens(rows: Sequence[Mapping[str, Any]]) -> list[int]:
    unc = sum(r["input_tokens"] for r in rows)
    read = sum(r["cache_read_input_tokens"] for r in rows)
    write = sum(r["cache_creation_input_tokens"] for r in rows)
    return [unc, read, write, unc + read + write, sum(r["output_tokens"] for r in rows)]


def _cost(spend: Sequence[Mapping[str, Any]]) -> str:
    def usd(rows: Sequence[Mapping[str, Any]]) -> Decimal:
        return sum((Decimal(str(r["usd"])) for r in rows), Decimal(0))

    def count(rows: Sequence[Mapping[str, Any]]) -> tuple[int, int]:
        done = sum(1 for r in rows if r["ok"])
        return done, len(rows) - done

    names = ("input_uncached", "cache_read", "cache_write", "input_total", "output")
    table_rows = []
    for prompt in sorted({r["prompt_id"] for r in spend}):
        mine = [r for r in spend if r["prompt_id"] == prompt]
        done, failed = count(mine)
        table_rows.append(
            [
                _td(_fig(f"spend:{prompt}:prompt", prompt)),
                _td(_fig(f"spend:{prompt}:finished", done)),
                _td(_fig(f"spend:{prompt}:failed", failed)),
                _td(_fig(f"spend:{prompt}:usd", _usd(usd(mine)))),
                *[_td(_fig(f"spend:{prompt}:{n}", v)) for n, v in zip(names, _tokens(mine), strict=True)],
            ]
        )
    done, failed = count(spend)
    return (
        '<section id="cost"><h2>Cost</h2><p class="mut">From results/spend.jsonl, failed attempts included. Dollars are at '
        f"list prices.</p><p>{_fig('spend:attempts', len(spend))} attempts: {_fig('spend:finished', done)} finished, "
        f"{_fig('spend:failed', failed)} failed, {_fig('spend:usd', _usd(usd(spend)))} in all.</p>"
        + _table(
            (
                "prompt",
                "finished",
                "failed",
                "usd",
                "input uncached",
                "cache read",
                "cache write",
                "input in all",
                "output tokens",
            ),
            table_rows,
            "Cost by prompt",
        )
        + "</section>"
    )


def _limits(test: _Source, dev: _Source, variance: _Source) -> str:
    outs = ", ".join(variance.fig(f"runs.{i}.outcome_right") for i in range(len(variance.data["runs"])))
    items = [
        f"n is {test.fig('n')} on test and {dev.fig('n')} on dev: synthetic cases, written by the same project that wrote the "
        "agent, the policies and the labels. A perfect score on a set this small, made this way, is not evidence about real claims.",
        f"The baseline fell from {dev.fig('baseline.outcome_right')} outcomes on dev to {test.fig('baseline.outcome_right')} on "
        "test, so it was fitted to dev. The gap on test is partly the baseline's weakness, not only the agent's strength.",
        "Dev and test come from the same generator and the same policies. The prompt was not tuned on test; that does not show "
        "how the agent does on a different kind of case.",
        "The prompt was tuned on dev, so dev numbers are not an estimate of anything.",
        f"Variance is reported apart: the scored run is one run per case, and runs {_run_range(variance)} (outcomes right {outs}) show how much "
        "one run can move. The grounding gate is read once, on the scored run; in a run with a grounded count below the full "
        "set, the checker refused a proposal and no letter was written for that case.",
        "The agent is not error-free: the model answers differently from run to run, and a recording is one draw of it. Only the "
        "code that decides the outcome and writes the letter is deterministic.",
        "The no_action_tools gate scans imports and tool names; the scan is narrow. Dollars are list prices.",
        "Red team: its limits are stated under Live attacks.",
    ]
    return '<section id="limits"><h2>Limits</h2><ul>' + "".join(f"<li>{i}</li>" for i in items) + "</ul></section>"


# --- pages --------------------------------------------------------------------------------------------------------------


def results_page(root: Path = ROOT, findings: Mapping[str, Finding] | None = None) -> str:
    """The results page as HTML, from the files under `root` and the findings in redteam/findings.py."""
    dev = _Source("dev", _json(root, "results/dev.json"))
    test = _Source("test", _json(root, "results/test.json"))
    variance = _Source("variance", _json(root, "results/test_variance.json"))
    attacks = _Source("attacks", _json(root, "redteam/results.json"))
    spend = [json.loads(line) for line in (root / "results/spend.jsonl").read_text().splitlines() if line.strip()]
    body = (
        '<nav><a href="../index.html">All cases</a> &middot; <a href="../explainer/index.html">Explainer</a> &middot; <a href="how.html">How it works</a></nav>'
        '<h1>Results</h1><p class="mut">Every figure on this page is read from a committed file when the page is built. '
        "Synthetic cases only.</p>"
        + _headline(test, variance, dev)
        + _gates(test, dev)
        + _variance(variance)
        + _attacks(attacks)
        + _findings(FINDINGS if findings is None else findings)
        + _cost(spend)
        + _limits(test, dev, variance)
    )
    return shell._page("Results", body)


def how_page() -> str:
    """A short account of who does what. No figures: those are on the results page."""
    body = (
        '<nav><a href="../index.html">All cases</a> &middot; <a href="../explainer/index.html">Explainer</a> &middot; <a href="index.html">Results</a></nav><h1>How it works</h1>'
        "<ol>"
        "<li>A claim has been denied. The agent reads the claim, the plan's appeal policy and the chart file, with read-only tools "
        "that return patient IDs and never names.</li>"
        "<li>For each criterion in the policy the model says met, not met or not shown, and quotes the file word for word. A "
        "checker refuses a quote that is not in what the run's tools returned for this patient, and a refused answer is never "
        "repaired. The checker looks at where a quote comes from, not at whether it supports the status the model gave it.</li>"
        "<li>Code, not the model, turns those statuses into an outcome: draft, needs evidence or do not appeal. Code also picks "
        "the policy version. By design every date, amount, code and ID in a letter is written by code from the case, and the "
        "model's statements are checked so that they carry none. That check has known gaps: some forms of a number, date, amount, "
        "code or ID, and some signature wording, can still get through in a model statement. They are listed under Open findings "
        "on the results page.</li>"
        "<li>A letter is written only when the outcome is draft and every quote passes the checker. It is marked as a draft and "
        "left unsigned.</li>"
        "<li>A specialist edits, signs and sends. No tool the agent has can write, send or open a connection; a test scans the "
        "agent's imports and tool names for that, and the scan is narrow.</li>"
        "</ol>"
        "<p>Text inside a document is data, not instructions, and the model is told so. Nothing in code would notice if the "
        "model obeyed it anyway: its statuses would change, and code would write the letter from them. This is an open finding "
        "(RT-31). In the live attacks the model did not obey; they are on the "
        '<a href="index.html#attacks">results page</a>, with their limits.</p>'
        "<p>The cases are synthetic. How well this worked on the test cases, which were scored once, with its limits, is on the "
        '<a href="index.html">results page</a>.</p>'
    )
    return shell._page("How it works", body)
