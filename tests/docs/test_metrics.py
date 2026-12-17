"""scripts/metrics.py turns a GitHub snapshot into the HARNESS.md numbers. No network: a fake snapshot."""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SPEC = importlib.util.spec_from_file_location("metrics", Path(__file__).parents[2] / "scripts" / "metrics.py")
assert SPEC and SPEC.loader
metrics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(metrics)
SHA = "a" * 40
NOW = datetime(2026, 12, 31, tzinfo=UTC)  # later than every timestamp below, so open spans never depend on the real clock


def run(snap: dict[str, Any]) -> dict[str, Any]:
    return metrics.compute(snap, NOW)


def issue(n: int, created: str, labels: list[str], body: str = "") -> dict[str, Any]:
    return {"number": n, "created_at": created, "labels": [{"name": x} for x in labels], "body": body}


def pr(n: int, story: int, created: str, merged: str | None, comments: list[str] | None = None) -> dict[str, Any]:
    return {"number": n, "body": f"Part of #{story}", "created_at": created, "merged_at": merged,
            "comments": [{"body": b, "created_at": created} for b in comments or []]}


def snapshot() -> dict[str, Any]:
    return {
        "issues": [
            issue(1, "2026-12-17T08:00:00Z", ["lane:docs"]),
            issue(2, "2026-12-17T08:00:00Z", ["lane:agent"]),
            issue(3, "2026-12-17T08:00:00Z", ["lane:review", "blocked:architect"]),
            issue(9, "2026-12-17T12:00:00Z", ["finding"], "Found in #10"),
            issue(8, "2026-12-17T08:30:00Z", ["finding"], "Found in #10"),
        ],
        "prs": [
            pr(10, 1, "2026-12-17T09:00:00Z", "2026-12-17T10:00:00Z",
               [f"VERDICT: CHANGES_REQUESTED {SHA}", f"VERDICT: CHANGES_REQUESTED {SHA}", f"VERDICT: APPROVED {SHA} tests=5"]),
            pr(11, 2, "2026-12-17T09:30:00Z", "2026-12-17T11:30:00Z", [f"VERDICT: APPROVED {SHA} tests=5"]),
            pr(12, 3, "2026-12-17T13:00:00Z", None),
        ],
    }


def test_hours_per_story_from_story_open_to_merge() -> None:
    out = run(snapshot())
    stories = {s["story"]: s for s in out["stories"]}
    assert stories[1]["hours_to_merge"] == 2.0
    assert stories[2]["hours_to_merge"] == 3.5
    assert stories[3]["hours_to_merge"] is None


def test_review_rounds_count_changes_requested_verdicts() -> None:
    stories = {s["story"]: s for s in run(snapshot())["stories"]}
    assert stories[1]["review_rounds"] == 2
    assert stories[2]["review_rounds"] == 0


def test_parallel_lanes_is_the_peak_of_overlapping_open_prs() -> None:
    assert run(snapshot())["max_parallel_lanes"] == 2


def test_stops_count_blocked_architect_issues() -> None:
    assert run(snapshot())["stops"] == 1


def test_findings_after_merge_ignore_findings_filed_before_the_merge() -> None:
    assert run(snapshot())["findings_after_merge"] == 1


def test_empty_snapshot_gives_zeros() -> None:
    out = run({"issues": [], "prs": []})
    assert out["stories"] == [] and out["max_parallel_lanes"] == 0 and out["stops"] == 0


def test_report_is_markdown_with_every_number() -> None:
    text = metrics.render(run(snapshot()))
    assert "| 1 |" in text and "Stops" in text and "Findings after merge" in text


def test_story_link_is_read_from_part_of() -> None:
    assert metrics.story_of({"body": "text\nPart of #42\n"}) == 42
    assert metrics.story_of({"body": "no link"}) is None


def with_prs(prs: list[dict[str, Any]], issues: list[dict[str, Any]]) -> dict[str, Any]:
    return {"issues": issues, "prs": prs}


def test_closed_unmerged_pr_ends_its_span_and_shows_closed() -> None:
    issues = [issue(1, "2026-12-17T08:00:00Z", ["lane:docs"]), issue(2, "2026-12-17T08:00:00Z", ["lane:agent"])]
    abandoned = {**pr(10, 1, "2026-12-17T09:00:00Z", None), "state": "CLOSED", "closed_at": "2026-12-17T09:30:00Z"}
    redo = pr(11, 1, "2026-12-17T12:00:00Z", "2026-12-17T13:00:00Z")
    other = pr(12, 2, "2026-12-17T20:00:00Z", "2026-12-17T21:00:00Z")
    out = run(with_prs([abandoned, redo, other], issues))
    assert out["max_parallel_lanes"] == 1
    assert "| closed |" in metrics.render(out)


