"""bbl.24.2: an applicant keeps the verified address and both mailboxes prove a reply sent from another one.

Synthetic only: the scripted IMAP and SMTP servers of tests/test_inbound.py, `example.test` addresses.
"""

import hashlib
import json
import threading
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import CommandError, call_command
from django.db import connections, transaction
from django.test import Client
from django.utils import timezone

from agreements import services as agreement_services
from agreements.models import (
    AgreementRecipient,
    AgreementTemplateVersion,
    AgreementType,
)
from applications.identity import email_key
from applications.models import Application
from correspondence import (
    address_change,
    address_retention,
    association,
    lapse,
    processing,
    proofs,
    staff_actions,
)
from correspondence.messages import verified_address
from correspondence.models import (
    AddressChange,
    AddressRetention,
    InboundMessage,
    Question,
    StaffItem,
)
from correspondence.staff_items import event, identity_held
from provisioning.models import WithdrawalConfirmation
from tests.documenso_fake import FakeDocumenso
from tests.mail_proof_helpers import confirm_delivered, delivered_path
from tests.test_address_change import NEW, answer, held_change, set_column
from tests.test_agreements import PDF, activate, configure, grant
from tests.test_decision import decide
from tests.test_inbound import (  # noqa: F401  (fixtures and helpers)
    collect,
    mailbox,
    p2,
    ready,
    reply,
    sent_question,
    tls,
)
from tests.test_outbound import run_worker, staff
from workflow import onboarding_guard, onboarding_nda
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_continuation import _held as continuation_held

OLD = "ada@example.test"
THIRD = "ada.third@example.test"


def retain(env, *args):
    out = StringIO()
    call_command(
        "correspondence_retain_address",
        "--application",
        str(env.app.public_ref),
        *args,
        stdout=out,
    )
    assert "@" not in out.getvalue()
    return json.loads(out.getvalue())


def apply(env, ref="owner-go-synthetic"):
    return retain(env, "--apply", "--approval-ref", ref)


def both(env, retention):
    confirm_delivered(env, retention.verified_request)
    confirm_delivered(env, retention.other_challenge)
    retention.refresh_from_db()


def expire(env, retention):
    owner_sql(
        env,
        "UPDATE correspondence_addressretention SET expires_at = %s WHERE id = %s",
        [timezone.now() - timedelta(minutes=1), retention.pk],
    )
    assert address_retention.expire_due() == 1
    retention.refresh_from_db()


def expiry_item(retention):
    return StaffItem.objects.get(
        reason_code="identity_conflict",
        dedupe_key=f"address_retention:{retention.public_id}",
    )


def lapsed_with_expired_change(env):
    _, held, change = held_change(env)
    set_column(env, "stage", "lapsed")
    event(env.app, "application_lapsed", {"from": "awaiting_answers"})
    past = timezone.now() - timedelta(minutes=1)
    owner_sql(
        env,
        "UPDATE correspondence_addresschange SET expires_at = %s WHERE id = %s",
        [past, change.pk],
    )
    assert address_change.expire_due() == 1
    assert identity_held(env.app)
    return held, change, past


def admit_and_issue_nda(env, held, settings, monkeypatch, tls, others=()):
    """A person confirms the outcome and admits; the guard clears the NDA and it goes to the original address."""
    settings.CATALYST_ASSESSMENT_ROUNDS = 0  # no further round: a person decides next
    for message in others:  # a proved reply that answers no question
        processing.close_reply_without_outcome(
            message.pk, env.operator, "no_question_outcome"
        )
    link = held.question_links.get(state="pending")
    processing.confirm_question_outcome(
        held.pk,
        {link.question_id: "satisfied"},
        env.operator,
        legacy_staff_form=True,
    )
    app = Application.objects.get(pk=env.app.pk)
    assert not onboarding_nda.protected(app)
    assert not continuation_held(app)
    assert onboarding_guard.owned_conditions(app) == []

    settings.CATALYST_QUALIFICATION_AUTHORITY = "explicit_permission"
    grant(env, env.decider, "record_qualification_decision")
    decision = decide(
        env,
        app,
        "admit",
        user=env.decider,
        human_only_reason="Synthetic review by a person.",
    )
    app.refresh_from_db()
    assert app.stage == "admitted"

    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2027-01-15"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = "owner-go-synthetic"
    with monkeypatch.context() as patched:
        patched.setattr(onboarding_guard, "_isolated_recipient", lambda aliases: False)
        assert (
            onboarding_guard.problem(
                app, "issue_nda", input_ref=str(decision.public_id)
            )
            == ""
        )

    fake = FakeDocumenso(tls.documenso).start()
    try:
        configure(settings, fake, tls)
        ref, number, slots = fake.template()
        template = AgreementTemplateVersion.objects.create(
            agreement_type=AgreementType.objects.get(key="nda"),
            version=1,
            provider_template_ref=ref,
            provider_template_number=number,
            recipient_slots=slots,
            pdf_sha256=hashlib.sha256(PDF).hexdigest(),
        )
        owner = grant(env, staff(env, "agreement-owner"), "approve_agreement_template")
        agreement_services.approve_template_version(
            template.pk, owner, agreement_services.template_digest(template)
        )
        activate()
        run_worker()
        assert [
            r.email
            for r in AgreementRecipient.objects.filter(
                instance__application=app, who="applicant"
            )
        ] == [OLD]
    finally:
        fake.stop()


