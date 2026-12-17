#!/usr/bin/env python3
"""The only way an agent merges a pull request: `uv run python scripts/merge_pr.py <number> [--dry-run]`.

Every check reads GitHub, never an agent's report. One failed check refuses the merge, and all failures are printed.
  1. open, not a draft, based on main, up to date and mergeable
  2. every required check succeeded on the head commit
  3. the newest reviewer verdict for that exact commit approves it: a comment whose first line is
     `VERDICT: APPROVED <full sha> tests=<count>` (or `VERDICT: CHANGES_REQUESTED <full sha>`)
  4. no protected path is touched; no test is removed, skipped or marked xfail. Text that only names a skip, such as
     a string in a table of attacks, is told from a real one by parsing the file before and after
  5. the body says `Part of #N` and has no closing keyword
The merge names the head commit, so a push between the check and the merge makes GitHub refuse it.
Protected (.claude/protected-paths.txt). Limit: builder and reviewer share one GitHub account, so GitHub cannot prove
which agent wrote a verdict.
"""

from __future__ import annotations

import argparse
import ast
import base64
import binascii
import fnmatch
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPO = "repos/{owner}/{repo}"  # gh fills these in from the checkout
REQUIRED = ("lint", "test", "oracle-conformance", "guards", "redaction", "protected-paths")
VERDICT = re.compile(r"\AVERDICT: (APPROVED|CHANGES_REQUESTED) ([0-9a-f]{40})(?: tests=(\d+))?\s*$", re.M)
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#\d+", re.I)
REMOVED_TEST = re.compile(r"^-\s*(?:async\s+)?def (test_\w+)", re.M)
ADDED_TEST = re.compile(r"^\+\s*(?:async\s+)?def (test_\w+)", re.M)
DISABLED = re.compile(r"^\+.*(?:pytest\.(?:mark\.)?(?:skip|xfail|skipif)|unittest\.skip|collect_ignore|--deselect)", re.M)
SWITCHES = {"skip", "skipif", "xfail", "importorskip", "skipTest", "skipIf", "skipUnless", "collect_ignore", "collect_ignore_glob"}
Api = Callable[..., Any]


def gh(path: str, *args: str) -> Any:
    done = subprocess.run(["gh", "api", path, *args], capture_output=True, text=True, check=False)
    if done.returncode:
        raise SystemExit(f"merge: GitHub call failed for {path}: {done.stderr.strip()[:200]}")
    return json.loads(done.stdout) if done.stdout.strip() else None


def protected() -> list[str]:
    lines = (ROOT / ".claude" / "protected-paths.txt").read_text().splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def pages(api: Api, path: str, key: str | None = None) -> list[Any]:
    found: list[Any] = []
    for page in range(1, 31):
        got = api(f"{path}?per_page=100&page={page}")
        items = got[key] if key else got
        found += items
        if len(items) < 100:
            return found
    raise SystemExit(f"merge: too many results for {path}")


def held_out() -> set[str]:
    """Files of the sealed split. CI's protected-paths check lets them in only when they match their fingerprints."""
    manifest = ROOT / "data" / "holdout" / "manifest.json"
    return {f"data/scenarios/{n}" for n in json.loads(manifest.read_text())["files"]} if manifest.exists() else set()


