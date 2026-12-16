"""Scenario spec -> claim -> payer simulator -> 837P, 277CA and 835, plus the appeal file (docs/SPEC.md §6).

`python -m data.generator.build [scenario folder] [output folder]`. Deterministic: no clock, no randomness, sorted
writes. The label goes to label.json, which no tool reads. Each scenario must be denied by the rule it names.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from appeals import policy
from appeals.decide import decide
from appeals.schema import TOPIC_OF_CARC, Document, Label
from sandbox.schema import Claim, Coverage, Party, Remit, ServiceLine
from sandbox.sim.engine import adjudicate
from sandbox.sim.frontend import apply_frontend
from sandbox.sim.rules import load_payers
from sandbox.x12.render_277ca import render_277ca
from sandbox.x12.render_835 import render_835
from sandbox.x12.render_837p import render_837p

ROOT = Path(__file__).resolve().parents[2]
UNIVERSE = ROOT / "data" / "universe"
SCENARIOS = ROOT / "data" / "scenarios"
CASES = ROOT / "data" / "cases"
REMIT_AFTER = timedelta(days=14)
PLAN_TYPES = {"SH-PLAN-A": "commercial", "SH-PLAN-B": "medicaid_mco", "SH-PLAN-C": "ma_like"}
# Invented names. They are needed to render X12 and never leave the generator: tools return patient IDs only.
FIRST = ("Odalys", "Tavish", "Perpetua", "Casimir", "Linnea", "Dashiell")
LAST = ("Brenwick", "Lorrimer", "Nolwenn", "Oddvar", "Ashgrove", "Tormund")


def _yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text())


def patient_id(scenario_id: str) -> str:
    return f"PT-1{scenario_id[2:]}"


def member_id(payer_id: str, number: int) -> str:
    return {"SH-PLAN-A": f"A{700000000 + number}", "SH-PLAN-B": f"B{70000000 + number}",
            "SH-PLAN-C": f"C{number:03d}SH{7000 + number}"}[payer_id]  # fmt: skip


def build_claim(spec: dict[str, Any]) -> Claim:
    number, body, payer_id = int(spec["scenario_id"][2:]), spec["claim"], spec["payer_id"]
    providers = _yaml(UNIVERSE / "providers.yaml")
    name = f"{FIRST[number % 6]} {LAST[number // 6 % 6]}"
    charge = Decimal(body["charge"])
    return Claim(
        claim_id=f"TH-{number:04d}",
        billing_provider=Party.model_validate(providers["billing_provider"]),
        rendering_provider=Party.model_validate(providers["rendering_providers"][number % 4]),
        patient=Party(id=patient_id(spec["scenario_id"]), name=name, role="patient", birth_date=date(1970 + number % 30, 4, 9),
                      sex="F" if number % 2 else "M",
                      address={"line1": f"{number} Sample Row", "city": "Fairview", "state": "OH", "zip": "44001"}),
        coverage=Coverage(payer_id=payer_id, member_id=member_id(payer_id, number), plan_type=PLAN_TYPES[payer_id],
                          effective_from=body.get("coverage_from", date(2025, 1, 1))),
        diagnoses=tuple(body["diagnoses"]),
        lines=(ServiceLine(line_no=1, procedure_code=body["procedure_code"], units=Decimal(1), charge=charge,
                           service_date=body["service_date"]),),
        total_charge=charge,
        submitted_on=body["submitted_on"],
        prior_auth_ref=body.get("prior_auth_ref"),
    )  # fmt: skip


def check_label(spec: dict[str, Any], carc: str, remit_date: date) -> Label:
    """The label must name the policy in force, cover its criteria, point at real documents and agree with decide()."""
    sid, label = spec["scenario_id"], Label.model_validate(spec["label"])
    docs = {d["doc_id"]: d for d in spec["documents"]}
    body = spec["claim"]
    policy_now = policy.in_force(spec["payer_id"], TOPIC_OF_CARC[carc], body["procedure_code"], body["service_date"])
    if label.policy_id != policy_now.policy_id:
        raise ValueError(f"{sid}: label uses {label.policy_id}; {policy_now.policy_id} was in force")
    passed = spec["today"] > policy.deadline(spec["payer_id"], remit_date)
    decision = decide(policy_now, label.criteria, deadline_passed=passed)
    if decision.outcome != label.expected_outcome:
        raise ValueError(f"{sid}: the statuses give {decision.outcome}, the label says {label.expected_outcome}")
    for criterion, status in label.criteria.items():
        cited = label.evidence.get(criterion, ())
        if (status == "not_shown") == bool(cited):
            raise ValueError(f"{sid}: {criterion} is {status} with evidence {cited}")
        for doc_id in cited:
            if doc_id not in docs or docs[doc_id].get("patient", "self") != "self":
                raise ValueError(f"{sid}: {criterion} cites {doc_id}, which is not a document of this patient")
    return label


def build_case(spec: dict[str, Any], payers: dict[str, Any]) -> dict[str, str]:
    sid = spec["scenario_id"]
    number = int(sid[2:])
    claim = build_claim(spec)
    parties = {p["id"]: Party.model_validate(p) for p in _yaml(UNIVERSE / "payer_parties.yaml")["payers"]}
    payer, rules = parties[spec["payer_id"]], payers[spec["payer_id"]]
    ack = apply_frontend(claim, rules, 0).acknowledgment
    result = adjudicate(claim, rules, (), 0)
    (adjustment,) = result.adjudication.all_adjustments()
    if result.rule_ids != (spec["denied_by"],):
        raise ValueError(f"{sid}: denied by {result.rule_ids}, the spec expects {spec['denied_by']}")
    remit_date = claim.submitted_on + REMIT_AFTER
    if spec["today"] < remit_date:
        raise ValueError(f"{sid}: today is before the remittance")
    remit = Remit(payer=payer, payee=claim.billing_provider, payment_amount=Decimal("0.00"), payment_method="NON",
                  payment_date=remit_date, trace_number=f"NON{number:07d}", claims=(result.adjudication,))  # fmt: skip
    label = check_label(spec, adjustment.carc, remit_date)
    documents = [Document.model_validate({**{k: v for k, v in d.items() if k != "patient"}, "text": d["text"].strip(),
                 "patient_id": patient_id(sid) if d.get("patient", "self") == "self" else d["patient"]})
                 for d in spec["documents"]]  # fmt: skip

    def at(day: date, hour: int) -> datetime:
        return datetime.combine(day, time(hour))

    def dump(value: Any) -> str:
        return json.dumps(value, indent=2, sort_keys=True) + "\n"

    return {
        "837p.edi": render_837p(claim, payer, scenario_number=number, created=at(claim.submitted_on, 9)) + "\n",
        "277ca.edi": render_277ca(ack, claim, payer, scenario_number=number,
                                  created=at(claim.submitted_on + timedelta(days=1), 8)) + "\n",
        "835.edi": render_835(remit, claim, scenario_number=number, created=at(remit_date, 10)) + "\n",
        "claim.json": dump(claim.model_dump(mode="json")),
        "case.json": dump({"case_id": sid, "payer_id": spec["payer_id"], "today": spec["today"].isoformat()}),
        "documents.json": dump([d.model_dump(mode="json") for d in documents]),
        "label.json": dump({"split": spec["split"], "denied_by": spec["denied_by"], **label.model_dump(mode="json")}),
    }  # fmt: skip


def load_specs(folder: Path = SCENARIOS) -> dict[str, dict[str, Any]]:
    return {p.stem: _yaml(p) for p in sorted(folder.glob("S-*.yaml"))}


def main(argv: list[str]) -> None:
    source, out = Path(argv[0]) if argv else SCENARIOS, Path(argv[1]) if len(argv) > 1 else CASES
    payers = load_payers(UNIVERSE / "payers")
    built = {sid: build_case(spec, payers) for sid, spec in load_specs(source).items()}
    if out.exists():
        shutil.rmtree(out)
    for sid, files in built.items():
        (out / sid).mkdir(parents=True)
        for name, text in sorted(files.items()):
            (out / sid / name).write_text(text)
    print(f"cases: {len(built)} written to {out.name}/")


if __name__ == "__main__":
    main(sys.argv[1:])
