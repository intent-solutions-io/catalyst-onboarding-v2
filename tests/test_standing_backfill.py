"""a28.9: Bob runs the four allow-listed owner backfills from the coordinator sweep under a standing approval reference
(039 slice N, class 2; section 10.2 row 3).

`workflow.standing_backfill` calls each command's own service function (never `call_command`) over the candidates the
owner command selects, as `agent:bob:standing_backfill`, with the standing reference recorded in code. It runs nothing
unless `CATALYST_STANDING_BACKFILL_ENABLED` is exactly "true", and the deny-only `CATALYST_AGENT_DISABLED_ACTIONS` also
binds it. The resume command's tests are in `test_parity_mxroute` (they need its mail-host fixtures). Synthetic only:
`example.test` addresses and invented references.
"""

import json
import re
import subprocess
import sys
import uuid
from io import StringIO
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from applications.models import ApplicationEvent
from assessments import coordinator
from config import authority
from correspondence import processing
from correspondence.models import AddressChange, InboundMessage, StaffItem
from tests.test_address_change import NEW, counts, hold_before_g
from tests.test_inbound import (  # noqa: F401  (fixtures and helpers)
    collect,
    mailbox,
    p2,
    ready,
    reply,
    sent_question,
    tls,
)
from tests.test_item_resolver import run_sweep
from tests.test_outbound import run_worker
from tests.test_processing import (
    ANSWERED_BY_AGENT,
    INFORMATIONAL,
    _pre_bbl1_resolution,
    _reviewed_reply_without_question,
    held_reply,
    state,
)
from workflow import standing_backfill
from workflow.models import AutomationPause, PendingAction

ROOT = Path(__file__).resolve().parent.parent
BOB = "agent:bob:standing_backfill"
SHIPPED_LIVE = (
    authority.LIVE
)  # `hold_before_g` replaces the live set; the sweep needs the shipped one back
FOUR = (
    "correspondence_retrust",
    "settle_reviewed_replies",
    "provisioning_setup_resume",
    "correspondence_offer_address_change",
)


@pytest.fixture
def on(runtime_agent, settings):
    settings.CATALYST_STANDING_BACKFILL_ENABLED = True  # the shipped default is off
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    return runtime_agent


def sweep():
    return dict(standing_backfill.sweep())


def bob_events(kind):
    return ApplicationEvent.objects.filter(kind=kind, actor_ref=BOB)


# --- the matrix: slice N, class 2, a delegated call, deniable ---------------------------------------------------------------


def test_a289_the_matrix_makes_it_bobs_class_2_action_on_a_delegated_group(
    runtime_agent, settings
):
    from accounts.principals import delegated

    assert authority.tier("run_standing_backfill") == authority.Tier.ADMINISTRATIVE
    assert authority.ACTIONS["run_standing_backfill"][1] == "N"
    assert "N" in authority.LIVE and authority.permitted("run_standing_backfill")
    assert "run_standing_backfill" not in authority.SYSTEM_RUNS
    assert standing_backfill.ACTOR == BOB
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    assert delegated("run_standing_backfill")
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("run_standing_backfill",)
    assert not delegated("run_standing_backfill")


def test_a289_revoking_bobs_role_is_the_owners_off_switch(p2, runtime_agent, settings):
    from accounts.principals import delegated

    settings.CATALYST_STANDING_BACKFILL_ENABLED = True
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    assert delegated(standing_backfill.ACTION)
    owner = p2.committed.connect("owner", autocommit=True)
    bob = get_user_model().objects.get(username=authority.AGENT_USERNAME)
    owner.execute("DELETE FROM accounts_user_groups WHERE user_id = %s", [bob.pk])
    assert not delegated(standing_backfill.ACTION)
    assert sweep() == {standing_backfill.DENIED: 1}


def test_a289_the_standing_reference_is_a_constant_that_cites_the_directive_and_fits_every_owner_command():
    from provisioning import password_welcome

    assert (
        standing_backfill.STANDING_APPROVAL
        == "owner-directive-2026-12-10-039-10.2-row-3"
    )
    pattern = r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}"
    assert re.fullmatch(pattern, standing_backfill.STANDING_APPROVAL)
    assert password_welcome.APPROVAL_REF.fullmatch(standing_backfill.STANDING_APPROVAL)
    # The reference is read from code: no setting, environment variable or argument can change it.
    source = (ROOT / "workflow" / "standing_backfill.py").read_text()
    assert source.count("STANDING_APPROVAL =") == 1


