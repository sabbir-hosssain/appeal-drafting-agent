"""scripts/metrics.py turns a GitHub snapshot into the HARNESS.md numbers. No network: a fake snapshot."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

SPEC = importlib.util.spec_from_file_location("metrics", Path(__file__).parents[2] / "scripts" / "metrics.py")
assert SPEC and SPEC.loader
metrics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(metrics)
SHA = "a" * 40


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
    out = metrics.compute(snapshot())
    stories = {s["story"]: s for s in out["stories"]}
    assert stories[1]["hours_to_merge"] == 2.0
    assert stories[2]["hours_to_merge"] == 3.5
    assert stories[3]["hours_to_merge"] is None


def test_review_rounds_count_changes_requested_verdicts() -> None:
    stories = {s["story"]: s for s in metrics.compute(snapshot())["stories"]}
    assert stories[1]["review_rounds"] == 2
    assert stories[2]["review_rounds"] == 0


def test_parallel_lanes_is_the_peak_of_overlapping_open_prs() -> None:
    assert metrics.compute(snapshot())["max_parallel_lanes"] == 2


def test_stops_count_blocked_architect_issues() -> None:
    assert metrics.compute(snapshot())["stops"] == 1


def test_findings_after_merge_ignore_findings_filed_before_the_merge() -> None:
    assert metrics.compute(snapshot())["findings_after_merge"] == 1


def test_empty_snapshot_gives_zeros() -> None:
    out = metrics.compute({"issues": [], "prs": []})
    assert out["stories"] == [] and out["max_parallel_lanes"] == 0 and out["stops"] == 0


def test_report_is_markdown_with_every_number() -> None:
    text = metrics.render(metrics.compute(snapshot()))
    assert "| 1 |" in text and "Stops" in text and "Findings after merge" in text


def test_story_link_is_read_from_part_of() -> None:
    assert metrics.story_of({"body": "text\nPart of #42\n"}) == 42
    assert metrics.story_of({"body": "no link"}) is None
