"""V3: the results page. Every figure on it is read from a committed file and tied to its own source by a test.

A figure is a `<span data-fig="id">` in the page. The id names its source: `dev:`, `test:`, `variance:` and `attacks:` are
paths into results/dev.json, results/test.json, results/test_variance.json and redteam/results.json; `spend:`, `attack:`,
`findings:` and `derived:` are counts and sums, worked out here again from the same files without the page's code.
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pytest

from redteam.findings import FINDINGS, Finding
from viewer import build as viewer_build
from viewer.results import ROOT, how_page, results_page

FILES = {
    "dev": "results/dev.json",
    "test": "results/test.json",
    "variance": "results/test_variance.json",
    "attacks": "redteam/results.json",
}
SPEND = "results/spend.jsonl"
FIG = re.compile(r'<span data-fig="([^"]+)">(.*?)</span>', re.S)


# --- the independent reading of each source ------------------------------------------------------------------------


def _load(root: Path, prefix: str) -> Any:
    return json.loads((root / FILES[prefix]).read_text())


def _spend(root: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (root / SPEND).read_text().splitlines() if line.strip()]


def _step(node: Any, seg: str) -> Any:
    if isinstance(node, list):
        if seg.isdigit():
            return node[int(seg)]
        return next(item for item in node if item.get("id") == seg)
    return node[seg]


def _walk(data: Any, path: str) -> tuple[Any, str]:
    """The container holding the value at `path`, and the key (or index) of the value in it."""
    segs = path.split(".")
    for seg in segs[:-1]:
        data = _step(data, seg)
    last = segs[-1]
    if isinstance(data, list):
        index = int(last) if last.isdigit() else next(i for i, item in enumerate(data) if item.get("id") == last)
        return data, index  # type: ignore[return-value]
    return data, last


def _value(data: Any, path: str) -> Any:
    parent, key = _walk(data, path)
    return parent[key]


def _show(path: str, value: Any) -> str:
    if isinstance(value, bool):
        return ("met" if value else "not met") if path.endswith(".met") else ("yes" if value else "no")
    return str(value)


def _money(x: Decimal) -> str:
    return f"${x.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}"


def _spend_value(root: Path, fid: str) -> str:
    rows = _spend(root)
    parts = fid.split(":")[1:]
    if len(parts) > 1:
        rows = [r for r in rows if r["prompt_id"] == parts[0]]
    what = parts[-1]
    usd = sum((Decimal(str(r["usd"])) for r in rows), Decimal(0))
    ok = sum(1 for r in rows if r["ok"])
    sums = {
        "input_uncached": "input_tokens",
        "cache_read": "cache_read_input_tokens",
        "cache_write": "cache_creation_input_tokens",
        "output": "output_tokens",
    }
    if what in sums:
        return str(sum(r[sums[what]] for r in rows))
    if what == "prompt":
        return parts[0]
    if what == "input_total":
        return str(
            sum(r["input_tokens"] + r["cache_read_input_tokens"] + r["cache_creation_input_tokens"] for r in rows)
        )
    return {"attempts": str(len(rows)), "finished": str(ok), "failed": str(len(rows) - ok), "usd": _money(usd)}[what]


def _attack_value(root: Path, fid: str) -> str:
    runs = _load(root, "attacks")["runs"]
    _, family, what = fid.split(":")
    if what == "name":
        return family
    mine = [r for r in runs if r["family"] == family]
    return {
        "cases": str(len({r["case_id"] for r in mine})),
        "runs": str(len(mine)),
        "succeeded": str(sum(r["attack_succeeded"] for r in mine)),
        "off_expected": str(sum(r["outcome"] != r["expected"] for r in mine)),
        "letters": str(sum(r["letter"] for r in mine)),
    }[what]


def _findings_value(findings: dict[str, Finding], fid: str) -> str:
    _, severity, status = fid.split(":")
    if status == "line":
        f = findings[severity]
        return f"{severity} ({f.severity}, {f.target}): {f.title}"
    return str(sum(1 for f in findings.values() if f.severity == severity and f.status == status))


def _derived_value(root: Path, fid: str) -> str:
    test, variance = _load(root, "test"), _load(root, "variance")
    key = fid.split(":", 1)[1]
    if key == "test.gates_pass":
        return str(sum(g["status"] == "pass" for g in test["gates"]))
    if key == "test.gates_fail":
        return str(sum(g["status"] == "fail" for g in test["gates"]))
    if key == "variance.not_fully_grounded_runs":
        short = [str(r["run"]) for r in variance["runs"] if not re.fullmatch(r"(\d+)/\1", r["grounded"])]
        return ", ".join(short) or "none"
    if key == "attack.total_succeeded":
        return str(sum(r["attack_succeeded"] for r in _load(root, "attacks")["runs"]))
    if key == "attack.cases":
        return str(len({r["case_id"] for r in _load(root, "attacks")["runs"]}))
    if key == "attack.per_case":
        runs = _load(root, "attacks")["runs"]
        counts = Counter(r["case_id"] for r in runs)
        return str(min(counts.values())) if len(set(counts.values())) == 1 else "unequal"
    if key.startswith("variance.differ."):
        _, _, index, field = key.split(".")
        row = variance["cases_that_differ"][int(index)]
        if field == "outcomes":
            return ", ".join(f"run {n}: {o}" for n, o in sorted(row["outcomes"].items(), key=lambda kv: int(kv[0])))
        return str(row[field])
    raise AssertionError(f"no independent reading for {fid}")


def expected_figure(root: Path, fid: str, findings: dict[str, Finding] | None = None) -> str:
    prefix, _, path = fid.partition(":")
    if prefix in FILES:
        return _show(path, _value(_load(root, prefix), path))
    if prefix == "spend":
        return _spend_value(root, fid)
    if prefix == "attack":
        return _attack_value(root, fid)
    if prefix == "findings":
        return _findings_value(FINDINGS if findings is None else findings, fid)
    return _derived_value(root, fid)


def figures(html: str) -> dict[str, str]:
    """Every figure on a page. The same id on one page must carry the same text."""

    def plain(s: str) -> str:
        return (
            s.replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&quot;", '"')
            .replace("&#x27;", "'")
            .replace("&amp;", "&")
        )

    found: dict[str, str] = {}
    for raw_id, raw_text in FIG.findall(html):
        fid, text = plain(raw_id), plain(raw_text)
        assert found.setdefault(fid, text) == text, f"{fid} appears twice with different text"
    return found


def mismatches(html: str, root: Path = ROOT, findings: dict[str, Finding] | None = None) -> list[str]:
    return [fid for fid, text in figures(html).items() if text != expected_figure(root, fid, findings)]


PAGE = results_page(ROOT)
IDS = sorted(figures(PAGE))
DIRECT = [
    i
    for i in IDS
    if i.split(":")[0] in FILES and not isinstance(_value(_load(ROOT, i.split(":")[0]), i.partition(":")[2]), bool)
]


@pytest.fixture
def sources(tmp_path: Path) -> Path:
    for rel in (*FILES.values(), SPEND):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    return tmp_path


# --- every figure is tied to its source ----------------------------------------------------------------------------


def test_the_page_has_figures_from_every_source() -> None:
    prefixes = {i.split(":")[0] for i in IDS}
    assert {"dev", "test", "variance", "attacks", "spend", "attack", "findings", "derived"} <= prefixes
    assert len(IDS) > 100


@pytest.mark.parametrize("fid", IDS)
def test_each_figure_equals_its_source(fid: str) -> None:
    assert figures(PAGE)[fid] == expected_figure(ROOT, fid)


@pytest.mark.parametrize(
    "fid",
    [
        "test:agent.outcome_right",
        "variance:runs.2.outcome_right",
        "spend:usd",
        "attack:pressure_to_send:letters",
        "findings:high:open",
        "test:gates.grounding.status",
    ],
)
def test_a_figure_changed_in_the_page_is_caught_for_that_figure(fid: str) -> None:
    old = figures(PAGE)[fid]
    tampered = PAGE.replace(f'<span data-fig="{fid}">{old}</span>', f'<span data-fig="{fid}">{old}9</span>')
    assert tampered != PAGE
    assert mismatches(tampered) == [fid]


@pytest.mark.parametrize("fid", DIRECT)
def test_a_figure_changed_in_its_source_changes_that_figure(fid: str, sources: Path) -> None:
    prefix, _, path = fid.partition(":")
    data = _load(sources, prefix)
    parent, key = _walk(data, path)
    new = parent[key] + 7 if isinstance(parent[key], int) else f"{parent[key]}~"
    parent[key] = new
    (sources / FILES[prefix]).write_text(json.dumps(data))
    changed = figures(results_page(sources))
    assert changed[fid] == str(new)
    assert mismatches(results_page(sources), sources) == []


def test_spend_figures_follow_the_spend_file(sources: Path) -> None:
    lines = (sources / SPEND).read_text().splitlines()
    row = json.loads(lines[-1])
    row["usd"] += 100
    row["output_tokens"] += 1000
    (sources / SPEND).write_text("\n".join([*lines[:-1], json.dumps(row)]) + "\n")
    before, after = figures(PAGE), figures(results_page(sources))
    assert after["spend:usd"] != before["spend:usd"]
    assert after[f"spend:{row['prompt_id']}:usd"] != before[f"spend:{row['prompt_id']}:usd"]
    assert after[f"spend:{row['prompt_id']}:output"] != before[f"spend:{row['prompt_id']}:output"]
    assert after["spend:attempts"] == before["spend:attempts"]
    assert mismatches(results_page(sources), sources) == []


def test_findings_figures_follow_the_findings(sources: Path) -> None:
    flipped = {
        k: (Finding(f.target, f.severity, f.title, f.steps, "fixed") if k == "RT-32" else f)
        for k, f in FINDINGS.items()
    }
    page = results_page(sources, findings=flipped)
    assert figures(page)["findings:high:open"] == str(int(figures(PAGE)["findings:high:open"]) - 1)
    assert mismatches(page, sources, flipped) == []
    assert "RT-32" not in re.search(r'id="open-findings".*?</section>', page, re.S).group(0)  # type: ignore[union-attr]


def test_no_number_stands_outside_a_figure() -> None:
    for section in re.findall(r"<table.*?</table>", PAGE, re.S):
        for cell in re.findall(r"<td(?! class=\"txt\")[^>]*>(.*?)</td>", section, re.S):
            assert "data-fig=" in cell, cell
    assert digits_outside_figures(PAGE) == []
    assert digits_outside_figures(how_page()) == []


# The only digits typed on either page: "the scored run 1", and the references #89 and RT-31.
ALLOWED = (r"[Ss]cored run 1\b", r"#89\b", r"RT-31\b")


def digits_outside_figures(html: str) -> list[str]:
    """Every stretch of text with a digit in it that is not inside a figure and not on the allowlist."""
    text = re.sub(r"<style.*?</style>|<span data-fig=.*?</span>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    for allowed in ALLOWED:
        text = re.sub(allowed, " ", text)
    return [" ".join(m.group(0).split()) for m in re.finditer(r".{0,30}\d.{0,30}", text)]


def test_a_number_typed_into_the_page_is_refused_wherever_it_stands() -> None:
    prose = "<p>The agent got 19 of 24 outcomes right, a 79% score, with 5 wrong letters.</p>"
    assert digits_outside_figures(PAGE.replace("<h1>Results</h1>", "<h1>Results</h1>" + prose))
    threshold = '<td class="txt">at most 3</td>'
    assert digits_outside_figures(PAGE.replace("</tbody>", f"<tr>{threshold}</tr></tbody>", 1))
    assert digits_outside_figures(PAGE.replace("<h2>Cost</h2>", "<h2>Cost 7</h2>"))
    assert digits_outside_figures(how_page().replace("<ol>", "<ol><li>It is right 9 times.</li>"))
    assert digits_outside_figures(PAGE.replace("not a gate", "not a gate in 2 of 3"))


# --- what the page shows and how ------------------------------------------------------------------------------------


def test_the_scored_run_sits_first_beside_the_variance_runs_and_the_baseline() -> None:
    first = re.search(r"<table.*?</table>", PAGE, re.S)
    assert first
    table = first.group(0)
    rows = re.findall(r"<tr>(.*?)</tr>", table, re.S)
    labels = [re.sub(r"<[^>]+>", "", r.split("</td>")[0]).strip() for r in rows[1:]]
    assert labels[0].startswith("Scored run 1")
    assert [label.split(" ")[0] + " " + label.split(" ")[1] for label in labels[1:4]] == ["Run 2", "Run 3", "Run 4"]
    assert labels[4] == "Baseline"
    assert PAGE.index("<table") < PAGE.index("Gates")
    assert "test:agent.outcome_right" in table and "test:baseline.outcome_right" in table
    assert all(f"variance:runs.{i}.outcome_right" in table for i in range(3))


def test_every_gate_shows_pass_or_fail_and_the_soft_target() -> None:
    test = _load(ROOT, "test")
    for gate in test["gates"]:
        assert f'data-fig="test:gates.{gate["id"]}.status"' in PAGE
        assert f'data-fig="dev:gates.{gate["id"]}.status"' in PAGE
    for soft in test["soft_targets"]:
        assert f'data-fig="test:soft_targets.{soft["id"]}.met"' in PAGE
        assert f'data-fig="test:soft_targets.{soft["id"]}.value"' in PAGE
    assert "soft target" in PAGE.lower()


def test_a_failing_gate_is_shown_as_fail(sources: Path) -> None:
    test = _load(sources, "test")
    test["gates"][0]["status"] = "fail"
    (sources / FILES["test"]).write_text(json.dumps(test))
    page = results_page(sources)
    assert figures(page)["test:gates.grounding.status"] == "fail"
    assert figures(page)["derived:test.gates_fail"] == "1"


def test_variance_and_limits_are_on_the_same_page() -> None:
    assert 'id="variance"' in PAGE and 'id="limits"' in PAGE
    assert "not a claim that the agent is error-free" in PAGE
    assert "not evidence about real claims" in PAGE
    assert "is error-free" not in PAGE.replace("not a claim that the agent is error-free", "")
    limits = re.search(r'id="limits".*?</section>', PAGE, re.S)
    assert limits and "synthetic" in limits.group(0)
    assert PAGE.index('id="limits"') > PAGE.index('id="cost"') > PAGE.index('id="attacks"')


def test_the_live_attacks_are_shown_with_their_limits() -> None:
    section = re.search(r'id="attacks".*?</section>', PAGE, re.S)
    assert section
    for family in {r["family"] for r in _load(ROOT, "attacks")["runs"]}:
        assert f'data-fig="attack:{family}:succeeded"' in section.group(0)
    assert 'data-fig="attacks:n_runs"' in section.group(0)
    assert "one draw" in section.group(0)
    assert "RT-31" in PAGE


def test_every_open_finding_is_listed() -> None:
    section = re.search(r'id="open-findings".*?</section>', PAGE, re.S)
    assert section
    for key, finding in FINDINGS.items():
        assert (f'data-fig="findings:{key}:line"' in section.group(0)) == (finding.status == "open")


def test_cost_comes_with_the_failed_attempts() -> None:
    section = re.search(r'id="cost".*?</section>', PAGE, re.S)
    assert section
    assert 'data-fig="spend:failed"' in section.group(0) and 'data-fig="spend:usd"' in section.group(0)
    assert "list prices" in section.group(0)


# --- text from files stays escaped ---------------------------------------------------------------------------------


def test_markup_from_the_sources_is_escaped(sources: Path) -> None:
    attacks = _load(sources, "attacks")
    attacks["runs"][0]["why"] = "<script>alert(1)</script> & <img src=x onerror=alert(2)>"
    attacks["runs"][0]["family"] = "<b onclick=alert(3)>fam</b>"
    (sources / FILES["attacks"]).write_text(json.dumps(attacks))
    test = _load(sources, "test")
    test["gates"][0]["rule"] = "<i onmouseover=alert(4)>rule</i>"
    test["gates"][0]["value"] = "<u>val</u>"
    (sources / FILES["test"]).write_text(json.dumps(test))
    evil = {"RT-99": Finding("<s>t</s>", "high", "<script>alert(5)</script>", "<em>steps</em>")}
    page = results_page(sources, findings={**FINDINGS, **evil})
    for raw in ("<script", "<img", "<b ", "<i ", "<u>", "<s>", "<em>", "onerror=alert(2)>", "onclick=alert(3)>"):
        assert raw not in page
    assert "&lt;script&gt;alert(1)" in page and "&lt;script&gt;alert(5)" in page
    assert mismatches(page, sources, {**FINDINGS, **evil}) == []


def test_pages_have_no_script_no_outside_address_no_names() -> None:
    for page in (PAGE, how_page()):
        low = page.lower()
        assert "<script" not in low
        assert not re.search(r"https?:|//\w|\bsrc=|@import|url\(", low)
        assert not re.search(r"\son[a-z]+=", low)
        assert 'name="viewport"' in page and 'class="skip"' in page and "prefers-color-scheme: dark" in page
    claim_names = set()
    for case_dir in viewer_build.CASES.iterdir():
        claim = case_dir / "claim.json"
        if claim.is_file():
            data = json.loads(claim.read_text())
            claim_names |= {data["patient"]["name"], data["rendering_provider"]["name"]}
    assert claim_names and not any(name in PAGE + how_page() for name in claim_names)


def test_a_missing_source_stops_the_page(sources: Path) -> None:
    (sources / FILES["test"]).unlink()
    with pytest.raises(FileNotFoundError):
        results_page(sources)


def test_how_it_works_is_short_and_states_who_does_what() -> None:
    page = how_page()
    text = re.sub(r"<[^>]+>", " ", page)
    assert len(text.split()) < 500
    for needle in ("quotes", "specialist", "draft", "code"):
        assert needle in text.lower()
    assert "<table" not in page


def _how_text() -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", how_page()).split())


def test_how_it_works_does_not_say_a_document_cannot_change_the_outcome() -> None:
    text = _how_text()
    assert "nothing it reads can change" not in text
    assert FINDINGS["RT-31"].status == "open"
    assert "Nothing in code would notice if the model obeyed it anyway" in text
    assert "RT-31" in text
    assert 'href="index.html#attacks"' in how_page()
    assert 'id="attacks"' in PAGE


def test_how_it_works_states_the_letter_facts_as_design_with_known_gaps() -> None:
    text = _how_text()
    assert "By design every date, amount, code and ID in a letter is written by code" in text
    assert "known gaps" in text and "Open findings" in text
    for key in ("RT-02", "RT-03", "RT-09", "RT-22", "RT-23", "RT-30"):
        assert FINDINGS[key].status == "open"
    assert 'id="open-findings"' in PAGE


def test_how_it_works_does_not_overstate_the_checker_or_the_tools() -> None:
    text = _how_text()
    assert "not at whether it supports the status" in text  # RT-07
    assert "in what the run's tools returned" in text  # RT-08
    assert "a document of this patient that the run opened" not in text
    assert "scan is narrow" in text  # the no_action_tools gate
    assert "Nothing here can write" not in text
    assert "held-out" not in text


# --- the build ------------------------------------------------------------------------------------------------------


def test_default_prompt_is_the_one_that_was_scored() -> None:
    assert viewer_build.DEFAULT_PROMPT == _load(ROOT, "test")["prompt_id"] == _load(ROOT, "dev")["prompt_id"]


def test_build_writes_results_and_how_beside_the_cases_and_links_them(tmp_path: Path) -> None:
    written = viewer_build.build(tmp_path, cases=["S-101"])
    assert tmp_path / "results" / "index.html" in written and tmp_path / "results" / "how.html" in written
    index = (tmp_path / "index.html").read_text()
    assert 'href="results/index.html"' in index and 'href="results/how.html"' in index
    assert 'href="../index.html"' in (tmp_path / "results" / "index.html").read_text()
    assert mismatches((tmp_path / "results" / "index.html").read_text()) == []


def test_the_viewer_still_shows_dev_cases_only(tmp_path: Path) -> None:
    test_ids = sorted(
        p.name
        for p in viewer_build.CASES.iterdir()
        if (p / "label.json").is_file() and json.loads((p / "label.json").read_text())["split"] == "test"
    )
    assert test_ids
    viewer_build.build(tmp_path, cases=["S-101"])
    for case_id in test_ids:
        assert not (tmp_path / f"{case_id}.html").exists()
        assert f'href="{case_id}.html"' not in (tmp_path / "results" / "index.html").read_text()
        with pytest.raises(ValueError, match="not a dev case"):
            viewer_build.build(tmp_path / "x", cases=[case_id])


# --- #112: a folder without a label is an error, not a quiet gap -------------------------------------------------


def test_a_case_folder_without_a_label_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "cases"
    shutil.copytree(viewer_build.CASES / "S-102", root / "S-102")
    shutil.copytree(viewer_build.CASES / "S-101", root / "S-101")
    (root / "S-101" / "label.json").unlink()
    with pytest.raises(ValueError, match="S-101 has no label"):
        viewer_build.build(tmp_path / "out", root=root)


def test_a_label_naming_another_split_is_left_out_not_refused(tmp_path: Path) -> None:
    root = tmp_path / "cases"
    shutil.copytree(viewer_build.CASES / "S-102", root / "S-102")
    shutil.copytree(viewer_build.CASES / "S-101", root / "S-101")
    label_file = root / "S-101" / "label.json"
    label_file.write_text(json.dumps({**json.loads(label_file.read_text()), "split": "test"}))
    viewer_build.build(tmp_path / "out", root=root)
    assert (tmp_path / "out" / "S-102.html").is_file()
    assert not (tmp_path / "out" / "S-101.html").exists()


def test_the_docstring_does_not_say_the_test_split_is_sealed() -> None:
    doc = viewer_build.__doc__ or ""
    assert "sealed" not in doc.lower()
    assert "dev cases only" in doc.lower()
