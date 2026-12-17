"""Hash-chained log of human decisions.

Each entry holds the hash of the one before it, so editing or dropping a line breaks the chain.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

DECISIONS = ("accept", "edit", "reject")
GENESIS = "0" * 64


@dataclass(frozen=True)
class Entry:
    seq: int
    ts: str
    case_id: str
    decision: str
    reason: str
    generated_sha256: str
    edited_sha256: str | None
    changed_facts: list[dict] = field(default_factory=list)
    prev_hash: str = GENESIS
    hash: str = ""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _entry_hash(body: dict) -> str:
    payload = {k: v for k, v in body.items() if k != "hash"}
    return _sha(json.dumps(payload, sort_keys=True, separators=(",", ":")))


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


class AuditLog:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def append(
        self,
        case_id: str,
        decision: str,
        reason: str,
        generated: str,
        edited: str | None = None,
        changed_facts: list[dict] | None = None,
    ) -> Entry:
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {DECISIONS}")
        if not reason.strip():
            raise ValueError("a reason is required")
        verify(self.path)
        rows = _read(self.path)
        entry = Entry(
            seq=len(rows) + 1,
            ts=datetime.now(UTC).isoformat(timespec="seconds"),
            case_id=case_id,
            decision=decision,
            reason=reason.strip(),
            generated_sha256=_sha(generated),
            edited_sha256=_sha(edited) if edited is not None else None,
            changed_facts=changed_facts or [],
            prev_hash=rows[-1]["hash"] if rows else GENESIS,
        )
        body = asdict(entry)
        body["hash"] = _entry_hash(body)
        with self.path.open("a") as fh:
            fh.write(json.dumps(body, sort_keys=True) + "\n")
        return Entry(**body)


def verify(path: Path) -> int:
    """Return the number of entries, or raise ValueError naming the first broken one."""
    prev = GENESIS
    rows = _read(Path(path))
    for i, row in enumerate(rows, start=1):
        if row.get("seq") != i or row.get("prev_hash") != prev or row.get("hash") != _entry_hash(row):
            raise ValueError(f"audit log broken at entry {i}")
        prev = row["hash"]
    return len(rows)
