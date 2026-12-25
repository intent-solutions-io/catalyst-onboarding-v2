"""Bead catalyst-v2-bgl.7 (parity inventory 034 rows 34 and 21): the signing reminder five business days after an
envelope is issued unsigned, the seam agreements.signing_mail leaves for bead bgl.8, the lapse that follows a reminder
by ten quiet business days, and the signature that reopens a lapsed application.

Against the local fake Documenso (tests/test_agreements.py fixture chain) and the scripted SMTP server of `p2`.
"""

from datetime import timedelta
from importlib import import_module

import pytest

from django.db.models.functions import Now
from django.utils import timezone

from agreements import signing_mail, signing_reminder
from applications.models import Application, ApplicationEvent
from correspondence import outbound, reminders, staff_actions
from correspondence.models import (
    ApprovedMessage,
    MailboxCursor,
    MessageTemplate,
    MessageTemplateVersion,
    OutboundMessage,
    StaffItem,
)
from correspondence.roles import OPERATOR, TEMPLATE_OWNER
from correspondence.staff_items import resolve_item
from tests.test_agreements import (  # noqa: F401  (fixture chain and helpers)
    a,
    activate,
    admitted,
    approve,
    c,
    d,
    ev,
    g,
    grant,
    issued,
    nda,
    p2,
    run_worker,
    tls,
)
from tests.test_outbound import staff
from workflow import business_days, ledger
from workflow.models import PendingAction

LAPSE_MIGRATION = import_module("correspondence.migrations.0023_lapse_note")


@pytest.fixture
def s(g, settings):
    """`g` at the first-generation signing cadence, with an issued, unsigned NDA envelope."""
    settings.CATALYST_SIGNING_REMINDER_MAX = 1
    settings.CATALYST_SIGNING_REMINDER_BUSINESS_DAYS = 5
    settings.CATALYST_LAPSE_AFTER_BUSINESS_DAYS = 10
    settings.CATALYST_REMINDER_QUIET_START_HOUR = (
        settings.CATALYST_REMINDER_QUIET_END_HOUR
    ) = 0
    settings.CATALYST_REMINDER_STALE_RETRY_SECONDS = 3600
    return g


def reminders_for(instance):
    return list(
        PendingAction.objects.filter(
            kind="remind_signing", input_ref__startswith=str(instance.public_id)
        ).order_by("id")
    )


def lapses():
    return list(PendingAction.objects.filter(kind="lapse").order_by("id"))


def due_now(kind):
    PendingAction.objects.filter(kind=kind, status="queued").update(due_at=Now())
    run_worker()


def reads_now():
    PendingAction.objects.filter(kind="read_agreement", status="queued").update(
        due_at=timezone.now()
    )
    run_worker()


def events(app, kind):
    return list(
        ApplicationEvent.objects.filter(application=app, kind=kind).order_by("id")
    )


def approve_lapse_wording(env):
    owner = staff(env, "lapse-template-owner", TEMPLATE_OWNER)
    version = MessageTemplateVersion.objects.filter(
        template__key="lapse_note", version=1
    ).first()
    if version is None:
        LAPSE_MIGRATION.create_template(MessageTemplate, MessageTemplateVersion)
        version = MessageTemplateVersion.objects.get(
            template__key="lapse_note", version=1
        )
    outbound.approve_template_version(version.pk, owner)


def collection_complete():
    """A completed-collection watermark ahead of now (016 4.1): the agreements fixtures run no IMAP collector, and a
    lapse never treats an uncollected mailbox as silence."""
    MailboxCursor.objects.update_or_create(
        mailbox_ref="applicants",
        folder="INBOX",
        defaults={
            "complete_through_at": timezone.now() + timedelta(hours=1),
            "start_mode": "from_now",
        },
    )


