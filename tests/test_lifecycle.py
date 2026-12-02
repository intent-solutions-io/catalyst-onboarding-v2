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
from tests.test_hold_and_resend import challenges, expire, expired_items, submit, sweep
from tests.test_outbound import FORM, VALID, p2, run_worker, staff, verified_application  # noqa: F401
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
    assert lifecycle.close_unverified() == 1  # only `left`; the paused one stays
    settings.CATALYST_VERIFICATION_RESEND_LIMIT = 1
    other = submit("other@example.test")
    run_worker()
    age_challenges(p2, other, 30)
    assert lifecycle.close_unverified() == 0  # a resend is still allowed
    assert Application.objects.get(pk=held.pk).stage == "submitted"


def test_t1x6_a_lapsed_case_quiet_past_the_second_period_closes_as_inactive(
    p2, settings
):
    from applications.stages import transition
    from correspondence.lapse import LAPSED_EVENT

    settings.CATALYST_INACTIVE_CLOSE_QUIET_DAYS = 30
    app = verified_application("lapsed@example.test")
    with transaction.atomic():
        transition(
            app.pk, (app.stage,), "lapsed", event_kind=LAPSED_EVENT, actor_ref="test"
        )
    assert lifecycle.close_inactive() == 0
    age_events(p2, app, LAPSED_EVENT, 31)
    assert lifecycle.close_inactive() == 1
    app.refresh_from_db()
    assert (
        app.stage == "closed"
        and app.events.get(kind="application_closed").data["reason"] == "inactive"
    )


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
    ):
        assert not lifecycle.withdrawal_intent(text), text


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
