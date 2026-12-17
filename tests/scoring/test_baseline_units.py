"""Each detector fix on a small hand-built file, so a wrong rule fails here and not only when a dev label moves."""

from __future__ import annotations

from typing import Any

from appeals import baseline as b
from appeals.baseline import File


def doc(doc_id: str, kind: str, day: str, text: str) -> dict[str, Any]:
    return {"doc_id": doc_id, "type": kind, "date": day, "text": text, "patient_id": "PT-1"}


def file(*docs: dict[str, Any], service: str = "2026-05-20", filed: str = "2026-06-30", code: str = "ZZ101") -> File:
    claim = {"service_date": service, "submitted_on": filed, "procedure_code": code}
    return File(sorted(docs, key=lambda d: d["date"]), claim, {})


def status(hit: b.Hit) -> str:
    return hit[0]


# device: sends automatically; a typed-in device does not qualify


def test_device_manual_stays_manual_when_another_note_mentions_returning() -> None:
    f = file(doc("D1", "progress_note", "2026-05-01", "She returned to work this week. She types in each reading by hand."),
             doc("D2", "device_log", "2026-05-02", "Readings transmit to the portal."))  # fmt: skip
    assert status(b.device(f)) == "not_met"


def test_device_manual_put_back_then_automatic() -> None:
    f = file(doc("D1", "device_log", "2026-05-02", "The old cuff needs the patient to type readings in. Put that one back. Issued a cellular cuff."))
    assert status(b.device(f)) == "met"


# retroactive cover


def test_retroactive_negated_is_not_met() -> None:
    f = file(doc("D1", "payer_letter", "2026-07-01", "Coverage has not been restored for visits since 1 January 2026."))
    assert status(b.retroactive(f)) != "met"


def test_retroactive_cover_restored_from_before_service() -> None:
    f = file(doc("D1", "payer_letter", "2026-07-01", "Your cover has been restored from 1 January 2026, so there is no gap."))
    assert status(b.retroactive(f)) == "met"


# lower level of care


def test_lower_level_needs_a_lower_level_not_any_guided_note() -> None:
    f = file(doc("D1", "progress_note", "2026-01-05", "Worked on guided breathing."),
             doc("D2", "progress_note", "2026-03-30", "Guided breathing again. Stopped early because of the noise."))  # fmt: skip
    assert status(b.lower_level(f)) == "not_shown"


def test_lower_level_span_from_first_to_last_dated_contact() -> None:
    f = file(doc("D1", "progress_note", "2026-03-02", "Started the self-help workbook with weekly coach calls."),
             doc("D2", "progress_note", "2026-04-20", "Self-help finished; the last day was 20 April. No change."))  # fmt: skip
    assert status(b.lower_level(f)) == "met"
    short = file(doc("D1", "progress_note", "2026-04-02", "Started the self-help workbook."),
                 doc("D2", "progress_note", "2026-04-20", "Self-help finished; the last day was 20 April."))  # fmt: skip
    assert status(b.lower_level(short)) == "not_met"


# urgency


def test_urgent_ignores_negated_risk_words() -> None:
    f = file(doc("D1", "progress_note", "2026-05-20", "No history of stroke. Blood pressure checked."))
    assert status(b.urgent(f)) != "met"


def test_urgent_serious_risk_of_waiting() -> None:
    f = file(doc("D1", "progress_note", "2026-05-20", "A week of waiting at this pressure could end in a stroke."))
    assert status(b.urgent(f)) == "met"


# treatment plan target needs the word, not a substring


def test_plan_target_is_a_word_with_a_number() -> None:
    plan = doc("D1", "treatment_plan", "2026-05-01", "Weekly sessions. Claim reference: 4471. Signed electronically, 1 May 2026.")
    assert status(b.plan_signed(True)(file(plan))) == "not_met"
    good = doc("D1", "treatment_plan", "2026-05-01", "Aim: PHQ-9 total under 8 by August. Signed electronically, 1 May 2026.")
    assert status(b.plan_signed(True)(file(good))) == "met"


