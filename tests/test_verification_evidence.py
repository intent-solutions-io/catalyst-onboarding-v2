"""First contact must still be owed when the queued challenge reaches a worker."""

import json
import time
from io import StringIO

import pytest
from django.core import mail
from django.core.management import call_command
from django.db import connection
from django.db.models.functions import Now

from applications.models import Application
from correspondence.models import InboundMessage, Question, StaffItem
from correspondence.staff_items import open_item
from provisioning.models import WithdrawalConfirmation
from tests.test_onboarding_sources import publisher_estate  # noqa: F401
from tests.test_source_cycle import estate  # noqa: F401
from tests.test_source_cycle import (
    current,
    discover,
    batch_requests,
    due_in,
    receipt_path,
    publish,
    scope_of,
)
from tests.test_source_role import observe_as_source
from tests.test_v2_records_mode import clock, mode  # noqa: F401
from tests.test_v2_records_mode import seven_sources
from workflow import ledger, release_held
from workflow import onboarding_guard as guard
from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources
from workflow.management.commands import catalyst_onboarding_cycle as cycle
from workflow.models import PendingAction


def _hold(app, reason):
    if reason == "withdrawal":
        row = WithdrawalConfirmation.objects.create(
            application=app, recipient=app.email, requested_by="synthetic"
        )
        return lambda: WithdrawalConfirmation.objects.filter(pk=row.pk).update(
            state="superseded"
        )
    if reason == "question":
        row = Question.objects.create(
            application=app, text="Example?", status="reply_pending"
        )
        return lambda: Question.objects.filter(pk=row.pk).update(
            status=Question.Status.SATISFIED
        )
    if reason in ("unmatched", "exception", "human"):
        row = InboundMessage.objects.create(
            application=None if reason == "unmatched" else app,
            mailbox_ref="synthetic",
            from_normalized=app.email_key,
            classification="human",
            status="exception" if reason == "exception" else "received",
            trust_decision="trusted" if reason == "human" else "",
        )
        return lambda: InboundMessage.objects.filter(pk=row.pk).update(
            status="processed"
        )
    row = open_item(reason, f"review:{reason}", application=app)
    return lambda: StaffItem.objects.filter(pk=row.pk).update(status="resolved")


@pytest.mark.parametrize("authority", ["seven", "records"])
@pytest.mark.parametrize(
    "reason",
    [
        "identity_conflict",
        "sanctions_concern",
        "agent_fraud_or_security",
        "reply_needs_review",
        "withdrawal",
        "human",
        "unmatched",
        "exception",
        "question",
    ],
)
def test_verification_rechecks_new_protections_and_resumes_once(
    estate, mode, monkeypatch, authority, reason
):  # noqa: F811
    action = estate.action
    app = Application.objects.get(public_ref=action.subject_id)
    request = cycle._request(action)
    if authority == "seven":
        from django.utils import timezone

        seven_sources(mode)
        guard.timezone.at = timezone.now()
        monkeypatch.setattr(guard, "DIRECTORY", estate.ready)
        assert discover(estate)["requested"] == 1
        assert publish(estate, request)["held"] == 0
        guard.timezone.at = timezone.now()
        assert guard.receipt_disposition(request["scope"], sources.VERIFY) == ""
    assert guard.v2_records_in_force() == (authority == "records")
    clear = _hold(app, reason)
    with pytest.raises(sources.Held, match="^held_by_case$"):
        observe_as_source(mode, request)
    assert ledger.run_one(estate.worker)
    waiting = current(estate, action)
    assert (waiting.status, waiting.last_error, waiting.attempts) == (
        "queued",
        guard.HISTORY,
        0,
    )
    assert not app.outbound_messages.exists() and not mail.outbox
    # Bob must not free an older held copy on the positive from before the hold.
    PendingAction.objects.filter(pk=action.pk).update(
        status="held",
        last_error=ledger.SOURCE_WAIT_EXCEEDED,
        source_waits=5,
        source_wait_since=Now(),
    )

    def release():
        return release_held.release(
            action.pk,
            hold=release_held.WAIT_EXCEEDED,
            by=release_held.OWNER,
            apply=True,
            approval_ref="synthetic",
        )

    assert release().code in ("identity_held", "receipt_still_absent")
    assert current(estate, action).status == "held"
    assert clear() == 1
    assert observe_as_source(mode, request)["scope"] == request["scope"]
    assert release().released
    assert ledger.run_one(estate.worker)
    assert current(estate, action).status == "done"
    assert not ledger.run_one(estate.worker) and len(mail.outbox) == 1


