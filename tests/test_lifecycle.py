"""039 slice E (t1x.6): lifecycle without the owner. Synthetic applicants only.

- an expired link is re-sent by the agent, up to the resend limit shared with staff, and only then opens the staff item;
- a pause, or slice E not live, keeps the old behaviour (the staff item);
- an unverified case past the quiet period after its last permitted link closes as `verification_incomplete`, a
  lapsed case past the second period as `inactive`; both are `closed`, never `declined`, and the person may apply again;
- a trusted reply stating a withdrawal queues exactly one confirmation link (the click confirms; nothing closes).
"""

from urllib.parse import urlencode

import pytest
from django.db import transaction
from django.test import Client

from applications.models import Application
from config import authority
from correspondence import lifecycle, staff_actions
from correspondence.models import InboundMessage
from provisioning.models import WithdrawalConfirmation
from tests.test_first_generation_import import v1  # noqa: F401  (fixture chain)
from tests.test_hold_and_resend import challenges, expire, expired_items, submit, sweep
from tests.test_legacy_review import app as legacy_app
from tests.test_legacy_review import legacy  # noqa: F401  (fixture)
from tests.test_outbound import FORM, VALID, p2, run_worker, staff, verified_application  # noqa: F401
from tests.test_reminders import mailbox, parity, ready, remind  # noqa: F401
from tests.test_signing_reminder import collection_complete
from tests.test_signing_reminder import a, c, d, ev, g, s, tls  # noqa: F401
from workflow.models import PendingAction


def resent_events(app):
    return app.events.filter(kind="verification_resent").order_by("id")


def age_events(env, app, kind, days):
    """Test setup only, as the owner: move an append-only event back in time."""
    owner = env.committed.connect("owner", autocommit=True)
    owner.execute(
        "ALTER TABLE applications_applicationevent DISABLE TRIGGER catalyst_append_only"
    )
    try:
        owner.execute(
            "UPDATE applications_applicationevent SET occurred_at = now() - make_interval(days => %s)"
            " WHERE application_id = %s AND kind = %s",
            [days, app.pk, kind],
        )
    finally:
        owner.execute(
            "ALTER TABLE applications_applicationevent ENABLE TRIGGER catalyst_append_only"
        )


def age_challenges(env, app, days):
    owner = env.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE applications_contactchallenge SET created_at = now() - make_interval(days => %s + 1),"
        " expires_at = now() - make_interval(days => %s) WHERE application_id = %s",
        [days, days, app.pk],
    )


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_an_expired_link_is_resent_by_the_agent_up_to_the_limit_then_opens_the_item(
    p2, settings
):
    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 2
    app = submit()
    run_worker()
    for n in (1, 2):
        expire(p2, challenges(app)[-1])
        sweep()
        assert resent_events(app).count() == n and not expired_items().exists()
        event = resent_events(app).last()
        assert (event.actor_type, event.actor_ref) == ("agent", "agent:bob:lifecycle")
        assert PendingAction.objects.filter(
            kind="send_verification", input_ref=str(challenges(app)[-1].public_id)
        ).exists()
    expire(p2, challenges(app)[-1])
    sweep()  # the limit is used up: the staff item, as before slice E
    assert resent_events(app).count() == 2 and expired_items().count() == 1
    # staff and the agent share the limit
    with pytest.raises(staff_actions.Refused, match="resend_limit_reached"):
        staff_actions.resend_verification(
            app.pk, staff(p2, "limit-operator", "Correspondence operator")
        )


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_a_pause_or_slice_e_not_live_keeps_the_staff_item(p2, monkeypatch):
    paused, gated = submit("paused@example.test"), submit("gated@example.test")
    run_worker()
    staff_actions.pause(
        paused.pk,
        staff(p2, "pauser", "Correspondence operator"),
        "Hold this case for review",
    )
    expire(p2, challenges(paused)[0])
    sweep()
    assert (
        not resent_events(paused).exists()
        and expired_items().filter(application=paused).count() == 1
    )
    monkeypatch.setattr(authority, "LIVE", frozenset({"A"}))
    expire(p2, challenges(gated)[0])
    sweep()
    assert (
        not resent_events(gated).exists()
        and expired_items().filter(application=gated).count() == 1
    )


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_an_unverified_case_closes_as_verification_incomplete_never_declined_and_may_reapply(
    p2, settings
):
    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 0
    settings.CATALYST_VERIFICATION_CLOSE_QUIET_DAYS = 7
    app = submit("quiet@example.test")
    run_worker()
    age_challenges(p2, app, 3)
    assert lifecycle.close_unverified() == 0  # inside the quiet period
    age_challenges(p2, app, 8)
    collection_complete()
    assert lifecycle.close_unverified() == 1
    app.refresh_from_db()
    assert app.stage == "closed"
    closing = app.events.get(kind="application_closed")
    assert (
        closing.data["reason"] == "verification_incomplete"
        and closing.actor_type == "agent"
    )
    assert (
        app.events.filter(
            kind="administrative_closure", data__reason="verification_incomplete"
        ).count()
        == 1
    )
    assert not app.qualification_decisions.exists()
    assert lifecycle.close_unverified() == 0  # once
    # the person may apply again
    assert (
        Client()
        .post(
            FORM,
            urlencode({**VALID, "email": "quiet@example.test"}),
            content_type="application/x-www-form-urlencoded",
        )
        .status_code
        == 302
    )
    assert Application.objects.filter(email_key="quiet@example.test").count() == 2


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_resends_left_or_a_pause_keep_an_unverified_case_open(p2, settings):
    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 1
    left, held = submit("left@example.test"), submit("held@example.test")
    run_worker()
    for app in (left, held):
        age_challenges(p2, app, 30)
    staff_actions.pause(
        held.pk,
        staff(p2, "pauser2", "Correspondence operator"),
        "Hold this case for review",
    )
    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 0
    collection_complete()
    assert lifecycle.close_unverified() == 1  # only `left`; the paused one stays
    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 1
    other = submit("other@example.test")
    run_worker()
    age_challenges(p2, other, 30)
    assert lifecycle.close_unverified() == 0  # a resend is still allowed
    assert Application.objects.get(pk=held.pk).stage == "submitted"


