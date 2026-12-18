#!/usr/bin/env python3
"""The sealed test split.

  seal <folder>   architect only, before the build: encrypt the held-out scenarios and commit their fingerprints
  freeze          record the fingerprints of the prompt, agent, baseline, policies, scorer and gates about to be judged
  open            once: check the freeze, decrypt into data/scenarios/, write data/holdout/OPENED.json
  check           CI: once opened, nothing frozen may change and the opened files must match their fingerprints

The key is a file outside the repo (~/.appeal-holdout-key). The seal keeps builders from reading or searching the test
files by accident; it is not protection from someone with the key.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY = Path(os.environ.get("APPEAL_HOLDOUT_KEY_FILE", Path.home() / ".appeal-holdout-key"))
FROZEN = ("prompts/*.md", "src/appeals/*.py", "src/appeals/agent/*.py", "data/policies/*.yaml", "scoring/gates.yaml",
          "scoring/run.py", "docs/LABELING.md")  # fmt: skip


def paths(root: Path) -> dict[str, Path]:
    h = root / "data" / "holdout"
    return {"sealed": h / "test.sealed", "manifest": h / "manifest.json", "freeze": h / "freeze.json",
            "opened": h / "OPENED.json", "scenarios": root / "data" / "scenarios"}  # fmt: skip


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def fingerprints(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for g in FROZEN for p in sorted(root.glob(g))}


def seal(folder: Path, root: Path = ROOT, key: Path = KEY) -> str:
    from cryptography.fernet import Fernet

    p, files = paths(root), sorted(folder.glob("S-*.yaml"))
    if not files or p["sealed"].exists():
        raise SystemExit("holdout: nothing to seal, or already sealed")
    if not key.exists():
        key.write_bytes(Fernet.generate_key())
        key.chmod(0o600)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for f in files:
            info = tarfile.TarInfo(f.name)
            info.size = f.stat().st_size
            tar.addfile(info, io.BytesIO(f.read_bytes()))
    p["sealed"].parent.mkdir(parents=True, exist_ok=True)
    p["sealed"].write_bytes(Fernet(key.read_bytes()).encrypt(buffer.getvalue()))
    dump(p["manifest"], {"files": {f.name: sha(f.read_bytes()) for f in files}, "sealed_sha256": sha(p["sealed"].read_bytes())})
    return f"holdout: {len(files)} files sealed"


def freeze(root: Path = ROOT) -> str:
    p = paths(root)
    if p["opened"].exists():
        raise SystemExit("holdout: already opened; the freeze cannot change")
    dump(p["freeze"], fingerprints(root))
    return "holdout: frozen; commit data/holdout/freeze.json, merge it, then run `open` once"


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


def open_once(root: Path = ROOT, key: Path = KEY) -> str:
    from cryptography.fernet import Fernet

    p = paths(root)
    if p["opened"].exists():
        raise SystemExit("holdout: already opened once")
    if not p["freeze"].exists() or load(p["freeze"]) != fingerprints(root):
        raise SystemExit("holdout: the frozen files changed since `freeze`, or nothing is frozen")
    name = p["freeze"].relative_to(root).as_posix()
    if subprocess.run(["git", "diff", "--quiet", "origin/main", "--", name], cwd=root, check=False).returncode \
            or not git(root, "ls-tree", "origin/main", name):
        raise SystemExit("holdout: the freeze is not on origin/main yet; it must pass review and CI first")
    manifest = load(p["manifest"])
    if sha(p["sealed"].read_bytes()) != manifest["sealed_sha256"]:
        raise SystemExit("holdout: the sealed file was changed")
    with tarfile.open(fileobj=io.BytesIO(Fernet(key.read_bytes()).decrypt(p["sealed"].read_bytes()))) as tar:
        for name, want in manifest["files"].items():
            member = tar.extractfile(name)
            assert member
            data = member.read()
            if sha(data) != want:
                raise SystemExit(f"holdout: {name} does not match its fingerprint")
            (p["scenarios"] / name).write_bytes(data)
    dump(p["opened"], {"freeze_sha256": sha(p["freeze"].read_bytes()), "opened_at_commit": git(root, "rev-parse", "HEAD")})
    return f"holdout: {len(manifest['files'])} files opened; the agent, baseline and gates are now fixed"


def check(root: Path = ROOT) -> str:
    p = paths(root)
    manifest = load(p["manifest"])
    if sha(p["sealed"].read_bytes()) != manifest["sealed_sha256"]:
        raise SystemExit("holdout: the sealed file was changed")
    present = [n for n in manifest["files"] if (p["scenarios"] / n).exists()]
    if not p["opened"].exists():
        if present:
            raise SystemExit("holdout: test files are in the repo before the split was opened")
        return "holdout: sealed"
    if sha(p["freeze"].read_bytes()) != load(p["opened"])["freeze_sha256"] or load(p["freeze"]) != fingerprints(root):
        raise SystemExit("holdout: a frozen file changed after the test split was opened")
    if any(sha((p["scenarios"] / n).read_bytes()) != h for n, h in manifest["files"].items()):
        raise SystemExit("holdout: an opened test file was changed")
    return "holdout: opened once, and nothing frozen has changed"


if __name__ == "__main__":
    command, rest = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    actions = {"seal": lambda: seal(Path(rest[0])), "freeze": freeze, "open": open_once, "check": check}
    if command not in actions:
        sys.exit(__doc__)
    print(actions[command]())
