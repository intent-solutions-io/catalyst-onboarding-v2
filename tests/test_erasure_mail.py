"""A11 subject-bound mailbox inventory and exact reviewed effects, against isolated PostgreSQL and IMAP."""

import json
from io import StringIO

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from config import guards, runtime
from correspondence import erasure_mail, processing, staff_actions
from correspondence.models import InboundMessage, MailErasureScope
from applications.models import ApplicationEvent
from provisioning import closure
from tests.support import manage_as_owner
from tests.test_agreements import grant
from tests.test_closure import WITHDRAW_LINK
from tests.test_erasure import decided, erase  # noqa: F401
from tests.test_inbound import mailbox, tls, reply, collect  # noqa: F401
from tests.test_outbound import p2, ready, run_worker, ask, staff  # noqa: F401
from workflow import journal
from workflow.models import PendingAction


@pytest.fixture
def erased(mailbox, decided):
    """Exercise native intake/verification, synthetic mail, applicant withdrawal and the retention transaction."""
    env = mailbox
    env.settings.CATALYST_MAIL_SENT_FOLDER = "Sent"
    env.target = env.app.email_key
    question, msg = ask(env)
    run_worker()
    env.uid = env.imap.deliver(
        reply(
            msg,
            body="Thanks for the update.",
            message_id="only-target",
        )
    )
    collect()
    received = InboundMessage.objects.get(application=env.app, classification="human")
    staff_actions.withdraw_question(question.pk, env.operator, "no_longer_needed")
    processing.close_reply_without_outcome(
        received.pk, env.operator, reason="questions_withdrawn"
    )
    closer = grant(env, staff(env, "scope-closer"), "close_application")
    closure.request_withdrawal_link(
        env.app.pk, closer, "Synthetic applicant requested withdrawal."
    )
    run_worker()
    path = WITHDRAW_LINK.search(mail.outbox[-1].body).group(1)
    assert Client().post(path).status_code == 200
    run_worker()
    # Protective items, if any, remain material. The synthetic case includes ordinary
    # question correspondence only; do not manufacture clearance for a legal or identity issue.
    env.app.refresh_from_db()
    assert env.app.stage == "withdrawn"
    assert not list(
        PendingAction.objects.filter(
            subject_id=env.app.public_ref,
            status__in=("held", "queued", "running", "uncertain"),
        ).values_list("kind", "status")
    )
    erase(env.committed, env.app.public_ref)
    env.scope = MailErasureScope.objects.get(subject_ref=env.app.public_ref)
    assert env.scope.address_tag == erasure_mail.address_tag(
        env.app.public_ref, env.scope.request_ref, env.target
    )
    env.shared = env.imap.deliver(
        reply(msg, headers=("Cc: shared@example.test",), message_id="shared")
    )
    env.other = env.imap.deliver(
        reply(msg, sender="other@example.test", in_reply_to=False, message_id="other")
    )
    return env


def page(env, folder="inbox"):
    job = erasure_mail.inventory(env.scope, folder)
    run_worker()
    job.refresh_from_db()
    assert (job.status, job.last_error) == ("done", "inventory_recorded")
    return ApplicationEvent.objects.get(
        application=env.app, kind=erasure_mail.INVENTORY, data__action=job.id
    )


def owner_approve(env, event, uid, tmp_path):
    item = next(i for i in event.data["items"] if i["uid"] == uid)
    assert item["state"] == "eligible", event.data
    review = {
        "subject": str(env.app.public_ref),
        "request": env.scope.request_ref,
        "inventory": event.pk,
        "uid": uid,
        "binding": item["binding"],
        "authority_ref": "synthetic-review",
        "whole_message_reviewed": True,
        "single_subject_confirmed": True,
        "third_party_or_shared_interests": "none",
        "agreement_security_and_privacy_evidence": "cleared",
        "retention_and_legal_holds": "cleared",
    }
    private_address = tmp_path / "reviewed-identity"
    private_address.write_text(env.target)
    evidence = tmp_path / "decision.json"
    evidence.write_text(json.dumps(review))
    result = manage_as_owner(
        "catalyst_erase_mail_copies",
        "--subject",
        str(env.app.public_ref),
        "--request",
        env.scope.request_ref,
        "--address-file",
        str(private_address),
        "--inventory-id",
        str(event.pk),
        "--uid",
        str(uid),
        "--approve",
        item["binding"],
        "--approval-ref",
        "synthetic-review",
        "--review",
        str(evidence),
    )
    return PendingAction.objects.get(pk=json.loads(result.stdout)["id"])


def uids(env, folder="INBOX"):
    return [u for u, _, _ in env.imap.folders[folder].messages]


