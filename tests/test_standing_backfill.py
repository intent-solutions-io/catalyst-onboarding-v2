"""a28.9: Bob runs the four allow-listed owner backfills from the coordinator sweep under a standing approval reference
(039 slice N, class 2; section 10.2 row 3).

`workflow.standing_backfill` calls each command's own service function (never `call_command`) over the candidates the
owner command selects, as `agent:bob:standing_backfill`, with the standing reference recorded in code. It runs nothing
for a command named in `CATALYST_STANDING_BACKFILL_COMMANDS` (a positive list, default empty), and the deny-only
`CATALYST_AGENT_DISABLED_ACTIONS` also binds it. The resume command's tests are in `test_parity_mxroute` (they need its mail-host fixtures). Synthetic only:
`example.test` addresses and invented references.
"""

import json
import re
import subprocess
import sys
import threading
import uuid
from datetime import timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from applications.models import Application, ApplicationEvent
from assessments import coordinator
from config import authority
from correspondence import processing
from correspondence.models import AddressChange, InboundMessage, StaffItem
from tests.test_address_change import NEW, counts, hold, hold_before_g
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


@pytest.fixture(autouse=True)
def fresh_memory():
    standing_backfill.reset_memory()  # keys are row ids, which a reset database reuses
    yield
    standing_backfill.reset_memory()


@pytest.fixture
def on(runtime_agent, settings):
    settings.CATALYST_STANDING_BACKFILL_COMMANDS = (
        FOUR  # the shipped default names none
    )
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

    settings.CATALYST_STANDING_BACKFILL_COMMANDS = FOUR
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


# --- the positive list: empty by default, exact names only, checked before the matrix ----------------------------------------


def configured(**extra):
    """The settings a fresh process computes from the environment, with the switches removed first."""
    import os

    env_ = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "CATALYST_AGENT_DISABLED_ACTIONS",
            "CATALYST_STANDING_BACKFILL_COMMANDS",
            "CATALYST_STANDING_BACKFILL_MAX_AGE_SECONDS",
        )
    }
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import config.settings as s; "
            "print(s.CATALYST_STANDING_BACKFILL_COMMANDS, s.CATALYST_STANDING_BACKFILL_MAX_AGE_SECONDS, "
            "','.join(s.CATALYST_AGENT_DISABLED_ACTIONS))",
        ],
        cwd=ROOT,
        env={**env_, **extra},
        capture_output=True,
        text=True,
    )


def test_a289_the_list_is_empty_by_default_and_the_guard_refuses_any_unlisted_name():
    default = configured()
    assert default.returncode == 0, default.stderr
    assert default.stdout.split() == [
        "()",
        str(14 * 86400),
    ]  # nothing named: nothing runs
    named = configured(CATALYST_STANDING_BACKFILL_COMMANDS="correspondence_retrust")
    assert named.stdout.split()[0] == "('correspondence_retrust',)"
    # a host that sets any deny list, even an empty one, names nothing by it
    for deny in ("", "issue_nda", "run_standing_backfill"):
        out = configured(CATALYST_AGENT_DISABLED_ACTIONS=deny)
        assert out.returncode == 0 and out.stdout.split()[:2] == [
            "()",
            str(14 * 86400),
        ], deny
    for bad in ("0", "-5", "soon"):
        refused = configured(CATALYST_STANDING_BACKFILL_MAX_AGE_SECONDS=bad)
        assert refused.returncode != 0, bad
    from types import SimpleNamespace

    from config import guards

    shipped = SimpleNamespace(CATALYST_QUALIFICATION_AUTHORITY=None)
    for typo in (
        "activate_provisioning",
        "Correspondence_Retrust",
        "correspondence_retrust settle_reviewed_replies",
        "all",
        "correspondence_retrust,erase_applicant",
    ):
        problems = guards.decision_problems(
            shipped, {"CATALYST_STANDING_BACKFILL_COMMANDS": typo}
        )
        assert any("not allow-listed" in p for p in problems), typo
    for fine in (
        "",
        "correspondence_retrust",
        ",".join(FOUR),
        " settle_reviewed_replies , provisioning_setup_resume",
    ):
        assert (
            guards.decision_problems(
                shipped, {"CATALYST_STANDING_BACKFILL_COMMANDS": fine}
            )
            == []
        ), fine