def started(env):
    """A held change, then a retention with both of its messages delivered."""
    _, held, change = held_change(env)
    assert apply(env)["outcome"] == "started"
    run_worker()
    retention = AddressRetention.objects.get()
    return held, change, retention


def post(path):
    client = Client(enforce_csrf_checks=True)
    page = client.get(path)
    if page.status_code != 200:
        return page.status_code
    return client.post(
        path, {"csrfmiddlewaretoken": client.cookies["csrftoken"].value}
    ).status_code


def owner_sql(env, statement, params):
    env.committed.connect("owner", autocommit=True).execute(statement, params)


def unchanged(env, held):
    held.refresh_from_db()
    assert (held.status, held.exception_reason, held.trust_decision) == (
        "exception",
        "sender_mismatch",
        "sender_mismatch",
    )
    assert not held.question_links.exists()
    assert not env.app.events.filter(kind="address_retention_confirmed").exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_dry_run_writes_nothing_and_a_second_start_is_refused(mailbox):
    _, held, change = held_change(mailbox)
    before = (
        AddressRetention.objects.count(),
        mailbox.app.events.count(),
        StaffItem.objects.count(),
        PendingAction.objects.count(),
    )
    assert retain(mailbox) == {
        "applied": False,
        "held_replies": 1,
        "outcome": "would_start",
    }
    with pytest.raises(CommandError):
        retain(mailbox, "--apply")
    change.refresh_from_db()
    assert change.state == "pending"
    assert before == (
        AddressRetention.objects.count(),
        mailbox.app.events.count(),
        StaffItem.objects.count(),
        PendingAction.objects.count(),
    )
    assert apply(mailbox)["outcome"] == "started"
    sends = PendingAction.objects.count()
    assert apply(mailbox) == {
        "applied": False,
        "held_replies": 0,
        "outcome": "already_started",
    }
    assert (AddressRetention.objects.count(), PendingAction.objects.count()) == (
        1,
        sends,
    )


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_both_confirm_the_address_stays_and_a_person_continues_to_the_nda(
    mailbox, settings, monkeypatch
):
    held, change, retention = started(mailbox)
    change.refresh_from_db()
    assert change.state == "superseded"
    assert onboarding_nda.protected(mailbox.app)
    assert continuation_held(mailbox.app)
    assert "pending_address_change" in onboarding_guard.owned_conditions(mailbox.app)
    # The superseded change's delivered links can no longer act.
    for sent in (change.verified_request, change.new_address_challenge):
        assert Client().get(delivered_path(mailbox, sent)).status_code == 410
    original = Client().get(delivered_path(mailbox, retention.verified_request))
    other = Client().get(delivered_path(mailbox, retention.other_challenge))
    assert NEW in original.content.decode() and OLD in original.content.decode()
    assert OLD not in other.content.decode()
    for page in (original, other):
        assert "My answer" not in page.content.decode()
    assert "My answer" not in retention.other_challenge.frozen_body
    assert "My answer" not in retention.verified_request.frozen_body

    confirm_delivered(mailbox, retention.verified_request)
    unchanged(mailbox, held)
    confirm_delivered(mailbox, retention.other_challenge)  # the replay is a 410
    retention.refresh_from_db()
    held.refresh_from_db()
    assert retention.state == "confirmed"
    app = Application.objects.get(pk=mailbox.app.pk)
    assert verified_address(app) == OLD and app.email_key == email_key(OLD)
    assert (held.trust_decision, held.from_matches_verified_address) == (
        association.PROVED,
        False,
    )
    assert held.status == "awaiting_processing"
    assert (
        StaffItem.objects.get(
            reason_code="sender_mismatch", dedupe_key=f"inbound:{held.public_id}"
        ).status
        == "resolved"
    )
    run_worker()
    held.refresh_from_db()
    assert processing.eligible(held) and not processing.interpretable(held)
    assert (
        processing.reply_policy_refusal(app, held, [], [], []) == "not_trusted_by_rule"
    )
    assert not PendingAction.objects.filter(
        kind="interpret_message", input_ref__startswith=str(held.public_id)
    ).exists()
    assert not held.agent_replies.exists()
    link = held.question_links.get(state="pending")
    processing.confirm_question_outcome(
        held.pk,
        {link.question_id: "satisfied"},
        mailbox.operator,
        legacy_staff_form=True,
    )
    held.refresh_from_db()
    assert held.status == "processed"

    app = Application.objects.get(pk=app.pk)
    assert not onboarding_nda.protected(app)
    assert not continuation_held(app)
    assert onboarding_guard.owned_conditions(app) == []
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2027-01-15"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = "owner-go-synthetic"
    monkeypatch.setattr(onboarding_guard, "_isolated_recipient", lambda aliases: False)
    assert onboarding_guard.problem(app, "issue_nda", input_ref="synthetic") == ""


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_lapsed_case_with_its_expired_change_reaches_the_nda(
    mailbox, settings, monkeypatch, tls
):
    held, change, past = lapsed_with_expired_change(mailbox)
    assert apply(mailbox)["outcome"] == "started"
    run_worker()
    retention = AddressRetention.objects.get()
    both(mailbox, retention)
    change.refresh_from_db()
    assert retention.state == "confirmed" and change.state == "superseded"
    assert change.expires_at == past  # never extended or reset
    assert not identity_held(mailbox.app)
    app = Application.objects.get(pk=mailbox.app.pk)
    assert app.stage == "awaiting_answers"
    assert verified_address(app) == OLD
    run_worker()
    held.refresh_from_db()
    admit_and_issue_nda(mailbox, held, settings, monkeypatch, tls)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_two_held_replies_one_to_a_staff_message_reach_the_nda(
    mailbox, settings, monkeypatch, tls
):
    set_column(mailbox, "stage", "awaiting_answers")
    draft = staff_actions.preview_staff_message(
        mailbox.app.pk,
        mailbox.operator,
        "Synthetic follow-up",
        "A synthetic note from the team.",
    )
    note = staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, mailbox.operator
    )
    run_worker()
    note.refresh_from_db()
    _, held, change = held_change(mailbox)
    answer(mailbox, note, NEW, "Thank you for the note.")
    second = (
        InboundMessage.objects.filter(from_normalized=NEW).exclude(pk=held.pk).get()
    )
    assert change.state == "pending" and change.expires_at > timezone.now()
    assert second.approved_message_id == note.pk

    assert apply(mailbox)["held_replies"] == 2
    run_worker()
    retention = AddressRetention.objects.get()
    for sent in (retention.verified_request, retention.other_challenge):
        assert "2 replies from that address, received on" in sent.frozen_body
        page = Client().get(delivered_path(mailbox, sent)).content.decode()
        assert "2 replies from that address, received on" in page
        assert "Thank you for the note" not in page + sent.frozen_body
    since = timezone.now()
    assert not lapse.heard_from_since(mailbox.app, since)
    both(mailbox, retention)
    assert retention.state == "confirmed"
    assert lapse.heard_from_since(mailbox.app, since)
    run_worker()
    for message in (held, second):
        message.refresh_from_db()
        assert message.trust_decision == association.PROVED
    admit_and_issue_nda(mailbox, held, settings, monkeypatch, tls, others=[second])


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_reply_after_a_confirmed_proof_needs_a_fresh_one(mailbox):
    held, _, retention = started(mailbox)
    both(mailbox, retention)
    question = Question.objects.filter(application=mailbox.app).get()
    approved = question.message_links.get(purpose="initial").approved_message
    answer(mailbox, approved, NEW, "One more note.")
    later = InboundMessage.objects.filter(from_normalized=NEW).exclude(pk=held.pk).get()
    assert (later.status, later.trust_decision) == ("exception", "sender_mismatch")
    assert AddressChange.objects.count() == 1  # no move is offered
    assert apply(mailbox, "owner-go-again") == {
        "applied": True,
        "held_replies": 1,
        "outcome": "started",
    }
    run_worker()
    again = AddressRetention.objects.get(state="pending")
    later.refresh_from_db()
    assert later.trust_decision == "sender_mismatch"
    both(mailbox, again)
    later.refresh_from_db()
    assert later.trust_decision == association.PROVED


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_fully_proved_but_held_ends_in_an_item_that_says_so(mailbox):
    held, _, retention = started(mailbox)
    final = address_retention.complete_if_ready
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(address_retention, "complete_if_ready", lambda app: None)
        confirm_delivered(mailbox, retention.verified_request)
        confirm_delivered(mailbox, retention.other_challenge)
    assert address_retention.complete_if_ready is final
    _pause(mailbox)
    expire(mailbox, retention)
    assert (retention.state, retention.conflict_reason) == (
        "expired",
        "confirmed_but_held",
    )
    assert expiry_item(retention).status == "open"
    unchanged(mailbox, held)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_links_voided_by_a_restore_end_in_an_item_and_restart(mailbox):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    with transaction.atomic():
        proofs.invalidate_outstanding("restore")
    retention.refresh_from_db()
    assert (retention.state, retention.conflict_reason) == ("expired", "links_voided")
    assert expiry_item(retention).status == "open"
    unchanged(mailbox, held)
    assert apply(mailbox, "owner-go-again")["outcome"] == "started"
    assert expiry_item(retention).status == "resolved"


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("expired", [False, True])
def test_bbl242_a_denial_is_final_and_honoured_on_a_new_reply(mailbox, expired):
    held, _, retention = started(mailbox)
    if expired:
        expire(mailbox, retention)
    answer(mailbox, retention.verified_request, OLD, "I never sent that. Not me.")
    retention.refresh_from_db()
    assert (retention.state, retention.conflict_reason) == (
        "conflict",
        "denied_by_verified_address",
    )
    assert expiry_item(retention).status == "open"
    # A person closes the item; a new reply from the denied address is still not offered anything.
    owner_sql(
        mailbox,
        "UPDATE correspondence_staffitem SET status = 'resolved' WHERE id = %s",
        [expiry_item(retention).pk],
    )
    question = Question.objects.filter(application=mailbox.app).get()
    approved = question.message_links.get(purpose="initial").approved_message
    changes = AddressChange.objects.count()
    answer(mailbox, approved, NEW, "Another note.")
    assert AddressChange.objects.count() == changes
    assert apply(mailbox, "owner-go-again")["outcome"] == "retention_refused"
    unchanged(mailbox, held)


