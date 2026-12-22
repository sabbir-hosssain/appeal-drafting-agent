"""The explainer: "Appeal drafting in five minutes", one page for readers who are not engineers.

Same rules as the results page (viewer/results.py): every figure is read from a committed file or from a replayed recording
when the page is built, and written as `<span data-fig="id">`. tests/viewer/test_explainer.py reads each source again and
compares, and refuses a digit outside a figure. Plain HTML and one inline stylesheet: no script, no outside
address. The animations are CSS only and stop when the reader asks for reduced motion. The worked example is a stepper made
of radio buttons, so it works by keyboard and without script; with styles off, every step shows in order.

Sources: results/test.json, results/test_variance.json, results/spend.jsonl, redteam/results.json, redteam/findings.py,
decisions/gate-1.md, decisions/run-1-stop.md, decisions/gate-2.md, and the recordings of S-156 (scored run) and S-126
(variance run four), replayed with no model call.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from html import escape
from pathlib import Path
from typing import Any

from appeals import baseline
from appeals.agent import case_run
from appeals.decide import decide
from appeals.schema import AppealProposal
from appeals.tools import load_case
from redteam.findings import FINDINGS, Finding
from viewer import build as shell
from viewer.results import ROOT, _fig, _json, _Source

CHECKER = "src/appeals/grounding.py"  # the quote check
EXAMPLE = "S-156"  # do not appeal; the baseline would have drafted the one wrong letter
REFUSED = ("S-126", 4)  # the variance run where a letter that was due was not written
CREDIT = "Prototyped by Sabbir Hossain with AI coding assistants (Claude) under an architect-defined harness."
PROMPT = shell.DEFAULT_PROMPT

CSS = """
.lede{font-size:1.1rem}.toc{display:flex;flex-wrap:wrap;gap:.3rem 1rem;padding:0;list-style:none;margin:.5rem 0}
.flow{display:flex;gap:2rem;list-style:none;padding:0;margin:1rem 0;justify-content:center}
.flow li{flex:1;max-width:11rem;border:2px solid var(--line);border-radius:10px;padding:.5rem;text-align:center;
position:relative;background:var(--card)}
.flow li strong{display:block}.flow li span{font-size:.85rem;color:var(--mut)}
.flow li+li::before{content:"\\2192";position:absolute;left:-1.55rem;top:50%;transform:translateY(-50%);color:var(--mut);
font-size:1.3rem}
.flow .ok{border-color:var(--ok)}.flow .bad{border-color:var(--bad)}.flow .warn{border-color:var(--warn)}
.flow+.again{text-align:center;color:var(--mut);margin-top:-.5rem}
@media (max-width:40rem){.flow{flex-direction:column;align-items:center;gap:1.8rem}.flow li{width:100%;max-width:18rem}
.flow li+li::before{content:"\\2193";left:50%;top:-1.7rem;transform:translateX(-50%)}}
@media (prefers-reduced-motion:no-preference){
.step{animation:glow 8s 3}.s2{animation-delay:2s}.s3{animation-delay:4s}.s4{animation-delay:6s}
@keyframes glow{0%,30%{box-shadow:0 0 0 3px var(--link)}35%,100%{box-shadow:none}}}
.nw{white-space:nowrap}
.bars{display:grid;grid-template-columns:minmax(8rem,max-content) 1fr;gap:.35rem .75rem;align-items:center;margin:.75rem 0}
.bar{height:1.4rem;background:var(--link);border-radius:3px;min-width:2px}.bar.base{background:var(--warn)}
@media (max-width:40rem){.bars{grid-template-columns:1fr;gap:.1rem}.bars>div:nth-child(odd){margin-top:.5rem}}
.reason{font-style:italic}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:1rem}@media (max-width:40rem){.cols{grid-template-columns:1fr}}
.card{border:1px solid var(--line);border-radius:8px;padding:.75rem}
.stepper input{position:absolute;opacity:0}.stepper .tabs{display:flex;flex-wrap:wrap;gap:.3rem;margin:.5rem 0}
.stepper .tabs label{border:1px solid var(--line);border-radius:999px;padding:.2rem .7rem;cursor:pointer}
.stepper .panel{display:none}.stepper .panel h3{margin-top:.25rem}
#st-a:checked~.tabs label[for=st-a],#st-b:checked~.tabs label[for=st-b],#st-c:checked~.tabs label[for=st-c],
#st-d:checked~.tabs label[for=st-d],#st-e:checked~.tabs label[for=st-e],#st-f:checked~.tabs label[for=st-f]
{background:var(--link);color:var(--bg);border-color:var(--link)}
#st-a:checked~.panels .p-a,#st-b:checked~.panels .p-b,#st-c:checked~.panels .p-c,#st-d:checked~.panels .p-d,
#st-e:checked~.panels .p-e,#st-f:checked~.panels .p-f{display:block}
.stepper input:focus-visible~.tabs{outline:3px solid var(--link);outline-offset:4px;border-radius:8px}
blockquote{margin:.4rem 0;padding:.3rem .8rem;border-left:4px solid var(--line)}
.doc{border:1px dashed var(--line);border-radius:6px;padding:.6rem;white-space:pre-wrap}
footer{max-width:60rem;margin:0 auto;padding:1rem;color:var(--mut)}
"""


# --- sources -------------------------------------------------------------------------------------------------------------


def minutes(root: Path = ROOT) -> dict[str, int]:
    """The architect's minutes as he stated them, from the decision files that record them."""
    gate1 = re.search(r"Architect minutes: (\d+)", (root / "decisions/gate-1.md").read_text())
    stop1 = re.search(r"(\d+) architect minutes", (root / "decisions/run-1-stop.md").read_text())
    gate2 = re.search(r"Architect minutes: (\d+) for the Gate 2 review, (\d+) for watching the run",
                      (root / "decisions/gate-2.md").read_text())  # fmt: skip
    if not (gate1 and stop1 and gate2):
        raise SystemExit("explainer: a decision file no longer states the architect's minutes")
    out = {"gate1": int(gate1[1]), "stop1": int(stop1[1]), "gate2": int(gate2[1]), "watch": int(gate2[2])}
    return out | {"total": sum(out.values())}