@pytest.mark.usefixtures("runtime_agent")
def test_unverified_closure_batch_skips_unavailable_cases(p2, settings):
    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 0
    held, eligible = submit("retained@example.test"), submit("eligible@example.test")
    run_worker()
    age_challenges(p2, held, 60)
    age_challenges(p2, eligible, 40)
    staff_actions.pause(
        held.pk,
        staff(p2, "closure-operator", "Correspondence operator"),
        "Awaiting review",
    )
    collection_complete()
    assert lifecycle.close_unverified(limit=1) == 1
    held.refresh_from_db()
    eligible.refresh_from_db()
    assert (held.stage, eligible.stage) == ("submitted", "closed")


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_a_lapsed_case_quiet_past_the_second_period_closes_as_inactive(
    parity, settings, monkeypatch
):
    from datetime import timedelta
    from types import SimpleNamespace

    from django.utils import timezone
    from correspondence.lapse import LAPSED_EVENT
    from correspondence.models import MailboxCursor
    from tests.test_reminders import fire, sent_question

    settings.CATALYST_INACTIVE_CLOSE_QUIET_DAYS = 30
    app = parity.app
    _, asked = sent_question(parity)
    fire()
    fire(kind="lapse")
    app.refresh_from_db()
    assert app.stage == "lapsed"
    assert app.events.get(kind=LAPSED_EVENT).data["from"] == "awaiting_answers"
    assert app.outbound_messages.filter(
        approved_message__kind="lapse_note", status="accepted_by_server"
    ).exists()
    from assessments.coordinator import explain

    assert "lapsed_waiting_on_applicant" in {row.code for row in explain(app)}
    assert lifecycle.close_inactive() == 0

    # Advance the observation clock, retaining the independent, actual send receipt.
    observed = timezone.now() + timedelta(days=31)
    monkeypatch.setattr(lifecycle, "timezone", SimpleNamespace(now=lambda: observed))
    assert lifecycle.close_inactive() == 0  # unread mailbox: no evidence of silence
    MailboxCursor.objects.update(complete_through_at=observed, state="blocked")
    assert lifecycle.close_inactive() == 0
    MailboxCursor.objects.update(state="ok")
    # A correlated message reaches the collector, but its sender needs a human decision.
    from correspondence import processing
    from tests.test_inbound import collect, reply

    parity.imap.deliver(reply(asked, sender="other@example.test"))
    collect()
    MailboxCursor.objects.update(complete_through_at=observed)
    dispute = app.staff_items.get(reason_code="sender_mismatch", status="open")
    assert lifecycle.close_inactive() == 0
    processing.resolve_exception(
        dispute.pk, "dismiss", parity.decider, "Separate sender reviewed"
    )
    # Disposing of this message leaves a separate pending challenge. Expiry and its own review are required.
    from correspondence import address_change

    assert lifecycle.close_inactive() == 0
    monkeypatch.setattr(
        address_change, "timezone", SimpleNamespace(now=lambda: observed)
    )
    assert address_change.expire_due() == 1
    assert lifecycle.close_inactive() == 0
    remaining = app.staff_items.get(reason_code="identity_conflict", status="open")
    processing.resolve_exception(
        remaining.pk, "acknowledge", parity.decider, "Separate challenge resolved"
    )
    assert lifecycle.close_inactive() == 1
    app.refresh_from_db()
    assert app.stage == "closed"
    assert app.events.get(kind="application_closed").data["reason"] == "inactive"
    assert lifecycle.close_inactive() == 0