# --- the switch: off by default, exact "true" only, checked before the matrix --------------------------------------------


def configured(**extra):
    """The settings a fresh process computes from the environment, with the two switches removed first."""
    import os

    env_ = {
        k: v
        for k, v in os.environ.items()
        if k
        not in ("CATALYST_AGENT_DISABLED_ACTIONS", "CATALYST_STANDING_BACKFILL_ENABLED")
    }
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import config.settings as s; "
            "print(s.CATALYST_STANDING_BACKFILL_ENABLED, ','.join(s.CATALYST_AGENT_DISABLED_ACTIONS))",
        ],
        cwd=ROOT,
        env={**env_, **extra},
        capture_output=True,
        text=True,
    )


def test_a289_the_switch_is_off_by_default_and_only_the_exact_value_true_enables_it():
    default = configured()
    assert default.returncode == 0, default.stderr
    assert default.stdout.split() == ["False"]  # off, and the deny list is empty
    assert configured(CATALYST_STANDING_BACKFILL_ENABLED="true").stdout.split() == [
        "True"
    ]
    for typo in ("True", "TRUE", "1", "yes", "on", " true", ""):
        shipped = configured(CATALYST_STANDING_BACKFILL_ENABLED=typo)
        assert shipped.returncode == 0 and shipped.stdout.split()[0] == "False", typo
    # a host that sets any deny list, even an empty one, enables nothing by it
    for deny in ("", "issue_nda", "run_standing_backfill"):
        out = configured(CATALYST_AGENT_DISABLED_ACTIONS=deny)
        assert out.returncode == 0 and out.stdout.split()[0] == "False", deny
    from types import SimpleNamespace

    from config import guards

    shipped = SimpleNamespace(CATALYST_QUALIFICATION_AUTHORITY=None)
    problem = "CATALYST_STANDING_BACKFILL_ENABLED must be true or false"
    for typo in ("on", "True", "1", "yes", ""):
        assert problem in guards.decision_problems(
            shipped, {"CATALYST_STANDING_BACKFILL_ENABLED": typo}
        ), typo
    for value in ("true", "false"):
        assert (
            guards.decision_problems(
                shipped, {"CATALYST_STANDING_BACKFILL_ENABLED": value}
            )
            == []
        )


def test_a289_the_switch_off_runs_nothing_even_when_the_action_is_delegated(
    mailbox, runtime_agent, settings
):
    from accounts.principals import delegated

    settings.CATALYST_STANDING_BACKFILL_ENABLED = False  # the shipped default
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    assert delegated(
        standing_backfill.ACTION
    )  # Bob holds the role and nothing denies it
    _, received = held_reply(mailbox, settings)
    before = (ApplicationEvent.objects.count(), PendingAction.objects.count())
    assert sweep() == {standing_backfill.DISABLED: 1}
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert (ApplicationEvent.objects.count(), PendingAction.objects.count()) == before
    assert StaffItem.objects.get(reason_code="reply_unverified").status == "open"
    assert standing_backfill.state() == "disabled"
    # a deny list naming another action, or none, enables nothing
    for deny in (("issue_nda",), ()):
        settings.CATALYST_AGENT_DISABLED_ACTIONS = deny
        assert sweep() == {standing_backfill.DISABLED: 1}, deny
    # the dry run reads and needs no switch
    assert (
        standing_backfill.sweep(dry_run=True)["correspondence_retrust:would_release"]
        == 1
    )
    assert state(received) == ("exception", "reply_unverified", "unverified")


def test_a289_the_deny_list_stops_it_and_lifting_it_runs_it(mailbox, on, settings):
    _, received = held_reply(mailbox, settings)
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("run_standing_backfill",)
    assert sweep() == {standing_backfill.DENIED: 1}
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert not bob_events("inbound_retrusted_by_rule").exists()
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ("issue_nda",)  # another action
    assert sweep()["correspondence_retrust:released"] == 1
    assert state(received)[0] == "awaiting_processing"


