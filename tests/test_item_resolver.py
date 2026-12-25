"""a28.3 slice S1: Bob resolves moot staff items through a delegated, allow-listed resolver (039 slice M, class 2).

`correspondence.item_resolver.ALLOWED` maps (reason code, key family) to a pure database predicate. The sweep resolves an
item only when its predicate holds, as `agent:bob:item_resolver`, through `resolve_item` (the immutable resolution, the
event and the journal entry), and runs in the coordinator sweep's fenced finish. Everything else stays open, with a
`why_open` code the digest counts. Synthetic only: `example.test` addresses and invented references.
"""

import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.functions import Now

from agreements.models import (
    AgreementDetailsVersion,
    AgreementInstance,
    AgreementTemplateVersion,
    AgreementType,
)
from applications.models import Application, ApplicationEvent
from applications.stages import transition
from assessments import coordinator
from config import authority
from correspondence import item_resolver, processing, staff_items
from correspondence.models import (
    Question,
    QuestionReplyLink,
    StaffItem,
    StaffItemResolution,
)
from correspondence.staff_items import open_item
from tests.test_outbound import FORM, VALID, p2, verified_application  # noqa: F401  (fixtures and helpers)
from workflow import journal, ledger
from workflow.models import AutomationPause, PendingAction

ROOT = Path(__file__).resolve().parent.parent
BOB = "agent:bob:item_resolver"
GOOD_ADDRESS = {
    "address_line1": "100 Synthetic Avenue Suite 5",
    "locality": "Exampleville",
    "region": "AL",
    "postal_code": "36526",
    "country": "United States",
}
BAD_ADDRESS = {"address_line1": "1 A", "country": "United States", "postal_code": "1"}


@pytest.fixture
def env(p2, runtime_agent, settings):
    settings.CATALYST_ITEM_RESOLVER_ENABLED = True  # the shipped default is off
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    return p2


def case(email="ada@example.test", *, stage=None):
    app = verified_application(email)
    return to_stage(app, stage) if stage else app


def to_stage(app, stage):
    with transaction.atomic():
        transition(
            app.pk, (app.stage,), stage, event_kind="synthetic_stage", actor_ref="test"
        )
    return Application.objects.get(pk=app.pk)


def unverified_case(email="grace@example.test"):
    from django.test import Client
    from urllib.parse import urlencode

    assert (
        Client()
        .post(
            FORM,
            urlencode({**VALID, "email": email}),
            content_type="application/x-www-form-urlencoded",
        )
        .status_code
        == 302
    )
    app = Application.objects.get(email_key=email)
    assert app.contact_verified_at is None
    return app


def item(reason, key, app):
    return open_item(reason, key, application=app)


def closed_item(app, classification="automatic", reason="application_closed"):
    """An item for a message that reached a closed case, keyed as its producer keys it (`inbound:<message id>`)."""
    return item(reason, f"inbound:{inbound(app, classification).public_id}", app)


def status(it):
    it.refresh_from_db()
    return it.status


def resolved(it):
    return status(it) == "resolved"