def problems(number: int, api: Api, patterns: list[str]) -> tuple[list[str], str]:
    pull = api(f"{REPO}/pulls/{number}")
    head, bad = pull["head"]["sha"], []
    if pull["state"] != "open" or pull["draft"]:
        bad.append("the pull request is not open and ready")
    if pull["base"]["ref"] != "main":
        bad.append(f"it is based on {pull['base']['ref']}, not main")
    if pull.get("mergeable_state") != "clean":
        bad.append(f"GitHub says its state is {pull.get('mergeable_state')!r}, not 'clean'")
    newest: dict[str, dict[str, Any]] = {}
    for run in pages(api, f"{REPO}/commits/{head}/check-runs", "check_runs"):
        if run["name"] not in newest or run["id"] > newest[run["name"]]["id"]:
            newest[run["name"]] = run
    for name in REQUIRED:
        if newest.get(name, {}).get("conclusion") != "success":
            bad.append(f"check {name} has not succeeded on {head[:7]}")
    verdicts = [(c["id"], m) for c in pages(api, f"{REPO}/issues/{number}/comments")
                if (m := VERDICT.match(c["body"].replace("\r", ""))) and m[2] == head]  # fmt: skip
    last = max(verdicts, key=lambda v: v[0])[1] if verdicts else None
    if last is None:
        bad.append(f"no reviewer verdict names the head commit {head[:7]}")
    elif last[1] != "APPROVED" or not last[3]:
        bad.append("the newest verdict for the head commit is not an approval with a test count")
    files = pages(api, f"{REPO}/pulls/{number}/files")
    for item in files:
        for path in filter(None, (item["filename"], item.get("previous_filename"))):
            if path not in held_out() and any(fnmatch.fnmatch(path, p) for p in patterns):
                bad.append(f"protected path {path}: this needs the architect")
        if item["filename"].startswith("tests/") or (item.get("previous_filename") or "").startswith("tests/"):
            bad += test_problems(item, lambda path, ref: source(api, path, ref), (pull["base"].get("sha", "main"), head))
        if item["filename"] in ("pyproject.toml", "conftest.py") and DISABLED.search(item.get("patch") or ""):
            bad.append(f"{item['filename']} turns tests off")
    body = pull.get("body") or ""
    if not re.search(r"\bPart of #\d+", body):
        bad.append("the body does not say 'Part of #N'")
    if CLOSING.search(body):
        bad.append("the body uses a closing keyword")
    return bad, head


def source(api: Api, path: str, ref: str) -> str | None:
    """A file's text at a commit, or None when GitHub doesn't give it."""
    got = api(f"{REPO}/contents/{path}?ref={ref}")
    try:
        return base64.b64decode(got["content"]).decode()
    except (KeyError, TypeError, binascii.Error, UnicodeDecodeError):
        return None


def switches(text: str) -> Counter[str]:
    """Each place where the code itself, not a string or a comment, could turn a test off."""
    tree = ast.parse(text)
    handled = {id(n) for h in ast.walk(tree) if isinstance(h, ast.ExceptHandler) and h.type for n in ast.walk(h.type)}  # except pytest.skip.Exception
    found: Counter[str] = Counter()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in SWITCHES and id(node) not in handled:
            found[node.attr] += 1
        elif isinstance(node, ast.Name) and node.id in SWITCHES:
            found[node.id] += 1
        elif isinstance(node, ast.alias) and node.name in SWITCHES:
            found[node.name] += 1
    return found


def only_text(item: dict[str, Any], read: Callable[[str, str], str | None], refs: tuple[str, str]) -> bool:
    """True when the matched lines only mention a skip: the code holds no more of them than before. Any doubt is False."""
    name = item["filename"]
    if not name.endswith(".py") or name.endswith("conftest.py"):
        return False
    after = read(name, refs[1])
    before = "" if item["status"] == "added" else read(item.get("previous_filename") or name, refs[0])
    if after is None or before is None:
        return False
    try:
        return not switches(after) - switches(before)
    except (SyntaxError, ValueError):
        return False


def test_problems(item: dict[str, Any], read: Callable[[str, str], str | None] = lambda path, ref: None,
                  refs: tuple[str, str] = ("", "")) -> list[str]:  # fmt: skip
    name, patch = item["filename"], item.get("patch")
    if item["status"] == "removed":
        return [f"test file {name} is deleted"]
    if patch is None:
        return [] if item["status"] == "renamed" and not item["changes"] else [f"GitHub shows no diff for {name}; a person must look"]
    gone = set(REMOVED_TEST.findall(patch)) - set(ADDED_TEST.findall(patch))
    out = [f"{name} removes {', '.join(sorted(gone))}"] if gone else []
    return out + ([f"{name} skips or xfails a test"] if DISABLED.search(patch) and not only_text(item, read, refs) else [])


def main(argv: list[str] | None = None, api: Api = gh) -> int:
    parser = argparse.ArgumentParser(prog="merge_pr.py")
    parser.add_argument("number", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    bad, head = problems(args.number, api, protected())
    if bad:
        print(f"merge: REFUSED #{args.number} at {head[:7]}\n  - " + "\n  - ".join(dict.fromkeys(bad)))
        return 1
    if args.dry_run:
        print(f"merge: #{args.number} at {head[:7]} passes every check (dry run, not merged)")
        return 0
    done = api(f"{REPO}/pulls/{args.number}/merge", "-X", "PUT", "-f", "merge_method=squash", "-f", f"sha={head}")
    if not (done or {}).get("merged"):
        print(f"merge: GitHub did not merge #{args.number}")
        return 1
    print(f"merge: #{args.number} merged as {done['sha']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