def test_asa_the_worker_deletes_only_the_persons_copies_in_both_folders(
    erased, tmp_path
):
    env = erased
    before = uids(env)
    inbox = page(env)
    assert before == uids(env)
    assert (
        next(i["state"] for i in inbox.data["items"] if i["uid"] == env.shared)
        == "shared"
    )
    env.imap.folders["INBOX"].deleted.add(env.other)
    action = owner_approve(env, inbox, env.uid, tmp_path)
    run_worker()
    action.refresh_from_db()
    assert (action.status, action.last_error) == ("done", "verified_uid_absent")
    assert (
        env.shared in uids(env) and env.other in uids(env) and env.uid not in uids(env)
    )
    sent = page(env, "sent")
    eligible = [i for i in sent.data["items"] if i["state"] == "eligible"]
    assert eligible, sent.data
    uid = eligible[0]["uid"]
    sent_before = uids(env, "Sent")
    approved = owner_approve(env, sent, uid, tmp_path)
    run_worker()
    approved.refresh_from_db()
    assert approved.last_error == "verified_uid_absent"
    assert uids(env, "Sent") == [u for u in sent_before if u != uid]


def test_asa_a_rerun_is_idempotent_and_queueing_twice_makes_one_action(
    erased, tmp_path
):
    env = erased
    event = page(env)
    action = owner_approve(env, event, env.uid, tmp_path)
    assert owner_approve(env, event, env.uid, tmp_path).pk == action.pk
    run_worker()
    key = f"mail_erasure:{event.data['items'][0]['binding']}"
    assert [e.data["phase"] for e in journal.read() if e.key == key] == [
        "begun",
        "completed",
    ]
    forged = PendingAction.objects.create(
        kind=erasure_mail.KIND,
        subject_type="erasure",
        subject_id=env.app.public_ref,
        input_ref=action.input_ref,
        idempotency_key="unreviewed-duplicate",
    )
    run_worker()
    forged.refresh_from_db()
    assert (forged.status, forged.last_error) == ("held", "action_scope_mismatch")
    # Synthetic stale queued copy models a restored ledger row. Its journal and original attempts survive.
    env.committed.connect("owner", autocommit=True).execute(
        "UPDATE workflow_pendingaction SET status='queued' WHERE id=%s", [action.pk]
    )
    run_worker()
    action.refresh_from_db()
    assert action.last_error == "verified_uid_absent" and action.attempts == 2
    assert [e.data["phase"] for e in journal.read() if e.key == key] == [
        "begun",
        "completed",
    ]


def test_asa_only_web_and_worker_may_open_the_mailbox_in_a_live_environment():
    hosts = ["mail.example.test"]
    assert guards.mail_host_allowed(
        "production", hosts[0], "", hosts, "worker", purpose="imap"
    )
    assert not guards.mail_host_allowed(
        "production", hosts[0], "", hosts, "management", purpose="imap"
    )


def test_asa_the_command_queues_only_for_an_erased_person_and_never_prints_the_address(
    erased, monkeypatch
):
    env = erased
    monkeypatch.setitem(runtime._declared, "kind", "management")
    with pytest.raises(CommandError, match="address_outside_subject_scope"):
        call_command(
            "catalyst_erase_mail_copies",
            "--subject",
            str(env.app.public_ref),
            "--request",
            env.scope.request_ref,
            "--folder",
            "inbox",
            "--address",
            "unrelated@example.test",
        )
    out = StringIO()
    call_command(
        "catalyst_erase_mail_copies",
        "--subject",
        str(env.app.public_ref),
        "--request",
        env.scope.request_ref,
        "--address",
        env.target,
        "--folder",
        "inbox",
        stdout=out,
    )
    assert (
        env.target not in out.getvalue()
        and json.loads(out.getvalue())["status"] == "queued"
    )
    with pytest.raises(erasure_mail.Refused, match="owner_login_required"):
        erasure_mail.decide(env.scope, "approve", "synthetic-review")
    legacy = PendingAction.objects.create(
        kind=erasure_mail.KIND,
        subject_type="erasure",
        subject_id=env.app.public_ref,
        input_ref="hmac-sha256:" + "0" * 64,
        idempotency_key="synthetic-old-erase",
    )
    monkeypatch.setitem(runtime._declared, "kind", "worker")
    run_worker()
    legacy.refresh_from_db()
    assert (
        legacy.status == "held"
        and legacy.last_error == "historical_scope_requires_review"
        and env.uid in uids(env)
    )


@pytest.mark.parametrize(
    "condition", ["hold", "retire", "generation", "uncertain", "restored"]
)
def test_scoped_erasure_rechecks_protection_before_an_exact_uid_effect(
    erased, tmp_path, condition
):
    env = erased
    event = page(env)
    action = owner_approve(env, event, env.uid, tmp_path)
    before = uids(env)
    if condition == "generation":
        env.imap.renumber()
        before = uids(env)
    elif condition in ("hold", "retire"):
        manage_as_owner(
            "catalyst_erase_mail_copies",
            "--subject",
            str(env.app.public_ref),
            "--request",
            env.scope.request_ref,
            "--address",
            env.target,
            "--" + condition,
            "--approval-ref",
            "synthetic-legal-hold",
        )
    elif condition == "uncertain":
        binding = next(i["binding"] for i in event.data["items"] if i["uid"] == env.uid)
        assert journal.append(
            "mail_erasure_effect", f"mail_erasure:{binding}", {"phase": "begun"}
        )
    else:
        stale_scan = erasure_mail.inventory(
            env.scope, "inbox", scan_ref="before-restore"
        )
        assert journal.append("restore", "restore:synthetic", {})
        with pytest.raises(
            erasure_mail.Refused, match="restored_authority_needs_reconciliation"
        ):
            erasure_mail.scope_for(
                str(env.app.public_ref), env.scope.request_ref, env.target
            )
        run_worker()
        stale_scan.refresh_from_db()
        assert (stale_scan.status, stale_scan.last_error) == (
            "held",
            "restored_authority_needs_reconciliation",
        )
    run_worker()
    action.refresh_from_db()
    assert action.status in ("held", "uncertain") and before == uids(env)