def test_a289_the_deny_list_accepts_the_new_action_name_at_start_up():
    start = subprocess.run(
        [sys.executable, "-c", "import config.settings"],
        cwd=ROOT,
        env={
            **__import__("os").environ,
            "CATALYST_AGENT_DISABLED_ACTIONS": "run_standing_backfill",
        },
        capture_output=True,
        text=True,
    )
    assert start.returncode == 0, start.stderr


def test_a289_the_custodians_hold_and_the_restore_hold_stop_every_command(
    mailbox, on, settings, monkeypatch
):
    from tests.support import place_restore_hold
    from workflow import onboarding_guard

    _, received = held_reply(mailbox, settings)
    with monkeypatch.context() as held:
        held.setattr(onboarding_guard, "hold_active", lambda: True)
        assert sweep() == {standing_backfill.IMMEDIATE_HOLD: 1}
    assert state(received) == ("exception", "reply_unverified", "unverified")
    place_restore_hold()  # placed as the owner: the application role may not insert it
    assert sweep() == {standing_backfill.RESTORE_HOLD_ACTIVE: 1}
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert not bob_events("inbound_retrusted_by_rule").exists()
    assert (
        standing_backfill.sweep(
            dry_run=True
        )[  # the dry run is not a write and is not fenced
            "correspondence_retrust:would_release"
        ]
        == 1
    )


# --- the allow-list: exactly four, and nothing else ---------------------------------------------------------------------------


def test_a289_the_allow_list_is_exactly_the_four_commands_and_no_other_command_runs():
    from django.core.management import get_commands

    assert standing_backfill.COMMANDS == FOUR
    assert set(standing_backfill._steps(True)) == set(FOUR)
    assert set(standing_backfill.APPLIED) == set(standing_backfill.EVENTS) == set(FOUR)
    commands = set(get_commands())
    assert set(FOUR) <= commands  # each is a real owner command
    forbidden = {
        name
        for name in commands
        if name.startswith("activate_")
        or any(word in name for word in ("erase", "erasure", "restore"))
        or name in ("catalyst_agent_account", "add_correspondence_staff")
    }
    assert forbidden and not forbidden & set(standing_backfill.COMMANDS)
    source = (ROOT / "workflow" / "standing_backfill.py").read_text()
    assert (
        "call_command" not in source
    )  # a service function each, never a management command
    assert (
        "send_mail" not in source and "smtplib" not in source
    )  # nothing is sent inline


def test_a289_an_excluded_command_is_never_run_by_the_sweep(
    mailbox, on, settings, monkeypatch
):
    """With every allow-listed command idle, the sweep calls nothing else: a command that is not on the list, however
    ready its own state, is not reachable from it."""
    from django.core import management

    ran = []
    real = management.call_command
    monkeypatch.setattr(
        management, "call_command", lambda *a, **k: ran.append(a) or real(*a, **k)
    )
    held_reply(mailbox, settings)
    result = sweep()
    assert result["correspondence_retrust:released"] == 1
    assert ran == []
    assert all(key.split(":")[0] in FOUR for key in result)


# --- correspondence_retrust --------------------------------------------------------------------------------------------------


def test_a289_retrust_runs_only_when_its_predicate_holds_as_bob_and_never_twice(
    mailbox, on, settings, monkeypatch
):
    question, received = held_reply(mailbox, settings)
    with monkeypatch.context() as moved:
        moved.setattr(
            processing, "verified_address", lambda application: "moved@example.test"
        )
        assert sweep()["correspondence_retrust:still_sender_mismatch"] == 1
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert StaffItem.objects.get(reason_code="reply_unverified").status == "open"
    assert not bob_events("inbound_retrusted_by_rule").exists()
    first = sweep()
    assert first["correspondence_retrust:released"] == 1
    received.refresh_from_db()
    assert (received.status, received.trust_decision) == (
        "awaiting_processing",
        "trusted",
    )
    resolution = StaffItem.objects.get(reason_code="reply_unverified").resolution
    assert (resolution.resolution_code, resolution.resolved_by) == (
        "retrusted_by_rule",
        BOB,
    )
    event = bob_events("inbound_retrusted_by_rule").get()
    assert event.actor_type == "agent"
    assert event.data["approval_ref"] == standing_backfill.STANDING_APPROVAL
    assert PendingAction.objects.filter(kind="process_reply").count() == 1
    # a second sweep finds nothing: no duplicate event, resolution or queued processing
    before = (
        ApplicationEvent.objects.count(),
        PendingAction.objects.count(),
        InboundMessage.objects.filter(exception_reason="reply_unverified").count(),
    )
    second = sweep()
    assert "correspondence_retrust:released" not in second
    assert not any(key.startswith("correspondence_retrust:") for key in second)
    assert (
        ApplicationEvent.objects.count(),
        PendingAction.objects.count(),
        InboundMessage.objects.filter(exception_reason="reply_unverified").count(),
    ) == before
    assert PendingAction.objects.filter(kind="process_reply").count() == 1