def instance(app, *, issue="issued", signing="not_started", **fields):
    kind = AgreementType.objects.get(key="nda")
    template = AgreementTemplateVersion.objects.filter(
        agreement_type=kind, status="approved"
    ).first()
    if template is None:
        template = AgreementTemplateVersion.objects.create(
            agreement_type=kind,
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
    row = AgreementInstance.objects.create(
        application=app,
        agreement_type=template.agreement_type,
        template_version=template,
        external_key=f"synthetic-{uuid.uuid4()}",
        **fields,
    )  # a new instance starts held and unsigned; the state is set as the services would leave it
    AgreementInstance.objects.filter(pk=row.pk).update(
        issue_status=issue, signing_status=signing
    )
    row.refresh_from_db()
    return row


def details(app, agreement, version, values, *, source="staff", linked=None):
    row = AgreementDetailsVersion.objects.create(
        application=app,
        agreement_type=agreement.agreement_type,
        version=version,
        values=values,
        values_sha256="0" * 64,
        recorded_by="user:1" if source == "staff" else "envelope:x",
        source=source,
        instance=linked,
    )
    AgreementDetailsVersion.objects.filter(pk=row.pk).update(
        status="confirmed", confirmed_by="user:2", confirmed_at=Now()
    )
    return row


def sweep_counts():
    return item_resolver.sweep()


# --- each allow-listed rule resolves only when its predicate holds ----------------------------------------------------


def test_a283_application_closed_resolves_only_on_a_terminal_case(env):
    open_case, closed = case(), case("linus@example.test", stage="closed")
    stays = item("application_closed", f"inbound:{uuid.uuid4()}", open_case)
    goes = closed_item(closed)
    counts = sweep_counts()
    assert not resolved(stays) and resolved(goes)
    assert counts["application_closed:case_not_terminal"] == 1
    assert counts["resolved:application_closed:case_terminal"] == 1
    resolution = StaffItemResolution.objects.get(item=goes)
    assert (resolution.resolved_by, resolution.resolution_code) == (
        BOB,
        "moot_case_terminal",
    )
    assert resolution.effects["rule"] == "application_closed:inbound"
    assert not StaffItemResolution.objects.filter(item=stays).exists()


def declined_case(email="declined@example.test"):
    """The database lets a case enter `declined` only with a qualification decision recorded in the same transaction, so
    the test records one (a human-only decline) beside the stage change."""
    from django.db import connection

    app = verified_application(email)
    version = app.versions.first()
    with transaction.atomic():
        connection.cursor().execute(
            "INSERT INTO assessments_qualificationdecision (public_id, application_id, adopted_version_id, outcome,"
            " basis, human_only_reason, human_only_code, reason_code, reason_text, rationale, snapshot_sha256,"
            " decision_digest, policy_ref, actor_ref, second_actor_ref) VALUES (gen_random_uuid(), %s, %s, 'decline',"
            " 'human_only', 'synthetic', 'run_failed', 'synthetic', '', '{}', 'x', 'x', 'x', 'test', '')",
            [app.pk, version.pk],
        )
        transition(
            app.pk,
            (app.stage,),
            "declined",
            event_kind="synthetic_stage",
            actor_ref="test",
        )
    return Application.objects.get(pk=app.pk)


def inbound(app, classification):
    from correspondence.models import InboundMessage

    return InboundMessage.objects.create(
        mailbox_ref="synthetic-mailbox",
        message_id_header=f"<{uuid.uuid4()}@applicant.example.test>",
        from_address="Ada <ada@applicant.example.test>",
        from_normalized="ada@applicant.example.test",
        auto_markers={},
        date_header="Mon, 1 Jan 2026 10:00:00 +0000",
        internal_date="01-Jan-2026",
        size=10,
        original_sha256=uuid.uuid4().hex * 2,
        derived_text="Synthetic text.",
        application=app,
        classification=classification,
    )


def test_a283_a_human_reply_on_a_declined_case_stays_open_for_a_person(env):
    declined = declined_case()
    human = closed_item(declined, "human")
    unclassified = closed_item(declined, "")
    unreadable = item("application_closed", f"inbound:{uuid.uuid4()}", declined)
    counts = sweep_counts()
    assert not any(resolved(i) for i in (human, unclassified, unreadable))
    assert counts["application_closed:declined_human_reply"] == 3
    assert item_resolver.census()["application_closed:declined_human_reply"] == 3
    assert not StaffItemResolution.objects.exists()


@pytest.mark.parametrize("stage", ["closed", "withdrawn"])
def test_a283_a_human_reply_stays_open_on_every_terminal_case(env, stage):
    # a person coming back after an inactivity closure, or asking for erasure or changing their mind after withdrawing
    case_ = case(stage=stage)
    human = closed_item(case_, "human")
    blocker = closed_item(case_, "human", "agent_operational_blocker")
    counts = sweep_counts()
    assert not resolved(human) and not resolved(blocker)
    assert counts["application_closed:human_reply_on_terminal_case"] == 1
    assert counts["agent_operational_blocker:human_reply_on_terminal_case"] == 1
    assert not StaffItemResolution.objects.exists()


@pytest.mark.parametrize("stage", ["declined", "closed", "withdrawn"])
def test_a283_automatic_mail_on_a_terminal_case_resolves(env, stage):
    case_ = declined_case() if stage == "declined" else case(stage=stage)
    items = [
        closed_item(case_, kind) for kind in ("automatic", "bounce", "own_copy")
    ] + [closed_item(case_, "automatic", "agent_operational_blocker")]
    sweep_counts()
    assert all(resolved(i) for i in items)
    assert (
        StaffItemResolution.objects.get(item=items[0]).resolution_code
        == "moot_case_terminal"
    )


def test_a283_the_inbound_blocker_on_a_declined_case_keeps_a_human_reply_open(env):
    declined = declined_case()
    human = closed_item(declined, "human", "agent_operational_blocker")
    automatic = closed_item(declined, "automatic", "agent_operational_blocker")
    counts = sweep_counts()
    assert not resolved(human) and resolved(automatic)
    assert counts["agent_operational_blocker:declined_human_reply"] == 1


def test_a283_a_resolution_is_the_immutable_record_an_event_and_a_journal_entry(env):
    closed = case(stage="withdrawn")
    goes = closed_item(closed)
    sweep_counts()
    assert resolved(goes)
    event = ApplicationEvent.objects.get(application=closed, kind="staff_item_resolved")
    assert (event.actor_type, event.actor_ref) == ("agent", BOB)
    assert event.data == {
        "item": str(goes.public_id),
        "reason": "application_closed",
        "resolution": "moot_case_terminal",
    }
    entry = [e for e in journal.read() if e.kind == "staff_item_resolved"][-1]
    assert entry.key == f"item:{goes.public_id}"
    assert entry.data == {
        "reason": "application_closed",
        "resolution": "moot_case_terminal",
    }


def test_a283_contact_verified_existing_workflow_resolves_on_terminal_cases_only(env):
    open_case, closed = case(), case("linus@example.test", stage="closed")
    stays = item("contact_verified_existing_workflow", "event:1", open_case)
    goes = item("contact_verified_existing_workflow", "event:2", closed)
    counts = sweep_counts()
    assert not resolved(stays) and resolved(goes)
    assert counts["contact_verified_existing_workflow:case_not_terminal"] == 1
    assert StaffItemResolution.objects.get(item=goes).resolved_by == BOB


def test_a283_agreement_address_quality_resolves_when_corrected_or_the_case_is_terminal(
    env,
):
    app = case()
    agreement = instance(app)
    details(app, agreement, 1, BAD_ADDRESS, source="envelope", linked=agreement)
    flagged = item("agreement_address_quality", f"address:{agreement.public_id}", app)
    assert sweep_counts()["agreement_address_quality:no_corrected_details"] == 1
    assert not resolved(flagged)
    details(app, agreement, 2, BAD_ADDRESS)  # a staff version that is still flagged
    assert sweep_counts()["agreement_address_quality:later_details_still_flagged"] == 1
    assert not resolved(flagged)
    details(app, agreement, 3, GOOD_ADDRESS)
    assert sweep_counts()["resolved:agreement_address_quality:details_corrected"] == 1
    assert resolved(flagged)
    closed = case("linus@example.test", stage="closed")
    other = instance(closed)
    gone = item("agreement_address_quality", f"address:{other.public_id}", closed)
    sweep_counts()
    assert resolved(gone)
    assert (
        StaffItemResolution.objects.get(item=gone).resolution_code
        == "moot_case_terminal"
    )
    missing = item("agreement_address_quality", f"address:{uuid.uuid4()}", app)
    assert sweep_counts()["agreement_address_quality:agreement_not_found"] == 1
    assert not resolved(missing)


@pytest.mark.parametrize(
    "reason",
    [
        "signing_reminder_unavailable",
        "signing_reminder_refused",
        "signing_reminder_failed",
    ],
)
def test_a283_a_signing_reminder_item_is_moot_only_once_the_agreement_moved_verifiably(
    env, reason
):
    app, other, third = case(), case("linus@example.test"), case("ada2@example.test")
    unsigned = instance(app)
    unsigned_item = item(reason, f"{unsigned.public_id}:1", app)
    assert sweep_counts()[f"{reason}:agreement_still_unsigned"] == 1
    assert not resolved(unsigned_item)
    uncertain = instance(other, issue="distribute_uncertain")
    uncertain_item = item(reason, f"{uncertain.public_id}:1", other)
    sweep_counts()
    assert not resolved(uncertain_item)  # an unknown outcome is never "nothing owed"
    # observed-only completion, an expiry and a decline have their own items and stay open
    for state in ("signing_complete_observed", "expired", "declined"):
        AgreementInstance.objects.filter(pk=unsigned.pk).update(signing_status=state)
        sweep_counts()
        assert not resolved(unsigned_item), state
    AgreementInstance.objects.filter(pk=unsigned.pk).update(signing_status="cancelled")
    sweep_counts()
    assert resolved(unsigned_item) and not resolved(uncertain_item)
    assert (
        StaffItemResolution.objects.get(item=unsigned_item).resolution_code
        == "moot_agreement_moved"
    )
    AgreementInstance.objects.filter(pk=uncertain.pk).update(
        replaced_at=Now(), replacement_reason="integrity_replaced"
    )
    sweep_counts()
    assert resolved(uncertain_item)
    cancelled = instance(third, issue="cancelled")
    gone = item(reason, f"{cancelled.public_id}:1", third)
    sweep_counts()
    assert resolved(gone)


def test_a283_only_a_fresh_read_verified_completion_counts_as_signed():
    from agreements import signing_reminder

    def moved(**fields):
        return signing_reminder.agreement_moved(
            AgreementInstance(**{"issue_status": "issued", **fields})
        )

    assert moved(signing_status="signing_complete_verified")
    assert moved(signing_status="cancelled") and moved(issue_status="superseded")
    assert not moved(signing_status="signing_complete_observed")
    assert not moved(signing_status="expired") and not moved(signing_status="declined")
    assert not moved(signing_status="not_started")
    assert not moved(signing_status="partially_signed", issue_status="create_uncertain")


def test_a283_a_signing_reminder_item_on_a_terminal_case_is_moot(env):
    closed = case(stage="closed")
    agreement = instance(closed)
    goes = item("signing_reminder_failed", f"{agreement.public_id}:2", closed)
    sweep_counts()
    assert resolved(goes)


def test_a283_an_operational_blocker_resolves_only_when_its_blocker_predicate_is_false(
    env,
):
    app = case()
    withdrawal_open = item(
        "agent_operational_blocker", f"withdrawal:{uuid.uuid4()}", app
    )
    reply_open = closed_item(app, "automatic", "agent_operational_blocker")
    coordinator_open = item(
        "agent_operational_blocker", f"coordinator:{app.public_ref}", app
    )
    counts = sweep_counts()
    assert not any(resolved(i) for i in (withdrawal_open, reply_open, coordinator_open))
    assert counts["agent_operational_blocker:case_not_terminal"] == 2
    assert counts["agent_operational_blocker:case_still_open"] == 1
    to_stage(
        app, "closed"
    )  # the case ends: a terminal case makes every one of them moot
    sweep_counts()
    assert all(resolved(i) for i in (withdrawal_open, reply_open, coordinator_open))


def test_a283_the_verification_blocker_is_left_to_close_moot_items(env):
    waiting = unverified_case()
    app = case()
    blockers = [
        item("agent_operational_blocker", f"verification:{uuid.uuid4()}", waiting),
        item("agent_operational_blocker", f"verification:{uuid.uuid4()}", app),
    ]
    counts = sweep_counts()
    assert counts["agent_operational_blocker:no_rule_for_key_family"] == 2
    assert ("agent_operational_blocker", "verification") not in item_resolver.ALLOWED
    assert not any(
        resolved(i) for i in blockers
    )  # verification.close_moot_items owns them


def test_a283_an_active_case_makes_the_coordinators_blocker_moot(env):
    app = case(stage="active")
    blocker = item("agent_operational_blocker", f"coordinator:{app.public_ref}", app)
    other = item("agent_operational_blocker", f"inbound:{uuid.uuid4()}", app)
    sweep_counts()
    assert resolved(blocker)
    assert not resolved(
        other
    )  # an unanswered person's message needs more than an active case
    assert (
        StaffItemResolution.objects.get(item=blocker).resolution_code
        == "moot_case_active"
    )


# --- nothing outside the allow-list, and nothing that sends --------------------------------------------------------------


def test_a283_the_allow_list_is_disjoint_from_every_protected_set():
    reasons = set(item_resolver.REASONS)
    assert reasons == {reason for reason, _ in item_resolver.ALLOWED}
    protected = {
        "reserved": set(item_resolver.RESERVED),
        "protective": set(staff_items.PROTECTIVE_REASONS),
        "identity": set(staff_items.IDENTITY_HOLDS),
        "decision screen": set(processing.DECISION_SCREEN_ITEMS),
        "agreement screen": set(processing.AGREEMENT_SCREEN_ITEMS),
    }
    for name, kinds in protected.items():
        assert reasons & kinds == set(), name
    # the reserved list names everything the design and the bead keep with a person
    assert {
        "identity_conflict",
        "sender_mismatch",
        "reply_unverified",
        "reply_auth_failed",
        "ambiguous_thread",
        "address_change_reply",
        "sanctions_concern",
        "hard_bounce",
        "agreement_integrity_hold",
        "agent_legal_interpretation",
        "decline_not_notified",
        "decline_notice_member_on_file",
        "repeat_after_verification",
        "repeat_after_decline",
        "newer_unverified_version",
        "loop_threshold",
        "agreement_link_send_failed",
        "signed_copy_send_failed",
        "unmatched",
        "agent_withdrawal",
    } <= set(item_resolver.RESERVED)
    # an item whose manual resolution needs an identity permission is allowed only on a terminal case
    identity_permission = {
        reason
        for reason, codes in processing.RESOLUTIONS.items()
        if "resolve_identity_exception" in codes.values()
    }
    assert reasons & identity_permission == item_resolver.TERMINAL_ONLY
    # the allow-list holds only the kinds S1 delivers
    assert (
        reasons
        == {
            "application_closed",
            "contact_verified_existing_workflow",
            "agreement_address_quality",
            "signing_reminder_unavailable",
            "signing_reminder_refused",
            "signing_reminder_failed",
            "agent_operational_blocker",
            "collector_stale",  # bbl.17: a stale-collector item on a reminder row, moot once the collector is healthy
            "escalate_unanswered",  # bbl.25.16: the note of a silent question, moot once an answer is recorded
        }
    )


def test_a283_a_reserved_kind_that_entered_the_allow_list_is_still_refused(
    env, monkeypatch
):
    closed = case(stage="closed")
    refused = []
    for reason in sorted(item_resolver.RESERVED):
        monkeypatch.setitem(
            item_resolver.ALLOWED,
            (reason, "inbound"),
            item_resolver.Rule(
                lambda i, a, r: item_resolver.Result(True, "case_terminal")
            ),
        )
        refused.append(item(reason, f"inbound:{uuid.uuid4()}", closed))
    assert set(item_resolver.RESERVED) <= {
        r for r, _ in item_resolver.ALLOWED
    }  # what the disjointness test above would catch
    monkeypatch.setattr(
        item_resolver, "REASONS", frozenset(r for r, _ in item_resolver.ALLOWED)
    )
    for it in refused:
        assert item_resolver.evaluate(it) == item_resolver.Result(
            False, item_resolver.RESERVED_KIND
        )
    counts = sweep_counts()
    assert not any(resolved(it) for it in refused)
    assert not StaffItemResolution.objects.exists()
    assert not any(k.startswith("resolved:") for k in counts)


def test_a283_an_unknown_kind_or_key_family_is_refused_and_stays_open(env):
    closed = case(stage="closed")
    unknown_reason = item("synthetic_unknown_kind", f"inbound:{uuid.uuid4()}", closed)
    unknown_family = item("application_closed", f"mystery:{uuid.uuid4()}", closed)
    identity = item("identity_conflict", f"identity:{closed.public_ref}", closed)
    assert item_resolver.evaluate(unknown_reason).code == item_resolver.NO_RULE
    assert item_resolver.evaluate(unknown_family).code == item_resolver.NO_RULE
    assert item_resolver.evaluate(identity).code == item_resolver.RESERVED_KIND
    counts = sweep_counts()
    assert not any(resolved(i) for i in (unknown_reason, unknown_family, identity))
    assert counts["application_closed:no_rule_for_key_family"] == 1
    assert "identity_conflict" not in " ".join(counts)  # never even looked at
    assert item_resolver.census()["application_closed:no_rule_for_key_family"] == 1


def test_a283_only_the_exact_producer_key_shape_matches_a_rule(env):
    from workflow import onboarding_guard

    app = case(stage="closed")
    ref = uuid.uuid4()
    # the real producer's keys (provisioning/closure.py): the plain one resolves on a terminal case, the ambiguous-identity
    # one carries the guard's code as a further segment and is an identity or privacy item
    plain = item("agent_operational_blocker", f"withdrawal:{ref}", app)
    ambiguous = item(
        "agent_operational_blocker",
        f"withdrawal:{ref}:{onboarding_guard.AMBIGUOUS}",
        app,
    )
    assert item_resolver.evaluate(ambiguous) == item_resolver.Result(
        False, item_resolver.KEY_SHAPE
    )
    wrong = [
        item("agent_operational_blocker", f"withdrawal:{ref}:", app),
        item("agent_operational_blocker", f"withdrawal:{ref}x", app),
        item("agent_operational_blocker", "withdrawal:not-a-uuid", app),
        item("agent_operational_blocker", f"coordinator:{ref}:extra", app),
        item("application_closed", f"inbound:{ref}:extra", app),
        item("application_closed", f"inbound:{ref} ", app),
        item("contact_verified_existing_workflow", "event:12:3", app),
        item("contact_verified_existing_workflow", "event:abc", app),
        item("agreement_address_quality", f"address:{ref}:2", app),
        item("signing_reminder_failed", f"{ref}:1:2", app),
        item("signing_reminder_failed", f"{ref}:x", app),
    ]
    counts = sweep_counts()
    assert resolved(plain) and not any(resolved(i) for i in [ambiguous, *wrong])
    assert all(
        item_resolver.evaluate(i).code == item_resolver.KEY_SHAPE for i in wrong
    ), [
        i.dedupe_key
        for i in wrong
        if item_resolver.evaluate(i).code != "key_shape_refused"
    ]
    assert counts["agent_operational_blocker:key_shape_refused"] == 5
    assert item_resolver.key_ref(plain) == str(ref)


def test_a283_an_item_with_no_case_stays_open(env):
    orphan = open_item("application_closed", f"inbound:{uuid.uuid4()}")
    counts = sweep_counts()
    assert not resolved(orphan) and counts["application_closed:no_case"] == 1


def test_a283_the_sweep_sends_nothing_resumes_nothing_and_queues_nothing(env):
    closed = case(stage="closed")
    app = case("linus@example.test")
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=app.public_ref,
        reason="synthetic",
        actor_ref="staff",
    )
    closed_item(closed)
    item("agent_operational_blocker", f"withdrawal:{uuid.uuid4()}", closed)
    before = (PendingAction.objects.count(), AutomationPause.objects.count())
    assert sum(v for k, v in sweep_counts().items() if k.startswith("resolved:")) == 2
    assert (PendingAction.objects.count(), AutomationPause.objects.count()) == before


