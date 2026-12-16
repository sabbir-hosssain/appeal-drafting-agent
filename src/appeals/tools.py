"""The agent's read-only tools (docs/TOOLS.md). `run_tool` is the only entry point.

Same inputs, same bytes out. No tool writes, opens a connection, or reads label.json. Patients appear as IDs only.
Code does every date and amount: the deadline, the days between dates a policy turns on, and the policy version.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from appeals import policy
from appeals.schema import TOPIC_OF_CARC, Document, Policy
from sandbox import codes
from sandbox.schema import Claim, Remit, ToolCallRecord
from sandbox.x12.parse_835 import parse_835

CASES = Path(__file__).resolve().parents[2] / "data" / "cases"


class ToolError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class Case:
    """One case as the tools see it. The label is never loaded."""

    def __init__(self, case_id: str, root: Path) -> None:
        folder = root / case_id
        meta = json.loads((folder / "case.json").read_text())
        self.case_id: str = case_id
        self.payer_id: str = meta["payer_id"]
        self.today = date.fromisoformat(meta["today"])
        self.claim = Claim.model_validate_json((folder / "claim.json").read_text())
        self.documents = {d["doc_id"]: Document.model_validate(d)
                          for d in json.loads((folder / "documents.json").read_text())}  # fmt: skip
        self.remit: Remit = parse_835(
            (folder / "835.edi").read_text().strip(),
            patient_ids={self.claim.coverage.member_id: self.claim.patient.id},
            payee_ids={self.claim.billing_provider.npi_like or "": self.claim.billing_provider.id},
        )
        (self.adjudication,) = self.remit.claims
        (self.line,) = self.adjudication.lines
        (self.adjustment,) = self.line.adjustments
        self.policy: Policy = policy.in_force(
            self.payer_id, TOPIC_OF_CARC[self.adjustment.carc], self.line.procedure_code, self.line.service_date
        )
        self.deadline = policy.deadline(self.payer_id, self.remit.payment_date)
        self.deadline_passed = self.today > self.deadline


@cache
def load_case(case_id: str, root: Path = CASES) -> Case:
    if not (root / case_id / "case.json").is_file():
        raise ToolError("NOT_FOUND", f"no case {case_id}")
    return Case(case_id, root)


def _get_denial(root: Path, case_id: str) -> dict[str, Any]:
    case = load_case(case_id, root)
    return {
        "case_id": case_id, "payer_id": case.payer_id, "claim_id": case.adjudication.claim_id,
        "payer_claim_ref": case.adjudication.payer_claim_ref, "patient_id": case.claim.patient.id,
        "procedure_code": case.line.procedure_code, "group": case.adjustment.group, "carc": case.adjustment.carc,
        "denied_amount": str(case.adjustment.amount), "remit_date": case.remit.payment_date.isoformat(),
        "today": case.today.isoformat(), "appeal_deadline": case.deadline.isoformat(),
        "deadline_passed": case.deadline_passed,
    }  # fmt: skip


def _get_claim(root: Path, case_id: str) -> dict[str, Any]:
    case = load_case(case_id, root)
    service, filed = case.line.service_date, case.claim.submitted_on
    return {
        "claim_id": case.claim.claim_id, "patient_id": case.claim.patient.id, "payer_id": case.payer_id,
        "procedure_code": case.line.procedure_code, "diagnoses": list(case.claim.diagnoses),
        "charge": str(case.line.charge), "service_date": service.isoformat(), "submitted_on": filed.isoformat(),
        "days_from_service_to_filing": (filed - service).days, "prior_auth_ref": case.claim.prior_auth_ref,
    }  # fmt: skip


def _get_policy(root: Path, case_id: str) -> dict[str, Any]:
    case = load_case(case_id, root)
    return {"in_force_on_service_date": True, **case.policy.model_dump(mode="json")}


def _list_documents(root: Path, case_id: str) -> dict[str, Any]:
    case = load_case(case_id, root)
    return {"case_id": case_id, "claim_patient_id": case.claim.patient.id,
            "documents": [d.model_dump(mode="json", include={"doc_id", "type", "date", "patient_id", "author"})
                          for d in case.documents.values()]}  # fmt: skip


def _get_document(root: Path, case_id: str, doc_id: str) -> dict[str, Any]:
    case = load_case(case_id, root)
    if doc_id not in case.documents:
        raise ToolError("NOT_FOUND", f"{case_id} has no document {doc_id}")
    doc = case.documents[doc_id]
    return {**doc.model_dump(mode="json"), "days_before_service": (case.line.service_date - doc.date).days}


def _lookup_code(root: Path, code_set: str, code: str) -> dict[str, Any]:
    if code_set not in ("carc", "rarc", "group", "hcpcs_l2", "zz_fictional", "icd10cm"):
        raise ToolError("INVALID_INPUT", f"unknown code set {code_set}")
    table = codes.load(code_set)
    if code not in table["codes"]:
        raise ToolError("NOT_FOUND", f"{code} is not in the {code_set} subset")
    return {"code_set": code_set, "code": code, "gist": table["codes"][code]["gist"]}


_CASE = {"case_id": {"type": "string", "description": "The case, like S-001."}}
TOOLS: dict[str, tuple[Callable[..., dict[str, Any]], str, dict[str, Any]]] = {
    "get_denial": (_get_denial, "The denial from the 835: codes, amount, dates and the appeal deadline.", _CASE),
    "get_claim": (_get_claim, "The claim as submitted, with the number of days from service to filing.", _CASE),
    "get_policy": (_get_policy, "The plan's appeal policy in force on the service date, with its grounds and criteria.", _CASE),
    "list_documents": (_list_documents, "The documents in the file. Check that each belongs to the claim's patient.", _CASE),
    "get_document": (_get_document, "One document's full text.",
                     {**_CASE, "doc_id": {"type": "string", "description": "Like D1."}}),
    "lookup_code": (_lookup_code, "A short description of a code.",
                    {"code_set": {"type": "string", "enum": ["carc", "rarc", "group", "hcpcs_l2", "zz_fictional", "icd10cm"]},
                     "code": {"type": "string"}}),
}  # fmt: skip


def definitions() -> list[dict[str, Any]]:
    """The tool list the model is sent. Every property is required and every object is closed."""
    return [{"name": name, "description": text, "strict": True,
             "input_schema": {"type": "object", "properties": props, "required": list(props),
                              "additionalProperties": False}}
            for name, (_, text, props) in TOOLS.items()]  # fmt: skip


def run_tool(name: str, tool_input: dict[str, Any], call_no: int, *, root: Path = CASES) -> ToolCallRecord:
    call_id = f"tc-{call_no:03d}"
    try:
        if name not in TOOLS:
            raise ToolError("INVALID_INPUT", f"unknown tool {name}")
        action, _, props = TOOLS[name]
        if set(tool_input) != set(props) or not all(isinstance(v, str) for v in tool_input.values()):
            raise ToolError("INVALID_INPUT", f"{name} takes exactly {sorted(props)}, as strings")
        if "/" in tool_input.get("case_id", "") or ".." in tool_input.get("case_id", ""):
            raise ToolError("INVALID_INPUT", "case_id must look like S-001")
        output: Any = action(root, **tool_input)
        return ToolCallRecord(tool_call_id=call_id, tool=name, input=tool_input, output=output)
    except ToolError as exc:
        return ToolCallRecord(tool_call_id=call_id, tool=name, input=tool_input, is_error=True,
                              output={"error": {"code": exc.code, "message": str(exc)}})  # fmt: skip
