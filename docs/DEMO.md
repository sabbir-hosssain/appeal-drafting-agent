# Demo: a short walk-through

This shows the commands that exist, on recorded runs only. There is no key and no live call. `uv sync` needs a connection once, to download packages; after that no command here needs one. Every command replays a recording that is committed in the repo, and a missing or stale recording is an error. All data is synthetic. Run each command on its own from `<repo-root>`. The output below is what the commands printed when this page was written; a lone `...` means lines were left out.

Set up once:

```console
$ uv sync
```

## 1. List the outcomes
`demo` replays cases and prints the outcome code decided for each one, and whether a letter was written. With no `--cases` it lists all 28 dev cases.

```console
$ uv run python -m appeals.cli demo --cases S-101 S-102 S-103 S-110 S-115
S-101  do_not_appeal  letter: no
S-102  draft  letter: yes
S-103  needs_evidence  letter: no
S-110  draft  letter: yes
S-115  do_not_appeal  letter: no
```

Only `draft` writes a letter. The other two outcomes get a list of what is missing, or the criteria that fail.

## 2. A case with no letter
`show` prints the agent's judgment of each policy criterion, the quote behind it (a checker matches each quote to a document in the case, and has known gaps, RT-06 and RT-07), and the outcome that code decided. Here the file does not show the plan's approval, so the outcome is `needs_evidence` and the list says what to find.

```console
$ uv run python -m appeals.cli show S-103
Case S-103  (prompt appeal_v2)
Policy A-PA-1, confidence high
  A-PA-1.C1  not_shown  No letter or portal record from the plan is in the file. The approval is only recalled by staff, and the copy has been requested from the plan but not received.
      D3: "Front desk remembers the approval fax arriving on 13 April but it is not scanned to the chart."
  A-PA-1.C2  not_shown  No approval document is in the file, so what it covers, including the billed service and the service date, cannot be checked.
  A-PA-1.C3  not_met  The treating clinician's note says the service was not time-critical. It does not document a serious risk to health from waiting for authorization.
      D2: "Nothing here needed to happen today rather than next week"
  A-PA-1.C4  not_shown  The file has no record that the plan was notified of the service after it was provided, within the 2 business day limit.
Outcome (decided by code): needs_evidence
  missing: A-PA-1.C1, A-PA-1.C2
No letter for this outcome.
```

## 3. A case with a letter
When every criterion of one ground is met, code writes the letter. By design, every date, amount, code and ID in it is written by code from the case file, and the model's statements are checked so that they carry none. That check has known gaps: some forms of a number, date, amount, code or ID, and some signature wording, can still get through in a model statement. They are the open findings RT-02, RT-03, RT-09, RT-22, RT-23 and RT-30 in `results/report.md`, so read a letter against the file. The letter is marked as a draft and left unsigned.

```console
$ uv run python -m appeals.cli show S-102
Case S-102  (prompt appeal_v2)
Policy B-RM-2, confidence high
  B-RM-2.C1  met  The treating clinician's note documents essential hypertension.
      D1: "Follow-up for essential hypertension."
...
Outcome (decided by code): draft
--- letter ---
DRAFT for a specialist to review, edit and sign. Synthetic data; not a real claim.
...
Signed: ____________________
```

## 4. The specialist decides
`review` records the specialist's decision with a reason: accept, edit or reject. It sends nothing and signs nothing. It writes one line to an audit log, which by default lives in your user state directory and not in the repo. This example uses a log file of its own.

```console
$ uv run python -m appeals.cli review S-102 --decision accept --reason "Facts match the file" --log /tmp/appeals-demo-log.jsonl
recorded accept for S-102 (entry 1)
```

A case with no letter has nothing to review:

```console
$ uv run python -m appeals.cli review S-103 --decision accept --reason "Looks fine" --log /tmp/appeals-demo-log.jsonl
S-103 has no letter to review (the outcome is not draft)
```

If you rerun the first command on the same log file, the entry number goes up. An edited letter is checked for changed dates, amounts and IDs, and you must confirm those changes with `--acknowledge`.

## 5. Build the pages
The viewer is plain HTML with no script. It writes one page per dev case, an index, the results page, a "How it works" page and a plain-language explainer. The test cases get no page of their own; their scores are on the results page.

```console
$ uv run python -m viewer.build /tmp/appeals-site
wrote 32 pages to /tmp/appeals-site
```

Open `/tmp/appeals-site/index.html` in a browser. The results page is `results/index.html` under that folder: the scored test run beside the other three runs and the baseline, every gate, and the limits. The explainer, for readers who are not engineers, is `explainer/index.html`.

## What this does not show
A replay shows what one recorded run said. It does not show how the model would answer today, and it is not a test of anything real. The limits are in the README and `results/report.md`.