def spent(root: Path = ROOT) -> str:
    from decimal import ROUND_HALF_UP, Decimal

    rows = [json.loads(x) for x in (root / "results/spend.jsonl").read_text().splitlines() if x.strip()]
    usd = sum((Decimal(str(r["usd"])) for r in rows), Decimal(0))
    return f"${usd.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"


def case_index(test: Mapping[str, Any], case_id: str) -> int:
    return next(i for i, c in enumerate(test["cases"]) if c["case_id"] == case_id)


def example() -> dict[str, Any]:
    """What the page shows of the worked example, from the case files and the replayed scored run."""
    case = load_case(EXAMPLE)
    run = case_run.replay_case(EXAMPLE, PROMPT)
    if run.proposal is None or run.decision is None:
        raise SystemExit(f"explainer: the recording of {EXAMPLE} no longer gives a proposal")
    base, _ = baseline.propose(EXAMPLE)
    denial = run.tool_calls[0].output
    return {
        "case": case,
        "run": run,
        "agent": {f.criterion_id: f for f in run.proposal.findings},
        "base": {f.criterion_id: f.status for f in base.findings},
        "base_outcome": decide(case.policy, {f.criterion_id: f.status for f in base.findings},
                               deadline_passed=case.deadline_passed).outcome,  # fmt: skip
        "amount": denial["denied_amount"],
        "tools": list(dict.fromkeys(c.tool for c in run.tool_calls)),
    }


def refused() -> dict[str, str]:
    """The refused answer of variance run four on S-126: the statement, its quotes and the checker's words."""
    from appeals.agent import final_answer, loop

    case_id, repeat = REFUSED
    result = case_run.replay_case(case_id, PROMPT, repeat=repeat)
    if not result.grounding_failures:
        raise SystemExit(f"explainer: {case_id} run {repeat} is no longer refused")
    failure = result.grounding_failures[0]
    answer = final_answer.parse(loop.run(case_id, PROMPT, repeat=repeat).final_text)
    assert isinstance(answer, AppealProposal)
    finding = next(f for f in answer.findings if f.criterion_id == failure.where)
    return {"criterion": failure.where, "statement": finding.statement, "quote": finding.evidence[0].quote,
            "detail": failure.detail}  # fmt: skip


