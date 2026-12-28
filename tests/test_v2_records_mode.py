"""9kg.111.1 (owner-2026-12-18-catalyst-temporary-v2-history-mode): the temporary V2-records mode of the onboarding guard.

While the mode is in force a V2-native case passes the guard on V2's own records instead of the seven-source receipt;
every local protection the guard runs before the receipt lookup still decides first. The default (`seven_sources`), an
imported case, the adoption and imported-assessment effects, and any date past the last day keep the receipt.

The guard tests do not use the reserved-domain shortcut of the test estate (`_isolated_recipient`), which would answer
"" before any of this runs. The clock is the guard module's own `timezone`, so no test races the wall clock. Synthetic
people and addresses only.
"""

import os
import json
from datetime import date, datetime, timedelta, timezone as utc_zone
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.utils import timezone as django_timezone

from agreements import handlers
from applications.identity import email_key
from applications.models import Application, ApplicationEvent, Stage
from config import guards, system_health
from correspondence.models import AddressChange, OutboundMessage, StaffItem
from correspondence.staff_items import open_item
from tests.test_outbound import (  # noqa: F401
    ask,
    attempts,
    awaiting_answers,
    p2,
    ready,
    run_worker,
    sends,
)
from workflow import ledger
from workflow import onboarding_guard as guard
from workflow import onboarding_sources as sources
from tests.test_agreement_completion import h  # noqa: F401
from tests.test_agreement_custody import k  # noqa: F401
from tests.test_agreements import a, c, d, ev, g, tls  # noqa: F401
from tests.test_parity_mxroute import mx, otp  # noqa: F401
from workflow.models import AutomationPause, PendingAction

DANGLING = 2_000_000_000  # an id no row has: foreign keys are deferred, and these rows are never committed
REF = "owner-2026-12-18-synthetic-mode"
NOON = datetime(2026, 12, 20, 12, 0, tzinfo=utc_zone.utc)
# Every effect the mode may stand in for, one per family, and the held ones with their own wording.
DISCOVERED_EFFECTS = (
    "send_verification",
    "question",
    "send_receipt",
    "start_evidence_collection",
    "run_assessment",
    "routine_advance",
    "requeue_missing_assessment",
    "proceed_without_claims",
    "service_correspondence",
)
HELD_EFFECTS = (
    "reminder",
    "agent_answer",
    "decline",
    "lapse",
    "lapse_note",
    "hold_notice",
    "remind_signing",
)
RECEIPT_KEPT = (
    "historical_member_adoption",
    "continue_imported_assessment",
    "reprepare_legacy_review",
)


class Clock:
    """The guard module's `timezone`: only `now()` is ever asked of it."""

    def __init__(self, at):
        self.at = at

    def now(self):
        return self.at


@pytest.fixture
def clock(monkeypatch):
    clock = Clock(NOON)
    monkeypatch.setattr(guard, "timezone", clock)
    return clock


@pytest.fixture
def mode(settings, clock, monkeypatch, tmp_path):
    """The V2-records mode in force until the owner's outside date, no reserved-domain shortcut, no hold directory."""
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2027-01-15"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = REF
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    monkeypatch.setattr(guard, "DIRECTORY", tmp_path / "absent")
    return settings


@pytest.fixture
def uncommitted(db):
    """Rows with parents that do not exist (foreign keys are deferred): the transaction is rolled back, never committed."""
    yield
    transaction.set_rollback(True)


def native(email="native.person@example.test", stage="contact_verified"):
    return Application.objects.create(
        email=email,
        email_key=email_key(email),
        display_name="Synthetic Native",
        stage=stage,
    )


def ask_guard(app, effect, **kwargs):
    return guard.problem(app, effect, input_ref=kwargs.pop("input_ref", ""), **kwargs)


def seven_sources(settings):
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "seven_sources"


# --- the mode for a V2-native case ----------------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("effect", DISCOVERED_EFFECTS)
def test_9kg1111_a_new_v2_native_applicant_clears_and_the_default_still_needs_the_receipt(
    mode, effect
):
    app = native()
    assert ask_guard(app, effect) == ""
    seven_sources(mode)
    assert ask_guard(app, effect) == guard.HISTORY


@pytest.mark.django_db
@pytest.mark.parametrize("effect", HELD_EFFECTS)
def test_9kg1111_a_held_effect_of_a_native_case_clears_in_the_mode_only(mode, effect):
    app = native(stage="agreements")
    if effect in guard.NOTICE_STAGE:
        app.stage = guard.NOTICE_STAGE[
            effect
        ]  # a closing notice is dispatched in its own stage
    assert ask_guard(app, effect) == ""
    seven_sources(mode)
    assert ask_guard(app, effect) == guard.HISTORY


@pytest.mark.django_db
@pytest.mark.parametrize("effect", RECEIPT_KEPT)
def test_9kg1111_adoption_and_imported_assessment_effects_keep_the_receipt_in_the_mode(
    mode, effect
):
    assert ask_guard(native(), effect) == guard.HISTORY


def test_9kg1111_the_eligible_effects_are_every_discovered_and_held_effect_but_four():
    assert sources.V2_RECORDS_ELIGIBLE == (
        set(sources.DISCOVERED) | set(sources.HELD)
    ) - {
        "historical_member_adoption",
        "continue_imported_assessment",
        "reprepare_legacy_review",
        "provision_set_password",
    }
    assert not sources.V2_RECORDS_ELIGIBLE & set(sources.EXEMPT)
    # One owner request can be discovered without becoming a worker action
    # or gaining a shortcut around its independent evidence.
    required = set(sources.V2_RECORDS_REQUIRED)
    assert required & set(sources.DISCOVERED) == {sources.ADOPTION}
    assert required - {sources.ADOPTION} <= set(sources.HELD)
    assert sources.ADOPTION not in sources.HELD


@pytest.mark.django_db
def test_9kg1111_the_password_redemption_and_an_unclassified_effect_are_never_cleared_by_the_mode(
    mode,
):
    app = native()
    # The existing new-mailbox check still decides first for a credential effect.
    assert (
        ask_guard(app, "provision_set_password")
        == "onboarding_mailbox_delivery_unverified"
    )
    assert ask_guard(app, "synthetic_unregistered_effect") == guard.UNCLASSIFIED


@pytest.mark.django_db
def test_9kg1111_a_case_adopted_as_an_existing_member_is_not_native_and_is_refused(
    mode,
):
    app = native()
    assert guard.v2_native(app)
    ApplicationEvent.objects.create(
        application=app,
        kind="adopted_existing_member",
        actor_type="system",
        actor_ref="synthetic",
        data={},
    )
    assert not guard.v2_native(app)
    assert ask_guard(app, "send_verification") == "onboarding_existing_member"


# --- the protections that stay -------------------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("earlier", ["withdrawn", "closed"])
def test_9kg1111_a_previous_application_for_the_same_address_is_an_identity_conflict(
    mode, earlier
):
    first = native()
    Application.objects.filter(pk=first.pk).update(stage=earlier)
    second = native()  # the same person again, after the earlier case ended
    assert ask_guard(second, "send_verification") == guard.AMBIGUOUS
    assert ask_guard(second, "reminder") == guard.AMBIGUOUS
    seven_sources(mode)
    assert ask_guard(second, "send_verification") == guard.AMBIGUOUS


def test_9kg1111_a_known_alternate_address_is_an_identity_conflict(mode, uncommitted):
    mine = native("native.person@example.test")
    other = native("other.person@example.test")

    def confirmed(owner, address):
        dangling = DANGLING + AddressChange.objects.count()  # each parent id is unique
        return AddressChange.objects.create(
            application=owner,
            held_message_id=dangling,
            verified_request_id=dangling,
            new_address_challenge_id=dangling,
            new_address=address,
            state="confirmed",
            verified_confirmed_at=django_timezone.now(),
            new_confirmed_at=django_timezone.now(),
            expires_at=django_timezone.now(),
        )

    assert ask_guard(mine, "send_verification") == ""
    # Another case confirmed this address as its own alternate.
    confirmed(other, mine.email_key)
    assert ask_guard(mine, "send_verification") == guard.AMBIGUOUS
    # This case confirmed an alternate that another application already holds.
    third = native("third.person@example.test")
    fourth = native("fourth.person@example.test")
    assert ask_guard(third, "send_verification") == ""
    confirmed(third, fourth.email_key)
    assert ask_guard(third, "send_verification") == guard.AMBIGUOUS


@pytest.mark.django_db
def test_9kg1111_a_case_the_applicant_withdrew_or_the_owner_closed_takes_no_onboarding_effect(
    mode,
):
    # The guard never read the case's own stage; a receipt bound it, so a withdrawn case could not hold one.
    for stage in ("withdrawn", "closed"):
        app = native(f"ended.{stage}@example.test", stage=stage)
        assert ask_guard(app, "send_verification") == guard.CASE_ENDED
        assert ask_guard(app, "reminder") == guard.CASE_ENDED
        # Withdrawal and identity confirmation are exempt: the mode neither blocks nor clears them.
        assert ask_guard(app, "withdrawal_confirmation") == ""
        assert ask_guard(app, "identity_confirmation") == ""
        seven_sources(mode)
        assert ask_guard(app, "send_verification") == guard.HISTORY
        mode.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    # A declined case still gets its decline notice, and a case on hold its hold notice (the stage the guard is
    # handed; a decided stage cannot be written without its decision record).
    case = native("declined.person@example.test")
    case.stage = "declined"
    assert ask_guard(case, "decline") == ""
    case.stage = "on_hold"
    assert ask_guard(case, "hold_notice") == ""


@pytest.mark.django_db
def test_9kg1111_a_held_scope_or_unresolved_history_still_waits(mode):
    app = native(stage="agreements")
    # The case's own history resolves and nothing holds it: clear.
    assert ask_guard(app, "countersign_agreement") == ""
    # Any staff or security hold bound into the scope keeps the obligation waiting.
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic",
        actor_ref="synthetic",
    )
    assert ask_guard(app, "countersign_agreement") == guard.HISTORY
    other = native("other.native@example.test", stage="provisioning")
    # A request the case does not have binds no history at all.
    assert (
        ask_guard(other, "provision_create", input_ref="no-such-request")
        == guard.HISTORY
    )
    seven_sources(mode)
    assert ask_guard(other, "countersign_agreement") == guard.HISTORY


@pytest.mark.django_db
def test_9kg1111_an_unresolvable_provider_binding_still_waits(mode):
    # A native case with no agreement to dispatch binds no provider scope; nothing attests it.
    app = native(stage="agreements")
    assert "provider" not in guard.obligation_scope(
        app,
        "create_agreement",
        input_ref="missing",
        aliases={app.email_key},
        action_id=None,
    )
    assert ask_guard(app, "create_agreement", input_ref="missing") == guard.HISTORY


@pytest.mark.django_db
def test_9kg1111_the_operators_immediate_hold_fences_the_mode_and_an_untrusted_directory_too(
    mode, monkeypatch, tmp_path
):
    directory = tmp_path / "receipts"
    directory.mkdir(mode=0o700)
    monkeypatch.setattr(guard, "DIRECTORY", directory)
    monkeypatch.setattr(guard, "TRUSTED_UID", os.getuid())
    app = native()
    assert ask_guard(app, "send_verification") == ""
    (directory / "IMMEDIATE_HOLD").write_text("")
    assert ask_guard(app, "send_verification") == guard.INVALID
    assert ask_guard(app, "reminder") == guard.INVALID
    assert guard.invitation_problem("held.invitee@example.test", None) == guard.INVALID
    (directory / "IMMEDIATE_HOLD").unlink()
    directory.chmod(0o777)  # cannot say there is no hold
    assert ask_guard(app, "send_verification") == guard.INVALID


