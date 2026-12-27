"""Imported pre-signing cases can reach the existing decision path without replaying effects."""

from types import SimpleNamespace

import pytest
from django.core.exceptions import PermissionDenied
from django.test import Client
from django.urls import reverse

from applications.models import ApplicationEvent
from assessments import coordinator, decisions, pack, snapshot
from correspondence import staff_actions
from correspondence.common import Refused
from correspondence.models import ApprovedMessage, OutboundMessage, Question, StaffItem
from correspondence.roles import DECISION_MAKER
from firstgen import review
from firstgen.models import ImportedCase
from tests.test_first_generation_import import import_v1, populate, v1  # noqa: F401
from tests.test_outbound import staff
from tests.test_staff import logged_in, make_user
from workflow.models import AutomationPause, PendingAction


@pytest.fixture
def legacy(v1, privileged_reset, settings, request):
    ids = populate(v1)
    if getattr(request, "param", None) == "unverified":
        from psycopg import sql

        v1.owner.execute(
            sql.SQL(
                "UPDATE {}.intake_request SET email_verified_at = NULL, email_verified_via = NULL"
            ).format(sql.Identifier(v1.schema))
        )
    import_v1(v1)
    user = staff(
        SimpleNamespace(committed=privileged_reset), "handover-decider", DECISION_MAKER
    )
    owner = privileged_reset.connect("owner", autocommit=True)
    owner.execute(
        "INSERT INTO accounts_user_user_permissions (user_id, permission_id) "
        "SELECT %s, id FROM auth_permission WHERE codename IN ('record_qualification_decision', 'view_application')",
        [user.pk],
    )
    settings.CATALYST_QUALIFICATION_AUTHORITY = "explicit_permission"
    return SimpleNamespace(user=user, ids=ids, source=v1, committed=privileged_reset)


def app(reference="CAT-NI00-0004"):
    return (
        ImportedCase.objects.select_related("application")
        .get(reference=reference)
        .application
    )


def prepare(application, user, **overrides):
    args = {
        "expected_digest": review.review_state(application)["digest"],
        "source_stopped": True,
        "history_reviewed": True,
        "note": "Verified source ownership; reviewed the old question and reply.",
    }
    args.update(overrides)
    return review.prepare(application.pk, user, **args)


def verify_imported_contact(env, application, settings, monkeypatch):
    """Use the real worker's delivered link, then the supported identity acknowledgment."""
    from io import StringIO

    from django.core import mail
    from django.core.management import call_command

    from config import runtime
    from correspondence import processing
    from tests.test_confirmation import link_for, post_confirm

    monkeypatch.setitem(runtime._declared, "kind", runtime.process_kind())
    settings.CATALYST_WORKER_POLL_SECONDS = 0.01
    staff_actions.resend_verification(
        application.pk,
        env.user,
        "Verify the contact before case handover",
        expected_number=1,
    )
    call_command("run_worker", exit_when_idle=True, stdout=StringIO())
    send = PendingAction.objects.get(
        subject_id=application.public_ref, kind="send_verification"
    )
    assert send.status == "queued"
    assert not getattr(mail, "outbox", [])
    staff_actions.resume(
        application.pk,
        env.user,
        "Reviewed the frozen source; authorize contact verification",
    )
    resumed = application.events.get(kind="automation_resumed")
    assert resumed.data["paused_by"] == "system:import:first-generation"
    call_command("run_worker", exit_when_idle=True, stdout=StringIO())
    send.refresh_from_db()
    assert send.status == "done"
    [message] = mail.outbox
    assert message.to == [application.email]
    link = link_for(application)
    assert link in message.body
    version = application.versions.get(version_number=1)
    before = application.stage
    actions = PendingAction.objects.filter(subject_id=application.public_ref)
    original_actions = list(actions.order_by("pk").values_list("pk", "status"))
    for dry_run in (True, False):
        row = next(
            row
            for row in coordinator.reconcile(dry_run=dry_run)
            if row["reference"] == application.reference
        )
        assert row["code"] == "waiting_on_applicant_verification"
        assert not row["queued"]
        assert (
            list(actions.order_by("pk").values_list("pk", "status")) == original_actions
        )
    assert len(mail.outbox) == 1
    response = post_confirm(Client(), link, version.public_id)
    assert (
        response.status_code == 200
        and "Email address confirmed" in response.content.decode()
    )
    application.refresh_from_db()
    assert application.stage == (
        "contact_verified" if before == "submitted" else before
    )
    assert application.contact_verified_at is not None
    item = StaffItem.objects.get(
        application=application, reason_code="contact_verified_existing_workflow"
    )
    staff_actions.pause(
        application.pk, env.user, "Hold for the explicit legacy handover"
    )
    return resumed, item, processing