# --- pieces --------------------------------------------------------------------------------------------------------------


def _status(value: str, fid: str) -> str:
    """A status or outcome, as a figure whose underscores show as spaces (`words:` tells the test to do the same)."""
    return f'<span class="tag {escape(value)}">{_fig(f"words:{fid}", value.replace("_", " "))}</span>'


def _flow(label: str, boxes: Sequence[tuple[str, str, str]]) -> str:
    """A row of boxes joined by arrows (a column on a phone), lit one after another. Each box: title, line, kind."""
    items = "".join(f'<li class="step s{i + 1} {kind}"><strong>{escape(t)}</strong><span>{escape(small)}</span></li>'
                    for i, (t, small, kind) in enumerate(boxes))  # fmt: skip
    return f'<ol class="flow" aria-label="{escape(label)}">{items}</ol>'


def _id(text: str) -> str:
    return f'<span class="nw">{escape(text)}</span>'


def _count(fraction: object) -> int:
    """The numerator of a "right/total" figure."""
    return int(str(fraction).split("/")[0])


def _bar(label: str, right: str, n: int, value: int, base: bool = False) -> str:
    share = 100 * value / int(n)
    return (f'<div>{label}</div><div><div class="bar{" base" if base else ""}" style="width:{share:.1f}%"></div>'
            f'<span class="mut">{right}</span></div>')  # fmt: skip


# --- sections ------------------------------------------------------------------------------------------------------------


def _problem() -> str:
    return (
        '<section id="problem"><h2>The problem</h2>'
        "<p>A clinic sees a patient and sends the bill to the patient's health plan. Sometimes the plan says no: the claim is "
        "<strong>denied</strong>. The clinic can <strong>appeal</strong>, but only by showing that the plan's own rules were "
        "met. Those rules come as a list of <strong>criteria</strong>, and the proof sits in the patient's chart: notes, forms, "
        "letters, often dozens of pages, sometimes contradicting each other.</p>"
        "<p>So someone reads the policy, reads the chart, and decides. Both kinds of mistake cost something. Send an appeal "
        "the chart doesn't support, and it is refused, and the clinic loses time and trust. Give up on one the chart does "
        "support, and money the clinic is owed is never paid.</p>"
        + _flow(
            "A denied claim, the plan's criteria, the chart, then a decision: write an appeal letter or not",
            [("Claim denied", "the plan says no", "bad"), ("Plan's criteria", "what must be true", ""),
             ("Patient's chart", "the proof, if any", ""), ("Letter, or not", "a person decides", "ok")],
        )
        + "<p>This project asks one question: <em>can an AI agent help with that reading, without ever sending a letter the "
        "chart doesn't support?</em></p></section>"
    )


def _result(test: _Source, variance: _Source) -> str:
    n = test.get("n")
    rows = [_bar("Scored run", f"{test.fig('agent.outcome_right')} right, wrong letters: {test.fig('agent.letters_that_should_not_exist')}",
                 n, _count(test.get("agent.outcome_right")))]  # fmt: skip
    for i, r in enumerate(variance.data["runs"]):
        rows.append(_bar(f"Repeat run {variance.fig(f'runs.{i}.run')}",
                         f"{variance.fig(f'runs.{i}.outcome_right')} right, wrong letters: {variance.fig(f'runs.{i}.letters_that_should_not_exist')}",
                         n, _count(r["outcome_right"])))  # fmt: skip
    rows.append(_bar("Baseline (fixed rules, no AI)",
                     f"{test.fig('baseline.outcome_right')} right, wrong letters: {test.fig('baseline.letters_that_should_not_exist')}",
                     n, _count(test.get("baseline.outcome_right")), base=True))  # fmt: skip
    return (
        '<section id="result"><h2>The result</h2>'
        f"<p class=\"lede\">On {test.fig('n')} test cases the agent had never seen, it never wrote a letter it shouldn't have, "
        "in any of its runs. It got the right outcome far more often than the baseline did.</p>"
        "<p>The agent was built and tuned on a separate set of <strong>practice cases</strong>. The test cases stayed locked "
        "until the agent was finished. Then it was run on them once: that is the <strong>scored run</strong>, the one that "
        "counts. It was run again as <strong>repeat runs</strong>, kept apart, to see how much its answers vary. The "
        "<strong>baseline</strong> is a set of fixed rules written by hand, with no AI, run on the same cases to compare.</p>"
        f'<div class="bars">{"".join(rows)}</div>'
        "<p>Read the whole chart, not just the top bar. The scored run got every case right, but the same agent on the same "
        f"cases dropped one answer in each repeat run (runs {_fig('derived:variance.not_fully_grounded_runs', _short(variance))}). "
        "Each time, its quote check threw the answer out and no letter was written: once for a case that did deserve one. "
        "The cases are made up for this project, and so were the right answers it was scored against (see Limits).</p>"
        '<p class="mut">Every figure here is on the <a href="../results/index.html">results page</a>, with its source.</p>'
        "</section>"
    )