# calls and approvals


def test_call_record_only_for_the_billed_code() -> None:
    f = file(doc("D1", "phone_log", "2026-05-10", "Called about ZZ999. Rep ID 4418. Call ref B-551390."))
    assert b.call_record(f) == b.SILENT


def test_call_after_the_service_is_not_a_record_before_it() -> None:
    f = file(doc("D1", "phone_log", "2026-05-25", "Called about ZZ101. Rep ID 4418. Call ref B-551390."))
    assert status(b.call_record(f)) == "not_met"


def test_told_none_needed_reads_the_clause_for_the_billed_code() -> None:
    f = file(doc("D1", "phone_log", "2026-05-10", "Rep said the check-ins (ZZ003) don't need approval, but the sessions (ZZ101) do."))
    assert status(b.told_none_needed(f)) == "not_met"


def test_no_request_needs_a_negated_asking_verb() -> None:
    wait = file(doc("D1", "billing_note", "2026-06-01", "We have not heard back yet about the request we sent to the plan on 10 July."))
    assert status(b.approval(wait)) != "not_met"
    none = file(doc("D1", "billing_note", "2026-06-01", "Nobody here had asked the plan for approval before the visit."))
    assert status(b.approval(none)) == "not_met"
    denial = file(doc("D1", "billing_note", "2026-06-01", "Denied for no prior authorization."))
    assert status(b.approval(denial)) != "not_met"


def test_approval_printout_is_read_one_request_at_a_time() -> None:
    text = ("REQ 1 RCVD 05/01/26 ZZ999 STAT: APPR 05/02/26 DOS 05/10/26 - 06/10/26 "
            "REQ 2 RCVD 05/03/26 ZZ101 STAT: APPR 05/04/26 DOS 05/15/26 - 06/15/26")  # fmt: skip
    f = file(doc("D1", "authorization_letter", "2026-05-05", text))
    assert status(b.approval_covers(f)) == "met"
    other = file(doc("D1", "authorization_letter", "2026-05-05", text), code="ZZ555")
    assert status(b.approval_covers(other)) == "not_met"


def test_approval_needs_the_plan_to_say_approved() -> None:
    f = file(doc("D1", "payer_letter", "2026-05-05", "Requests sent by fax show the approved dates in the letter only."))
    assert status(b.approval(f)) != "met"


# scores


def test_repeated_total_is_not_a_retake_but_a_retake_is() -> None:
    first = doc("D1", "intake_form", "2026-04-01", "Questionnaires done today, 1 April 2026. GAD-7 total: 12.")
    repeat = doc("D2", "progress_note", "2026-07-10", "GAD-7: 12. Video session.")
    assert status(b.score_within(30)(file(first, repeat, service="2026-07-12"))) == "not_met"
    retake = doc("D2", "progress_note", "2026-07-10", "Retook the questionnaire. GAD-7 score 12.")
    assert status(b.score_within(30)(file(first, retake, service="2026-07-12"))) == "met"


# filing


def test_zero_rejected_is_not_a_rejection() -> None:
    report = doc("D1", "submission_report", "2026-03-12",
                 "Date of service 03/04/2026, procedure ZZ101. Payer response: ACCEPTED, passed on 03/12/2026. 1 claim in this section, 0 rejected.")  # fmt: skip
    assert status(b.earlier_claim(180, False)(file(report, service="2026-03-04"))) == "met"


def test_report_is_read_claim_by_claim() -> None:
    text = ("Claim 1 of 2 Service date 01/14/2026. Procedure ZZ101. Payer result 02/03/2026: REJECTED. "
            "Claim 2 of 2 Service date 01/21/2026. Procedure ZZ101. Payer result 02/03/2026: ACCEPTED.")  # fmt: skip
    report = doc("D1", "submission_report", "2026-08-25", text)
    assert status(b.earlier_claim(180, False)(file(report, service="2026-01-14"))) == "not_met"
    assert status(b.earlier_claim(180, False)(file(report, service="2026-01-21"))) == "met"