@pytest.mark.parametrize("legacy", ["unverified"], indirect=True)
@pytest.mark.parametrize("reference", ["CAT-RQ00-0001", "CAT-NI00-0004"])
def test_unverified_import_can_receive_mail_confirm_and_reach_recorded_review(
    legacy, reference, settings, monkeypatch
):
    application = app(reference)
    resumed, item, processing = verify_imported_contact(
        legacy, application, settings, monkeypatch
    )
    with pytest.raises(Refused, match="identity_or_safety_item_open"):
        prepare(application, legacy.user)
    processing.resolve_exception(
        item.pk,
        "acknowledge",
        legacy.user,
        "Reviewed verified contact and preserved history",
    )
    receipt = prepare(application, legacy.user)
    assert receipt.data["import_resume_event"] == resumed.pk
    application.refresh_from_db()
    assert application.stage == "awaiting_decision"
    from assessments.coordinator import classify

    assert classify(application, inspect_import_history=False).code == "paused"
    assert (
        AutomationPause.objects.get(subject_id=application.public_ref).actor_ref
        == f"user:{legacy.user.pk}"
    )
    assert list(
        PendingAction.objects.filter(subject_id=application.public_ref).values_list(
            "kind", "status"
        )
    ) == [("send_verification", "done")]
    assert (
        snapshot.manifest(application, pack.load())["first_generation"]["review_event"]
        == receipt.pk
    )


def test_an_ordinary_staff_pause_cannot_replace_the_import_resume_receipt(legacy):
    application = app()
    from django.db import transaction

    # A historical generic resume satisfies the database audit rule, but lacks the
    # original import-pause provenance required to authorize this handover.
    with transaction.atomic():
        AutomationPause.objects.filter(subject_id=application.public_ref).delete()
        ApplicationEvent.objects.create(
            application=application,
            kind="automation_resumed",
            actor_type=ApplicationEvent.ActorType.STAFF,
            actor_ref=f"user:{legacy.user.pk}",
            data={"note": "Historical generic resume without import provenance"},
        )
    staff_actions.pause(application.pk, legacy.user, "Hold this case for legacy review")
    with pytest.raises(Refused, match="import_pause_required"):
        prepare(application, legacy.user)
    # A genuine receipt for a different case is not authority for this case.
    staff_actions.resume(
        app("CAT-RQ00-0002").pk, legacy.user, "Reviewed the other imported case"
    )
    with pytest.raises(Refused, match="import_pause_required"):
        prepare(application, legacy.user)


def test_legacy_review_reaches_a_real_qualification_decision_without_replaying_mail(
    legacy,
):
    application = app()
    assert snapshot.manifest(application, pack.load()) is None
    receipt = prepare(application, legacy.user)
    application.refresh_from_db()
    assert application.stage == "awaiting_decision"
    assert receipt.data["source_stopped_attested"] is True
    assert AutomationPause.objects.filter(subject_id=application.public_ref).exists()
    assert not PendingAction.objects.exists()
    assert not OutboundMessage.objects.exists() and not ApprovedMessage.objects.exists()
    assert (
        not Question.objects.exists()
    )  # old questions are history, never invented native answers
    state = decisions.decision_state(application)
    assert state["human_only_allowed"]
    assert state["manifest"]["first_generation"]["review_event"] == receipt.pk
    with pytest.raises(decisions.Refused, match="admit_refused_while_paused"):
        decisions.record_decision(
            application.pk,
            legacy.user,
            outcome="admit",
            reason_code="legacy_review",
            expected_digest=state["digest"],
            human_only_reason="Reviewed preserved legacy replies",
            rationale={
                c["id"]: {
                    "capability": "unknown",
                    "evidence_strength": "none",
                    "note": "Read the preserved history.",
                }
                for c in pack.load().criteria
            },
        )
    staff_actions.resume(
        application.pk,
        legacy.user,
        "Verified the frozen source and transfer of case ownership",
    )
    state = decisions.decision_state(application)
    decision = decisions.record_decision(
        application.pk,
        legacy.user,
        outcome="admit",
        reason_code="legacy_review",
        expected_digest=state["digest"],
        human_only_reason="Reviewed preserved legacy replies",
        rationale={
            c["id"]: {
                "capability": "unknown",
                "evidence_strength": "none",
                "note": "Read the preserved history.",
            }
            for c in pack.load().criteria
        },
    )
    application.refresh_from_db()
    assert application.stage == "admitted" and decision.basis == "human_only"
    assert decision.decision_inputs["first_generation"]["review_event"] == receipt.pk
    action = PendingAction.objects.get(subject_id=application.public_ref)
    assert (action.kind, action.status) == ("issue_nda", "held")
    assert not OutboundMessage.objects.exists() and not ApprovedMessage.objects.exists()


