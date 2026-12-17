#!/usr/bin/env python3
"""Builds the numbers for docs/HARNESS.md from GitHub records: `uv run python scripts/metrics.py [--snapshot file.json]`.

Nobody types these numbers. Read-only: it calls `gh` to list issues, pull requests and their comments, and prints Markdown.
Definitions:
  hours to merge   first `DISPATCH builder lane:<lane> round=<n> at <time>` comment on the story issue (the issue's
                   creation if there is none) -> its pull request ("Part of #N") merged
  review rounds    reviewer comments whose first line is `VERDICT: CHANGES_REQUESTED <sha>`, per pull request
  parallel lanes   most distinct lanes (label `lane:*` on the story) with a pull request open at the same moment
  stops            issues labelled `blocked:architect` now, so the orchestrator must never remove that label
  (hours start: the GitHub creation time of the first DISPATCH comment; the time typed in its text is ignored)
  findings after   issues labelled `finding` whose body says `Found in #N`, filed after story or PR N merged.
                   Printed as "not measured" when the repo has no `finding` label or no issue carries it, so 0 never
                   means "nobody looked". The orchestrator files each post-merge defect as an issue labelled `finding`
                   whose body says `Found in #N`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import UTC, datetime
from typing import Any

PART_OF = re.compile(r"^Part of #(\d+)", re.M)
FOUND_IN = re.compile(r"Found in #(\d+)")
CHANGES = re.compile(r"\AVERDICT: CHANGES_REQUESTED [0-9a-f]{40}(?: tests=\d+)?\s*$", re.M)  # same line shape as merge_pr.py
DISPATCH = re.compile(r"^DISPATCH builder lane:\S+ round=\d+\b", re.M)  # prefix only: the time comes from GitHub, extra text is fine


def started_at(story: dict[str, Any] | None, fallback: datetime) -> datetime:
    """The first `DISPATCH builder ...` comment on the story issue; the issue's creation if there is none."""
    times = [when(c["created_at"]) for c in (story or {}).get("comments", []) if DISPATCH.search(c["body"])]
    return min(times) if times else fallback


def when(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC)


def labels(item: dict[str, Any]) -> list[str]:
    return [x["name"] if isinstance(x, dict) else x for x in item.get("labels", [])]


def story_of(pull: dict[str, Any]) -> int | None:
    found = PART_OF.search(pull.get("body") or "")
    return int(found.group(1)) if found else None


def lane_of(story: dict[str, Any] | None) -> str:
    lanes = [x for x in labels(story or {}) if x.startswith("lane:")]
    return lanes[0] if lanes else "lane:unknown"


def peak_lanes(spans: list[tuple[datetime, datetime, str]]) -> int:
    """Most distinct lanes open at once. At the same instant a close is counted before an open."""
    edges = [(a, 1, lane) for a, _, lane in spans] + [(b, -1, lane) for _, b, lane in spans]
    open_by_lane: dict[str, int] = {}
    peak = 0
    for _, step, lane in sorted(edges, key=lambda e: (e[0], e[1])):
        open_by_lane[lane] = open_by_lane.get(lane, 0) + step
        peak = max(peak, sum(1 for n in open_by_lane.values() if n > 0))
    return peak


def compute(snap: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    issues = {i["number"]: i for i in snap["issues"]}
    stories: list[dict[str, Any]] = []
    spans: list[tuple[datetime, datetime, str]] = []
    merged_at: dict[int, datetime] = {}
    for pull in snap["prs"]:
        story = story_of(pull)
        opened = when(pull["created_at"])
        merged = when(pull["merged_at"]) if pull.get("merged_at") else None
        if merged:
            merged_at[pull["number"]] = merged
            if story is not None:
                merged_at[story] = min(merged, merged_at.get(story, merged))  # earliest merge, whatever the list order
        started = started_at(issues.get(story), when(issues[story]["created_at"]) if story in issues else opened)
        lane = lane_of(issues.get(story))
        rounds = sum(1 for c in pull.get("comments", []) if CHANGES.search(c["body"]))
        hours = round((merged - started).total_seconds() / 3600, 2) if merged else None
        closed = pull.get("closed_at") if pull.get("state", "").upper() == "CLOSED" and not merged else None
        state = "merged" if merged else "closed" if closed else "open"
        stories.append({"story": story, "pr": pull["number"], "lane": lane, "review_rounds": rounds, "hours_to_merge": hours,
                        "state": state})
        if story is not None:  # a PR with no `Part of #N` is not a lane
            spans.append((opened, merged or (when(closed) if closed else now), lane))
    stops = sum(1 for i in issues.values() if "blocked:architect" in labels(i))
    measured = "finding" in snap.get("labels", ["finding"]) and any("finding" in labels(i) for i in issues.values())
    late = 0
    for i in issues.values():
        found = FOUND_IN.search(i.get("body") or "")
        if "finding" in labels(i) and found and int(found.group(1)) in merged_at:
            late += when(i["created_at"]) > merged_at[int(found.group(1))]
    return {"stories": sorted(stories, key=lambda s: s["pr"]), "max_parallel_lanes": peak_lanes(spans), "stops": stops,
            "findings_after_merge": late if measured else None}


def render(out: dict[str, Any]) -> str:
    rows = ["| Story | PR | Lane | Hours to merge | Review rounds |", "|---|---|---|---|---|"]
    for s in out["stories"]:
        hours = s["state"] if s["hours_to_merge"] is None else s["hours_to_merge"]
        rows.append(f"| {s['story']} | {s['pr']} | {s['lane']} | {hours} | {s['review_rounds']} |")
    late = out["findings_after_merge"]
    late = "not measured (no `finding` label in the repo, or no issue has it yet)" if late is None else late
    rows += ["", f"- Most lanes in parallel: {out['max_parallel_lanes']}", f"- Stops for the architect: {out['stops']}",
             f"- Findings after merge: {late}"]
    return "\n".join(rows) + "\n"


def gh(*args: str) -> Any:
    done = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if done.returncode:
        raise SystemExit(f"metrics: gh failed: {done.stderr.strip()[:200]}")
    return json.loads(done.stdout)


def fetch() -> dict[str, Any]:
    issues = gh("issue", "list", "--state", "all", "--limit", "1000", "--json", "number,createdAt,labels,body,comments")
    prs = gh("pr", "list", "--state", "all", "--limit", "1000", "--json", "number,body,createdAt,mergedAt,state,closedAt,comments")
    names = [x["name"] for x in gh("label", "list", "--limit", "1000", "--json", "name")]
    return {
        "labels": names,
        "issues": [{**i, "created_at": i["createdAt"],
                    "comments": [{"body": c["body"], "created_at": c["createdAt"]} for c in i["comments"]]} for i in issues],
        "prs": [{**p, "created_at": p["createdAt"], "merged_at": p["mergedAt"], "closed_at": p["closedAt"],
                 "comments": [{"body": c["body"], "created_at": c["createdAt"]} for c in p["comments"]]} for p in prs],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the HARNESS.md numbers from GitHub records.")
    parser.add_argument("--snapshot", help="read a saved JSON snapshot instead of calling gh")
    args = parser.parse_args()
    if args.snapshot:
        with open(args.snapshot) as handle:
            snap = json.load(handle)
    else:
        snap = fetch()
    print(render(compute(snap)))


if __name__ == "__main__":
    main()