def test_never_billed_note_is_not_met() -> None:
    f = file(doc("D1", "billing_note", "2026-06-01", "This is the first time that visit has been billed to them."))
    assert status(b.earlier_claim(120, True)(f)) == "not_met"
    guess = file(doc("D1", "phone_log", "2026-06-01", "Rep suggested that we never sent one."))
    assert status(b.earlier_claim(120, True)(guess)) == "not_shown"


def test_plan_error_in_the_plans_own_words() -> None:
    f = file(doc("D1", "payer_letter", "2026-07-06", "A group of claims never reached an examiner. This happened on our side."))
    assert status(b.plan_error(f)) == "met"


def test_discharge_counts_from_the_last_day_not_the_latest_date() -> None:
    text = "The patient finished the programme on 31 July 2026. Follow-up booked for 14 August 2026."
    f = file(doc("D1", "discharge_summary", "2026-08-03", text), service="2026-09-05")
    assert status(b.discharged(f)) == "not_met"


# round 2: a rule that cannot tell a statement from its negation stays cautious


def test_consent_needs_a_consent_statement_not_a_signature_on_the_note() -> None:
    for text in ("Electronically signed by the clinician.", "Consent form sent to the patient for signature; awaiting return."):
        assert status(b.consent(file(doc("D1", "progress_note", "2026-05-01", text)))) != "met"
    assert status(b.consent(file(doc("D1", "progress_note", "2026-05-01", "The patient agreed to the programme.")))) == "met"


def test_under_way_needs_the_same_care_before_coverage() -> None:
    assert status(b.under_way(file(doc("D1", "progress_note", "2026-05-01", "Ongoing headaches.")))) != "met"


def test_lower_level_negated_mentions_do_not_count() -> None:
    f = file(doc("D1", "progress_note", "2026-03-01", "She has not tried any self-help."),
             doc("D2", "progress_note", "2026-04-30", "Still no self-help workbook or coaching."))  # fmt: skip
    assert status(b.lower_level(f)) != "met"


def test_retroactive_refusal_is_not_a_restoration() -> None:
    for text in ("Your request that coverage be restored from 1 January 2026 has been refused.",
                 "Coverage was not, after a full review, restored from 1 January 2026."):  # fmt: skip
        assert status(b.retroactive(file(doc("D1", "payer_letter", "2026-07-01", text)))) != "met"


def test_urgent_needs_waiting_and_risk_together() -> None:
    assert status(b.urgent(file(doc("D1", "progress_note", "2026-05-20", "Her father had a stroke in 2019.")))) != "met"


def test_plan_error_is_the_plans_not_the_providers() -> None:
    f = file(doc("D1", "payer_letter", "2026-07-06", "Our records show your office lost the original claim."))
    assert status(b.plan_error(f)) != "met"


def test_notified_ignores_a_notice_about_a_denial() -> None:
    f = file(doc("D1", "payer_letter", "2026-05-21", "This notice explains why the claim was denied."))
    assert status(b.notified(f)) != "met"


def test_a_stated_non_retake_is_not_a_retake() -> None:
    first = doc("D1", "intake_form", "2026-04-01", "Questionnaires done today, 1 April 2026. GAD-7 total: 12.")
    again = doc("D2", "progress_note", "2026-07-10", "She has not retaken the questionnaire. GAD-7: 12.")
    assert status(b.score_within(30)(file(first, again, service="2026-07-12"))) == "not_met"


def test_device_with_no_automatic_upload_is_not_met_as_automatic() -> None:
    f = file(doc("D1", "device_log", "2026-05-02", "This cuff has no cellular link and no automatic upload."))
    assert status(b.device(f)) != "met"