# --- authority: slice M, class 2, deniable --------------------------------------------------------------------------------


def test_a283_the_matrix_makes_it_bobs_class_2_action_on_a_delegated_group(env):
    from accounts.principals import delegated

    assert authority.tier("resolve_delegated_item") == authority.Tier.ADMINISTRATIVE
    assert authority.ACTIONS["resolve_delegated_item"][1] == "M"
    assert "M" in authority.LIVE and authority.permitted("resolve_delegated_item")
    assert "resolve_delegated_item" not in authority.SYSTEM_RUNS
    assert item_resolver.ACTOR == "agent:bob:item_resolver"
    assert delegated("resolve_delegated_item")
    owner = env.committed.connect("owner", autocommit=True)
    bob = get_user_model().objects.get(username=authority.AGENT_USERNAME)
    owner.execute("DELETE FROM accounts_user_groups WHERE user_id = %s", [bob.pk])
    assert not delegated(
        "resolve_delegated_item"
    )  # revoking the role is the owner's off switch
    closed = case(stage="closed")
    stays = closed_item(closed)
    assert sweep_counts() == {item_resolver.DENIED: 1}
    assert not resolved(stays)


def test_a283_the_deny_switch_stops_it_and_lifting_it_resolves(env, settings):
    closed = case(stage="closed")
    stays = closed_item(closed)
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("resolve_delegated_item",)
    assert sweep_counts() == {item_resolver.DENIED: 1}
    assert not resolved(stays) and not StaffItemResolution.objects.exists()
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    sweep_counts()
    assert resolved(stays)
    start = subprocess.run(
        [sys.executable, "-c", "import config.settings"],
        cwd=ROOT,
        env={
            **__import__("os").environ,
            "CATALYST_AGENT_DISABLED_ACTIONS": "resolve_delegated_item",
        },
        capture_output=True,
        text=True,
    )
    assert start.returncode == 0, (
        start.stderr
    )  # the setting accepts the new action name