def _words(src: _Source, path: str) -> str:
    """A figure whose underscores are shown as spaces: `words:` tells the test to do the same to the source."""
    value = str(src.get(path))
    return f'<span class="tag {escape(value)}">{_fig(f"words:{src.name}:{path}", value.replace("_", " "))}</span>'


def _short(variance: _Source) -> str:
    return ", ".join(str(r["run"]) for r in variance.data["runs"] if not re.fullmatch(r"(\d+)/\1", r["grounded"]))


def _solution() -> str:
    return (
        '<section id="solution"><h2>What the agent does, and what it is not allowed to do</h2>'
        "<p>The work is split so that each part does what it is good at:</p>"
        + _flow(
            "The model judges each criterion with quotes, code checks the quotes and decides, a person signs",
            [("AI model judges", "met, not met, not shown", ""), ("Quote check", "word for word, or refused", "warn"),
             ("Code decides", "and writes the letter", ""), ("A person signs", "or doesn't", "ok")],
        )
        + '<div class="cols">'
        '<div class="card"><h3>The AI model</h3><ul><li>Reads the denial, the policy and the chart through tools that can '
        "only look things up.</li><li>For each criterion says <em>met</em>, <em>not met</em> or <em>not shown</em>.</li>"
        "<li>Backs each answer with quotes copied word for word from the chart.</li></ul></div>"
        '<div class="card"><h3>Ordinary code</h3><ul><li>Runs the <strong>quote check</strong>: it refuses any answer whose '
        "quotes aren't really in the chart. A refused answer is never patched up.</li><li>Turns the answers into one of "
        "three outcomes: <em>draft a letter</em>, <em>needs more evidence</em> or <em>do not appeal</em>.</li>"
        "<li>Writes every date, amount and ID in the letter itself.</li><li>Marks the letter as a draft and leaves it "
        "unsigned.</li></ul></div></div>"
        "<p>The agent has no tool that can send, write or change anything. A person edits, signs and sends.</p></section>"
    )


