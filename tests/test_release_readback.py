"""dy7.16.1: `catalyst_release readback <section>`, the read-only rollout facts that deploy/production/check-rollout
judges. Every section writes nothing (a write inside its transaction raises), prints only counts, codes, booleans and
digests (never a setting value, address or path), and fails with an exception class alone. Synthetic data only."""

import json
import os
import re
import uuid
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.utils import InternalError

from config import release_readback as readback
from workflow import onboarding_guard
from workflow.models import AutomationPause, PendingAction


def facts(section):
    out = StringIO()
    call_command("catalyst_release", "readback", section, stdout=out)
    return json.loads(out.getvalue()), out.getvalue()


def row(kind, status, **fields):
    return PendingAction.objects.create(
        kind=kind,
        subject_type="application",
        subject_id=uuid.uuid4(),
        input_ref=f"synthetic-{uuid.uuid4()}",
        idempotency_key=f"dy7161:{uuid.uuid4()}",
        status=status,
        **fields,
    )


@pytest.mark.django_db
def test_dy7161_the_readback_transaction_refuses_a_write_and_leaves_nothing_behind():
    with pytest.raises(InternalError):
        with readback.read_only() as cursor:
            cursor.execute(
                "INSERT INTO workflow_pendingaction (kind, subject_type, subject_id, input_ref, idempotency_key, "
                "status, attempts, max_attempts, last_error) "
                "VALUES ('collect', 'application', %s, 'synthetic', %s, 'queued', 0, 3, '')",
                [str(uuid.uuid4()), f"dy7161:{uuid.uuid4()}"],
            )
    assert PendingAction.objects.count() == 0
    with readback.read_only():
        pass
    # The rollback restored read-write mode for the surrounding transaction: an ordinary write works again.
    row("collect", "queued")
    assert PendingAction.objects.count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("section", readback.SECTIONS)
def test_dy7161_every_section_writes_nothing_and_prints_no_secret_or_identifier(
    section, settings
):
    row("send_message", "done")
    row("collect", "queued")
    sentinels = {
        name: value
        for name in dir(settings)
        if re.search(r"KEY|SECRET|TOKEN|PASSWORD", name)
        and isinstance(value := getattr(settings, name), str)
        and len(value) >= 8
    }
    tables = ("workflow_pendingaction", "workflow_automationpause", "django_migrations")

    def counts():
        with connection.cursor() as cursor:
            out = []
            for table in tables:
                cursor.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 (fixed names)
                out.append(cursor.fetchone()[0])
            return out

    before = counts()
    data, text = facts(section)
    assert counts() == before
    assert isinstance(data, dict) and data
    assert all(value not in text for value in sentinels.values()), (
        "a secret setting value reached the output"
    )
    assert "@" not in text and "/" not in text  # no address, no path
    assert settings.DATABASES["default"]["NAME"] not in text


@pytest.mark.django_db
def test_dy7161_a_failing_section_names_only_the_exception_class(monkeypatch):
    def boom(cursor):
        raise ValueError("ada@example.test /private/path")

    monkeypatch.setattr(readback, "effects", boom)
    with pytest.raises(CommandError) as raised:
        facts("effects")
    assert str(raised.value) == "catalyst_release readback failed (ValueError)"


@pytest.mark.django_db
def test_dy7161_the_command_takes_exactly_one_section_for_a_readback_and_none_for_the_others():
    with pytest.raises(CommandError):
        call_command("catalyst_release", "readback", stdout=StringIO())
    with pytest.raises(CommandError):
        call_command("catalyst_release", "applied", "fence", stdout=StringIO())
    with pytest.raises(CommandError):
        call_command("catalyst_release", "readback", "everything", stdout=StringIO())


@pytest.mark.django_db
def test_dy7161_fence_reports_the_target_code_activations_and_codes_never_values(
    settings,
):
    base, _ = facts("fence")
    assert set(base["activations"]) == set(readback.FENCE_ACTIVATIONS)
    assert set(base["switches"]) == {*readback.FENCE_SWITCHES, "CATALYST_MAIL_TAKEOVER"}
    assert base["pauses"] == 0 and base["restore_hold"] is False
    settings.CATALYST_ROUTINE_ADVANCE_ACTIVATION = 1
    settings.CATALYST_HOLD_NOTICE_ENABLED = True
    settings.CATALYST_AGREEMENT_COUNTERSIGN = (
        "ada@example.test"  # an unexpected value is never echoed
    )
    settings.CATALYST_MAIL_TAKEOVER = "first-generation-poll-stopped"
    changed, text = facts("fence")
    assert changed["activations"]["CATALYST_ROUTINE_ADVANCE_ACTIVATION"] == 1
    assert changed["switches"]["CATALYST_HOLD_NOTICE_ENABLED"] is True
    assert changed["switches"]["CATALYST_MAIL_TAKEOVER"] is True
    assert changed["modes"]["CATALYST_AGREEMENT_COUNTERSIGN"] == "other"
    assert "example.test" not in text