def test_t1x6_the_withdrawal_matcher_reads_the_applicants_own_words():
    for text in (
        "I've decided not to proceed with the User Agreement.",
        "Please withdraw my application.",
        "I am no longer interested.",
        "I would like to withdraw.",
    ):
        assert lifecycle.withdrawal_intent(text), text
    for text in (
        "Here is my project account.",
        "Can I withdraw the old attachment and send a new one?",
        "The withdrawal limit on the API was the hard part.",
        # independent review: negations, questions and conditionals never count
        "I don't want to withdraw my application.",
        "Can I withdraw my application?",
        "I will not proceed until I hear back about the liability terms.",
        "Should I withdraw my application if the exam is not available?",
        "I would never want to withdraw.",
    ):
        assert not lifecycle.withdrawal_intent(text), text


def test_t1x6_an_unmarked_outlook_top_quote_is_not_the_applicants_words():
    reply = (
        "Thanks, here is the project account you asked for.\n\n"
        "From: Intent Solutions <agreements@example.test>\n"
        "Sent: Friday\n"
        "Subject: A question\n\n"
        "If you no longer wish to proceed, I would like to withdraw is all you need to say.\n"
    )
    assert not lifecycle.withdrawal_intent(reply)
    assert lifecycle.withdrawal_intent(
        "Please withdraw my application.\n\nFrom: Intent Solutions\nSent: Friday"
    )


def trusted_reply(app, text):
    import hashlib

    digest = hashlib.sha256(text.encode()).hexdigest()
    return InboundMessage.objects.create(
        application=app,
        mailbox_ref="synthetic",
        original_sha256=digest,
        derived_text=text,
        derived_text_sha256=digest,
        status="awaiting_processing",
        classification="human",
        trust_decision="trusted",
    )


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_a_trusted_withdrawal_reply_queues_one_confirmation_link_and_closes_nothing(
    p2,
):
    app = verified_application("leaving@example.test")
    message = trusted_reply(
        app,
        "Thank you, but I have decided not to proceed.\n\n> On Monday you wrote: withdraw",
    )
    with transaction.atomic():
        assert lifecycle.act_on_withdrawal_intent(
            Application.objects.select_for_update().get(pk=app.pk), message
        )
    with transaction.atomic():  # once per reply
        assert not lifecycle.act_on_withdrawal_intent(
            Application.objects.select_for_update().get(pk=app.pk), message
        )
    (row,) = WithdrawalConfirmation.objects.filter(application=app)
    assert row.requested_by == "agent:bob:lifecycle" and row.state == "pending"
    assert (
        PendingAction.objects.filter(
            kind="provision_withdraw_send", input_ref=str(row.public_id)
        ).count()
        == 1
    )
    assert Application.objects.get(pk=app.pk).stage not in ("withdrawn", "closed")
    # a reply without that intent, or one not trusted, does nothing
    other = trusted_reply(app, "Here is my project account.")
    unverified = trusted_reply(app, "I am no longer interested.")
    InboundMessage.objects.filter(pk=unverified.pk).update(trust_decision="unverified")
    unverified.refresh_from_db()
    with transaction.atomic():
        locked = Application.objects.select_for_update().get(pk=app.pk)
        assert not lifecycle.act_on_withdrawal_intent(locked, other)
        assert not lifecycle.act_on_withdrawal_intent(locked, unverified)
    assert WithdrawalConfirmation.objects.filter(application=app).count() == 1


