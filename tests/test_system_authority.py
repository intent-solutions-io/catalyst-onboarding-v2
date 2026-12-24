"""a28.5: the system-run onboarding actions are Bob's delegated actions in one authority matrix (039 slice K).

NDA issue, User Agreement issue, the company countersignature, the automatic mailbox release and the one-time-password
delivery used to run with no `config/authority.py` entry, so the matrix's default put them at Tier 3 while 039 section 3
lists issuing approved agreements as Tier 2. They are now Tier 2 entries, each with Bob's sub-role (`agent:bob:<policy>`).

- each action resolves through the matrix to Bob at its 039 tier;
- the actor strings the code stores (`pending_action:<id>`, `auto-release`) are unchanged, because the duplicate-onboarding
  guards and every row written before this change match them; `authority.accountable_actor` maps them to Bob;
- each service consults the matrix at its effect boundary and, when the matrix refuses, waits (held or queued for a
  recheck) without taking the effect, then proceeds once the matrix allows it again;
- `acknowledge_correspondence` and `ask_follow_up_question` were entries no code consulted; they are retired, and a
  scan fails when a live entry is never consulted;
- no Tier 3 action is delegated or system-run.

Synthetic only: the local fakes, `example.test` addresses.
"""

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.conf import settings as django_settings
from django.core import mail
from django.utils import timezone

from accounts.principals import delegated
from agreements import completion, countersign, handlers
from applications.models import Application, ApplicationEvent
from config import authority
from correspondence.models import StaffItem
from provisioning import auto_release, credentials, password_welcome
from provisioning.models import CredentialSetup, ProvisioningRequest
from tests.test_countersign_release import (  # noqa: F401  (fixture chain and helpers)
    applicant_signs,
    cs,
    due_now,
    schedule,
    trpc,
)
from tests.test_parity_mxroute import (  # noqa: F401  (fixture chain and helpers)
    mx,
    otp,
    password_template,
)
from workflow import ledger
from tests.test_provisioning import (  # noqa: F401  (fixture chain and helpers)
    a,
    activate,
    admitted,
    approve,
    approved,
    c,
    complete,
    d,
    ev,
    g,
    grant,
    h,
    issued,
    k,
    nda,
    of,
    p2,
    pv,
    run_worker,
    sign_and_settle,
    tls,
)
from workflow.models import PendingAction

ROOT = Path(__file__).resolve().parent.parent
ACTIONS = (
    "issue_nda",
    "issue_user_agreement",
    "countersign_agreement",
    "release_mailbox",
    "deliver_one_time_password",
)
# The Tier 3 list of 039 section 3 / config.authority, spelled out so that adding to or removing from it is a
# reviewed change to this test.
RESERVED = {
    "decline_application",
    "change_agreement_terms",
    "interpret_agreement_terms",
    "resolve_identity_conflict",
    "act_on_fraud_or_security_concern",
    "employment_or_contractor_selection",
    "compensation_or_commercial_commitment",
    "policy_exception",
    "resolve_material_evidence_conflict",
}
# Entries no code consults and that this bead does not touch: slices B and C are absent from LIVE, and 039 section 9 says
# a matrix change alone does not switch those services. The scan fails if one starts being consulted (stale entry here)
# or if any other entry is never consulted.
KNOWN_UNCONSULTED = {
    "requeue_provider_failure",
    "recover_failed_assessment",
    "reassess_on_new_marker_set",
}


def without_slice_k(monkeypatch):
    live = authority.LIVE
    monkeypatch.setattr(authority, "LIVE", live - {"K"})
    return live


# --- the matrix ----------------------------------------------------------------------------------------------------