@pytest.mark.django_db
def test_dy7161_fence_counts_pauses():
    AutomationPause.objects.create(
        subject_type="application",
        subject_id=uuid.uuid4(),
        reason="synthetic",
        actor_ref="synthetic",
    )
    data, _ = facts("fence")
    assert data["pauses"] == 1 and data["restore_hold"] is False


def test_dy7161_fence_sees_the_restore_hold(privileged_reset):
    from tests.support import place_restore_hold

    place_restore_hold()
    data, _ = facts("fence")
    assert data["restore_hold"] is True and data["pauses"] >= 1


@pytest.mark.django_db
def test_dy7161_every_activation_or_enabled_setting_is_named_by_the_fence():
    """A new `*_ACTIVATION` or `*_ENABLED` setting must reach check-rollout, which refuses a name it has no expectation
    for; this fails until the new name is added to the fence."""
    from django.conf import settings

    named = set(readback.FENCE_ACTIVATIONS) | set(readback.FENCE_SWITCHES)
    found = {
        name
        for name in dir(settings)
        if re.fullmatch(r"CATALYST_[A-Z0-9_]+(_ACTIVATION|_ENABLED)", name)
        and isinstance(getattr(settings, name), (bool, int))
    }
    assert found == named


@pytest.mark.django_db
def test_dy7161_effects_count_the_ledger_by_state_and_every_unlisted_kind_is_effectful():
    row("send_message", "done")
    row("provision_create", "done")
    row(
        "brand_new_kind_nobody_classified", "done"
    )  # unknown: counted as effectful, never skipped
    row("collect", "done")
    row("process_reply", "done")
    row("send_message", "queued")
    row("send_message", "uncertain")
    row("send_message", "held")
    row(
        "send_message",
        "running",
        lease_token=uuid.uuid4(),
        lease_expires_at="2999-01-01T00:00:00Z",
    )
    row(
        "send_message",
        "running",
        lease_token=uuid.uuid4(),
        lease_expires_at="2000-01-01T00:00:00Z",
    )
    data, _ = facts("effects")
    assert data["ledger"] == {
        "rows": 10,
        "queued": 1,
        "running_live_lease": 1,
        "running_expired_lease": 1,
        "uncertain": 1,
        "held": 1,
        "done": 5,
        "effectful_done": 3,
    }
    assert data["journal"]["configured"] is True and set(data["journal"]) >= {
        "readable",
        "seq",
        "hash",
    }


@pytest.mark.django_db
def test_dy7161_effects_reports_the_journal_head_without_entry_content(effect_journal):
    from workflow import journal

    journal.ensure_genesis()
    assert journal.append("model_usage", "usage:2026-10-20", {"requests": 7})
    data, text = facts("effects")
    seq, digest, _identity = journal.head()
    assert (
        data["journal"]
        == {"configured": True, "readable": True, "seq": seq, "hash": digest}
        and seq >= 2
    )
    assert "usage:2026" not in text and str(effect_journal) not in text
    path = effect_journal / journal.FILE
    path.write_bytes(path.read_bytes() + b"{torn")
    torn, _ = facts("effects")
    assert torn["journal"]["readable"] is False and torn["journal"]["code"] in {
        "torn_tail",
        "malformed",
        "chain_broken",
    }