def test_a289_nothing_runs_while_no_command_is_named_even_when_the_action_is_delegated(
    mailbox, runtime_agent, settings
):
    from accounts.principals import delegated

    settings.CATALYST_STANDING_BACKFILL_COMMANDS = ()  # the shipped default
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
    # a name that is not an exact allow-listed command matches nothing
    for name in ("Correspondence_Retrust", "activate_provisioning", "all", "true"):
        settings.CATALYST_STANDING_BACKFILL_COMMANDS = (name,)
        assert standing_backfill.enabled_commands() == ()
        assert sweep() == {standing_backfill.DISABLED: 1}, name
    # the dry run reads and needs no enablement
    assert (
        standing_backfill.sweep(dry_run=True)["correspondence_retrust:would_release"]
        == 1
    )
    assert state(received) == ("exception", "reply_unverified", "unverified")


def test_a289_each_command_runs_only_when_it_is_named(mailbox, on, settings):
    """A command that is not named is not run, whatever its own state: naming settle leaves a ready retrust held, and the
    state reads out exactly what is named."""
    _, received = held_reply(mailbox, settings)
    settings.CATALYST_STANDING_BACKFILL_COMMANDS = ("settle_reviewed_replies",)
    assert standing_backfill.state() == "enabled: settle_reviewed_replies"
    result = sweep()
    assert not any(key.startswith("correspondence_retrust") for key in result)
    assert state(received) == ("exception", "reply_unverified", "unverified")
    settings.CATALYST_STANDING_BACKFILL_COMMANDS = ("correspondence_retrust",)
    assert standing_backfill.state() == "enabled: correspondence_retrust"
    assert sweep()["correspondence_retrust:released"] == 1


def test_a289_the_enable_check_comes_before_the_delegation_check_in_both_delegated_sweeps(
    runtime_agent, settings, monkeypatch
):
    """The positive switch is read before `principals.delegated`, in the item resolver and in this sweep: with it off the
    delegation is never consulted (and no deny value can enable anything), with it on it is."""
    from accounts import principals
    from correspondence import item_resolver

    cases = [
        (
            item_resolver.sweep,
            item_resolver.ACTION,
            item_resolver.DISABLED,
            item_resolver.DENIED,
            lambda on: setattr(settings, "CATALYST_ITEM_RESOLVER_ENABLED", on),
        ),
        (
            standing_backfill.sweep,
            standing_backfill.ACTION,
            standing_backfill.DISABLED,
            standing_backfill.DENIED,
            lambda on: setattr(
                settings, "CATALYST_STANDING_BACKFILL_COMMANDS", FOUR if on else ()
            ),
        ),
    ]
    for run, action, disabled, denied, switch in cases:
        asked = []
        monkeypatch.setattr(
            principals, "delegated", lambda name, _asked=asked: _asked.append(name)
        )
        switch(False)
        assert dict(run()) == {disabled: 1}, action
        assert asked == [], action  # off: never consulted
        switch(True)
        assert dict(run()) == {denied: 1}, action
        assert asked == [action], action  # on: consulted, and it said no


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
    assert set(standing_backfill._commands()) == set(FOUR)
    assert set(standing_backfill.APPLIED) == set(standing_backfill.EVENTS) == set(FOUR)
    assert set(standing_backfill.WOULD) == set(FOUR)
    assert authority.STANDING_BACKFILL_COMMANDS == FOUR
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
    assert (
        sweep()["correspondence_retrust:backed_off"] == 1
    )  # a stable refusal is not looked at again at once
    standing_backfill.reset_memory()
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
    standing_backfill.reset_memory()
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


# --- the actor registry: a forged actor is refused --------------------------------------------------------------------------