def _other_case(env, settings):
    Application.objects.create(
        email=NEW,
        email_key=email_key(NEW),
        display_name="Synthetic Other",
        stage="closed",
    )


def _member(env, settings):
    owner_sql(
        env,
        "INSERT INTO applications_memberagreementonfile (public_id, email_key, covers, completion_verified,"
        " recorded_by) VALUES (gen_random_uuid(), %s, %s, true, 'synthetic')",
        [email_key(NEW), json.dumps({"nda": "synthetic"})],
    )


def _staff_address(env, settings):
    owner_sql(
        env,
        "UPDATE accounts_user SET email = %s WHERE id = %s",
        [NEW, env.operator.pk],
    )


def _company_mailbox(env, settings):
    settings.CATALYST_PROVISIONING_DOMAIN = NEW.rpartition("@")[2]


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize(
    "claim,outcome,reason",
    [
        (_other_case, "address_taken", "address_in_use"),
        (_member, "existing_member", "address_is_member"),
        (_staff_address, "existing_member", "address_is_member"),
        (_company_mailbox, "existing_member", "address_is_member"),
    ],
)
def test_bbl242_a_second_address_that_belongs_elsewhere_is_refused(
    mailbox, settings, claim, outcome, reason
):
    _, held, _ = held_change(mailbox)
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(
            address_retention, "second_address_problem", lambda app, address: ""
        )
        assert retain(mailbox)["outcome"] == "would_start"
    claim(mailbox, settings)
    assert apply(mailbox) == {
        "applied": False,
        "held_replies": 0,
        "outcome": outcome,
    }
    assert not AddressRetention.objects.exists()


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize(
    "claim,reason",
    [
        (_other_case, "address_in_use"),
        (_member, "address_is_member"),
        (_staff_address, "address_is_member"),
    ],
)
def test_bbl242_the_final_step_refuses_an_address_that_now_belongs_elsewhere(
    mailbox, settings, claim, reason
):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    claim(mailbox, settings)
    confirm_delivered(mailbox, retention.other_challenge)
    retention.refresh_from_db()
    assert (retention.state, retention.conflict_reason) == ("conflict", reason)
    unchanged(mailbox, held)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_duplicate_prevention_sees_the_proved_second_address(mailbox):
    _, _, retention = started(mailbox)
    both(mailbox, retention)
    app = Application.objects.get(pk=mailbox.app.pk)
    # The case does not collide with itself.
    assert onboarding_guard.problem(app, "issue_nda", input_ref="synthetic") == ""
    with transaction.atomic():
        assert (
            onboarding_guard.invitation_problem(email_key(NEW), None)
            == "onboarding_prior_application"
        )
    twin = Application.objects.create(
        email=NEW, email_key=email_key(NEW), display_name="Synthetic Other"
    )
    for case in (app, twin):
        assert (
            onboarding_guard.problem(case, "issue_nda", input_ref="synthetic")
            == onboarding_guard.AMBIGUOUS
        )


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("ending", ["proved", "expired"])
def test_bbl242_no_other_case_is_offered_a_move_to_the_second_address(mailbox, ending):
    _, _, retention = started(mailbox)
    other = Application.objects.create(
        email="someone@example.test",
        email_key="someone@example.test",
        display_name="Synthetic Other",
    )
    assert address_change.address_taken(other, NEW.upper())
    (both if ending == "proved" else expire)(mailbox, retention)
    assert address_change.address_taken(other, NEW) is (ending == "proved")
    assert not address_change.address_taken(mailbox.app, NEW)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_only_the_proved_address_settles_its_change_and_needs_both_acceptances(
    mailbox,
):
    _, change, retention = started(mailbox)
    entry = SimpleNamespace(
        kind="recipient_retention",
        key=f"case:{mailbox.app.public_ref}",
        data={"retention": str(retention.public_id)},
    )
    # A row marked confirmed without both applicant events is not proof.
    owner_sql(
        mailbox,
        "UPDATE correspondence_addressretention SET state = 'confirmed', verified_confirmed_at = now(),"
        " other_confirmed_at = now() WHERE id = %s",
        [retention.pk],
    )
    assert proofs.missing_recipient_proofs([entry])
    assert not AddressChange.unsettled().filter(pk=change.pk).exists()
    owner_sql(
        mailbox,
        "UPDATE correspondence_addresschange SET new_address = %s WHERE id = %s",
        [THIRD, change.pk],
    )
    assert AddressChange.unsettled().filter(pk=change.pk).exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_the_restore_check_accepts_a_proved_retention(mailbox):
    _, _, retention = started(mailbox)
    both(mailbox, retention)
    entry = SimpleNamespace(
        kind="recipient_retention",
        key=f"case:{mailbox.app.public_ref}",
        data={"retention": str(retention.public_id)},
    )
    assert not proofs.missing_recipient_proofs([entry])


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("item", ["agent_identity_conflict", "identity_conflict"])
def test_bbl242_any_other_identity_item_refuses_the_start(mailbox, item):
    from correspondence.staff_items import open_item

    held_change(mailbox)
    open_item(item, "synthetic:other", application=mailbox.app)
    assert apply(mailbox)["outcome"] == "identity_held"
    assert not AddressRetention.objects.exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_denied_change_refuses_the_start(mailbox):
    _, _, change = held_change(mailbox)
    answer(mailbox, change.verified_request, OLD, "That address is not mine.")
    assert apply(mailbox)["outcome"] == "change_refused"
    assert not AddressRetention.objects.exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_one_side_only_expires_without_approving(mailbox):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    assert address_retention.expire_due() == 0
    unchanged(mailbox, held)
    owner_sql(
        mailbox,
        "UPDATE correspondence_addressretention SET expires_at = %s WHERE id = %s",
        [timezone.now() - timedelta(minutes=1), retention.pk],
    )
    path = delivered_path(mailbox, retention.other_challenge)
    assert post(path) == 410
    assert address_retention.expire_due() == 1
    retention.refresh_from_db()
    assert (retention.state, retention.conflict_reason) == (
        "expired",
        "not_confirmed_in_time",
    )
    assert expiry_item(retention).status == "open"
    unchanged(mailbox, held)
    assert onboarding_nda.protected(mailbox.app)

    # No resend on its own, and the same reference restarts nothing.
    sends = PendingAction.objects.count()
    assert address_retention.expire_due() == 0
    assert apply(mailbox)["outcome"] == "approval_ref_used"
    assert (AddressRetention.objects.count(), PendingAction.objects.count()) == (
        1,
        sends,
    )
    assert retain(mailbox)["outcome"] == "would_start"
    assert apply(mailbox, "owner-go-again")["outcome"] == "started"
    assert expiry_item(retention).status == "resolved"
    assert apply(mailbox, "owner-go-third")["outcome"] == "already_started"
    run_worker()
    again = AddressRetention.objects.get(state="pending")
    both(mailbox, again)
    assert again.state == "confirmed"
    held.refresh_from_db()
    assert held.trust_decision == association.PROVED
    assert not identity_held(mailbox.app)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_denial_from_the_original_address_stops_it(mailbox):
    held, _, retention = started(mailbox)
    answer(mailbox, retention.verified_request, OLD, "I never sent that. Not me.")
    retention.refresh_from_db()
    assert (retention.state, retention.conflict_reason) == (
        "conflict",
        "denied_by_verified_address",
    )
    assert StaffItem.objects.filter(
        reason_code="identity_conflict",
        dedupe_key=f"address_retention:{retention.public_id}",
        status="open",
    ).exists()
    assert post(delivered_path(mailbox, retention.other_challenge)) == 410
    unchanged(mailbox, held)


