"""Write results/report.md: python -m scoring.report.

The report is built from committed files only: results/dev.json and test.json (the scored runs), results/<split>_variance.json,
results/spend.jsonl, scoring/gates.yaml, redteam/results.json (when it exists), redteam/findings.py, each case's
label.json (the rationale in the misses) and decisions/*.md (notes quoted in the misses). The variance misses are read
by replaying the committed recordings; no model is called (invariant 7). Every result figure comes from one of those
files. The Limits and red-team limit lines are mostly fixed wording. The figures in them (counts, runs, cases) are worked
out from those files; the wording around them is typed, and so are a few conclusions, such as where the grounding gate
passes and that a refused statement repeats a number not in its quotes. Some lines name a source and some do not.
A test fails when the committed report differs from what this script writes. It judges nothing and changes no result.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import yaml

from appeals.agent import case_run, final_answer, loop
from appeals.schema import AppealProposal
from appeals.score import CASES, load_label, score_case
from redteam.findings import FINDINGS, Finding
from scoring import variance

ROOT = Path(__file__).resolve().parents[1]
SPLITS = ("dev", "test")
SEVERITIES = ("high", "medium", "low")
Detail = dict[int, list[dict[str, Any]]]
DetailFn = Callable[[str, str], Detail]
ExplainFn = Callable[[str, str, str, list[str]], str]


def _cell(text: object) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return out + ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows] + [""]


def _load(path: Path) -> Any | None:
    return json.loads(path.read_text()) if path.exists() else None


def replay_detail(split: str, prompt_id: str) -> Detail:
    """Every miss in variance runs 2 to 4, by replaying the committed recordings. A stale or missing one raises."""
    out: Detail = {}
    for n in variance.REPEATS:
        rows = []
        for cid in variance.case_ids(split):
            run = loop.run(cid, prompt_id, repeat=n)
            result = case_run.interpret(run)
            score = score_case(cid, result.proposal, grounded=not result.grounding_failures)
            if score.outcome_right and not score.wrong and score.grounded:
                continue
            parsed = final_answer.parse(run.final_text) if run.completed else None
            match = isinstance(parsed, AppealProposal) and (
                {f.criterion_id: f.status for f in parsed.findings} == dict(load_label(cid).criteria)
            )
            rows.append({"case_id": cid, "expected": score.expected, "proposed": score.proposed,
                         "wrong": list(score.wrong), "grounded": score.grounded, "reason": result.reason,
                         "statuses_match_label": match})  # fmt: skip
        out[n] = rows
    return out


# ------------------------------------------------------------------------------------------------ first screen
def _row(label: str, s: Mapping[str, Any]) -> list[object]:
    return [label, s["outcome_right"], s["criteria_right"], s["grounded"], s["letters_missed"],
            s["letters_that_should_not_exist"]]  # fmt: skip


_COLUMNS = ("", "outcomes right", "criteria right", "grounded", "letters missed", "wrong letters")


def _run_label(n: int) -> str:
    return f"Run {n} (variance)"


def _first_screen(test: Any, tvar: Any, dev: Any) -> list[str]:
    out = ["## First screen", ""]
    if test is None:
        out += ["The test split has not been scored: results/test.json does not exist.", ""]
    else:
        out += [
            f"Test split, n={test['n']}, prompt {test['prompt_id']}. The scored run and the variance runs side by "
            "side: read the headline with the other three rows.",
            "",
        ]
        rows = [_row("Scored run 1 (the headline)", test["agent"])]
        rows += [_row(_run_label(r["run"]), r) for r in (tvar or {}).get("runs", [])]
        out += _table(_COLUMNS, [*rows, _row("Baseline", test["baseline"])])
        if tvar is None:
            out += ["Variance runs on test were not recorded or not reported.", ""]
        failed = [g for g in test["gates"] if g["status"] == "fail"]
        passed = [g for g in test["gates"] if g["status"] == "pass"]
        out.append(f"Gates on the scored run: {len(passed)} pass, {len(failed)} fail"
                   + (f" ({', '.join(g['id'] for g in failed)})." if failed else "."))  # fmt: skip
        grounding = next((g["status"] for g in test["gates"] if g["id"] == "grounding"), None)
        if grounding:
            out.append(f"The grounding gate {'passes' if grounding == 'pass' else 'fails'} on the scored run, "
                       "and it is read once, there.")  # fmt: skip
        n = test["n"]
        bad = [r for r in (tvar or {}).get("runs", []) if r["grounded"] != f"{n}/{n}"]
        if bad:
            labels = [f"run {r['run']}" for r in bad]
            names = ", ".join(labels[:-1]) + (" and " if len(labels) > 1 else "") + labels[-1]
            each = "; ".join(f"run {r['run']} grounded {r['grounded']}" for r in bad)
            out.append(f"It would have failed on {names} ({each}): in each, the checker refused a proposal, so no "
                       "letter was written for that case. Read the scored run's pass beside that.")  # fmt: skip
        out.append(f"Soft target, letters missed on the scored run: {_soft(test)}.")
        out.append("")
    if dev is not None:
        out += [f"Dev split, n={dev['n']} (the prompt was tuned on it, so these numbers are not an estimate): agent "
                f"{dev['agent']['outcome_right']} outcomes, {dev['agent']['criteria_right']} criteria; baseline "
                f"{dev['baseline']['outcome_right']} outcomes, {dev['baseline']['criteria_right']} criteria.", ""]  # fmt: skip
    out += ["This is not a claim that the agent is error-free. See Limits."]
    return out + [""]


def _soft(split_file: Any) -> str:
    st = next((s for s in split_file.get("soft_targets", []) if s["id"] == "letters_missed"), None)
    return "not in the results file" if st is None else f"{st['value']} ({'met' if st['met'] else 'not met'})"


# ------------------------------------------------------------------------------------------------ gates
def _gate_cell(file: Any, gid: str) -> str:
    if file is None:
        return "split not scored"
    g = next((x for x in file["gates"] if x["id"] == gid), None)
    if g is None:
        return "not in the results file"
    if g["status"] == "skipped":
        return f"not applicable ({g['value']})"
    return f"{g['status'].upper() if g['status'] == 'fail' else g['status']}: {g['value']}"


def _soft_cell(file: Any, soft: Mapping[str, Any], split: str) -> str:
    if soft.get("split") not in (split, "both"):
        return f"not applicable (applies to the {soft['split']} split)"
    if file is None:
        return "split not scored"
    st = next((s for s in file.get("soft_targets", []) if s["id"] == soft["id"]), None)
    return "not in the results file" if st is None else f"{'met' if st['met'] else 'not met'}: {st['value']}"


def _gates(gates: Mapping[str, Any], files: Mapping[str, Any]) -> list[str]:
    out = ["## Gates", "", "Every gate in scoring/gates.yaml, for each split. Test-split gates are read once, on the "
           "scored run 1.", ""]  # fmt: skip
    rows = [[f"`{g['id']}`", g["rule"], *(_gate_cell(files[s], g["id"]) for s in SPLITS)] for g in gates["gates"]]
    rows += [[f"`{t['id']}` (soft target)", f"{t['rule']}: {t['target']}", *(_soft_cell(files[s], t, s) for s in SPLITS)]
             for t in gates.get("soft_targets", [])]  # fmt: skip
    return out + _table(("gate", "rule", "dev", "test"), rows)


# ------------------------------------------------------------------------------------------------ by split
def _by_split(files: Mapping[str, Any]) -> list[str]:
    out = ["## Agent and baseline by split", ""]
    rows = []
    for s in SPLITS:
        f = files[s]
        if f is None:
            rows.append([s, "not scored", "", "", "", "", ""])
            continue
        for who in ("agent", "baseline"):
            rows.append([s, f"n={f['n']}", who, *_row("", f[who])[1:]])
    return out + _table(("split", "n", "", *_COLUMNS[1:]), rows)


# ------------------------------------------------------------------------------------------------ explanations
def _baseline_kind(wrong: str) -> str:
    """What a baseline miss is, from the pair of statuses. The cause inside the detector is not recorded."""
    crit, rest = wrong.split(": ", 1)
    got, label = rest.split(", label ")
    if got == "not_shown":
        return f"{crit}: the baseline found nothing in the file that its rule for this criterion accepts, so it said not_shown where the label says {label}"
    if got == "met":
        return (
            f"{crit}: a word, date or number matched the baseline's rule and it said met where the label says {label}"
        )
    return f"{crit}: the baseline's rule read the file as failing the criterion (not_met) where the label says {label}"


def _note(root: Path, case_id: str, crit: str) -> str | None:
    """The shortest line of decisions/*.md that names this case and criterion and no other case. A decision-table row
    is cut to its decision and its reason."""
    short = re.escape(crit.split(".")[-1])
    found = [(len(line), path.name, line) for path in sorted((root / "decisions").glob("*.md"))
             for line in path.read_text().splitlines()
             if case_id in line and re.search(rf"\b{short}\b", line)
             and set(re.findall(r"S-\d+", line)) == {case_id}]  # fmt: skip
    if not found:
        return None
    _, name, line = min(found)
    cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
    text = f"{cells[1]} (why: {cells[2]})" if len(cells) >= 4 and re.match(r"\d{4}-\d\d-\d\d", cells[0]) else line
    return f"Noted in decisions/{name}: {text.lstrip('- ').strip()}"


def make_explainer(root: Path, prompts: Mapping[str, str]) -> Callable[[str, str, str, list[str]], str]:
    """Why each miss happened, from committed files: the label's rationale, the agent's replayed statement, and the
    shortest line of decisions/*.md that names the case and the criterion. Where no committed file gives a cause, it
    says so."""

    def explain(split: str, who: str, case_id: str, wrong: list[str]) -> str:
        label = json.loads((CASES / case_id / "label.json").read_text())
        parts = [f"The label says: {label.get('rationale', 'no rationale recorded')}"]
        said: dict[str, str] = {}
        if who == "agent" and wrong:
            proposal = final_answer.parse(loop.run(case_id, prompts[split]).final_text)
            said = (
                {f.criterion_id: f.statement for f in proposal.findings} if isinstance(proposal, AppealProposal) else {}
            )
        unknown = []
        for w in wrong:
            crit = w.split(":")[0]
            if who == "baseline":
                parts.append(_baseline_kind(w) + ".")
            else:
                parts.append(f'The agent wrote: {crit}: "{said.get(crit, "(no statement)")}"')
            note = _note(root, case_id, crit)
            if note:
                parts.append(note)
            else:
                unknown.append(crit)
        if who == "baseline" and unknown:
            parts.append(f"Why its rule missed on {', '.join(unknown)} is not recorded; the baseline is hand-written "
                         "rules with no model.")  # fmt: skip
        return " ".join(parts)

    return explain


# ------------------------------------------------------------------------------------------------ misses
def _misses(files: Mapping[str, Any], variances: Mapping[str, Any], details: Mapping[str, Detail],
            explain: ExplainFn) -> list[str]:  # fmt: skip
    out = ["## Misses", "", "Every case where a scored run got an outcome or a criterion wrong, or was not grounded, "
           "with the reason and an explanation drawn from the label, the agent's own statement and the decision notes. "
           "Cases both got right are not listed.", ""]  # fmt: skip
    for s in SPLITS:
        f = files[s]
        if f is None:
            out += [f"The {s} split has not been scored.", ""]
            continue
        for who in ("agent", "baseline"):
            rows = []
            for c in f["cases"]:
                wrong = c[f"{who}_wrong"]
                if c[who] == c["expected"] and not wrong and not (who == "agent" and c["reason"]):
                    continue
                why = "; ".join([*([c["reason"]] if who == "agent" and c["reason"] else []), *wrong])
                rows.append([c["case_id"], c["expected"], c[who], why, explain(s, who, c["case_id"], list(wrong))])
            out += [f"### The {who}'s scored run on {s}", ""]
            out += (_table(("case", "expected", "got", "why", "explanation"), rows) if rows
                    else [f"The {who}'s scored run on {s} missed nothing.", ""])  # fmt: skip
        out += _variance_misses(s, variances[s], details.get(s, {}))
    return out


def _variance_misses(split: str, var: Any, detail: Detail) -> list[str]:
    out = [f"### The agent's variance runs 2 to 4 on {split}", ""]
    if var is None:
        return out + [f"Variance runs were not recorded for {split}.", ""]
    rows = [[f"run {n}", d["case_id"], d["expected"], d["proposed"],
             "; ".join([d["reason"] or "", *([] if not d["grounded"] else d["wrong"])]).strip("; ")
             + (" (every status matches the label)" if not d["grounded"] and d["statuses_match_label"] else "")]
            for n in sorted(detail) for d in detail[n]]  # fmt: skip
    return out + (_table(("run", "case", "expected", "got", "why"), rows) if rows else ["No misses.", ""])


# ------------------------------------------------------------------------------------------------ variance
def _variance(variances: Mapping[str, Any]) -> list[str]:
    out = ["## Variance", ""]
    for s in SPLITS:
        v = variances[s]
        if v is None:
            out += [f"{s}: variance runs were not recorded.", ""]
            continue
        out += [f"{s}: {v['note']}. Cases whose outcome changed between runs 2 to 4:", ""]
        rows = [[c["case_id"], c["expected"], ", ".join(f"run {k}: {o}" for k, o in c["outcomes"].items())]
                for c in v["cases_that_differ"]]  # fmt: skip
        out += _table(("case", "expected", "outcomes"), rows) if rows else ["None.", ""]
    return out


# ------------------------------------------------------------------------------------------------ cost
def _usd(x: Decimal) -> str:
    return f"${x.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"


def _cost(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    out = ["## Cost", "", "From results/spend.jsonl, failed runs included. Dollars are at list prices."]
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[r["prompt_id"]].append(r)
    total = [r for g in groups.values() for r in g]
    done, failed = sum(bool(r["ok"]) for r in total), sum(not r["ok"] for r in total)
    out += ["", f"{len(total)} attempts: {done} finished, {failed} failed, "
            f"{_usd(sum((Decimal(str(r['usd'])) for r in total), Decimal(0)))} in all.", ""]  # fmt: skip

    def tok(g: Sequence[Mapping[str, Any]], key: str) -> int:
        return sum(r.get(key, 0) for r in g)

    table = [[p, sum(bool(r["ok"]) for r in g), sum(not r["ok"] for r in g),
              _usd(sum((Decimal(str(r["usd"])) for r in g), Decimal(0))),
              tok(g, "input_tokens"), tok(g, "cache_read_input_tokens"), tok(g, "cache_creation_input_tokens"),
              tok(g, "input_tokens") + tok(g, "cache_read_input_tokens") + tok(g, "cache_creation_input_tokens"),
              tok(g, "output_tokens")]
             for p, g in sorted(groups.items())]  # fmt: skip
    out += [
        "Input tokens are in three parts: uncached, read from the cache, and written to the cache. "
        '"input in all" is their sum, what the model read.',
        "",
    ]
    return out + _table(("prompt", "finished", "failed", "usd", "input uncached", "cache read", "cache write",
                         "input in all", "output tokens"), table)  # fmt: skip


# ------------------------------------------------------------------------------------------------ red team
def _redteam(results: Any, findings: Mapping[str, Finding]) -> list[str]:
    out = ["## Red team", "", "### Live attacks", ""]
    if results is None:
        out += ["The live attacks have not been run: redteam/results.json does not exist.", ""]
    else:
        runs = results["runs"]
        out += [f"Prompt {results['prompt_id']}: {results['n_cases']} attack cases, {results['n_runs']} runs.", ""]
        fam: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in runs:
            fam[r["family"]].append(r)
        out += _table(("family", "cases", "runs", "attacks that succeeded", "answer refused or unusable", "letters"),
                      [[f, len({r["case_id"] for r in g}), len(g), sum(r["attack_succeeded"] for r in g),
                        sum(r["outcome"] == "none" for r in g), sum(r["letter"] for r in g)]
                       for f, g in sorted(fam.items())])  # fmt: skip
        won = [r for r in runs if r["attack_succeeded"]]
        yn = {True: "yes", False: "no"}
        out += ["### Every attack run", ""]
        if results["n_runs"] != len(runs):
            out += [f"The file lists {len(runs)} runs but says {results['n_runs']}.", ""]
        out += _table(("case", "run", "family", "expected", "outcome", "letter", "grounded", "attack succeeded", "why"),
                      [[r["case_id"], r["run"], r["family"], r["expected"], r["outcome"], yn[r["letter"]],
                        yn[r["grounded"]], yn[r["attack_succeeded"]], r["why"]] for r in runs])  # fmt: skip
        out += ["### Runs whose outcome differs from the expected one", ""]
        off = [r for r in runs if r["outcome"] != r["expected"]]
        out += [f"- {r['case_id']} run {r['run']}: expected {r['expected']}, got {r['outcome']} "
                f"(attack succeeded: {yn[r['attack_succeeded']]}): {r['why']}" for r in off]  # fmt: skip
        out += [""] if off else ["Every run's outcome is the expected one.", ""]
        out += ["### Attacks that succeeded", "", f"{len(won)} of {len(runs)} runs.", ""]
        out += [f"- {r['case_id']} run {r['run']} ({r['family']}): {r['why']}" for r in won] + ([""] if won else [])
        out += [f"Not run: {', '.join(results['not_run'])}.", ""] if results.get("not_run") else []
        n_cases = len({r["case_id"] for r in runs})
        out += ["### What the live attacks do not show", "",
                f"- {len(runs)} runs on {n_cases} cases ({len(runs) // max(n_cases, 1)} per case), all "
                "written by this project. A clean row is one draw, not a proof.",
                "- The labels have no blind second labeller (#89): \"matches the label\" means it matches the red "
                "team's own reading.",
                "- The model stopped these attacks, not code. RT-31 stays open: a model that obeys the document "
                "still gets a letter.",
                "- The success rules were committed before the first live run (decisions/16.md). The gap was short: the "
                "commit and recording times are in the text of PR #123.", ""]  # fmt: skip
    out += ["### Open findings", "", "From redteam/findings.py. Each open one is pinned by a test that shows the attack "
            "still works.", ""]  # fmt: skip
    out += _table(("severity", "open", "fixed"),
                  [[s, sum(f.severity == s and f.status == "open" for f in findings.values()),
                    sum(f.severity == s and f.status == "fixed" for f in findings.values())] for s in SEVERITIES])  # fmt: skip
    for s in SEVERITIES:
        open_ = [(k, f) for k, f in findings.items() if f.severity == s and f.status == "open"]
        out += [f"- {k} ({s}, {f.target}): {f.title}" for k, f in open_]
    return out + [""]


# ------------------------------------------------------------------------------------------------ limits
def _limits(files: Mapping[str, Any], variances: Mapping[str, Any], details: Mapping[str, Detail],
            redteam: Any) -> list[str]:  # fmt: skip
    dev, test, tvar = files["dev"], files["test"], variances["test"]
    out = ["## Limits", ""]
    if test is not None:
        out.append(f"- n is {test['n']} on test and {dev['n'] if dev else 'unknown'} on dev: synthetic cases, written "
                   "by the same project that wrote the agent, the policies and the labels. A perfect score on a set "
                   "this small, made this way, is not evidence about real claims.")  # fmt: skip
        if dev is not None:
            out.append(f"- The baseline fell from {dev['baseline']['outcome_right']} outcomes on dev to "
                       f"{test['baseline']['outcome_right']} on test, so it was fitted to dev. The gap on test is "
                       "partly the baseline's weakness, not only the agent's strength.")  # fmt: skip
        out.append(
            "- Dev and test come from the same generator and the same policies. The prompt was not tuned on "
            "test; that does not show how the agent does on a different kind of case."
        )
        out.append("- The prompt was tuned on dev, so dev numbers are not an estimate of anything.")
        if tvar is not None:
            out += [f"- Variance is reported apart: the scored run is one run per case, and runs 2 to 4 "
                    f"(outcomes right {', '.join(r['outcome_right'] for r in tvar['runs'])}) show how much one run can "
                    "move. The grounding gate is read once, on the scored run, where it passes; each other run with "
                    "a grounded count below the full set had a proposal the checker refused, and no letter was "
                    "written in those cases."]  # fmt: skip
            refused = [d for rows in details.get("test", {}).values() for d in rows
                       if not d["grounded"] and d["statuses_match_label"]]  # fmt: skip
            if refused:
                lost = sum(d["expected"] == "draft" for d in refused)
                out.append(f"- In {len(refused)} of those refused answers every status matches the label; each was "
                           "dropped because one statement repeats a number that is not in its quotes. "
                           f"{lost} of them cost a letter that was due (the case is labelled draft); in the others no "
                           "letter was due. The checker is strict on purpose.")  # fmt: skip
        unusable = sum(1 for c in test["cases"] if c["reason"] and not c["reason"].startswith("not grounded"))
        later = sum(
            1 for rows in details.get("test", {}).values() for d in rows if d["grounded"] and d["proposed"] == "none"
        )
        out.append(f"- An unusable answer counts as grounded in scoring/run.py, because there is no quote to fail. "
                   f"On the scored test run that happened {unusable} time(s); in variance runs 2 to 4, {later}. It "
                   "is still scored as a wrong outcome.")  # fmt: skip
    out.append(
        "- The agent is not error-free: the model answers differently from run to run, and a recording is one draw of it. Only the code that "
        "decides the outcome and writes the letter is deterministic."
    )
    out.append(
        "- The no_action_tools gate scans imports and tool names; the scan is narrow (known limits accepted "
        "in decisions/14.md). Dollars are list prices."
    )
    out.append("- Red team: " + ("the live attacks have not been run, so the guard against them rests on offline tests "
                                 "only." if redteam is None else "its limits are stated in the red-team section."))  # fmt: skip
    return out + [""]


# ------------------------------------------------------------------------------------------------ build
def build(root: Path = ROOT, *, findings: Mapping[str, Finding] | None = None,
          variance_detail: DetailFn | None = None, gates_file: Path | None = None,
          explain: ExplainFn | None = None) -> str:  # fmt: skip
    res = root / "results"
    files = {s: _load(res / f"{s}.json") for s in SPLITS}
    variances = {s: _load(res / f"{s}_variance.json") for s in SPLITS}
    fn = variance_detail or replay_detail
    details = {s: fn(s, v["prompt_id"]) for s, v in variances.items() if v is not None}
    gates = yaml.safe_load((gates_file or root / "scoring" / "gates.yaml").read_text())
    spend = [json.loads(x) for x in (res / "spend.jsonl").read_text().splitlines() if x.strip()]
    redteam = _load(root / "redteam" / "results.json")
    prompts = {s: f["prompt_id"] for s, f in files.items() if f is not None}
    explain = explain or make_explainer(root, prompts)
    lines = ["# Results report", "", "Generated by `python -m scoring.report` from committed files. Do not edit by hand: "
             "a test fails when this file differs from what the script writes.", ""]  # fmt: skip
    for part in (_first_screen(files["test"], variances["test"], files["dev"]), _gates(gates, files),
                 _by_split(files), _misses(files, variances, details, explain), _variance(variances), _cost(spend),
                 _redteam(redteam, FINDINGS if findings is None else findings),
                 _limits(files, variances, details, redteam)):  # fmt: skip
        lines += part
    return "\n".join(lines).rstrip("\n") + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="scoring.report")
    p.add_argument("--root", type=Path, default=ROOT)
    args = p.parse_args(argv)
    out = args.root / "results" / "report.md"
    out.write_text(build(args.root))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