def test_a285_each_system_action_resolves_to_bob_at_its_039_tier():
    """Tier 2 is 039 section 3's "advance an eligible applicant through authorized stages; issue approved NDA
    invitations": NDA and User Agreement issue (issuing approved agreements), the company countersignature of those
    approved agreements, the release that advances the applicant to the mailbox, and the delivery of the first credential
    for the mailbox just created."""
    # bbl.12 adds Bob's release of held rows (slice L); it is tested with its own sweep in tests/test_held_release.py
    assert (
        set(authority.SYSTEM_RUNS)
        == set(ACTIONS)
        | {
            "release_held_wait",
            "reset_member_password",  # dy7.11.3 (slice O), its tier, actor and kind in tests/test_member_reset.py
        }
    )
    policies = set()
    for action in ACTIONS:
        assert authority.tier(action) == authority.Tier.DELEGATED
        assert authority.ACTIONS[action][1] == "K" and "K" in authority.LIVE
        assert authority.permitted(action)
        assert authority.system_permitted(action)
        policy = authority.SYSTEM_RUNS[action].policy
        policies.add(policy)
        assert authority.system_actor(action) == f"agent:bob:{policy}"
        assert authority.system_actor(action).startswith("agent:bob:")
        # Bob's account grants never authorize a system policy, and a system policy needs no account.
        assert not delegated(action)
    assert len(policies) == len(
        ACTIONS
    )  # one sub-role each, so a receipt names the action
    # The decision record naming every system-run action is checked in tests/test_staff_roles.py (docs lane).


def test_a285_the_matrix_names_the_real_ledger_kinds():
    handler_kinds = django_settings.CATALYST_ACTION_HANDLERS
    expected = {
        "issue_nda": handlers.ISSUE_NDA,
        "issue_user_agreement": completion.ADVANCE,
        "countersign_agreement": countersign.COUNTERSIGN,
        "release_mailbox": auto_release.AUTO_RELEASE,
        "deliver_one_time_password": credentials.OTP_WELCOME,
    }
    for action, kind in expected.items():
        assert authority.SYSTEM_RUNS[action].kind == kind
        assert kind in handler_kinds  # a kind without a handler is never claimed
    assert countersign.ACTION == "countersign_agreement"
    assert auto_release.ACTION == "release_mailbox"
    assert password_welcome.ACTION == "deliver_one_time_password"
    assert authority.ISSUE_ACTIONS == {
        "nda": "issue_nda",
        "user_agreement": "issue_user_agreement",
    }
    assert authority.issue_action("something_new") == ""  # Tier 3 by default: it waits


def test_a285_the_recorded_actors_resolve_to_bob_and_nothing_else_does():
    assert auto_release.ACTOR == "auto-release"  # stored strings are unchanged
    assert authority.accountable_actor(auto_release.ACTOR) == "agent:bob:auto_release"
    for action in (
        "issue_nda",
        "countersign_agreement",
        "deliver_one_time_password",
    ):
        kind = authority.SYSTEM_RUNS[action].kind
        assert authority.accountable_actor(
            "pending_action:41", kind=kind
        ) == authority.system_actor(action)
    advance = completion.ADVANCE
    assert (
        authority.accountable_actor(
            "pending_action:41", kind=advance, agreement_type="user_agreement"
        )
        == "agent:bob:issue_user_agreement"
    )
    assert (
        authority.accountable_actor(
            "pending_action:41", kind=advance, agreement_type="nda"
        )
        == "agent:bob:issue_nda"
    )
    for recorded, extra in (
        ("pending_action:41", {"kind": "send_message"}),  # not a system-run action
        ("pending_action:41", {"kind": advance, "agreement_type": "other"}),
        ("pending_action:41", {}),
        ("staff:7", {"kind": handlers.ISSUE_NDA}),  # a person is never mapped to Bob
        ("owner_command", {}),
        ("", {}),
    ):
        assert authority.accountable_actor(recorded, **extra) == ""


def test_a285_the_system_check_is_source_level_and_deny_only(settings):
    for action in ACTIONS:
        settings.CATALYST_AGENT_DISABLED_ACTIONS = (action,)
        assert not authority.system_permitted(
            action
        )  # the deny-only switch binds system policies too
        assert all(
            authority.system_permitted(other) for other in ACTIONS if other != action
        )
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    assert not authority.system_permitted(
        "routine_admit"
    )  # a delegated action is not a system-run one
    assert not authority.system_permitted("decline_application")
    assert not authority.system_permitted("unknown_future_action")