@pytest.mark.django_db
def test_9kg1111_the_operator_hold_and_a_case_end_beat_a_wait_a_staff_intent_would_tolerate(
    mode, monkeypatch, tmp_path
):
    """`staff_intent` turns a wait (HISTORY) into success, so a refusal must come before any wait."""
    app = native(stage="agreements")
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic",
        actor_ref="synthetic",
    )
    # The held scope waits, and the staff intent is recorded as before.
    assert ask_guard(app, "countersign_agreement") == guard.HISTORY
    assert ask_guard(app, "countersign_agreement", staff_intent=True) == ""
    directory = tmp_path / "receipts"
    directory.mkdir(mode=0o700)
    monkeypatch.setattr(guard, "DIRECTORY", directory)
    monkeypatch.setattr(guard, "TRUSTED_UID", os.getuid())
    (directory / "IMMEDIATE_HOLD").write_text("")
    assert ask_guard(app, "countersign_agreement") == guard.INVALID
    assert ask_guard(app, "countersign_agreement", staff_intent=True) == guard.INVALID
    # A withdrawn case is refused, not made to wait, hold or no hold.
    Application.objects.filter(pk=app.pk).update(stage="withdrawn")
    app.refresh_from_db()
    assert ask_guard(app, "countersign_agreement") == guard.CASE_ENDED
    assert (
        ask_guard(app, "countersign_agreement", staff_intent=True) == guard.CASE_ENDED
    )


@pytest.mark.django_db
def test_9kg1111_a_prior_mailbox_of_the_case_itself_still_refuses_in_the_mode(mode):
    from provisioning.models import AddressReservation, ProvisioningRequest

    app = native(stage="provisioning")
    reservation = AddressReservation.objects.create(
        application=app,
        local_part="synthetic.native",
        domain="example.test",
        basis="naming_rule",
    )
    request = ProvisioningRequest.objects.create(
        application=app,
        reservation=reservation,
        method="api",
        quota_mb=1,
        send_limit=1,
        prerequisite_digest="0" * 64,
        status="active",
        approved_by="user:synthetic",
        approved_at=django_timezone.now(),
    )
    assert request.pk
    assert ask_guard(app, "send_verification") == "onboarding_prior_mailbox"
    assert ask_guard(app, "reminder") == "onboarding_prior_mailbox"


# --- the case-level facts the seven-source observer also enforces ---------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("effect", ["send_verification", "question", "reminder"])
def test_9kg1111_a_repeat_submission_is_prior_participation(mode, effect):
    app = native()
    assert ask_guard(app, effect) == ""
    ApplicationEvent.objects.create(
        application=app,
        kind="repeat_submission",
        actor_type="system",
        actor_ref="synthetic",
        data={},
    )
    assert ask_guard(app, effect) == guard.PRIOR_PARTICIPATION
    seven_sources(mode)
    assert ask_guard(app, effect) == guard.HISTORY


@pytest.mark.parametrize("state", ["pending", "conflict"])
def test_9kg1111_another_cases_address_change_on_this_address_is_an_identity_conflict_in_any_state(
    mode, uncommitted, state
):
    mine = native("native.person@example.test")
    other = native("other.person@example.test")
    assert ask_guard(mine, "send_verification") == ""
    AddressChange.objects.create(
        application=other,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address=mine.email.upper(),  # compared without case
        state=state,
        expires_at=django_timezone.now(),
    )
    assert ask_guard(mine, "send_verification") == guard.AMBIGUOUS
    assert ask_guard(mine, "reminder") == guard.AMBIGUOUS


def test_9kg1111_the_cases_own_pending_address_change_waits_in_the_mode(
    mode, uncommitted
):
    app = native()
    assert ask_guard(app, "send_verification") == ""
    AddressChange.objects.create(
        application=app,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address="elsewhere.person@example.test",
        state="pending",
        expires_at=django_timezone.now(),
    )
    assert ask_guard(app, "send_verification") == guard.HISTORY
    assert ask_guard(app, "reminder") == guard.HISTORY


@pytest.mark.django_db
def test_9kg1111_a_paused_case_and_a_hard_bounce_wait_in_the_mode(mode):
    paused, bounced = (
        native("paused.person@example.test"),
        native("bounced.person@example.test"),
    )
    for app in (paused, bounced):
        assert ask_guard(app, "send_verification") == ""
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=paused.public_ref,
        reason="synthetic",
        actor_ref="synthetic",
    )
    open_item("hard_bounce", "synthetic-bounce", application=bounced)
    for app in (paused, bounced):
        assert ask_guard(app, "send_verification") == guard.HISTORY
        assert ask_guard(app, "reminder") == guard.HISTORY
    seven_sources(mode)
    assert ask_guard(paused, "send_verification") == guard.HISTORY


@pytest.mark.django_db
def test_9kg1111_an_open_staff_item_holds_the_first_question_only(mode):
    app = native()
    assert ask_guard(app, "question") == ""
    open_item("identity_conflict", "synthetic-conflict", application=app)
    # As onboarding_question's evidence does: any open item that holds a step (`staff_items.holding_items`).
    assert ask_guard(app, "question") == guard.HISTORY


@pytest.mark.django_db
def test_bbl25_1_our_own_bookkeeping_holds_no_step_and_a_note_about_the_person_still_does(
    mode,
):
    from correspondence.staff_items import HOLDS_A_STEP, INTERNAL_ONLY
    from workflow import onboarding_continuation, onboarding_nda

    def held(app):
        return (
            ask_guard(app, "question") == guard.HISTORY,
            onboarding_nda.protected(app),
            onboarding_continuation._held(app),
        )

    app = native()
    assert HOLDS_A_STEP < INTERNAL_ONLY
    for reason in sorted(INTERNAL_ONLY - HOLDS_A_STEP):
        open_item(reason, "synthetic-internal", application=app)
        assert held(app) == (False, False, False), reason
    for email, reason, cause in (
        ("paused.person@example.test", "collector_stale", ledger.TRANSIENT),
        ("bounced.person@example.test", "twenty_ambiguous_match", ledger.TRANSIENT),
        (
            "both.causes@example.test",
            "twenty_person_linked_elsewhere",
            ledger.TRANSIENT,
        ),
        ("internal.only@example.test", "synthetic_review", ledger.CONDITION),
    ):
        other = native(email)
        assert held(other) == (False, False, False)
        open_item(reason, "synthetic-hold", application=other)
        assert held(other) == (True, True, True), reason
        # An item of ours is no owner of the wait: it ends at the limit, and a person gets the case.
        assert guard.wait_cause(other, "question") == cause, reason


@pytest.mark.django_db
@pytest.mark.parametrize("stage", ["declined", "lapsed", "on_hold"])
def test_9kg1111_a_declined_lapsed_or_held_case_takes_only_its_own_closing_notice(
    mode, stage
):
    # A decided or lapsed stage cannot be written without its record, so the stage is handed to the guard as the
    # dispatch sites hand it, on a stored case.
    app = native()
    app.stage = stage
    stopped = guard.CASE_ENDED if stage != "on_hold" else guard.HISTORY
    for effect in ("question", "run_assessment", "reminder", "countersign_agreement"):
        assert ask_guard(app, effect) == stopped, effect
    notice = guard.CLOSING_NOTICE[Stage(stage)]
    assert ask_guard(app, notice) == ""
    for other in set(guard.CLOSING_NOTICE.values()) - {notice}:
        # Another stage's notice: moot where the case ended, never sent, and not a wait either.
        assert ask_guard(app, other) == (
            guard.CASE_ENDED if stage != "on_hold" else guard.NOTICE_STAGE_MOVED
        ), other
    seven_sources(mode)
    assert ask_guard(app, notice) == guard.HISTORY


@pytest.mark.django_db
@pytest.mark.parametrize(
    "notice, own",
    [("lapse_note", "lapsed"), ("decline", "declined"), ("hold_notice", "on_hold")],
)
def test_9kg1111_a_closing_notice_is_sent_only_while_its_own_stage_stands(
    mode, notice, own
):
    app = native()
    app.stage = own
    assert ask_guard(app, notice) == ""
    # The case was reopened or moved on after the notice was queued: it must not go out, and it is not a wait.
    for moved in (
        "awaiting_answers",
        "agreements",
        "admitted",
        "provisioning",
    ):
        app.stage = moved
        assert ask_guard(app, notice) == guard.NOTICE_STAGE_MOVED, moved
    seven_sources(mode)
    app.stage = "awaiting_answers"
    assert ask_guard(app, notice) == guard.HISTORY  # the default is unchanged


def test_9kg1111_an_address_change_to_an_invitees_address_is_prior_participation_in_any_state(
    mode, uncommitted
):
    owner = native("owner.person@example.test")
    assert guard.invitation_problem("fresh.invitee@example.test", None) == ""
    AddressChange.objects.create(
        application=owner,
        held_message_id=DANGLING,
        verified_request_id=DANGLING,
        new_address_challenge_id=DANGLING,
        new_address="Fresh.Invitee@example.test",
        state="pending",
        expires_at=django_timezone.now(),
    )
    assert (
        guard.invitation_problem("fresh.invitee@example.test", None)
        == "onboarding_prior_application"
    )


# --- invitations ---------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_9kg1111_an_invitee_passes_on_the_local_checks_in_the_mode_and_waits_without_it(
    mode,
):
    mail = SimpleNamespace(
        template=SimpleNamespace(sha256="a" * 64),
        notice=SimpleNamespace(sha256="b" * 64),
    )
    assert guard.invitation_problem("new.invitee@example.test", mail) == ""
    # A key V2 already knows is still a prior application.
    native("known.invitee@example.test")
    assert (
        guard.invitation_problem("known.invitee@example.test", mail)
        == "onboarding_prior_application"
    )
    seven_sources(mode)
    assert guard.invitation_problem("new.invitee@example.test", mail) == guard.HISTORY


# --- expiry and reversion ------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_9kg1111_the_mode_ends_with_its_last_day_and_the_guard_reverts_to_seven_sources(
    mode, clock
):
    app = native()
    clock.at = datetime(2027, 1, 15, 23, 59, 59, tzinfo=utc_zone.utc)
    assert ask_guard(app, "send_verification") == ""  # still the last day (UTC)
    clock.at = datetime(2027, 1, 16, 0, 0, 0, tzinfo=utc_zone.utc)
    assert ask_guard(app, "send_verification") == guard.HISTORY
    assert ask_guard(app, "reminder") == guard.HISTORY
    mail = SimpleNamespace(
        template=SimpleNamespace(sha256="a" * 64),
        notice=SimpleNamespace(sha256="b" * 64),
    )
    assert guard.invitation_problem("late.invitee@example.test", mail) == guard.HISTORY


@pytest.mark.django_db
@pytest.mark.parametrize(
    "until, ref",
    [
        ("2027-04-01", REF),  # after the owner's outside date
        ("", REF),
        ("next week", REF),
        ("2027-02-30", REF),
        ("2027-01-15", ""),
        ("2027-01-15", "x"),
    ],
)
def test_9kg1111_an_unusable_date_or_reference_is_not_the_mode(mode, until, ref):
    mode.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = until
    mode.CATALYST_ONBOARDING_HISTORY_MODE_REF = ref
    assert ask_guard(native(), "send_verification") == guard.HISTORY