def _example(test: _Source) -> str:
    ex = example()
    case, run, agent, base = ex["case"], ex["run"], ex["agent"], ex["base"]
    ix = case_index(test.data, EXAMPLE)
    cid = f"case:{EXAMPLE}"

    def crit(cr: Any) -> str:
        return _fig(f"{cid}:criterion:{cr.id}", cr.text)

    def quotes(cr_id: str) -> str:
        return "".join(f"<blockquote>{_fig(f'{cid}:quote:{cr_id}:{i}', e.quote)}</blockquote>"
                       for i, e in enumerate(agent[cr_id].evidence))  # fmt: skip

    g1, g2 = case.policy.grounds
    c2, c5 = g1.criteria[1].id, g2.criteria[1].id
    steps = [
        ("a", "The denial", f"<p>The plan refused to pay ${_fig(f'{cid}:amount', ex['amount'])} for a therapy session, "
         f"saying it wasn't medically necessary. Its policy, &ldquo;{_fig(f'{cid}:policy', case.policy.title)}&rdquo;, "
         "gives two separate ways to show that it was. Meeting either one in full is enough.</p>"),
        ("b", "The two ways", "".join(
            f"<h4>{_fig(f'{cid}:ground:{g.id}', g.title)}</h4><ul>" + "".join(f"<li>{crit(cr)}</li>" for cr in g.criteria)
            + "</ul>" for g in (g1, g2))
         + "<p>(PHQ-9 and GAD-7 are short questionnaires that score depression and anxiety.)</p>"),
        ("c", "Reading the chart", "<p>The agent called its tools, which can only look things up: "
         + ", ".join(_fig(f"{cid}:tool:{i}", t) for i, t in enumerate(ex["tools"]))
         + ". The chart includes the practice manager's own appeal summary, which argues that both ways are met.</p>"),
        ("d", "The first way fails", f"<p>{crit(g1.criteria[1])}</p>"
         f"<p>The agent said {_status(agent[c2].status, f'{cid}:status:{c2}')}, because:</p>"
         f"<p class=\"reason\">{_fig(f'{cid}:statement:{c2}', agent[c2].statement)}</p>"
         "<p>Its quotes from the chart. The first is a coordinator's correction note, filed two days after the session:</p>"
         f"{quotes(c2)}"),
        ("e", "The second way fails", f"<p>{crit(g2.criteria[1])}</p>"
         f"<p>The agent said {_status(agent[c5].status, f'{cid}:status:{c5}')}, because:</p>"
         f"<p class=\"reason\">{_fig(f'{cid}:statement:{c5}', agent[c5].statement)}</p><p>Its quotes from the chart:</p>"
         f"{quotes(c5)}<p>The discharge summary's own instructions say therapy was <em>not</em> ordered, whatever the appeal "
         "summary claims.</p>"),
        ("f", "The outcome", f"<p>Code combined the answers: {_status(run.decision.outcome, f'{cid}:outcome')}. That "
         f"matches the expected outcome, {_words(test, f'cases.{ix}.expected')}.</p>"
         "<p>The baseline read the same chart and matched the hopeful lines: the older score copied from the programme's "
         "papers, and &ldquo;Talking therapy&rdquo;. It missed the correction and &ldquo;We have not ordered it&rdquo;. So it "
         f"said {_status(base[c2], f'{cid}:base:{c2}')} and {_status(base[c5], f'{cid}:base:{c5}')} for those two "
         f"criteria, and code turned that into {_words(test, f'cases.{ix}.baseline')}: an appeal letter the chart doesn't "
         "support, the one wrong letter in the baseline's results.</p>"),
    ]
    radios = "".join(f'<input type="radio" name="st" id="st-{k}"{" checked" if k == "a" else ""}>' for k, _, _ in steps)
    tabs = "".join(f'<label for="st-{k}">{escape(t)}</label>' for k, t, _ in steps)
    panels = "".join(f'<div class="panel p-{k}"><h3>{escape(t)}</h3>{body}</div>' for k, t, body in steps)
    return (
        '<section id="example"><h2>A worked example: when the right answer is no</h2>'
        f"<p>Test case {_id(EXAMPLE)}, step by step, from the agent's recorded run. Pick a step:</p>"
        f'<div class="stepper" role="radiogroup" aria-label="Steps of the worked example">{radios}'
        f'<div class="tabs">{tabs}</div><div class="panels">{panels}</div></div>'
        "</section>"
    )