def test_a285_no_reserved_tier_3_action_is_delegated_or_system_run(monkeypatch):
    human = {a for a, (t, _) in authority.ACTIONS.items() if t == authority.Tier.HUMAN}
    assert human == RESERVED  # the reserved list is exactly this
    monkeypatch.setattr(authority, "LIVE", frozenset("ABCDEFGHIJK"))
    for action in RESERVED | {"disclose_credential", "sign_for_the_owner"}:
        assert authority.tier(action) == authority.Tier.HUMAN
        assert not authority.permitted(action)
        assert not authority.system_permitted(action)
        assert not delegated(action)
        assert authority.accountable_actor("pending_action:1", kind=action) == ""
    assert not set(authority.SYSTEM_RUNS) & RESERVED
    assert all(
        authority.tier(a) <= authority.Tier.DELEGATED for a in authority.SYSTEM_RUNS
    )
    # a human-reserved name can never be added to the system-run registry and still be permitted
    monkeypatch.setitem(
        authority.SYSTEM_RUNS, "decline_application", authority.SystemRun("x", "x", "x")
    )
    assert not authority.system_permitted("decline_application")


def test_a285_the_dead_entries_are_retired_not_delegated(settings):
    retired = {"acknowledge_correspondence", "ask_follow_up_question"}
    assert authority.RETIRED_ACTIONS == retired
    for action in retired:
        assert action not in authority.ACTIONS
        assert (
            authority.tier(action) == authority.Tier.HUMAN
        )  # an unlisted name is a person's
        assert not authority.permitted(action)
        assert not delegated(action)

    # the deny-only setting still starts with a retired name (a host that listed one keeps booting), still refuses an
    # unknown one, and accepts a system-run action
    def start(names):
        return subprocess.run(
            [sys.executable, "-c", "import config.settings"],
            cwd=ROOT,
            env={**os.environ, "CATALYST_AGENT_DISABLED_ACTIONS": names},
            capture_output=True,
            text=True,
        )

    assert start("ask_follow_up_question,acknowledge_correspondence").returncode == 0
    assert start("issue_nda,countersign_agreement").returncode == 0
    refused = start("no_such_action")
    assert refused.returncode != 0 and "unknown action" in refused.stderr


def test_a285_every_live_entry_is_consulted_by_a_service_or_a_known_gap():
    """An entry no service consults is a promise nothing keeps. Consulted means the quoted name appears in code other than
    the matrix and the settings that validate against it."""
    sources = {}
    for path in ROOT.rglob("*.py"):
        parts = path.relative_to(ROOT).parts
        if (
            parts[0] in {"tests", ".claude", ".git", "migrations"}
            or "migrations" in parts
        ):
            continue
        if path.name in {"authority.py", "settings.py"}:
            continue
        sources[path] = path.read_text()
    blob = "\n".join(sources.values())
    # Agreement issue is consulted by type: the advance asks `authority.issue_action(<type key>)`.
    by_type = (
        set(authority.ISSUE_ACTIONS.values())
        if "authority.issue_action(" in blob
        else set()
    )
    unconsulted = {
        action
        for action, (tier, _) in authority.ACTIONS.items()
        if tier < authority.Tier.HUMAN
        and action not in by_type
        and not re.search(rf"[\"']{re.escape(action)}[\"']", blob)
    }
    assert unconsulted == KNOWN_UNCONSULTED, sorted(unconsulted ^ KNOWN_UNCONSULTED)


# --- the services consult the matrix ---------------------------------------------------------------------------------


def stored_actor(app, kind, action):
    """The actor string a real event on this path carries, and what the matrix says it is."""
    event = app.events.filter(kind=kind).order_by("-id").first()
    assert event is not None
    return event.actor_ref, authority.accountable_actor(
        event.actor_ref, kind=action.kind, agreement_type="user_agreement"
    )