def test_legacy_review_is_idempotent_and_late_source_records_invalidate_the_snapshot(
    legacy,
):
    application = app()
    receipt = prepare(application, legacy.user)
    application.refresh_from_db()
    assert prepare(application, legacy.user).pk == receipt.pk
    before = review.assessment_context(application)
    legacy.source.event(
        legacy.ids["CAT-NI00-0004"],
        "needs_information",
        "needs_information",
        "late_reply",
        200,
    )
    import_v1(legacy.source)
    assert review.assessment_context(application) is False
    assert snapshot.manifest(application, pack.load()) is None
    replacement = prepare(application, legacy.user)
    after = review.assessment_context(application)
    assert (
        replacement.pk != receipt.pk
        and after["source_sha256"] != before["source_sha256"]
    )
    assert (
        ApplicationEvent.objects.filter(
            application=application, kind=review.REVIEWED
        ).count()
        == 2
    )
    assert not PendingAction.objects.exists()


def test_legacy_review_requires_authority_current_state_verification_and_attestations(
    legacy,
):
    application = app()
    reader = make_user(legacy.committed, "handover-reader")
    with pytest.raises(PermissionDenied):
        prepare(application, reader)
    for override, code in [
        ({"source_stopped": False}, "handover_and_history"),
        ({"history_reviewed": False}, "handover_and_history"),
        ({"note": "short"}, "review_note_required"),
        ({"expected_digest": "stale"}, "changed_since_shown"),
    ]:
        with pytest.raises(Refused, match=code):
            prepare(application, legacy.user, **override)
    unverified = app("CAT-RQ00-0001")
    with pytest.raises(Refused):
        prepare(unverified, legacy.user)
    assert not ApplicationEvent.objects.filter(kind=review.REVIEWED).exists()
    assert not PendingAction.objects.exists()


def test_legacy_review_refuses_provider_states_and_native_work_in_flight(legacy):
    for reference in (
        "CAT-ND00-0007",
        "CAT-SP00-0008",
        "CAT-PV00-0010",
        "CAT-AC00-0011",
    ):
        with pytest.raises(Refused, match="separate_reconciliation"):
            prepare(app(reference), legacy.user)
    application = app()
    PendingAction.objects.create(
        kind="synthetic_pending",
        subject_type="application",
        subject_id=application.public_ref,
        idempotency_key="legacy-review-synthetic-work",
    )
    with pytest.raises(Refused, match="native_work_in_flight"):
        prepare(application, legacy.user)
    assert not ApplicationEvent.objects.filter(kind=review.REVIEWED).exists()


def test_legacy_review_refuses_open_identity_items_and_keeps_the_pause(legacy):
    application = app()
    StaffItem.objects.create(
        application=application, reason_code="hard_bounce", dedupe_key="legacy-bounce"
    )
    with pytest.raises(Refused, match="identity_or_safety_item_open"):
        prepare(application, legacy.user)
    assert AutomationPause.objects.filter(subject_id=application.public_ref).exists()


def test_legacy_review_routine_admit_is_refused_only_for_provider_history(legacy):
    """039 slice D: a reviewed import with no first-generation agreement, mailbox or release record passes the
    legacy check (here it then stops on the missing run, like a native case); one with any of them stays human."""
    application = app()
    prepare(application, legacy.user)
    application.refresh_from_db()
    with pytest.raises(decisions.Refused, match="no_valid_assessment"):
        decisions.record_routine_admit(application, SimpleNamespace(pk=1))
    state = review.source_state(application)
    assert review.continuable(state)
    for table in review.PROVIDER_TABLES:
        assert not review.continuable(
            {**state, "records": [*state["records"], {"v1_table": table}]}
        )


