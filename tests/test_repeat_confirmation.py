"""A person's record that two submissions are one case (correspondence.processing), and the one predicate every
duplicate-onboarding check reads (`workflow.onboarding_guard.unreconciled_repeat`). Synthetic only."""

import re
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from agreements.models import (
    AgreementInstance,
    AgreementTemplateVersion,
    AgreementType,
)
from applications.models import Application, ApplicationEvent, SubmissionVersion
from correspondence import processing, restore
from correspondence.models import (
    AddressChange,
    AddressRetention,
    StaffItem,
    StaffItemResolution,
)
from assessments.services import Refused
from correspondence.staff_items import hold_ended, open_attention
from provisioning.models import AddressReservation
from tests import support
from tests.test_agreement_completion import h  # noqa: F401
from tests.test_agreement_custody import k  # noqa: F401
from tests.test_agreements import a, c, d, ev, g, tls  # noqa: F401
from tests.test_decision import decide, ready_app
from tests.test_outbound import FORM, VALID, p2, ready, staff  # noqa: F401
from tests.test_parity_mxroute import mx, otp  # noqa: F401
from tests.test_staff_screens import client, url
from tests.test_v2_records_mode import (  # noqa: F401
    DANGLING,
    admitted_for_the_first_nda,
    clock,
    imported,
    mode,
    native,
    run_guarded,
    uncommitted,
)
from workflow import ledger
from workflow import onboarding_guard as guard
from workflow import onboarding_nda
from workflow.models import PendingAction

CODE = "same_case_repeat_confirmed"
NOTE = "Synthetic: both forms were compared and agree."


def submit_again(app):
    response = Client().post(
        FORM,
        urlencode({**VALID, "email": app.email}),
        content_type="application/x-www-form-urlencoded",
    )
    assert response.status_code == 302


def decider(env):
    """The person who may confirm: the decision-maker's role, and the right to read what they compare."""
    return staff(
        env, "repeat-decider", "Correspondence decision-maker", "Read-only staff"
    )


def repeat_item(app):
    return StaffItem.objects.get(
        application=app, reason_code="repeat_after_verification", status="open"
    )


def test_a_person_confirms_both_submissions_and_only_then_is_the_nda_no_longer_held(
    otp, mode, monkeypatch, runtime_agent
):
    app = ready_app(otp, monkeypatch)
    submit_again(app)
    person = decider(otp)
    # Admission is refused while the item is open, so an admitted case has already had it acknowledged.
    with pytest.raises(Refused, match="identity_item_open"):
        decide(otp, app, "admit")
    processing.resolve_exception(repeat_item(app).pk, "acknowledge", person)
    decide(otp, app, "admit")
    app.refresh_from_db()
    decision = app.qualification_decisions.get(outcome="admit")

    def held():
        nda = guard.problem(app, "issue_nda", input_ref=str(decision.public_id))
        return nda, onboarding_nda.admission_problem(app, decision)

    assert held() == (guard.PRIOR_PARTICIPATION, "prior_journey")
    # The acknowledged item cannot be resolved again: only a further submission opens one to confirm.
    assert not app.staff_items.filter(status="open").exists()
    submit_again(app)
    item = repeat_item(app)
    root = staff(otp, "repeat-root", superuser=True)
    for refused in (runtime_agent, root):
        with pytest.raises(PermissionDenied):
            processing.resolve_exception(item.pk, CODE, refused, note=NOTE)
    page = client(person).get(url("item", item.public_id)).content.decode()
    assert "Confirm both submissions are this same case" in page
    # The page lists what a confirmation covers, and says that acknowledging leaves the case held.
    assert re.findall(r"Submission (\d+), received [^<]* UTC, after the", page) == [
        "2",
        "3",
    ]
    assert "the case stays held" in page
    client(person).post(url("resolve", item.public_id), {"code": CODE, "note": "same"})
    item.refresh_from_db()
    # The open item is itself a hold, which the guard reports first.
    assert item.status == "open" and held() == (guard.HISTORY, "prior_journey")

    actions = PendingAction.objects.count()
    for _ in range(2):  # a second press changes nothing
        client(person).post(
            url("resolve", item.public_id), {"code": CODE, "note": NOTE}
        )
    assert PendingAction.objects.count() == actions  # nothing was queued or sent
    assert held() == ("", "")
    confirmed = {
        "events": list(
            app.events.filter(kind="repeat_submission")
            .order_by("pk")
            .values_list("pk", flat=True)
        ),
        "versions": [
            str(version.public_id)
            for version in app.versions.filter(version_number__gt=1).order_by(
                "version_number"
            )
        ],
    }
    assert len(confirmed["events"]) == len(confirmed["versions"]) == 2
    resolution = StaffItemResolution.objects.get(item=item)
    assert resolution.resolved_by == f"user:{person.pk}"
    assert resolution.effects == {"reason": "repeat_after_verification", **confirmed}
    record = app.events.get(kind=guard.REPEAT_CONFIRMED)
    assert (record.actor_type, record.actor_ref) == ("staff", f"user:{person.pk}")
    assert record.data == {"item": str(item.public_id), **confirmed}

    # The read-only source role, which the history observer runs under, can answer the same question.
    with CaptureQueriesContext(connection) as queries:
        assert not guard.unreconciled_repeat(app)
    source = otp.committed.connect("source", autocommit=True)
    for query in queries.captured_queries:
        source.execute(query["sql"])

    # A later repeat was not confirmed: it holds again.
    submit_again(app)
    processing.resolve_exception(repeat_item(app).pk, "acknowledge", person)
    assert held() == (guard.PRIOR_PARTICIPATION, "prior_journey")


