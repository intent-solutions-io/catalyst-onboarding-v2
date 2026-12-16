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

    # Every ledger kind through which a discovered effect is found is guarded (or is a message, classed by content).
    for kind in set(sources.DISCOVERY_KIND.values()):
        assert kind in readback.GUARDED_KINDS | readback.MESSAGE_KINDS, kind
    # The held effects that are ledger kinds of their own.
    for effect in (
        "reminder",
        "lapse",
        "remind_signing",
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
        assert kind in readback.GUARDED_KINDS, kind
    # The exempt effects that are ledger kinds: the withdrawal confirmation; an identity confirmation is a message.
    assert "withdrawal_confirmation" in sources.EXEMPT
    assert "provision_withdraw_send" in readback.EXEMPT_KINDS
    # What the guard never holds stays allowed, and the kinds that send, provision or sign never are.
    for kind in ("file_copy", "store_agreement", "cancel_envelope", "cancel_agreement", "provision_revoke",
                 "twenty_project", "twenty_details_fill", "community_reconcile", "community_revoke"):  # fmt: skip
        assert kind in readback.UNGUARDED_EFFECT_KINDS and kind not in sources.EFFECTS
    for kind in ("send_receipt", "send_verification", "issue_nda", "create_agreement", "distribute_agreement",
                 "send_signing_link", "countersign_agreement", "provision_create", "provision_invite",
                 "provision_welcome_password", "provision_activate", "auto_release"):  # fmt: skip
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
    }
    value["ledger"].update(changes.pop("ledger", {}))
    value["journal"].update(changes.pop("journal", {}))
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
            "issue_nda": 1,
            "send_message": 1,
            "send_receipt": 1,
            "send_staff_message": 1,
        },
        "exempt": {
            "provision_withdraw_send": 1,
            "send_message.identity_confirmation": 1,
            "send_staff_message.identity_confirmation": 1,
        },
        "allowed": {"collect": 1, "file_copy": 2, "store_agreement": 1},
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
        {**good, "journal": {**good["journal"], "identity": ""}},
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


def test_dy7161_the_exempt_set_is_four_and_the_programs_and_runbook_name_exactly_those():
    """S1: the fail-closed mode lets the guard's exempt effects through. The set is the registry's, nothing else; the
    readback program and the runbook must say so, with the same four names."""
    from workflow import onboarding_sources as sources

    four = {
        "withdrawal_confirmation",
        "identity_confirmation",
        "provision_checklist_create",
        "provision_reveal_password",
    }
    assert set(sources.EXEMPT) == four
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    header = (
        open(os.path.join(root, "deploy", "production", "check-rollout"))
        .read()
        .split("set -euo")[0]
    )
    runbook = open(
        os.path.join(root, "deploy", "production", "guarded-rollout.md")
    ).read()
    for name in four:
        assert name in header and name in runbook, name
    assert "four exempt" in header and "four exempt" in runbook.lower()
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
        node.targets[0].id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in {"EXPECTED_JOURNAL", "UNCERTAIN_SOURCES", "BUCKETS"}
    }


def test_dy7161_check_rollout_and_the_readback_agree_on_the_lists_they_share():
    literals = check_rollout_literals()
    assert literals["EXPECTED_JOURNAL"] == set(readback.EXPECTED_JOURNAL_KINDS)
    assert literals["UNCERTAIN_SOURCES"] == {
        name for name, _, _ in readback.UNCERTAIN_SOURCES
    } | {"journal"}
    assert set(literals["BUCKETS"]) == {"guarded", "exempt", "allowed"}
    # The journal kinds the window expects are real kinds, and never one the guard or a restore treats as an effect.
    from workflow import journal

    assert readback.EXPECTED_JOURNAL_KINDS <= set(journal.KINDS)
    assert {
        "community_effect",
        "agreement_countersign",
        "erasure_intent",
        "restore",
    }.isdisjoint(readback.EXPECTED_JOURNAL_KINDS)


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