def test_9kg1111_the_helper_is_true_only_for_a_complete_mode_inside_its_dates():
    full = SimpleNamespace(
        CATALYST_ONBOARDING_HISTORY_MODE="v2_records",
        CATALYST_ONBOARDING_HISTORY_MODE_UNTIL="2027-01-15",
        CATALYST_ONBOARDING_HISTORY_MODE_REF=REF,
    )
    assert guards.V2_RECORDS_LATEST == date(2027, 3, 31)
    assert guards.v2_records_in_force(full, NOON)
    assert not guards.v2_records_in_force(
        SimpleNamespace(
            **{**vars(full), "CATALYST_ONBOARDING_HISTORY_MODE": "seven_sources"}
        ),
        NOON,
    )
    assert not guards.v2_records_in_force(SimpleNamespace(), NOON)
    # The date is read in UTC: late on the last day in a zone ahead of UTC is already the day after.
    late = datetime(2027, 1, 15, 23, 0, tzinfo=utc_zone.utc)
    assert guards.v2_records_in_force(full, late)
    assert not guards.v2_records_in_force(
        full, datetime(2027, 1, 16, 0, 0, tzinfo=utc_zone.utc)
    )


# --- the start-up refusals ------------------------------------------------------------------------------------------


def configured(**values):
    return SimpleNamespace(
        CATALYST_ONBOARDING_HISTORY_MODE=values.pop("mode", "v2_records"),
        CATALYST_ONBOARDING_HISTORY_MODE_UNTIL=values.pop("until", "2027-01-15"),
        CATALYST_ONBOARDING_HISTORY_MODE_REF=values.pop("ref", REF),
    )


def test_9kg1111_start_up_accepts_the_default_and_a_complete_mode_and_a_lapsed_one():
    assert guards.history_mode_problems(SimpleNamespace(), {}) == []
    assert (
        guards.history_mode_problems(
            configured(mode="seven_sources", until="", ref=""), {}
        )
        == []
    )
    assert guards.history_mode_problems(configured(), {}) == []
    assert guards.history_mode_problems(configured(until="2027-03-31"), {}) == []
    assert (
        guards.history_mode_problems(configured(until="2026-01-01"), {}) == []
    )  # lapsed, not a refusal


@pytest.mark.parametrize(
    "values, fragment",
    [
        ({"mode": "records"}, "CATALYST_ONBOARDING_HISTORY_MODE must be"),
        ({"mode": ""}, "CATALYST_ONBOARDING_HISTORY_MODE must be"),
        ({"until": ""}, "CATALYST_ONBOARDING_HISTORY_MODE_UNTIL must be a YYYY-MM-DD"),
        (
            {"until": "15/01/2027"},
            "CATALYST_ONBOARDING_HISTORY_MODE_UNTIL must be a YYYY-MM-DD",
        ),
        ({"until": "2027-04-01"}, "may not be later than 2027-03-31"),
        ({"until": "2028-06-01"}, "may not be later than 2027-03-31"),
        ({"ref": ""}, "CATALYST_ONBOARDING_HISTORY_MODE_REF must name"),
        ({"ref": "has spaces and ;"}, "CATALYST_ONBOARDING_HISTORY_MODE_REF must name"),
    ],
)
def test_9kg1111_start_up_refuses_an_unknown_mode_a_bad_date_and_a_missing_reference(
    values, fragment
):
    (problem,) = guards.history_mode_problems(configured(**values), {})
    assert fragment in problem


def test_9kg1111_start_up_refuses_the_mode_from_the_environment_and_all_problems_includes_it():
    environ = {name: "x" for name in guards.HISTORY_MODE_FIXED}
    problems = guards.history_mode_problems(configured(mode="seven_sources"), environ)
    assert len(problems) == 3 and all("environment" in p for p in problems)
    assert "CATALYST_ONBOARDING_HISTORY_MODE must be" in " ".join(
        guards.history_mode_problems(configured(mode="loose"), {})
    )


def test_9kg1111_the_three_values_reach_production_only_through_the_parity_profile():
    from config import parity

    assert {
        "ONBOARDING_HISTORY_MODE",
        "ONBOARDING_HISTORY_MODE_UNTIL",
        "ONBOARDING_HISTORY_MODE_REF",
    } <= parity.STRINGS


# --- health --------------------------------------------------------------------------------------------------------


def health_of(settings, until, now=NOON, mode_name="v2_records", ref=REF):
    settings.CATALYST_ONBOARDING_HISTORY_MODE = mode_name
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = until
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = ref
    return system_health.onboarding_mode_health(now)


def test_9kg1111_health_reports_the_mode_and_pages_a_week_before_the_last_day(settings):
    default = system_health.onboarding_mode_health(NOON)
    assert default == {
        "mode": "seven_sources",
        "until": "",
        "in_force": False,
        "days_remaining": None,
        "ref_set": False,
        "anomalies": [],
    }
    # Plenty of time left: reported, quiet.
    long = health_of(settings, "2027-01-15")
    assert (long["in_force"], long["days_remaining"], long["anomalies"]) == (
        True,
        26,
        [],
    )
    assert long["ref_set"] is True and REF not in json.dumps(long)
    # Seven days or fewer (here three) pages.
    soon = health_of(settings, "2026-12-23")
    assert (soon["days_remaining"], soon["anomalies"]) == (
        3,
        ["onboarding_history_mode_expiring"],
    )
    assert health_of(settings, "2026-12-27")["anomalies"] == [
        "onboarding_history_mode_expiring"
    ]
    assert health_of(settings, "2026-12-28")["anomalies"] == []  # eight days
    last = health_of(settings, "2026-12-20")
    assert (last["in_force"], last["days_remaining"]) == (True, 0)
    assert last["anomalies"] == ["onboarding_history_mode_expiring"]


def test_9kg1111_health_is_loud_when_the_mode_has_lapsed_or_cannot_be_in_force(
    settings,
):
    lapsed = health_of(settings, "2026-12-19")
    assert (lapsed["in_force"], lapsed["days_remaining"]) == (False, None)
    assert lapsed["anomalies"] == ["onboarding_history_mode_expired"]
    assert health_of(settings, "2027-04-30")["anomalies"] == [
        "onboarding_history_mode_expired"
    ]
    assert health_of(settings, "2027-01-15", ref="")["anomalies"] == [
        "onboarding_history_mode_expired"
    ]
    assert (
        health_of(settings, "2026-12-19", mode_name="seven_sources")["anomalies"] == []
    )


class FrozenZone:
    """Django's `timezone` with the clock held still, for a module that reads it for much else."""

    def __init__(self, at):
        self.at = at

    def now(self):
        return self.at

    def __getattr__(self, name):
        return getattr(django_timezone, name)


@pytest.mark.django_db
def test_9kg1111_the_catalyst_health_command_exits_one_with_the_expiring_and_the_lapsed_anomaly(
    settings, monkeypatch
):
    from io import StringIO

    from django.core.management import call_command

    monkeypatch.setattr(system_health, "timezone", FrozenZone(NOON))
    assert system_health.report()["onboarding_mode"]["anomalies"] == []

    def run():
        out = StringIO()
        with pytest.raises(SystemExit) as exit:
            call_command("catalyst_health", stdout=out)
        return exit.value.code, json.loads(out.getvalue())

    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = REF
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2026-12-23"
    code, report = run()
    assert code == 1
    assert "onboarding_mode.onboarding_history_mode_expiring" in report["anomalies"]
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2026-12-19"
    code, report = run()
    assert code == 1
    assert "onboarding_mode.onboarding_history_mode_expired" in report["anomalies"]


# --- the people the mode must not clear: members, imported cases, prior mailboxes (committed, owner records) ----------


def owner_insert(env, statement, *args):
    env.committed.connect("owner", autocommit=True).execute(statement, list(args))


def imported(env, app, table, v1_id="fixture"):
    owner_insert(
        env,
        """INSERT INTO firstgen_importedrecord
        (v1_table, v1_id, kind, message_id, target, data, run_ref, application_id)
        VALUES (%s, %s, 'synthetic', '', '', '{}', %s, %s)""",
        table,
        v1_id,
        app.public_ref,
        app.pk,
    )


def test_9kg1111_an_existing_member_is_held_in_the_mode_even_when_only_the_nda_is_on_file(
    ready, mode, settings
):
    from tests.support import on_file

    app = ready.app
    assert ask_guard(app, "question") == ""
    on_file(app.email, "--nda", "Synthetic NDA label")
    # Without the mode the guard asks only for the receipt of a case an NDA alone is on file for; in the mode that
    # agreement shows the person took part before.
    seven_sources(settings)
    assert ask_guard(app, "question") == guard.HISTORY
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    assert ask_guard(app, "question") == "onboarding_existing_member"
    assert ask_guard(app, "reminder") == "onboarding_existing_member"
    # The user agreement is refused in both, as it always was.
    on_file(
        app.email,
        "--nda",
        "Synthetic NDA label",
        "--user-agreement",
        "Synthetic UA label",
        "--correct",
    )
    assert ask_guard(app, "question") == "onboarding_existing_member"
    seven_sources(settings)
    assert ask_guard(app, "question") == "onboarding_existing_member"


def test_9kg1111_an_imported_case_keeps_the_receipt_and_a_prior_mailbox_owner_is_refused(
    ready, mode
):
    app = ready.app
    assert guard.v2_native(app) and ask_guard(app, "question") == ""
    imported(ready, app, "onboarding_case")
    assert not guard.v2_native(app)
    # The first-generation record needs the independent receipt: none exists, so the case waits.
    for effect in ("send_verification", "question", "reminder", "run_assessment"):
        assert ask_guard(app, effect) == guard.HISTORY
    # A first-generation mailbox is a previous owner reapplying: refused before the receipt is asked.
    imported(ready, app, "mailbox_account")
    assert ask_guard(app, "question") == "onboarding_prior_mailbox"


def test_9kg1111_a_first_generation_case_row_alone_also_makes_a_case_imported(
    ready, mode
):
    app = ready.app
    owner_insert(
        ready,
        """INSERT INTO firstgen_importedcase
        (application_id, v1_case_id, reference, v1_state, v1_resume_state, v1_cohort, v1_created_at,
         v1_state_changed_at, mapped_stage, crm_person_id, crm_note_id, findings, run_ref)
        VALUES (%s, 'SYNTHETICCASE0000000000001', 'CAT-SYNT-0001', 'contact_verified', '', '', now(), now(),
                'contact_verified', '', '', '[]', %s)""",
        app.pk,
        app.public_ref,
    )
    assert not guard.v2_native(app)
    assert ask_guard(app, "question") == guard.HISTORY


RESTORE_HOLD_ROW = (
    "INSERT INTO workflow_automationpause (subject_type, subject_id, reason, actor_ref, created_at)"
    " VALUES ('system', '00000000-0000-0000-0000-00000000aaaa', 'synthetic restore hold', 'synthetic', now())"
)


def test_9kg1111_a_superseded_agreement_record_is_still_prior_participation(
    ready, mode
):
    from tests.support import on_file

    app = ready.app
    assert ask_guard(app, "question") == ""
    on_file(app.email, "--nda", "Synthetic NDA label")
    # The owner's correction supersedes the live row; with no live row left the older one is still on file.
    owner_insert(
        ready,
        "UPDATE applications_memberagreementonfile SET superseded_at = now() WHERE email_key = %s",
        app.email_key,
    )
    assert ask_guard(app, "question") == "onboarding_existing_member"
    assert ask_guard(app, "reminder") == "onboarding_existing_member"


def test_9kg1111_the_restore_hold_stops_every_native_effect_in_the_mode(ready, mode):
    app = ready.app
    assert ask_guard(app, "question") == ""
    owner_insert(ready, RESTORE_HOLD_ROW)
    for effect in (
        "question",
        "reminder",
        "send_verification",
        "countersign_agreement",
    ):
        assert ask_guard(app, effect) == guard.HISTORY, effect


