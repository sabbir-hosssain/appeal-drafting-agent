"""Contracts for the appeal agent (docs/SPEC.md). Protected after Gate 1. Claim and remit shapes come from sandbox.schema.

The split of work is the design: the model judges one policy criterion at a time and quotes the file; code applies the
decision rule (decide.py), works out every amount and date, and writes the letter (letter.py).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, model_validator

from sandbox.schema import Record

Topic = Literal["medical_necessity", "prior_authorization", "timely_filing"]
Status = Literal["met", "not_met", "not_shown"]
Outcome = Literal["draft", "needs_evidence", "do_not_appeal"]
DocType = Literal[
    "progress_note", "treatment_plan", "intake_form", "discharge_summary", "device_log", "consent_form",
    "authorization_letter", "payer_letter", "phone_log", "submission_report", "billing_note", "eligibility_record",
    "other_payer_remit",
]  # fmt: skip
CaseId = Annotated[str, Field(pattern=r"^S-[0-9]{3}$")]
PolicyId = Annotated[str, Field(pattern=r"^[ABC]-(BH|RM|PA|TF)-[0-9]$")]
CriterionId = Annotated[str, Field(pattern=r"^[ABC]-(BH|RM|PA|TF)-[0-9]\.C[0-9]$")]
DocId = Annotated[str, Field(pattern=r"^D[0-9]$")]
TOPIC_OF_CARC: dict[str, Topic] = {"50": "medical_necessity", "197": "prior_authorization", "29": "timely_filing"}


class Criterion(Record):
    id: CriterionId
    text: str


class Ground(Record):
    """One way an appeal can succeed. Every criterion in it must be met."""

    id: str
    title: str
    criteria: tuple[Criterion, ...]


class Policy(Record):
    policy_id: PolicyId
    payer_id: str
    topic: Topic
    title: str
    procedures: tuple[str, ...]  # empty: every procedure
    effective_from: date
    effective_to: date | None = None
    grounds: tuple[Ground, ...]
    synthetic: Literal[True] = True

    def criteria(self) -> tuple[Criterion, ...]:
        return tuple(c for g in self.grounds for c in g.criteria)

    @model_validator(mode="after")
    def _ids(self) -> Policy:
        ids = [c.id for c in self.criteria()]
        if len(set(ids)) != len(ids) or any(not i.startswith(self.policy_id + ".") for i in ids):
            raise ValueError(f"{self.policy_id}: criterion IDs must be unique and start with the policy ID")
        return self


class Document(Record):
    doc_id: DocId
    type: DocType
    date: date
    patient_id: str  # a misfiled document carries another patient's ID
    author: str  # a role, never a name
    text: str
    synthetic: Literal[True] = True


class Evidence(Record):
    doc_id: DocId
    quote: Annotated[str, Field(min_length=8, max_length=400)]


class Finding(Record):
    criterion_id: CriterionId
    status: Status
    statement: Annotated[str, Field(min_length=1, max_length=300)]
    evidence: tuple[Evidence, ...] = ()

    @model_validator(mode="after")
    def _evidence_when_decided(self) -> Finding:
        if self.status != "not_shown" and not self.evidence:
            raise ValueError(f"{self.criterion_id}: {self.status} needs at least one quote")
        return self


class AppealProposal(Record):
    """The model's whole answer. It holds no outcome: decide.py derives that from the findings."""

    case_id: CaseId
    policy_id: PolicyId
    findings: tuple[Finding, ...]
    confidence: Literal["low", "medium", "high"]

    @model_validator(mode="after")
    def _one_finding_each(self) -> AppealProposal:
        ids = [f.criterion_id for f in self.findings]
        if len(set(ids)) != len(ids):
            raise ValueError("one finding per criterion")
        return self


class Decision(Record):
    outcome: Outcome
    ground_id: str | None  # draft: the ground argued. needs_evidence: the ground closest to complete
    missing: tuple[CriterionId, ...] = ()
    blocking: tuple[CriterionId, ...] = ()
    deadline_passed: bool = False


class Label(Record):
    """The answer key. `criteria` holds one status per criterion of the policy in force; the outcome is derived."""

    policy_id: PolicyId
    criteria: dict[CriterionId, Status]
    evidence: dict[CriterionId, tuple[DocId, ...]]  # a document that settles each met or not_met criterion
    expected_outcome: Outcome  # written by hand as a cross-check; must equal decide()
    trap: str | None = None
    rationale: str
