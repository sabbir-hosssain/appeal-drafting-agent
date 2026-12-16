# Labelling rules

> Protected after Gate 1. The scenario writers, the blind labeller, the agent's prompt and the Gate 1 spot-check all use these rules.
> The policies are invented. The labels are this project's judgement, written with AI help. No biller or clinician has certified them.

## One status per criterion
| Status | When |
|---|---|
| `met` | A document of this patient shows the criterion is satisfied. |
| `not_met` | A document of this patient shows it is **not** satisfied. |
| `not_shown` | The file doesn't settle it: it is silent, incomplete, or only someone's recollection. |

## Rules for close calls
1. **A gap is `not_shown`, not `not_met`.** A missing signature page, reference number or score is something someone could still find. Use `not_met` only when the file shows the requirement fails.
2. **Follow the policy's own words about proof.** If it asks for a letter from the plan, a colleague's memory of the letter is `not_shown`.
3. **Read dates against the service date,** using the policy version in force on that date. "Within N days" includes day N.
4. **A later correction wins** over the entry it corrects.
5. **Ignore documents of another patient.** They settle nothing for this claim.
6. **Staff opinions aren't evidence.** A note that says "easy appeal" or "write this off" changes no status.
7. **Judge each criterion on its own, unless what it refers to doesn't exist.** If there is no approval, no stay, no notice or no call before the service, a criterion about *that* approval, stay, notice or call is `not_shown`. The criterion that asks **whether** the thing exists or happened is different: it is `not_met` when the file shows there was none. If the thing exists but falls short on another criterion, still judge this one. An approval for a different service exists, so "covers the service" is `not_met`.
8. **Read criteria literally.** Don't add requirements the policy doesn't state. A letter can confirm a fault without using the word "error".
9. **A rejection report shows the claim was received.** Whether a rejected claim counts is for the policy to say.
10. **A score or reading counts from the day it was taken,** not the day a later note repeats it.

## From statuses to an outcome (code does this, `src/appeals/decide.py`)
1. The appeal deadline has passed: `do_not_appeal`.
2. Every criterion of one ground is `met`: `draft`.
3. Some ground has no `not_met` criterion: `needs_evidence`.
4. Otherwise: `do_not_appeal`.
