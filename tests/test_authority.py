"""039 slice A: the authority matrix (config.authority), Bob's staff account (`catalyst_agent_account`) and the
`agent` actor type on application events. Synthetic accounts only.

- an unknown action is Tier 3, and no Tier 3 action is ever permitted;
- an action is permitted only once its implementing slice is live;
- every agent act records `agent:bob:<policy>`;
- the command creates the account once, as staff with an unusable password and exactly the 039 roles, each grant
  recorded with the approval; a second run changes nothing; `--check` reports drift;
- an application event may carry the `agent` actor type, and the pause-resume guard still counts only staff.
"""

import os
import sys

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection

from accounts.models import StaffRoleGrant
from applications.models import ApplicationEvent
from config import authority
from tests import support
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


def agent_command(*args, expect=0):
    result = support.run(
        [sys.executable, "manage.py", "catalyst_agent_account", *args],
        CATALYST_DB_NAME=connection.settings_dict["NAME"],
        CATALYST_DB_USER=settings.CATALYST_DB_ROLES["owner"],
        CATALYST_DB_PASSWORD=os.environ["CATALYST_DB_OWNER_PASSWORD"],
        CATALYST_QUALIFICATION_AUTHORITY="explicit_permission",
    )
    assert result.returncode == expect, (result.stdout, result.stderr)
    return result.stdout + result.stderr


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
