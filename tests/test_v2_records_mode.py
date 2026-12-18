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
from datetime import date, datetime, timezone as utc_zone
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.utils import timezone as django_timezone

from applications.identity import email_key
from applications.models import Application, ApplicationEvent
from config import guards, system_health
from correspondence.models import AddressChange
from tests.test_outbound import ask, p2, ready, run_worker, sends  # noqa: F401
from workflow import onboarding_guard as guard
from workflow import onboarding_sources as sources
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
    assert set(sources.V2_RECORDS_REQUIRED) <= set(sources.HELD)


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


@pytest.fixture
def uncommitted(db):
    """Rows with parents that do not exist (foreign keys are deferred): the transaction is rolled back, never committed."""
    yield
    transaction.set_rollback(True)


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
        ("2027-01-16", REF),  # after the owner's outside date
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
    assert guards.V2_RECORDS_LATEST == date(2027, 1, 15)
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
        ({"until": "2027-01-16"}, "may not be later than 2027-01-15"),
        ({"until": "2028-06-01"}, "may not be later than 2027-01-15"),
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
    assert health_of(settings, "2027-01-30")["anomalies"] == [
        "onboarding_history_mode_expired"
    ]
    assert health_of(settings, "2027-01-15", ref="")["anomalies"] == [
        "onboarding_history_mode_expired"
    ]
    assert (
        health_of(settings, "2026-12-19", mode_name="seven_sources")["anomalies"] == []
    )


@pytest.mark.django_db
def test_9kg1111_the_report_carries_the_part_and_the_cli_aggregates_its_anomaly(
    settings,
):
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2020-01-01"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = REF
    report = system_health.report()
    assert report["onboarding_mode"]["anomalies"] == ["onboarding_history_mode_expired"]


# --- the people the mode must not clear: members, imported cases, prior mailboxes (committed, owner records) ----------


def owner_insert(env, statement, *args):
    env.committed.connect("owner", autocommit=True).execute(statement, list(args))


def imported(env, app, table):
    owner_insert(
        env,
        """INSERT INTO firstgen_importedrecord
        (v1_table, v1_id, kind, message_id, target, data, run_ref, application_id)
        VALUES (%s, 'fixture', 'synthetic', '', '', '{}', %s, %s)""",
        table,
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


# --- the worker: a real dispatch, a retry, and the default ---------------------------------------------------------


def test_9kg1111_a_native_applicants_first_question_is_sent_once_in_the_mode_and_a_retry_sends_nothing_more(
    ready, mode
):
    question, message = ask(ready)
    [action] = sends(message)
    run_worker()
    action.refresh_from_db()
    assert action.status == "done"
    assert len(ready.server.messages) == 1
    # A queued retry of the same, already delivered obligation: the dispatch site's own checks suppress it.
    PendingAction.objects.filter(pk=action.pk).update(status="queued")
    run_worker()
    assert len(ready.server.messages) == 1


def test_9kg1111_without_the_mode_the_same_question_waits_and_sends_nothing(
    ready, mode, settings
):
    seven_sources(settings)
    _, message = ask(ready)
    [action] = sends(message)
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("queued", guard.HISTORY)
    assert ready.server.messages == []
