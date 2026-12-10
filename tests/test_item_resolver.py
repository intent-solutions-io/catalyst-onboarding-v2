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
from correspondence.models import StaffItemResolution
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
def env(p2, runtime_agent):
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
    goes = item("application_closed", f"inbound:{uuid.uuid4()}", closed)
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
    human = item(
        "application_closed",
        f"inbound:{inbound(declined, 'human').public_id}",
        declined,
    )
    unclassified = item(
        "application_closed",
        f"inbound:{inbound(declined, '').public_id}",
        declined,
    )
    unreadable = item("application_closed", f"inbound:{uuid.uuid4()}", declined)
    counts = sweep_counts()
    assert not any(resolved(i) for i in (human, unclassified, unreadable))
    assert counts["application_closed:declined_human_reply"] == 3
    assert item_resolver.census()["application_closed:declined_human_reply"] == 3
    assert not StaffItemResolution.objects.exists()


def test_a283_automated_mail_on_a_declined_case_resolves(env):
    declined = declined_case()
    items = [
        item(
            "application_closed",
            f"inbound:{inbound(declined, kind).public_id}",
            declined,
        )
        for kind in ("automatic", "bounce", "own_copy")
    ]
    sweep_counts()
    assert all(resolved(i) for i in items)
    assert (
        StaffItemResolution.objects.get(item=items[0]).resolution_code
        == "moot_case_terminal"
    )


@pytest.mark.parametrize("stage", ["closed", "withdrawn"])
def test_a283_a_human_reply_on_a_non_adverse_terminal_case_resolves(env, stage):
    # `active` (an admitted member) is not a terminal stage, so no application_closed item exists for it; the terminal
    # stages that are not adverse are a withdrawn and an administratively closed case
    case_ = case(stage=stage)
    goes = item(
        "application_closed", f"inbound:{inbound(case_, 'human').public_id}", case_
    )
    sweep_counts()
    assert resolved(goes)


def test_a283_a_resolution_is_the_immutable_record_an_event_and_a_journal_entry(env):
    closed = case(stage="withdrawn")
    goes = item("application_closed", f"inbound:{uuid.uuid4()}", closed)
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
def test_a283_a_signing_reminder_item_is_moot_only_once_the_agreement_moved(
    env, reason
):
    app, other = case(), case("linus@example.test")
    unsigned = instance(app)
    unsigned_item = item(reason, f"{unsigned.public_id}:1", app)
    assert sweep_counts()[f"{reason}:agreement_still_unsigned"] == 1
    assert not resolved(unsigned_item)
    uncertain = instance(other, issue="distribute_uncertain")
    uncertain_item = item(reason, f"{uncertain.public_id}:1", other)
    sweep_counts()
    assert not resolved(uncertain_item)  # an unknown outcome is never "nothing owed"
    AgreementInstance.objects.filter(pk=unsigned.pk).update(
        signing_status="signing_complete_observed"
    )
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


def test_a283_a_signing_reminder_item_on_a_terminal_case_is_moot(env):
    closed = case(stage="closed")
    agreement = instance(closed)
    goes = item("signing_reminder_failed", f"{agreement.public_id}:2", closed)
    sweep_counts()
    assert resolved(goes)


def test_a283_an_operational_blocker_resolves_only_when_its_blocker_predicate_is_false(
    env,
):
    app = case()  # contact verified
    waiting = unverified_case()
    verification_open = item(
        "agent_operational_blocker", f"verification:{uuid.uuid4()}", waiting
    )
    verification_moot = item(
        "agent_operational_blocker", f"verification:{uuid.uuid4()}", app
    )
    withdrawal_open = item(
        "agent_operational_blocker", f"withdrawal:{uuid.uuid4()}", app
    )
    reply_open = item("agent_operational_blocker", f"inbound:{uuid.uuid4()}", app)
    coordinator_open = item(
        "agent_operational_blocker", f"coordinator:{app.public_ref}", app
    )
    counts = sweep_counts()
    assert resolved(verification_moot) and not resolved(verification_open)
    assert not any(resolved(i) for i in (withdrawal_open, reply_open, coordinator_open))
    assert counts["agent_operational_blocker:contact_unverified"] == 1
    assert counts["resolved:agent_operational_blocker:contact_verified"] == 1
    assert counts["agent_operational_blocker:case_not_terminal"] == 2
    assert counts["agent_operational_blocker:case_still_open"] == 1
    # the cases end: a terminal case makes every one of them moot
    to_stage(app, "closed")
    to_stage(waiting, "closed")
    sweep_counts()
    assert all(
        resolved(i)
        for i in (verification_open, withdrawal_open, reply_open, coordinator_open)
    )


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
    assert reasons == {
        "application_closed",
        "contact_verified_existing_workflow",
        "agreement_address_quality",
        "signing_reminder_unavailable",
        "signing_reminder_refused",
        "signing_reminder_failed",
        "agent_operational_blocker",
    }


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
                lambda i, a: item_resolver.Result(True, "case_terminal")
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
    item("application_closed", f"inbound:{uuid.uuid4()}", closed)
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
    stays = item("application_closed", f"inbound:{uuid.uuid4()}", closed)
    assert sweep_counts() == {item_resolver.DENIED: 1}
    assert not resolved(stays)


def test_a283_the_deny_switch_stops_it_and_lifting_it_resolves(env, settings):
    closed = case(stage="closed")
    stays = item("application_closed", f"inbound:{uuid.uuid4()}", closed)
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
    goes = item("application_closed", f"inbound:{uuid.uuid4()}", closed)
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
    goes = item("application_closed", f"inbound:{uuid.uuid4()}", closed)
    stays = item("application_closed", f"inbound:{uuid.uuid4()}", open_case)
    handler, claim = run_sweep()
    handler.run(claim)
    assert resolved(goes) and not resolved(stays)
    assert StaffItemResolution.objects.get(item=goes).resolved_by == BOB
    assert PendingAction.objects.get(pk=claim.id).status == "done"


def test_a283_a_sweep_that_lost_its_lease_resolves_nothing(env):
    closed = case(stage="closed")
    goes = item("application_closed", f"inbound:{uuid.uuid4()}", closed)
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
    item("application_closed", f"inbound:{uuid.uuid4()}", open_case)
    item("agent_operational_blocker", f"coordinator:{open_case.public_ref}", open_case)
    text = coordinator.digest()
    assert "Bob's moot-item resolver, items still open: 2" in text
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