def test_a289_retrust_waits_while_the_trust_rule_is_not_in_force(mailbox, on, settings):
    held_reply(mailbox, settings)
    settings.CATALYST_REPLY_TRUST = "provider_dmarc"  # the owner command refuses too
    assert sweep()["correspondence_retrust:rule_not_in_force"] == 1
    assert StaffItem.objects.get(reason_code="reply_unverified").status == "open"
    settings.CATALYST_REPLY_TRUST = "sender_and_thread"
    assert sweep()["correspondence_retrust:released"] == 1


def test_a289_retrust_leaves_a_paused_case_and_a_terminal_case_alone(
    mailbox, on, settings
):
    from applications.models import Application
    from applications.stages import transition
    from django.db import transaction

    _, received = held_reply(mailbox, settings)
    AutomationPause.objects.create(  # a pause is cleared only by an audited staff resume: it stays for this test
        subject_type="application",
        subject_id=mailbox.app.public_ref,
        reason="synthetic",
        actor_ref="staff:synthetic",
    )
    assert sweep()["correspondence_retrust:case_held"] == 1
    assert state(received) == ("exception", "reply_unverified", "unverified")
    with transaction.atomic():
        transition(
            mailbox.app.pk,
            (Application.objects.get(pk=mailbox.app.pk).stage,),
            "closed",
            event_kind="synthetic_stage",
            actor_ref="test",
        )
    # a terminal case is not even a candidate (the owner command's selection)
    assert not any(key.startswith("correspondence_retrust:") for key in sweep())
    assert state(received) == ("exception", "reply_unverified", "unverified")


# --- settle_reviewed_replies ---------------------------------------------------------------------------------------------------


def test_a289_settle_keeps_a_reply_waiting_without_response_evidence(mailbox, on):
    received, item = _reviewed_reply_without_question(mailbox)
    _pre_bbl1_resolution(
        item, **ANSWERED_BY_AGENT
    )  # resolved, but no response evidence
    assert sweep()["settle_reviewed_replies:no_response_evidence"] == 1
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert not bob_events("reply_settled_after_review").exists()


def test_a289_settle_runs_only_when_its_predicate_holds_as_bob_and_never_twice(
    mailbox, on
):
    received, item = _reviewed_reply_without_question(mailbox)
    assert (
        sweep()["settle_reviewed_replies:no_resolved_review"] == 1
    )  # the review is still open
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    _pre_bbl1_resolution(
        item, **INFORMATIONAL
    )  # a person recorded that no response is owed
    assert sweep()["settle_reviewed_replies:settled"] == 1
    received.refresh_from_db()
    assert received.status == "processed" and received.processed_at is not None
    event = bob_events("reply_settled_after_review").get()
    assert event.actor_type == "agent"
    assert event.data["approval_ref"] == standing_backfill.STANDING_APPROVAL
    again = sweep()
    assert not any(key.startswith("settle_reviewed_replies:settled") for key in again)
    assert bob_events("reply_settled_after_review").count() == 1


def test_a289_settle_leaves_a_reply_something_still_owns(mailbox, on):
    received, item = _reviewed_reply_without_question(mailbox)
    _pre_bbl1_resolution(item, **INFORMATIONAL)
    PendingAction.objects.create(
        kind="process_reply",
        subject_type="application",
        subject_id=mailbox.app.public_ref,
        input_ref=str(received.public_id),
        idempotency_key="a289-owned",
        status="queued",
    )
    assert sweep()["settle_reviewed_replies:still_owned"] == 1
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert not bob_events("reply_settled_after_review").exists()