@pytest.mark.parametrize("legacy", ["unverified"], indirect=True)
@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_an_imported_case_in_agreements_with_expired_links_is_never_resent_or_closed(
    legacy, settings
):
    """Production dry count, 2026-12-02: imported cases can be contact-unverified while they are signing. The agent
    neither re-sends nor closes them; they keep the staff item."""
    from applications.models import ContactChallenge
    from applications.stages import transition

    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 0
    app = legacy_app()
    assert app.contact_verified_at is None
    with transaction.atomic():
        transition(
            app.pk,
            (app.stage,),
            "agreements",
            event_kind="synthetic_signing",
            actor_ref="test",
        )
    from datetime import timedelta

    from django.utils import timezone

    ContactChallenge.objects.create(
        application=app,
        email_at_issue=app.email,
        expires_at=timezone.now() + timedelta(hours=1),
    )
    age_challenges(legacy, app, 30)
    app.refresh_from_db()
    assert not lifecycle.native_unstarted(app)
    with transaction.atomic():
        assert (
            lifecycle.try_resend(Application.objects.select_for_update().get(pk=app.pk))
            is None
        )
    assert lifecycle.close_unverified() == 0
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    assert not app.events.filter(kind="verification_resent").exists()
    # A native case still at intake has the right shape, but its last link was never delivered: not closed either.
    native = submit("native-quiet@example.test")
    age_challenges(legacy, native, 30)
    assert lifecycle.native_unstarted(native) and not lifecycle.last_link_delivered(
        native
    )
    assert lifecycle.close_unverified() == 0
    assert Application.objects.get(pk=native.pk).stage == "submitted"


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_a_hard_bounce_keeps_an_unverified_case_open(p2, settings):
    from correspondence.staff_items import open_item

    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 0
    app = submit("bounced@example.test")
    run_worker()
    assert lifecycle.last_link_delivered(app)
    age_challenges(p2, app, 30)
    with transaction.atomic():
        open_item("hard_bounce", f"bounce:{app.public_ref}", application=app)
    assert lifecycle.close_unverified() == 0
    assert Application.objects.get(pk=app.pk).stage == "submitted"


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_a_native_case_past_intake_or_with_a_pending_reply_is_not_closed(
    p2, settings
):
    from applications.stages import transition
    from correspondence.lapse import LAPSED_EVENT
    from correspondence.models import Question

    settings.CATALYST_INACTIVE_CLOSE_QUIET_DAYS = 30
    waiting = verified_application("waiting@example.test")
    Question.objects.create(
        application=waiting, text="Which project?", status=Question.Status.REPLY_PENDING
    )
    with transaction.atomic():
        transition(
            waiting.pk,
            (waiting.stage,),
            "lapsed",
            event_kind=LAPSED_EVENT,
            actor_ref="test",
        )
    age_events(p2, waiting, LAPSED_EVENT, 31)
    assert lifecycle.close_inactive() == 0
    assert Application.objects.get(pk=waiting.pk).stage == "lapsed"


@pytest.mark.usefixtures("runtime_agent")
def test_t1x6_a_case_lapsed_from_agreements_with_an_agreement_instance_is_left_to_a_person(
    p2, settings
):
    """Outstanding signing work remains outside delegated inactivity closure."""
    from agreements.models import (
        AgreementInstance,
        AgreementTemplateVersion,
        AgreementType,
    )
    from applications.stages import transition
    from correspondence.lapse import LAPSED_EVENT

    settings.CATALYST_INACTIVE_CLOSE_QUIET_DAYS = 30
    app = verified_application("signing@example.test")
    template = AgreementTemplateVersion.objects.create(
        agreement_type=AgreementType.objects.get(key="nda"),
        version=91,
        provider_template_ref="synthetic-template",
        provider_template_number=91,
        recipient_slots={"SIGNER:1": 1},
        pdf_sha256="0" * 64,
    )
    from django.utils import timezone

    AgreementTemplateVersion.objects.filter(pk=template.pk).update(
        status="approved", approved_by="user:synthetic", approved_at=timezone.now()
    )
    AgreementInstance.objects.create(
        application=app,
        agreement_type=template.agreement_type,
        template_version=template,
        external_key="synthetic-lapsed-signing",
        issue_status="create_pending",
    )
    with transaction.atomic():
        transition(
            app.pk, (app.stage,), "lapsed", event_kind=LAPSED_EVENT, actor_ref="test"
        )
    age_events(p2, app, LAPSED_EVENT, 31)
    assert lifecycle.close_inactive() == 0
    assert Application.objects.get(pk=app.pk).stage == "lapsed"


