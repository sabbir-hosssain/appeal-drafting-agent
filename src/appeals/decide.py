"""The decision rule: statuses in, outcome out (docs/SPEC.md §5). No model, no I/O.

1. The appeal deadline has passed: do_not_appeal.
2. A ground has every criterion met: draft, on the first such ground in policy order.
3. A ground has no criterion not_met: needs_evidence, on the ground with the fewest criteria not shown.
4. Otherwise: do_not_appeal.
"""

from __future__ import annotations

from collections.abc import Mapping

from appeals.schema import Decision, Policy, Status


def decide(policy: Policy, statuses: Mapping[str, Status], *, deadline_passed: bool) -> Decision:
    wanted = {c.id for c in policy.criteria()}
    if set(statuses) != wanted:
        raise ValueError(f"{policy.policy_id}: statuses must cover exactly its criteria; "
                         f"off by {sorted(set(statuses) ^ wanted)}")  # fmt: skip
    if deadline_passed:
        return Decision(outcome="do_not_appeal", ground_id=None, deadline_passed=True)
    for ground in policy.grounds:
        if all(statuses[c.id] == "met" for c in ground.criteria):
            return Decision(outcome="draft", ground_id=ground.id)
    open_grounds = [g for g in policy.grounds if all(statuses[c.id] != "not_met" for c in g.criteria)]
    if open_grounds:
        missing = [tuple(c.id for c in g.criteria if statuses[c.id] == "not_shown") for g in open_grounds]
        best = min(range(len(open_grounds)), key=lambda i: len(missing[i]))
        return Decision(outcome="needs_evidence", ground_id=open_grounds[best].id, missing=missing[best])
    blocking = tuple(c.id for c in policy.criteria() if statuses[c.id] == "not_met")
    return Decision(outcome="do_not_appeal", ground_id=None, blocking=blocking)
