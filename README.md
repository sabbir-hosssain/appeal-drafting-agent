# appeal-drafting-agent

An AI agent reads a denied, synthetic insurance claim, a fictional plan's appeal policy and the patient's chart file. It judges each policy criterion as met, not met or not shown, quoting the file; a checker tests that each quote comes from a document the agent opened. Code turns those judgments into an outcome (draft, needs evidence, or do not appeal) and writes the letter. A specialist edits, signs and sends. The most important thing it does is not write a letter when the file does not support one.

New to this? Read the [five-minute explainer](https://sabbir-hosssain.github.io/appeal-drafting-agent/explainer/), written for readers who are not engineers.

## Result
Test split, n=24 synthetic cases, prompt appeal_v2. The test split was sealed until the agent, prompt and baseline were frozen. The scored run is the first row: one recorded run per case, read once. Runs 2 to 4 are three more runs of the same cases, kept apart from it. The baseline is rules written by hand, with no model. Read the first row with the other three.

|  | outcomes right | criteria right | grounded | letters missed | wrong letters |
|---|---|---|---|---|---|
| Scored run 1 (the headline) | 24/24 | 95/95 | 24/24 | 0 | 0 |
| Run 2 (variance) | 23/24 | 91/95 | 23/24 | 0 | 0 |
| Run 3 (variance) | 23/24 | 91/95 | 23/24 | 0 | 0 |
| Run 4 (variance) | 23/24 | 90/95 | 23/24 | 1 | 0 |
| Baseline (rules, no model) | 9/24 | 57/95 | 24/24 | 9 | 1 |

The rules-only baseline got 26/28 outcomes on dev and 9/24 on test (dev has n=28). It was fitted to dev, so it fell on cases it had not seen. Part of the gap on test is the baseline's weakness, not only the agent's strength.

All 7 of 7 gates pass on the scored run. The grounding gate would have failed on runs 2, 3 and 4: in each, the checker refused one proposal because a statement repeated a number that was not in its quotes, so no letter was written for that case. Read the scored run's pass beside that.

This is not a claim that the agent is error-free. The model answers differently from run to run, and the scored run is one draw of it. The full report, with every miss explained, is `results/report.md`.

## Limits
- Synthetic only: a fictional plan, fictional policies, invented patients. Not for production use.
- n is 24 on test and 28 on dev. The cases, the policies, the labels and the agent were all written by the same project. A perfect score on a set this small and made this way does not predict how the agent would do on real claims.
- The prompt was tuned on dev, so dev numbers are not an estimate of anything. Dev and test come from the same generator, so test does not show how the agent does on a different kind of case.
- The labels were written with AI help, checked by a blind second AI labeller and spot-checked by the author. Nobody with billing or clinical experience has certified them. The policies are not clinical guidance.
- Nobody scored whether a letter is persuasive, and nothing here predicts whether an appeal would win.
- It never sends anything. No second-level or patient appeals. No CPT codes. The X12 files are a teaching subset.
- The live red-team runs were 24 attack runs on 8 cases, all written by this project, and none succeeded. The model stopped them, not code. Finding RT-31 is open: if a model obeys text hidden in a document, code still writes the letter, and nothing after the model notices. 22 red-team findings are open; they are listed in `results/report.md`.
- By design, code writes every date, amount, code and ID in a letter, and the model's statements are checked so that they carry none. That check has known gaps: some forms of a number, date, amount, code or ID, and some signature wording, can still get through. They are the open findings RT-02, RT-03, RT-09, RT-22, RT-23 and RT-30, so a specialist must read a letter against the file.
- How the build went, including what is still unknown, is in `docs/HARNESS.md`.

## Run it
You need Python 3.12 and `uv`. `uv sync` needs a connection once, to download packages. After that no key and no connection are needed: every other command replays committed recordings and makes no model call.

```console
$ uv sync
$ uv run pytest -q -n auto
$ uv run python -m appeals.cli demo
```

`demo` lists the outcome of each dev case. `show`, `review` and the page builder are in `docs/DEMO.md`. The scores are in `results/`, and `results/report.md` is the full report.

## Read more
- `docs/DEMO.md`: a short walk-through of the commands.
- `docs/HARNESS.md`: the harness experiment, measured.
- `docs/SPEC.md`: the design. `docs/LABELING.md`: what met, not met and not shown mean. `data/labels_card.md`: how the labels were made.

Prototyped by Sabbir Hossain with AI coding assistants (Claude) under an architect-defined harness.
