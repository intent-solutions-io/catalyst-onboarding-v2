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
from django.db import connection, transaction
from django.db.utils import InternalError

from config import release_readback as readback
from workflow import onboarding_guard
from workflow.models import AutomationPause, PendingAction


DANGLING = 2_000_000_000  # an id no row has: foreign keys are deferred, and these rows are never committed


@pytest.fixture
def uncommitted(db):
    """These tests insert rows whose parents do not exist (foreign keys are deferred): the surrounding transaction is
    rolled back, never committed, so the end-of-test constraint check is skipped."""
    yield
    transaction.set_rollback(True)


def facts(section, baseline=None):
    out = StringIO()
    args = ["--baseline", baseline] if baseline else []
    call_command("catalyst_release", "readback", section, *args, stdout=out)
    return json.loads(out.getvalue()), out.getvalue()


def row(kind, status, **fields):
    fields.setdefault("input_ref", f"synthetic-{uuid.uuid4()}")
    return PendingAction.objects.create(
        kind=kind,
        subject_type="application",
        subject_id=uuid.uuid4(),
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
    def boom(cursor, baseline=None):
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
def test_9kg1111_fence_records_the_history_mode_the_guard_will_run_in(
    settings, monkeypatch
):
    from datetime import datetime, timezone as utc_zone

    name = "CATALYST_ONBOARDING_HISTORY_MODE"
    assert (name, ("seven_sources", "v2_records")) in readback.FENCE_MODES
    assert facts("fence")[0]["modes"][name] == "seven_sources"
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "v2_records"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2027-01-15"
    settings.CATALYST_ONBOARDING_HISTORY_MODE_REF = "owner-2026-12-18-synthetic-mode"
    today = datetime(2026, 12, 20, 12, 0, tzinfo=utc_zone.utc)
    monkeypatch.setattr(
        readback, "timezone", type("Clock", (), {"now": staticmethod(lambda: today)})
    )
    assert facts("fence")[0]["modes"][name] == "v2_records"
    # A configured mode past its last day is the seven-source policy, and the record says so.
    settings.CATALYST_ONBOARDING_HISTORY_MODE_UNTIL = "2026-12-19"
    assert facts("fence")[0]["modes"][name] == "seven_sources"
    settings.CATALYST_ONBOARDING_HISTORY_MODE = "records"
    changed, text = facts("fence")
    assert changed["modes"][name] == "other" and "records" not in text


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
def test_dy7161_effects_count_the_ledger_by_state():
    row("send_message", "done")
    row("provision_create", "done")
    row("collect", "done")
    row("process_reply", "done")
    row("file_copy", "done")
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
    ledger = data["ledger"]
    assert {k: v for k, v in ledger.items() if k not in ("max_id", "db_now")} == {
        "rows": 10,
        "queued": 1,
        "running_live_lease": 1,
        "running_expired_lease": 1,
        "uncertain": 1,
        "held": 1,
        "done": 5,
    }
    assert ledger["max_id"] == PendingAction.objects.order_by("-id").first().id
    assert re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", ledger["db_now"]
    )
    assert "since" not in data  # nothing is compared without a baseline