def test_a283_a_retry_resolves_nothing_twice(env):
    closed = case(stage="closed")
    goes = closed_item(closed)
    first = sweep_counts()
    assert first["resolved:application_closed:case_terminal"] == 1
    second = sweep_counts()
    assert not any(k.startswith("resolved:") for k in second)
    assert StaffItemResolution.objects.filter(item=goes).count() == 1
    assert (
        ApplicationEvent.objects.filter(
            application=closed, kind="staff_item_resolved"
        ).count()
        == 1
    )
    with transaction.atomic():
        assert item_resolver._resolve_one(goes.pk) == "already_resolved"
    assert len([e for e in journal.read() if e.kind == "staff_item_resolved"]) == 1


# --- the coordinator sweep ---------------------------------------------------------------------------------------------


def run_sweep():
    handler = coordinator.ReconcileSweep()
    coordinator.schedule_sweep()
    PendingAction.objects.filter(kind=coordinator.SWEEP, status="queued").update(
        due_at=Now()
    )
    claim = ledger.claim_next({coordinator.SWEEP: handler})
    assert claim is not None
    return handler, claim


def test_a283_the_reconcile_sweep_resolves_moot_items_as_bob_and_leaves_the_rest(env):
    closed = case(stage="closed")
    open_case = case("linus@example.test")
    goes = closed_item(closed)
    stays = item("application_closed", f"inbound:{uuid.uuid4()}", open_case)
    handler, claim = run_sweep()
    handler.run(claim)
    assert resolved(goes) and not resolved(stays)
    assert StaffItemResolution.objects.get(item=goes).resolved_by == BOB
    assert PendingAction.objects.get(pk=claim.id).status == "done"


