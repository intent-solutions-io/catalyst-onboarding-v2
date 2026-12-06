"""9kg.75: the read-only report of who is due for erasure under the retention clocks (031 section 2.5; 033 Q1).

Synthetic people only. The clocks are a year and three months long, so the tests move the evaluation date forward with
`--as-of` rather than backdating protected history: each rule lists a person exactly once their clock has run out and
not the day before. The report runs only as the retention login and prints references and counts, never an address.
"""

import calendar
import json
import sys
from datetime import UTC, date, datetime, timedelta

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from applications.models import Application, ApplicationEvent, ContactChallenge
from correspondence.models import StaffItem
from erasure import registry
from erasure.management.commands.catalyst_retention_due import calendar_months, due
from workflow.models import AutomationPause
from tests.support import manage_as_owner, run
from tests.test_erasure import subject
from tests.test_erasure_lookup import _env, as_retention
from tests.test_intake_notice import LABEL_A, on_file
from tests.test_invitation import ensure_notice_templates

INVITED = "never.applied@example.test"


def report(on: date) -> dict:
    done = as_retention("catalyst_retention_due", "--as-of", on.isoformat())
    assert done.returncode == 0, done.stderr
    for address in ("example.test", "@"):
        assert address not in done.stdout  # references and counts only
    return json.loads(done.stdout)


def test_9kg_75_each_rule_lists_a_person_exactly_when_the_clock_has_run_out(
    privileged_reset,
):
    ended = subject("ended.r1@example.test", "Ended Example", stage="withdrawn")
    subject("still.open@example.test", "Open Example", stage="awaiting_decision")
    member = subject("member.r3@example.test", "Member Example", stage="withdrawn")
    on_file(member.email_key, "--nda", LABEL_A)
    shared = subject("shared.r3@example.test", "Shared Example", stage="withdrawn")
    other = subject(shared.email_key, "Separate Application", stage="closed")
    on_file(shared.email_key, "--nda", LABEL_A)
    ensure_notice_templates()
    invited = json.loads(
        manage_as_owner(
            "catalyst_invite", INVITED, "--issued-by", "owner probe", "--days", "1"
        ).stdout
    )
    # Some imported fixtures have a terminal stage but no usable history. Only a
    # case whose immutable final disposition has been recorded gets the R1 clock.
    unproved = subject("no.event@example.test", stage="closed")
    this_year = datetime.now(UTC).year
    leap_year = next(
        y for y in range(this_year + 1, this_year + 10) if calendar.isleap(y)
    )
    ended_at = datetime(leap_year, 2, 29, 12, tzinfo=UTC)
    ApplicationEvent.objects.create(
        application=unproved,
        kind="application_closed",
        actor_type="system",
        actor_ref="catalyst_post_restore",
        data={"from": "admitted", "to": "closed"},
    )
    ApplicationEvent.objects.create(
        application=ended,
        kind="application_withdrawn",
        actor_type="staff",
        data={"from": "admitted", "to": "withdrawn"},
        occurred_at=ended_at,
    )
    ApplicationEvent.objects.create(
        application=ended,
        kind="reminder_sent",
        actor_type="system",
        occurred_at=ended_at + timedelta(days=20),
    )
    # A genuinely new selection disposition on this case supersedes its earlier
    # anchor. Retries and a later, separately referenced application do not.
    clarified = subject("clarified.r1@example.test", stage="withdrawn")
    for kind, when, data in [
        ("application_withdrawn", ended_at, {"from": "admitted", "to": "withdrawn"}),
        (
            "question_outcomes_confirmed",
            ended_at + timedelta(days=10),
            {"outcomes": {"q": "satisfied"}},
        ),
    ]:
        ApplicationEvent.objects.create(
            application=clarified,
            kind=kind,
            actor_type="staff",
            data=data,
            occurred_at=when,
        )
    held = subject("held.r1@example.test", stage="withdrawn")
    ApplicationEvent.objects.create(
        application=held,
        kind="application_withdrawn",
        actor_type="staff",
        data={"from": "admitted", "to": "withdrawn"},
        occurred_at=ended_at,
    )
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=held.public_ref,
        reason="Synthetic retention hold",
        actor_ref="staff:test",
    )
    legal = subject("legal.r1@example.test", stage="closed")
    StaffItem.objects.create(
        application=legal, reason_code="legal_hold", dedupe_key="test:retention:legal"
    )
    active = subject("participant@example.test", stage="active")
    ApplicationEvent.objects.create(
        application=active,
        kind="provisioning_activated",
        actor_type="system",
        data={"from": "provisioning", "to": "active"},
        occurred_at=ended_at,
    )
    bare = Application.objects.create(
        email="bare@example.test",
        email_key="bare@example.test",
        display_name="Incomplete verification",
    )
    ContactChallenge.objects.create(
        application=bare, email_at_issue=bare.email, expires_at=ended_at
    )

    # One actual retention-login report exercises PostgreSQL permissions, reference
    # privacy, explicit unknowns and the absence of an irreversible action.
    result = report(date(leap_year + 1, 3, 1))
    rows = {(r["reference"], r["rule"]): r for r in result["records"]}
    assert result["due"]["R1"] == [str(ended.public_ref)]
    assert set(result["due"]["R2"]) == {invited["invitation"], str(bare.public_ref)}
    assert result["counts"]["R3_not_computable"] == 2
    assert result["counts"]["open"] == 1
    assert result["policy"]["authority"] == "owner_adopted"
    assert result["policy"]["independent_counsel_review"] == "pending"
    assert result["activation"] == "read_only_review"
    assert result["clocks"]["R4"]["internal_acknowledgment_business_days"] == 3
    assert result["clocks"]["R4"]["public_acknowledgment_business_days"] == 5
    assert result["clocks"]["R4"]["substantive_response_calendar_days"] == 28
    assert result["provisional"] is False and result["intake_locked"] is False
    assert set(result["not_computable"]) == {"R3", "R4"}
    assert (
        rows[str(active.public_ref), "R3_assessment_review"]["status"]
        == "due_for_review"
    )
    assert rows[str(active.public_ref), "R3_relationship"]["trigger_at"] is None
    assert (
        rows[str(active.public_ref), "R3_annual"]["review_at"]
        == rows[str(active.public_ref), "R3_assessment_review"]["review_at"]
    )
    reviewed = rows[str(ended.public_ref), "R1"]
    assert datetime.fromisoformat(reviewed["review_at"]) == datetime(
        leap_year + 1, 2, 28, 12, tzinfo=UTC
    )
    assert rows[str(unproved.public_ref), "R1"]["status"] == "trigger_unresolved"
    assert rows[str(clarified.public_ref), "R1"]["status"] == "not_due"
    assert rows[str(held.public_ref), "R1"]["status"] == "held_for_review"
    assert rows[str(held.public_ref), "automation_pause"]["review_at"] is None
    assert (str(held.public_ref), "preservation") not in rows
    assert rows[str(legal.public_ref), "preservation"]["status"] == "held_for_review"
    assert rows[str(legal.public_ref), "preservation"]["review_at"] is None
    assert result["clocks"]["preservation"]["hold_review_days"] == 90
    assert (
        rows[str(member.public_ref), "R3_historical_agreement"]["status"]
        == "trigger_unresolved"
    )
    assert rows[str(ended.public_ref), "correspondence"]["status"] == "held_for_review"
    for ambiguous in (shared, other):
        scope = str(ambiguous.public_ref)
        assert rows[scope, "R3_historical_agreement"]["status"] == "held_for_review"
        assert rows[scope, "R3_historical_agreement"]["review_at"] is None
        assert rows[scope, "selection"]["status"] == "held_for_review"
        assert (scope, "R3_relationship") not in rows

    conn = privileged_reset.connect("retention")
    conn.read_only = True
    anchor = datetime.fromisoformat(rows[str(bare.public_ref), "R2"]["review_at"])
    assert (
        str(bare.public_ref)
        not in due(conn, anchor - timedelta(microseconds=1))["due"]["R2"]
    )
    assert str(bare.public_ref) in due(conn, anchor)["due"]["R2"]
    assert calendar_months(ended_at, 84) == datetime(
        leap_year + 7, 2, 28, 12, tzinfo=UTC
    )
    assert calendar_months(datetime(2027, 3, 1, tzinfo=UTC), 12) == datetime(
        2028, 3, 1, tzinfo=UTC
    )


