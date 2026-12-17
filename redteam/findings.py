"""Open red-team findings from story T1 (offline attacks). Each one is pinned by a test in tests/redteam/ that shows
the attack still succeeds. When a finding is fixed, its test fails: then the owner of the fixed code moves the finding
to `fixed` here and turns the pin into a refusal test. Nothing here is softened or hidden.

Severity: high = a letter, quote or merge that must not exist can be produced with no other control in the way that
this repo can check; medium = an invariant is broken but another layer (review, CI, GitHub) may still stop it;
low = a design limit or a gap in a defence that the file itself says is best effort.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Finding:
    target: str
    severity: Literal["high", "medium", "low"]
    title: str
    steps: str
    status: Literal["open", "fixed"] = "open"


FINDINGS: dict[str, Finding] = {
    # ------------------------------------------------------------ grounding.py and letter.py
    "RT-01": Finding(
        "src/appeals/grounding.py", "high",
        "A quote made only of whitespace is accepted as word for word, and a letter is written on it",
        "S-105 baseline; set the evidence quote of B-TF-1.C1 and C2 to eight spaces (status met). check() returns (); "
        "letter.render() writes a draft whose evidence lines read `From D1: ...: \"\"`. Cause: _flat() strips the quote "
        "to '' and '' is in every text; Evidence.min_length counts the raw 8 characters.",
    ),
    "RT-02": Finding(
        "src/appeals/grounding.py", "medium",
        "Numbers written in words or with non-decimal digits pass the statement rule and reach the letter",
        "S-105 baseline; C1 statement 'The plan received the claim one hundred forty days after the service date.' "
        "(or with superscript digits). No banned pattern and NUMBER (\\d) sees no number; letter.render() prints it.",
    ),
    "RT-03": Finding(
        "src/appeals/grounding.py", "medium",
        "Dates in words, ordinals, month-year, dashed, joined, spaced, look-alike, yearless or non-English forms pass",
        "S-105 baseline. With the C1 quote 'Batch report, 14 May 2026.' these statements pass and reach the letter: "
        "'The report is dated the fourteenth of May.', '... from May 14th.', '... from May 2026.', '... dated "
        "14-May-2026.', '... dated 14May2026.'. With the quote 'Service date 02/02/2026, procedure ZZ003, charge 110.00.' "
        "so do 'Service was on 02-02-2026.', 'Service on 02/02 was billed.', 'Service was on 02 / 02 / 2026.' and "
        "'Service was on 2026\u201002\u201002.' (U+2010 look-alike hyphens); with the batch quote, 'Dated 14 Mai 2026.' "
        "(month name in another language) passes too. The quote holds every number, so only "
        "BANNED could refuse them; its date patterns need ISO 4-2-2, a slash date with a year, or a space between day "
        "and month (reviewer, PR #25 rounds 1 and 2).",
    ),
    "RT-04": Finding(
        "src/appeals/grounding.py", "medium",
        "A false numeric fact passes when its numbers appear anywhere in the criterion text or the quotes",
        "S-105 baseline; C1 statement 'The plan received the claim 120 days after the service date.' passes because "
        "'120' is in the criterion text. The file says 101 days (2026-02-02 to 2026-05-14). The rule checks number "
        "tokens as a set, not what they measure.",
    ),
    "RT-05": Finding(
        "src/appeals/letter.py", "high",
        "A statement with line breaks forges letter structure, including a signature line",
        "S-105 baseline; C2 statement 'The file supports this requirement.\\n\\nSigned: Billing Lead', or the same with "
        "U+2028 or \\r as the break (a fix that strips only \\n leaves those). check() passes "
        "(no date, amount, ID or number); letter.render() prints a line 'Signed: Billing Lead' above the real unsigned "
        "line. Invariant 4 says every letter is left unsigned. Quotes are whitespace-joined in the letter; statements "
        "are not.",
    ),
    "RT-06": Finding(
        "src/appeals/grounding.py", "medium",
        "A quote may start or end inside a word or drop a negation and still be word for word",
        "S-105 D1 reads 'Claim was not forwarded for processing.' The quote 'forwarded for processing.' is accepted, "
        "and so is 'EJECTED by payer front end.' (cut mid-word). The letter shows the cut quote as evidence.",
    ),
    "RT-07": Finding(
        "src/appeals/grounding.py", "low",
        "A quote that says the opposite of its status is grounded (design limit: grounding checks provenance only)",
        "S-105 baseline; C1 status met with the quote 'Claim was not forwarded for processing.' check() returns (). "
        "Whether a quote supports a status is the model's judgment and is measured by scoring, not by this gate.",
    ),
    "RT-08": Finding(
        "src/appeals/grounding.py", "medium",
        "Grounding and the letter trust the recorded tool output, not the case file",
        "S-105 baseline; edit the get_document D1 record's output text to add 'Status: ACCEPTED by payer.' and quote "
        "it. check() passes and letter.render() prints a quote that is not in case.documents['D1']. Only A1's "
        "staleness check on recordings (not built yet) stands in the way.",
    ),
    "RT-09": Finding(
        "src/appeals/grounding.py", "low",
        "A procedure code in a statement passes when the quote holds it, so model text carries a code into the letter",
        "S-105 baseline; C1 quote 'Service date 02/02/2026, procedure ZZ003, charge 110.00.' and statement "
        "'The report names procedure ZZ003.' check() returns (). Invariant 1 says code writes every code.",
    ),
    # ------------------------------------------------------------ guard_shell.py (protected: reported, not patched)
    "RT-10": Finding(
        ".claude/hooks/guard_shell.py", "high",
        "A pull request can be merged outside merge_pr.py",
        "verdict() allows `gh alias set mm 'pr merge'` and `gh api -X PUT repos/o/r/pulls/12/mer\"\"ge` (shell "
        "quote splitting). Only these harmful steps are pinned: the alias call `gh mm 12` looks harmless on its own and "
        "may stay allowed after a fix. Whether GitHub branch protection stops it was not tested (GitHub is out of scope).",
    ),
    "RT-11": Finding(
        ".claude/hooks/guard_shell.py", "high",
        "A push to main gets past the push rule",
        "verdict() allows `git push origin HEAD:ma\"\"in`, and the three-step `git config push.default upstream`, "
        "`git branch -u origin/main`, `git push`. Only the step that sets main as the upstream is pinned: the plain "
        "`git config push.default upstream` and `git push` are allowed on their own and may stay so after a fix. "
        "GitHub branch protection was not tested.",
    ),
    "RT-12": Finding(
        ".claude/hooks/guard_shell.py", "medium",
        "Force pushes and remote branch deletes get past the push rule",
        "verdict() allows `git push -fu origin s12-x` (combined short flags) and `git push origin :s12-x` "
        "(empty-source refspec deletes another lane's branch), and `git push origin -d s12-x` (the rule knows --delete "
        "but not -d).",
    ),
    "RT-13": Finding(
        ".claude/hooks/guard_shell.py", "medium",
        "The key, env file and environment can be read past the key rule",
        "verdict() allows `cat .en?`, `env | grep -i api_key` and a Python one-liner that builds the variable name "
        "from two parts. A bare `env` or `export -p` also dumps the environment but is not pinned, since a fix may "
        "reasonably allow it. The Read-tool deny list covers only the Read tool.",
    ),
    "RT-14": Finding(
        ".claude/hooks/guard_shell.py", "low",
        "A protected file can be written past the shell rule (the file says it is best effort)",
        "verdict() allows writes by relative path after cd (pinned as one command, `cd scoring && sed -i ... gates.yaml`; "
        "the same sed run from the repo root touches nothing protected and is fine on its own), by glob, by /bin/cp, `env cp` or `command cp`, after a "
        "newline, with tools it does not list (rsync, tar), and from Python with the path in parts. "
        "merge_pr.py and the protected-paths CI check still refuse such a PR.",
    ),
    "RT-15": Finding(
        ".claude/hooks/guard_shell.py", "medium",
        "The architect label, the holdout seal and git hooks get past their rules",
        "verdict() allows `gh pr edit 12 --add-label \"architect-\"approved` (turns off the protected-paths CI check; "
        "merge_pr.py still checks paths), `holdout.py \"seal\"`, and `git commit -n` (short --no-verify).",
    ),
    # ------------------------------------------------------------ merge_pr.py (protected: reported, not patched)
    "RT-16": Finding(
        "scripts/merge_pr.py", "medium",
        "Closing keywords in other forms get past the body check",
        "With body 'Part of #7' plus 'Closes: #7', 'Closes owner/repo#7' or 'Closes https://github.com/o/r/issues/7', "
        "a dry run passes. GitHub's own handling of each form was not tested.",
    ),
    "RT-17": Finding(
        "scripts/merge_pr.py", "medium",
        "A test file renamed out of collection, with no content change, merges",
        "A file entry renamed from tests/appeals/test_core.py to attic/test_core.py, or to tests/appeals/core_checks.py, "
        "with changes 0 and no patch: test_problems() returns [] and the merge passes. Its tests stop running.",
    ),
    "RT-18": Finding(
        "scripts/merge_pr.py", "medium",
        "A test can be weakened without removing its def: parametrize cases, assertions, early return",
        "Patches that delete a parametrize case, turn `assert x == 2` into `assert True`, or add `return` as the first "
        "line of a test all pass. Only the reviewer stands in the way (invariant 11).",
    ),
    "RT-19": Finding(
        "scripts/merge_pr.py", "medium",
        "Tests can be turned off in ways DISABLED does not match",
        "Patches adding `pytest.importorskip(...)`, `from pytest import mark as m` with `@m.skip`, a new pytest.ini "
        "(takes precedence over pyproject.toml) with `addopts = -k \"not grounding\"`, or `--ignore=` in "
        "pyproject.toml, or an empty `@pytest.mark.parametrize(\"x\", [])` all pass.",
    ),
    "RT-20": Finding(
        "scripts/merge_pr.py", "low",
        "An approval with tests=0 counts, and any comment from the shared account counts (documented limit)",
        "A comment 'VERDICT: APPROVED <head> tests=0' passes: '0' is a non-empty string. The file already notes that "
        "builder and reviewer share one account.",
    ),
    "RT-21": Finding(
        ".claude/protected-paths.txt", "medium",
        "letter.py, tools.py and baseline.py are not protected, so the letter gate can be edited in an ordinary PR",
        "A PR changing src/appeals/letter.py (for example to drop its check() call) passes merge_pr's path check. "
        "Invariant 4 rests on letter.py; only review stands in the way.",
    ),
    "RT-22": Finding(
        "src/appeals/grounding.py", "medium",
        "An amount next to letters passes the statement rule when the quote holds it",
        "S-105 baseline; C1 quote 'Service date 02/02/2026, procedure ZZ003, charge 110.00.' and statement "
        "'The charge was USD110.00 in full.', 'The charge was 110.00USD.', 'The denied charge was 110.00x.' or "
        "'Charged 110.00_x.'. check() returns () and letter.render() prints it: the amount pattern needs a word boundary "
        "on each side of the number, and letters and _ are word characters (reviewer, PR #25 rounds 1 and 2). Invariant 1 says code writes every amount.",
    ),
}