def test_verification_wait_escalation_and_obsolete_challenge_items_do_not_block_recovery(
    estate,
):  # noqa: F811
    action = estate.action
    app = Application.objects.get(public_ref=action.subject_id)
    for prefix in ("held_wait:", "held_wait_escalated:"):
        open_item("agent_wait_exceeded", prefix + str(app.public_ref), application=app)
    open_item("verification_expired", "earlier", application=app)
    for kind in ("automatic", "own_copy"):
        InboundMessage.objects.create(
            application=app, mailbox_ref=kind, status="received", classification=kind
        )
    request = cycle._request(action)
    assert observe_as_source(estate.settings, request)["scope"] == request["scope"]
    assert discover(estate)["requested"] == 1
    assert publish(estate, request)["held"] == 0
    assert ledger.run_one(estate.worker)
    assert current(estate, action).status == "done" and len(mail.outbox) == 1


@pytest.mark.parametrize(
    "fault", ["multiple_links", "repeated_source", "repeated_field", "not_an_object"]
)
def test_verification_final_reader_refuses_ambiguous_positive_evidence(estate, fault):  # noqa: F811
    action = estate.action
    scope = scope_of(action)
    assert discover(estate)["requested"] == 1
    assert publish(estate, cycle._request(action))["held"] == 0
    assert guard.receipt_disposition(scope, sources.VERIFY) == ""
    path = receipt_path(estate, scope)
    data = path.read_bytes()
    if fault == "multiple_links":
        (estate.ready / "second").hardlink_to(path)
    elif fault == "repeated_source":
        path.write_bytes(b'{"identity":null,' + data[1:])
    elif fault == "repeated_field":
        path.write_bytes(data.replace(b'"finding":', b'"finding":null,"finding":', 1))
    else:
        path.write_text(json.dumps(guard.UNREADABLE))
    if fault == "repeated_field":
        _hold(Application.objects.get(public_ref=action.subject_id), "unmatched")
    assert ledger.run_one(estate.worker)
    row = current(estate, action)
    assert (row.status, row.last_error, row.source_waits) == ("held", guard.INVALID, 0)
    assert not mail.outbox


def test_unanswered_mail_beside_an_owned_hold_still_has_a_bounded_wait(estate, mode):  # noqa: F811
    app = Application.objects.get(public_ref=estate.action.subject_id)
    _hold(app, "identity_conflict")
    assert guard.wait_cause(app, sources.VERIFY) == ledger.CONDITION
    clear = _hold(app, "unmatched")
    assert guard.wait_cause(app, sources.VERIFY) == ledger.TRANSIENT
    assert clear() == 1
    assert guard.wait_cause(app, sources.VERIFY) == ledger.CONDITION


def _supply(estate, tmp_path, inventory, now):
    """Build the four synthetic supplier inventories. Each has an owner separate from its consumers."""
    from tests import test_agreements_capture as documents
    from workflow import onboarding_agreements_supplier as envelopes
    from workflow import onboarding_custody_supplier as custody
    from workflow import onboarding_mailhost_supplier as host
    from workflow import onboarding_sent_supplier as sent

    p = estate.publisher

    def supply(name, uid, files):
        folder = p.private(tmp_path / name, uid)
        for filename, data in files.items():
            p.put(folder, filename, p.encode(data), uid)
        return folder

    mail_uid, envelope_uid, custody_uid, sent_uid = range(p.owner + 501, p.owner + 505)
    proof = host.build_document([], [], now)
    mailboxes = supply(
        "provider",
        mail_uid,
        {
            host.PROOF_FILE: proof,
            host.MAILBOX_FILE: host.mailbox_document("company.test", [], [], proof),
        },
    )
    other = documents.other_entry("unrelated@example.test", now)
    listing = supply(
        "envelopes",
        envelope_uid,
        {
            envelopes.LISTING_FILE: envelopes.build_document(
                [other], now, documents.TENANT
            ),
        },
    )
    vault = supply(
        "vault", custody_uid, {custody.LISTING_FILE: custody.build_document([], now)}
    )
    sent_listing = sent.build_document({}, 3, now)[0]
    sent_mail = supply("sent", sent_uid, {sent.SENT_FILE: sent_listing})
    p.configs["flask_history"].update(reviewed_at=now, inventory_sha256=inventory)
    for role in ("identity", "mailbox"):
        p.configs[role].update(inputs=mailboxes, inputs_uid=mail_uid)
    p.configs["mailbox"].update(domain_sha256=receipts.digest("company.test"))
    for role in ("membership", "agreements"):
        p.configs[role].update(
            inputs=listing,
            inputs_uid=envelope_uid,
            provider_tenant_sha256=documents.TENANT,
        )
    p.configs["membership"].update(mailhost_inputs=mailboxes, mailhost_uid=mail_uid)
    p.configs["agreements"].update(
        required_versions={
            key: documents.template_digest(documents.approved_version(key, n))
            for n, key in enumerate(("nda", "user_agreement"), 101)
        },
        writer_fence_sha256=documents.FENCE,
        single_writer_until=now + 3600,
        custody_inputs=vault,
        custody_inputs_uid=custody_uid,
    )
    p.configs["correspondence"].update(inputs=sent_mail, inputs_uid=sent_uid)
    return sent_listing