def test_a05_revocation_after_resend_queueing_prevents_delivery(
    p2, runtime_agent, settings
):
    application = submit()
    run_worker()
    assert lifecycle.try_resend(application) is None
    expire(p2, challenges(application)[-1])
    assert lifecycle.try_resend(application) == 1
    issued = resent_events(application).get()
    assert "challenge" not in issued.data
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("resend_verification",)
    run_worker()
    run_worker()
    queued = PendingAction.objects.get(
        kind="send_verification", pk=issued.data["pending_action_id"]
    )
    assert queued.status == "cancelled"
    assert "delegation" in queued.last_error
    from assessments import coordinator

    assert coordinator.classify(application).kind == coordinator.TECHNICAL


def test_a05_historical_unbound_agent_resend_and_later_applicant_reissue(
    p2, runtime_agent, settings
):
    from applications.services import reissue_challenge
    from correspondence.staff_items import event

    application = submit()
    run_worker()
    # Persist the original event shape and ordering without rewriting immutable history.
    with transaction.atomic():
        locked = Application.objects.select_for_update().get(pk=application.pk)
        historic = reissue_challenge(locked)
        event(
            locked,
            "verification_resent",
            {"resend_number": 1, "note": "agent: the previous link expired"},
            actor_type="agent",
            actor_ref=lifecycle.ACTOR,
        )
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("resend_verification",)
    run_worker()
    historic_send = PendingAction.objects.get(input_ref=str(historic.public_id))
    assert (
        historic_send.status == "cancelled" and "delegation" in historic_send.last_error
    )

    assert submit().pk == application.pk
    replacement = challenges(application)[-1]
    assert replacement.pk != historic.pk
    run_worker()
    assert (
        PendingAction.objects.get(input_ref=str(replacement.public_id)).status == "done"
    )


def test_a05_withdrawal_link_rechecks_delegation_after_queueing(
    p2, runtime_agent, settings
):
    application = verified_application()
    message = trusted_reply(application, "I would like to withdraw my application.")
    assert lifecycle.act_on_withdrawal_intent(application, message)
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("send_withdrawal_confirmation",)
    run_worker()
    row = WithdrawalConfirmation.objects.get(application=application)
    assert row.state == "pending"
    assert PendingAction.objects.get(input_ref=str(row.public_id)).status == "cancelled"
    assert not application.events.filter(kind="application_closed").exists()
    from assessments import coordinator
    from correspondence.models import StaffItem
    from provisioning.closure import request_withdrawal_link
    from tests.test_agreements import grant

    assert coordinator.classify(application).kind == coordinator.TECHNICAL
    item = StaffItem.objects.get(
        application=application, reason_code="agent_operational_blocker"
    )
    closer = grant(p2, staff(p2, "withdrawal-reviewer"), "close_application")
    replacement = request_withdrawal_link(
        application.pk, closer, "Synthetic applicant request"
    )
    item.refresh_from_db()
    assert item.status == "open"
    run_worker()
    replacement.refresh_from_db()
    item.refresh_from_db()
    assert replacement.state == "sent" and item.status == "resolved"
    assert not application.events.filter(kind="application_closed").exists()


def test_a05_staff_reissue_supersedes_queued_agent_challenge_without_false_blocker(
    p2, runtime_agent, settings
):
    from correspondence.models import StaffItem
    from correspondence.roles import DECISION_MAKER

    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 3
    application = submit()
    run_worker()
    expire(p2, challenges(application)[-1])
    assert lifecycle.try_resend(application) == 1
    old = challenges(application)[-1]
    user = staff(p2, "synthetic-operator", DECISION_MAKER)
    staff_actions.resend_verification(
        application.pk, user, "Synthetic replacement link"
    )
    current = challenges(application)[-1]
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("resend_verification",)
    run_worker()
    assert PendingAction.objects.get(input_ref=str(current.public_id)).status == "done"
    assert (
        PendingAction.objects.get(input_ref=str(old.public_id)).last_error
        == "challenge superseded"
    )
    assert not StaffItem.objects.filter(
        application=application, reason_code="agent_operational_blocker", status="open"
    ).exists()