def test_a_decision_maker_who_cannot_read_the_submissions_can_only_acknowledge_and_the_case_stays_held(
    otp, mode, monkeypatch
):
    app = ready_app(otp, monkeypatch)
    submit_again(app)
    item = repeat_item(app)
    person = staff(otp, "repeat-unread", "Correspondence decision-maker")
    page = client(person).get(url("item", item.public_id)).content.decode()
    assert "Confirm both submissions" not in page
    assert "the application record, which your account cannot open" in page
    with pytest.raises(PermissionDenied):
        processing.resolve_exception(item.pk, CODE, person, note=NOTE)
    processing.resolve_exception(item.pk, "acknowledge", person)
    assert guard.unreconciled_repeat(app)
    assert guard.problem(app, "issue_nda") == guard.PRIOR_PARTICIPATION


def test_a_confirmation_lets_the_nda_that_only_this_hold_refused_go_out(
    otp, mode, settings, monkeypatch
):
    """The refusal a repeat causes writes the same event an earlier journey does. It must not outlive the repeat, or the
    case the confirmation exists for would stay held for good."""
    app = admitted_for_the_first_nda(otp, settings, monkeypatch)
    person = decider(otp)
    submit_again(app)
    processing.resolve_exception(repeat_item(app).pk, "acknowledge", person)
    row = PendingAction.objects.get(kind="issue_nda", subject_id=app.public_ref)
    assert ledger.run_one({"issue_nda": ledger.handlers()["issue_nda"]})
    row.refresh_from_db()
    assert (row.status, row.last_error) == ("held", guard.PRIOR_PARTICIPATION)
    refused = app.events.get(kind="agreement_issue_refused")
    assert refused.data == {"reason": guard.PRIOR_PARTICIPATION}
    submit_again(app)
    processing.resolve_exception(repeat_item(app).pk, CODE, person, note=NOTE)
    row.refresh_from_db()
    assert (row.status, row.last_error) == ("queued", "")
    run_guarded(app, "issue_nda")
    # A form sent once the case has its own agreement stops the next step as well, and can be confirmed as well.
    submit_again(app)
    processing.resolve_exception(repeat_item(app).pk, "acknowledge", person)
    step = PendingAction.objects.get(kind="create_agreement", subject_id=app.public_ref)
    assert (
        guard.problem(app, step.kind, input_ref=step.input_ref, claim=step)
        == guard.PRIOR_PARTICIPATION
    )
    submit_again(app)
    processing.resolve_exception(repeat_item(app).pk, CODE, person, note=NOTE)
    run_guarded(app, "create_agreement")


def repeated_again(app, number):
    """What intake leaves for one more form after verification: a version, two events and an item of its own."""
    SubmissionVersion.objects.create(
        application=app,
        version_number=number,
        origin="repeat_after_verification",
        submitted_fields={},
    )
    event = {"application": app, "actor_type": "applicant"}
    ApplicationEvent.objects.create(
        kind="repeat_submission", data={"version_number": number}, **event
    )
    attention = ApplicationEvent.objects.create(
        kind="needs_staff_attention",
        data={"version_number": number, "reason": "repeat_after_verification"},
        **event,
    )
    return open_attention(app, "repeat_after_verification", attention)


def repeated_case():
    """A case as intake leaves it after one repeat following verification."""
    app = native("repeat.person@example.test")
    Application.objects.filter(pk=app.pk).update(contact_verified_at=timezone.now())
    return app, repeated_again(app, 2)