# --- staff-approved service replies --------------------------------------------------------------------------------


def service_reply(ready):
    from correspondence import staff_actions

    draft = staff_actions.preview_staff_message(
        ready.app.pk,
        ready.operator,
        "About your application",
        "A synthetic staff reply.",
    )
    message = staff_actions.confirm_staff_message(
        draft.pk, draft.content_sha256, ready.operator
    )
    action = PendingAction.objects.get(
        kind="send_staff_message", input_ref=str(message.send_ref)
    )
    return message, dict(
        input_ref=message.send_ref, claim=action, service_digest=message.content_sha256
    )


def test_9kg1111_a_staff_approved_reply_to_a_member_goes_in_the_mode_and_is_held_without_it(
    ready, mode, settings
):
    from tests.support import on_file

    message, ask = service_reply(ready)
    app = ready.app
    # A pre-NDA applicant and a member are both served in the mode ...
    assert guard.problem(app, "staff_message", **ask) == ""
    on_file(app.email, "--user-agreement", "Synthetic prior membership")
    assert guard.problem(app, "staff_message", **ask) == ""
    imported(ready, app, "mailbox_account")  # ... imported or not
    assert guard.problem(app, "staff_message", **ask) == ""
    # A message that is not the approved one, or not the exact content, is never a service reply.
    wrong = {**ask, "service_digest": "0" * 64}
    assert guard.problem(app, "staff_message", **wrong) != ""
    # Without the mode a member's reply is the named held effect, as before.
    seven_sources(settings)
    assert guard.problem(app, "staff_message", **ask) == guard.MEMBER_SERVICE_HELD
    assert message.pk


def test_9kg1111_the_immediate_hold_still_fences_a_service_reply_in_the_mode(
    ready, mode, monkeypatch, tmp_path
):
    _, ask = service_reply(ready)
    directory = tmp_path / "receipts"
    directory.mkdir(mode=0o700)
    monkeypatch.setattr(guard, "DIRECTORY", directory)
    monkeypatch.setattr(guard, "TRUSTED_UID", os.getuid())
    assert guard.problem(ready.app, "staff_message", **ask) == ""
    (directory / "IMMEDIATE_HOLD").write_text("")
    assert guard.problem(ready.app, "staff_message", **ask) == guard.INVALID


def test_9kg1111_a_staff_reply_does_not_reach_a_withdrawn_case_or_pass_the_restore_hold_but_a_pause_does_not_hold_it(
    ready, mode
):
    message, ask_ = service_reply(ready)
    app = ready.app
    assert guard.problem(app, "staff_message", **ask_) == ""
    # An application pause holds automated work, not a human-approved send (correspondence.outbound).
    owner_insert(
        ready,
        "INSERT INTO workflow_automationpause (subject_type, subject_id, reason, actor_ref, created_at)"
        " VALUES ('application', %s, 'synthetic', 'synthetic', now())",
        app.public_ref,
    )
    assert guard.problem(app, "staff_message", **ask_) == ""
    assert ask_guard(app, "reminder") == guard.HISTORY
    owner_insert(ready, RESTORE_HOLD_ROW)
    assert guard.problem(app, "staff_message", **ask_) == guard.HISTORY
    owner_insert(
        ready,
        "DELETE FROM workflow_automationpause WHERE reason = 'synthetic restore hold'",
    )
    # The applicant withdrew: the reply is not sent, member or not.
    Application.objects.filter(pk=app.pk).update(stage="withdrawn")
    app.refresh_from_db()
    assert guard.problem(app, "staff_message", **ask_) == guard.CASE_ENDED


# --- the worker: a real dispatch, a retry, and the default ---------------------------------------------------------


def test_9kg1111_a_retried_question_is_suppressed_by_the_dispatch_site_not_by_the_guard(
    ready, mode
):
    question, message = ask(ready)
    [action] = sends(message)
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("done", "")
    assert len(ready.server.messages) == 1
    # The guard knows nothing of a duplicate: asked again for the same obligation it clears ...
    assert ask_guard(ready.app, "question", input_ref=message.send_ref) == ""
    # ... so a queued retry of the delivered row is stopped by the send's own checks, and nothing more goes out.
    PendingAction.objects.filter(pk=action.pk).update(status="queued", last_error="")
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("cancelled", "message_not_active")
    assert len(ready.server.messages) == 1
    assert len(attempts(message)) == 1


def test_9kg1111_without_the_mode_the_same_question_waits_and_sends_nothing(
    ready, mode, settings
):
    seven_sources(settings)
    _, message = ask(ready)
    [action] = sends(message)
    run_worker()
    action.refresh_from_db()
    # No receipt directory exists in this estate (as in the first release), so nothing can publish one: held at the
    # first look, not waited on (owner decision 2026-12-18).
    assert (action.status, action.last_error) == (
        "held",
        ledger.SOURCE_UNAVAILABLE,
    )
    assert ready.server.messages == []


PROVIDER_STEPS = (
    "issue_nda",
    "create_agreement",
    "distribute_agreement",
    "send_signing_link",
)


def admitted_for_the_first_nda(otp, settings, monkeypatch):
    """A native admitted case with the service sending its own signing link, activated and not yet issued."""
    from agreements import signing_mail
    from correspondence.models import MessageTemplate, MessageTemplateVersion
    from tests.test_agreements import activate as activate_nda, admitted
    from tests.test_countersign_release import COMPANY, PDF, company_templates
    from tests.test_intake_notice import real_version
    from tests.test_onboarding_sources import TENANT
    from workflow import onboarding_nda

    settings.CATALYST_AGREEMENT_DISTRIBUTION = "service"
    settings.CATALYST_AGREEMENT_SIGNING_BASE_URL = "https://sign.example.test"
    settings.CATALYST_AGREEMENT_COMPANY_EMAIL = COMPANY
    settings.CATALYST_AGREEMENT_COMPANY_NAME = "Synthetic Company"
    settings.CATALYST_AGREEMENT_COMPANY_ROLE = "SIGNER"
    settings.CATALYST_AGREEMENT_TENANT_SHA256 = TENANT
    settings.CATALYST_AGREEMENT_WRITER_SHA256 = onboarding_nda.writer_tag(TENANT)
    company_templates(otp, "SIGNER")
    otp.fake.download = (200, "application/pdf", PDF)
    signing_mail.SEED.create_templates(MessageTemplate, MessageTemplateVersion)
    real_version(
        otp.committed,
        "agreement_link_nda",
        2,
        "Hello $display_name, please sign at $link.",
    )
    app = admitted(otp, monkeypatch)
    activate_nda()
    return app


def run_guarded(app, *steps):
    """Each step's row clears the guard on V2's records and is run once by its real handler."""
    for kind in steps:
        row = PendingAction.objects.get(kind=kind, subject_id=app.public_ref)
        assert guard.problem(app, kind, input_ref=row.input_ref, claim=row) == "", (
            kind
        )  # V2's records, no receipt
        assert ledger.run_one({kind: ledger.handlers()[kind]})
        row.refresh_from_db()
        assert (row.status, row.attempts) == ("done", 1), row.last_error


def test_9kg1111_a_retried_provider_step_makes_no_second_envelope_in_the_mode(
    otp, mode, settings, monkeypatch
):
    """The first NDA's provider steps run on V2's records alone; a done row requeued, and a second row for the same
    obligation, are stopped by the dispatch sites (the envelope custodian), not by the guard, which clears them."""
    from tests.test_agreements import nda

    app = admitted_for_the_first_nda(otp, settings, monkeypatch)
    steps = PROVIDER_STEPS
    handlers = {kind: ledger.handlers()[kind] for kind in steps}
    run_guarded(app, *steps)
    assert len(otp.fake.calls("POST", "/envelope/use")) == 1
    assert len(otp.fake.calls("POST", "/envelope/distribute")) == 1
    envelope = nda(app).envelope_id
    # A retry of every done row, and a second row for the same obligation: no second envelope, no second distribution.
    for kind in steps:
        row = PendingAction.objects.get(kind=kind, subject_id=app.public_ref)
        PendingAction.objects.filter(pk=row.pk).update(status="queued", attempts=0)
        twin = PendingAction.objects.get(pk=row.pk)
        twin.pk, twin.id = None, None
        twin.idempotency_key = f"{row.idempotency_key}:twin"
        twin.save()
    for _ in range(8):
        if not ledger.run_one(handlers):
            break
    settled = list(
        PendingAction.objects.filter(kind__in=steps, subject_id=app.public_ref)
        .order_by("id")
        .values_list("kind", "status", "last_error")
    )
    # Each is ended by its own dispatch site (not the guard, which cleared it above): never a second provider call.
    assert settled == [
        ("issue_nda", "held", "stage_not_admitted"),
        ("create_agreement", "done", "not_pending"),
        ("distribute_agreement", "done", "not_pending"),
        ("send_signing_link", "done", "signing_link_already_accepted"),
        ("issue_nda", "held", "stage_not_admitted"),
        ("create_agreement", "done", "not_pending"),
        ("distribute_agreement", "done", "not_pending"),
        ("send_signing_link", "failed", "idempotency_key_does_not_match_the_instance"),
    ]
    assert len(otp.fake.calls("POST", "/envelope/use")) == 1
    assert len(otp.fake.calls("POST", "/envelope/distribute")) == 1
    assert nda(app).envelope_id == envelope


def test_9kg1111_positive_control_a_valid_published_receipt_still_clears_with_the_mode_off(
    p2, reconciled_synthetic_sources, monkeypatch
):
    """The seven-source path is intact: with the mode off a case clears on a receipt published through the real
    reader, and without one it waits (the default test above)."""
    from tests.test_outbound import verified_application

    app = verified_application()
    monkeypatch.setattr(guard, "_isolated_recipient", lambda aliases: False)
    assert guard.problem(app, "question", input_ref="synthetic") == ""


def test_9kg1111_an_invitee_with_a_superseded_agreement_is_prior_participation_and_the_restore_hold_waits(
    ready, mode
):
    from tests.support import on_file
    from tests.test_invitation import invite

    key = "former.member@example.test"
    # An address V2 knows only through an invitation, whose member record the owner later corrected away.
    invite(ready.committed.connect("owner", autocommit=True), key)
    on_file(key, "--nda", "Synthetic NDA label")
    owner_insert(
        ready,
        "UPDATE applications_memberagreementonfile SET superseded_at = now() WHERE email_key = %s",
        key,
    )
    assert guard.invitation_problem(key, None) == "onboarding_prior_application"
    assert guard.invitation_problem("clean.invitee@example.test", None) == ""
    owner_insert(ready, RESTORE_HOLD_ROW)
    assert guard.invitation_problem("clean.invitee@example.test", None) == guard.HISTORY


# --- rows held at the source-wait limit (workflow.release_held) --------------------------------------------------


@pytest.fixture
def release_env(p2, runtime_agent):
    return p2


def test_9kg1111_a_native_row_held_at_the_wait_limit_is_released_once_the_cause_clears(
    release_env, mode
):
    from tests.test_held_release import case, held, run, state

    app = case()
    row = held(app)
    args = ("--action-id", str(row.pk), "--apply", "--approval-ref", "9kg1111-go")
    owner_insert(release_env, RESTORE_HOLD_ROW)  # the cause the row waited for
    assert run(*args)["outcomes"] == {"receipt_still_absent": 1}
    assert state(row) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    owner_insert(
        release_env,
        "DELETE FROM workflow_automationpause WHERE reason = 'synthetic restore hold'",
    )
    # No receipt exists in the mode: the guard's own answer clears it, and the row is only made claimable again.
    assert run(*args)["outcomes"] == {"released": 1}
    assert state(row) == ("queued", "")