def test_scoped_inventory_is_bounded_and_requires_complete_matching_page_provenance(
    erased, monkeypatch
):
    env = erased
    monkeypatch.setattr(erasure_mail, "UID_WINDOW", 2)
    before = uids(env)
    first = page(env)
    assert first.data["next_after"] == 2
    job = erasure_mail.inventory(env.scope, "inbox", after=2, previous=first.pk)
    run_worker()
    job.refresh_from_db()
    assert job.status == "done"
    second = ApplicationEvent.objects.get(
        application=env.app, kind=erasure_mail.INVENTORY, data__action=job.pk
    )
    assert second.data["next_after"] is None
    assert before == uids(env)
    # Failure while inventorying never records a partial page as complete.
    from correspondence.imap import MailboxClient, MailboxError

    with monkeypatch.context() as m:

        def unavailable(*_):
            raise MailboxError("unreachable")

        m.setattr(MailboxClient, "fetch_headers", unavailable)
        blocked = erasure_mail.inventory(env.scope, "inbox", scan_ref="interruption")
        run_worker()
        assert not ApplicationEvent.objects.filter(
            kind=erasure_mail.INVENTORY, data__action=blocked.pk
        ).exists()
    later = erasure_mail.inventory(env.scope, "inbox", scan_ref="generation")
    run_worker()
    start = ApplicationEvent.objects.get(
        kind=erasure_mail.INVENTORY, data__action=later.pk
    )
    env.imap.renumber()
    invalid = erasure_mail.inventory(
        env.scope, "inbox", after=2, previous=start.pk, scan_ref="generation"
    )
    run_worker()
    invalid.refresh_from_db()
    assert (invalid.status, invalid.last_error) == (
        "held",
        "inventory_continuation_invalid",
    )
    with monkeypatch.context() as m:
        read_headers = MailboxClient.fetch_headers
        retired = False

        def retire_during_fetch(client, uid):
            nonlocal retired
            if not retired:
                manage_as_owner(
                    "catalyst_erase_mail_copies",
                    "--subject",
                    str(env.app.public_ref),
                    "--request",
                    env.scope.request_ref,
                    "--scope-id",
                    str(env.scope.pk),
                    "--retire",
                    "--approval-ref",
                    "scope-purpose-ended",
                )
                retired = True
            return read_headers(client, uid)

        m.setattr(MailboxClient, "fetch_headers", retire_during_fetch)
        interrupted = erasure_mail.inventory(env.scope, "inbox", scan_ref="retirement")
        run_worker()
        interrupted.refresh_from_db()
        assert (interrupted.status, interrupted.last_error) == ("held", "scope_retired")
        assert not ApplicationEvent.objects.filter(
            kind=erasure_mail.INVENTORY, data__action=interrupted.pk
        ).exists()


def test_loss_of_acknowledgment_requires_read_only_reconciliation(
    erased, tmp_path, monkeypatch
):
    from correspondence.imap import MailboxClient, MailboxError
    from correspondence.models import MailErasureDecision

    env = erased
    event = page(env)
    approved = owner_approve(env, event, env.uid, tmp_path)
    observed = []
    actual = MailboxClient.delete_uids

    def lost(client, targets):
        observed.append(targets)
        actual(client, targets)
        raise MailboxError("unreachable")

    monkeypatch.setattr(MailboxClient, "delete_uids", lost)
    run_worker()
    approved.refresh_from_db()
    assert approved.status == "uncertain"
    decision = MailErasureDecision.objects.get(scope=env.scope, decision="approve")
    # Retirement and a subsequent database restore forbid fresh use of the address tag.
    # The immutable decision and an earlier dispatch still support this UID-only presence check.
    assert journal.append("restore", "restore:before-retirement", {})
    manage_as_owner(
        "catalyst_erase_mail_copies",
        "--subject",
        str(env.app.public_ref),
        "--request",
        env.scope.request_ref,
        "--scope-id",
        str(env.scope.pk),
        "--retire",
        "--approval-ref",
        "scope-purpose-ended",
    )
    out = manage_as_owner(
        "catalyst_erase_mail_copies",
        "--subject",
        str(env.app.public_ref),
        "--request",
        env.scope.request_ref,
        "--reconcile",
        str(decision.pk),
        "--scan-ref",
        "post-dispatch",
    )
    check = PendingAction.objects.get(pk=json.loads(out.stdout)["id"])
    run_worker()
    check.refresh_from_db()
    assert (
        check.status == "done"
        and check.last_error == "uid_absent_after_uncertain_dispatch"
    )
    assert observed == [[env.uid]]