def test_legacy_review_screen_requires_post_csrf_and_authority_and_preserves_refused_notes(
    legacy,
):
    application = app()
    url = reverse("firstgen_staff:prepare_review", args=[application.public_ref])
    client = logged_in(legacy.user)
    assert client.get(url).status_code == 405
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(legacy.user)
    assert strict.post(url, {}).status_code == 403
    reader = logged_in(make_user(legacy.committed, "handover-post-reader"))
    assert reader.post(url, {}).status_code == 403
    note = "Reviewed <b>the preserved history</b>"
    response = client.post(
        url, {"note": note, "digest": review.review_state(application)["digest"]}
    )
    assert response.status_code == 409 and "&lt;b&gt;" in response.content.decode()
    assert (
        '<input type="checkbox" name="source_stopped" value="yes" required>'
        in response.content.decode()
    )
    assert " checked" not in response.content.decode()
    response = client.post(
        url,
        {
            "note": note,
            "digest": review.review_state(application)["digest"],
            "source_stopped": "yes",
            "history_reviewed": "yes",
        },
    )
    assert response.status_code == 302
    shown = client.get(response.url).content.decode()
    assert reverse("assessments_staff:decision", args=[application.public_ref]) in shown
    assert not PendingAction.objects.exists()


def test_withdrawal_removes_prior_verification_and_decision_prompts(legacy):
    from provisioning import closure
    from tests.test_agreements import grant

    closer = grant(legacy, staff(legacy, "case-closer"), "close_application")
    client = logged_in(legacy.user)
    reviewed = app("CAT-RQ00-0002")
    prepare(reviewed, legacy.user)
    for application in (app("CAT-RQ00-0001"), reviewed):
        url = reverse("firstgen_staff:history", args=[application.public_ref])
        decision = reverse("assessments_staff:decision", args=[application.public_ref])
        before = client.get(url).content.decode()
        if application == reviewed:
            assert decision in before
        else:
            assert "contact verification" in before
        closure.close_application(
            application.pk, closer, "withdrawn", "Verified withdrawal request"
        )
        page = client.get(url).content.decode()
        assert "Preserve the withdrawal" in page
        assert "Continue contact verification" not in page
        assert decision not in page and "Record review and continue" not in page


def test_a_new_v2_reply_invalidates_review_and_must_finish_processing(legacy):
    from correspondence.models import InboundMessage

    application = app()
    prepare(application, legacy.user)
    application.refresh_from_db()
    original = review.assessment_context(application)
    staff_actions.resume(
        application.pk, legacy.user, "Confirmed the transfer of case ownership"
    )
    message = InboundMessage.objects.create(
        application=application,
        mailbox_ref="synthetic-legacy",
        original_sha256="a" * 64,
        derived_text_sha256="b" * 64,
        status="received",
        classification="human",
    )
    assert snapshot.manifest(application, pack.load()) is None
    with pytest.raises(Refused, match="inbound_review_in_flight"):
        prepare(application, legacy.user)
    InboundMessage.objects.filter(pk=message.pk).update(status="processed")
    prepare(
        application,
        legacy.user,
        note="Reviewed the newly received v2 reply and prior history",
    )
    assert (
        review.assessment_context(application)["source_sha256"]
        != original["source_sha256"]
    )
    assert not PendingAction.objects.exists()
    assert not AutomationPause.objects.filter(
        subject_id=application.public_ref
    ).exists()


def test_each_verified_pre_signing_source_state_reaches_human_review(legacy):
    for reference in (
        "CAT-RQ00-0002",
        "CAT-RV00-0003",
        "CAT-NI00-0004",
        "CAT-HD00-0005",
        "CAT-LP00-0006",
    ):
        application = app(reference)
        receipt = prepare(application, legacy.user)
        application.refresh_from_db()
        assert application.stage == "awaiting_decision", reference
        assert decisions.decision_state(application)["human_only_allowed"], reference
        assert review.assessment_context(application)["review_event"] == receipt.pk
        assert AutomationPause.objects.filter(
            subject_id=application.public_ref
        ).exists()
    assert not PendingAction.objects.exists() and not OutboundMessage.objects.exists()


