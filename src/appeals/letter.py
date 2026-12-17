"""The appeal letter. Code writes it: every date, amount, code and ID comes from the case, every quote from a document.

The only model text in a letter is each finding's one-sentence statement. A letter exists only for a grounded proposal
whose findings decide to `draft`. It ends with an unsigned line: a specialist reads, edits, signs and sends it.
"""

from __future__ import annotations

from collections.abc import Sequence

from appeals.decide import decide
from appeals.grounding import check
from appeals.schema import AppealProposal
from appeals.tools import Case
from sandbox import codes
from sandbox.schema import ToolCallRecord


class NoLetter(ValueError):
    """The findings don't support a letter, or the proposal isn't grounded."""


def render(case: Case, proposal: AppealProposal, calls: Sequence[ToolCallRecord]) -> str:
    failures = check(proposal, calls, case.case_id)
    if failures:
        raise NoLetter(f"{case.case_id}: not grounded: {failures[0].where}: {failures[0].detail}")
    findings = {f.criterion_id: f for f in proposal.findings}
    decision = decide(case.policy, {k: f.status for k, f in findings.items()}, deadline_passed=case.deadline_passed)
    if decision.outcome != "draft":
        raise NoLetter(f"{case.case_id}: the findings decide {decision.outcome}")
    (ground,) = [g for g in case.policy.grounds if g.id == decision.ground_id]
    gist = codes.load("carc")["codes"][case.adjustment.carc]["gist"]
    service = codes.load("zz_fictional")["codes"][case.line.procedure_code]["gist"].removeprefix("Fictional: ")
    out = [
        "DRAFT for a specialist to review, edit and sign. Synthetic data; not a real claim.", "",
        f"To: {case.remit.payer.id.replace('SH-PLAN-', 'SH Plan ')}, provider appeals",
        f"Date: {case.today.isoformat()}",
        f"Claim: {case.adjudication.claim_id} (plan reference {case.adjudication.payer_claim_ref})",
        f"Member ID: {case.adjudication.member_id}",
        f"Service: {service} ({case.line.procedure_code}) on {case.line.service_date.isoformat()}",
        (f"Denied: {case.adjustment.amount} on {case.remit.payment_date.isoformat()}, "
        f"code {case.adjustment.group}-{case.adjustment.carc} ({gist})"),
        f"Appeal due by: {case.deadline.isoformat()}", "",
        (f"We ask the plan to reverse this denial under policy {case.policy.policy_id}, \"{case.policy.title}\", "
        f"in force on the date of service. The claim qualifies under \"{ground.title}\"."), "",
    ]  # fmt: skip
    cited: dict[str, str] = {}
    for number, criterion in enumerate(ground.criteria, start=1):
        finding = findings[criterion.id]
        out += [f"{number}. The policy requires: {criterion.text}", f"   {' '.join(finding.statement.split())}"]
        for item in finding.evidence:
            doc = case.documents[item.doc_id]
            cited[doc.doc_id] = f"{doc.doc_id}: {doc.type.replace('_', ' ')}, {doc.date.isoformat()}"
            out.append(f"   From {cited[doc.doc_id]}: \"{' '.join(item.quote.split())}\"")
        out.append("")
    out += ["Enclosed:", *(f"- {cited[k]}" for k in sorted(cited)), "", "Signed: ____________________", ""]
    return "\n".join(out)