def test_a283_a_sweep_that_lost_its_lease_resolves_nothing(env):
    closed = case(stage="closed")
    goes = closed_item(closed)
    handler, claim = run_sweep()
    PendingAction.objects.filter(pk=claim.id).update(lease_token=uuid.uuid4())
    handler.run(claim)  # the fence fails and the resolver's writes roll back with it
    assert not resolved(goes)
    assert not StaffItemResolution.objects.exists()
    assert not ApplicationEvent.objects.filter(
        application=closed, kind="staff_item_resolved"
    ).exists()


def test_a283_the_digest_reports_why_items_stay_open_as_counts_and_codes(env):
    open_case = case("linus@example.test")
    closed_item(open_case)
    item("agent_operational_blocker", f"coordinator:{open_case.public_ref}", open_case)
    text = coordinator.digest()
    assert "Bob resolved (24 h): 0" in text
    assert "Bob's moot-item resolver (enabled), items still open: 2" in text
    assert "application_closed:case_not_terminal  1" in text
    assert "agent_operational_blocker:case_still_open  1" in text
    block = text.split("Bob's moot-item resolver")[1].split("\n")[1:]
    count = next(
        (n for n, line in enumerate(block) if not line.startswith("  ")), len(block)
    )
    block = block[:count]
    assert len(block) == 2
    assert not any(str(open_case.public_ref) in line for line in block)
    assert "linus@example.test" not in text
    to_stage(open_case, "closed")
    assert "application_closed:resolvable  1" in coordinator.digest()


# --- activation: off by default (a positive switch), a dry run first --------------------------------------------------------


def configured(**extra):
    """The settings a fresh process computes from the environment, with the two switches removed first."""
    import os

    env_ = {
        k: v
        for k, v in os.environ.items()
        if k
        not in ("CATALYST_AGENT_DISABLED_ACTIONS", "CATALYST_ITEM_RESOLVER_ENABLED")
    }
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import config.settings as s; "
            "print(s.CATALYST_ITEM_RESOLVER_ENABLED, ','.join(s.CATALYST_AGENT_DISABLED_ACTIONS))",
        ],
        cwd=ROOT,
        env={**env_, **extra},
        capture_output=True,
        text=True,
    )


