# Labels card

All cases, policies and labels in this repo are synthetic. Payers SH Plan A, B and C and provider TeleHealthSH are invented. The labels are this project's judgement, written with AI help. No biller or clinician has certified them.

## How labels were written
- Each case starts as a scenario file (`data/scenarios/S-xxx.yaml`): a short narrative, the claim, the denial, and the chart documents.
- The scenario writer gave each policy criterion one status (`met`, `not_met`, `not_shown`), the documents that settle it, a one-paragraph rationale, an expected outcome and a named trap (for example `policy_version` or `hearsay`). Every case names a trap, ordinary or hard.
- Every writer used the rules in `docs/LABELING.md`. A gap is `not_shown`, not `not_met`. A later correction wins. Documents of another patient settle nothing. Staff opinions are not evidence.
- `data/generator/build` turns scenarios into `data/cases/<id>/` (claim, documents, EDI files and `label.json`). The writer types the expected outcome. The generator refuses to build a case unless `decide()` (`src/appeals/decide.py`) gives the same outcome from the statuses. It also rejects a `not_shown` criterion that cites evidence, a decided criterion that cites none, and evidence cited from a document that is not this patient's.

## How they were checked
- A second AI labelled each case without seeing the answers. For the ordinary cases and the hard test cases the answers were encrypted first. For the hard dev cases a leftover scratch copy remained on the machine, so that check is weaker.
- The architect spot-checked labels at Gate 1 and asked for no changes. This is stated in chat (`decisions/gate-1.md`), not verified. The scope recommended in the Gate 1 packet (section 5, item 3) was dev cases S-101, S-108, S-112, S-115, S-119, S-141, S-143 and S-145, plus 6 sealed cases.
- The first pass showed unclear wording. Rules 7 to 10 in `docs/LABELING.md` were tightened and one label changed (S-115, C4; same outcome).
- After Gate 1 the rules and labels are protected. A failing case is fixed in code or the prompt, never by editing a label.

## Agreement with the blind labeller
- Criteria: 203 of 203 agree.
- Outcomes: 52 of 52 agree.
- This shows the labels follow the written rules. It does not show the rules are right. Both labellers are AI from the same family, so shared blind spots would not show up as disagreement.

## Coverage
52 cases in total: 28 dev and 24 test (sizes checked against the repo and the holdout manifest). The test split is sealed (`data/holdout/`), so the figures below are for the dev cases only.

There are 28 dev cases. Expected outcomes:
- `draft`: 16
- `do_not_appeal`: 7
- `needs_evidence`: 5

Criterion statuses across those cases (108 labels):
- `met`: 54
- `not_shown`: 31
- `not_met`: 23

Across the whole set, half the cases (26 of 52) should not produce a letter. This figure comes from the Gate 1 packet (section 4), not from a test. The dev cases span 12 policy ids across the three plans and 24 distinct trap types, including policy version by date, business-day counting, hearsay, copied-forward scores, another patient's record and a withdrawn approval.

## Limits
- Invented policies. They are not clinical or payer guidance and say nothing about real plans.
- One family of labellers. The writer and the blind checker are both AI. No biller or clinician certified any label.
- Small set. 52 cases is enough to show a gap between the agent and a rules baseline, not to estimate a rate with tight error bars.
- Written to be hard. Cases were built with traps, so scores here do not predict accuracy on real claims.
- Dev cases were used for tuning, so they overstate performance. Only the sealed test split is a fair read, and only once.
- One status per criterion. Real files often support a middle view; the labels force a choice, using the close-call rules in `docs/LABELING.md`.
- Quotes are checked word for word by code, but whether a quote supports a status is a judgement the labels encode.
