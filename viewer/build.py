"""Build the static viewer: an index, one page per case, a results page and "How it works" (docs/PLAN.md, V1 to V3).

Plain HTML and one inline stylesheet. No script, no outside address, no patient names (the tools give IDs only and this
module never reads a name field). Every piece of document text is escaped. Dev cases only: the test split was opened once,
after the freeze, and scored; its cases get no page here (a named test case is refused). Its scores are on the results page.

    uv run python -m viewer.build [out_dir] [case ids...]
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Sequence
from html import escape
from pathlib import Path

from appeals import baseline
from appeals.agent import case_run, loop
from appeals.decide import decide
from appeals.grounding import check
from appeals.letter import NoLetter, render
from appeals.schema import AppealProposal, Decision, Finding, Label
from appeals.score import load_label
from appeals.tools import CASES, Case, load_case
from sandbox.schema import ToolCallRecord

DEFAULT_PROMPT = "appeal_v2"
DEFAULT_OUT = Path(__file__).resolve().parent / "dist"
CSS = """
:root{color-scheme:light dark;--bg:#fbfbf8;--fg:#1d1f23;--mut:#5b616b;--line:#d7d9de;--card:#fff;--mark:#ffe58a;
--ok:#14683a;--bad:#a3281f;--warn:#8a5a00;--link:#0b4fb3}
@media (prefers-color-scheme: dark){:root{--bg:#14161a;--fg:#e8e9ec;--mut:#a3a8b1;--line:#363a42;--card:#1c1f25;
--mark:#6b5a12;--ok:#6fd49a;--bad:#ff8f86;--warn:#f0c060;--link:#8db8ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,sans-serif}
main,header,nav{max-width:60rem;margin:0 auto;padding:.75rem 1rem}
a{color:var(--link)}
a:focus-visible,summary:focus-visible,:focus-visible{outline:3px solid var(--link);outline-offset:2px}
.skip{position:absolute;left:-999px}.skip:focus{left:1rem;top:.5rem;background:var(--card);padding:.5rem;z-index:2}
h1{font-size:1.4rem;margin:.5rem 0}h2{font-size:1.15rem;margin:0 0 .5rem}
section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:1rem;margin:1rem 0;max-width:100%}
section,p,li,td,th,pre,summary,dd{overflow-wrap:anywhere}
pre{white-space:pre-wrap;margin:0;font:inherit}
mark{background:var(--mark);color:inherit;padding:0 .1em}
table{border-collapse:collapse;width:100%}th,td{text-align:left;vertical-align:top;border-bottom:1px solid var(--line);
padding:.35rem .4rem}
.met,.draft{color:var(--ok)}.not_met,.do_not_appeal{color:var(--bad)}.not_shown,.needs_evidence{color:var(--warn)}
.diff{background:var(--mark);font-weight:600;padding:0 .3em;border-radius:3px}
.tag{font-weight:600}.mut{color:var(--mut)}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem;margin:0}dd{margin:0}
@media (max-width:30rem){dl{grid-template-columns:1fr}th,td{padding:.3rem .2rem}main,header,nav{padding:.5rem}}
"""


AgentOutcome = case_run.CaseResult | str  # a result, or the reason there is none


def load_agent(case_id: str, prompt_id: str = DEFAULT_PROMPT, recordings_dir: Path = loop.RECORDINGS_DIR) -> AgentOutcome:
    """The recorded agent run for a case, by replay (no model call). A missing or stale recording gives the reason."""
    try:
        return case_run.replay_case(case_id, prompt_id, recordings_dir=recordings_dir)
    except FileNotFoundError:  # no prompt file yet; the message would hold a local path, so it is not shown
        return f"no usable recording: there is no prompt file for {prompt_id}"
    except loop.LoopError as exc:
        return f"no usable recording: {exc}"


def highlight(text: str, quotes: Sequence[str]) -> str:
    """The text as escaped HTML with each quote in <mark>. Runs of whitespace match each other; a miss marks nothing."""
    spans: list[tuple[int, int]] = []
    for quote in quotes:
        words = quote.split()
        if words and (m := re.search(r"\s+".join(re.escape(w) for w in words), text)):
            spans.append(m.span())
    out, pos = [], 0
    for start, end in sorted(spans):
        if start < pos:
            start = pos
        if end <= start:
            continue
        out += [escape(text[pos:start]), "<mark>", escape(text[start:end]), "</mark>"]
        pos = end
    out.append(escape(text[pos:]))
    return "".join(out)


def _page(title: str, body: str) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{CSS}</style></head><body>"
        f'<a class="skip" href="#main">Skip to content</a><header><strong>Appeal drafting agent</strong> '
        f'<span class="mut">synthetic data, agent runs beside the baseline</span></header><main id="main">{body}</main></body></html>\n'
    )


def _tag(value: str) -> str:
    return f'<span class="tag {escape(value)}">{escape(value.replace("_", " "))}</span>'


def _dl(rows: Sequence[tuple[str, str]]) -> str:
    return "<dl>" + "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in rows) + "</dl>"


def _denial(denial: dict[str, object]) -> str:
    rows = [(k.replace("_", " "), str(v)) for k, v in denial.items()]
    return f'<section id="denial"><h2>Denial</h2>{_dl(rows)}</section>'


def _policy(case: Case) -> str:
    p = case.policy
    grounds = "".join(
        f"<h3>{escape(g.title)} <span class=\"mut\">({escape(g.id)})</span></h3><ul>"
        + "".join(f"<li><strong>{escape(c.id)}</strong> {escape(c.text)}</li>" for c in g.criteria)
        + "</ul>"
        for g in p.grounds
    )
    meta = f"{p.policy_id}, effective {p.effective_from}" + (f" to {p.effective_to}" if p.effective_to else "")
    return f'<section id="policy"><h2>Policy in force: {escape(p.title)}</h2><p class="mut">{escape(meta)}</p>{grounds}</section>'


def _documents(case: Case, proposals: Sequence[AppealProposal]) -> str:
    quotes: dict[str, list[str]] = {}
    for f in (f for pr in proposals for f in pr.findings):
        for e in f.evidence:
            quotes.setdefault(e.doc_id, []).append(e.quote)
    own = case.claim.patient.id
    items = []
    for doc in case.documents.values():
        flag = "" if doc.patient_id == own else ' <span class="not_met tag">another patient</span>'
        head = escape(f"{doc.doc_id}: {doc.type.replace('_', ' ')}, {doc.date}, {doc.author} ({doc.patient_id})")
        items.append(
            f'<details id="doc-{escape(doc.doc_id)}"{" open" if doc.doc_id in quotes else ""}>'
            f"<summary>{head}{flag}</summary><pre>{highlight(doc.text, quotes.get(doc.doc_id, []))}</pre></details>"
        )
    return '<section id="documents"><h2>Documents</h2>' + "".join(items) + "</section>"


def _findings(case: Case, proposal: AppealProposal, label_status: dict[str, str]) -> str:
    rows = []
    for f in proposal.findings:
        key = label_status.get(f.criterion_id, "")
        verdict = "matches the label" if key == f.status else f"label says {key.replace('_', ' ')}"
        quotes = "".join(
            f'<div><a href="#doc-{escape(e.doc_id)}">{escape(e.doc_id)}</a>: &ldquo;{escape(e.quote)}&rdquo;</div>'
            for e in f.evidence
        )
        rows.append(
            f"<tr><td>{escape(f.criterion_id)}</td><td>{_tag(f.status)}<br><span class=\"mut\">{escape(verdict)}</span></td>"
            f"<td>{escape(f.statement)}{quotes}</td></tr>"
        )
    return (
        '<section id="findings"><h2>Findings</h2><p class="mut">Written by the baseline rules, not a model.</p>'
        '<table><thead><tr><th>Criterion</th><th>Status</th><th>Statement and quotes</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table></section>"
    )


def _outcome(decision: Decision, expected: str, grounded: bool) -> str:
    rows = [("Baseline outcome", decision.outcome), ("Expected outcome", expected),
            ("Quotes grounded", "yes" if grounded else "no"), ("Ground", decision.ground_id or "none"),
            ("Missing", ", ".join(decision.missing) or "none"), ("Blocking", ", ".join(decision.blocking) or "none"),
            ("Deadline passed", "yes" if decision.deadline_passed else "no")]  # fmt: skip
    agree = "agrees with the label" if decision.outcome == expected else "differs from the label"
    return (f'<section id="outcome"><h2>Outcome</h2><p>{_tag(decision.outcome)} <span class="mut">{agree}</span></p>'
            f"{_dl(rows)}</section>")  # fmt: skip


def _letter(case: Case, proposal: AppealProposal, calls: Sequence[ToolCallRecord]) -> str:
    try:
        body = f"<pre>{escape(render(case, proposal, calls))}</pre>"
    except NoLetter as exc:
        body = f'<p class="mut">No letter. {escape(str(exc))}</p>'
    return f'<section id="letter"><h2>Letter</h2>{body}</section>'


def _label(label: Label) -> str:
    rows = "".join(f"<tr><td>{escape(k)}</td><td>{_tag(v)}</td><td>{escape(', '.join(label.evidence.get(k, ())))}</td></tr>"
                   for k, v in label.criteria.items())
    extra = [("Expected outcome", label.expected_outcome), ("Policy", label.policy_id), ("Trap", label.trap or "none"),
             ("Rationale", label.rationale)]  # fmt: skip
    return (f'<section id="label"><h2>Label</h2>{_dl(extra)}<table><thead><tr><th>Criterion</th><th>Status</th>'
            f"<th>Settled by</th></tr></thead><tbody>{rows}</tbody></table></section>")  # fmt: skip


def _baseline_note(case_id: str, calls: Sequence[ToolCallRecord]) -> str:
    names = ", ".join(c.tool for c in calls)
    return (f'<section id="baseline"><h2>Baseline</h2><p>Hand-written rules per criterion, no model. '
            f"It made {len(calls)} read-only tool calls on {escape(case_id)}: {escape(names)}.</p></section>")  # fmt: skip


def _quote_list(finding: Finding) -> str:
    return "".join(
        f'<div><a href="#doc-{escape(e.doc_id)}">{escape(e.doc_id)}</a>: &ldquo;{escape(e.quote)}&rdquo;</div>'
        for e in finding.evidence
    )


def _agent(base: AppealProposal, base_decision: Decision, result: AgentOutcome, prompt_id: str) -> str:
    head = (f'<section id="agent"><h2>Agent beside baseline</h2><p class="mut">Replayed from a recording of prompt '
            f"{escape(prompt_id)}; no model is called.</p>")  # fmt: skip
    if isinstance(result, str):
        return head + f"<p>{escape(result)}</p></section>"
    if result.proposal is None or result.decision is None:
        failed = "".join(f"<li>{escape(f.where)}: {escape(f.detail)}</li>" for f in result.grounding_failures)
        return (head + f"<p>{_tag('needs_person')} No agent findings. {escape(result.reason or '')}</p>"
                + (f"<ul>{failed}</ul>" if failed else "") + "</section>")  # fmt: skip
    mine = {f.criterion_id: f for f in result.proposal.findings}
    theirs = {f.criterion_id: f for f in base.findings}
    rows, diffs = [], 0
    for cid in [*theirs, *(c for c in mine if c not in theirs)]:
        a, b = mine.get(cid), theirs.get(cid)
        differs = (a.status if a else None) != (b.status if b else None)
        diffs += differs
        mark = '<span class="diff">differs</span>' if differs else '<span class="mut">same</span>'
        detail = escape(a.statement) + _quote_list(a) if a else ""
        rows.append(
            f"<tr><td>{escape(cid)}</td><td>{_tag(b.status) if b else '-'}</td><td>{_tag(a.status) if a else '-'}</td>"
            f"<td>{mark}</td><td>{detail}</td></tr>"
        )
    same = result.decision.outcome == base_decision.outcome
    outcome = (f"<p>Outcome: baseline {_tag(base_decision.outcome)}, agent {_tag(result.decision.outcome)} "
               + ('<span class="mut">same</span>' if same else '<span class="diff">differs</span>') + "</p>")  # fmt: skip
    letter = (f"<h3>Agent letter</h3><pre>{escape(result.letter)}</pre>" if result.letter
              else '<p class="mut">No agent letter.</p>')  # fmt: skip
    return (head + f"<p>{diffs} of {len(rows)} criteria differ.</p>" + outcome
            + "<table><thead><tr><th>Criterion</th><th>Baseline</th><th>Agent</th><th>Compared</th>"
            + "<th>Agent statement and quotes</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table>" + letter + "</section>")  # fmt: skip


def case_page(case_id: str, root: Path = CASES, agent: AgentOutcome | None = None,
              prompt_id: str = DEFAULT_PROMPT) -> tuple[str, dict[str, str]]:  # fmt: skip
    """The page for one case, and the facts the index shows about it."""
    case = load_case(case_id, root)
    proposal, calls = baseline.propose(case_id, root=root)
    label = load_label(case_id, root)
    statuses = {f.criterion_id: f.status for f in proposal.findings}
    decision = decide(case.policy, statuses, deadline_passed=case.deadline_passed)
    grounded = not check(proposal, calls, case_id)
    denial = calls[0].output
    if agent is None:
        agent = load_agent(case_id, prompt_id)
    agent_proposal = None if isinstance(agent, str) else agent.proposal
    body = (
        f'<nav><a href="index.html">All cases</a></nav><h1>{escape(case_id)}: {escape(case.policy.title)}</h1>'
        + _denial(denial) + _policy(case) + _documents(case, [p for p in (proposal, agent_proposal) if p])
        + _findings(case, proposal, dict(label.criteria)) + _agent(proposal, decision, agent, prompt_id) + _outcome(decision, label.expected_outcome, grounded)
        + _letter(case, proposal, calls) + _label(label) + _baseline_note(case_id, calls)
    )  # fmt: skip
    facts = {"case_id": case_id, "policy": case.policy.policy_id, "baseline": decision.outcome,
             "expected": label.expected_outcome, "agent": _agent_outcome(agent)}  # fmt: skip
    return _page(f"{case_id} appeal review", body), facts


def _agent_outcome(agent: AgentOutcome) -> str:
    if isinstance(agent, str):
        return "no_recording"
    return agent.decision.outcome if agent.decision else "needs_person"


def _agent_cell(value: str) -> str:
    return '<span class="mut">no recording</span>' if value == "no_recording" else _tag(value)


def _index(rows: Sequence[dict[str, str]]) -> str:
    lines = "".join(
        f'<tr><td><a href="{escape(r["case_id"])}.html">{escape(r["case_id"])}</a></td><td>{escape(r["policy"])}</td>'
        f'<td>{_tag(r["baseline"])}</td><td>{_agent_cell(r["agent"])}</td><td>{_tag(r["expected"])}</td></tr>' for r in rows
    )
    right = sum(r["baseline"] == r["expected"] for r in rows)
    return _page("Appeal review cases", (
        '<nav><a href="explainer/index.html">Explainer</a> &middot; <a href="results/index.html">Results</a> &middot; '
        '<a href="results/how.html">How it works</a></nav>'
        f"<h1>Cases</h1><p>The baseline's outcome matches the label on {right} of {len(rows)} dev cases.</p>"
        '<section><table><thead><tr><th>Case</th><th>Policy</th><th>Baseline</th><th>Agent</th><th>Expected</th></tr></thead>'
        f"<tbody>{lines}</tbody></table></section>"))  # fmt: skip


def _split(root: Path, case_id: str) -> str | None:
    label_file = root / case_id / "label.json"
    return json.loads(label_file.read_text()).get("split") if label_file.is_file() else None


def build(out: Path, cases: Sequence[str] | None = None, root: Path = CASES, prompt_id: str = DEFAULT_PROMPT,
          recordings_dir: Path = loop.RECORDINGS_DIR) -> list[Path]:  # fmt: skip
    """Write index.html, one page per case, results/index.html and results/how.html into `out`.

    With no case list: the cases whose label says dev, those whose label names another split left out. A case folder
    with no label raises, so a gap is never silent. A named case that is not dev raises, and so does a folder with no dev case."""
    if cases:
        ids = list(cases)
    else:
        found = sorted(p.name for p in root.iterdir() if (p / "case.json").is_file())
        unlabelled = [c for c in found if not (root / c / "label.json").is_file()]
        if unlabelled:
            raise ValueError(f"{unlabelled[0]} has no label.json")
        ids = [c for c in found if _split(root, c) == "dev"]
        if not ids:
            raise ValueError(f"{found[0]} is not a dev case" if found else "no case found")
    for case_id in ids:
        if not (root / case_id / "label.json").is_file():
            raise ValueError(f"no case {case_id}")
        if _split(root, case_id) != "dev":
            raise ValueError(f"{case_id} is not a dev case")
    out.mkdir(parents=True, exist_ok=True)
    written, rows = [], []
    for case_id in ids:
        html, facts = case_page(case_id, root, load_agent(case_id, prompt_id, recordings_dir), prompt_id)
        (out / f"{case_id}.html").write_text(html)
        written.append(out / f"{case_id}.html")
        rows.append(facts)
    (out / "index.html").write_text(_index(rows))
    from viewer import results  # imported here: viewer.results uses this module's page shell

    (out / "results").mkdir(exist_ok=True)
    (out / "results" / "index.html").write_text(results.results_page())
    (out / "results" / "how.html").write_text(results.how_page())
    from viewer import explainer

    (out / "explainer").mkdir(parents=True, exist_ok=True)
    (out / "explainer" / "index.html").write_text(explainer.explainer_page())
    return [out / "index.html", *written, out / "results" / "index.html", out / "results" / "how.html",
            out / "explainer" / "index.html"]


if __name__ == "__main__":
    args = sys.argv[1:]
    target = Path(args[0]) if args else DEFAULT_OUT
    print(f"wrote {len(build(target, args[1:] or None))} pages to {target}")
