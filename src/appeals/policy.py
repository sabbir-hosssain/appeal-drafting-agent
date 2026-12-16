"""Load the fictional appeal policies and pick the version in force (docs/SPEC.md §4)."""

from __future__ import annotations

from datetime import date, timedelta
from functools import cache
from pathlib import Path

import yaml

from appeals.schema import Policy, Topic

POLICY_DIR = Path(__file__).resolve().parents[2] / "data" / "policies"


@cache
def load() -> dict[str, Policy]:
    found: dict[str, Policy] = {}
    for path in sorted(POLICY_DIR.glob("plan_*.yaml")):
        for raw in yaml.safe_load(path.read_text())["policies"]:
            policy = Policy.model_validate(raw)
            if policy.policy_id in found:
                raise ValueError(f"policy {policy.policy_id} is defined twice")
            found[policy.policy_id] = policy
    return found


@cache
def appeal_window_days(payer_id: str) -> int:
    (days,) = [d["appeal_window_days"] for p in sorted(POLICY_DIR.glob("plan_*.yaml"))
               if (d := yaml.safe_load(p.read_text()))["payer_id"] == payer_id]  # fmt: skip
    return int(days)


def deadline(payer_id: str, remit_date: date) -> date:
    """The last day an appeal is accepted: the remit date plus the plan's window."""
    return remit_date + timedelta(days=appeal_window_days(payer_id))


def versions(payer_id: str, topic: Topic, procedure: str) -> list[Policy]:
    return sorted((p for p in load().values() if p.payer_id == payer_id and p.topic == topic
                   and (not p.procedures or procedure in p.procedures)), key=lambda p: p.effective_from)  # fmt: skip


def in_force(payer_id: str, topic: Topic, procedure: str, service_date: date) -> Policy:
    """The version in force on the service date, not on the day of the denial or of the appeal."""
    found = [p for p in versions(payer_id, topic, procedure)
             if p.effective_from <= service_date and (p.effective_to is None or service_date <= p.effective_to)]  # fmt: skip
    if len(found) != 1:
        raise ValueError(f"{payer_id}/{topic}/{procedure} on {service_date}: {len(found)} versions in force")
    return found[0]