def test_a285_nda_issue_waits_while_the_matrix_refuses_then_issues_as_bob(
    g, monkeypatch
):
    app = admitted(g, monkeypatch)
    approve(g)
    activate()
    live = without_slice_k(monkeypatch)
    run_worker()
    row = PendingAction.objects.get(kind="issue_nda")
    assert (
        row.status == "held" and row.last_error == "outside_authority"
    )  # a wait, never done or failed
    assert (
        not row.completed_at and row.attempts == 0
    )  # the refusal did not use an attempt
    assert not g.fake.requests  # nothing reached the provider
    assert Application.objects.get(pk=app.pk).stage == "admitted"
    assert app.events.filter(
        kind="agreement_issue_refused", data__reason="outside_authority"
    ).exists()
    monkeypatch.setattr(authority, "LIVE", live)
    activate()  # the owner's command releases the held row, as for any other refusal
    run_worker()
    instance = nda(app)
    assert instance.issue_status == "issued"
    recorded, bob = stored_actor(app, "agreements_started", row)
    assert recorded == f"pending_action:{row.id}"  # the stored string is unchanged ...
    assert bob == "agent:bob:issue_nda"  # ... and is Bob's


def test_a285_user_agreement_issue_waits_while_the_matrix_refuses_then_issues_as_bob(
    pv, monkeypatch
):
    app = issued(pv, monkeypatch)
    live = without_slice_k(monkeypatch)
    sign_and_settle(pv, app, "nda")
    advance = (
        PendingAction.objects.filter(kind=completion.ADVANCE).order_by("-id").first()
    )
    assert advance.status == "held" and advance.last_error == "outside_authority"
    assert not of(app, "user_agreement").exists()  # nothing was issued
    assert Application.objects.get(pk=app.pk).stage == "agreements"
    monkeypatch.setattr(authority, "LIVE", live)
    completion.enqueue_advance(Application.objects.get(pk=app.pk))
    run_worker()
    assert of(app, "user_agreement").get().issue_status == "issued"
    row = PendingAction.objects.filter(kind=completion.ADVANCE).order_by("-id").first()
    recorded = f"pending_action:{row.id}"
    assert app.events.filter(actor_ref=recorded).exists()
    assert (
        authority.accountable_actor(
            recorded, kind=row.kind, agreement_type="user_agreement"
        )
        == "agent:bob:issue_user_agreement"
    )


def test_a285_countersign_waits_while_the_matrix_refuses_then_signs_as_bob(
    cs, monkeypatch
):
    app = issued(cs, monkeypatch)
    live = without_slice_k(monkeypatch)
    applicant_signs(cs, app)
    from tests.test_agreement_completion import reads_now

    reads_now()  # the read shows the applicant signed: the countersignature is queued and runs
    row = PendingAction.objects.get(kind=countersign.COUNTERSIGN)
    assert row.status == "held" and row.last_error == "outside_authority"
    assert not trpc(cs, "envelope.field.sign") and not trpc(
        cs, "recipient.completeDocumentWithToken"
    )  # nothing was signed
    assert not app.events.filter(kind="agreement_countersigned").exists()
    monkeypatch.setattr(authority, "LIVE", live)
    PendingAction.objects.filter(pk=row.pk).update(
        status="queued", due_at=timezone.now()
    )
    run_worker()
    assert len(trpc(cs, "envelope.field.sign")) == 1
    recorded, bob = stored_actor(app, "agreement_countersigned", row)
    assert recorded == f"pending_action:{row.id}"
    assert bob == "agent:bob:countersign"