def test_a_pre_signing_label_cannot_hide_an_envelope_or_unverified_contact(legacy):
    legacy.source.agreement(legacy.ids["CAT-NI00-0004"], "nda", "sent", 300)
    legacy.source.case(
        "reviewing",
        "Unverified Synthetic",
        "unverified-review@example.test",
        reference="CAT-UV00-0017",
        verified=False,
    )
    import_v1(legacy.source)
    with pytest.raises(
        Refused, match="legacy_provider_operations_require_reconciliation"
    ):
        prepare(app(), legacy.user)
    with pytest.raises(
        Refused, match="verified_contact_and_adopted_submission_required"
    ):
        prepare(app("CAT-UV00-0017"), legacy.user)
    assert not ApplicationEvent.objects.filter(kind=review.REVIEWED).exists()
    assert not PendingAction.objects.exists()


def test_late_v1_withdrawal_and_signing_states_cannot_reuse_the_initial_case_label(
    legacy,
):
    for reference, later_state in (
        ("CAT-NI00-0004", "withdrawn"),
        ("CAT-HD00-0005", "nda_pending"),
    ):
        legacy.source.event(
            legacy.ids[reference],
            "needs_information",
            later_state,
            "late_transition",
            310,
        )
    import_v1(legacy.source)
    for reference in ("CAT-NI00-0004", "CAT-HD00-0005"):
        with pytest.raises(Refused, match="later_legacy_state_requires_reconciliation"):
            prepare(app(reference), legacy.user)
    assert not ApplicationEvent.objects.filter(kind=review.REVIEWED).exists()
    assert not PendingAction.objects.exists()


def test_a_human_hold_can_be_reviewed_again_without_erasing_the_hold_or_pause(legacy):
    application = app()
    original = prepare(application, legacy.user)
    application.refresh_from_db()
    state = decisions.decision_state(application)
    held = decisions.record_decision(
        application.pk,
        legacy.user,
        outcome="hold",
        reason_code="legacy_review",
        expected_digest=state["digest"],
        human_only_reason="Need to review the preserved replies again",
        rationale={
            c["id"]: {
                "capability": "unknown",
                "evidence_strength": "none",
                "note": "Further human review required.",
            }
            for c in pack.load().criteria
        },
    )
    application.refresh_from_db()
    assert application.stage == "on_hold"
    shown = (
        logged_in(legacy.user)
        .get(reverse("firstgen_staff:history", args=[application.public_ref]))
        .content.decode()
    )
    assert "Preserve the hold" in shown and "Record review and continue" in shown
    renewed = prepare(application, legacy.user)
    application.refresh_from_db()
    assert renewed.pk != original.pk and application.stage == "awaiting_decision"
    held.refresh_from_db()
    assert held.outcome == "hold"
    assert AutomationPause.objects.filter(subject_id=application.public_ref).exists()
    assert not PendingAction.objects.exists() and not OutboundMessage.objects.exists()


def grant_rerun(env):
    owner = env.committed.connect("owner", autocommit=True)
    owner.execute(
        "INSERT INTO accounts_user_user_permissions (user_id, permission_id) "
        "SELECT %s, id FROM auth_permission WHERE codename = 'rerun_assessment'",
        [env.user.pk],
    )


def processed_reply(application):
    from correspondence.models import InboundMessage

    return InboundMessage.objects.create(
        application=application,
        mailbox_ref="synthetic-legacy",
        original_sha256="c" * 64,
        derived_text_sha256="d" * 64,
        status="processed",
        classification="human",
    )


def test_t1x5_a_processed_v2_reply_keeps_the_review_current(legacy):
    """039 slice D: only v2-native items changed the checksum, so the reviewed history stands and the snapshot binds
    the original review; the stale/missing reason codes tell the cases apart."""
    application = app()
    assert review.stale_reason(application) == "legacy_review_missing"
    receipt = prepare(application, legacy.user)
    assert receipt.data["legacy_sha256"]
    processed_reply(application)
    context = review.assessment_context(application)
    assert context["review_event"] == receipt.pk
    assert context["source_sha256"] == receipt.data["source_sha256"]
    assert context["native_changes_since_review"] is True
    assert review.stale_reason(application) == ""


def test_t1x5_an_old_receipt_without_the_legacy_digest_continues_on_the_record_count(
    legacy,
):
    application = app()
    receipt = prepare(application, legacy.user)
    # a receipt written before slice D: the owner edits the append-only row for this synthetic setup only
    owner = legacy.committed.connect("owner", autocommit=True)
    owner.execute(
        "ALTER TABLE applications_applicationevent DISABLE TRIGGER catalyst_append_only"
    )
    try:
        owner.execute(
            "UPDATE applications_applicationevent SET data = data - 'legacy_sha256' WHERE id = %s",
            [receipt.pk],
        )
    finally:
        owner.execute(
            "ALTER TABLE applications_applicationevent ENABLE TRIGGER catalyst_append_only"
        )
    processed_reply(application)
    assert review.assessment_context(application)["native_changes_since_review"] is True