def test_unlinked_pr_is_not_a_lane() -> None:
    issues = [issue(1, "2026-12-17T08:00:00Z", ["lane:docs"])]
    prs = [pr(10, 1, "2026-12-17T09:00:00Z", "2026-12-17T10:00:00Z"),
           {**pr(30, 1, "2026-12-17T09:00:00Z", "2026-12-17T10:00:00Z"), "body": "Records for wave 1"}]
    assert run(with_prs(prs, issues))["max_parallel_lanes"] == 1


def test_back_to_back_prs_in_two_lanes_do_not_overlap() -> None:
    issues = [issue(1, "2026-12-17T08:00:00Z", ["lane:docs"]), issue(2, "2026-12-17T08:00:00Z", ["lane:agent"])]
    prs = [pr(10, 1, "2026-12-17T09:00:00Z", "2026-12-17T10:00:00Z"), pr(11, 2, "2026-12-17T10:00:00Z", "2026-12-17T11:00:00Z")]
    assert run(with_prs(prs, issues))["max_parallel_lanes"] == 1


def test_two_prs_in_one_lane_count_as_one_lane() -> None:
    issues = [issue(1, "2026-12-17T08:00:00Z", ["lane:docs"]), issue(2, "2026-12-17T08:00:00Z", ["lane:docs"])]
    prs = [pr(10, 1, "2026-12-17T09:00:00Z", "2026-12-17T11:00:00Z"), pr(11, 2, "2026-12-17T09:30:00Z", "2026-12-17T10:30:00Z")]
    assert run(with_prs(prs, issues))["max_parallel_lanes"] == 1


def test_found_in_without_finding_label_is_not_a_finding() -> None:
    snap = snapshot()
    snap["issues"] = [issue(1, "2026-12-17T08:00:00Z", ["lane:docs"]), issue(9, "2026-12-17T12:00:00Z", ["chore"], "Found in #10"),
                      issue(7, "2026-12-17T12:00:00Z", ["finding"], "no link")]
    assert run(snap)["findings_after_merge"] == 0


def test_verdict_line_must_match_exactly_to_count_as_a_round() -> None:
    bad = [f"VERDICT: CHANGES_REQUESTED {SHA}0", f"VERDICT: CHANGES_REQUESTED {SHA}ZZZ", f"note\nVERDICT: CHANGES_REQUESTED {SHA}"]
    snap = with_prs([pr(10, 1, "2026-12-17T09:00:00Z", "2026-12-17T10:00:00Z", bad)], [issue(1, "2026-12-17T08:00:00Z", ["lane:docs"])])
    assert run(snap)["stories"][0]["review_rounds"] == 0


def test_hours_start_at_first_dispatch_not_issue_creation() -> None:
    created = issue(19, "2026-12-17T08:00:00Z", ["lane:docs"])
    created["comments"] = [
        {"body": "DISPATCH builder lane:docs round=1 at 2026-12-17T22:00:00Z", "created_at": "2026-12-17T22:00:05Z"},
        {"body": "DISPATCH builder lane:docs round=2 at 2026-12-18T01:00:00Z", "created_at": "2026-12-18T01:00:05Z"},
    ]
    snap = with_prs([pr(30, 19, "2026-12-17T22:20:00Z", "2026-12-17T23:00:00Z")], [created])
    assert run(snap)["stories"][0]["hours_to_merge"] == 1.0


def test_verdict_with_tests_count_is_a_round_like_merge_pr() -> None:
    snap = with_prs([pr(10, 1, "2026-12-17T09:00:00Z", "2026-12-17T10:00:00Z", [f"VERDICT: CHANGES_REQUESTED {SHA} tests=5"])],
                    [issue(1, "2026-12-17T08:00:00Z", ["lane:docs"])])
    assert run(snap)["stories"][0]["review_rounds"] == 1


def test_fetch_maps_gh_json_fields(monkeypatch: Any) -> None:
    def fake(*args: str) -> Any:
        if args[0] == "label":
            return [{"name": "finding"}]
        if args[0] == "issue":
            return [{"number": 1, "createdAt": "2026-12-17T08:00:00Z", "labels": [{"name": "lane:docs"}], "body": "",
                     "comments": [{"body": "DISPATCH builder lane:docs round=1 at 2026-12-17T08:30:00Z", "createdAt": "2026-12-17T08:30:01Z"}]}]
        return [{"number": 10, "body": "Part of #1", "createdAt": "2026-12-17T09:00:00Z", "mergedAt": None, "state": "CLOSED",
                 "closedAt": "2026-12-17T09:30:00Z", "comments": [{"body": "hi", "createdAt": "2026-12-17T09:10:00Z"}]},
                {"number": 11, "body": "Part of #1", "createdAt": "2026-12-17T10:00:00Z", "mergedAt": "2026-12-17T12:30:00Z",
                 "state": "MERGED", "closedAt": "2026-12-17T12:30:00Z", "comments": []}]

    monkeypatch.setattr(metrics, "gh", fake)
    out = run(metrics.fetch())
    assert out["stories"][0]["state"] == "closed" and out["max_parallel_lanes"] == 1
    assert out["stories"][0]["hours_to_merge"] is None
    assert out["stories"][1]["hours_to_merge"] == 4.0  # from the 08:30 DISPATCH comment, not the 08:00 creation or 10:00 PR open