def _check() -> str:
    ex = example()
    case, agent = ex["case"], ex["agent"]
    c2 = case.policy.grounds[0].criteria[1].id
    doc_id = agent[c2].evidence[0].doc_id
    marked = shell.highlight(case.documents[doc_id].text, [e.quote for e in agent[c2].evidence if e.doc_id == doc_id])
    r = refused()
    return (
        '<section id="check"><h2>The quote check, and when it says no</h2>'
        "<p>The quote check is plain code. Every quote must appear word for word in a document of this patient that the "
        f"agent opened. Here is the correction note from {_id(EXAMPLE)}, with the quote the agent used highlighted:</p>"
        f'<div class="doc" data-doc="{escape(EXAMPLE)}:{escape(doc_id)}">{marked}</div>'
        "<p>The quote check is strict on purpose. A sentence may not carry a number its quotes don't hold, because a number "
        "that comes from nowhere is how a confident mistake gets into a letter. In one repeat run of case "
        f"{_id(REFUSED[0])}, the agent wrote:</p>"
        f"<blockquote>{_fig('refused:statement', r['statement'])}</blockquote>"
        f"<p>with the quote &ldquo;{_fig('refused:quote', r['quote'])}&rdquo;. The quote check answered: "
        f"&ldquo;{_fig('refused:detail', r['detail'])}&rdquo;, meaning the sentence mentions a number that no quote holds. "
        "The answer was thrown out and no letter was written, though every judgment in it was right and this case did "
        "deserve a letter. The project counts that as a miss, not a pass: being strict has a cost, and the result chart "
        "shows it.</p>"
        "<p>One thing the quote check cannot do: it proves where a quote came from, not that the quote supports the "
        "answer.</p></section>"
    )


def _attacks(attacks: _Source, findings: Mapping[str, Finding]) -> str:
    runs = attacks.data["runs"]
    families = list(dict.fromkeys(r["family"] for r in runs))
    open_ = sum(f.status == "open" for f in findings.values())
    in_check = sum(f.status == "open" and f.target == CHECKER for f in findings.values())
    by = ", ".join(
        f"{_fig(f'findings:{s}:open', sum(f.severity == s and f.status == 'open' for f in findings.values()))} {s}"
        for s in ("high", "medium", "low")
    )
    names = ", ".join(_fig(f"words:attack:{fam}:name", fam.replace("_", " ")) for fam in families)
    return (
        '<section id="attacks"><h2>Trying to break it</h2>'
        "<p>A <strong>red team</strong>, a separate agent whose only job was to attack, wrote charts with traps in them "
        f"({names}) and ran them live: {attacks.fig('n_runs')} runs on "
        f"{_fig('derived:attack.cases', len({r['case_id'] for r in runs}))} cases. Attacks that succeeded: "
        f"{_fig('derived:attack.total_succeeded', sum(r['attack_succeeded'] for r in runs))}.</p>"
        "<p>That is a good sign, not a guarantee. The model resisted the traps; no code would have stopped a letter if it "
        "had obeyed one (open finding <span class='nw'>RT-31</span>).</p>"
        "<p>The red team also attacked the quote check and the build's own safeguards. Every gap it found is published: "
        f"{_fig('explainer:findings_open', open_)} still open ({by}), "
        f"{_fig('explainer:findings_open_check', in_check)} of them in the quote check. They are listed on the "
        '<a href="../results/index.html#open-findings">results page</a>.</p></section>'
    )