@pytest.mark.django_db
def test_dy7161_the_ledger_classification_names_only_registered_handlers():
    from django.conf import settings

    handlers = set(settings.CATALYST_ACTION_HANDLERS)
    assert readback.LOCAL_KINDS <= handlers
    # The kinds that send mail, call a provider to write, create or revoke a mailbox or credential, or project to the
    # CRM must never be classified local: dropping one here would blind the serving comparison to its completions.
    for kind in (
        "send_receipt", "send_message", "send_staff_message", "remind", "lapse", "remind_signing", "send_decline",
        "send_hold_notice", "send_signing_link", "issue_nda", "create_agreement", "distribute_agreement",
        "cancel_envelope", "cancel_agreement", "advance_agreements", "countersign_agreement", "store_agreement",
        "provision_create", "provision_invite", "provision_welcome_password", "provision_activate",
        "provision_revoke", "provision_withdraw_send", "auto_release", "twenty_project", "twenty_details_fill",
        "erase_mail_copies", "file_copy", "execute_recorded_admission",
    ):  # fmt: skip
        assert kind in handlers and kind not in readback.LOCAL_KINDS, kind


@pytest.mark.django_db
def test_dy7161_roles_reports_the_effective_matrix_including_the_source_role(settings):
    data, text = facts("roles")
    assert set(data["roles"]) == set(settings.CATALYST_DB_ROLES)
    assert all(value["exists"] for value in data["roles"].values())
    assert data["current_user_is_app"] is True
    assert data["contract"] and all(data["contract"].values()), data["contract"]
    assert data["source"]["readable_tables"] > 0
    assert (
        data["source"]["writable_tables"] == 0
        and data["source"]["schema_create"] is False
    )
    assert not any(data["roles"][key][flag] for key in ("app", "retention", "backup", "fetcher", "source")
                   for flag in readback.ROLE_FLAGS)  # fmt: skip
    assert not any(
        data["member_of"].get(key) for key in data["roles"] if key != "owner"
    )
    for name in settings.CATALYST_DB_ROLES.values():
        assert name not in text  # role keys only, never the login names


@pytest.mark.django_db
def test_dy7161_roles_reports_a_missing_role_and_asks_no_grants_of_it(settings):
    settings.CATALYST_DB_ROLES = {
        **settings.CATALYST_DB_ROLES,
        "source": "catalyst_source_absent",
    }
    data, _ = facts("roles")
    assert data["roles"]["source"]["exists"] is False
    assert data["contract"] == {} and data["source"] == {}


@pytest.mark.django_db
def test_dy7161_custody_reports_health_codes_and_counts_only():
    data, text = facts("custody")
    assert set(data) == {"parts", "anomalies"} and set(data["parts"]) == {
        "custody",
        "journal",
    }
    assert all(
        set(part) == {"configured", "anomalies"} for part in data["parts"].values()
    )
    assert data["anomalies"] == sorted(data["anomalies"])
    assert "@" not in text


@pytest.mark.django_db
def test_dy7161_publication_distinguishes_the_fail_closed_mode_from_a_signed_directory(
    tmp_path, monkeypatch
):
    missing = tmp_path / "absent"
    monkeypatch.setattr(onboarding_guard, "DIRECTORY", missing)
    assert facts("publication")[0] == {
        "directory_present": False,
        "trusted": False,
        "hold_marker": False,
        "receipts": 0,
        "guard_hold": False,
    }
    directory = tmp_path / "published"
    directory.mkdir(mode=0o750)
    os.chmod(directory, 0o750)
    (directory / ("a" * 64 + ".json")).write_text("{}")
    monkeypatch.setattr(onboarding_guard, "DIRECTORY", directory)
    untrusted, _ = facts("publication")  # not owned by the trusted uid: never trusted
    assert (
        untrusted["directory_present"] is True
        and untrusted["trusted"] is False
        and untrusted["guard_hold"] is True
    )
    monkeypatch.setattr(onboarding_guard, "TRUSTED_UID", os.getuid())
    trusted, _ = facts("publication")
    assert trusted == {
        "directory_present": True,
        "trusted": True,
        "hold_marker": False,
        "receipts": 1,
        "guard_hold": False,
    }
    (directory / "IMMEDIATE_HOLD").write_text("")
    held, _ = facts("publication")
    assert held["hold_marker"] is True and held["guard_hold"] is True


@pytest.mark.django_db
def test_dy7161_serving_carries_the_receipt_heartbeat_and_every_anomaly_code():
    data, _ = facts("serving")
    assert data["receipt"]["migrations_pending"] == 0 and set(data["receipt"]) >= {
        "commit",
        "schema_heads",
    }
    assert set(data["heartbeat"]) == {"configured", "age_seconds"}
    assert data["anomalies"] == sorted(data["anomalies"])
    assert all(re.fullmatch(r"[a-z_]+\.[a-z_]+", code) for code in data["anomalies"])