def _pause(env):
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=env.app.public_ref,
        reason="synthetic",
        actor_ref="user:synthetic",
    )


def _withdraw(env):
    WithdrawalConfirmation.objects.create(
        application=env.app, recipient=OLD, requested_by="user:synthetic"
    )


def _bounce(env):
    from correspondence.staff_items import open_item

    open_item("hard_bounce", "synthetic:bounce", application=env.app)


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("hold", [_pause, _withdraw, _bounce])
def test_bbl242_a_hold_between_the_two_confirmations_admits_nothing(
    mailbox, monkeypatch, hold
):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    other = delivered_path(mailbox, retention.other_challenge)
    hold(mailbox)
    assert post(other) == 410
    retention.refresh_from_db()
    assert retention.state == "pending" and retention.other_confirmed_at is None
    unchanged(mailbox, held)


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize("hold", [_pause, _withdraw, _bounce])
def test_bbl242_the_final_step_rechecks_holds_under_the_lock(
    mailbox, monkeypatch, hold
):
    """Both sides recorded, then a hold before the admission: the sweep's recheck refuses."""
    held, _, retention = started(mailbox)
    final = address_retention.complete_if_ready
    monkeypatch.setattr(address_retention, "complete_if_ready", lambda app: None)
    confirm_delivered(mailbox, retention.verified_request)
    confirm_delivered(mailbox, retention.other_challenge)
    monkeypatch.setattr(address_retention, "complete_if_ready", final)
    hold(mailbox)
    address_retention.expire_due()
    retention.refresh_from_db()
    assert retention.state == "pending"
    unchanged(mailbox, held)