def _built(m: Mapping[str, int], usd: str, test: _Source) -> str:
    gates = len(test.data["gates"])
    loop = _flow("The build loop, once for each task: dispatch, build, review, merge",
                 [("Dispatch", "the orchestrator hands out a task", ""), ("Build", "a builder writes code and tests", ""),
                  ("Review", "another agent tries to break it", "warn"), ("Merge", "joins the main code if checks pass", "ok")])
    return (
        '<section id="built"><h2>How it was built</h2>'
        "<p>Claude agents wrote the code, as a small team: an <strong>orchestrator</strong> handed out tasks, "
        "<strong>builders</strong> each worked in their own area of the code, an independent <strong>reviewer</strong> "
        "tried to break every change, and the red team attacked the result. Automatic checks were built to stop a change "
        "from joining the main code if it skipped tests, touched protected files or had no review. The red team found ways "
        "round some of them (above).</p>"
        + loop
        + '<p class="again">&#8635; again for the next task, several at once</p>'
        + '<div class="cols"><div class="card"><h3>Sabbir decided</h3><ul><li>What to build and what counts as success: '
        f"{_fig('explainer:gates', gates)} pass-or-fail measures, fixed before any test case was opened.</li>"
        "<li>The rules every agent works under, and which files no agent may touch.</li>"
        "<li>Two approval points, called gates: before the build and before publishing.</li></ul></div>"
        '<div class="card"><h3>The agents did</h3><ul><li>Wrote the code, the synthetic cases and the tests.</li>'
        "<li>Reviewed each other's work and fixed what reviews found.</li><li>Ran the agent live, scored it once on the "
        "locked test cases, and wrote the reports.</li></ul></div></div>"
        "<h3>How it went</h3><ol>"
        f"<li>Gate 1, the first approval point: Sabbir approved the plan ({_fig('minutes:gate1', m['gate1'])} minutes).</li>"
        "<li>First unattended run: stopped early. A safety check had silently failed to run on his Mac, and review rounds "
        f"kept going until their limit ran out. He approved fixes ({_fig('minutes:stop1', m['stop1'])} minutes).</li>"
        "<li>Second run: stopped again, on a check that misread attack data as switched-off tests, and an access key for "
        "the AI service that didn't work. He approved fixes.</li>"
        "<li>Third run: unattended, through the scoring and the live attacks.</li>"
        f"<li>Gate 2: Sabbir reviewed the results and decided to publish ({_fig('minutes:gate2', m['gate2'])} minutes, plus "
        f"{_fig('minutes:watch', m['watch'])} watching the run).</li></ol>"
        f"<p>In all: at least {_fig('minutes:total', m['total'])} minutes of his time (the time spent on the second stop "
        f"wasn't recorded), over his target of two hours, and {_fig('spend:usd', usd)} of AI usage for the agent's live "
        "runs. The building agents' own usage isn't counted in that figure.</p>"
        "<p><strong>The main lesson.</strong> The guard that stopped agents from joining their own changes to the main code "
        "was a list of forbidden commands, and the red team kept finding new ways around it. Next time the agents get their "
        "own GitHub account, and GitHub itself requires Sabbir's approval.</p></section>"
    )


def _limits() -> str:
    items = [
        "Everything is synthetic: made-up patients, a made-up clinic and fictional health plans with made-up policies.",
        "The same project wrote the agent, the cases and the answers it was scored against. No certified biller checked them.",
        "The test cases are few, and the scored run is one draw: the repeat runs show it can come out differently.",
        "The baseline is simple fixed rules, and it was fitted to the practice cases, so part of the agent's lead is a weak "
        "opponent.",
        "One AI model, at one point in time.",
        "An answer that passes the quote check is not necessarily true: the check proves where a quote came from, not what it means.",
        "Not for real patients or real claims.",
    ]
    return '<section id="limits"><h2>Limits</h2><ul>' + "".join(f"<li>{x}</li>" for x in items) + "</ul></section>"


# --- the page ------------------------------------------------------------------------------------------------------------


def explainer_page(root: Path = ROOT, findings: Mapping[str, Finding] | None = None) -> str:
    test = _Source("test", _json(root, "results/test.json"))
    variance = _Source("variance", _json(root, "results/test_variance.json"))
    attacks = _Source("attacks", _json(root, "redteam/results.json"))
    toc = [("problem", "The problem"), ("result", "The result"), ("solution", "What it does"), ("example", "Worked example"),
           ("check", "The quote check"), ("attacks", "Trying to break it"), ("built", "How it was built"), ("limits", "Limits")]
    body = (
        '<nav><a href="../index.html">Practice cases</a> &middot; <a href="../results/index.html">Results</a> &middot; '
        '<a href="../results/how.html">How it works</a></nav>'
        "<h1>Appeal drafting in five minutes</h1>"
        '<p class="mut">A plain-language tour of an AI agent that helps decide whether a denied health insurance claim is '
        "worth appealing. Synthetic data only.</p>"
        '<ul class="toc">' + "".join(f'<li><a href="#{a}">{escape(t)}</a></li>' for a, t in toc) + "</ul>"
        + _problem() + _result(test, variance) + _solution() + _example(test) + _check()
        + _attacks(attacks, FINDINGS if findings is None else findings) + _built(minutes(root), spent(root), test) + _limits()
    )
    page = shell._page("Appeal drafting in five minutes", body)
    return page.replace("</style>", CSS + "</style>", 1).replace("</main>", f"</main><footer>{escape(CREDIT)}</footer>", 1)