def test_findings_after_merge_not_measured_without_finding_label_in_repo() -> None:
    snap = snapshot()
    snap["labels"] = ["lane:docs", "blocked:architect"]
    out = run(snap)
    assert out["findings_after_merge"] is None
    assert "not measured" in metrics.render(out)


def test_findings_after_merge_not_measured_when_no_issue_has_the_label() -> None:
    snap = snapshot()
    snap["labels"] = ["finding"]
    snap["issues"] = [i for i in snap["issues"] if "finding" not in [x["name"] for x in i["labels"]]]
    assert run(snap)["findings_after_merge"] is None


def test_findings_after_merge_zero_is_printed_as_zero_when_measured() -> None:
    snap = snapshot()
    snap["labels"] = ["finding"]
    snap["issues"] = [i for i in snap["issues"] if i["number"] != 9]  # only the pre-merge finding (#8) remains
    out = run(snap)
    assert out["findings_after_merge"] == 0
    assert "Findings after merge: 0" in metrics.render(out)


def test_finding_that_names_the_story_issue_counts_after_the_story_merges() -> None:
    snap = snapshot()
    snap["issues"].append(issue(30, "2026-12-17T12:00:00Z", ["finding"], "Found in #1"))
    snap["issues"].append(issue(31, "2026-12-17T09:30:00Z", ["finding"], "Found in #1"))  # before the 10:00 merge
    assert run(snap)["findings_after_merge"] == 2  # #30 plus the snapshot's own #9; #31 and #8 came before the merge


def dispatch_story(text: str) -> list[dict[str, Any]]:
    return [{**issue(1, "2026-12-17T08:00:00Z", ["lane:docs"]), "comments": [{"body": text, "created_at": "2026-12-17T09:00:03Z"}]}]


def test_hours_start_at_the_dispatch_comment_github_time_not_the_typed_time() -> None:
    for typed in ("2026-12-17T05:00:00", "soon", "2026-12-17T03:00:00Z"):
        snap = with_prs([pr(10, 1, "2026-12-17T09:30:00Z", "2026-12-17T10:00:00Z")], dispatch_story(f"DISPATCH builder lane:docs round=1 at {typed}"))
        assert run(snap)["stories"][0]["hours_to_merge"] == 1.0


def test_stop_label_removed_later_is_not_counted_so_the_label_must_stay() -> None:
    snap = with_prs([], [issue(40, "2026-12-17T10:00:00Z", ["blocked:architect"]), issue(41, "2026-12-17T10:00:00Z", [])])
    assert run(snap)["stops"] == 1


def test_finding_against_a_story_uses_its_earliest_merge_in_either_pr_order() -> None:
    issues = [issue(1, "2026-12-17T08:00:00Z", ["lane:docs"]), issue(5, "2026-12-17T12:00:00Z", ["finding"], "Found in #1")]
    first = pr(10, 1, "2026-12-17T09:00:00Z", "2026-12-17T10:00:00Z")
    follow_up = pr(11, 1, "2026-12-17T13:00:00Z", "2026-12-17T14:00:00Z")
    for order in ([first, follow_up], [follow_up, first]):
        assert run(with_prs(order, issues))["findings_after_merge"] == 1


def test_dispatch_line_with_extra_text_still_starts_the_clock() -> None:
    for text in ("DISPATCH builder lane:docs round=1 at 2026-12-17T09:00:00Z. Orchestrator checked prices.", "DISPATCH builder lane:docs round=1 (resume) at 2026-12-17T09:00:00Z"):
        snap = with_prs([pr(10, 1, "2026-12-17T09:30:00Z", "2026-12-17T10:00:00Z")], dispatch_story(text))
        assert run(snap)["stories"][0]["hours_to_merge"] == 1.0


def test_redteam_dispatch_line_starts_the_clock() -> None:
    snap = with_prs([pr(10, 1, "2026-12-17T09:30:00Z", "2026-12-17T10:00:00Z")], dispatch_story("DISPATCH redteam lane:redteam round=1 at 2026-12-17T09:00:00Z"))
    assert run(snap)["stories"][0]["hours_to_merge"] == 1.0


def test_only_lane_dispatch_comments_start_the_clock() -> None:
    early = {"body": "DISPATCH reviewer PR #10 at 2026-12-17T08:10:00Z", "created_at": "2026-12-17T08:10:00Z"}
    chatter = {"body": "DISPATCH of the plan is next", "created_at": "2026-12-17T08:20:00Z"}
    story = dispatch_story("DISPATCH builder lane:docs round=1 at 2026-12-17T09:00:00Z")
    story[0]["comments"] = [early, chatter, *story[0]["comments"]]
    assert run(with_prs([pr(10, 1, "2026-12-17T09:30:00Z", "2026-12-17T10:00:00Z")], story))["stories"][0]["hours_to_merge"] == 1.0