def test_9kg1111_an_imported_row_and_an_ended_native_row_are_not_released_in_the_mode(
    release_env, mode
):
    from tests.test_held_release import case, held, run, state

    imported_app = case("imported.person@example.test")
    imported(release_env, imported_app, "onboarding_case")
    ended_app = case("lapsed.person@example.test")
    withdrawn_app = case("withdrawn.person@example.test")
    Application.objects.filter(pk=ended_app.pk).update(stage="lapsed")
    Application.objects.filter(pk=withdrawn_app.pk).update(stage="withdrawn")
    rows = {
        name: held(app)
        for name, app in (
            ("imported", imported_app),
            ("lapsed", ended_app),
            ("withdrawn", withdrawn_app),
        )
    }
    answers = {
        name: run(
            "--action-id", str(row.pk), "--apply", "--approval-ref", "9kg1111-go"
        )["outcomes"]
        for name, row in rows.items()
    }
    assert answers == {
        "imported": {
            "receipt_still_absent": 1
        },  # the receipt is still what an imported case needs
        "lapsed": {"guard_refused:onboarding_case_ended": 1},
        "withdrawn": {"terminal_stage": 1},
    }
    assert all(
        state(row) == ("held", ledger.SOURCE_WAIT_EXCEEDED) for row in rows.values()
    )


# --- the 72-hour history wait is no longer the gate to an exception (owner-2026-12-18-catalyst-remove-72h-history-wait)


def wait_events(app):
    return sorted(
        ApplicationEvent.objects.filter(
            application=app, kind__startswith="source_wait"
        ).values_list("kind", flat=True)
    )


def wait_items(app):
    from correspondence.models import StaffItem

    return sorted(
        StaffItem.objects.filter(
            application=app, reason_code="agent_wait_exceeded", status="open"
        ).values_list("dedupe_key", flat=True)
    )


def receipt_directory(monkeypatch, tmp_path):
    """A receipt directory that exists, so an absent receipt is only late (the lookup itself is the test's to stub)."""
    present = tmp_path / "present"
    present.mkdir(exist_ok=True)
    monkeypatch.setattr(guard, "DIRECTORY", present)


def test_9kg1111_an_eligible_native_applicant_proceeds_at_once_with_no_wait_row(
    ready, mode
):
    _, message = ask(ready)
    [action] = sends(message)
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.source_waits) == ("done", "", 0)
    assert action.source_wait_since is None
    assert len(ready.server.messages) == 1
    assert wait_events(ready.app) == []
    assert not PendingAction.objects.filter(
        status="held", last_error__in=ledger.SOURCE_WAIT_HELD
    ).exists()


def test_9kg1111_a_transient_absence_backs_off_and_recovers_when_the_receipt_appears(
    ready, mode, clock, settings, monkeypatch, tmp_path
):
    from django.db.models.functions import Now

    from tests.held_wait_support import publish

    seven_sources(settings)
    receipt_directory(monkeypatch, tmp_path)
    monkeypatch.setattr(guard, "read_receipt", lambda key: None)
    _, message = ask(ready)
    [action] = sends(message)
    run_worker()
    action.refresh_from_db()
    # The directory is there and the receipt is late: the bounded backoff, one wait, nothing sent, nothing held.
    assert (action.status, action.last_error, action.source_waits) == (
        "queued",
        guard.HISTORY,
        1,
    )
    assert ready.server.messages == []
    assert wait_events(ready.app) == ["source_wait_started"]
    clock.at = (
        django_timezone.now()
    )  # the receipt's own lifetime is judged on the real clock
    publish(monkeypatch, action)
    PendingAction.objects.filter(pk=action.pk).update(due_at=Now())
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.source_waits) == ("done", "", 0)
    assert len(ready.server.messages) == 1
    assert len(attempts(message)) == 1


def test_9kg1111_an_unavailable_receipt_source_is_held_and_owned_at_the_first_look_and_resumes_once(
    ready, runtime_agent, mode, clock, settings, monkeypatch
):
    from tests.held_wait_support import publish
    from tests.test_held_release import sweep

    seven_sources(
        settings
    )  # the mode directory is absent: nothing can publish a receipt
    _, message = ask(ready)
    [action] = sends(message)
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.attempts) == (
        "held",
        ledger.SOURCE_UNAVAILABLE,
        0,
    )
    assert wait_events(ready.app) == ["source_wait_source_unavailable"]
    assert ready.server.messages == []
    # No clock moved: the case is already owned, by Bob's item and by the owner's, with the specific action to take.
    sweep()
    ref = ready.app.public_ref
    assert wait_items(ready.app) == [f"held_wait:{ref}", f"held_wait_escalated:{ref}"]
    event = ApplicationEvent.objects.get(
        application=ready.app, kind="needs_staff_attention"
    )
    assert event.data["facts"]["classification"] == "ledger_source_unavailable"
    assert event.data["facts"]["refusal"] == "history_source_unavailable"
    assert "publish the history receipt" in event.data["recommendation"]
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_UNAVAILABLE)
    # Elapsed time and a missing record never release it: more sweeps and workers change nothing.
    sweep()
    run_worker()
    action.refresh_from_db()
    assert (action.status, ready.server.messages) == ("held", [])
    # A receipt for this row's own scope releases it, and the resumed row sends exactly once.
    clock.at = django_timezone.now()
    publish(monkeypatch, action)
    sweep()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("queued", "")
    run_worker()
    sweep()
    run_worker()
    action.refresh_from_db()
    assert action.status == "done"
    assert (
        len(ready.server.messages) == 1
    )  # one message across hold, release and resume
    assert len(attempts(message)) == 1
    assert (
        wait_items(ready.app) == []
    )  # the exception closes itself with the last held row


def test_9kg1111_a_condition_wait_never_takes_the_limit_and_resumes_when_the_condition_clears(
    ready, mode
):
    from correspondence.models import StaffItem
    from django.db.models.functions import Now

    _, message = ask(ready)
    [action] = sends(message)
    item = open_item("synthetic_review", "synthetic-condition", application=ready.app)
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.source_waits) == (
        "queued",
        guard.HISTORY,
        1,
    )
    # Far past the limit, still only waiting: the open item is the owner of this wait.
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=Now() - timedelta(hours=100), due_at=Now()
    )
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.source_waits) == (
        "queued",
        guard.HISTORY,
        2,
    )
    assert "source_wait_limit_reached" not in wait_events(ready.app)
    assert ready.server.messages == []
    StaffItem.objects.filter(pk=item.pk).update(status="resolved")
    PendingAction.objects.filter(pk=action.pk).update(due_at=Now())
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.source_waits) == ("done", "", 0)
    assert len(ready.server.messages) == 1
    assert len(attempts(message)) == 1


def test_9kg1111_a_previously_held_native_row_resumes_through_bobs_sweep_and_sends_once(
    ready, runtime_agent, mode
):
    from django.db.models.functions import Now

    from tests.test_held_release import sweep

    _, message = ask(ready)
    [action] = sends(message)
    # As the ledger left it at the old limit, before this change.
    PendingAction.objects.filter(pk=action.pk).update(
        status="held",
        last_error=ledger.SOURCE_WAIT_EXCEEDED,
        source_waits=9,
        source_wait_since=Now() - timedelta(hours=80),
    )
    sweep()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.source_waits) == ("queued", "", 0)
    run_worker()
    sweep()
    run_worker()
    action.refresh_from_db()
    assert action.status == "done"
    assert len(ready.server.messages) == 1
    assert len(attempts(message)) == 1


def held_question(ready):
    _, message = ask(ready)
    [action] = sends(message)
    PendingAction.objects.filter(pk=action.pk).update(
        status="held", last_error=ledger.SOURCE_WAIT_EXCEEDED, source_waits=9
    )
    return message, action


def test_9kg1111_an_unresolved_identity_conflict_is_never_resumed(
    ready, runtime_agent, mode
):
    from tests.test_held_release import sweep

    message, action = held_question(ready)
    # The same address already has a case that ended: an unresolved identity conflict for the guard, and nothing else.
    other = native("conflict.person@example.test")
    Application.objects.filter(pk=other.pk).update(stage="withdrawn")
    owner_insert(
        ready,
        "UPDATE applications_application SET email_key = %s WHERE id = %s",
        ready.app.email_key,
        other.pk,
    )
    assert (
        ask_guard(ready.app, "question", input_ref=message.send_ref) == guard.AMBIGUOUS
    )
    sweep()
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    assert ready.server.messages == []
    assert not ApplicationEvent.objects.filter(
        application=ready.app, kind="source_wait_released"
    ).exists()


def test_9kg1111_a_withdrawn_case_is_never_resumed(ready, runtime_agent, mode):
    from tests.test_held_release import sweep

    _, action = held_question(ready)
    Application.objects.filter(pk=ready.app.pk).update(stage="withdrawn")
    sweep()
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    assert ready.server.messages == []
    assert not ApplicationEvent.objects.filter(
        application=ready.app, kind="source_wait_released"
    ).exists()


def test_9kg1111_the_sweep_leaves_an_uncertain_row_and_a_running_row_untouched(
    ready, runtime_agent, mode
):
    import uuid

    from django.db.models.functions import Now

    from tests.test_held_release import sweep

    one, other = (
        native("first.person@example.test"),
        native("second.person@example.test"),
    )
    rows = {}
    for app, status in ((one, "uncertain"), (other, "running")):
        rows[status] = PendingAction.objects.create(
            kind="send_verification",
            subject_type="application",
            subject_id=app.public_ref,
            input_ref=f"synthetic-{status}",
            idempotency_key=f"9kg1111:{status}:{uuid.uuid4()}",
        )
    PendingAction.objects.filter(pk=rows["uncertain"].pk).update(
        status="uncertain", last_error="restore_outward_uncertain", completed_at=Now()
    )
    PendingAction.objects.filter(pk=rows["running"].pk).update(
        status="running",
        attempts=1,
        lease_token=uuid.uuid4(),
        lease_expires_at=Now() + timedelta(hours=1),
    )
    before = {
        name: PendingAction.objects.filter(pk=row.pk).values().get()
        for name, row in rows.items()
    }
    sweep()
    after = {
        name: PendingAction.objects.filter(pk=row.pk).values().get()
        for name, row in rows.items()
    }
    for name in rows:
        assert (after[name]["status"], after[name]["last_error"]) == (
            before[name]["status"],
            before[name]["last_error"],
        ), name
        assert after[name]["attempts"] == before[name]["attempts"]
        assert after[name]["updated_at"] == before[name]["updated_at"]
    assert not ApplicationEvent.objects.filter(
        application__in=[one, other], kind__startswith="source_wait"
    ).exists()


@pytest.mark.django_db
def test_9kg1111_a_wait_names_its_cause_from_the_record_that_holds_it(
    mode, settings, monkeypatch, tmp_path
):
    paused, bare = (
        native("cause.paused@example.test"),
        native("cause.bare@example.test"),
    )
    # An owned condition (a pause, an open item, the restore hold, a held stage): CONDITION, never the limit.
    assert (
        guard.wait_cause(bare, "send_verification") == ledger.TRANSIENT
    )  # nothing owns a wait here
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=paused.public_ref,
        reason="synthetic",
        actor_ref="synthetic",
    )
    assert guard.wait_cause(paused, "send_verification") == ledger.CONDITION
    open_item("hard_bounce", "synthetic-cause", application=bare)
    assert guard.wait_cause(bare, "send_verification") == ledger.CONDITION
    # A receipt that is required (imported effect, or the default mode): UNAVAILABLE with no directory, else TRANSIENT.
    assert guard.wait_cause(paused, "historical_member_adoption") == ledger.UNAVAILABLE
    seven_sources(settings)
    assert guard.wait_cause(paused, "send_verification") == ledger.UNAVAILABLE
    receipt_directory(monkeypatch, tmp_path)
    assert guard.wait_cause(paused, "send_verification") == ledger.TRANSIENT
    assert guard.wait_cause(None, "send_verification") == ledger.TRANSIENT