def test_a289_registered_actor_accepts_only_the_owner_pair_and_bobs_registered_agent_refs():
    from correspondence import address_change
    from provisioning import password_welcome

    for ref in (
        processing.RETRUST_ACTOR,
        password_welcome.RESUME_ACTOR,
        address_change.BACKFILL_ACTOR,
        "settle_reviewed_reply",
    ):
        assert (
            ref in authority.OWNER_COMMAND_ACTORS
        )  # the services' own defaults are registered
        assert authority.registered_actor(ref, "system") == (ref, "system")
    assert authority.registered_actor(BOB, "agent") == (BOB, "agent")
    assert (
        authority.registered_actor(BOB, ApplicationEvent.ActorType.AGENT)[1] == "agent"
    )
    forged = [
        ("user:ada", "staff"),  # a person's name
        ("user:ada", "agent"),
        ("agent:bob:not_a_policy", "agent"),  # an unregistered policy
        ("agent:bob:", "agent"),
        ("agent:ada", "agent"),
        (BOB, "staff"),  # Bob's reference under another type
        (BOB, "system"),
        (BOB, "applicant"),
        (processing.RETRUST_ACTOR, "agent"),  # the owner's reference under another type
        (processing.RETRUST_ACTOR, "staff"),
        ("owner_command", "system"),  # not one of the four
        ("owner_command:activate_provisioning", "system"),
        ("", "system"),
        ("", "agent"),
        (None, "agent"),
        (
            "agent:bob:countersign",
            "agent",
        ),  # another registered Bob policy is not this service's
        ("agent:bob:issue_nda", "agent"),
        ("agent:bob:execute_recorded_admission", "agent"),
        ("agent:bob:correspondence", "agent"),
        ("agent:bob:address_change", "agent"),
    ]
    for ref, kind in forged:
        with pytest.raises(ValueError):
            authority.registered_actor(ref, kind)


def test_a289_each_of_the_four_services_refuses_a_forged_actor_before_any_work():
    from correspondence import address_change, staff_items
    from provisioning import password_welcome

    bad = [
        {"actor_ref": authority.actor_ref("countersign"), "actor_type": "agent"},
        {"actor_ref": "user:ada", "actor_type": "staff"},
        {"actor_ref": "agent:bob:not_a_policy", "actor_type": "agent"},
        {"actor_ref": "", "actor_type": "agent"},
    ]
    for who in bad:
        with pytest.raises(ValueError):
            processing.retrust_held_reply(0, apply=True, approval_ref="x", **who)
        with pytest.raises(ValueError):
            staff_items.settle_waiting_reply(uuid.uuid4(), None, apply=True, **who)
        with pytest.raises(ValueError):
            password_welcome.resume_after_outage(0, apply=True, approval_ref="x", **who)
        with pytest.raises(ValueError):
            address_change.offer_for_held(0, apply=True, approval_ref="x", **who)
    # the step that resolves an item and settles its reply takes the same actor check
    with pytest.raises(ValueError):
        staff_items.settle_outcome(
            SimpleNamespace(dedupe_key="inbound:x", reason_code="reply_needs_review"),
            actor_ref="user:ada",
            actor_type="staff",
        )


# --- stale rows stay with staff; the offer needs authenticated evidence -----------------------------------------------------------


def advance(monkeypatch, delta):
    """The standing-backfill module's own clock, `delta` ahead (the module's `timezone`, never the global clock)."""
    real = timezone.now()
    monkeypatch.setattr(
        standing_backfill, "timezone", SimpleNamespace(now=lambda: real + delta)
    )


def test_a289_retrust_leaves_a_reply_older_than_the_window_to_staff(
    mailbox, on, settings, monkeypatch
):
    _, received = held_reply(mailbox, settings)
    advance(monkeypatch, timedelta(days=15))  # the window is 14 days
    assert sweep()["correspondence_retrust:older_than_window"] == 1
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert not bob_events("inbound_retrusted_by_rule").exists()
    # the owner's own function is unchanged: it would still release this reply on the owner's go
    assert processing.retrust_held_reply(received.pk, apply=False) == "would_release"
    standing_backfill.reset_memory()
    settings.CATALYST_STANDING_BACKFILL_MAX_AGE_SECONDS = 20 * 86400
    assert sweep()["correspondence_retrust:released"] == 1  # inside a wider window