def test_9kg_75_the_report_refuses_another_login_a_web_or_worker_process_and_an_undecided_registry(
    privileged_reset, monkeypatch
):
    owner = privileged_reset.connect("owner")
    role = _env("retention")["CATALYST_DB_USER"]
    surface = "public.catalyst_retention_review_facts"
    assert owner.execute(
        "SELECT has_table_privilege(%s,%s,'SELECT'),has_table_privilege(%s,%s,'UPDATE'),"
        "has_table_privilege(%s,%s,'SELECT'),has_column_privilege(%s,'workflow_automationpause','reason','SELECT')",
        [role, surface, role, surface, _env("app")["CATALYST_DB_USER"], surface, role],
    ).fetchone() == (True, False, False, False)
    # Mimic the isolated migration's reverse in a transaction; dropping the
    # projection removes its ACL and leaves every underlying role unchanged.
    from importlib import import_module
    from types import SimpleNamespace

    migration = import_module("erasure.migrations.0011_retention_review_facts")
    migration.backwards(None, SimpleNamespace(execute=owner.execute))
    assert owner.execute("SELECT to_regclass(%s)", [surface]).fetchone() == (None,)
    owner.rollback()
    assert owner.execute("SELECT to_regclass(%s) IS NOT NULL", [surface]).fetchone()[0]
    owner.rollback()
    for role in ("owner", "app"):
        refused = run(
            [sys.executable, "manage.py", "catalyst_retention_due"], **_env(role)
        )
        assert refused.returncode == 1 and "not_the_retention_role" in refused.stderr, (
            role,
            refused.stderr,
        )
    from config import runtime

    runtime.declare_process("worker")
    try:
        with pytest.raises(CommandError, match="not_a_management_process"):
            call_command("catalyst_retention_due")
    finally:
        runtime.declare_process("management")
    monkeypatch.setattr(
        registry,
        "REGISTRY",
        {
            name: {"treatment": "undecided", "retention": "undecided"}
            for name in registry.REGISTRY
        },
    )
    with pytest.raises(CommandError, match="registry_undecided"):
        call_command("catalyst_retention_due")