@pytest.mark.django_db
def test_9kg1111_an_unowned_cause_makes_the_wait_transient_even_beside_an_owned_one(
    mode, monkeypatch
):
    paused = native("both.causes@example.test", stage="provisioning")
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=paused.public_ref,
        reason="synthetic",
        actor_ref="synthetic",
    )
    open_item("collector_stale", "synthetic-internal", application=paused)
    # A request the case does not have binds no history at all: nothing owns that wait, and the pause beside it does not
    # make it a condition.
    assert (
        guard.wait_cause(paused, "provision_create", input_ref="no-such-request")
        == ledger.TRANSIENT
    )
    # The pause alone, for an effect whose scope resolves, is an owned condition.
    assert guard.wait_cause(paused, "send_verification") == ledger.CONDITION
    # A blocked scope is unowned too, whatever else holds the case.
    monkeypatch.setattr(guard, "obligation_scope", lambda *a, **k: {"blocked": True})
    assert guard.wait_cause(paused, "send_verification") == ledger.TRANSIENT


@pytest.mark.django_db
def test_9kg1111_internal_bookkeeping_alone_is_never_an_owned_condition(mode):
    app = native("internal.only@example.test")
    open_item("collector_stale", "synthetic-internal", application=app)
    assert guard.owned_conditions(app) == []
    assert guard.wait_cause(app, "question") == ledger.TRANSIENT
    open_item("synthetic_review", "synthetic-review", application=app)
    assert guard.owned_conditions(app) == ["open_staff_item"]
    assert guard.wait_cause(app, "question") == ledger.CONDITION


def test_9kg1111_a_staff_reply_waiting_under_the_restore_hold_is_a_condition(
    ready, mode
):
    assert guard.wait_cause(ready.app, "staff_message") == ledger.UNAVAILABLE
    owner_insert(ready, RESTORE_HOLD_ROW)
    assert guard.wait_cause(ready.app, "staff_message") == ledger.CONDITION
    assert guard.wait_cause(ready.app, guard.SERVICE_REPLY) == ledger.CONDITION


def test_9kg1111_a_receipt_mount_fault_is_a_wait_never_a_clearance_or_a_permanent_hold(
    mode, monkeypatch, tmp_path
):
    import errno

    real_open = os.open

    def faulty(code):
        def opener(path, *args, **kwargs):
            if str(path) == str(guard.DIRECTORY):
                raise OSError(code, "synthetic fault")
            return real_open(path, *args, **kwargs)

        return opener

    for code in (errno.EIO, errno.EACCES, errno.ESTALE):
        monkeypatch.setattr(os, "open", faulty(code))
        assert guard.read_receipt("scope") == guard.UNREADABLE
        assert guard.receipt_disposition("scope", "send_verification") == guard.HISTORY
        # The directory exists but cannot be read: a late receipt, so a bounded transient wait.
        assert guard.receipt_source_present()
        assert guard.wait_cause(None, "send_verification") == ledger.TRANSIENT
    # A link or a non-directory where the custodian's directory belongs is forged, not a fault.
    for code in (errno.ELOOP, errno.ENOTDIR):
        monkeypatch.setattr(os, "open", faulty(code))
        assert guard.read_receipt("scope") == guard.INVALID
        assert guard.receipt_disposition("scope", "send_verification") == guard.INVALID
    monkeypatch.undo()
    # Nothing at all (the first release): still absent, still unavailable.
    assert guard.read_receipt("scope") is None
    assert guard.wait_cause(None, "send_verification") == ledger.UNAVAILABLE


@pytest.mark.parametrize(
    ("reason", "named"),
    [
        ("synthetic_review", "open_staff_item"),
        # bbl.25.1: an item of ours that holds a step is no owner, so it goes the same way and is named by its code.
        ("twenty_person_linked_elsewhere", "twenty_person_linked_elsewhere"),
    ],
)
def test_9kg1111_an_unowned_cause_runs_to_the_six_hour_limit_then_bobs_item_then_the_owner_after_an_hour(
    ready, runtime_agent, mode, monkeypatch, reason, named
):
    from correspondence.models import StaffItem
    from django.db.models.functions import Now

    from tests.test_held_release import sweep

    _, message = ask(ready)
    [action] = sends(message)
    item = open_item(reason, "synthetic-owned", application=ready.app)
    if reason == "synthetic_review":
        # An unowned cause beside the owned item (the classifier is tested on real scopes above).
        monkeypatch.setattr(guard, "_unowned_cause", lambda *a, **k: True)
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error, action.source_waits) == (
        "queued",
        guard.HISTORY,
        1,
    )
    assert settings_limit() == 6 * 3600
    PendingAction.objects.filter(pk=action.pk).update(
        source_wait_since=Now() - timedelta(hours=6, seconds=1), due_at=Now()
    )
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("held", ledger.SOURCE_WAIT_EXCEEDED)
    assert "source_wait_limit_reached" in wait_events(ready.app)
    assert ready.server.messages == []
    ref = ready.app.public_ref
    sweep()
    assert wait_items(ready.app) == [
        f"held_wait:{ref}"
    ]  # Bob owns it at once; the owner not yet
    PendingAction.objects.filter(pk=action.pk).update(
        updated_at=Now() - timedelta(seconds=3601)
    )
    sweep()
    assert wait_items(ready.app) == [f"held_wait:{ref}", f"held_wait_escalated:{ref}"]
    event = ApplicationEvent.objects.get(
        application=ready.app, kind="needs_staff_attention"
    )
    assert event.data["facts"]["conditions"] == [named]
    assert "receipt exists" not in event.data["recommendation"]
    assert named in event.data["recommendation"]
    # The condition clears: Bob releases the row, and it sends once.
    StaffItem.objects.filter(pk=item.pk).update(status="resolved")
    sweep()
    run_worker()
    action.refresh_from_db()
    assert action.status == "done"
    assert len(ready.server.messages) == 1
    assert len(attempts(message)) == 1


def settings_limit():
    from django.conf import settings

    return settings.CATALYST_SOURCE_WAIT_LIMIT_SECONDS


# --- the later provider steps V2 itself records (9kg.78.9) ------------------------------------------------------------


def due_and_run(kind, **match):
    PendingAction.objects.filter(kind=kind, status="queued", **match).update(
        due_at=django_timezone.now()
    )
    return ledger.run_one({kind: ledger.handlers()[kind]})


def link_mails_sent(app):
    return OutboundMessage.objects.filter(
        application=app,
        template_key="agreement_link_nda",
        status__in=("accepted", "accepted_by_server"),
    ).count()


def link_row(instance, suffix):
    """A queued link row under the given key suffix: the one the reminder wrote, or one nothing recorded."""
    key = f"send_signing_link:{instance.public_id}:{suffix}"
    row = PendingAction.objects.filter(idempotency_key=key).first()
    return row or PendingAction.objects.create(
        kind="send_signing_link",
        subject_type="application",
        subject_id=instance.application.public_ref,
        input_ref=str(instance.public_id),
        idempotency_key=key,
        max_attempts=3,
    )


def link_answer(app, instance, row):
    return guard.problem(
        app, "send_signing_link", input_ref=str(instance.public_id), claim=row
    )


def reminded(otp, settings, monkeypatch, held=""):
    """The first link sent, or held for the given reason, then the real signing reminder run, so that its copy of the
    link is queued."""
    from tests.test_agreements import nda

    settings.CATALYST_SIGNING_REMINDER_MAX = 1
    settings.CATALYST_SIGNING_REMINDER_BUSINESS_DAYS = 5
    settings.CATALYST_LAPSE_AFTER_BUSINESS_DAYS = 10
    settings.CATALYST_REMINDER_QUIET_START_HOUR = 0
    settings.CATALYST_REMINDER_QUIET_END_HOUR = 0
    app = admitted_for_the_first_nda(otp, settings, monkeypatch)
    run_guarded(app, *(PROVIDER_STEPS[:-1] if held else PROVIDER_STEPS))
    if held:
        first = PendingAction.objects.filter(
            kind="send_signing_link", subject_id=app.public_ref, status="queued"
        )
        assert first.update(status="held", last_error=held) == 1
    assert link_mails_sent(app) == (0 if held else 1)
    assert due_and_run("remind_signing", subject_id=app.public_ref)
    instance = nda(app)
    row = PendingAction.objects.get(
        idempotency_key=f"send_signing_link:{instance.public_id}:1"
    )
    assert row.status == "queued"
    return app, instance, row


def test_9kg789_the_signing_reminders_copy_of_the_link_leaves_once_in_the_mode(
    otp, mode, settings, monkeypatch
):
    app, instance, row = reminded(otp, settings, monkeypatch)
    assert link_answer(app, instance, row) == ""
    assert due_and_run("send_signing_link", pk=row.pk)
    row.refresh_from_db()
    assert (row.status, row.attempts, row.source_waits) == ("done", 1, 0), (
        row.last_error
    )
    assert link_mails_sent(app) == 2
    assert not PendingAction.objects.filter(
        kind="send_signing_link", subject_id=app.public_ref, status="queued"
    ).exists()
    assert len(otp.fake.calls("POST", "/envelope/use")) == 1
    assert len(otp.fake.calls("POST", "/envelope/distribute")) == 1


def test_9kg789_the_reminder_brings_the_link_when_the_first_one_was_held_for_good(
    otp, mode, settings, monkeypatch
):
    """A protective hold was present when the first link was due, and nothing releases a link held for that. The hold is
    gone when the reminder is due, so its copy is the first link the applicant gets."""
    app, instance, row = reminded(
        otp, settings, monkeypatch, held="onboarding_source_evidence_invalid"
    )
    assert link_answer(app, instance, row) == ""
    assert due_and_run("send_signing_link", pk=row.pk)
    row.refresh_from_db()
    assert row.status == "done", row.last_error
    assert link_mails_sent(app) == 1


def test_9kg789_a_reminders_link_the_earlier_image_held_is_freed_by_the_sweep_and_leaves(
    otp, mode, settings, monkeypatch, runtime_agent
):
    """The image before this one knew no reminder: its link waited to the limit and was held."""
    from tests.test_held_release import state, sweep

    app, _, row = reminded(otp, settings, monkeypatch)
    PendingAction.objects.filter(pk=row.pk).update(
        status="held", last_error=ledger.SOURCE_WAIT_EXCEEDED, source_waits=9
    )
    sweep()
    assert state(row) == ("queued", "")
    assert due_and_run("send_signing_link", pk=row.pk)
    assert state(row) == ("done", "")
    assert link_mails_sent(app) == 2


