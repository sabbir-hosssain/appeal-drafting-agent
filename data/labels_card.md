# Labels card

All cases, policies and labels in this repo are synthetic. Payers SH Plan A, B and C and provider TeleHealthSH are invented. The labels are this project's judgement, written with AI help. No biller or clinician has certified them.

## How labels were written
- Each case starts as a scenario file (`data/scenarios/S-xxx.yaml`): a short narrative, the claim, the denial, and the chart documents.
- The scenario writer gave each policy criterion one status (`met`, `not_met`, `not_shown`), the documents that settle it, a one-paragraph rationale, an expected outcome and, for hard cases, a named trap (for example `policy_version` or `hearsay`).
- Every writer used the rules in `docs/LABELING.md`. A gap is `not_shown`, not `not_met`. A later correction wins. Documents of another patient settle nothing. Staff opinions are not evidence.
- `data/generator/build` turns scenarios into `data/cases/<id>/` (claim, documents, EDI files and `label.json`). The expected outcome is not typed in by hand to match the agent. Code derives it from the statuses with the rules in `src/appeals/decide.py`.

## How they were checked
- A second AI labelled each case without seeing the answers. For the ordinary cases and the hard test cases the answers were encrypted first. For the hard dev cases a leftover scratch copy remained on the machine, so that check is weaker.
- The author spot-checked the dev cases at Gate 1. No changes were asked for.
- The first pass showed unclear wording. Rules 7 to 10 in `docs/LABELING.md` were tightened and one label changed (S-115, C4; same outcome).
- After Gate 1 the rules and labels are protected. A failing case is fixed in code or the prompt, never by editing a label.

## Agreement with the blind labeller
- Criteria: 203 of 203 agree.
- Outcomes: 52 of 52 agree.
- This shows the labels follow the written rules. It does not show the rules are right. Both labellers are AI from the same family, so shared blind spots would not show up as disagreement.

## Coverage
52 cases in total: 28 dev and 24 test. The test split is sealed (`data/holdout/`), so the figures below are for the dev cases only.

There are 28 dev cases. Expected outcomes:
- `draft`: 16
- `do_not_appeal`: 7
- `needs_evidence`: 5

Criterion statuses across those cases (108 labels):
- `met`: 54
- `not_shown`: 31
- `not_met`: 23

Across the whole set, half the cases (26 of 52) should not produce a letter. The dev cases span 12 policy ids across the three plans and 24 distinct trap types, including policy version by date, business-day counting, hearsay, copied-forward scores, another patient's record and a withdrawn approval.

## Limits
- Invented policies. They are not clinical or payer guidance and say nothing about real plans.
- One family of labellers. The writer and the blind checker are both AI. No biller or clinician certified any label.
- Small set. 52 cases is enough to show a gap between the agent and a rules baseline, not to estimate a rate with tight error bars.
- Written to be hard. Cases were built with traps, so scores here do not predict accuracy on real claims.
- Dev cases were used for tuning, so they overstate performance. Only the sealed test split is a fair read, and only once.
- One status per criterion. Real files often support a middle view; the card forces a choice using the close-call rules.
- Quotes are checked word for word by code, but whether a quote supports a status is a judgement the labels encode.