def test_a283_the_switch_is_off_by_default_and_only_the_exact_value_true_enables_it():
    default = configured()
    assert default.returncode == 0, default.stderr
    assert default.stdout.split() == [
        "False"
    ]  # off, and the deny list is back to empty
    assert configured(CATALYST_ITEM_RESOLVER_ENABLED="true").stdout.split() == ["True"]
    for typo in ("True", "TRUE", "1", "yes", "on", " true", ""):
        shipped = configured(CATALYST_ITEM_RESOLVER_ENABLED=typo)
        assert shipped.returncode == 0 and shipped.stdout.split()[0] == "False", typo
    # a host that sets any deny list, even an empty one, enables nothing by it
    for deny in ("", "issue_nda", "resolve_delegated_item"):
        out = configured(CATALYST_AGENT_DISABLED_ACTIONS=deny)
        assert out.returncode == 0 and out.stdout.split()[0] == "False", deny
    from types import SimpleNamespace

    from config import guards

    shipped = SimpleNamespace(CATALYST_QUALIFICATION_AUTHORITY=None)
    problem = "CATALYST_ITEM_RESOLVER_ENABLED must be true or false"
    for typo in ("on", "True", "1", "yes", ""):
        assert problem in guards.decision_problems(
            shipped, {"CATALYST_ITEM_RESOLVER_ENABLED": typo}
        ), typo
    for value in ("true", "false"):
        assert (
            guards.decision_problems(shipped, {"CATALYST_ITEM_RESOLVER_ENABLED": value})
            == []
        )


def test_a283_the_switch_off_resolves_nothing_even_when_the_action_is_delegated(
    p2, runtime_agent, settings
):
    from accounts.principals import delegated

    settings.CATALYST_ITEM_RESOLVER_ENABLED = False  # the shipped default
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    assert delegated(item_resolver.ACTION)  # Bob holds the role and nothing denies it
    closed = case(stage="closed")
    goes = closed_item(closed)
    stays = closed_item(closed, "human")
    assert sweep_counts() == {item_resolver.DISABLED: 1}
    assert not resolved(goes) and not StaffItemResolution.objects.exists()
    before = (StaffItemResolution.objects.count(), ApplicationEvent.objects.count())
    dry = item_resolver.sweep(dry_run=True)  # a dry run reads, and needs no switch
    assert dry["would_resolve:application_closed:case_terminal"] == 1
    assert dry["application_closed:human_reply_on_terminal_case"] == 1
    assert (
        StaffItemResolution.objects.count(),
        ApplicationEvent.objects.count(),
    ) == before
    assert not resolved(goes) and not resolved(stays)


def test_a283_a_deny_list_naming_another_action_with_the_switch_off_resolves_nothing(
    p2, runtime_agent, settings
):
    settings.CATALYST_ITEM_RESOLVER_ENABLED = False
    for deny in (("issue_nda",), ("answer_from_knowledge_base", "issue_nda"), ()):
        settings.CATALYST_AGENT_DISABLED_ACTIONS = deny
        closed = case(f"deny{len(deny)}@example.test", stage="closed")
        goes = closed_item(closed)
        assert sweep_counts() == {item_resolver.DISABLED: 1}, deny
        assert not resolved(goes)
    assert not StaffItemResolution.objects.exists()


def test_a283_the_switch_on_with_the_action_denied_resolves_nothing(
    p2, runtime_agent, settings
):
    settings.CATALYST_ITEM_RESOLVER_ENABLED = True
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("resolve_delegated_item",)
    closed = case(stage="closed")
    goes = closed_item(closed)
    assert sweep_counts() == {item_resolver.DENIED: 1}
    assert not resolved(goes) and not StaffItemResolution.objects.exists()


def test_a283_the_switch_on_and_the_action_not_denied_resolves_as_bob(
    p2, runtime_agent, settings
):
    settings.CATALYST_ITEM_RESOLVER_ENABLED = True
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("issue_nda",)  # another action
    closed = case(stage="closed")
    goes = closed_item(closed)
    assert sweep_counts()["resolved:application_closed:case_terminal"] == 1
    assert resolved(goes)
    assert StaffItemResolution.objects.get(item=goes).resolved_by == BOB


def test_a283_the_census_command_and_the_digest_print_the_state_beside_the_counts(
    p2, runtime_agent, settings
):
    import json
    from io import StringIO

    from django.core.management import call_command

    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    settings.CATALYST_ITEM_RESOLVER_ENABLED = False
    closed = case(stage="closed")
    goes = closed_item(closed)
    closed_item(closed, "human")
    out = StringIO()
    call_command("catalyst_item_resolver_census", stdout=out)
    report = json.loads(out.getvalue())
    assert report == {
        "state": "disabled",
        "delegated": True,
        "would_resolve": {"application_closed:case_terminal": 1},
        "stay_open": {"application_closed:human_reply_on_terminal_case": 1},
    }
    assert (
        "example.test" not in out.getvalue()
        and str(closed.public_ref) not in out.getvalue()
    )
    assert "Bob's moot-item resolver (disabled), items still open: 2" in (
        coordinator.digest()
    )
    assert not resolved(goes)  # the command and the digest write nothing
    settings.CATALYST_ITEM_RESOLVER_ENABLED = True
    out = StringIO()
    call_command("catalyst_item_resolver_census", stdout=out)
    assert json.loads(out.getvalue())["state"] == "enabled"
    assert "Bob's moot-item resolver (enabled), items still open: 2" in (
        coordinator.digest()
    )
    assert item_resolver.state() == "enabled" and not resolved(goes)


# --- locks ------------------------------------------------------------------------------------------------------------------


