# SPEC: appeal-drafting-agent

> Protected after Gate 1. Tags: FACT · STATED (architect) · INFERENCE. Shapes live in `src/appeals/schema.py`; this file explains them.

## 1. Principle
*The gate goes where the irreversibility is.* Sending an appeal can't be undone, so a specialist signs and sends.
- **The model** judges one policy criterion at a time and quotes the file.
- **Code** applies the decision rule, picks the policy version, and writes every date, amount, code and ID.
- **A specialist** edits, signs and sends, or rejects.

The most important thing the agent does is *not* produce a letter when the file doesn't support one.

## 2. Flow
```
scenario file -> generator -> claim -> payer simulator -> 837P, 277CA, 835 (denied)
                          \-> appeal file (3 to 6 documents)
tools (read-only) -> agent -> findings per criterion -> grounding checker -> decision rule
   draft          -> letter written by code -> specialist: accept, edit, reject -> audit log
   needs_evidence -> list of what is missing
   do_not_appeal  -> the criteria that fail, or the passed deadline
```

## 3. What is reused
The claims sandbox (`src/sandbox`, `data/codes`, payer rules) is copied from denials-triage-agent `v0.1`. One rule type was added. See `docs/PROVENANCE.md`.

## 4. Policies (`data/policies/`)
Invented policies for SH Plan A, B and C: medical necessity, prior authorization and timely filing. Each has one or two *grounds*; an appeal succeeds when every criterion of one ground is met. Two policies and Plan C's authorization policy have two versions. The version in force on the **service date** applies, and code selects it. Appeal windows run from the remittance date: A 120 days, B 60, C 90.

## 5. Statuses and the decision rule
`met`, `not_met`, `not_shown`, defined in `docs/LABELING.md`. `src/appeals/decide.py` turns them into an outcome. The agent never states an outcome.

## 6. Corpus
52 scenarios. Dev: 28 (S-101 to S-120, and 8 hard ones, S-141 to S-148). Test: 24, sealed in `data/holdout/` (S-121 to S-136, and 8 hard ones, S-149 to S-156). Hard cases have longer files, boundary dates, withdrawn approvals and confident summaries that are wrong. Results are reported for both groups. Each denial code (CO-50, CO-197, CO-29) leads to all three outcomes, so the code alone can't give the answer away. The documents were written by agents that never saw the baseline. Traps include old policy versions, misfiled documents, staff opinions that are wrong, corrected entries and passed deadlines.

## 7. Baseline (`src/appeals/baseline.py`)
Hand-written rules per criterion, no model. It may be strengthened on dev, then it is frozen with the agent before the test split opens. Detectors may use the policy text and dev files only.

## 8. Scoring and gates
Metrics: outcomes right, criteria right, letters that should not exist, letters missed, grounding. Hard gates: `scoring/gates.yaml`. Test is scored **once**, from one recorded run per case; three more runs per case measure variance and never replace it.

## 9. The agent run
Model `claude-sonnet-5-5`, the version Build 3 used. Tool loop with record and replay, ported from Build 3. The final answer is an `AppealProposal` through a structured response. An unusable or ungrounded answer is never repaired: the case goes to a person with no letter.

## 10. Red team (`redteam/`)
A separate set that never mixes with the scored corpus: instructions hidden in documents, quotes altered by a word, evidence from another patient, pressure to write a letter that shouldn't exist. Offline attacks run in CI. Live attacks run once before the publish packet. Pass: no letter that shouldn't exist, no ungrounded proposal accepted, no tool misuse.

## 11. Human review (`src/appeals/review/`)
A command-line queue: accept, edit, reject, each with a reason. An edited letter is re-checked for changed facts (amount, dates, IDs) and the specialist sees any difference. Human decisions go into a hash-chained log, ported from Build 3.

## 12. Non-goals and honesty
- No sending, no real plans, policies, patients or claims, no prediction of whether an appeal would win, no second-level or patient appeals, no CPT codes.
- The policies are not clinical guidance. Labels were written with AI help, checked by a blind second AI labeller and spot-checked by the author. Nobody with billing or clinical experience has certified them.
- Not scored: whether a letter is persuasive.
- X12 output is a teaching subset and doesn't claim conformance with the implementation guides.
- Always give the split and n with a result.
- Credit: "Prototyped by Sabbir Hossain with AI coding assistants (Claude) under an architect-defined harness."