def test_the_page_says_that_no_submission_proves_who_sent_it(otp, mode, monkeypatch):
    """Anyone can post the form for an address, before it is verified and after, so a person compares the answers."""
    submit_again(SimpleNamespace(email="early.repeat@example.test"))
    submit_again(SimpleNamespace(email="early.repeat@example.test"))
    app = Application.objects.get(email_key="early.repeat@example.test")
    Application.objects.filter(pk=app.pk).update(contact_verified_at=timezone.now())
    submit_again(app)
    item = repeat_item(app)
    person = decider(otp)
    page = client(person).get(url("item", item.public_id)).content.decode()
    assert reverse("admin:applications_application_change", args=[app.pk]) in page
    assert re.findall(
        r"Submission (\d+), received [^<]* UTC, (before|after) the", page
    ) == [
        ("2", "before"),
        ("3", "after"),
    ]
    assert "The public form never proves who sent it" in page
    assert (
        "Submission 1, received" not in page
    )  # the first submission is the case itself


def change(**fields):
    return AddressChange.objects.create(
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        expires_at=timezone.now(),
        **fields,
    )


def retention(**fields):
    return AddressRetention.objects.create(
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        other_challenge_id=DANGLING,
        held_messages=[],
        held_sha256="0" * 64,
        evidence={},
        approval_ref="synthetic",
        expires_at=timezone.now(),
        **fields,
    )


def agreement(app):
    template = AgreementTemplateVersion.objects.create(
        agreement_type=AgreementType.objects.get(key="nda"),
        version=999,
        provider_template_ref="synthetic-template",
        provider_template_number=1,
        recipient_slots={"SIGNER:1": 1},
        pdf_sha256="0" * 64,
    )
    AgreementTemplateVersion.objects.filter(pk=template.pk).update(
        status="approved", approved_by="user:synthetic", approved_at=timezone.now()
    )
    AgreementInstance.objects.create(
        application=app,
        agreement_type=template.agreement_type,
        template_version=template,
        external_key="synthetic",
    )


def attention_event(app, kind, data=None):
    ApplicationEvent.objects.create(
        application=app, kind=kind, actor_type="system", data=data or {}
    )


ELSEWHERE = "elsewhere@example.test"
BLOCKERS = {
    "another withdrawn application": (
        lambda app: native(app.email, stage="withdrawn"),
        "repeat_other_application",
    ),
    "another closed application": (
        lambda app: native(app.email, stage="closed"),
        "repeat_other_application",
    ),
    "an address change of this case": (
        lambda app: change(application=app, new_address=ELSEWHERE),
        "repeat_address_unsettled",
    ),
    "a retention of this case": (
        lambda app: retention(application=app, other_address=ELSEWHERE),
        "repeat_address_unsettled",
    ),
    "another case's change naming the address": (
        lambda app: change(application_id=DANGLING, new_address=app.email.upper()),
        "repeat_address_unsettled",
    ),
    "another case's retention naming the address": (
        lambda app: retention(application_id=DANGLING, other_address=app.email),
        "repeat_address_unsettled",
    ),
    "an adopted existing member": (
        lambda app: attention_event(app, "adopted_existing_member"),
        "repeat_earlier_journey",
    ),
    "a refused agreement issue": (
        lambda app: attention_event(app, "agreement_issue_refused"),
        "repeat_earlier_journey",
    ),
    "a repeat after a decline": (
        lambda app: attention_event(
            app, "needs_staff_attention", {"reason": "repeat_after_decline"}
        ),
        "repeat_earlier_journey",
    ),
}


OWN = {
    "its own agreement": agreement,
    "its own mailbox": lambda app: AddressReservation.objects.create(
        application=app,
        local_part="synthetic.applicant",
        domain="example.test",
        basis="naming_rule",
    ),
}


@pytest.fixture
def permitted(monkeypatch):
    """The grant itself is proved against real accounts above; these cases prove the refusals."""
    monkeypatch.setattr(processing, "require", lambda user, permission: None)
    monkeypatch.setattr(processing, "can_compare_submissions", lambda user: True)
    return SimpleNamespace(pk=1)


@pytest.mark.django_db
@pytest.mark.parametrize("own", [None, *OWN])
def test_the_synthetic_repeated_case_can_be_confirmed_also_with_its_own_agreement_or_mailbox(
    uncommitted, permitted, own
):
    app, item = repeated_case()
    if own:
        OWN[own](app)
    processing.resolve_exception(item.pk, CODE, permitted, note=NOTE)
    assert not guard.unreconciled_repeat(app)