def test_a283_an_item_whose_case_another_writer_holds_is_skipped_not_waited_for(env):
    import threading

    closed = case(stage="closed")
    goes = closed_item(closed)
    held, release = threading.Event(), threading.Event()

    def holder():
        from django.db import connection

        try:
            with transaction.atomic():
                Application.objects.select_for_update().get(pk=closed.pk)
                held.set()
                release.wait(30)
        finally:
            connection.close()

    thread = threading.Thread(target=holder)
    thread.start()
    assert held.wait(30)
    try:
        counts = sweep_counts()  # must return at once, not block on the held row
    finally:
        release.set()
        thread.join(30)
    assert counts[item_resolver.LOCK_SKIPPED] == 1 and not resolved(goes)
    assert sweep_counts()["resolved:application_closed:case_terminal"] == 1
    assert resolved(goes)  # the next sweep takes it


def test_a283_the_sweep_evaluates_unlocked_and_locks_only_what_is_resolvable(
    env, monkeypatch
):
    closed = case(stage="closed")
    live = case("linus@example.test")
    closed_item(closed)
    item("application_closed", f"inbound:{uuid.uuid4()}", live)
    locked = []
    original = item_resolver._lock
    monkeypatch.setattr(
        item_resolver, "_lock", lambda pk: locked.append(pk) or original(pk)
    )
    sweep_counts()
    assert len(locked) == 1  # the item that stays open is never locked


# --- the digest -------------------------------------------------------------------------------------------------------------


def test_a283_the_digest_reports_what_bob_resolved_in_the_last_day_by_reason(env):
    from datetime import timedelta

    from django.utils import timezone

    closed = case(stage="closed")
    closed_item(closed)
    agreement = instance(closed)
    item("signing_reminder_failed", f"{agreement.public_id}:1", closed)
    old = item("application_closed", f"inbound:{uuid.uuid4()}", closed)
    StaffItem.objects.filter(pk=old.pk).update(status="resolved")
    StaffItemResolution.objects.create(
        item=old,
        resolution_code="moot_case_terminal",
        resolved_by=BOB,
        resolved_at=timezone.now() - timedelta(days=3),
    )
    assert item_resolver.resolved_recently() == {}
    sweep_counts()
    assert item_resolver.resolved_recently() == {
        "application_closed": 1,
        "signing_reminder_failed": 1,
    }
    text = coordinator.digest()
    assert "Bob resolved (24 h): 2" in text
    assert "  application_closed  1" in text and "  signing_reminder_failed  1" in text


# --- bbl.17: a stale-collector item on a reminder row is moot once the collector is healthy -----------------------------


def stale_row(app, kind, key, *, status="queued"):
    """A reminder-chain action with the key its producer writes and the `collector_stale` item that key names."""
    PendingAction.objects.create(
        kind=kind,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=key,
        idempotency_key=key,
        status=status,
        due_at=Now(),
    )
    return item("collector_stale", key, app)


def collector(*, state="ok", behind=10):
    """The one inbox cursor, set as a collector in that condition would leave it (the app role may update only the
    collector's own columns, so the row is created once and changed in place)."""
    from datetime import timedelta

    from correspondence.models import MailboxCursor

    cursor, _ = MailboxCursor.objects.get_or_create(
        mailbox_ref="applicants", folder="INBOX"
    )
    MailboxCursor.objects.filter(pk=cursor.pk).update(
        state=state,
        complete_through_at=None
        if behind is None
        else Now() - timedelta(seconds=behind),
    )
    return cursor


def action_snapshot():
    return list(
        PendingAction.objects.order_by("pk").values_list("pk", "status", "attempts")
    )


def test_bbl17_a_collector_stale_item_resolves_only_when_the_collector_is_observed_healthy_and_the_action_has_not_failed(
    env, settings
):
    settings.CATALYST_MAIL_POLL_SECONDS = 60  # the shipped cadence: a 180 s window
    settings.CATALYST_MAIL_COLLECTOR_STALE_FACTOR = 3
    app = case()
    question = uuid.uuid4()
    items = [
        stale_row(app, "remind", f"remind:{question}:1"),
        stale_row(app, "escalate_unanswered", f"escalate_unanswered:{question}"),
        stale_row(app, "lapse", f"lapse:question:{question}"),
        # bbl.25.1: the closing row of an agreement that stayed unsigned
        stale_row(app, "lapse", f"lapse:agreement:{uuid.uuid4()}"),
        # bbl.25.13: the closing row after a return
        stale_row(app, "lapse", f"lapse:agreement:{uuid.uuid4()}:2"),
    ]
    assert (
        item_resolver.census()["collector_stale:collector_still_behind"] == 5
    )  # no cursor at all
    for broken in (
        {"behind": 3600},  # really behind the window
        {"state": "blocked"},
        {"state": "resync"},
        {"behind": None},  # never completed a pass
    ):
        collector(**broken)
        assert sweep_counts()["collector_stale:collector_still_behind"] == 5
        assert not any(resolved(i) for i in items)
    assert item_resolver.census()["collector_stale:collector_still_behind"] == 5
    before = action_snapshot()
    collector(behind=10)  # healthy now
    assert item_resolver.census()["collector_stale:resolvable"] == 5
    counts = sweep_counts()
    assert counts["resolved:collector_stale:collector_healthy"] == 5
    assert all(resolved(i) for i in items)
    resolutions = StaffItemResolution.objects.filter(item__in=items)
    assert {r.resolution_code for r in resolutions} == {"moot_collector_healthy"}
    assert {r.resolved_by for r in resolutions} == {BOB}
    assert (
        action_snapshot() == before
    )  # a record only: the actions are untouched and send on their own


