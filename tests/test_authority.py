"""039 slice A: the authority matrix (config.authority), Bob's staff account (`catalyst_agent_account`) and the
`agent` actor type on application events. Synthetic accounts only.

- an unknown action is Tier 3, and no Tier 3 action is ever permitted;
- an action is permitted only once its implementing slice is live;
- every agent act records `agent:bob:<policy>`;
- the command creates the account once, as staff with an unusable password and exactly the 039 roles, each grant
  recorded with the approval; a second run changes nothing; `--check` reports drift;
- an application event may carry the `agent` actor type, and the pause-resume guard still counts only staff.
"""

import pytest
from tests.support import bootstrap_runtime_agent as agent_command
from django.contrib.auth import get_user_model

from accounts.models import StaffRoleGrant
from applications.models import ApplicationEvent
from config import authority
from tests.test_outbound import p2, staff, verified_application  # noqa: F401  (fixtures and helpers)


def test_039_an_unknown_action_is_tier_3_and_tier_3_is_never_permitted(monkeypatch):
    assert authority.tier("anything_not_listed") == authority.Tier.HUMAN
    assert not authority.permitted("anything_not_listed")
    monkeypatch.setattr(authority, "LIVE", frozenset("ABCDEFGHI"))
    human = [a for a, (t, _) in authority.ACTIONS.items() if t == authority.Tier.HUMAN]
    assert {
        "decline_application",
        "change_agreement_terms",
        "resolve_identity_conflict",
        "employment_or_contractor_selection",
    } <= set(human)
    assert not any(authority.permitted(a) for a in human)


def test_bbl21_every_policy_that_writes_as_bob_is_registered():
    """`is_registered_agent` accepts only listed policies, so a new Bob policy missing from `BOB_POLICIES` would be
    refused in service. Read the modules' own actors and every `actor_ref("<policy>")` literal in the code."""
    import re
    from pathlib import Path

    from assessments import agent_reply, coordinator
    from correspondence import address_change, item_resolver, lifecycle, processing
    from workflow import owner_execution, release_held, standing_backfill

    actors = {
        agent_reply.ACTOR,
        coordinator.ACTOR,
        lifecycle.ACTOR,
        address_change.ACTOR,
        item_resolver.ACTOR,
        standing_backfill.ACTOR,
        owner_execution.ACTOR,
        release_held.BOB_ACTOR,
        processing.MATERIALITY_ACTOR,
        *(authority.system_actor(action) for action in authority.SYSTEM_RUNS),
    }
    for ref in actors:
        assert authority.is_registered_agent(ref, "agent"), ref
    root = Path(__file__).resolve().parent.parent
    literal = re.compile(r"\bactor_ref\(\s*\"([a-z_]+)\"\s*\)")
    found = set()
    for path in root.rglob("*.py"):
        parts = path.relative_to(root).parts
        if parts[0] in {"tests", ".git", ".venv", "venv"} or "migrations" in parts:
            continue
        found |= set(literal.findall(path.read_text(encoding="utf-8")))
    assert {"coordinator", "standing_backfill", "item_resolver"} <= found
    assert found <= authority.BOB_POLICIES, found - authority.BOB_POLICIES
    assert not authority.is_registered_agent("agent:bob:unlisted_policy", "agent")
    assert not authority.is_registered_agent("agent:bob:correspondence", "staff")


def test_039_an_action_is_permitted_only_once_its_slice_is_live(monkeypatch):
    monkeypatch.setattr(authority, "LIVE", frozenset({"A"}))
    assert not authority.permitted("close_inactive")  # slice E not shipped
    monkeypatch.setattr(authority, "LIVE", frozenset({"A", "E"}))
    assert authority.permitted("close_inactive")
    assert authority.tier("close_inactive") == authority.Tier.ADMINISTRATIVE
    # every non-human action names the slice that implements it
    assert all(s for t, s in authority.ACTIONS.values() if t < authority.Tier.HUMAN)


def test_039_every_agent_act_records_the_agent_actor_reference():
    assert authority.actor_ref("reconcile") == "agent:bob:reconcile"
    for bad in ("", "a:b", "has space", "drop;table"):
        with pytest.raises(ValueError):
            authority.actor_ref(bad)


def test_039_the_agent_account_is_created_once_with_exactly_its_roles(p2):
    from accounts.management.commands.catalyst_agent_account import ROLES

    assert "--approval-ref is required" in agent_command(expect=1)
    out = agent_command("--approval-ref", "synthetic 039")
    assert "created 'catalyst-bob'" in out and "matches decision record 039" in out
    bob = get_user_model().objects.get(username=authority.AGENT_USERNAME)
    assert bob.is_staff and not bob.is_superuser and not bob.has_usable_password()
    assert bob.first_name == "Bob" and "agent" in bob.last_name
    grants = StaffRoleGrant.objects.filter(user=bob)
    assert sorted(grants.values_list("role", flat=True)) == sorted(ROLES)
    assert set(grants.values_list("approval_ref", flat=True)) == {"synthetic 039"}
    # idempotent: nothing new is recorded
    agent_command("--approval-ref", "synthetic 039")
    assert StaffRoleGrant.objects.filter(user=bob).count() == len(ROLES)
    assert "matches decision record 039" in agent_command("--check")