@pytest.mark.django_db
def test_a_confirmation_frees_what_this_hold_stopped_and_starts_the_quiet_days_again(
    uncommitted, permitted, settings
):
    app, item = repeated_case()

    def held(kind, reason):
        return PendingAction.objects.create(
            kind=kind,
            subject_type="application",
            subject_id=app.public_ref,
            input_ref="synthetic",
            idempotency_key=f"synthetic:{kind}",
            status="held",
            last_error=reason,
            source_waits=3,
        )

    closing = held("lapse", guard.PRIOR_PARTICIPATION)
    other = held("send_message", guard.AMBIGUOUS)
    assert hold_ended(app) is None
    processing.resolve_exception(item.pk, CODE, permitted, note=NOTE)
    closing.refresh_from_db()
    other.refresh_from_db()
    assert (closing.status, closing.last_error, closing.source_waits) == (
        "queued",
        "",
        0,
    )
    grace = timedelta(seconds=settings.CATALYST_REMINDER_RESUME_GRACE_SECONDS)
    assert closing.due_at > timezone.now() + grace / 2  # never at once
    assert (other.status, other.last_error) == ("held", guard.AMBIGUOUS)
    # The closing's own look then counts its ten quiet days from the confirmation (`lapse.Lapse.decide`).
    assert hold_ended(app) == app.events.get(kind=guard.REPEAT_CONFIRMED).occurred_at


@pytest.mark.django_db
def test_a_held_step_runs_only_after_every_form_is_confirmed_and_keeps_an_attempt(
    uncommitted, permitted
):
    app, older = repeated_case()
    newer = repeated_again(app, 3)
    step = PendingAction.objects.create(
        kind="run_assessment",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref="synthetic",
        idempotency_key="synthetic:run_assessment",
        status="held",
        last_error=guard.PRIOR_PARTICIPATION,
        attempts=2,
        max_attempts=2,
    )
    processing.resolve_exception(older.pk, CODE, permitted, note=NOTE)
    step.refresh_from_db()
    assert guard.unreconciled_repeat(app)
    assert (step.status, step.attempts) == ("held", 2)
    processing.resolve_exception(newer.pk, CODE, permitted, note=NOTE)
    step.refresh_from_db()
    assert not guard.unreconciled_repeat(app)
    # A hold can count as an attempt, and a step that has used them all is ended without running.
    assert (step.status, step.attempts) == ("queued", 1)


@pytest.mark.django_db
@pytest.mark.parametrize("blocker", list(BLOCKERS))
def test_a_sign_of_another_person_or_journey_refuses_the_confirmation(
    uncommitted, permitted, blocker
):
    app, item = repeated_case()
    add, code = BLOCKERS[blocker]
    add(app)
    with pytest.raises(processing.Refused, match=code):
        processing.resolve_exception(item.pk, CODE, permitted, note=NOTE)
    item.refresh_from_db()
    assert item.status == "open" and guard.unreconciled_repeat(app)
    assert not app.events.filter(kind=guard.REPEAT_CONFIRMED).exists()


@pytest.mark.parametrize(
    "history", ["member_agreement", "superseded_agreement", "first_generation"]
)
def test_a_history_only_the_owner_can_record_refuses_the_confirmation(ready, history):
    app = ready.app
    submit_again(app)
    code = "repeat_agreement_on_file"
    if history == "first_generation":
        imported(ready, app, "synthetic")
        code = "repeat_first_generation_record"
    else:
        support.on_file(app.email, "--nda", "Synthetic NDA label")
    if history == "superseded_agreement":
        ready.committed.connect("owner", autocommit=True).execute(
            "UPDATE applications_memberagreementonfile SET superseded_at = now()"
        )
    person = decider(ready)
    with pytest.raises(processing.Refused, match=code):
        processing.resolve_exception(repeat_item(app).pk, CODE, person, note=NOTE)
    assert guard.unreconciled_repeat(app)


@pytest.mark.django_db
def test_a_restore_leaves_the_confirmation_to_be_made_again(uncommitted):
    app, item = repeated_case()
    entry = SimpleNamespace(
        kind="staff_item_resolved",
        key=f"item:{item.public_id}",
        data={"reason": "repeat_after_verification", "resolution": CODE},
        seq=1,
    )
    report = restore.replay([entry], opener=None)
    assert report["items"] == 1 and report["replayed"] == 0
    item.refresh_from_db()
    assert item.status == "open" and guard.unreconciled_repeat(app)