def test_a285_the_countersign_write_boundary_also_consults_the_matrix(cs, monkeypatch):
    """`provider.countersign` checks before every write; a refusal there queues the row for a read first."""
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    from agreements.models import AgreementInstance

    instance = AgreementInstance.objects.select_related("application").get(
        pk=instance.pk
    )
    row = PendingAction.objects.create(
        kind=countersign.COUNTERSIGN,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(instance.public_id),
        idempotency_key="synthetic:a285:write-boundary",
    )
    claim = SimpleNamespace(
        id=row.id, subject_id=app.public_ref, input_ref=row.input_ref, kind=row.kind
    )
    monkeypatch.setattr(ledger, "fence", lambda *args, **kwargs: None)
    action = countersign.CountersignAgreement()
    action._check_before_write(claim)  # allowed: nothing raised
    without_slice_k(monkeypatch)
    with pytest.raises(countersign._DispatchHeld, match="outside_authority"):
        action._check_before_write(claim)


def test_a285_the_automatic_release_waits_while_the_matrix_refuses_then_releases_as_bob(
    pv, monkeypatch, settings
):
    app = complete(pv, monkeypatch)
    settings.CATALYST_RELEASE_MODE = "automatic"
    assert schedule()["auto_release_queued"] == 1
    live = without_slice_k(monkeypatch)
    run_worker()
    row = PendingAction.objects.get(kind=auto_release.AUTO_RELEASE)
    assert row.status == "queued" and row.last_error == "outside_authority"
    assert not ProvisioningRequest.objects.filter(
        application=app
    ).exists()  # no release, no approval
    refusals = StaffItem.objects.filter(
        application=app, reason_code=auto_release.ITEM, status="open"
    )
    assert list(refusals.values_list("dedupe_key", flat=True)) == [
        f"auto_release:{app.public_ref}:outside_authority"
    ]
    assert (
        PendingAction.objects.get(kind="provision").status == "held"
    )  # the owner's hold is untouched
    monkeypatch.setattr(authority, "LIVE", live)
    due_now(auto_release.AUTO_RELEASE)
    run_worker()
    request = ProvisioningRequest.objects.get(application=app)
    assert (
        request.approved_by == auto_release.ACTOR == "auto-release"
    )  # stored string unchanged
    released = ApplicationEvent.objects.get(
        application=app, kind="provisioning_released"
    )
    assert released.actor_ref == "auto-release"
    assert authority.accountable_actor(released.actor_ref) == "agent:bob:auto_release"
    assert authority.accountable_actor(request.approved_by) == "agent:bob:auto_release"
    assert not StaffItem.objects.filter(
        application=app, reason_code=auto_release.ITEM, status="open"
    ).exists()


def test_a285_the_one_time_password_delivery_waits_while_the_matrix_refuses_then_sends_as_bob(
    otp, monkeypatch
):
    password_template(otp)
    app, request = approved(otp, monkeypatch)
    live = without_slice_k(monkeypatch)
    sent_before = len(mail.outbox)
    run_worker()
    row = PendingAction.objects.get(kind=credentials.OTP_WELCOME)
    assert row.status == "held" and row.last_error == "outside_authority"
    assert (
        otp.imap.logins == 0 and len(mail.outbox) == sent_before
    )  # no password set, none sent
    assert "PATCH" not in [m for m, _ in otp.stub.calls]
    assert [
        (s.mode, s.state) for s in CredentialSetup.objects.filter(request=request)
    ] == [("one_time_password", "invitation_pending")]  # the series is untouched
    monkeypatch.setattr(authority, "LIVE", live)
    PendingAction.objects.filter(pk=row.pk).update(
        status="queued", due_at=timezone.now()
    )
    run_worker()
    assert otp.imap.logins == 1 and len(mail.outbox) == sent_before + 1
    assert mail.outbox[-1].to == ["ada@example.test"]
    sent = app.events.filter(kind="provisioning_welcome_password_sent").get()
    assert sent.actor_ref == f"pending_action:{row.id}"
    assert (
        authority.accountable_actor(sent.actor_ref, kind=row.kind)
        == "agent:bob:password_welcome"
    )