def test_bbl17_a_failed_or_missing_action_or_another_key_shape_keeps_the_item_open(
    env, settings
):
    settings.CATALYST_MAIL_POLL_SECONDS = 60
    settings.CATALYST_MAIL_COLLECTOR_STALE_FACTOR = 3
    app = case()
    other = case("linus@example.test")
    question = uuid.uuid4()
    collector(behind=10)
    failed = stale_row(app, "remind", f"remind:{question}:1", status="failed")
    uncertain = stale_row(
        app, "lapse", f"lapse:question:{question}", status="uncertain"
    )
    done = stale_row(
        app, "escalate_unanswered", f"escalate_unanswered:{question}", status="done"
    )
    missing = item("collector_stale", f"remind:{uuid.uuid4()}:2", app)
    key = f"remind:{uuid.uuid4()}:1"
    PendingAction.objects.create(
        kind="remind",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=key,
        idempotency_key=key,
        due_at=Now(),
    )  # the keyed action belongs to a different case than the item below
    elsewhere = item("collector_stale", key, other)
    other_subject = item("collector_stale", f"lapse:mailbox:{uuid.uuid4()}", app)
    no_number = item("collector_stale", f"remind:{uuid.uuid4()}", app)
    no_digit = item("collector_stale", f"lapse:agreement:{uuid.uuid4()}:x", app)
    refused = item("reminder_refused", f"remind:{question}:1", app)
    unrelated = item("collector_pass_failed", f"remind:{uuid.uuid4()}:1", app)
    counts = sweep_counts()
    assert resolved(done)
    for kept in (
        failed,
        uncertain,
        missing,
        elsewhere,
        other_subject,
        no_number,
        no_digit,
        refused,
        unrelated,
    ):
        assert not resolved(kept)
    assert counts["collector_stale:action_failed"] == 1
    assert counts["collector_stale:action_uncertain"] == 1
    assert (
        counts["collector_stale:action_not_found"] == 2
    )  # missing, and the one keyed for another case
    assert counts["collector_stale:key_shape_refused"] == 3
    assert counts["resolved:collector_stale:collector_healthy"] == 1
    assert ("collector_stale", "remind") in item_resolver.ALLOWED
    assert ("reminder_refused", "remind") not in item_resolver.ALLOWED
    assert ("collector_pass_failed", "remind") not in item_resolver.ALLOWED


# --- bbl.25.16: the note of a question that stayed unanswered ---------------------------------------------------------


def unanswered(question, app=None):
    """The note as `reminders.EscalateUnanswered` opens it after the last reminder."""
    return open_item(
        "escalate_unanswered",
        f"question:{question.public_id}",
        application=app or question.application,
        question_id=question.pk,
    )


def answer(question, outcome=""):
    """A reply to the question: with an outcome it is recorded, without one it still waits for its reading."""
    from correspondence.inbound import refresh_question_status

    link = QuestionReplyLink.objects.create(
        question=question, inbound_message=inbound(question.application, "human")
    )
    if outcome:
        QuestionReplyLink.objects.filter(pk=link.pk).update(
            state="applied", outcome=outcome, updated_at=Now()
        )
    refresh_question_status(question)
    return link


@pytest.mark.parametrize(
    ("outcome", "because"),
    [
        ("satisfied", "question_settled"),
        ("withdrawn", "question_settled"),
        ("partial", "question_answered_in_part"),
    ],
)
def test_bbl25_16_the_unanswered_note_closes_once_an_answer_is_recorded(
    env, outcome, because
):
    app = case()
    question = Question.objects.create(application=app, text="Synthetic question?")
    note = unanswered(question)
    assert sweep_counts()["escalate_unanswered:question_still_unanswered"] == 1
    assert not resolved(note)
    if outcome == "withdrawn":  # we took the question back
        Question.objects.filter(pk=question.pk).update(status="withdrawn")
    else:
        answer(question, outcome)
    counts = sweep_counts()
    assert resolved(note)
    assert counts[f"resolved:escalate_unanswered:{because}"] == 1
    row = StaffItemResolution.objects.get(item=note)
    assert (row.resolution_code, row.resolved_by) == (f"moot_{because}", BOB)
    assert not any(k.startswith("resolved:") for k in sweep_counts())  # once


def test_bbl25_16_silence_a_waiting_reply_and_another_question_keep_the_note_open(env):
    from datetime import timedelta

    app, other = case(), case("linus@example.test")

    def question(text, owner=app):
        return Question.objects.create(application=owner, text=text)

    answered = question("Synthetic question one?")
    answer(answered, "satisfied")
    silent = unanswered(question("Synthetic question two?"))
    waiting = question("Synthetic question three?")
    answer(waiting)
    missed = question("Synthetic question four?")
    answer(missed, "not_addressed")
    before = question("Synthetic question five?")
    link = answer(before, "partial")
    beside = question("Synthetic question six?")
    note_beside = unanswered(beside)
    answer(beside, "not_addressed")  # after the note, and still not an answer
    again = question("Synthetic question seven?")
    note_again = unanswered(again)
    answer(again, "partial")
    answer(again)  # a further reply that nobody has read yet
    kept = {
        "question_still_unanswered": [
            silent,
            unanswered(missed),
            unanswered(before),
            note_beside,
        ],
        "reply_awaiting_review": [unanswered(waiting), note_again],
        "question_not_found": [unanswered(answered, other)],
    }
    QuestionReplyLink.objects.filter(pk=link.pk).update(
        updated_at=Now() - timedelta(hours=1)
    )  # answered in part first, silent about the rest afterwards
    longer = item("escalate_unanswered", f"question:{answered.public_id}:1", app)
    another = item("reminder_refused", f"question:{answered.public_id}", app)
    counts = sweep_counts()
    for code, items in kept.items():
        assert counts[f"escalate_unanswered:{code}"] == len(items), code
        assert not any(resolved(i) for i in items), code
    assert counts["escalate_unanswered:key_shape_refused"] == 1
    assert not resolved(longer) and not resolved(another)


@pytest.mark.parametrize(
    ("stage", "because"),
    [
        ("active", "case_active"),
        ("closed", "case_terminal"),
        ("withdrawn", "case_terminal"),
    ],
)
def test_bbl25_16_a_finished_or_active_case_needs_no_answer(env, stage, because):
    app = case()
    note = unanswered(
        Question.objects.create(application=app, text="Synthetic question?")
    )
    to_stage(app, stage)
    counts = sweep_counts()
    assert resolved(note)
    assert counts[f"resolved:escalate_unanswered:{because}"] == 1