def test_no_request_not_claimed_when_the_plan_approved() -> None:
    f = file(doc("D1", "billing_note", "2026-06-01", "Staff did not need to ask again: the plan approved the request on 2 May."))
    assert status(b.approval(f)) != "not_met"


def test_effect_on_relationships_or_work() -> None:
    f = file(doc("D1", "progress_note", "2026-05-20", "She skipped her sister's visit and handed back two projects to her manager."))
    assert status(b.impact(f)) == "met"


# round 3: the harm word itself must be affirmed, and a negation after the phrase counts too


def test_urgent_negated_or_other_person_harm_is_not_met() -> None:
    for text in ("No history of stroke in the past week.", "She is not at risk of stroke; review again in two weeks.",
                 "Her father had a stroke two weeks ago."):  # fmt: skip
        assert status(b.urgent(file(doc("D1", "progress_note", "2026-05-20", text)))) != "met", text


def test_urgent_harm_with_a_delay_still_counts() -> None:
    f = file(doc("D1", "progress_note", "2026-05-20", "Waiting two more weeks risks a stroke for her."))
    assert status(b.urgent(f)) == "met"


def test_affirmed_reads_the_clause_around_the_phrase() -> None:
    assert not b.affirmed("No history of stroke in the past week.", r"stroke")
    assert not b.affirmed("The stroke risk was not raised.", r"stroke")
    assert b.affirmed("It was not raised; waiting risks a stroke.", r"stroke")
    assert b.affirmed("Same device, no breaks.", r"no breaks")


def test_no_draft_from_a_plan_notice_alone() -> None:
    f = file(doc("D1", "progress_note", "2026-05-20", "No history of stroke in the past week."),
             doc("D2", "payer_letter", "2026-05-21", "This notice explains our decision on the claim."))  # fmt: skip
    assert status(b.urgent(f)) != "met"
    assert status(b.notified(f)) != "met"


def test_notified_needs_the_provider_to_have_told_the_plan() -> None:
    f = file(doc("D1", "phone_log", "2026-05-21", "We notified the plan of the admission by phone."))
    assert status(b.notified(f)) == "met"


def test_a_negation_after_the_phrase_blocks_it() -> None:
    lower = file(doc("D1", "progress_note", "2026-03-01", "Self-help workbook not used."),
                 doc("D2", "progress_note", "2026-04-30", "Self-help workbook still not used."))  # fmt: skip
    assert status(b.lower_level(lower)) != "met"
    for text in ("Consent given: no.", "She did not, at the visit or by phone afterwards, give consent; agreement pending."):
        assert status(b.consent(file(doc("D1", "progress_note", "2026-05-01", text)))) != "met", text
    long = "Coverage was not, after a long and very careful review, restored from 1 January 2026."
    assert status(b.retroactive(file(doc("D1", "payer_letter", "2026-07-01", long)))) != "met"
    for text in ("Cellular upload failed; readings never arrived.", "The cellular link is switched off on this cuff."):
        assert status(b.device(file(doc("D1", "device_log", "2026-05-02", text)))) != "met", text


def test_plan_error_needs_an_error_word() -> None:
    f = file(doc("D1", "payer_letter", "2026-07-06", "Our system shows the claim arrived 140 days after the service."))
    assert status(b.plan_error(f)) != "met"
    ok = file(doc("D1", "payer_letter", "2026-07-06", "A system error on our side delayed the claim."))
    assert status(b.plan_error(ok)) == "met"


# round 4: narrow to what main did; a doubtful sentence is not_shown


def test_plan_error_is_the_plans_own_not_the_providers() -> None:
    for text in ("Your claim was late because of a billing error at your office.", "The claim form you sent had an error in the member ID.",
                 "We found a coding mistake in the claim you submitted."):  # fmt: skip
        assert status(b.plan_error(file(doc("D1", "payer_letter", "2026-06-01", text)))) != "met", text