def release_outside_authority(row):
    from workflow import release_held

    outcome = release_held.release(
        row.pk,
        hold="outside_authority",
        by=release_held.OWNER,
        apply=True,
        approval_ref="synthetic-ref",
    )
    assert outcome.released, outcome
    return PendingAction.objects.get(pk=row.pk)


def test_bbl12_a_real_nda_hold_then_release_leaves_the_attempt_count_where_it_was(
    g, monkeypatch
):
    app = admitted(g, monkeypatch)
    approve(g)
    activate()
    live = without_slice_k(monkeypatch)
    PendingAction.objects.filter(kind="issue_nda").update(
        attempts=1
    )  # one earlier attempt
    run_worker()
    row = PendingAction.objects.get(kind="issue_nda")
    assert (row.status, row.last_error, row.attempts) == (
        "held",
        "outside_authority",
        1,
    )
    monkeypatch.setattr(authority, "LIVE", live)
    row = release_outside_authority(row)
    assert (row.status, row.attempts) == ("queued", 1)  # not refunded a second time
    run_worker()
    assert nda(app).issue_status == "issued"


def test_bbl12_a_real_password_welcome_hold_then_release_leaves_the_attempt_count_where_it_was(
    otp, monkeypatch
):
    password_template(otp)
    approved(otp, monkeypatch)
    live = without_slice_k(monkeypatch)
    run_worker()  # the row is created by an earlier step and held on its first claim
    row = PendingAction.objects.get(kind=credentials.OTP_WELCOME)
    assert (row.status, row.last_error, row.attempts) == (
        "held",
        "outside_authority",
        0,
    )
    # One earlier attempt, then the same hold again: the count is 1 before the claim and 1 after the hold.
    PendingAction.objects.filter(pk=row.pk).update(
        status="queued", due_at=timezone.now(), attempts=1
    )
    run_worker()
    row = PendingAction.objects.get(pk=row.pk)
    assert (row.status, row.last_error, row.attempts) == (
        "held",
        "outside_authority",
        1,
    )
    monkeypatch.setattr(authority, "LIVE", live)
    row = release_outside_authority(row)
    assert (row.status, row.attempts) == ("queued", 1)


def test_bbl12_a_real_advance_hold_then_release_leaves_the_attempt_count_where_it_was(
    pv, monkeypatch
):
    app = issued(pv, monkeypatch)
    live = without_slice_k(monkeypatch)
    sign_and_settle(pv, app, "nda")
    advance = (
        PendingAction.objects.filter(kind=completion.ADVANCE).order_by("-id").first()
    )
    assert (advance.status, advance.last_error) == ("held", "outside_authority")
    # This hold path does not refund: the claim's attempt stands, so the release gives that one back.
    assert advance.attempts == 1
    monkeypatch.setattr(authority, "LIVE", live)
    advance = release_outside_authority(advance)
    assert (advance.status, advance.attempts) == ("queued", 0)


def test_bbl12_a_real_countersign_hold_then_release_leaves_the_attempt_count_where_it_was(
    cs, monkeypatch
):
    app = issued(cs, monkeypatch)
    live = without_slice_k(monkeypatch)
    applicant_signs(cs, app)
    from tests.test_agreement_completion import reads_now

    reads_now()
    row = PendingAction.objects.get(kind=countersign.COUNTERSIGN)
    assert (row.status, row.last_error) == ("held", "outside_authority")
    assert row.attempts == 1  # a plain HELD finish: the claim's attempt stands
    monkeypatch.setattr(authority, "LIVE", live)
    row = release_outside_authority(row)
    assert (row.status, row.attempts) == ("queued", 0)


def test_a285_the_deny_switch_holds_a_system_action_like_a_matrix_refusal(
    g, monkeypatch, settings
):
    app = admitted(g, monkeypatch)
    approve(g)
    activate()
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("issue_nda",)
    run_worker()
    row = PendingAction.objects.get(kind="issue_nda")
    assert row.status == "held" and row.last_error == "outside_authority"
    assert not g.fake.requests
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    activate()
    run_worker()
    assert nda(app).issue_status == "issued"