@pytest.mark.django_db
def test_dy7161_effects_reports_the_journal_head_without_entry_content(effect_journal):
    from workflow import journal

    journal.ensure_genesis()
    assert journal.append("model_usage", "usage:2026-10-20", {"requests": 7})
    data, text = facts("effects")
    seq, digest, identity = journal.head()
    assert (
        data["journal"]
        == {
            "configured": True,
            "readable": True,
            "seq": seq,
            "hash": digest,
            "id": identity,
        }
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


def handler_kinds():
    from django.conf import settings

    return set(settings.CATALYST_ACTION_HANDLERS)


CLASSES = {
    "local": readback.LOCAL_KINDS,
    "deciding": readback.DECIDING_KINDS,
    "guarded": readback.GUARDED_KINDS,
    "exempt": readback.EXEMPT_KINDS,
    "unguarded_effect": readback.UNGUARDED_EFFECT_KINDS,
    "message": readback.MESSAGE_KINDS,
}


def test_dy7161_every_handler_kind_is_in_exactly_one_class():
    """W1: an exact partition of the registered handlers. A new kind fails here until it is classified, and a kind in
    two classes (guarded and allowed) cannot hide a completion."""
    handlers = handler_kinds()
    assert set().union(*CLASSES.values()) == handlers
    assert sum(len(kinds) for kinds in CLASSES.values()) == len(handlers)


def test_dy7161_the_guarded_class_is_derived_from_the_onboarding_guard_registry():
    from workflow import onboarding_sources as sources

    # Every ledger kind through which a discovered effect is found is guarded, or decides and queues (judged on what it
    # queued), or is a message (classed by content).
    for kind in set(sources.DISCOVERY_KIND.values()):
        assert (
            kind
            in readback.GUARDED_KINDS | readback.DECIDING_KINDS | readback.MESSAGE_KINDS
        ), kind
    # The timer decides. Its queued reminder is discovered and classified at the message send.
    assert sources.REMINDER in sources.DISCOVERED
    assert sources.REMINDER not in sources.HELD
    assert sources.DISCOVERY_KIND[sources.REMINDER] == "send_message"
    assert "send_message" in readback.MESSAGE_KINDS
    # The held effects that are ledger kinds of their own.
    for effect in (
        "lapse",
        "decline",
        "hold_notice",
        "agent_answer",
    ):
        assert effect in sources.HELD
    for kind in (
        "remind",
        "lapse",
        "remind_signing",
        "send_decline",
        "send_hold_notice",
        "agent_reply",
    ):
        assert kind in readback.DECIDING_KINDS, kind
    # The exempt effects that are ledger kinds: the withdrawal confirmation; an identity confirmation is a message.
    assert "withdrawal_confirmation" in sources.EXEMPT
    assert "provision_withdraw_send" in readback.EXEMPT_KINDS
    assert "member_password_reset" in sources.EXEMPT
    assert "member_reset_send" in readback.EXEMPT_KINDS
    # What the guard never holds stays allowed, and the kinds that send, provision or sign never are.
    for kind in ("file_copy", "store_agreement", "cancel_envelope", "cancel_agreement", "provision_revoke",
                 "twenty_project", "twenty_details_fill", "community_reconcile", "community_revoke"):  # fmt: skip
        assert kind in readback.UNGUARDED_EFFECT_KINDS and kind not in sources.EFFECTS
    for kind in ("send_receipt", "send_verification", "create_agreement", "distribute_agreement",
                 "send_signing_link", "countersign_agreement", "provision_create", "provision_invite",
                 "provision_welcome_password"):  # fmt: skip
        assert kind in readback.GUARDED_KINDS, kind


def provider_effect_sites_in_local_handlers(registry, handlers, local):
    """The registry sites of a provider family (mail, Documenso, mailbox host, IMAP, Twenty) that live in the handler
    class of a kind classified local, and module-level helpers of a module whose handlers are all local."""
    families = {"smtp", "django_mail", "documenso", "mailhost", "imap", "twenty"}
    by_class = {path: kind for kind, path in handlers.items()}
    found = []
    for key, sites in registry.items():
        if not families & set(sites):
            continue
        module, _, function = key.partition(":")
        owner = function.rpartition(".")[0]
        if owner:
            kind = by_class.get(f"{module}.{owner}")
            if kind in local:
                found.append(key)
        else:
            kinds = {
                kind for path, kind in by_class.items() if path.startswith(module + ".")
            }
            if kinds and kinds <= set(local):
                found.append(key)
    return found


def test_dy7161_no_provider_effect_site_lives_in_a_handler_classified_local():
    """W4: LOCAL_KINDS is tied to workflow/effects.py. A site that sends, signs, creates or writes a provider record
    inside a handler classed local fails here, so a handler cannot gain an effect without leaving the local class."""
    from django.conf import settings

    from workflow import effects

    assert (
        provider_effect_sites_in_local_handlers(
            effects.REGISTRY, settings.CATALYST_ACTION_HANDLERS, readback.LOCAL_KINDS
        )
        == []
    )
    # The check can fire: a registry that puts an SMTP send in a local handler, or a Twenty write in a module helper of
    # local handlers only, is found.
    synthetic = {
        "correspondence.inbound:Collect.run": {"smtp": object()},
        "correspondence.inbound:FileCopy.run": {"imap": object()},
    }
    assert provider_effect_sites_in_local_handlers(
        synthetic, settings.CATALYST_ACTION_HANDLERS, readback.LOCAL_KINDS
    ) == ["correspondence.inbound:Collect.run"]
    helper = {"agreements.completion:poke": {"documenso": object()}}
    # agreements.completion's handlers read_agreement (local), advance_agreements and cancel_agreement are not all
    # local, so a module-level site there is not a local-only module; a module of local handlers only would be.
    assert (
        provider_effect_sites_in_local_handlers(
            helper, settings.CATALYST_ACTION_HANDLERS, readback.LOCAL_KINDS
        )
        == []
    )
    local_only = {
        **settings.CATALYST_ACTION_HANDLERS,
        "x_local": "agreements.localonly.Probe",
    }
    assert provider_effect_sites_in_local_handlers(
        {"agreements.localonly:poke": {"documenso": object()}},
        local_only,
        readback.LOCAL_KINDS | {"x_local"},
    ) == ["agreements.localonly:poke"]


def test_dy7161_classify_maps_a_row_to_its_bucket_and_an_unknown_kind_is_guarded():
    assert readback.classify("send_message", False) == ("guarded", "send_message")
    assert readback.classify("send_staff_message", False) == (
        "guarded",
        "send_staff_message",
    )
    assert readback.classify("send_message", True) == (
        "exempt",
        "send_message.identity_confirmation",
    )
    assert readback.classify("provision_withdraw_send", False) == (
        "exempt",
        "provision_withdraw_send",
    )
    assert readback.classify("file_copy", False) == ("allowed", "file_copy")
    assert readback.classify("collect", False) == ("allowed", "collect")
    assert readback.classify("send_verification", False)[0] == "guarded"
    assert readback.classify("staff_verification", False) == (
        "allowed",
        "staff_verification",
    )
    assert readback.classify("a_kind_nobody_has_heard_of", False)[0] == "guarded"


def synthetic_message(kind="agent_answer"):
    from applications.models import Application
    from correspondence.models import ApprovedMessage

    address = f"m{uuid.uuid4().hex[:10]}@example.test"
    application = Application.objects.create(
        email=address, email_key=address, display_name="Synthetic"
    )
    return ApprovedMessage.objects.create(
        kind=kind,
        application=application,
        recipient="applicant@example.test",
        authorized_by="synthetic",
        authority="agent",
        content_sha256="a" * 64,
    )


def baseline_for(**changes):
    value = {
        "ledger": {"max_id": 0, "fenced_at": "2000-01-01T00:00:00.000000Z"},
        "journal": {"identity": "journal-synthetic-0001", "seq": 0, "hash": "0" * 64},
        "evidence": {
            "max_ids": {name: 0 for name in readback.EVIDENCE_NAMES},
            "retries": [],
        },
    }
    value["ledger"].update(changes.pop("ledger", {}))
    value["journal"].update(changes.pop("journal", {}))
    value["evidence"]["max_ids"].update(changes.pop("max_ids", {}))
    value["evidence"]["retries"] = changes.pop("retries", [])
    assert not changes
    return json.dumps(value)


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7161_since_the_fence_each_completion_is_classed_by_what_it_carried(
    effect_journal,
):
    """W1: an identity confirmation, the guard's other exempt send, a filing and the like are allowed; a question, a
    staff reply, a receipt, an agreement step and a kind nobody classified are guarded, completed or failed."""
    from correspondence.models import AddressChange
    from django.utils import timezone

    identity, challenge = synthetic_message(), synthetic_message()
    question, reply = synthetic_message(), synthetic_message()
    AddressChange.objects.create(
        application_id=DANGLING,
        held_message_id=DANGLING,
        verified_request_id=identity.id,
        new_address_challenge_id=challenge.id,
        new_address="new@example.test",
        expires_at=timezone.now(),
    )
    row("send_message", "done", input_ref=str(identity.send_ref))
    row("send_staff_message", "done", input_ref=str(challenge.send_ref))
    row("send_message", "done", input_ref=str(question.send_ref))
    row("send_staff_message", "done", input_ref=str(reply.send_ref))
    row("send_message", "failed", input_ref=str(question.send_ref))
    row("provision_withdraw_send", "done")
    row("file_copy", "done")
    row("file_copy", "done")
    row("store_agreement", "done")
    row("collect", "done")
    row("send_receipt", "done")
    row("send_verification", "failed")
    row("issue_nda", "done")
    row("a_kind_nobody_has_heard_of", "done")
    row("send_message", "queued")  # not finished: not counted either way
    row("send_message", "held")
    data, text = facts(
        "effects",
        baseline_for(ledger={"fenced_at": "2999-01-01T00:00:00.000000Z", "max_id": 0}),
    )
    since = data["since"]["ledger"]
    assert since["done"] == {
        "guarded": {
            "a_kind_nobody_has_heard_of": 1,
            "send_message": 1,
            "send_receipt": 1,
            "send_staff_message": 1,
        },
        "exempt": {
            "provision_withdraw_send": 1,
            "send_message.identity_confirmation": 1,
            "send_staff_message.identity_confirmation": 1,
        },
        "allowed": {
            "collect": 1,
            "file_copy": 2,
            "issue_nda": 1,
            "store_agreement": 1,
        },
    }
    assert since["failed"] == {
        "guarded": {"send_message": 1, "send_verification": 1},
        "exempt": {},
        "allowed": {},
    }
    # Codes and counts only: no reference, address or row number.
    assert "example.test" not in text and str(identity.send_ref) not in text


@pytest.mark.django_db
def test_dy7161_since_the_fence_a_row_counts_by_its_id_or_by_when_it_last_changed():
    old = row("send_message", "done")
    top = PendingAction.objects.order_by("-id").first().id
    # Fenced in the future with the highest id so far: only a newer id counts (a row from before is excluded).
    row("send_verification", "done")
    future = baseline_for(
        ledger={"max_id": top, "fenced_at": "2999-01-01T00:00:00.000000Z"}
    )
    data, _ = facts("effects", future)
    assert data["since"]["ledger"]["done"]["guarded"] == {"send_verification": 1}
    # Fenced long ago with a huge id: a row counts by when it last changed (a row queued before the fence and
    # completed after it).
    past = baseline_for(
        ledger={"max_id": 10**9, "fenced_at": "2000-01-01T00:00:00.000000Z"}
    )
    data, _ = facts("effects", past)
    assert data["since"]["ledger"]["done"]["guarded"] == {
        "send_message": 1,
        "send_verification": 1,
    }
    assert old.id <= top


@pytest.mark.django_db
def test_dy7161_a_baseline_is_strictly_typed_and_only_the_effects_section_takes_one():
    good = json.loads(baseline_for())
    readback.parse_baseline(json.dumps(good))
    broken = [
        {**good, "extra": 1},
        {"ledger": good["ledger"]},
        {**good, "ledger": {**good["ledger"], "max_id": "1"}},
        {**good, "ledger": {**good["ledger"], "max_id": -1}},
        {**good, "ledger": {**good["ledger"], "fenced_at": "2026-12-16"}},
        {**good, "ledger": {**good["ledger"], "fenced_at": "2026-12-16T10:00:00Z"}},
        {**good, "journal": {**good["journal"], "hash": "z" * 64}},
        {**good, "journal": {**good["journal"], "seq": True}},
        {**good, "journal": {**good["journal"], "identity": "has space"}},
        {**good, "journal": {**good["journal"], "identity": "", "seq": 4}},
        {"ledger": good["ledger"], "journal": good["journal"]},  # no evidence
        {**good, "evidence": {**good["evidence"], "extra": 1}},
        {**good, "evidence": {"max_ids": good["evidence"]["max_ids"]}},
        {**good, "evidence": {**good["evidence"], "max_ids": {"outbound_message": 0}}},
        {
            **good,
            "evidence": {
                **good["evidence"],
                "max_ids": {**good["evidence"]["max_ids"], "outbound_message": -1},
            },
        },
        {
            **good,
            "evidence": {
                **good["evidence"],
                "max_ids": {**good["evidence"]["max_ids"], "outbound_message": True},
            },
        },
        {**good, "evidence": {**good["evidence"], "retries": ["not-a-digest"]}},
        {**good, "evidence": {**good["evidence"], "retries": ["a" * 16] * 501}},
    ]
    for value in broken:
        with pytest.raises((ValueError, KeyError, TypeError)):
            readback.parse_baseline(json.dumps(value))
    with pytest.raises(CommandError):
        facts("effects", "{not json")
    with pytest.raises(CommandError):
        facts("fence", baseline_for())


@pytest.mark.django_db
def test_dy7161_the_journal_since_the_fence_must_descend_from_the_fenced_head(
    effect_journal,
):
    from workflow import journal

    journal.ensure_genesis()
    assert journal.append("model_usage", "usage:2026-10-20", {"requests": 1})
    seq, digest, identity = journal.head()
    anchor = {"identity": identity, "seq": seq, "hash": digest}
    assert journal.append("model_usage", "usage:2026-10-21", {"requests": 2})
    assert journal.append("staff_item_resolved", "item:synthetic", {"reason": "synthetic", "resolution": "synthetic"})  # fmt: skip
    assert journal.append(
        "community_effect",
        "community:synthetic",
        {"revision": 1, "operation": "grant", "role": "member"},
    )
    data, text = facts("effects", baseline_for(journal=anchor))
    since = data["since"]["journal"]
    assert since == {
        "ancestor": True,
        "code": "",
        "new_kinds": {
            "community_effect": 1,
            "model_usage": 1,
            "staff_item_resolved": 1,
        },
    }
    assert "usage:2026" not in text and "community:synthetic" not in text
    # A different journal, a different hash at that position and a truncated journal are not descendants.
    for changed in (
        {"identity": "another-journal"},
        {"hash": "1" * 64},
        {"seq": seq + 50},
    ):
        data, _ = facts("effects", baseline_for(journal={**anchor, **changed}))
        assert data["since"]["journal"]["ancestor"] is False
        assert data["since"]["journal"]["code"] == "journal_mismatch"
        assert data["since"]["journal"]["new_kinds"] == {}


@pytest.mark.django_db
def test_dy7161_an_unreadable_journal_has_no_descent_to_report(effect_journal):
    from workflow import journal

    journal.ensure_genesis()
    path = effect_journal / journal.FILE
    path.write_bytes(path.read_bytes() + b"{torn")
    data, _ = facts("effects", baseline_for())
    assert data["journal"]["readable"] is False
    assert data["since"]["journal"] is None


def digest_of(name, pk):
    return readback._digest(name, pk)


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7161_uncertainty_is_reported_as_digests_of_identity_from_every_source(
    effect_journal,
):
    """W3: a ledger row, an attempt still `sending` in agreements, provisioning or outbound mail, a credential round left
    uncertain and a journal record begun and not done. Identity, not count: the digests are one-way and differ."""
    from agreements.models import EnvelopeAttempt
    from correspondence.models import OutboundMessage
    from provisioning.models import CredentialSetup, ProvisioningAttempt
    from workflow import journal

    journal.ensure_genesis()
    empty, _ = facts("effects")
    assert empty["uncertain"]["too_many"] is False
    assert set(empty["uncertain"]["sets"]) == {
        "ledger",
        "envelope_attempt",
        "provisioning_attempt",
        "outbound_message",
        "credential_setup",
        "journal",
    }
    assert all(found == [] for found in empty["uncertain"]["sets"].values())
    pending = row("send_message", "uncertain")
    envelope = EnvelopeAttempt.objects.create(
        instance_id=DANGLING, step="create", external_key="synthetic", outcome="sending"
    )
    EnvelopeAttempt.objects.create(
        instance_id=DANGLING,
        step="distribute",
        external_key="synthetic-2",
        outcome="succeeded",
    )
    attempt = ProvisioningAttempt.objects.create(
        request_id=DANGLING, step="create", outcome="sending"
    )
    outbound = OutboundMessage.objects.create(
        application_id=DANGLING,
        pending_action=pending,
        attempt_number=1,
        template_key="synthetic",
        template_version="1",
        recipient="applicant@example.test",
        status="sending",
    )
    one = CredentialSetup.objects.create(
        request_id=DANGLING,
        series=1,
        recipient="applicant@example.test",
        state="set_uncertain",
    )
    two = CredentialSetup.objects.create(
        request_id=DANGLING,
        series=2,
        recipient="applicant@example.test",
        state="invitation_sending",
    )
    CredentialSetup.objects.create(
        request_id=DANGLING,
        series=3,
        recipient="applicant@example.test",
        state="expired",
    )
    assert journal.append(
        "agreement_countersign", "countersign:synthetic", {"phase": "begun"}
    )
    data, text = facts("effects")
    sets = data["uncertain"]["sets"]
    assert sets["ledger"] == [digest_of("ledger", pending.id)]
    assert sets["envelope_attempt"] == [digest_of("envelope_attempt", envelope.id)]
    assert sets["provisioning_attempt"] == [
        digest_of("provisioning_attempt", attempt.id)
    ]
    assert sets["outbound_message"] == [digest_of("outbound_message", outbound.id)]
    assert len(sets["credential_setup"]) == 2 and set(sets["credential_setup"]) == {
        digest_of("credential_setup", one.id),
        digest_of("credential_setup", two.id),
    }
    assert sets["journal"] == [
        readback._digest("journal", "agreement_countersign", "countersign:synthetic")
    ]
    assert "synthetic" not in text and "example.test" not in text
    # Done closes the journal record.
    assert journal.append(
        "agreement_countersign",
        "countersign:synthetic",
        {"phase": "done", "outcome": "signed"},
    )
    closed, _ = facts("effects")
    assert closed["uncertain"]["sets"]["journal"] == []


@pytest.mark.django_db
def test_9kg_117_a_completed_erasure_is_no_uncertain_effect_and_an_open_one_still_is(
    effect_journal,
):
    """The completion is an entry of its own kind. While it was not read, each finished erasure stayed an uncertain effect
    that every later release had to accept by hand. An erasure begun again is open until it is completed again. A refusal
    ends one that changed nothing (erasure/service.py writes none after a commit)."""
    from erasure import record
    from workflow import journal

    journal.ensure_genesis()
    secret, kid = b"synthetic-erasure-key-" + b"k" * 32, "0" * 16
    finished, begun = uuid.uuid4(), uuid.uuid4()

    def intent(ref):
        record.append_intent(
            ref, "0" * 64, kid, "synthetic-ref", "synthetic", [], [], [], secret
        )

    def open_erasures():
        return facts("effects")[0]["uncertain"]["sets"]["journal"]

    def digest(ref):
        return readback._digest("journal", "erasure_intent", record.entry_key(ref))

    intent(finished)
    intent(begun)
    assert open_erasures() == sorted([digest(finished), digest(begun)])
    record.append_complete(finished, "0" * 64, kid, "erased", 1, secret)
    assert open_erasures() == [digest(begun)]
    intent(finished)
    assert open_erasures() == sorted([digest(finished), digest(begun)])
    record.append_complete(finished, "0" * 64, kid, "already_erased", 0, secret)
    assert open_erasures() == [digest(begun)]
    record.append_complete(begun, "0" * 64, kid, "refused_protective_hold", 0, secret)
    assert open_erasures() == []


@pytest.mark.django_db
def test_dy7161_a_source_table_this_release_does_not_have_holds_no_rows(monkeypatch):
    monkeypatch.setattr(
        readback,
        "UNCERTAIN_SOURCES",
        (
            ("ledger", "workflow_pendingaction", "status = 'uncertain'"),
            ("outbound_message", "table_no_release_has", "status = 'sending'"),
        ),
    )
    data, _ = facts("effects")
    assert data["uncertain"]["sets"]["outbound_message"] == []


@pytest.mark.django_db
def test_dy7161_a_set_larger_than_the_limit_is_reported_as_too_many_never_truncated_silently(
    monkeypatch,
):
    monkeypatch.setattr(readback, "MAX_UNCERTAIN", 2)
    for _ in range(3):
        row("send_message", "uncertain")
    data, _ = facts("effects")
    assert data["uncertain"]["too_many"] is True
    assert len(data["uncertain"]["sets"]["ledger"]) == 2


def test_dy7161_the_exempt_set_is_six_and_the_programs_and_runbook_name_exactly_those():
    """S1: the fail-closed mode lets the guard's exempt effects through. The set is the registry's, nothing else; the
    readback program and the runbook must say so, with the same six names."""
    from workflow import onboarding_sources as sources

    six = {
        "send_signed_copy",  # bbl.26
        "member_password_reset",  # dy7.11.3
        "withdrawal_confirmation",
        "identity_confirmation",
        "provision_checklist_create",
        "provision_reveal_password",
    }
    assert set(sources.EXEMPT) == six
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    header = (
        open(os.path.join(root, "deploy", "production", "check-rollout"))
        .read()
        .split("set -euo")[0]
    )
    runbook = open(
        os.path.join(root, "deploy", "production", "guarded-rollout.md")
    ).read()
    for name in six:
        assert name in header and name in runbook, name
    assert "six exempt" in header and "six exempt" in runbook.lower()
    assert (
        "three" not in header.lower().replace("three-way", "")
        and "three exempt" not in runbook.lower()
    )


def check_rollout_literals():
    import ast

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    source = open(os.path.join(root, "deploy", "production", "check-rollout")).read()
    code = source.split("<<'PYTHON'\n", 1)[1].rsplit("\nPYTHON", 1)[0]
    tree = ast.parse(code)
    return {
        node.targets[0].id: (
            node.value.left.value * node.value.right.value
            if node.targets[0].id == "GENESIS_HASH"  # `"0" * 64`
            else ast.literal_eval(node.value)
        )
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id
        in {
            "EXPECTED_JOURNAL",
            "UNCERTAIN_SOURCES",
            "BUCKETS",
            "GENESIS_HASH",
            "EVIDENCE_NAMES",
            "EVIDENCE_SOURCES",
        }
    }


def test_dy7161_check_rollout_and_the_readback_agree_on_the_lists_they_share():
    literals = check_rollout_literals()
    assert literals["EXPECTED_JOURNAL"] == set(readback.EXPECTED_JOURNAL_KINDS)
    from workflow import journal as effect_journal_module

    assert literals["GENESIS_HASH"] == effect_journal_module.GENESIS
    assert literals["UNCERTAIN_SOURCES"] == {
        name for name, _, _ in readback.UNCERTAIN_SOURCES
    } | {"journal"}
    assert set(literals["BUCKETS"]) == {"guarded", "exempt", "allowed"}
    assert literals["EVIDENCE_NAMES"] == set(readback.EVIDENCE_NAMES)
    assert literals["EVIDENCE_SOURCES"] == set(readback.EVIDENCE_SOURCES)
    # The journal kinds the window expects are real kinds, and never one the guard or a restore treats as an effect.
    from workflow import journal

    assert readback.EXPECTED_JOURNAL_KINDS <= set(journal.KINDS)
    assert {
        "agreement_countersign",
        "custody_rotation",
        "custody_key_destroyed",
        "custody_orphan_reaped",
        "restore",
        "repair",
        "genesis",
    }.isdisjoint(readback.EXPECTED_JOURNAL_KINDS)


@pytest.mark.django_db
def test_dy7161_roles_reports_the_effective_matrix_including_the_source_role(settings):
    data, text = facts("roles")
    assert set(data["roles"]) == set(settings.CATALYST_DB_ROLES)
    assert all(value["exists"] for value in data["roles"].values())
    assert data["current_user_is_app"] is True
    assert data["contract"] and all(data["contract"].values()), data["contract"]
    # The read-only roles (source, and the identity capture producer's own) are read back by the same facts.
    assert set(readback.READ_ONLY_ROLE_KEYS) == {
        "source",
        "capture_identity",
        "capture_correspondence",
        "capture_agreements",
        "capture_flask_history",
        "capture_membership",
        "capture_mailbox",
    }
    for key in readback.READ_ONLY_ROLE_KEYS:
        assert data[key]["readable_tables"] > 0, key
        assert data[key]["writable_tables"] == 0 and data[key]["schema_create"] is False
    # Pin the effective count independently of the capture projection. Correspondence
    # reads 12 tables from workflow 0013, five from 0014 and staff holds from 0021.
    assert data["capture_identity"]["readable_tables"] == 3
    assert data["capture_correspondence"]["readable_tables"] == 18
    assert data["capture_flask_history"]["readable_tables"] == 4
    assert data["capture_membership"]["readable_tables"] == 6
    assert data["capture_mailbox"]["readable_tables"] == 6
    assert data["capture_agreements"]["readable_tables"] == 11  # workflow 0016, 0018
    assert (
        data["source"]["readable_tables"] > data["capture_identity"]["readable_tables"]
    )
    assert not any(data["roles"][key][flag] for key in ("app", "retention", "backup", "fetcher", "source", "capture_identity", "capture_correspondence", "capture_agreements")
                   for flag in readback.ROLE_FLAGS)  # fmt: skip
    assert not any(
        data["member_of"].get(key) for key in data["roles"] if key != "owner"
    )
    for name in settings.CATALYST_DB_ROLES.values():
        assert name not in text  # role keys only, never the login names


@pytest.mark.django_db
def test_dy7161_roles_reports_a_missing_role_and_asks_no_grants_of_it(settings):
    declared = dict(settings.CATALYST_DB_ROLES)
    settings.CATALYST_DB_ROLES = {
        **settings.CATALYST_DB_ROLES,
        "source": "catalyst_source_absent",
    }
    data, _ = facts("roles")
    assert data["roles"]["source"]["exists"] is False
    assert data["contract"] == {} and data["source"] == {}
    assert data["capture_identity"] == {} and data["capture_correspondence"] == {}
    assert data["capture_agreements"] == {}
    settings.CATALYST_DB_ROLES = {
        **declared,
        "capture_identity": "catalyst_capture_identity_absent",
    }
    data, _ = facts("roles")
    assert data["roles"]["capture_identity"]["exists"] is False
    assert data["roles"]["source"]["exists"] is True
    assert (
        data["contract"] == {}
        and data["source"] == {}
        and data["capture_identity"] == {}
    )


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
    # not owned by the trusted uid: never trusted (a uid that is not ours, so root's own directory is no exception)
    monkeypatch.setattr(onboarding_guard, "TRUSTED_UID", os.getuid() + 1)
    untrusted, _ = facts("publication")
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


# ---- B1: what a DONE row of a kind says --------------------------------------------------------------------------------
def provider_families():
    return {"smtp", "django_mail", "documenso", "mailhost", "imap", "twenty"}


def handler_class_sites():
    """{ledger kind: the registry keys of a provider family inside that kind's handler class}."""
    from django.conf import settings

    from workflow import effects

    by_class = {path: kind for kind, path in settings.CATALYST_ACTION_HANDLERS.items()}
    found = {kind: [] for kind in settings.CATALYST_ACTION_HANDLERS}
    for key, sites in effects.REGISTRY.items():
        if not provider_families() & set(sites):
            continue
        module, _, function = key.partition(":")
        owner = function.rpartition(".")[0]
        kind = by_class.get(f"{module}.{owner}") if owner else None
        if kind:
            found[kind].append(key)
    return found


def test_dy7161_a_deciding_kind_has_no_provider_effect_of_its_own_and_can_finish_without_doing_anything():
    """B1: `coordinate_case` finishes DONE on every pass, and agent_reply, routine_advance, run_assessment and
    start_evidence_collection can finish DONE on a pass that decided nothing (superseded, ineligible, a cap, no
    proposal). A DONE row of such a kind is no evidence of an applicant-facing effect, so it is allowed; what it queued
    is a row of its own kind, judged there. The class is tied to workflow/effects.py: a handler gaining a provider site
    has to leave it."""
    sites = handler_class_sites()
    for kind in sorted(readback.DECIDING_KINDS):
        assert sites[kind] == [], (kind, sites[kind])
        assert readback.classify(kind, False) == ("allowed", kind)
    # The five kinds named in the review are in it, and none of them is guarded any more.
    for kind in (
        "coordinate_case",
        "agent_reply",
        "routine_advance",
        "run_assessment",
        "start_evidence_collection",
    ):
        assert kind in readback.DECIDING_KINDS and kind not in readback.GUARDED_KINDS
    # The check can fire: a deciding kind whose handler class carries a send is found.
    assert provider_effect_sites_in_local_handlers(
        {"assessments.coordinator:CoordinateCase.run": {"django_mail": object()}},
        {"coordinate_case": "assessments.coordinator.CoordinateCase"},
        readback.DECIDING_KINDS,
    ) == ["assessments.coordinator:CoordinateCase.run"]


def test_dy7161_every_guarded_kind_is_an_effect_behind_its_own_onboarding_guard():
    """B1: a kind is guarded only when its handler class itself sends, creates or distributes (a registered provider
    site in the class) and the class passes the onboarding guard (a call site the dispatch scan maps to that kind's
    effects). Before the guard its handler can only cancel, fail or requeue, or settle a replay of a send already
    accepted; it never completes an applicant-facing effect, so a guarded DONE row is the guard's pass."""
    import re

    from django.conf import settings

    from tests.support import ROOT
    from tests.test_dispatch_coverage import SITES
    from workflow import onboarding_sources as sources

    sites = handler_class_sites()
    for kind in sorted(readback.GUARDED_KINDS):
        assert sites[kind], f"{kind}: guarded without a provider effect in its class"
        module_path, _, cls = settings.CATALYST_ACTION_HANDLERS[kind].rpartition(".")
        module_file = module_path.replace(".", "/") + ".py"
        effects_asked = {kind} | {
            effect
            for effect, ledger_kind in sources.DISCOVERY_KIND.items()
            if ledger_kind == kind
        }
        guards = [
            site
            for site, asked in SITES.items()
            if site[0] == module_file
            and site[1].split(".")[0] == cls
            and asked & effects_asked
        ]
        assert guards, f"{kind}: no guard call in {cls}"
    # The kinds that send, provision or sign and the kinds that only decide never overlap.
    assert not readback.GUARDED_KINDS & readback.DECIDING_KINDS
    # A pre-guard exit of the send handlers is a cancellation, a refusal or a requeue: only a settled replay is DONE.
    for name in ("verification", "receipt"):
        source = (ROOT / "correspondence" / f"{name}.py").read_text()
        assert "Stop(Status.CANCELLED, reason)" in source
        assert not re.search(r"Stop\(\s*Status\.DONE", source)
    assert (
        "intake_mail_already_accepted"
        in (ROOT / "correspondence" / "intake_dispatch.py").read_text()
    )


@pytest.mark.django_db
def test_dy7161_a_deciding_row_that_finished_is_allowed_and_what_it_queued_is_judged_on_its_own_kind():
    for kind in sorted(readback.DECIDING_KINDS):
        row(kind, "done")
    row("send_message", "done")  # what a decider queued, finished
    data, _ = facts(
        "effects",
        baseline_for(ledger={"fenced_at": "2999-01-01T00:00:00.000000Z", "max_id": 0}),
    )
    done = data["since"]["ledger"]["done"]
    assert done["guarded"] == {"send_message": 1}
    assert done["allowed"] == {kind: 1 for kind in sorted(readback.DECIDING_KINDS)}
    assert done["exempt"] == {}


# ---- B2: the journal entries the window may hold ---------------------------------------------------------------------
# Writers with no ledger kind of their own: staff on the live web or an owner command. Every other writer is owned by a
# handler class (or by the module of its handlers) and takes the class of that handler.
STAFF_WEB_WRITERS = {
    "accounts.journal_hooks",
    "assessments.interpret",
    "correspondence.address_change",
    "correspondence.address_retention",
    "correspondence.staff_actions",
    "correspondence.staff_items",
    "provisioning.community",
    # bbl.25.30: owner commands and the automatic release record the existing-mailbox mark; no provider call.
    "provisioning.holders",
    # An owner-run erasure (it only removes): its intent, completion and handoff records may fall in the window.
    "erasure.record",
}
# A kind written here is refused in the window: a custody rotation, a restore or the journal's own recovery, and the
# replay marker of erasures after a restore; none is something a serving release does on its own.
REFUSED_WRITERS = {
    "agreements.keystore",
    "agreements.management.commands.catalyst_custody_keys",
    "config.backup",
    "erasure.replay",
}


def journal_writers():
    from django.conf import settings

    from workflow import effects

    by_class = {path: kind for kind, path in settings.CATALYST_ACTION_HANDLERS.items()}
    for key, sites in effects.REGISTRY.items():
        if "journal" not in sites:
            continue
        module, _, function = key.partition(":")
        owner = function.rpartition(".")[0].split(".")[0]
        if owner:
            path = f"{module}.{owner}"
            owners = {by_class[path]} if path in by_class else set()
        else:
            owners = {
                kind for path, kind in by_class.items() if path.startswith(module + ".")
            }
        yield key, module, owners, set(sites["journal"].kinds)


def test_dy7161_every_journal_kind_an_allowed_handler_or_a_staff_path_writes_is_expected():
    """B2: derived from workflow/effects.py, so the readback's list and the registry cannot contradict. A kind a
    handler that is not guarded writes (an allowed, exempt or message kind) and a kind staff write on the live web are
    expected in the window; a kind only a guarded handler, custody, erasure or a restore writes is refused."""
    derived, refused, seen = set(), set(), set()
    for key, module, owners, kinds in journal_writers():
        seen.add(module)
        if owners:
            if owners - readback.GUARDED_KINDS:
                derived |= kinds
            else:
                refused |= kinds
        elif module in STAFF_WEB_WRITERS:
            derived |= kinds
        else:
            assert module in REFUSED_WRITERS, (
                f"{key}: a journal writer nobody classified"
            )
            refused |= kinds
    assert STAFF_WEB_WRITERS | REFUSED_WRITERS <= seen  # no stale module in either list
    assert derived == set(readback.EXPECTED_JOURNAL_KINDS)
    assert not refused & derived
    # The kinds the review named as legitimate in the window, and the ones that stay refused.
    assert {
        "question_withdrawn",
        "uncertain_send_decided",
        "reply_link_outcome",
        "access_revocation",
        "application_closed",
        "community_revoked",
        "community_effect",
        "mail_erasure_effect",
        "erasure_intent",
        "erasure_complete",
        "erasure_handoff",
        "erasure_letters",
    } <= set(readback.EXPECTED_JOURNAL_KINDS)
    assert {
        "agreement_countersign",
        "custody_rotation",
        "custody_key_destroyed",
        "custody_orphan_reaped",
    } <= refused


def test_dy7161_the_writer_check_can_fire_on_a_kind_that_is_not_expected(monkeypatch):
    """The comparison is not vacuous: dropping an allowed handler's kind from the expected list is found."""
    monkeypatch.setattr(
        readback,
        "EXPECTED_JOURNAL_KINDS",
        readback.EXPECTED_JOURNAL_KINDS - {"question_withdrawn"},
    )
    with pytest.raises(AssertionError):
        test_dy7161_every_journal_kind_an_allowed_handler_or_a_staff_path_writes_is_expected()


# ---- M1: an exempt send in flight ----------------------------------------------------------------------------------
@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7161_a_send_in_flight_under_a_live_lease_is_not_a_new_uncertain_effect():
    """M1: an exempt send the serving worker is making right now is `sending` with a live lease on its ledger row. It is
    not left behind; a send whose lease ran out, or whose ledger row is not running, is."""
    from datetime import timedelta

    from correspondence.models import OutboundMessage
    from django.utils import timezone

    def sending(action):
        return OutboundMessage.objects.create(
            application_id=DANGLING,
            pending_action=action,
            attempt_number=1,
            template_key="synthetic",
            template_version="1",
            recipient="applicant@example.test",
            status="sending",
        )

    now = timezone.now()
    live = row(
        "send_message",
        "running",
        lease_token=uuid.uuid4(),
        lease_expires_at=now + timedelta(hours=1),
    )
    expired = row(
        "send_message",
        "running",
        lease_token=uuid.uuid4(),
        lease_expires_at=now - timedelta(hours=1),
    )
    uncertain = row("send_message", "uncertain")
    in_flight, left, unknown = sending(live), sending(expired), sending(uncertain)
    data, _ = facts("effects")
    found = data["uncertain"]["sets"]["outbound_message"]
    assert digest_of("outbound_message", in_flight.id) not in found
    assert set(found) == {
        digest_of("outbound_message", left.id),
        digest_of("outbound_message", unknown.id),
    }


# ---- M2: an empty journal ------------------------------------------------------------------------------------------
@pytest.mark.django_db
def test_dy7161_an_empty_journal_is_fenced_at_genesis_and_gains_its_genesis_entry(
    effect_journal,
):
    """M2: nothing was ever journalled. The fence reads seq 0 at the genesis hash with no identity; the baseline is
    accepted; the journal's first write adds its genesis entry, and the descent is reported with it among the new kinds
    (the judge expects `genesis` only when the fenced journal was empty)."""
    from workflow import journal

    empty, _ = facts("effects")
    assert empty["journal"] == {
        "configured": True,
        "readable": True,
        "seq": 0,
        "hash": journal.GENESIS,
        "id": "",
    }
    anchor = {"identity": "", "seq": 0, "hash": journal.GENESIS}
    unchanged, _ = facts("effects", baseline_for(journal=anchor))
    assert unchanged["since"]["journal"] == {
        "ancestor": True,
        "code": "",
        "new_kinds": {},
    }
    assert journal.append("model_usage", "usage:2026-10-20", {"requests": 1})
    data, _ = facts("effects", baseline_for(journal=anchor))
    assert data["since"]["journal"] == {
        "ancestor": True,
        "code": "",
        "new_kinds": {"genesis": 1, "model_usage": 1},
    }


def test_dy7161_an_empty_anchor_is_accepted_only_for_an_empty_journal():
    ok = baseline_for(journal={"identity": "", "seq": 0, "hash": "0" * 64})
    assert readback.parse_baseline(ok) == json.loads(ok)
    with pytest.raises(ValueError):
        readback.parse_baseline(
            baseline_for(journal={"identity": "", "seq": 3, "hash": "0" * 64})
        )


# ---- dy7.16.3: effect evidence, not only finished ledger rows ---------------------------------------------------------
FAR_FUTURE = "2999-01-01T00:00:00.000000Z"


def outbound(action, status="sending"):
    from correspondence.models import OutboundMessage

    return OutboundMessage.objects.create(
        application_id=DANGLING,
        pending_action=action,
        attempt_number=1,
        template_key="synthetic",
        template_version="1",
        recipient="applicant@example.test",
        status=status,
    )


def fenced():
    """The fence: the highest id of every evidence table and the retried guarded rows, as the host stores them."""
    data, _ = facts("effects")
    evidence = data["evidence"]
    assert evidence["retries"]["too_many"] is False
    return {"max_ids": evidence["max_ids"], "retries": evidence["retries"]["digests"]}


def baseline_from(evidence, **ledger):
    """A baseline fenced now (by id only unless a time is given), with the fenced effect evidence."""
    top = (
        PendingAction.objects.order_by("-id").values_list("id", flat=True).first() or 0
    )
    return baseline_for(
        ledger={"max_id": top, "fenced_at": FAR_FUTURE, **ledger},
        max_ids=evidence["max_ids"],
        retries=evidence["retries"],
    )


def evidence_since(evidence, **ledger):
    data, text = facts("effects", baseline_from(evidence, **ledger))
    return data["since"]["evidence"], text


def address_change(identity, challenge):
    from correspondence.models import AddressChange
    from django.utils import timezone

    AddressChange.objects.create(
        application_id=DANGLING,
        held_message_id=DANGLING,
        verified_request_id=identity.id,
        new_address_challenge_id=challenge.id,
        new_address="new@example.test",
        expires_at=timezone.now(),
    )


def instance_with_envelope(number):
    """A native instance holding an envelope: what a countersignature claim is taken on (the database refuses a claim
    on any other)."""
    from agreements.models import (
        AgreementInstance,
        AgreementTemplateVersion,
        AgreementType,
    )
    from django.utils import timezone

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
        AgreementTemplateVersion.objects.filter(pk=template.pk).update(
            status="approved", approved_by="user:synthetic", approved_at=timezone.now()
        )
    instance = AgreementInstance.objects.create(
        application_id=DANGLING,
        agreement_type=kind,
        template_version=template,
        external_key=f"ag_synthetic{number:04d}",
    )  # a new instance starts uncreated; the envelope is recorded as the exchange would
    AgreementInstance.objects.filter(pk=instance.pk).update(
        envelope_id=f"envelope_synthetic{number:04d}"
    )
    instance.refresh_from_db()
    return instance


def claim_of(instance):
    from agreements.models import CountersignClaim

    return CountersignClaim.objects.create(
        instance=instance,
        envelope_id=instance.envelope_id,
        external_key=instance.external_key,
        holder="catalyst_v2",
    )


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7163_the_fence_records_the_highest_id_of_every_evidence_table_and_the_retried_guarded_rows(
    monkeypatch,
):
    from agreements.models import EnvelopeAttempt
    from provisioning.models import CredentialSetup, ProvisioningAttempt

    empty, _ = facts("effects")
    assert empty["evidence"] == {
        "max_ids": {name: 0 for name in readback.EVIDENCE_NAMES},
        "retries": {"digests": [], "too_many": False},
    }
    sent = outbound(row("send_message", "done"))
    envelope = EnvelopeAttempt.objects.create(
        instance_id=DANGLING, step="create", external_key="synthetic"
    )
    claim = claim_of(instance_with_envelope(1))
    attempt = ProvisioningAttempt.objects.create(request_id=DANGLING, step="create")
    setup = CredentialSetup.objects.create(
        request_id=DANGLING, series=1, recipient="applicant@example.test"
    )
    retried = row("send_receipt", "queued", attempts=1)
    row("file_copy", "queued", attempts=2)  # a kind the guard never holds
    row("send_verification", "queued", attempts=0)  # nothing was dispatched
    row("send_verification", "held", attempts=1)  # not retrying
    data, text = facts("effects")
    assert data["evidence"] == {
        "max_ids": {
            "outbound_message": sent.id,
            "envelope_attempt": envelope.id,
            "countersign_claim": claim.id,
            "provisioning_attempt": attempt.id,
            "credential_setup": setup.id,
        },
        "retries": {
            "digests": [readback._digest("retry", retried.id, 1)],
            "too_many": False,
        },
    }
    assert "example.test" not in text
    # More retried rows than the limit are reported as too many, never silently truncated.
    monkeypatch.setattr(readback, "MAX_UNCERTAIN", 1)
    row("send_staff_message", "queued", attempts=1)
    big, _ = facts("effects")
    assert big["evidence"]["retries"]["too_many"] is True
    assert len(big["evidence"]["retries"]["digests"]) == 1


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7163_a_guarded_message_row_after_the_fence_is_evidence_whatever_its_status():
    """A send still `sending`, a rendered row and a row whose ledger action is only queued are a message that began; a
    row owned by an address-change confirmation or the withdrawal confirmation is exempt. A row from before the fence is
    not counted."""
    outbound(row("send_message", "done"))  # before the fence
    base = fenced()
    identity, challenge, question = (
        synthetic_message(),
        synthetic_message(),
        synthetic_message(),
    )
    address_change(identity, challenge)
    outbound(row("send_message", "queued", input_ref=str(question.send_ref)))
    outbound(
        row(
            "send_message",
            "running",
            input_ref=str(question.send_ref),
            lease_token=uuid.uuid4(),
            lease_expires_at="2999-01-01T00:00:00Z",
        ),
        "rendered",
    )
    outbound(row("send_verification", "done"), "accepted")
    outbound(
        row("collect", "done")
    )  # a kind that never writes a message: not an exempt send, whatever it is
    outbound(row("send_message", "done", input_ref=str(identity.send_ref)))
    outbound(row("send_staff_message", "queued", input_ref=str(challenge.send_ref)))
    outbound(row("provision_withdraw_send", "done"))
    found, text = evidence_since(base)
    assert found["outbound_message"] == {
        "guarded": {"collect": 1, "send_message": 2, "send_verification": 1},
        "exempt": {
            "provision_withdraw_send": 1,
            "send_message.identity_confirmation": 1,
            "send_staff_message.identity_confirmation": 1,
        },
        "allowed": {},
    }
    assert "example.test" not in text and str(question.send_ref) not in text
    # Fenced after all of them, nothing is new.
    again, _ = evidence_since(fenced())
    assert again["outbound_message"] == {"guarded": {}, "exempt": {}, "allowed": {}}


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7163_a_documenso_or_mailbox_call_after_the_fence_is_evidence_and_a_cancel_or_read_is_not():
    from agreements.models import EnvelopeAttempt
    from provisioning.models import ProvisioningAttempt

    EnvelopeAttempt.objects.create(
        instance_id=DANGLING, step="create", external_key="k0"
    )
    ProvisioningAttempt.objects.create(request_id=DANGLING, step="create")
    base = fenced()
    EnvelopeAttempt.objects.create(
        instance_id=DANGLING, step="create", external_key="k1"
    )
    EnvelopeAttempt.objects.create(
        instance_id=DANGLING, step="distribute", external_key="k2", outcome="sending"
    )
    EnvelopeAttempt.objects.create(
        instance_id=DANGLING, step="cancel", external_key="k3"
    )
    EnvelopeAttempt.objects.create(
        instance_id=DANGLING, step="create", external_key="k4", outcome="orphan_found"
    )
    ProvisioningAttempt.objects.create(request_id=DANGLING - 5, step="create")
    ProvisioningAttempt.objects.create(request_id=DANGLING - 1, step="read")
    claim_of(instance_with_envelope(2))
    found, text = evidence_since(base)
    assert found["envelope_attempt"] == {
        "guarded": {"create": 1, "distribute": 1},
        "exempt": {},
        "allowed": {"cancel": 1, "orphan_found": 1},
    }
    assert found["provisioning_attempt"] == {
        "guarded": {"create": 1},
        "exempt": {},
        "allowed": {"read": 1},
    }
    assert found["countersign_claim"] == {
        "guarded": {"claim": 1},
        "exempt": {},
        "allowed": {},
    }
    assert "k1" not in text and "envelope_synthetic" not in text


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7163_a_credential_series_is_evidence_once_it_moves_past_being_opened():
    from provisioning.models import CredentialSetup

    def setup(series, state):
        sent = state in ("invited", "presented", "set_pending", "completed")
        return CredentialSetup.objects.create(
            request_id=DANGLING - series,
            series=series,
            recipient="applicant@example.test",
            state=state,
            # a series that was invited carries its token and expiry
            token_sha256=f"{series:064x}" if sent else "",
            expires_at="2999-01-01T00:00:00Z" if sent else None,
        )

    for series, state in enumerate(
        ("invitation_pending", "invited", "presented", "invitation_sending"), 1
    ):
        setup(series, state)
    base = fenced()
    for series, state in enumerate(
        (
            "invitation_pending",
            "expired",
            "cancelled",
            "superseded",
            "invited",
            "set_uncertain",
            "completed",
        ),
        10,
    ):
        setup(series, state)
    # Newer series: opened (and ended without a send) are allowed; any state that follows a send or a set is evidence.
    found, _ = evidence_since(base)
    assert found["credential_setup"] == {
        "guarded": {"advanced": 3},
        "exempt": {},
        "allowed": {"opened": 4},
    }
    # Older series count when they reached a sent state after the fence (by the time they last changed): invited and a
    # send that started are evidence; one the applicant presented, and one only opened, are not.
    later, _ = evidence_since(base, fenced_at="2000-01-01T00:00:00.000000Z")
    assert later["credential_setup"]["guarded"] == {"advanced": 3 + 2}
    assert later["credential_setup"]["allowed"] == {"opened": 4}


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7163_a_welcome_round_started_after_the_fence_on_an_older_series_is_evidence_and_the_applicants_own_set_is_not():
    """provision_welcome_password sets the password of a series opened before the fence (modes one_time_password and
    one_time_link): `set_started_at` at or after the fence marks the worker's round, whatever state it has reached since.
    The applicant's own set is mode set_your_own, which the sweep and the web move to set_pending by their own act."""
    from datetime import UTC, timedelta

    from django.utils import timezone
    from provisioning.models import CredentialSetup

    def older(series, mode, state, started):
        own = mode == "set_your_own"
        return CredentialSetup.objects.create(
            request_id=DANGLING - series,
            series=series,
            recipient="applicant@example.test",
            mode=mode,
            state=state,
            set_started_at=started,
            token_sha256=f"{series:064x}" if own else "",
            expires_at="2999-01-01T00:00:00Z" if own else None,
        )

    now = timezone.now()
    before = now - timedelta(days=1)
    older(
        1, "one_time_password", "set_pending", before
    )  # a round from before the fence
    older(2, "one_time_password", "invitation_pending", None)  # never started
    base = fenced()
    older(3, "one_time_password", "set_pending", now)  # a welcome round, in progress
    older(4, "one_time_link", "set_pending", now)
    older(5, "one_time_password", "completed", now)  # the round finished since
    older(6, "set_your_own", "set_pending", now)  # the applicant's own set
    older(7, "set_your_own", "completed", now)
    # Created after the fenced ids, each of these is evidence by id (a series that already holds a set is past opened).
    by_id, _ = evidence_since(base)
    assert by_id["credential_setup"]["guarded"] == {"advanced": 5}
    # Fenced after all of them, they are older series: only the time the worker's round started can show it, and the
    # applicant's own set (mode set_your_own) is not seen.
    after = fenced()
    fenced_at = (
        (now - timedelta(hours=1)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    )
    still, _ = evidence_since(after, fenced_at=fenced_at)
    assert still["credential_setup"] == {
        "guarded": {"advanced": 3},
        "exempt": {},
        "allowed": {},
    }
    # A fence made after the rounds started sees none of them.
    none, _ = evidence_since(after)  # fenced in the future
    assert none["credential_setup"] == {"guarded": {}, "exempt": {}, "allowed": {}}


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7163_a_guarded_ledger_row_left_running_or_retried_is_evidence_and_a_live_lease_is_only_reported():
    from datetime import timedelta

    from django.utils import timezone

    now = timezone.now()
    already = row("send_receipt", "queued", attempts=1)  # retried before the fence
    base = fenced()
    expired = {
        "lease_token": uuid.uuid4(),
        "lease_expires_at": now - timedelta(hours=1),
    }
    live = {"lease_token": uuid.uuid4(), "lease_expires_at": now + timedelta(hours=1)}
    row("send_verification", "running", **expired)
    row("send_message", "running", **live)  # the guard's own first pass can be this
    row("collect", "running", **expired)  # a kind the guard does not hold
    row("provision_withdraw_send", "running", **expired)
    row("send_receipt", "queued", attempts=2)  # not the fenced row: a new retry
    row("create_agreement", "queued", attempts=1)
    row("file_copy", "queued", attempts=1)
    row(
        "send_staff_message", "queued", attempts=0
    )  # a guard that waits refunds its attempt
    found, _ = evidence_since(base)
    assert found["ledger_in_flight"] == {
        "guarded": {"create_agreement": 1, "send_receipt": 1, "send_verification": 1},
        "exempt": {"provision_withdraw_send": 1},
        "allowed": {},
    }
    assert found["ledger_running_live"] == {
        "guarded": {"send_message": 1},
        "exempt": {},
        "allowed": {},
    }
    # The row retried before the fence is the fenced one, unchanged: not new. When its attempt count moved, it is.
    PendingAction.objects.filter(pk=already.pk).update(attempts=2)
    moved, _ = evidence_since(base)
    assert moved["ledger_in_flight"]["guarded"]["send_receipt"] == 2


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7163_the_journal_names_a_guarded_send_or_a_grant_and_allows_what_restricts(
    effect_journal,
):
    """A send begun for anything but an address-change confirmation is guarded (so is a key that names no message), a
    community grant is guarded, and a revocation, an erasure and a closure are allowed."""
    from workflow import journal

    journal.ensure_genesis()
    identity, challenge, question = (
        synthetic_message(),
        synthetic_message(),
        synthetic_message(),
    )
    address_change(identity, challenge)
    seq, digest, ident = journal.head()
    anchor = {"identity": ident, "seq": seq, "hash": digest}
    send = {"kind": "question", "series": 1, "attempt": 1}
    assert journal.append("send_begun", f"send:{identity.send_ref}", send)
    assert journal.append(
        "send_begun", f"send:{identity.send_ref}", {**send, "attempt": 2}
    )
    assert journal.append("send_begun", f"send:{question.send_ref}", send)
    assert journal.append("send_begun", f"send:{uuid.uuid4()}", send)  # no such message
    assert journal.append(
        "community_effect",
        "community:one",
        {"revision": 1, "operation": "revoke", "role": "member"},
    )
    assert journal.append("mail_erasure_effect", "erasure:one", {"phase": "done"})
    assert journal.append(
        "access_revocation", "access:one", {"state": "verified", "phase": "done"}
    )
    assert journal.append(
        "application_closed", "closed:one", {"outcome": "declined", "phase": "done"}
    )
    base = baseline_for(journal=anchor, ledger={"fenced_at": FAR_FUTURE})
    data, text = facts("effects", base)
    assert data["since"]["evidence"]["journal"] == {
        "sends": {"exempt": 2, "guarded": 2},
        "community_grants": 0,
    }
    # The restrictive kinds are expected in the window (the existing journal check allows them); a countersignature
    # is not (it is refused as before).
    assert set(data["since"]["journal"]["new_kinds"]) <= readback.EXPECTED_JOURNAL_KINDS
    assert "agreement_countersign" not in readback.EXPECTED_JOURNAL_KINDS
    assert str(identity.send_ref) not in text and str(question.send_ref) not in text
    assert journal.append(
        "community_effect",
        "community:two",
        {"revision": 2, "operation": "grant", "role": "member"},
    )
    granted, _ = facts("effects", base)
    assert granted["since"]["evidence"]["journal"]["community_grants"] == 1
    # A journal that does not descend from the fenced head has no entries to classify.
    broken, _ = facts("effects", baseline_for(journal={**anchor, "hash": "1" * 64}))
    assert broken["since"]["evidence"]["journal"] == {
        "sends": {"exempt": 0, "guarded": 0},
        "community_grants": 0,
    }


@pytest.mark.django_db
@pytest.mark.usefixtures("uncommitted")
def test_dy7163_the_evidence_readback_writes_nothing_and_prints_no_identifier():
    from agreements.models import EnvelopeAttempt
    from provisioning.models import CredentialSetup, ProvisioningAttempt

    base = fenced()
    action = row("send_message", "queued")
    outbound(action)
    EnvelopeAttempt.objects.create(
        instance_id=DANGLING, step="create", external_key="k-secret-1"
    )
    ProvisioningAttempt.objects.create(request_id=DANGLING, step="create")
    CredentialSetup.objects.create(
        request_id=DANGLING,
        series=1,
        recipient="applicant@example.test",
        state="invited",
        token_sha256="f" * 64,
        expires_at="2999-01-01T00:00:00Z",
    )
    tables = (
        "workflow_pendingaction",
        "correspondence_outboundmessage",
        "agreements_envelopeattempt",
        "provisioning_provisioningattempt",
        "provisioning_credentialsetup",
        "agreements_countersignclaim",
    )

    def counts():
        with connection.cursor() as cursor:
            out = []
            for table in tables:
                cursor.execute(f"SELECT count(*) FROM {table}")  # noqa: S608 (fixed names)
                out.append(cursor.fetchone()[0])
            return out

    before = counts()
    found, text = evidence_since(base)
    assert counts() == before
    assert found["outbound_message"]["guarded"] == {"send_message": 1}
    assert "example.test" not in text and "k-secret-1" not in text
    assert "@" not in text and "/" not in text and action.input_ref not in text


@pytest.mark.django_db
def test_dy7163_a_table_this_release_does_not_have_holds_no_evidence(monkeypatch):
    real = readback._exists
    missing = {table for _, table in readback.EVIDENCE_TABLES}
    monkeypatch.setattr(
        readback,
        "_exists",
        lambda cursor, table: table not in missing and real(cursor, table),
    )
    base = fenced()
    assert base["max_ids"] == {name: 0 for name in readback.EVIDENCE_NAMES}
    found, _ = evidence_since(base)
    for source in readback.EVIDENCE_SOURCES:
        assert found[source] == {"guarded": {}, "exempt": {}, "allowed": {}}