@pytest.mark.usefixtures("runtime_agent")
@pytest.mark.parametrize(
    "change,reason",
    [
        ("evidence", "evidence_changed"),
        ("text", "held_reply_changed"),
        ("collision", "address_in_use"),
    ],
)
def test_bbl242_a_changed_fact_between_the_confirmations_is_a_conflict(
    mailbox, change, reason
):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    if change == "evidence":
        owner_sql(
            mailbox,
            "UPDATE correspondence_addressretention SET evidence = %s WHERE id = %s",
            [json.dumps({"version": "synthetic"}), retention.pk],
        )
    elif change == "text":
        owner_sql(
            mailbox,
            "UPDATE correspondence_inboundmessage SET derived_text_sha256 = %s WHERE id = %s",
            ["0" * 64, held.pk],
        )
    else:
        Application.objects.create(
            email=NEW, email_key=email_key(NEW), display_name="Synthetic Other"
        )
    confirm_delivered(mailbox, retention.other_challenge)
    retention.refresh_from_db()
    assert (retention.state, retention.conflict_reason) == ("conflict", reason)
    unchanged(mailbox, held)


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_collision_refuses_the_start(mailbox):
    held_change(mailbox)
    Application.objects.create(
        email=NEW, email_key=email_key(NEW), display_name="Synthetic Other"
    )
    assert apply(mailbox)["outcome"] == "address_taken"
    assert not AddressRetention.objects.exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_the_same_sender_is_covered_and_a_third_address_is_untouched(mailbox):
    original, held, _ = held_change(mailbox)
    answer(mailbox, original, NEW, "A second note from my other address.")
    answer(mailbox, original, THIRD, "A note from somewhere else.")
    second = (
        InboundMessage.objects.filter(from_normalized=NEW).exclude(pk=held.pk).get()
    )
    third = InboundMessage.objects.get(from_normalized=THIRD)
    assert apply(mailbox) == {
        "applied": True,
        "held_replies": 2,
        "outcome": "started",
    }
    run_worker()
    retention = AddressRetention.objects.get()
    assert set(retention.held_messages) == {str(held.public_id), str(second.public_id)}
    confirm_delivered(mailbox, retention.verified_request)
    confirm_delivered(mailbox, retention.other_challenge)
    for message in (held, second):
        message.refresh_from_db()
        assert message.trust_decision == association.PROVED
        assert not StaffItem.objects.filter(
            reason_code="sender_mismatch",
            dedupe_key=f"inbound:{message.public_id}",
            status="open",
        ).exists()
    third.refresh_from_db()
    assert (third.status, third.trust_decision) == ("exception", "sender_mismatch")
    assert StaffItem.objects.filter(
        dedupe_key=f"inbound:{third.public_id}", status="open"
    ).exists()


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_two_unproposed_senders_are_ambiguous(mailbox, monkeypatch):
    from config import authority

    monkeypatch.setattr(authority, "LIVE", frozenset({"A"}))
    original, message = sent_question(mailbox)
    for sender in (NEW, THIRD):
        answer(mailbox, message, sender, "My answer.")
    monkeypatch.setattr(authority, "LIVE", frozenset({"A", "G"}))
    assert not AddressChange.objects.exists()
    assert apply(mailbox)["outcome"] == "ambiguous_sender"


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_later_reply_from_the_retained_address_offers_no_move(mailbox):
    held, _, retention = started(mailbox)
    confirm_delivered(mailbox, retention.verified_request)
    confirm_delivered(mailbox, retention.other_challenge)
    question = Question.objects.filter(application=mailbox.app).get()
    approved = question.message_links.get(purpose="initial").approved_message
    answer(mailbox, approved, NEW, "One more note.")
    assert AddressChange.objects.count() == 1


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_concurrent_confirmations_admit_exactly_once(mailbox):
    held, _, retention = started(mailbox)
    paths = [
        delivered_path(mailbox, retention.verified_request),
        delivered_path(mailbox, retention.other_challenge),
    ]
    results = []

    def confirm(path):
        try:
            results.append(post(path))
        finally:
            connections.close_all()

    threads = [threading.Thread(target=confirm, args=(p,)) for p in paths * 2]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert sorted(results) == [200, 200, 410, 410]
    retention.refresh_from_db()
    assert retention.state == "confirmed"
    assert mailbox.app.events.filter(kind="address_retention_confirmed").count() == 1
    assert (
        PendingAction.objects.filter(
            idempotency_key=f"process_reply:{held.public_id}"
        ).count()
        == 1
    )


@pytest.mark.usefixtures("runtime_agent")
def test_bbl242_a_restart_settles_only_the_retentions_own_expiry_item(mailbox):
    _, change, _ = lapsed_with_expired_change(mailbox)
    assert apply(mailbox)["outcome"] == "started"
    run_worker()
    first = AddressRetention.objects.get()
    expire(mailbox, first)
    changes_item = StaffItem.objects.get(
        dedupe_key=f"address_change:{change.public_id}"
    )
    assert apply(mailbox, "owner-go-again")["outcome"] == "started"
    changes_item.refresh_from_db()
    assert (expiry_item(first).status, changes_item.status) == ("resolved", "open")
    run_worker()
    both(mailbox, AddressRetention.objects.get(state="pending"))
    changes_item.refresh_from_db()
    assert changes_item.status == "resolved"
    assert not identity_held(mailbox.app)