def test_verification_seven_producers_withdraw_and_restore_the_same_obligation(
    estate, privileged_reset, settings, tmp_path
):  # noqa: F811
    """Use the six capture commands and the native command, without planting a pin, observation or receipt."""
    from django.core.management.base import CommandError

    from tests.test_onboarding_sources import imported_register
    from tests.test_source_role import ROLES, as_source
    from workflow import onboarding_history_capture as history
    from workflow import onboarding_sent_supplier as sent
    from workflow.management.commands.catalyst_onboarding_capture import DERIVERS

    with imported_register(
        privileged_reset, settings, mailbox_history={"accounts": []}
    ):
        inventory = history.inventory()[0]
    assert discover(estate)["requested"] == 1
    (request,) = batch_requests(estate)
    scope = request["scope"]
    path = receipt_path(estate, scope)
    p = estate.publisher
    listing = _supply(estate, tmp_path, inventory, int(time.time()))
    configs = p.private(tmp_path / "role-config", p.owner)

    def run_command(name, role, login):
        config = p.configs[role]
        p.put(
            configs,
            role + ".json",
            p.encode(
                {k: str(v) if hasattr(v, "is_dir") else v for k, v in config.items()}
            ),
            p.owner,
        )
        out = StringIO()
        with as_source(settings, role_key=login, process_role=login):
            call_command(
                name, role, "--config", str(configs / (role + ".json")), stdout=out
            )
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_user")
                assert cursor.fetchone()[0] == ROLES[login]
        return json.loads(out.getvalue())

    def capture(role):
        p.reader[0] = p.configs[role]["capture_uid"]
        result = run_command("catalyst_onboarding_capture", role, "capture_" + role)
        assert result["captured"] == 1 and result["refused"] == 0

    def observe(role, **override):
        p.reader[0] = p.uids[role]
        if role == "django_history":
            return run_command("catalyst_onboarding_cycle", role, "source")
        return sources.run_role(role, p.configs[role] | override, cycle.native)

    def assemble():
        p.reader[0] = p.owner
        return sources.run_role("assemble", p.assembler)

    assert set(DERIVERS) == receipts.SOURCES - {"django_history"}
    for role, producer in DERIVERS.items():
        p.configs[role].update(
            dataset=producer.dataset,
            query_sha256=producer.query_sha256,
            publisher_uid=p.uids[role],
        )
        capture(role)
    for role in sorted(receipts.SOURCES):
        assert observe(role)["held"] == 0
    assert assemble()["held"] == 0
    assert receipts.verified(
        guard.read_receipt(scope), scope, sources.VERIFY, time.time()
    )

    # A partial change of query identities must withdraw the positive even while the input is fresh.
    for role in ("identity", "agreements", "membership", "mailbox"):
        assert observe(role, query_sha256=receipts.digest("obsolete"))["reasons"] == {
            "held_pin_invalid": 1
        }
        assert assemble()["held"] == 1 and not path.exists()
        assert observe(role)["held"] == 0
        assert assemble()["held"] == 0 and path.exists()

    def replace_sent(data):
        config = p.configs["correspondence"]
        p.put(config["inputs"], sent.SENT_FILE, p.encode(data), config["inputs_uid"])

    replace_sent({**listing, "version": 1})
    with pytest.raises(CommandError, match="one or more scopes were refused"):
        capture("correspondence")
    assert observe("correspondence")["reasons"] == {"held_no_pin": 1}
    assert assemble()["reasons"] == {"held_by_source": 1} and not path.exists()
    assert ledger.run_one(estate.worker)
    row = current(estate, estate.action)
    assert (row.status, row.last_error, row.source_waits, row.attempts) == (
        "queued",
        guard.HISTORY,
        1,
        0,
    )
    assert not mail.outbox and scope_of(row) == scope

    replace_sent(listing)
    capture("correspondence")
    assert observe("correspondence")["held"] == 0 and assemble()["held"] == 0
    due_in(row, 0)
    assert ledger.run_one(estate.worker)
    row.refresh_from_db()
    assert (row.pk, row.status, row.attempts) == (request["action"], "done", 1)
    assert not ledger.run_one(estate.worker) and len(mail.outbox) == 1
    assert discover(estate)["requested"] == 0