def test_9kg789_the_sweep_frees_a_first_link_while_its_queued_copy_waits_for_it(
    otp, mode, settings, monkeypatch, runtime_agent
):
    """The image before this one queued the reminder's copy while the first link was held. The copy waits for that link,
    so it must not stop the link's release: each would wait for the other, and the closing for both, without end."""
    from tests.test_held_release import state, sweep

    app, instance, copy = reminded(
        otp, settings, monkeypatch, held="onboarding_source_evidence_invalid"
    )
    first = PendingAction.objects.get(
        idempotency_key=f"send_signing_link:{instance.public_id}:0"
    )
    PendingAction.objects.filter(pk=first.pk).update(
        last_error=ledger.SOURCE_WAIT_EXCEEDED, source_waits=9
    )
    assert due_and_run("send_signing_link", pk=copy.pk)
    assert state(copy) == ("queued", "signing_link_pending")
    sweep()
    assert state(first) == ("queued", "")
    assert due_and_run("send_signing_link", pk=first.pk)
    assert state(first) == ("done", "") and link_mails_sent(app) == 1
    assert due_and_run("send_signing_link", pk=copy.pk)
    assert state(copy) == ("queued", "signing_link_recent")
    OutboundMessage.objects.filter(pending_action=first).update(
        sent_at=django_timezone.now() - timedelta(days=8)
    )
    assert due_and_run("send_signing_link", pk=copy.pk)
    assert state(copy) == ("done", "") and link_mails_sent(app) == 2


def test_9kg789_a_later_link_nothing_recorded_or_a_held_case_still_waits(
    otp, mode, settings, monkeypatch, clock
):
    app, instance, row = reminded(otp, settings, monkeypatch)
    assert link_answer(app, instance, row) == ""  # the positive control
    # Above the maximum, whatever the case recorded.
    settings.CATALYST_SIGNING_REMINDER_MAX = 0
    assert link_answer(app, instance, row) == guard.HISTORY
    settings.CATALYST_SIGNING_REMINDER_MAX = 1
    above = link_row(instance, "2")
    ApplicationEvent.objects.create(
        application=app,
        kind="signing_reminder_queued",
        actor_type="system",
        actor_ref="synthetic",
        data={"instance": str(instance.public_id), "n": 2},
    )
    assert link_answer(app, instance, above) == guard.HISTORY
    # Inside the maximum, but no reminder recorded this number.
    settings.CATALYST_SIGNING_REMINDER_MAX = 3
    assert link_answer(app, instance, link_row(instance, "3")) == guard.HISTORY
    # A key that only looks right.
    for suffix in ("1:twin", "01"):
        assert link_answer(app, instance, link_row(instance, suffix)) == guard.HISTORY
    # An open item holds the case, and clears it again once resolved.
    item = open_item("synthetic_review", "synthetic-hold", application=app)
    assert link_answer(app, instance, row) == guard.HISTORY
    StaffItem.objects.filter(pk=item.pk).update(status="resolved")
    assert link_answer(app, instance, row) == ""
    # Off, and past the last day.
    seven_sources(settings)
    assert link_answer(app, instance, row) == guard.HISTORY
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    clock.at = NOON.replace(year=2027, month=1, day=16)
    assert link_answer(app, instance, row) == guard.HISTORY
    clock.at = NOON
    assert link_answer(app, instance, row) == ""
    # First-generation history: the receipt decides, and none exists.
    imported(otp, app, "onboarding_case")
    assert link_answer(app, instance, row) == guard.HISTORY
    assert link_mails_sent(app) == 1


def test_bbl25_13_the_link_after_a_return_clears_only_with_the_events_of_that_return(
    otp, mode, settings, monkeypatch
):
    from agreements import signing_reminder

    app, instance, first = reminded(otp, settings, monkeypatch)
    assert due_and_run("send_signing_link", pk=first.pk)
    again = link_row(instance, "2")
    assert link_answer(app, instance, again) == guard.HISTORY

    def recorded(kind, **data):
        ApplicationEvent.objects.create(
            application=app,
            kind=kind,
            actor_type="system",
            actor_ref="synthetic",
            data={"instance": str(instance.public_id), **data},
        )

    # Without a return the configured maximum holds, and a return to another agreement changes nothing here.
    recorded("signing_reminder_queued", n=2)
    recorded(signing_reminder.RETURNED, n=2, instance="another agreement")
    assert link_answer(app, instance, again) == guard.HISTORY
    recorded(signing_reminder.RETURNED, n=2)
    assert link_answer(app, instance, again) == ""
    # The reminder after it needs its own event too, and no number beyond that one clears.
    copy = link_row(instance, "3")
    assert link_answer(app, instance, copy) == guard.HISTORY
    recorded("signing_reminder_queued", n=3)
    assert link_answer(app, instance, copy) == ""
    recorded("signing_reminder_queued", n=4)
    further = link_row(instance, "4")
    assert link_answer(app, instance, further) == guard.HISTORY
    # It leaves once, for the same envelope.
    PendingAction.objects.filter(kind="send_signing_link", status="queued").exclude(
        pk=again.pk
    ).update(status="cancelled")
    assert due_and_run("send_signing_link", pk=again.pk)
    again.refresh_from_db()
    assert again.status == "done", again.last_error
    assert link_mails_sent(app) == 3
    assert len(otp.fake.calls("POST", "/envelope/use")) == 1


def test_bbl25_13_closing_reply_and_link_pass_with_the_duplicate_check_switched_on(
    otp, mode, settings, monkeypatch
):
    from tests import test_signing_reminder as signing

    app, instance, row = reminded(otp, settings, monkeypatch)
    signing.approve_lapse_wording(otp)
    signing.collection_complete()
    assert due_and_run("send_signing_link", pk=row.pk)
    OutboundMessage.objects.filter(application=app).update(
        sent_at=django_timezone.now() - timedelta(days=30)
    )
    assert due_and_run("lapse", subject_id=app.public_ref)
    assert Application.objects.get(pk=app.pk).stage == "lapsed"
    signing.dealt_with(app, signing.writes_back(app))
    assert signing.returned(app) == [2]
    assert due_and_run("remind_signing", subject_id=app.public_ref)
    assert due_and_run("send_signing_link", subject_id=app.public_ref)
    again = PendingAction.objects.get(
        idempotency_key=f"send_signing_link:{instance.public_id}:2"
    )
    assert again.status == "done", again.last_error
    assert link_mails_sent(app) == 3
    assert len(otp.fake.calls("POST", "/envelope/use")) == 1


@pytest.mark.parametrize("ended", ["signed", "cancelled"])
def test_9kg789_a_reminders_link_never_leaves_for_a_signed_or_cancelled_envelope(
    otp, mode, settings, monkeypatch, ended
):
    app, instance, row = reminded(otp, settings, monkeypatch)
    if ended == "signed":
        otp.fake.sign(instance.envelope_id, 0)
    else:
        type(instance).objects.filter(pk=instance.pk).update(
            cancel_requested_at=django_timezone.now()
        )
    assert due_and_run("send_signing_link", pk=row.pk)
    row.refresh_from_db()
    assert (row.status, row.last_error) == (
        "cancelled",
        "onboarding_signer_already_signed"
        if ended == "signed"
        else "agreements_stopped",
    )
    assert link_mails_sent(app) == 1


def undistributed(otp, settings, monkeypatch):
    """Issued and created: the envelope is a draft and its first distribution is queued."""
    from tests.test_agreements import nda

    app = admitted_for_the_first_nda(otp, settings, monkeypatch)
    run_guarded(app, "issue_nda", "create_agreement")
    return app, nda(app)


@pytest.mark.parametrize("provider_state", ["draft", "already_sent"])
def test_9kg789_a_distribution_ordered_again_by_a_person_clears_once_and_sends_only_a_draft(
    otp, mode, settings, monkeypatch, provider_state
):
    from agreements import services

    app, instance = undistributed(otp, settings, monkeypatch)
    otp.fake.fault("POST /envelope/distribute", ("drop_before",))
    assert due_and_run("distribute_agreement", subject_id=app.public_ref)
    while due_and_run("reconcile_agreement", subject_id=app.public_ref):
        pass
    instance.refresh_from_db()
    assert instance.issue_status == "distribute_uncertain"
    services.decide_uncertain_distribute(
        instance.pk, otp.agreement_decider, "redistribute"
    )
    again = PendingAction.objects.get(
        idempotency_key=f"distribute_agreement:{instance.public_id}:1"
    )

    def answer(row):
        return guard.problem(
            app, "distribute_agreement", input_ref=row.input_ref, claim=row
        )

    assert answer(again) == ""
    if provider_state == "already_sent":
        otp.fake.envelopes[instance.envelope_id]["status"] = "PENDING"
    assert due_and_run("distribute_agreement", pk=again.pk)
    again.refresh_from_db()
    assert (again.status, again.attempts, again.source_waits) == ("done", 1, 0), (
        again.last_error
    )
    # The dropped call, and one more only for an envelope that was still a draft.
    assert len(otp.fake.calls("POST", "/envelope/distribute")) == (
        2 if provider_state == "draft" else 1
    )
    instance.refresh_from_db()
    assert instance.issue_status == "issued"
    # One decision is one row: the next number waits.
    handlers.enqueue_distribute(instance, 2)
    assert (
        answer(
            PendingAction.objects.get(
                idempotency_key=f"distribute_agreement:{instance.public_id}:2"
            )
        )
        == guard.HISTORY
    )


def test_9kg789_a_second_distribution_row_with_no_recorded_decision_waits(
    otp, mode, settings, monkeypatch
):
    app, instance = undistributed(otp, settings, monkeypatch)
    row = handlers.enqueue_distribute(instance, 1)
    assert (
        guard.problem(app, "distribute_agreement", input_ref=row.input_ref, claim=row)
        == guard.HISTORY
    )
    assert not otp.fake.calls("POST", "/envelope/distribute")


# --- bbl.25.31: the imported cases the owner named ----------------------------------------------------------------

LISTED_REF = "owner-synthetic-listed-cases"


def listed(settings, *apps):
    settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_CASES = [
        str(app.public_ref) for app in apps
    ]
    settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_REF = LISTED_REF


def imported_case(env):
    imported(env, env.app, "onboarding_case")
    assert not guard.v2_native(env.app)
    return env.app


def test_a_listed_imported_case_passes_on_v2_records_and_an_unlisted_one_waits(
    ready, mode, caplog
):
    app = imported_case(ready)
    for effect in ("question", "reminder", "run_assessment"):
        assert ask_guard(app, effect) == guard.HISTORY
    other = Application.objects.create(
        email="other.imported@example.test",
        email_key=email_key("other.imported@example.test"),
        display_name="Synthetic Imported",
        stage="contact_verified",
    )
    imported(ready, other, "onboarding_case", "second-fixture")
    listed(mode, app)
    with caplog.at_level("INFO", logger=guard.logger.name):
        for effect in ("question", "reminder", "run_assessment"):
            assert ask_guard(app, effect) == ""
            assert ask_guard(other, effect) == guard.HISTORY
    assert f"ref={LISTED_REF}" in caplog.text
    # A wait of a listed case is a condition on the case, not a wait for a receipt.
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic",
        actor_ref="test",
    )
    assert guard.wait_cause(app, "question", input_ref="x") == ledger.CONDITION
    assert guard.wait_cause(other, "question", input_ref="x") != ledger.CONDITION


def _adopted(env, app):
    ApplicationEvent.objects.create(
        application=app,
        kind="adopted_existing_member",
        actor_type="system",
        actor_ref="test",
        data={},
    )


def _on_file(env, app):
    from tests.support import on_file

    on_file(app.email, "--nda", "Synthetic NDA label")


def _identity(env, app):
    Application.objects.create(
        email=app.email,
        email_key=app.email_key,
        display_name="Synthetic Again",
        stage=Stage.WITHDRAWN,  # one open case per address: the earlier one has ended
    )


def _repeat(env, app):
    ApplicationEvent.objects.create(
        application=app,
        kind="repeat_submission",
        actor_type="applicant",
        actor_ref="applicant",
        data={},
    )