def test_bgl7_issuing_an_envelope_schedules_one_signing_reminder_five_business_days_on(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    instance = nda(app)
    assert (instance.issue_status, instance.signing_status, app.stage) == (
        "issued",
        "not_started",
        "agreements",
    )
    [reminder] = reminders_for(instance)
    assert (
        reminder.input_ref == f"{instance.public_id}:1" and reminder.status == "queued"
    )
    assert (
        reminder.due_at == business_days.after(reminder.created_at, 5)
        and reminder.due_at.hour == 0
    )
    run_worker()  # not due: nothing runs
    assert reminders_for(instance)[0].status == "queued" and lapses() == []
    handler = __import__("workflow.ledger", fromlist=["handlers"]).handlers()[
        "remind_signing"
    ]
    assert (
        type(handler).__name__ == "RemindSigning"
        and handler.automated
        and handler.redeliverable
    )


def test_bgl7_without_a_service_signing_mail_the_reminder_records_once_that_the_applicant_was_not_reminded(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    instance = nda(app)
    assert signing_mail.available() is False
    due_now("remind_signing")
    [reminder] = reminders_for(instance)
    assert reminder.status == "done"
    [withheld] = events(app, "signing_reminder_withheld")
    assert withheld.data == {
        "instance": str(instance.public_id),
        "n": 1,
        "reason": signing_mail.NOT_AVAILABLE,
    }
    assert (
        StaffItem.objects.filter(
            application=app, reason_code="signing_reminder_unavailable", status="open"
        ).count()
        == 1
    )
    assert lapses() == [] and not events(
        app, "signing_reminder_queued"
    )  # nothing was sent, so nothing lapses
    assert [m["kind"] for m in s.fake.emails] == [
        "signing_request"
    ]  # Documenso's own distribution; nothing more
    due_now("remind_signing")
    run_worker()
    assert (
        len(events(app, "signing_reminder_withheld")) == 1
        and len(reminders_for(instance)) == 1
    )


def test_bgl7_through_the_seam_the_reminder_goes_once_and_the_lapse_and_the_signature_follow(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    instance = nda(app)
    sent = []

    def resend_link(
        instance, *, actor_ref, series
    ):  # bgl.8's job: database rows only, as the contract says
        assert series == 1  # the reminder's number is the link's series
        sent.append((str(instance.public_id), actor_ref))
        return f"synthetic-send-ref-{len(sent)}"

    monkeypatch.setattr(signing_reminder.signing_mail, "resend_link", resend_link)
    due_now("remind_signing")
    assert sent == [
        (str(instance.public_id), f"pending_action:{reminders_for(instance)[0].pk}")
    ]
    [queued] = events(app, "signing_reminder_queued")
    assert queued.data == {
        "instance": str(instance.public_id),
        "n": 1,
        "send_ref": "synthetic-send-ref-1",
    }
    assert (
        len(reminders_for(instance)) == 1
    )  # the maximum is one: no second reminder is scheduled
    [lapse] = lapses()
    assert (
        lapse.input_ref == f"agreement:{instance.public_id}"
        and lapse.due_at == business_days.after(lapse.created_at, 10)
    )
    due_now("remind_signing")
    run_worker()
    assert len(sent) == 1  # a finished reminder is never run again
    # Ten quiet business days later (made due): the application lapses from `agreements` with one closing note.
    approve_lapse_wording(s)
    collection_complete()
    due_now("lapse")
    assert Application.objects.get(pk=app.pk).stage == "lapsed"
    [moved] = events(app, "application_lapsed")
    assert moved.data == {
        "from": "agreements",
        "to": "lapsed",
        "trigger": f"agreement:{instance.public_id}",
    }
    [note] = ApprovedMessage.objects.filter(application=app, kind="lapse_note")
    assert note.disposition == "accepted_by_server" and lapses()[0].status == "done"
    assert (
        nda(Application.objects.get(pk=app.pk)).issue_status == "issued"
    )  # nothing is cancelled at the provider
    # The applicant signs after all: the next read reopens the application to `agreements`, then verifies as usual.
    s.fake.sign(instance.envelope_id)
    reads_now()
    app = Application.objects.get(pk=app.pk)
    [reopened] = events(app, "application_reopened")
    assert reopened.data == {
        "from": "lapsed",
        "to": "agreements",
        "trigger": f"signature:{instance.public_id}",
    }
    assert nda(app).signing_status == "signing_complete_verified"
    assert app.stage in (
        "agreements",
        "agreements_complete",
    )  # the D-15 sequence continues from where it lapsed
    assert (
        ApprovedMessage.objects.filter(application=app, kind="lapse_note").count() == 1
    )


def test_bgl7_a_signature_before_the_reminder_cancels_it_and_a_pause_holds_it(
    s, monkeypatch
):
    app = issued(s, monkeypatch)
    instance = nda(app)
    operator = staff(s, "signing-reminder-operator", OPERATOR)
    staff_actions.pause(
        app.pk, operator, "Checking the applicant's details first"
    )  # the audited staff pause (F)
    due_now("remind_signing")
    assert (
        reminders_for(instance)[0].status == "queued"
    )  # an automated kind is never claimed while paused
    staff_actions.resume(app.pk, operator, "Details checked, carry on")
    s.fake.sign(instance.envelope_id)
    reads_now()
    assert nda(app).signing_status == "signing_complete_verified"
    due_now("remind_signing")
    [reminder] = reminders_for(instance)
    assert (reminder.status, reminder.last_error) == ("cancelled", "agreement_moved")
    assert (
        not events(app, "signing_reminder_withheld")
        and not events(app, "signing_reminder_queued")
        and lapses() == []
    )


def test_bgl7_closing_the_application_cancels_its_signing_reminder_and_its_lapse(
    s, monkeypatch
):
    """A closed or withdrawn application is reminded of nothing and never lapses; left queued (under a pause, for good)
    the follow-ups would also keep the person's erasure refused as open work (9kg.87's rule)."""
    from provisioning import closure

    app = issued(s, monkeypatch)
    instance = nda(app)
    signing_reminder.schedule_lapse(
        instance
    )  # as after a reminder went out through the seam
    closer = grant(s, staff(s, "signing-closer"), "close_application")
    closure.close_application(
        app.pk, closer, "closed", "Programme ended for this applicant"
    )
    assert Application.objects.get(pk=app.pk).stage == "closed"
    assert [
        (x.kind, x.status, x.last_error) for x in reminders_for(instance) + lapses()
    ] == [
        ("remind_signing", "cancelled", "application_closed"),
        ("lapse", "cancelled", "application_closed"),
    ]


def test_bgl7_under_the_service_distribution_the_reminder_sends_the_signing_link_once_more(
    s, monkeypatch, settings
):
    """bgl.7 x bgl.8 (parity integration): with the service sending the link (distribution "service"), the reminder
    queues the same link mail as series 1 through `signing_mail.enqueue_signing_link`, the link goes out once more,
    and the lapse follows the last reminder."""
    from django.core import mail

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = "https://sign.example.test"
    signing_mail.SEED.create_templates(MessageTemplate, MessageTemplateVersion)
    assert signing_mail.available() is True
    app = issued(s, monkeypatch)
    instance = nda(app)
    first = [m for m in mail.outbox if "/sign/" in m.body]
    assert (
        len(first) == 1 and s.fake.emails == []
    )  # series 0 at issue, from the service; the provider mailed nobody
    due_now("remind_signing")
    run_worker()  # the queued link send (series 1) runs
    [reminder] = reminders_for(instance)
    assert reminder.status == "done"
    [queued] = events(app, "signing_reminder_queued")
    assert queued.data == {
        "instance": str(instance.public_id),
        "n": 1,
        "send_ref": signing_mail.action_key(instance, 1),
    }
    link = PendingAction.objects.get(
        idempotency_key=signing_mail.action_key(instance, 1)
    )
    assert (link.kind, link.status) == (signing_mail.KIND, "done")
    links = [m for m in mail.outbox if "/sign/" in m.body]
    assert (
        len(links) == 2
        and links[1].to == first[0].to
        and links[1].body == first[0].body
    )  # the same link mail
    assert app.events.filter(kind="agreement_link_sent", data__series=1).count() == 1
    assert not events(app, "signing_reminder_withheld")
    assert not StaffItem.objects.filter(
        application=app, reason_code="signing_reminder_unavailable"
    ).exists()
    [lapse] = lapses()
    assert lapse.input_ref == f"agreement:{instance.public_id}"
    # a redelivered reminder write queues nothing new: the series key is unique and the same reference comes back
    from django.db import transaction

    with transaction.atomic():
        assert signing_mail.resend_link(
            instance, actor_ref="t", series=1
        ) == signing_mail.action_key(instance, 1)
    assert (
        PendingAction.objects.filter(
            kind=signing_mail.KIND, idempotency_key=signing_mail.action_key(instance, 1)
        ).count()
        == 1
    )


def test_bgl11_the_lapse_note_is_sent_multipart_and_greets_by_first_name(
    s, monkeypatch
):
    """bgl.11 x bgl.7 (parity integration): the closing note goes through the frozen-message path, so an approved
    version with an HTML part is frozen with its values and sent as text plus HTML."""
    from correspondence.rendering import version_digest

    app = issued(s, monkeypatch)
    instance = nda(app)
    if not MessageTemplateVersion.objects.filter(
        template__key="lapse_note", version=1
    ).exists():
        LAPSE_MIGRATION.create_template(MessageTemplate, MessageTemplateVersion)
    template = MessageTemplate.objects.get(key="lapse_note")
    subject, body, page = (
        "Your application",
        "Hello $first_name,\nSet aside.\n",
        "<p>Hello $first_name,</p><p>Set aside.</p>\n",
    )
    version = MessageTemplateVersion.objects.create(
        template=template,
        version=2,
        subject=subject,
        body_text=body,
        body_html=page,
        variables=["first_name"],
        content_sha256=version_digest(subject, body, page),
    )
    outbound.approve_template_version(
        version.pk, staff(s, "lapse-html-owner", TEMPLATE_OWNER)
    )
    collection_complete()
    signing_reminder.schedule_lapse(instance)
    due_now("lapse")
    run_worker()
    first = app.display_name.split()[0]
    [note] = ApprovedMessage.objects.filter(application=app, kind="lapse_note")
    assert (
        note.frozen_body == f"Hello {first},\nSet aside.\n"
        and note.reproducible_inputs["html_values"] == {"first_name": first}
    )
    assert note.disposition == "accepted_by_server"
    sent = s.server.parsed()
    assert sent.get_content_type() == "multipart/alternative"
    text, html = (
        part.get_content().replace("\r\n", "\n") for part in sent.iter_parts()
    )
    assert (
        text == note.frozen_body and html == f"<p>Hello {first},</p><p>Set aside.</p>\n"
    )


# --- bbl.18.5: automated mail waits while a person owes the applicant an answer --------------------------------------
#
# An applicant who writes back with a question (or whose withdrawal never reached the onboarding mailbox) must not also
# receive the next automated signing reminder or closing note. 004 J-08 and 016 section 5 say a question reminder is
# suppressed while a trusted reply awaits processing; the signing reminder and the lapse never inherited that.


def a_reply(app, status="awaiting_processing", classification="human", trust="trusted"):
    """A message from the applicant that nothing has processed: no item, no question link, no queued work."""
    from correspondence.models import InboundMessage

    return InboundMessage.objects.create(
        application=app,
        mailbox_ref="applicants",
        derived_text="A question about the agreement.",
        derived_text_sha256="1" * 64,
        classification=classification,
        trust_decision=trust,
        status=status,
        from_matches_verified_address=True,
    )


def held_events(app):
    return events(app, "automated_mail_held_for_person")


def link_mails():
    from django.core import mail

    return [m for m in mail.outbox if "/sign/" in m.body]


def processed(message):
    type(message).objects.filter(pk=message.pk).update(
        status="processed"
    )  # a person dealt with the reply


@pytest.fixture
def service(s, settings):
    """`s` with the service sending the signing link itself, so a reminder is a real second mail."""
    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = "https://sign.example.test"
    signing_mail.SEED.create_templates(MessageTemplate, MessageTemplateVersion)
    return s


def test_bbl18_5_remind_signing_holds_for_unprocessed_reply(service, monkeypatch):
    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    message = a_reply(app)
    due_now("remind_signing")
    [reminder] = reminders_for(instance)
    assert (reminder.status, reminder.last_error, reminder.attempts) == (
        "queued",
        "human_reply_pending",
        0,
    )
    assert (
        len(link_mails()) == sent_before
        and not events(app, "signing_reminder_queued")
        and lapses() == []
    )
    assert not PendingAction.objects.filter(
        idempotency_key=signing_mail.action_key(instance, 1)
    ).exists()
    due_now(
        "remind_signing"
    )  # looked at again: still held, still one event for the episode
    due_now("remind_signing")
    assert len(held_events(app)) == 1
    assert held_events(app)[0].data == {
        "action": "remind_signing",
        "pending_action": reminder.pk,
        "reason": "human_reply_pending",
        "cause": f"inbound:{message.public_id}",
        "began": True,
    }
    processed(message)
    due_now("remind_signing")
    assert reminders_for(instance)[0].status == "done" and events(
        app, "signing_reminder_queued"
    )
    assert len(link_mails()) == sent_before + 1


def test_bbl18_5_remind_signing_holds_for_open_reserved_item(service, monkeypatch):
    from correspondence.staff_items import open_item, resolve_item

    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    item = open_item(
        "reply_needs_review",
        "inbound:00000000-0000-0000-0000-00000000bb18",
        application=app,
    )
    due_now("remind_signing")
    [reminder] = reminders_for(instance)
    assert (reminder.status, reminder.last_error, reminder.attempts) == (
        "queued",
        "reserved_item_open",
        0,
    )
    assert len(link_mails()) == sent_before and len(held_events(app)) == 1
    resolve_item(item, code="answered", actor_ref="synthetic-staff")
    due_now("remind_signing")
    assert (
        reminders_for(instance)[0].status == "done"
        and len(link_mails()) == sent_before + 1
    )


def test_bbl18_5_remind_signing_still_sends_when_nothing_is_owed(service, monkeypatch):
    """The positive case: an automatic reply, a processed reply, a technical item of Bob's own and a resolved item are
    nobody owing the applicant anything, so the reminder goes as before."""
    from correspondence.staff_items import open_item, resolve_item

    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    a_reply(app, classification="automatic")
    a_reply(app, status="processed")
    open_item(
        "agent_operational_blocker", f"coordinator:{app.public_ref}", application=app
    )
    resolve_item(
        open_item("reply_needs_review", "inbound:synthetic-resolved", application=app),
        code="answered",
        actor_ref="synthetic-staff",
    )
    due_now("remind_signing")
    assert reminders_for(instance)[0].status == "done"
    assert not held_events(app) and len(link_mails()) == sent_before + 1


def waits_ten_quiet_days_from(ended):
    [lapse] = lapses()
    assert (lapse.status, lapse.last_error, lapse.attempts) == (
        "queued",
        "hold_ended",
        0,
    )
    late = lapse.due_at - business_days.after(ended, 10)
    assert timedelta(0) <= late < timedelta(minutes=1)


def after_ten_quiet_days(monkeypatch):
    """The handler's clock, sixteen days on: at least ten business days, whatever today is."""
    later = timezone.now() + timedelta(days=16)
    monkeypatch.setattr(reminders, "db_now", lambda: later)


def test_bbl18_5_lapse_holds_for_reply_older_than_anchor(s, monkeypatch):
    app = issued(s, monkeypatch)
    instance = nda(app)
    message = a_reply(
        app
    )  # before the lapse exists, so the lapse's own "heard from since" rule does not see it
    signing_reminder.schedule_lapse(instance)
    approve_lapse_wording(s)
    collection_complete()
    due_now("lapse")
    [lapse] = lapses()
    assert (lapse.status, lapse.last_error, lapse.attempts) == (
        "queued",
        "human_reply_pending",
        0,
    )
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    assert not ApprovedMessage.objects.filter(
        application=app, kind="lapse_note"
    ).exists()
    assert not events(app, "application_lapsed") and len(held_events(app)) == 1
    processed(
        message
    )  # settled without an item: the quiet days start again at the next look
    due_now("lapse")
    waits_ten_quiet_days_from(timezone.now())
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    due_now("lapse")
    assert (
        Application.objects.get(pk=app.pk).stage == "lapsed"
        and lapses()[0].status == "done"
    )


@pytest.mark.parametrize("hold", ["pause", "item"])
def test_bbl25_a_hold_that_covered_the_quiet_days_starts_them_again(
    s, monkeypatch, hold
):
    """The closing fell due while the case was paused, or a person settled its reply shortly before. The applicant was
    waiting for us, so the note must not follow within the hour: the ten quiet days count from the end of the hold."""
    from correspondence.staff_items import open_item, resolve_item

    app = issued(s, monkeypatch)
    signing_reminder.schedule_lapse(nda(app))
    approve_lapse_wording(s)
    collection_complete()
    if hold == "pause":
        operator = staff(s, "quiet-days-operator", OPERATOR)
        staff_actions.pause(app.pk, operator, "Their questions wait for us")
        due_now("lapse")
        assert lapses()[0].last_error == ""  # never looked at while paused
        staff_actions.resume(app.pk, operator, "Every question is answered")
        [ended] = [e.occurred_at for e in events(app, "automation_resumed")]
    else:
        item = open_item("reply_needs_review", "inbound:quiet-days", application=app)
        resolve_item(item, code="answered", actor_ref="synthetic-staff")
        item.refresh_from_db()
        ended = item.resolution.resolved_at
    due_now("lapse")
    waits_ten_quiet_days_from(ended)
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    notes = ApprovedMessage.objects.filter(application=app, kind="lapse_note")
    assert not notes.exists()
    after_ten_quiet_days(monkeypatch)
    due_now("lapse")
    assert Application.objects.get(pk=app.pk).stage == "lapsed" and notes.count() == 1


def test_bbl25_an_item_that_reserves_nothing_leaves_the_quiet_days_alone(
    s, monkeypatch
):
    """Bob's own items and internal ones never kept an applicant waiting, so their end moves no closing."""
    from correspondence.staff_items import open_item, resolve_item

    app = issued(s, monkeypatch)
    signing_reminder.schedule_lapse(nda(app))
    approve_lapse_wording(s)
    collection_complete()
    for reason, key in (
        ("agent_operational_blocker", f"coordinator:{app.public_ref}"),
        ("agent_wait_exceeded", "held_wait:synthetic"),
        ("filed_copy_failed", "synthetic-copy"),
    ):
        resolve_item(
            open_item(reason, key, application=app),
            code="dismiss",
            actor_ref="synthetic-staff",
        )
    due_now("lapse")
    assert Application.objects.get(pk=app.pk).stage == "lapsed"


def test_bbl18_5_lapse_cancel_still_wins_over_hold(s, monkeypatch):
    app = issued(s, monkeypatch)
    instance = nda(app)
    signing_reminder.schedule_lapse(instance)
    approve_lapse_wording(s)
    collection_complete()
    a_reply(
        app
    )  # arrives after the lapse was scheduled: the applicant is alive, so the lapse ends, held or not
    due_now("lapse")
    [lapse] = lapses()
    assert (lapse.status, lapse.last_error) == ("cancelled", "applicant_replied")
    assert Application.objects.get(pk=app.pk).stage == "agreements" and not held_events(
        app
    )


def issued_with_its_link_waiting(env, monkeypatch):
    """An issued envelope whose first link has not left: its row is not due yet."""
    queue = signing_mail.enqueue_signing_link

    def queue_for_later(instance, series=0):
        row = queue(instance, series)
        if series == 0:
            PendingAction.objects.filter(pk=row.pk).update(
                due_at=Now() + timedelta(days=1)
            )
        return row

    monkeypatch.setattr(signing_mail, "enqueue_signing_link", queue_for_later)
    app = issued(env, monkeypatch)
    instance = nda(app)
    first = PendingAction.objects.get(
        idempotency_key=signing_mail.action_key(instance, 0)
    )
    assert (instance.issue_status, first.status) == ("issued", "queued")
    assert not link_mails()
    return app, instance, first


@pytest.mark.parametrize("held", [False, True])
def test_9kg789_the_reminder_counts_from_the_day_the_first_link_left(
    service, monkeypatch, held
):
    """A first link that waited past the reminder's date must not arrive together with the reminder's copy of it. Both
    the reminder and the closing it schedules follow the day the applicant got the link."""
    app, instance, first = issued_with_its_link_waiting(service, monkeypatch)
    if held:  # for source evidence: the sweep releases it
        PendingAction.objects.filter(pk=first.pk).update(
            status="held", last_error=ledger.SOURCE_WAIT_EXCEEDED
        )
    due_now("remind_signing")  # the link is still on its way
    [reminder] = reminders_for(instance)
    assert (reminder.status, reminder.last_error, reminder.attempts) == (
        "queued",
        "signing_link_pending",
        0,
    )
    # It leaves a week after the issue the reminder was dated from.
    PendingAction.objects.filter(pk=first.pk).update(status="queued", due_at=Now())
    service.committed.connect("owner", autocommit=True).execute(
        "UPDATE workflow_pendingaction SET created_at = created_at - interval '7 days' WHERE id = %s",
        [reminder.pk],
    )
    run_worker()
    assert len(link_mails()) == 1
    due_now("remind_signing")
    [reminder] = reminders_for(instance)
    assert (reminder.status, reminder.last_error, reminder.attempts) == (
        "queued",
        "signing_link_recent",
        0,
    )
    [mail] = app.outbound_messages.filter(pending_action=first)
    late = reminder.due_at - business_days.after(mail.sent_at, 5)
    assert timedelta(0) <= late < timedelta(minutes=1)
    assert len(link_mails()) == 1 and not lapses()
    # The applicant has had it for five business days: the reminder goes once, and the closing is dated from it.
    app.outbound_messages.filter(pk=mail.pk).update(sent_at=Now() - timedelta(days=8))
    due_now("remind_signing")
    run_worker()
    assert reminders_for(instance)[0].status == "done" and len(link_mails()) == 2
    assert [row.status for row in lapses()] == ["queued"]


@pytest.mark.parametrize(
    "status, reason", [("failed", ""), ("held", "onboarding_source_evidence_invalid")]
)
def test_9kg789_a_first_link_that_never_leaves_does_not_stop_the_reminder(
    service, monkeypatch, status, reason
):
    """It failed, or it is held for a reason nothing releases. Waiting for it would leave the applicant without any
    link and nobody would hear of it: the reminder's own checks decide, and it brings the link."""
    _, instance, first = issued_with_its_link_waiting(service, monkeypatch)
    PendingAction.objects.filter(pk=first.pk).update(status=status, last_error=reason)
    due_now("remind_signing")
    run_worker()
    assert reminders_for(instance)[0].status == "done" and len(link_mails()) == 1
    first.refresh_from_db()
    assert (first.status, first.last_error) == (status, reason)


def step(kind):
    [row] = PendingAction.objects.filter(kind=kind)
    return row.status, row.last_error, row.attempts


def queued_days_ago(env, days, *rows):
    env.committed.connect("owner", autocommit=True).execute(
        "UPDATE workflow_pendingaction SET created_at = created_at - make_interval(days => %s) WHERE id = ANY(%s)",
        [days, [row.pk for row in rows]],
    )


def a_reminder_that_left_no_link(env, monkeypatch, **state):
    """As the release before this one leaves it: the first link went out three weeks ago, the reminder queued its copy and
    dated the closing two weeks ago, and the copy did not leave."""
    app = issued(env, monkeypatch)
    instance = nda(app)
    app.outbound_messages.update(sent_at=Now() - timedelta(days=21))
    again = signing_mail.enqueue_signing_link(instance, series=1)
    PendingAction.objects.filter(pk=again.pk).update(
        due_at=Now() + timedelta(days=1), **state
    )
    signing_reminder.schedule_lapse(instance)
    queued_days_ago(env, 14, again, lapses()[0])
    approve_lapse_wording(env)
    collection_complete()
    return app, again


@pytest.mark.parametrize("held", [False, True])
def test_9kg789_the_closing_counts_from_the_day_the_last_link_left(
    service, monkeypatch, held
):
    """The reminder's link can leave long after the reminder dated the closing. The closing note must not follow it within
    days: the applicant keeps the ten quiet days."""
    app, again = a_reminder_that_left_no_link(
        service,
        monkeypatch,
        **(
            {"status": "held", "last_error": ledger.SOURCE_WAIT_EXCEEDED}
            if held
            else {}
        ),
    )
    due_now("lapse")  # the link is still on its way
    assert step("lapse") == ("queued", "signing_link_pending", 0)
    PendingAction.objects.filter(pk=again.pk).update(status="queued", due_at=Now())
    run_worker()  # freed: it leaves today
    [mail] = app.outbound_messages.filter(pending_action=again)
    due_now("lapse")
    assert step("lapse") == ("queued", "signing_link_recent", 0)
    late = lapses()[0].due_at - business_days.after(mail.sent_at, 10)
    assert timedelta(0) <= late < timedelta(minutes=1)
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    notes = ApprovedMessage.objects.filter(application=app, kind="lapse_note")
    assert not notes.exists()
    # Ten quiet business days after that link the case closes, with one note.
    app.outbound_messages.filter(pk=mail.pk).update(sent_at=Now() - timedelta(days=15))
    due_now("lapse")
    assert Application.objects.get(pk=app.pk).stage == "lapsed" and notes.count() == 1


def test_9kg789_a_link_with_no_known_outcome_counts_from_its_attempt(
    service, monkeypatch
):
    """The mail server may have taken the reminder's link although its answer never came. The applicant may have it, so
    the closing keeps ten quiet business days from that attempt. Then it runs: nothing waits for the answer."""
    app, again = a_reminder_that_left_no_link(
        service,
        monkeypatch,
        status="uncertain",
        last_error="signing_link_outcome_unknown",
    )
    first = app.outbound_messages.get(pending_action__kind=signing_mail.KIND)
    attempt = OutboundMessage.objects.create(
        application=app,
        pending_action=again,
        attempt_number=1,
        template_key=first.template_key,
        template_version=first.template_version,
        recipient=first.recipient,
        status="unknown",
    )
    due_now("lapse")
    assert step("lapse") == ("queued", "signing_link_recent", 0)
    service.committed.connect("owner", autocommit=True).execute(
        "UPDATE correspondence_outboundmessage SET created_at = created_at - interval '15 days' WHERE id = %s",
        [attempt.pk],
    )
    due_now("lapse")
    assert Application.objects.get(pk=app.pk).stage == "lapsed"


@pytest.mark.parametrize(
    "status, reason", [("failed", ""), ("held", "onboarding_source_evidence_invalid")]
)
def test_9kg789_a_repeated_link_that_never_leaves_does_not_hold_the_closing(
    service, monkeypatch, status, reason
):
    """Waiting for it would keep the case open without end and nobody would hear of it: the closing counts from the
    link that did leave."""
    app, again = a_reminder_that_left_no_link(
        service, monkeypatch, status=status, last_error=reason
    )
    due_now("lapse")
    assert Application.objects.get(pk=app.pk).stage == "lapsed"
    again.refresh_from_db()
    assert (again.status, again.last_error) == (status, reason)


def test_9kg789_a_repeated_link_never_leaves_together_with_the_first(
    service, monkeypatch
):
    """The release before this one could queue the reminder's copy while the first link was still held. Once both can
    leave, the copy follows the first link by the whole period."""
    app, instance, first = issued_with_its_link_waiting(service, monkeypatch)
    again = signing_mail.enqueue_signing_link(instance, series=1)

    def look():
        PendingAction.objects.filter(pk=again.pk).update(due_at=Now())
        run_worker()
        again.refresh_from_db()
        return again.status, again.last_error, again.attempts, len(link_mails())

    assert look() == ("queued", "signing_link_pending", 0, 0)
    PendingAction.objects.filter(pk=first.pk).update(due_at=Now())  # the same day
    run_worker()
    assert look() == ("queued", "signing_link_recent", 0, 1)
    app.outbound_messages.filter(pending_action=first).update(
        sent_at=Now() - timedelta(days=8)
    )
    assert look()[::3] == ("done", 2)


def test_bbl18_5_send_signing_link_series1_defers_when_reply_lands_after_reminder(
    service, monkeypatch
):
    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    # a reminder run just before the reply arrived queued this send; the reply lands before the send runs
    signing_mail.enqueue_signing_link(instance, series=1)
    message = a_reply(app)
    run_worker()
    link = PendingAction.objects.get(
        idempotency_key=signing_mail.action_key(instance, 1)
    )
    assert (link.status, link.last_error, link.attempts) == (
        "queued",
        "human_reply_pending",
        0,
    )
    assert len(link_mails()) == sent_before
    processed(message)
    PendingAction.objects.filter(pk=link.pk).update(due_at=Now())
    run_worker()
    assert (
        PendingAction.objects.get(pk=link.pk).status == "done"
        and len(link_mails()) == sent_before + 1
    )


def test_bbl18_5_send_signing_link_series0_unaffected(service, monkeypatch):
    app = admitted(service, monkeypatch)
    a_reply(app)  # an unprocessed reply exists before the first link is sent
    approve(service)
    activate()
    run_worker()
    app = Application.objects.get(pk=app.pk)
    instance = nda(app)
    first = PendingAction.objects.get(
        idempotency_key=signing_mail.action_key(instance, 0)
    )
    assert first.status == "done" and len(link_mails()) == 1


def test_bbl18_5_send_signing_link_skips_terminal_even_if_instance_issued(
    service, monkeypatch
):
    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    signing_mail.enqueue_signing_link(instance, series=3)
    service.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET stage = 'withdrawn' WHERE id = %s",
        [app.pk],
    )  # test setup
    assert nda(Application.objects.get(pk=app.pk)).issue_status == "issued"
    run_worker()
    link = PendingAction.objects.get(
        idempotency_key=signing_mail.action_key(instance, 3)
    )
    assert (link.status, link.last_error) == ("cancelled", "application_closed")
    assert len(link_mails()) == sent_before


def test_bbl18_5_withdrawn_case_gets_no_signing_reminder_or_lapse(service, monkeypatch):
    from provisioning import closure

    app = issued(service, monkeypatch)
    instance = nda(app)
    signing_reminder.schedule_lapse(instance)
    sent_before = len(link_mails())
    closer = grant(service, staff(service, "signing-closer-18"), "close_application")
    closure.close_application(app.pk, closer, "withdrawn", "The applicant withdrew")
    assert Application.objects.get(pk=app.pk).stage == "withdrawn"
    # a stale queued row (an older action after a restore, say) still sends nothing
    PendingAction.objects.filter(kind__in=("remind_signing", "lapse")).update(
        status="queued", due_at=Now()
    )
    run_worker()
    assert [
        (x.kind, x.status, x.last_error) for x in reminders_for(instance) + lapses()
    ] == [
        ("remind_signing", "cancelled", "application_closed"),
        ("lapse", "cancelled", "application_closed"),
    ]
    assert len(link_mails()) == sent_before and not events(
        app, "signing_reminder_queued"
    )
    assert not ApprovedMessage.objects.filter(
        application=app, kind="lapse_note"
    ).exists()


def test_bbl18_5_paused_case_gets_no_signing_reminder(service, monkeypatch):
    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    operator = staff(service, "signing-reminder-operator-18", OPERATOR)
    staff_actions.pause(app.pk, operator, "The applicant asked us to wait")
    signing_mail.enqueue_signing_link(
        instance, series=4
    )  # a send already queued when the pause was set
    due_now("remind_signing")
    run_worker()
    assert reminders_for(instance)[0].status == "queued"
    link = PendingAction.objects.get(
        idempotency_key=signing_mail.action_key(instance, 4)
    )
    assert link.status == "queued" and len(link_mails()) == sent_before


def test_bbl18_5_a_second_hold_episode_writes_a_second_event(service, monkeypatch):
    """The event is per hold episode, keyed to its cause: a reply dealt with and a new reply arriving is a new episode."""
    app = issued(service, monkeypatch)
    instance = nda(app)
    first = a_reply(app)
    due_now("remind_signing")
    due_now("remind_signing")
    assert [e.data["cause"] for e in held_events(app)] == [f"inbound:{first.public_id}"]
    processed(first)
    second = a_reply(app)  # a new question arrives before the held row looks again
    due_now("remind_signing")
    due_now("remind_signing")
    assert [e.data["cause"] for e in held_events(app)] == [
        f"inbound:{first.public_id}",
        f"inbound:{second.public_id}",
    ]
    assert reminders_for(instance)[0].status == "queued"


def test_bbl18_5_an_unprocessed_trusted_withdrawal_holds_reminder_and_lapse_on_an_open_case(
    service, monkeypatch
):
    """The incident path: the applicant's withdrawal sits as an unprocessed trusted message and the case is not closed."""
    from correspondence.models import InboundMessage

    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    withdrawal = a_reply(app)
    InboundMessage.objects.filter(pk=withdrawal.pk).update(
        derived_text="I would like to withdraw my application."
    )
    signing_reminder.schedule_lapse(instance)
    approve_lapse_wording(service)
    collection_complete()
    due_now("remind_signing")
    due_now("lapse")
    assert (
        Application.objects.get(pk=app.pk).stage == "agreements"
    )  # not closed, not withdrawn
    [reminder] = reminders_for(instance)
    [lapse] = lapses()
    assert [(x.status, x.last_error) for x in (reminder, lapse)] == [
        ("queued", "human_reply_pending")
    ] * 2
    assert (
        len(link_mails()) == sent_before
        and not ApprovedMessage.objects.filter(
            application=app, kind="lapse_note"
        ).exists()
    )


def test_bbl18_5_an_untrusted_sender_is_held_through_its_review_item_not_the_message(
    service, monkeypatch
):
    from correspondence.staff_items import RESERVED_REASONS

    assert {
        "reply_unverified",
        "reply_auth_failed",
        "sender_mismatch",
    } <= RESERVED_REASONS
    app = issued(service, monkeypatch)
    instance = nda(app)
    a_reply(
        app, trust="unverified"
    )  # a message alone, from a sender the case does not trust, holds nothing
    due_now("remind_signing")
    assert reminders_for(instance)[0].status == "done"


def test_bbl18_5_lapse_holds_for_open_reserved_item(s, monkeypatch):
    from correspondence.staff_items import open_item, resolve_item

    app = issued(s, monkeypatch)
    instance = nda(app)
    item = open_item(
        "reply_needs_review",
        "inbound:00000000-0000-0000-0000-00000000bb19",
        application=app,
    )
    signing_reminder.schedule_lapse(instance)
    approve_lapse_wording(s)
    collection_complete()
    due_now("lapse")
    [lapse] = lapses()
    assert (lapse.status, lapse.last_error, lapse.attempts) == (
        "queued",
        "reserved_item_open",
        0,
    )
    assert (
        Application.objects.get(pk=app.pk).stage == "agreements"
        and len(held_events(app)) == 1
    )
    resolve_item(item, code="answered", actor_ref="synthetic-staff")
    due_now("lapse")
    item.refresh_from_db()
    waits_ten_quiet_days_from(item.resolution.resolved_at)
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    after_ten_quiet_days(monkeypatch)
    due_now("lapse")
    assert Application.objects.get(pk=app.pk).stage == "lapsed"


def test_bbl18_5_send_signing_link_series1_defers_for_open_reserved_item(
    service, monkeypatch
):
    from correspondence.staff_items import open_item, resolve_item

    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    item = open_item("identity_conflict", "synthetic-bbl18-5-link", application=app)
    signing_mail.enqueue_signing_link(instance, series=1)
    run_worker()
    link = PendingAction.objects.get(
        idempotency_key=signing_mail.action_key(instance, 1)
    )
    assert (link.status, link.last_error, link.attempts) == (
        "queued",
        "reserved_item_open",
        0,
    )
    assert len(link_mails()) == sent_before
    assert [e.data["cause"] for e in held_events(app)] == [f"item:{item.public_id}"]
    resolve_item(item, code="reviewed", actor_ref="synthetic-staff")
    PendingAction.objects.filter(pk=link.pk).update(due_at=Now())
    run_worker()
    assert (
        PendingAction.objects.get(pk=link.pk).status == "done"
        and len(link_mails()) == sent_before + 1
    )


def test_bbl18_5_the_hold_events_mark_where_an_unbroken_hold_began(
    service, monkeypatch
):
    """A cause that changes inside one hold is `began` false; a hold after a look that was not a hold is `began` true, even
    for a cause seen before. The health age reads the latest `began` event."""
    from correspondence.staff_items import open_item

    app = issued(service, monkeypatch)
    instance = nda(app)
    first = a_reply(app)
    due_now("remind_signing")
    due_now("remind_signing")
    processed(first)
    item = open_item(
        "reply_needs_review",
        "inbound:00000000-0000-0000-0000-00000000bb23",
        application=app,
    )
    due_now(
        "remind_signing"
    )  # the cause changed from a reply to an item: the same wait
    PendingAction.objects.filter(pk=reminders_for(instance)[0].pk).update(
        last_error="quiet_hours"
    )  # a look that was not a hold in between
    due_now("remind_signing")
    assert [(e.data["cause"], e.data["began"]) for e in held_events(app)] == [
        (f"inbound:{first.public_id}", True),
        (f"item:{item.public_id}", False),
        (f"item:{item.public_id}", True),
    ]


def test_bbl18_5_an_open_reply_unverified_item_holds_the_reminder(service, monkeypatch):
    from correspondence.staff_items import open_item

    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    a_reply(
        app, trust="unverified"
    )  # the message alone holds nothing; its review item does
    open_item(
        "reply_unverified",
        "inbound:00000000-0000-0000-0000-00000000bb24",
        application=app,
    )
    due_now("remind_signing")
    [reminder] = reminders_for(instance)
    assert (reminder.status, reminder.last_error, reminder.attempts) == (
        "queued",
        "reserved_item_open",
        0,
    )
    assert len(link_mails()) == sent_before


def test_bbl18_5_a_trusted_message_still_received_holds_the_reminder(
    service, monkeypatch
):
    app = issued(service, monkeypatch)
    instance = nda(app)
    sent_before = len(link_mails())
    a_reply(app, status="received")
    due_now("remind_signing")
    [reminder] = reminders_for(instance)
    assert (reminder.status, reminder.last_error, reminder.attempts) == (
        "queued",
        "human_reply_pending",
        0,
    )
    assert len(link_mails()) == sent_before


@pytest.mark.parametrize("asked", ["before the switch", "after the switch"])
def test_bbl25_10_an_agreement_keeps_the_times_it_was_sent_with(
    s, settings, monkeypatch, asked
):
    """The owner's decision of December 21, 2026: three and five business days, only for agreements created after the
    switch. One created before it keeps five and ten, also for what is scheduled after the switch."""
    if asked == "after the switch":
        settings.CATALYST_SHORTER_TIMES_FROM = (
            timezone.now() - timedelta(minutes=5)
        ).isoformat()
    remind, close = (3, 5) if asked == "after the switch" else (5, 10)
    app = issued(s, monkeypatch)
    instance = nda(app)
    [reminder] = reminders_for(instance)
    assert reminder.due_at == business_days.after(reminder.created_at, remind)
    if asked == "before the switch":
        settings.CATALYST_SHORTER_TIMES_FROM = reminders.db_now().isoformat()
    waits = []

    def link_wait(claim, instance_ref, days, before=None):
        waits.append((claim.kind, days))

    monkeypatch.setattr(signing_reminder.signing_mail, "link_wait", link_wait)
    monkeypatch.setattr(
        signing_reminder.signing_mail,
        "resend_link",
        lambda instance, *, actor_ref, series: "synthetic-send-ref",
    )
    due_now("remind_signing")
    [lapse] = lapses()
    assert lapse.due_at == business_days.after(lapse.created_at, close)
    approve_lapse_wording(s)
    collection_complete()
    due_now("lapse")
    assert waits == [("remind_signing", remind), ("lapse", close)]
    assert Application.objects.get(pk=app.pk).stage == "lapsed"


@pytest.mark.parametrize(("minutes", "expected"), [(-5, 3), (5, 5)])
def test_bbl25_10_a_repeated_link_waits_the_days_its_agreement_was_sent_with(
    service, settings, monkeypatch, minutes, expected
):
    settings.CATALYST_SHORTER_TIMES_FROM = (
        timezone.now() + timedelta(minutes=minutes)
    ).isoformat()
    instance = nda(issued(service, monkeypatch))
    waits = []

    def link_wait(claim, instance_ref, days, before=None):
        waits.append((claim.kind, days, before))

    monkeypatch.setattr(signing_mail, "link_wait", link_wait)
    signing_mail.enqueue_signing_link(instance, series=1)
    run_worker()
    # Looked at when the step starts and once more right before the mail goes out.
    assert set(waits) == {(signing_mail.KIND, expected, 1)}


# --- bbl.25.13: the link once more after a return ---------------------------------------------------------------------
#
# The closing note promises that a reply is enough to carry on. The case opened again by itself, but the signing link was
# not sent again, and no reminder and no closing followed.


def thirty_days_pass(env, app):
    """Synthetic setup: our mails and the answers that a person entered on this case are thirty days older."""
    app.outbound_messages.update(sent_at=Now() - timedelta(days=30))
    owner = env.committed.connect("owner", autocommit=True)
    table = "correspondence_staffitemresolution"
    owner.execute(f"ALTER TABLE {table} DISABLE TRIGGER catalyst_append_only")
    try:
        owner.execute(
            f"UPDATE {table} r SET resolved_at = r.resolved_at - interval '30 days' FROM correspondence_staffitem i"
            " WHERE r.item_id = i.id AND i.application_id = %s",
            [app.pk],
        )
    finally:
        owner.execute(f"ALTER TABLE {table} ENABLE TRIGGER catalyst_append_only")


def quiet_until_closed(env, app, instance):
    """The reminder's copy went out, the quiet days passed and the case closed with one more note."""
    notes = ApprovedMessage.objects.filter(application=app, kind="lapse_note").count()
    due_now("remind_signing")
    run_worker()
    thirty_days_pass(env, app)
    due_now("lapse")
    app = Application.objects.get(pk=app.pk)
    assert app.stage == "lapsed", [
        (r.idempotency_key, r.status, r.last_error) for r in lapses()
    ]
    assert (
        ApprovedMessage.objects.filter(application=app, kind="lapse_note").count()
        == notes + 1
    )
    return app


def closed_for_silence(env, monkeypatch):
    app = issued(env, monkeypatch)
    approve_lapse_wording(env)
    collection_complete()
    app = quiet_until_closed(env, app, nda(app))
    assert len(link_mails()) == 2 and returned(app) == []
    return app, nda(app)


def returned(app):
    return [row.data["n"] for row in events(app, signing_reminder.RETURNED)]


def writes_back(app, text="I am still interested. What do you need from me?"):
    """What the collector does with a trusted reply (correspondence.inbound), for a message nothing processed yet."""
    from django.db import transaction

    from correspondence import inbound

    message = a_reply(app)
    message.derived_text = text
    message.save(update_fields=["derived_text"])
    with transaction.atomic():
        locked = Application.objects.select_for_update().get(pk=app.pk)
        inbound.admit_trusted_reply(message, locked, [])
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    return message


def dealt_with(app, message):
    """A person answered the reply and nothing about it is open any more."""
    PendingAction.objects.filter(kind="process_reply", status="queued").update(
        status="cancelled"
    )
    for item in StaffItem.objects.filter(application=app, status="open"):
        assert resolve_item(item, code="reviewed", actor_ref="synthetic-staff")
    processed(message)


def reminder(instance, n):
    return PendingAction.objects.filter(
        idempotency_key=signing_reminder.remind_key(instance, n)
    ).first()


def link(instance, series):
    return PendingAction.objects.filter(
        idempotency_key=signing_mail.action_key(instance, series)
    ).first()


def test_bbl25_13_a_return_brings_the_link_once_and_starts_the_times_again(
    service, monkeypatch
):
    app, instance = closed_for_silence(service, monkeypatch)
    message = writes_back(app)
    assert returned(app) == [2]
    # The reply waits for a person, so the link does too.
    due_now("remind_signing")
    waits = reminder(instance, 2)
    assert (waits.status, waits.last_error, waits.attempts) == (
        "queued",
        "human_reply_pending",
        0,
    )
    assert link(instance, 2) is None and len(link_mails()) == 2
    dealt_with(app, message)
    due_now("remind_signing")
    due_now("send_signing_link")
    assert link(instance, 2).status == "done" and len(link_mails()) == 3
    run_worker()
    assert len(link_mails()) == 3
    # One more reminder, counted from the day this link left, and then one more closing.
    last = reminder(instance, 3)
    assert last.status == "queued"
    assert last.due_at == business_days.after(last.created_at, 5)
    app = quiet_until_closed(service, app, instance)
    assert len(link_mails()) == 4 and reminder(instance, 4) is None
    assert [row.idempotency_key for row in lapses()] == [
        f"lapse:agreement:{instance.public_id}",
        f"lapse:agreement:{instance.public_id}:2",
    ]
    assert len(service.fake.calls("POST", "/envelope/use")) == 1


def test_bbl25_13_a_second_reply_is_no_second_return(service, monkeypatch):
    app, instance = closed_for_silence(service, monkeypatch)
    dealt_with(app, writes_back(app))
    for kind in ("remind_signing", "send_signing_link", "remind_signing"):
        due_now(kind)
    assert reminder(instance, 3).status == "done"
    writes_back(app)
    assert returned(app) == [2] and reminder(instance, 4) is None


def test_bbl25_13_the_link_after_a_return_waits_for_the_morning(
    service, monkeypatch, settings
):
    app, instance = closed_for_silence(service, monkeypatch)
    dealt_with(app, writes_back(app))
    night = reminders.db_now()
    settings.CATALYST_REMINDER_QUIET_START_HOUR = night.hour
    settings.CATALYST_REMINDER_QUIET_END_HOUR = (night.hour + 1) % 24
    monkeypatch.setattr(reminders, "db_now", lambda: night)
    due_now("remind_signing")
    waits = reminder(instance, 2)
    assert (waits.status, waits.last_error) == ("queued", "quiet_hours")
    assert link(instance, 2) is None and len(link_mails()) == 2


def test_bbl25_13_a_signature_after_the_repeated_link_completes_the_agreement(
    service, monkeypatch
):
    app, instance = closed_for_silence(service, monkeypatch)
    dealt_with(app, writes_back(app))
    due_now("remind_signing")
    due_now("send_signing_link")
    assert link(instance, 2).status == "done" and len(link_mails()) == 3
    service.fake.sign(instance.envelope_id)
    reads_now()
    assert nda(app).signing_status == "signing_complete_verified"
    due_now("remind_signing")
    assert reminder(instance, 3).status == "cancelled" and len(link_mails()) == 3


def test_bbl25_13_a_second_return_gets_one_more_link_and_a_third_a_person(
    service, monkeypatch
):
    app, instance = closed_for_silence(service, monkeypatch)
    for number in (2, 4):
        dealt_with(app, writes_back(app))
        due_now("remind_signing")
        due_now("send_signing_link")
        assert link(instance, number).status == "done"
        app = quiet_until_closed(service, app, instance)
    sent = len(link_mails())
    writes_back(app)
    assert returned(app) == [2, 4] and reminder(instance, 6) is None
    [item] = StaffItem.objects.filter(
        application=app, reason_code="signing_reminder_unavailable", status="open"
    )
    assert item.dedupe_key == f"{instance.public_id}:6"
    assert len(link_mails()) == sent == 6


@pytest.mark.parametrize(
    "change",
    [
        {"signing_status": "partially_signed"},
        {"cancel_requested_at": Now()},
        {"replaced_at": Now(), "replacement_reason": "integrity_replaced"},
    ],
    ids=["signed in part", "cancelled", "replaced"],
)
def test_bbl25_13_an_agreement_that_moved_on_gets_no_repeated_link(
    service, monkeypatch, change
):
    app, instance = closed_for_silence(service, monkeypatch)
    type(instance).objects.filter(pk=instance.pk).update(**change)
    writes_back(app)
    assert returned(app) == [] and reminder(instance, 2) is None


def test_bbl25_13_somebody_who_signs_first_gets_no_link(service, monkeypatch):
    """The old link still works. Whoever uses it while the reply waits for its answer needs no new one."""
    app, instance = closed_for_silence(service, monkeypatch)
    message = writes_back(app)
    service.fake.sign(instance.envelope_id)
    reads_now()
    dealt_with(app, message)
    due_now("remind_signing")
    assert (reminder(instance, 2).status, link(instance, 2)) == ("cancelled", None)
    assert nda(app).signing_status == "signing_complete_verified"


@pytest.mark.parametrize("how", ["in the reply", "by a confirmation"])
def test_bbl25_13_somebody_who_came_back_to_withdraw_gets_no_link(
    service, monkeypatch, how
):
    from provisioning.models import WithdrawalConfirmation

    app, instance = closed_for_silence(service, monkeypatch)
    if how == "in the reply":
        message = writes_back(app, "Hello,\n\nI want to withdraw my application.\n")
    else:
        message = writes_back(app)
        WithdrawalConfirmation.objects.create(
            application=app,
            recipient=app.email_key,
            state="expired",
            requested_by="staff:synthetic",
        )
    dealt_with(app, message)
    due_now("remind_signing")
    assert (reminder(instance, 2).status, reminder(instance, 2).last_error) == (
        "cancelled",
        "withdrawal_stated",
    )
    assert link(instance, 2) is None and len(link_mails()) == 2
    # Whoever never confirms the withdrawal is closed after the usual quiet days, not left open without end.
    closing = lapses()[-1]
    assert closing.idempotency_key == f"lapse:agreement:{instance.public_id}:2"
    assert closing.due_at == business_days.after(closing.created_at, 10)


def test_bbl25_13_a_case_from_the_first_generation_goes_to_a_person(
    service, monkeypatch
):
    from workflow import onboarding_guard

    app, instance = closed_for_silence(service, monkeypatch)
    monkeypatch.setattr(onboarding_guard, "v2_native", lambda application: False)
    writes_back(app)
    assert returned(app) == [] and reminder(instance, 2) is None
    assert StaffItem.objects.filter(
        application=app,
        reason_code="signing_reminder_unavailable",
        dedupe_key=f"{instance.public_id}:2",
        status="open",
    ).exists()


def test_bbl25_13_a_reminder_that_still_has_to_run_is_not_doubled(service, monkeypatch):
    """A safeguard: if a reminder still has to run when the case opens again, its times go on."""
    from django.db import transaction

    from applications.stages import transition
    from correspondence import lapse

    app = issued(service, monkeypatch)
    instance = nda(app)
    with transaction.atomic():
        transition(
            app.pk,
            ("agreements",),
            "lapsed",
            event_kind=lapse.LAPSED_EVENT,
            data={"from": "agreements"},
            actor_type="system",
            actor_ref="synthetic",
        )
    writes_back(app)
    assert returned(app) == [] and [r.input_ref for r in reminders_for(instance)] == [
        f"{instance.public_id}:1"
    ]


def test_bbl25_13_the_reply_page_says_that_the_link_waits_for_the_answer(
    service, monkeypatch
):
    from tests.test_staff_screens import client, url

    app, instance = closed_for_silence(service, monkeypatch)
    message = writes_back(app)
    page = url("reply", message.public_id)
    viewer = client(staff(service, "reply-reader", OPERATOR))
    note = "A mail with the signing link waits for this reply"
    assert note in viewer.get(page).content.decode()
    dealt_with(app, message)
    assert note not in viewer.get(page).content.decode()