def test_urgent_hedges_denials_and_missing_delay_stay_cautious() -> None:
    for text in ("Waiting two weeks is safe and poses little risk of stroke.", "Waiting two weeks carries minimal risk of stroke.",
                 "A short delay of a few days is unlikely to cause a stroke.", "Patient denies any emergency.",
                 "Stroke is a risk in this patient."):  # fmt: skip
        assert status(b.urgent(file(doc("D1", "progress_note", "2026-05-20", text)))) != "met", text


def test_urgent_end_to_end_hedge_and_notice_give_no_draft() -> None:
    f = file(doc("D1", "progress_note", "2026-05-20", "Waiting two weeks is safe and poses little risk of stroke."),
             doc("D2", "phone_log", "2026-05-21", "We notified the plan of the visit by phone."))  # fmt: skip
    assert status(b.urgent(f)) != "met"


def test_retroactive_conditional_offer_is_not_a_restoration() -> None:
    for text in ("Coverage could be restored from 1 January 2026 if you send proof of income.", "If restored, coverage counts from 1 January 2026."):
        assert status(b.retroactive(file(doc("D1", "payer_letter", "2026-07-01", text)))) != "met", text


def test_notified_needs_the_plan_told_about_the_service() -> None:
    for text in ("Patient reported dizziness by phone.", "Patient called the plan about her card."):
        assert status(b.notified(file(doc("D1", "phone_log", "2026-05-21", text)))) != "met", text


def test_consent_needs_consent_to_the_programme() -> None:
    for text in ("She agreed to come back in a month.", "Agreement on the visit schedule was reached."):
        assert status(b.consent(file(doc("D1", "progress_note", "2026-05-01", text)))) != "met", text
    assert status(b.consent(file(doc("D1", "phone_log", "2026-05-01", "The patient agreed to the monitoring, copay included.")))) == "met"


def test_urgent_conditional_and_negligible_stay_cautious() -> None:
    for text in ("Stroke risk would only rise if she waited many months.", "Stroke risk over the next weeks is negligible."):
        assert status(b.urgent(file(doc("D1", "progress_note", "2026-05-20", text)))) != "met", text


def test_urgent_a_negation_in_another_piece_does_not_cancel_the_harm() -> None:
    f = file(doc("D1", "progress_note", "2026-05-20", "With no way of seeing the readings, a week's delay could have meant a stroke."))
    assert status(b.urgent(f)) == "met"


def test_notified_the_plan_must_be_the_one_told() -> None:
    for text in ("Nurse told the patient the plan covers the visit.", "We were notified by the plan that the visit needs a form."):
        assert status(b.notified(file(doc("D1", "phone_log", "2026-05-21", text)))) != "met", text


def test_plan_error_needs_our_and_the_exclusion_matters() -> None:
    for text in ("The billing company's system error delayed the claim.", "Your clearinghouse had a system outage that week.",
                 "Our system flagged an error in the claim your office sent."):  # fmt: skip
        assert status(b.plan_error(file(doc("D1", "payer_letter", "2026-06-01", text)))) != "met", text


def test_consent_needs_the_patient_as_the_one_agreeing() -> None:
    f = file(doc("D1", "progress_note", "2026-05-01", "The care team agreed to the plan at the case conference."))
    assert status(b.consent(f)) != "met"
    yes = file(doc("D1", "phone_log", "2026-05-01", 'Patient said "yes, sign me up" and I entered the agreement in the chart.'))
    assert status(b.consent(yes)) == "met"


def test_device_entered_readings_are_manual_even_with_a_cellular_link() -> None:
    f = file(doc("D1", "device_log", "2026-05-02", "The cuff has a cellular link. Each evening she enters the readings into the app."))
    assert status(b.device(f)) == "not_met"


def test_device_sim_slot_and_reminders_are_not_automatic_sending() -> None:
    for text in ("The cuff has a SIM slot, which is empty.", "The app sends an automatic reminder; she enters each reading herself."):
        assert status(b.device(file(doc("D1", "device_log", "2026-05-02", text)))) != "met", text