def test_repeat_intake_delivery_settles_only_the_superseded_resend_blocker(
    p2, runtime_agent, settings
):
    from correspondence.models import StaffItem
    from correspondence.staff_items import open_item

    application = submit()
    run_worker()
    expire(p2, challenges(application)[-1])
    assert lifecycle.try_resend(application) == 1
    challenge = challenges(application)[-1]
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("resend_verification",)
    run_worker()
    old = StaffItem.objects.get(
        application=application,
        dedupe_key=f"verification:{challenge.public_id}",
        status="open",
    )
    unrelated = open_item(
        "agent_operational_blocker", "unrelated-condition", application=application
    )
    assert submit().pk == application.pk
    run_worker()
    old.refresh_from_db()
    unrelated.refresh_from_db()
    assert old.status == "resolved" and unrelated.status == "open"
    assert (
        PendingAction.objects.get(
            input_ref=str(challenges(application)[-1].public_id)
        ).status
        == "done"
    )


def test_confirmed_closure_of_lapsed_signing_reconciles_the_original_envelope(
    s, monkeypatch, settings
):
    from provisioning import closure
    from tests.test_signing_reminder import (
        approve_lapse_wording,
        thirty_days_pass,
        collection_complete,
        due_now,
        grant,
        issued,
        nda,
    )

    from agreements import signing_mail
    from correspondence.models import MessageTemplate, MessageTemplateVersion

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = "https://sign.example.test"
    signing_mail.SEED.create_templates(MessageTemplate, MessageTemplateVersion)
    app = issued(s, monkeypatch)
    instance = nda(app)
    approve_lapse_wording(s)
    collection_complete()
    due_now("remind_signing")
    thirty_days_pass(s, app)
    due_now("lapse")
    app.refresh_from_db()
    assert app.stage == "lapsed" and instance.envelope_id
    closer = grant(s, staff(s, "lapsed-case-closer"), "close_application")
    closure.close_application(
        app.pk, closer, "withdrawn", "Applicant confirmed withdrawal by phone"
    )
    app.refresh_from_db()
    instance.refresh_from_db()
    assert app.stage == "withdrawn" and instance.issue_status == "cancel_pending"
    assert (
        app.events.filter(kind="agreements_stopped", data__reason="withdrawn").count()
        == 1
    )
    run_worker()
    instance.refresh_from_db()
    assert instance.issue_status == "cancelled"
    assert app.agreements.count() == 1
    assert not app.events.filter(kind="application_reopened").exists()


@pytest.mark.parametrize("started", [False, True], ids=["held", "claimed"])
def test_closure_retires_unissued_nda_without_a_provider_effect(
    g, monkeypatch, started
):
    from agreements.handlers import ISSUE_NDA, IssueAgreement
    from provisioning.closure import close_application
    from tests.test_agreements import activate, admitted, approve, grant
    from workflow import ledger

    app = admitted(g, monkeypatch)
    job = PendingAction.objects.get(kind=ISSUE_NDA, subject_id=app.public_ref)
    assert job.status == "held"
    handler = IssueAgreement()
    if started:
        approve(g)
        activate()
        claim = ledger.claim_next({ISSUE_NDA: handler})
        assert claim and claim.id == job.pk
    closer = grant(g, staff(g, "pre-issue-closer"), "close_application")
    close_application(app.pk, closer, "closed", "Administrative case closure by staff")
    if started:
        handler.run(claim)
    job.refresh_from_db()
    assert (job.status, job.attempts) == ("cancelled", int(started))
    assert not app.agreements.exists()


def test_expired_sent_withdrawal_identifies_recovery_without_closing(p2):
    from datetime import timedelta
    from django.core import mail
    from django.utils import timezone
    from assessments.coordinator import explain
    from provisioning import closure
    from tests.test_closure import WITHDRAW_LINK
    from tests.test_agreements import grant

    app = verified_application()
    closer = grant(p2, staff(p2, "link-reissuer"), "close_application")
    closure.request_withdrawal_link(app.pk, closer, "Applicant requested withdrawal")
    run_worker()
    token = WITHDRAW_LINK.search(mail.outbox[-1].body).group(1).split("/")[2]
    assert "withdrawal_confirmation_sent" in {v.code for v in explain(app)}
    WithdrawalConfirmation.objects.filter(application=app).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )
    assert not closure.confirm_withdrawal(token)
    codes = {v.code for v in explain(app)}
    assert "withdrawal_confirmation_sent" not in codes
    assert "withdrawal_confirmation_expired" in codes
    assert (
        app.withdrawals.get().state == "sent"
        and not app.events.filter(kind="application_withdrawn").exists()
    )