def _paused(env, app):
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic",
        actor_ref="test",
    )


def _restore(env, app):
    owner_insert(env, RESTORE_HOLD_ROW)


def _withdrawn(env, app):
    app.stage = Stage.WITHDRAWN  # handed to the guard as the other stage tests do


# name: (what stands in the way, the guard's answer for the listed case, whether the predicate itself refuses)
LISTED_REFUSALS = {
    "mailbox_record": (
        lambda env, app: imported(env, app, "mailbox_account"),
        "onboarding_prior_mailbox",
        True,
    ),
    "release_record": (
        lambda env, app: imported(env, app, "case_release"),
        None,
        True,
    ),
    "adoption": (_adopted, None, True),
    "on_file": (_on_file, "onboarding_existing_member", False),
    "identity_conflict": (_identity, guard.AMBIGUOUS, False),
    "repeat_submission": (_repeat, guard.PRIOR_PARTICIPATION, False),
    "paused": (_paused, guard.HISTORY, False),
    "restore_hold": (_restore, guard.HISTORY, False),
    "case_ended": (_withdrawn, guard.CASE_ENDED, False),
}


@pytest.mark.parametrize("name", LISTED_REFUSALS)
def test_a_listed_case_still_refuses_a_mailbox_or_release_record_an_adoption_and_anything_on_file(
    ready, mode, name
):
    app = imported_case(ready)
    listed(mode, app)
    assert guard.records_answer(app) and ask_guard(app, "question") == ""
    stand, answer, predicate = LISTED_REFUSALS[name]
    stand(ready, app)
    assert guard.records_answer(app) is not predicate
    refused = ask_guard(app, "question")
    assert refused != "" and (answer is None or refused == answer)


def test_a_listed_case_still_refuses_under_the_operators_hold(ready, mode, monkeypatch):
    app = imported_case(ready)
    listed(mode, app)
    assert ask_guard(app, "question") == ""
    monkeypatch.setattr(guard, "hold_active", lambda: True)
    assert ask_guard(app, "question") == guard.INVALID


def test_a_listed_case_takes_its_nda_through_create_distribute_and_link(
    otp, mode, settings, monkeypatch
):
    from tests.test_agreements import nda
    from workflow import onboarding_nda

    app = admitted_for_the_first_nda(otp, settings, monkeypatch)
    imported(otp, app, "onboarding_case")
    listed(mode, app)
    run_guarded(app, *PROVIDER_STEPS)
    instance = nda(app)
    assert len(otp.fake.calls("POST", "/envelope/distribute")) == 1
    # A later step V2 itself recorded for the same envelope: the listing answers it, and only the listing.
    again = PendingAction.objects.get(
        kind="distribute_agreement", subject_id=app.public_ref
    )
    again.pk, again.id = None, None
    again.idempotency_key = f"distribute_agreement:{instance.public_id}:1"
    again.status = "queued"
    again.save()
    ApplicationEvent.objects.create(
        application=app,
        kind="agreement_distribute_decided",
        actor_type="staff",
        actor_ref="user:1",
        data={"instance": str(instance.public_id), "choice": "redistribute"},
    )
    args = (instance, "distribute_agreement", again.pk)
    assert onboarding_nda.own_provider_action(*args)
    listed(mode)
    assert not onboarding_nda.own_provider_action(*args)


def test_the_list_is_nothing_without_the_mode_or_after_its_last_day(ready, mode, clock):
    app = imported_case(ready)
    listed(mode, app)
    assert ask_guard(app, "question") == ""
    clock.at = datetime(2027, 1, 16, 0, 0, tzinfo=utc_zone.utc)
    assert ask_guard(app, "question") == guard.HISTORY
    clock.at = NOON
    seven_sources(mode)
    assert ask_guard(app, "question") == guard.HISTORY


CASE = "00000000-0000-4000-8000-00000000000a"


def with_list(cases, ref=LISTED_REF):
    made = configured()
    made.CATALYST_ONBOARDING_HISTORY_IMPORTED_CASES = cases
    made.CATALYST_ONBOARDING_HISTORY_IMPORTED_REF = ref
    return made


def test_start_up_refuses_a_malformed_list_or_a_missing_reference(settings):
    from config import parity

    assert settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_CASES == []
    assert settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_REF == ""
    three = [CASE[:-1] + letter for letter in "abc"]
    assert guards.history_mode_problems(with_list([], ""), {}) == []
    assert guards.history_mode_problems(with_list(three), {}) == []
    for bad in (
        CASE,
        (CASE,),
        three + [CASE[:-1] + "d"],
        [CASE, CASE],
        [CASE.upper()],
        [CASE.replace("-", "")],
        ["not-a-reference"],
        [7],
    ):
        (problem,) = guards.history_mode_problems(with_list(bad), {})
        assert "IMPORTED_CASES must be a list" in problem, bad
    for ref in ("", "has spaces and ;", None):
        (problem,) = guards.history_mode_problems(with_list([CASE], ref), {})
        assert "IMPORTED_REF must name" in problem, ref
    for name in guards.HISTORY_IMPORTED_FIXED:
        (problem,) = guards.history_mode_problems(with_list([CASE]), {name: "x"})
        assert problem == f"{name} may not be set from the environment"
    assert "ONBOARDING_HISTORY_IMPORTED_REF" in parity.STRINGS
    assert "ONBOARDING_HISTORY_IMPORTED_CASES" in parity.LISTS
    # Health says how many cases are named, never which.
    assert "imported_cases" not in health_of(settings, "2027-01-15")
    settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_CASES = [CASE]
    health = health_of(settings, "2027-01-15")
    assert health["imported_cases"] == 1 and CASE not in json.dumps(health)


def test_a_held_lapse_is_released_for_a_listed_case_and_stays_held_otherwise(
    release_env, mode
):
    from tests.test_held_release import case, held, run, state

    app = case()
    row = held(app, kind="lapse")
    args = ("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl2531-go")
    waiting = ("held", ledger.SOURCE_WAIT_EXCEEDED)
    imported(release_env, app, "onboarding_case")
    # An imported case the owner did not name: no receipt will ever be published for a lapse.
    assert run(*args)["outcomes"] == {"scope_unresolved": 1}
    listed(mode, app)
    seven_sources(mode)
    assert run(*args)["outcomes"] == {"scope_unresolved": 1}
    mode.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    owner_insert(release_env, RESTORE_HOLD_ROW)
    assert run(*args)["outcomes"] == {"receipt_still_absent": 1}
    owner_insert(
        release_env,
        "DELETE FROM workflow_automationpause WHERE reason = 'synthetic restore hold'",
    )
    _on_file(release_env, app)
    assert run(*args)["outcomes"] == {"guard_refused:onboarding_existing_member": 1}
    assert state(row) == waiting
    other = case("native.lapse@example.test")
    native_row = held(other, kind="lapse")
    assert run("--action-id", str(native_row.pk), *args[2:])["outcomes"] == {
        "released": 1
    }
    assert state(native_row) == ("queued", "")


def test_a_held_lapse_of_a_listed_case_with_nothing_in_the_way_is_released(
    release_env, mode
):
    from tests.test_held_release import case, held, run, state

    app = case()
    imported(release_env, app, "onboarding_case")
    listed(mode, app)
    row = held(app, kind="lapse")
    args = ("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl2531-go")
    assert run(*args)["outcomes"] == {"released": 1}
    assert state(row) == ("queued", "")


def test_a_listed_case_with_the_open_item_waits_until_it_is_acknowledged(ready, mode):
    from correspondence import processing

    app = imported_case(ready)
    listed(mode, app)
    item = open_item(
        "legacy_questions_waiting_existing_reply",
        "synthetic-legacy-reply",
        application=app,
    )
    assert ask_guard(app, "question") == guard.HISTORY
    processing.resolve_exception(
        item.pk, "acknowledge", ready.decider, note="Reply settled by hand"
    )
    assert ask_guard(app, "question") == ""


def waiting_row(app, kind, input_ref):
    return PendingAction.objects.create(
        kind=kind,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=input_ref,
        idempotency_key=f"bbl2531:{kind}:{app.public_ref}",
        max_attempts=3,
    )


def test_bbl25_31_the_open_item_holds_the_reminder_and_the_lapse(ready, mode):
    from correspondence import processing
    from correspondence.staff_items import hold_ended

    question, _ = ask(ready)
    awaiting_answers(ready)
    app = imported_case(ready)
    listed(mode, app)
    item = open_item(
        "legacy_questions_waiting_existing_reply",
        "synthetic-legacy-reply",
        application=app,
    )
    rows = [
        waiting_row(app, "lapse", f"question:{question.public_id}"),
        waiting_row(app, "remind", f"{question.public_id}:1"),
    ]
    for row in rows:
        assert due_and_run(row.kind, pk=row.pk)
        row.refresh_from_db()
        assert (row.status, row.last_error) == ("queued", "reserved_item_open")
    assert hold_ended(app) is None
    processing.resolve_exception(
        item.pk, "acknowledge", ready.decider, note="Reply settled by hand"
    )
    assert hold_ended(app) is not None  # the closing days start again from here
    assert due_and_run("lapse", pk=rows[0].pk)
    rows[0].refresh_from_db()
    assert (rows[0].status, rows[0].last_error) == ("queued", "hold_ended")


def test_bbl25_31_a_released_lapse_waits_for_a_reply_still_being_processed(
    release_env, mode
):
    from correspondence.models import InboundMessage, Question
    from tests.test_held_release import case, held, run, state

    app = case()
    imported(release_env, app, "onboarding_case")
    listed(mode, app)
    question = Question.objects.create(application=app, text="A synthetic question?")
    release_env.committed.connect("owner", autocommit=True).execute(
        "UPDATE applications_application SET stage = 'awaiting_answers' WHERE id = %s",
        [app.pk],
    )
    row = held(app, kind="lapse", input_ref=f"question:{question.public_id}")
    args = ("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl2531-go")
    assert run(*args)["outcomes"] == {"released": 1}
    InboundMessage.objects.create(
        application=app,
        mailbox_ref="synthetic-mailbox",
        message_id_header="<waiting@example.test>",
        from_address=app.email,
        from_normalized=app.email_key,
        auto_markers={},
        size=10,
        original_sha256="a" * 64,
        derived_text="Synthetic text.",
        classification="human",
        trust_decision="staff_associated",
        status=InboundMessage.Status.AWAITING_PROCESSING,
    )
    assert due_and_run("lapse", pk=row.pk)
    assert state(row) == ("queued", "human_reply_pending")
    assert not app.approved_messages.exists()


def test_bbl25_31_the_mode_releases_no_other_held_kind_of_a_records_case(
    release_env, mode
):
    from tests.test_held_release import case, held, run, state

    app = case()
    imported(release_env, app, "onboarding_case")
    listed(mode, app)
    row = held(app, kind="remind_signing")
    args = ("--action-id", str(row.pk), "--apply", "--approval-ref", "bbl2531-go")
    assert run(*args)["outcomes"] == {"scope_unresolved": 1}
    assert state(row) == ("held", ledger.SOURCE_WAIT_EXCEEDED)


def test_bbl25_31_a_listed_case_the_sweep_cannot_release_gets_the_records_advice(
    release_env, mode
):
    from tests.test_held_release import case, held, sweep

    app = case()
    imported(release_env, app, "onboarding_case")
    listed(mode, app)
    held(app, kind="lapse")
    _on_file(release_env, app)
    sweep()
    event = ApplicationEvent.objects.get(application=app, kind="needs_staff_attention")
    advice = json.dumps(event.data)
    assert "needs no receipt for this case" in advice, advice
