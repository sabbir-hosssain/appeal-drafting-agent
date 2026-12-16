# Where the sandbox came from

Copied on 16 Dec 2026 from github.com/sabbir-hosssain/denials-triage-agent, tag `v0.1` (commit `be01ad0`), MIT.

| Here | There | Changed |
|---|---|---|
| `src/sandbox/` (schema, codes, sim, x12) | `src/triage/` | Import names. `sim/engine.py` gains the `medical_review_codes` rule, which denies a code on first review (CO-50). |
| `config/payer_rules.schema.json` | same path | The new rule type |
| `data/codes/` | same path | No change. Approved at Build 3's Gate 1. X12 has not yet answered the question about reusing its code lists (asked 9 Dec 2026). |
| `data/universe/` providers, payer parties, payers | same path | One `medical_review_codes` rule per plan |
| `tests/sandbox/` | `tests/sim`, `tests/x12`, `tests/fixtures` | Import names; the new rule type in one fixture |
| `scripts/` redaction, protected paths, oracle pin, leak scan | same path | Protected paths: the sealed split may be added when it matches its fingerprints |
| `.claude/hooks/` | same path | `guard_shell.py` is new; `protect_paths.py` also covers worktrees and key files |

Not copied: Build 3's scenarios, patients, agent, baseline, prompts, recordings and viewer. Its test split is spent.