def test_restore_distinguishes_matching_conflicting_and_unknown_closure(p2):
    from types import SimpleNamespace
    from config.post_restore import EffectOpener
    from provisioning import closure, restore
    from tests.test_agreements import grant

    app = verified_application()
    closer = grant(p2, staff(p2, "restore-fixture-closer"), "close_application")
    closure.close_application(
        app.pk, closer, "withdrawn", "Confirmed applicant withdrawal"
    )
    opener = EffectOpener(None)

    def replay(case, outcome, seq):
        entry = SimpleNamespace(
            kind="application_closed",
            key=f"application:{case.public_ref}",
            data={"outcome": outcome},
            seq=seq,
        )
        with transaction.atomic():
            return restore.replay([entry], opener)

    assert replay(app, "withdrawn", 1)["reflected"] == 1
    assert replay(app, "closed", 2) == {
        "replayed": 0,
        "reflected": 0,
        "target_missing": 0,
        "items": 1,
    }
    assert replay(app, "closed", 2)["items"] == 0
    assert (
        app.staff_items.filter(
            reason_code="restore_effect_closure_conflict", status="open"
        ).count()
        == 1
    )
    other = verified_application("second@example.test")
    original = other.stage
    assert replay(other, None, 3)["items"] == 1
    other.refresh_from_db()
    assert (
        other.stage == original
        and not other.events.filter(kind="application_closed").exists()
    )


@pytest.mark.parametrize(
    "member_on_file", [False, True], ids=["missing_then_verified", "late_membership"]
)
def test_lapse_rechecks_onboarding_history_before_moving_stage(
    parity,
    settings,
    monkeypatch,
    tmp_path,
    reconciled_synthetic_sources,
    member_on_file,
):
    from applications.models import ApplicationEvent
    from correspondence.lapse import Lapse
    from correspondence.models import ApprovedMessage, MailboxCursor
    from tests.test_reminders import (
        LAPSE_SUBJECT,
        collect,
        fire,
        lapse_actions,
        mails,
        sent_question,
        stage,
    )
    from tests.support import on_file
    from workflow import ledger, onboarding_guard

    sent_question(parity)
    fire()
    [action] = lapse_actions()
    # The timer was legitimately scheduled. Reconcile the same obligation after queuing.
    if member_on_file:
        on_file(
            parity.app.email_key, "--user-agreement", "Synthetic historical membership"
        )
    collect()
    watermark = MailboxCursor.objects.get().complete_through_at
    PendingAction.objects.filter(pk=action.pk).update(due_at=watermark)
    settings.CATALYST_ENV = "production"
    worker = {action.kind: Lapse()}
    empty = tmp_path / "awaiting-lapse-evidence"
    empty.mkdir(mode=0o700)
    with monkeypatch.context() as absent:
        absent.setattr(onboarding_guard, "DIRECTORY", empty)
        assert ledger.run_one(worker)
    action.refresh_from_db()
    assert stage(parity) == "awaiting_answers"
    assert not ApplicationEvent.objects.filter(
        application=parity.app, kind="application_lapsed"
    ).exists()
    assert not ApprovedMessage.objects.filter(
        application=parity.app, kind="lapse_note"
    ).exists()
    assert mails(parity, LAPSE_SUBJECT) == []
    if member_on_file:
        assert (action.status, action.last_error) == (
            "held",
            "onboarding_existing_member",
        )
    else:
        assert (action.status, action.last_error, action.attempts) == (
            "queued",
            onboarding_guard.HISTORY,
            0,
        )
        assert action.due_at > watermark
        PendingAction.objects.filter(pk=action.pk).update(due_at=watermark)
        assert ledger.run_one(worker)
        action.refresh_from_db()
        assert (action.status, action.attempts, stage(parity)) == ("done", 1, "lapsed")
        assert (
            ApprovedMessage.objects.filter(
                application=parity.app, kind="lapse_note"
            ).count()
            == 1
        )