def hold_with(env, monkeypatch, **kwargs):
    """A `sender_mismatch` reply held before slice G was live, with the given reply options (the evidence)."""
    monkeypatch.setattr(authority, "LIVE", frozenset({"A"}))
    _, held = hold(env, **kwargs)
    monkeypatch.setattr(authority, "LIVE", SHIPPED_LIVE)
    assert (held.status, held.exception_reason) == ("exception", "sender_mismatch")
    return held


def test_a289_the_address_offer_needs_authenticated_evidence_and_a_recent_reply(
    mailbox, on, monkeypatch
):
    from correspondence import address_change

    held = hold_with(mailbox, monkeypatch, auth=None)
    assert held.auth_evidence != "pass"
    before = counts()
    assert sweep()["correspondence_offer_address_change:unauthenticated_evidence"] == 1
    assert counts() == before and not AddressChange.objects.exists()
    # the owner's own function is unchanged: it would offer on the owner's go
    assert address_change.offer_for_held(held.pk, apply=False) == "would_offer"
    InboundMessage.objects.filter(pk=held.pk).update(auth_evidence="pass")
    standing_backfill.reset_memory()
    advance(monkeypatch, timedelta(days=15))
    assert sweep()["correspondence_offer_address_change:older_than_window"] == 1
    assert counts() == before
    monkeypatch.undo()  # the clock is real again (the held reply is recent)
    standing_backfill.reset_memory()
    monkeypatch.setattr(authority, "LIVE", SHIPPED_LIVE)
    assert sweep()["correspondence_offer_address_change:offered"] == 1


# --- locks: never wait on a case another writer holds -------------------------------------------------------------------------


def held_elsewhere(model, pk, *, nowait=False):
    """Hold `model` row `pk` in another transaction until released; returns (release, thread). With `nowait` instead,
    returns whether the row is locked by someone else (a probe in its own connection)."""
    if nowait:
        result = []

        def probe():
            try:
                with transaction.atomic():
                    model.objects.select_for_update(nowait=True).get(pk=pk)
                result.append(False)
            except DatabaseError:
                result.append(True)
            finally:
                connection.close()

        thread = threading.Thread(target=probe)
        thread.start()
        thread.join(30)
        return result[0]
    held, release = threading.Event(), threading.Event()

    def holder():
        try:
            with transaction.atomic():
                model.objects.select_for_update().get(pk=pk)
                held.set()
                release.wait(30)
        finally:
            connection.close()

    thread = threading.Thread(target=holder)
    thread.start()
    assert held.wait(30)
    return release, thread


def test_a289_a_case_another_writer_holds_is_skipped_not_waited_for(
    mailbox, on, settings
):
    _, received = held_reply(mailbox, settings)
    release, thread = held_elsewhere(Application, mailbox.app.pk)
    try:
        result = sweep()  # must return at once, not block on the held case
    finally:
        release.set()
        thread.join(30)
    assert result["correspondence_retrust:lock_skipped"] == 1
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert not bob_events("inbound_retrusted_by_rule").exists()
    assert (
        sweep()["correspondence_retrust:released"] == 1
    )  # a skip is never remembered: the next sweep takes it


def test_a289_the_census_skips_a_held_case_and_keeps_no_lock(mailbox, on, settings):
    _, received = held_reply(mailbox, settings)
    release, thread = held_elsewhere(Application, mailbox.app.pk)
    try:
        dry = dict(standing_backfill.sweep(dry_run=True))
    finally:
        release.set()
        thread.join(30)
    assert dry["correspondence_retrust:lock_skipped"] == 1
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert not held_elsewhere(
        Application, mailbox.app.pk, nowait=True
    )  # the dry run left nothing locked


def test_a289_a_candidate_is_evaluated_without_a_lock_and_locked_only_to_be_applied(
    mailbox, on, settings
):
    _, received = held_reply(mailbox, settings)
    with transaction.atomic():
        assert (
            standing_backfill._evaluate(standing_backfill.RETRUST, received.pk)
            == "would_release"
        )
        assert not held_elsewhere(Application, mailbox.app.pk, nowait=True)
        assert (
            standing_backfill._apply(standing_backfill.RETRUST, received.pk)
            == "released"
        )
        assert held_elsewhere(Application, mailbox.app.pk, nowait=True)
    assert not held_elsewhere(Application, mailbox.app.pk, nowait=True)