def test_039_check_reports_a_usable_password_and_a_missing_role(p2):
    agent_command("--approval-ref", "synthetic 039")
    bob = get_user_model().objects.get(username=authority.AGENT_USERNAME)
    owner = p2.committed.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE accounts_user SET password = 'pbkdf2_sha256$1$x$y' WHERE id = %s",
        [bob.pk],
    )
    owner.execute(
        "DELETE FROM accounts_user_groups WHERE user_id = %s AND group_id = (SELECT id FROM auth_group WHERE name = %s)",
        [bob.pk, "Assessment operator"],
    )
    out = agent_command("--check", expect=1)
    assert "usable password" in out and "missing role assessment-operator" in out
    out = agent_command("--approval-ref", "synthetic 039 repair")
    assert "corrected password" in out and "matches decision record 039" in out
    assert "matches decision record 039" in agent_command("--check")


def test_039_an_event_may_carry_the_agent_actor_type(p2):
    application = verified_application()
    event = ApplicationEvent.objects.create(
        application=application,
        kind="agent_probe",
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=authority.actor_ref("probe"),
        data={},
    )
    assert ApplicationEvent.objects.get(pk=event.pk).actor_type == "agent"


def test_reserved_decisions_refuse_runtime_and_ungranted_staff(
    p2, runtime_agent, settings
):
    from django.core.exceptions import PermissionDenied
    from assessments import decisions
    from correspondence import staff_actions
    from provisioning import mail_holds
    from workflow.models import AutomationPause

    settings.CATALYST_QUALIFICATION_AUTHORITY = "explicit_permission"
    application = verified_application()
    pause = AutomationPause.objects.create(
        subject_type="application",
        subject_id=application.public_ref,
        reason="Synthetic staff pause",
        actor_ref="user:1",
    )
    for user in (runtime_agent, staff(p2, "ungranted")):
        with pytest.raises(PermissionDenied):
            decisions.record_decision(
                application.pk,
                user,
                outcome="decline",
                reason_code="human_review",
                expected_digest="",
                rationale={},
            )
        with pytest.raises(PermissionDenied):
            staff_actions.resume(application.pk, user, "Synthetic resume")
        with pytest.raises(PermissionDenied):
            mail_holds.clear(
                application.public_ref,
                None,
                None,
                "",
                "Synthetic review",
                user,
                version=1,
                source_hash="",
            )
    assert AutomationPause.objects.filter(pk=pause.pk).exists()
    assert not application.qualification_decisions.exists()
    from accounts.staff_access import StaffAccess
    from types import SimpleNamespace

    assert (
        StaffAccess.refusal(SimpleNamespace(user=runtime_agent, session={}))
        == "runtime_account"
    )


def test_delegation_requires_current_database_grant_and_agent_designation(
    p2, runtime_agent, settings
):
    from django.db import DatabaseError, transaction
    from accounts.principals import delegated

    settings.CATALYST_QUALIFICATION_AUTHORITY = None
    assert not delegated("routine_admit")
    settings.CATALYST_QUALIFICATION_AUTHORITY = "explicit_permission"
    assert delegated("routine_admit")
    owner = p2.committed.connect("owner", autocommit=True)
    owner.execute(
        "DELETE FROM accounts_user_user_permissions WHERE user_id=%s",
        [runtime_agent.pk],
    )
    assert not delegated("routine_admit")
    assert delegated("challenge_new_address")
    assert not delegated("unknown_future_action")
    with pytest.raises(DatabaseError), transaction.atomic():
        get_user_model().objects.filter(pk=runtime_agent.pk).update(
            is_runtime_agent=False
        )


def test_legacy_principal_migration_requires_bootstrap_evidence(p2):
    from django.apps import apps
    from django.db import connection
    from importlib import import_module

    existing = staff(p2, authority.AGENT_USERNAME)
    migration = import_module("accounts.migrations.0008_runtime_principal")
    # An unrelated reserved-name account must never reach the owner-only write.
    migration.identify_preexisting_agent(apps, connection.schema_editor())
    existing.refresh_from_db()
    assert not existing.is_runtime_agent and existing.reserved_for_runtime
    assert "undesignated" in agent_command(
        "--approval-ref", "synthetic reconciliation", expect=1
    )


def test_worker_claim_required_before_coordinator_writes(p2, runtime_agent):
    from assessments import coordinator
    from workflow import ledger

    application = verified_application()
    with pytest.raises(ledger.LeaseLost):
        coordinator.coordinate(application)
    assert not application.events.filter(kind=coordinator.EVENT).exists()