def test_t1x5_a_late_first_generation_record_still_makes_the_review_stale(legacy):
    application = app()
    prepare(application, legacy.user)
    processed_reply(application)
    legacy.source.event(
        legacy.ids["CAT-NI00-0004"],
        "needs_information",
        "needs_information",
        "late_reply",
        201,
    )
    import_v1(legacy.source)
    assert review.assessment_context(application) is False
    assert review.stale_reason(application) == "legacy_review_stale"
    from assessments.runs import enqueue_assessment

    why = []
    assert enqueue_assessment(application, "synthetic", why=why) is None
    assert why == ["legacy_review_stale"]


def test_t1x5_continue_assessment_sends_a_reviewed_import_to_a_fresh_assessment(legacy):
    from assessments.models import AssessmentRun

    grant_rerun(legacy)
    application = app()
    prepare(application, legacy.user)
    with pytest.raises(Refused, match="continue_refused_while_paused"):
        review.continue_assessment(
            application.pk, legacy.user, note="Reviewed; continue normally."
        )
    staff_actions.resume(
        application.pk, legacy.user, "Confirmed the transfer of case ownership"
    )
    with pytest.raises(Refused, match="review_note_required"):
        review.continue_assessment(application.pk, legacy.user, note="short")
    run = review.continue_assessment(
        application.pk, legacy.user, note="Reviewed; continue normally."
    )
    application.refresh_from_db()
    assert application.stage == "assessing"
    assert AssessmentRun.objects.get(pk=run.pk).status == "queued"
    assert application.events.filter(kind="legacy_assessment_continued").count() == 1
    with pytest.raises(Refused, match="stage_not_awaiting_decision"):
        review.continue_assessment(
            application.pk, legacy.user, note="Reviewed; continue normally."
        )


def test_t1x5_continue_assessment_needs_the_rerun_permission(legacy):
    application = app()
    prepare(application, legacy.user)
    with pytest.raises(PermissionDenied):
        review.continue_assessment(
            application.pk, legacy.user, note="Reviewed; continue normally."
        )


def test_a05_coordinator_continuation_is_lease_bound_and_records_runtime_actor(
    legacy, runtime_agent, settings
):
    from assessments import coordinator
    from workflow import ledger

    application = app()
    prepare(application, legacy.user)
    staff_actions.resume(
        application.pk, legacy.user, "Confirmed transfer of case ownership"
    )
    settings.CATALYST_QUALIFICATION_AUTHORITY = "explicit_permission"
    coordinator.queue(application)
    claim = ledger.claim_next({coordinator.KIND: coordinator.CoordinateCase()})
    assert claim is not None and claim.kind == coordinator.KIND
    coordinator.CoordinateCase().run(claim)
    event = application.events.get(kind="legacy_assessment_continued")
    assert (event.actor_type, event.actor_ref) == ("agent", "agent:bob:coordinator")
    with pytest.raises(Refused, match="coordinator_claim_required"):
        review.continue_from_coordinator(application.pk, claim)


@pytest.mark.parametrize("legacy", ["unverified"], indirect=True)
def test_restore_invalidates_imported_challenge_and_preserves_its_recovery_owner(
    legacy,
):
    from config import post_restore
    from django.db import transaction
    from applications.services import reissue_challenge
    from applications.models import ContactChallenge
    from correspondence.models import StaffItem

    application = app("CAT-NI00-0004")
    assert application.contact_verified_at is None and application.stage != "submitted"
    with transaction.atomic():
        reissue_challenge(application)
    before = PendingAction.objects.count()
    for _ in range(2):
        with transaction.atomic():
            post_restore.close_outstanding_links({}, signed_only=True)
    assert not ContactChallenge.objects.filter(
        application=application, superseded_at__isnull=True, used_at__isnull=True
    ).exists()
    assert (
        StaffItem.objects.filter(
            application=application,
            reason_code=post_restore.ITEM_CONFIRMATION,
            status="open",
        ).count()
        == 1
    )
    assert PendingAction.objects.count() == before