def test_a289_the_lock_timeout_is_set_for_the_step_and_restored(mailbox, on):
    def current():
        with connection.cursor() as cursor:
            cursor.execute("SHOW lock_timeout")
            return cursor.fetchone()[0]

    with transaction.atomic():
        before = current()
        with standing_backfill._lock_timeout():
            assert current() == standing_backfill.LOCK_TIMEOUT == "2s"
        assert current() == before


def test_a289_a_lock_a_service_takes_after_the_case_times_out_without_failing_the_sweep(
    mailbox, on, settings, monkeypatch
):
    _, received = held_reply(mailbox, settings)
    monkeypatch.setattr(standing_backfill, "LOCK_TIMEOUT", "300ms")
    release, thread = held_elsewhere(
        InboundMessage, received.pk
    )  # the message row, not the case
    try:
        result = sweep()
    finally:
        release.set()
        thread.join(30)
    assert result["correspondence_retrust:lock_unavailable"] == 1
    assert not any(":check_failed" in key for key in result)
    assert state(received) == ("exception", "reply_unverified", "unverified")
    assert sweep()["correspondence_retrust:released"] == 1


def test_a289_the_examined_cap_and_the_refusal_memory_let_the_rest_through(
    mailbox, on, settings, monkeypatch
):
    held_reply(mailbox, settings)
    held_reply(mailbox, settings)
    monkeypatch.setattr(standing_backfill, "MAX_EXAMINED", 1)
    advance(
        monkeypatch, timedelta(days=15)
    )  # both are older than the window: a stable refusal each
    first = sweep()
    assert first["correspondence_retrust:older_than_window"] == 1
    assert first["correspondence_retrust:examine_deferred"] == 1
    second = (
        sweep()
    )  # the refused one is not looked at again, so the other gets its turn
    assert second["correspondence_retrust:older_than_window"] == 1
    assert second["correspondence_retrust:backed_off"] == 1
    third = sweep()
    assert third["correspondence_retrust:backed_off"] == 2
    assert not any(key.endswith(":older_than_window") for key in third)
    advance(
        monkeypatch, timedelta(days=15, hours=2)
    )  # the memory runs out after an hour
    again = sweep()
    assert again["correspondence_retrust:older_than_window"] == 1
    assert "correspondence_retrust:backed_off" not in again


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
    settings.CATALYST_STANDING_BACKFILL_COMMANDS = ()
    _, received = held_reply(mailbox, settings)
    before = (ApplicationEvent.objects.count(), PendingAction.objects.count())
    out = StringIO()
    call_command("catalyst_standing_backfill_census", stdout=out)
    report = json.loads(out.getvalue())
    assert report == {
        "state": "disabled",
        "delegated": True,
        "commands": list(FOUR),
        "enabled_commands": [],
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
    settings.CATALYST_STANDING_BACKFILL_COMMANDS = ("correspondence_retrust",)
    out = StringIO()
    call_command("catalyst_standing_backfill_census", stdout=out)
    report = json.loads(out.getvalue())
    assert report["state"] == "enabled: correspondence_retrust"
    assert report["enabled_commands"] == ["correspondence_retrust"]
    sweep()
    text = coordinator.digest()
    assert (
        "Bob's standing backfills (enabled: correspondence_retrust), run (24 h): 1"
        in text
    )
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


def test_a289_the_refusal_memory_is_purged_of_expired_entries_when_it_grows(
    monkeypatch,
):
    standing_backfill.reset_memory()
    base = timezone.now()
    monkeypatch.setattr(
        standing_backfill, "timezone", SimpleNamespace(now=lambda: base)
    )
    for key in range(50):
        standing_backfill._remember("correspondence_retrust", key)
    assert len(standing_backfill._refused) == 50
    later = base + standing_backfill.REFUSAL_BACKOFF + timedelta(seconds=1)
    monkeypatch.setattr(
        standing_backfill, "timezone", SimpleNamespace(now=lambda: later)
    )
    standing_backfill._remember("correspondence_retrust", 999)
    assert list(standing_backfill._refused) == [("correspondence_retrust", 999)]