# --- correspondence_offer_address_change -------------------------------------------------------------------------------------


def test_a289_the_address_offer_leaves_a_paused_case_alone(mailbox, on, monkeypatch):
    hold_before_g(mailbox, monkeypatch)
    monkeypatch.setattr(authority, "LIVE", SHIPPED_LIVE)
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=mailbox.app.public_ref,
        reason="synthetic",
        actor_ref="staff:synthetic",
    )
    before = counts()
    assert sweep()["correspondence_offer_address_change:case_closed"] == 1
    assert counts() == before and not AddressChange.objects.exists()


def test_a289_the_address_offer_runs_only_when_its_predicate_holds_as_bob_and_never_twice(
    mailbox, on, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    monkeypatch.setattr(authority, "LIVE", SHIPPED_LIVE)
    sent_before = PendingAction.objects.filter(kind="send_staff_message").count()
    assert sweep()["correspondence_offer_address_change:offered"] == 1
    change = AddressChange.objects.get(held_message=held)
    assert change.state == "pending" and change.new_address == NEW
    event = bob_events("address_change_offered_backfill").get()
    assert event.actor_type == "agent"
    assert event.data["approval_ref"] == standing_backfill.STANDING_APPROVAL
    assert event.data["change"] == str(change.public_id)
    # the two confirmation messages are enqueued on the ledger, not sent by the sweep
    assert (
        PendingAction.objects.filter(kind="send_staff_message", status="queued").count()
        == sent_before + 2
    )
    asked, challenge = change.verified_request, change.new_address_challenge
    asked.refresh_from_db()
    challenge.refresh_from_db()
    assert {asked.disposition, challenge.disposition} != {"accepted_by_server"}
    after_first = counts()
    again = sweep()
    assert again["correspondence_offer_address_change:already_offered"] == 1
    assert counts() == after_first
    assert AddressChange.objects.count() == 1
    run_worker()  # the registered send path carries them
    asked.refresh_from_db()
    challenge.refresh_from_db()
    assert {asked.disposition, challenge.disposition} == {"accepted_by_server"}


def test_a289_the_address_offer_is_refused_when_the_delegation_is_withdrawn(
    mailbox, on, monkeypatch
):
    held = hold_before_g(mailbox, monkeypatch)
    monkeypatch.setattr(authority, "LIVE", SHIPPED_LIVE - {"G"})
    before = counts()
    assert sweep()["correspondence_offer_address_change:start_refused"] == 1
    assert counts() == before and not AddressChange.objects.exists()
    held.refresh_from_db()
    assert held.exception_reason == "sender_mismatch"


# --- bounds: a cap per command, and failure isolation -----------------------------------------------------------------------


def test_a289_the_cap_per_command_defers_the_rest_to_the_next_sweep(
    mailbox, on, settings, monkeypatch
):
    held_reply(mailbox, settings)
    held_reply(mailbox, settings)
    assert len(standing_backfill.retrust_candidates()) == 2
    monkeypatch.setattr(standing_backfill, "MAX_APPLIED", 1)
    first = sweep()
    assert first["correspondence_retrust:released"] == 1
    assert first["correspondence_retrust:deferred_to_next_sweep"] == 1
    assert len(standing_backfill.retrust_candidates()) == 1
    second = sweep()
    assert second["correspondence_retrust:released"] == 1
    assert "correspondence_retrust:deferred_to_next_sweep" not in second
    assert bob_events("inbound_retrusted_by_rule").count() == 2


def test_a289_one_failing_item_is_rolled_back_and_the_others_go_on(
    mailbox, on, settings, monkeypatch
):
    held_reply(mailbox, settings)
    held_reply(mailbox, settings)
    first, second = standing_backfill.retrust_candidates()
    real = processing.admit_trusted_reply

    def flaky(message, application, questions):
        if message.pk == first:
            raise RuntimeError("synthetic failure carrying ada@example.test")
        return real(message, application, questions)

    monkeypatch.setattr(processing, "admit_trusted_reply", flaky)
    result = sweep()
    assert result["correspondence_retrust:check_failed:RuntimeError"] == 1
    assert result["correspondence_retrust:released"] == 1
    assert not any(
        "example.test" in key for key in result
    )  # the type only, never the text
    failed = InboundMessage.objects.get(pk=first)
    assert (failed.status, failed.exception_reason) == ("exception", "reply_unverified")
    assert (
        StaffItem.objects.filter(reason_code="reply_unverified", status="open").count()
        == 1
    )  # the failed item's savepoint rolled back its trust write and its resolution
    assert InboundMessage.objects.get(pk=second).status == "awaiting_processing"
    assert bob_events("inbound_retrusted_by_rule").count() == 1


# --- the coordinator sweep, the census and the digest ----------------------------------------------------------------------


def test_a289_the_reconcile_sweep_runs_the_backfills_as_bob_in_its_fenced_finish(
    mailbox, on, settings
):
    _, received = held_reply(mailbox, settings)
    handler, claim = run_sweep()
    handler.run(claim)
    received.refresh_from_db()
    assert received.status == "awaiting_processing"
    assert bob_events("inbound_retrusted_by_rule").count() == 1
    assert PendingAction.objects.get(pk=claim.id).status == "done"


def test_a289_a_sweep_that_lost_its_lease_runs_nothing(mailbox, on, settings):
    _, received = held_reply(mailbox, settings)
    handler, claim = run_sweep()
    PendingAction.objects.filter(pk=claim.id).update(lease_token=uuid.uuid4())
    handler.run(claim)  # the fence fails and the step's writes roll back with it
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert not bob_events("inbound_retrusted_by_rule").exists()
    assert StaffItem.objects.get(reason_code="reply_unverified").status == "open"


def test_a289_the_census_command_and_the_digest_print_the_state_beside_the_counts(
    mailbox, runtime_agent, settings
):
    settings.CATALYST_AGENT_DISABLED_ACTIONS = ()
    settings.CATALYST_STANDING_BACKFILL_ENABLED = False
    _, received = held_reply(mailbox, settings)
    before = (ApplicationEvent.objects.count(), PendingAction.objects.count())
    out = StringIO()
    call_command("catalyst_standing_backfill_census", stdout=out)
    report = json.loads(out.getvalue())
    assert report == {
        "state": "disabled",
        "delegated": True,
        "commands": list(FOUR),
        "would_run": {"correspondence_retrust:would_release": 1},
        "stay_held": {},
    }
    assert "example.test" not in out.getvalue()
    assert str(mailbox.app.public_ref) not in out.getvalue()
    text = coordinator.digest()
    assert "Bob's standing backfills (disabled), run (24 h): 0" in text
    assert "correspondence_retrust  ran 0, candidates now 1" in text
    assert "settle_reviewed_replies  ran 0, candidates now 0" in text
    assert (ApplicationEvent.objects.count(), PendingAction.objects.count()) == before
    assert state(received) == ("exception", "reply_unverified", "unverified")
    settings.CATALYST_STANDING_BACKFILL_ENABLED = True
    out = StringIO()
    call_command("catalyst_standing_backfill_census", stdout=out)
    assert json.loads(out.getvalue())["state"] == "enabled"
    sweep()
    text = coordinator.digest()
    assert "Bob's standing backfills (enabled), run (24 h): 1" in text
    assert "correspondence_retrust  ran 1, candidates now 0" in text
    assert "ada@example.test" not in text


def test_a289_the_owner_commands_still_select_and_record_as_the_owner(
    mailbox, runtime_agent, settings
):
    """The owner command and Bob share the selection and the service function, and nothing about the owner's run
    changed: the defaults still record the owner's actor and system actor type."""
    _, received = held_reply(mailbox, settings)
    out = StringIO()
    call_command(
        "correspondence_retrust",
        "--apply",
        "--approval-ref",
        "owner-go-synthetic",
        stdout=out,
    )
    assert json.loads(out.getvalue())["outcomes"] == {"released": 1}
    event = ApplicationEvent.objects.get(kind="inbound_retrusted_by_rule")
    assert event.actor_ref == processing.RETRUST_ACTOR and event.actor_type == "system"
    assert event.data["approval_ref"] == "owner-go-synthetic"
    assert not bob_events("inbound_retrusted_by_rule").exists()
