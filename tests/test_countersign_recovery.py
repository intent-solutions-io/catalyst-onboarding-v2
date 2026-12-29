"""dy7.10.3 and dy7.11.18. Synthetic countersign dispatch, interruption and restored effects."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.utils import timezone

from agreements import countersign, handlers, provider, restore, staff_views
from agreements.models import CountersignClaim
from config import post_restore
from correspondence.models import StaffItem
from correspondence.staff_items import open_item, resolve_item
from tests.test_countersign_release import (  # noqa: F401 (fixture chain)
    a,
    c,
    cs,
    d,
    ev,
    g,
    h,
    k,
    p2,
    pv,
    tls,
    applicant_signs,
    countersign_actions,
    due_now,
    issued,
    journal_entries,
    trpc,
)
from workflow import journal, ledger
from workflow.models import PendingAction

FIELD = "envelope.field.sign"
COMPLETE = "recipient.completeDocumentWithToken"


def start(cs, monkeypatch, attempts=4):
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    with transaction.atomic():
        action = countersign.enqueue(instance)
    countersign_actions().update(max_attempts=attempts)
    return app, instance, action


def step():
    due_now(countersign.COUNTERSIGN)
    assert ledger.run_one({countersign.COUNTERSIGN: countersign.CountersignAgreement()})
    return countersign_actions().get()


def writes(cs):
    return len(trpc(cs, FIELD)), len(trpc(cs, COMPLETE))


@pytest.mark.parametrize(
    "end", ["limit", "window", "signed", "unreadable", "identity", "withdrawn"]
)
def test_lost_history_after_a_field_can_only_reconcile(cs, monkeypatch, end):
    app, instance, _ = start(cs, monkeypatch, attempts=3)
    real = handlers.onboarding_problem

    def lose_evidence(*args, **kwargs):
        if trpc(cs, FIELD):
            assert not kwargs.get("undispatched")
            return "onboarding_history"
        return real(*args, **kwargs)

    monkeypatch.setattr(handlers, "onboarding_problem", lose_evidence)
    action = step()
    assert (action.status, action.last_error, action.attempts, action.source_waits) == (
        "queued",
        "onboarding_history",
        1,
        0,
    )
    assert writes(cs) == (1, 0)
    monkeypatch.setattr(handlers, "onboarding_problem", real)
    env = cs.fake.envelopes[instance.envelope_id]
    for field in env["fields"]:
        field["inserted"] = False  # A delayed view hides even the accepted field.
    if end == "signed":
        cs.fake.sign(instance.envelope_id, 1)
        assert step().status == "done"
        assert CountersignClaim.objects.get().last_code == "observed_signed"
    else:
        if end == "window":
            CountersignClaim.objects.update(
                first_failure_at=timezone.now() - timedelta(minutes=31)
            )
        elif end == "unreadable":

            def fail_read(*_):
                raise provider.ProviderError("timeout", sent=True)

            monkeypatch.setattr(provider, "read", fail_read)
        elif end == "identity":
            open_item("identity_conflict", "test-hold", application=app)
        elif end == "withdrawn":
            type(app).objects.filter(pk=app.pk).update(stage="withdrawn")
        if end != "window":
            again = step()
            assert (again.status, again.attempts) == ("queued", 2)
        final = step()
        assert (final.status, final.attempts, final.source_waits) == (
            "uncertain",
            2 if end == "window" else 3,
            0,
        )
        assert CountersignClaim.objects.get().state == "handed_off"
        item = StaffItem.objects.get(application=app, reason_code=countersign.UNCERTAIN)
        assert item.dedupe_key == countersign._key(instance)
        assert not StaffItem.objects.filter(reason_code=countersign.HANDED_OFF).exists()
        if end == "limit":
            assert "reconcile" in staff_views._next_action(app, [])[0]
        resolve_item(item, code="reviewed", actor_ref="test")
        assert countersign.enqueue(instance) is None
        assert app.events.filter(kind=countersign.UNCERTAIN).count() == 1
    assert writes(cs) == (1, 0)
    assert not app.events.filter(kind="agreement_countersigned").exists()
    assert journal_entries() == [(countersign._key(instance), "begun")]


@pytest.mark.parametrize(
    "fault,expected",
    [
        ("first500", (1, 0)),
        ("dropped", (1, 0)),
        ("second429", (2, 0)),
        ("second500", (2, 0)),
        ("complete429", (1, 1)),
        ("complete500", (1, 1)),
        ("completed", (1, 1)),
    ],
)
def test_unknown_and_later_failures_do_not_permit_another_write(
    cs, monkeypatch, fault, expected
):
    app, instance, _ = start(cs, monkeypatch, attempts=2)
    if fault.startswith("second"):
        cs.fake.add_field(instance.envelope_id, 1)
        exchange = provider.exchange

        def second(method, path, **kwargs):
            if path == provider.SIGN_FIELD and len(trpc(cs, FIELD)) == 1:
                cs.fake.trpc_fault(FIELD, ("status", int(fault[-3:])))
            return exchange(method, path, **kwargs)

        monkeypatch.setattr(provider, "exchange", second)
    else:
        cs.fake.trpc_fault(
            COMPLETE if fault.startswith("complete") else FIELD,
            ("drop_after",)
            if fault in ("completed", "dropped")
            else ("status", int(fault[-3:])),
        )
    assert step().status == "queued"
    for field in cs.fake.envelopes[instance.envelope_id]["fields"]:
        field["inserted"] = False
    assert step().status == ("done" if fault == "completed" else "uncertain")
    assert writes(cs) == expected
    assert not app.events.filter(kind="agreement_countersigned").exists()
    assert len(journal_entries()) == 1


@pytest.mark.parametrize("fault", ["accepted", "denied", "stale-failure", "exhausted"])
def test_replaced_lease_cannot_reauthorize_or_record_a_failed_write(
    cs, monkeypatch, fault
):
    app, instance, action = start(
        cs, monkeypatch, attempts=1 if fault == "exhausted" else 2
    )
    registry = {countersign.COUNTERSIGN: countersign.CountersignAgreement()}
    exchange = provider.exchange
    leases = []

    def reclaim():
        countersign_actions().update(
            lease_expires_at=timezone.now() - timedelta(seconds=2)
        )
        if fault != "exhausted":
            leases.append(ledger.claim_next(registry))

    if fault == "denied":
        cs.fake.trpc_fault(FIELD, ("status", 429))

    def transfer(method, path, **kwargs):
        if path != provider.SIGN_FIELD or leases:
            return exchange(method, path, **kwargs)
        try:
            result = exchange(method, path, **kwargs)
        finally:
            reclaim()
        for field in cs.fake.envelopes[instance.envelope_id]["fields"]:
            field["inserted"] = False
        if fault == "exhausted":
            raise ledger.LeaseLost
        if fault == "stale-failure":
            CountersignClaim.objects.update(last_code="newer_lease")
            raise provider.ProviderError("unavailable", sent=True)
        return result

    monkeypatch.setattr(provider, "exchange", transfer)
    assert ledger.run_one(registry)
    row = CountersignClaim.objects.get()
    assert row.state == "signing" and row.last_code == (
        "newer_lease" if fault == "stale-failure" else ""
    )
    if fault == "exhausted":
        assert ledger.run_one(registry)
    else:
        registry[countersign.COUNTERSIGN].run(leases[0])
    action.refresh_from_db()
    assert action.status == "uncertain"
    assert writes(cs) == (1, 0)
    assert (
        StaffItem.objects.filter(
            application=app, reason_code=countersign.UNCERTAIN
        ).count()
        == 1
    )


@pytest.mark.parametrize("fault", ["journal", "source"])
def test_only_proven_pre_dispatch_failure_can_resume_writes(cs, monkeypatch, fault):
    app, instance, _ = start(cs, monkeypatch)
    with monkeypatch.context() as patch:
        if fault == "journal":
            assert journal.configured()
            actual = journal.append

            def bad(kind, key, data=None):
                return (
                    None
                    if kind == countersign.JOURNAL_KIND
                    else actual(kind, key, data)
                )

            patch.setattr(journal, "append", bad)
        else:
            real = handlers.onboarding_problem

            def missing(*args, **kwargs):
                if journal_entries():
                    assert kwargs["undispatched"]
                    raise ledger.AwaitingSourceEvidence("onboarding_history")
                return real(*args, **kwargs)

            patch.setattr(handlers, "onboarding_problem", missing)
        action = step()
    assert (action.status, action.attempts, action.source_waits) == (
        "queued",
        int(fault == "journal"),
        int(fault == "source"),
    )
    assert CountersignClaim.objects.get().last_code == countersign.NO_WRITE
    assert writes(cs) == (0, 0)
    assert step().status == "done"
    assert writes(cs) == (1, 1)
    assert app.events.filter(kind="agreement_countersigned").count() == 1
    assert cs.fake.envelopes[instance.envelope_id]["status"] == "COMPLETED"


def test_entire_final_view_must_match_before_any_field_is_sent(cs, monkeypatch):
    app, instance, _ = start(cs, monkeypatch)
    original = cs.fake.envelopes[instance.envelope_id]
    expected = provider.envelope(original)
    applicant, staff = original["recipients"]
    field = original["fields"][-1]
    assert field["recipientId"] == staff["id"]
    conflicts = [
        {"id": "other_envelope"},
        {"externalId": "ag_other"},
        {"templateId": 9999},
        {"secondaryId": "document_99999"},
        {"type": "TEMPLATE"},
        {"status": "COMPLETED"},
        {
            "status": "COMPLETED",
            "recipients": [
                dict(applicant, email="other@example.test"),
                dict(staff, signingStatus="SIGNED"),
            ],
        },
        {
            "status": "COMPLETED",
            "secondaryId": "document_99999",
            "recipients": [applicant, dict(staff, signingStatus="SIGNED")],
        },
    ]
    conflicts.extend(
        {"recipients": [dict(applicant, **change), staff]}
        for change in [
            {"role": "APPROVER"},
            {"email": "other@example.test"},
            {"signingOrder": True},
            {"expired": True},
            {"signingStatus": "NOT_SIGNED"},
            {"id": staff["id"]},
            {"id": False},
        ]
    )
    conflicts.extend(
        {"recipients": [applicant, dict(staff, **change)]}
        for change in [
            {"email": "other@example.test"},
            {"signingOrder": 1},
            {"expired": True},
            {"role": "SIGNER"},
            {"id": 555},
            {"token": ""},
            {"token": applicant["token"]},
        ]
    )
    conflicts.extend(
        {"fields": [*original["fields"], dict(field, **change)]}
        for change in [
            {},
            {"id": None},
            {"id": True},
            {"id": 0},
            {"id": 1234, "inserted": 0},
            {"id": 1234, "recipientId": False},
            {"id": 1234, "recipientId": 123},
            {"id": 1234, "envelopeId": "other"},
            {"id": 1234, "type": "TEXT"},
            {"recipientId": applicant["id"]},
        ]
    )
    real = provider.exchange

    def final_read(method, path, **kwargs):
        assert method == "GET"
        return real(method, path, **kwargs)

    monkeypatch.setattr(provider, "exchange", final_read)
    for change in conflicts:
        cs.fake.envelopes[instance.envelope_id] = deepcopy({**original, **change})
        with pytest.raises(provider.CountersignRefused):
            provider.countersign(expected, staff["email"], staff["role"], "Synthetic")
    assert writes(cs) == (0, 0)
    assert not app.events.filter(kind="agreement_countersigned").exists()


@pytest.mark.parametrize("phase", ["first", "read", "completed", "reply"])
def test_already_signed_is_observation_without_system_authorship(
    cs, monkeypatch, phase
):
    app, instance, _ = start(cs, monkeypatch)
    exchange = provider.exchange

    def race(method, path, **kwargs):
        if (
            phase == "completed"
            and method == "GET"
            and journal_entries()
            and cs.fake.envelopes[instance.envelope_id]["status"] == "PENDING"
        ):
            cs.fake.sign(instance.envelope_id, 1)
        if (
            method == "GET"
            and (phase == "first" or (phase == "read" and journal_entries()))
        ) or path == provider.COMPLETE:
            cs.fake.envelopes[instance.envelope_id]["recipients"][1][
                "signingStatus"
            ] = "SIGNED"
        return exchange(method, path, **kwargs)

    monkeypatch.setattr(provider, "exchange", race)
    assert step().status == "done"
    assert writes(cs) == ((1, 1) if phase == "reply" else (0, 0))
    row = CountersignClaim.objects.get()
    assert (row.state, row.last_code) == ("signed", "observed_signed")
    assert not StaffItem.objects.filter(reason_code=countersign.REFUSED).exists()
    assert not app.events.filter(kind="agreement_countersigned").exists()
    assert journal_entries() == (
        [] if phase == "first" else [(countersign._key(instance), "begun")]
    )
    cs.fake.envelopes[instance.envelope_id]["recipients"][1]["signingStatus"] = (
        "NOT_SIGNED"
    )
    assert countersign.enqueue(instance) is None


@pytest.mark.parametrize("status", ["held", "uncertain"])
def test_sweep_never_replaces_a_held_or_uncertain_obligation(cs, monkeypatch, status):
    _, instance, action = start(cs, monkeypatch)
    countersign_actions().update(status=status)
    with transaction.atomic():
        assert countersign.enqueue(instance) == (action if status == "held" else None)
    assert countersign_actions().count() == 1


def test_unreadable_field_reply_stops_before_completion(cs, monkeypatch):
    _, instance, _ = start(cs, monkeypatch, attempts=2)
    exchange = provider.exchange

    def bad_reply(method, path, **kwargs):
        response = exchange(method, path, **kwargs)
        if path == provider.SIGN_FIELD:
            return provider.Response(200, "application/json", b'{"error":{}}')
        return response

    monkeypatch.setattr(provider, "exchange", bad_reply)
    assert step().status == "queued"
    assert step().status == "uncertain"
    assert writes(cs) == (1, 0)
    assert cs.fake.envelopes[instance.envelope_id]["status"] == "PENDING"


def test_completed_alone_never_proves_both_signatures(cs, monkeypatch):
    app, instance, _ = start(cs, monkeypatch, attempts=2)
    read = provider.read

    def changed(envelope_id):
        env = read(envelope_id)
        if not trpc(cs, COMPLETE):
            return env
        applicant, company = env.recipients
        assert countersign.check(instance, env) == "already_signed"
        for recipients in [
            (replace(applicant, email="other@example.test"), company),
            (applicant, replace(company, signing_status="NOT_SIGNED")),
            (replace(applicant, signing_status="NOT_SIGNED"), company),
            (applicant,),
            (company, company),
        ]:
            assert (
                countersign.check(instance, replace(env, recipients=recipients))
                != "already_signed"
            )
        return replace(
            env, recipients=(applicant, replace(company, signing_status="NOT_SIGNED"))
        )

    monkeypatch.setattr(provider, "read", changed)
    assert step().status == "queued"
    assert step().status == "uncertain"
    assert writes(cs) == (1, 1)
    assert not app.events.filter(kind="agreement_countersigned").exists()


@pytest.mark.parametrize("fault", ["begun", "done", "signing", "failed", "old-action"])
def test_restore_anchor_prevents_repeated_countersign_even_after_resolution(
    cs, monkeypatch, fault
):
    app = issued(cs, monkeypatch)
    instance = applicant_signs(cs, app)
    ref = countersign._key(instance)

    def anchor():
        last = journal.read()[-1]
        return SimpleNamespace(
            actor_ref=f"catalyst_restore|{journal.identity()}:{last.seq}:{last.hash}",
            created_at=timezone.now(),
        )

    if fault in ("old-action", "signing", "failed"):
        with transaction.atomic():
            old = countersign.enqueue(instance)
            if fault != "old-action":
                assert countersign.take_claim(instance, old.id) == "taken"
            if fault == "failed":
                CountersignClaim.objects.update(
                    state="failed", last_code="read_http_500"
                )
    base = anchor()
    journal.append(countersign.JOURNAL_KIND, ref, {"phase": "begun"})
    if fault == "done":
        journal.append(
            countersign.JOURNAL_KIND, ref, {"phase": "done", "outcome": "signed"}
        )
    if fault in ("signing", "failed"):
        base = anchor()
    for n in range(3):
        report = {}
        with transaction.atomic():
            _, opener = post_restore.replay_journal(report, base)
            post_restore.uncertain_outward(report, opener)
        assert report["effects"]["journal"] == "ok"
        assert restore.read_envelopes(None, opener)["status"] == "ok"
        item = StaffItem.objects.get(
            application=app, reason_code__startswith="restore_effect_"
        )
        assert (item.reason_code, item.dedupe_key) == (countersign.RESTORED, ref)
        assert item.status == ("resolved" if n == 2 else "open")
        if n == 1:
            resolve_item(item, code="reviewed", actor_ref="test")
        with transaction.atomic():
            assert countersign.enqueue(instance) is None
    assert not countersign_actions().exclude(status="uncertain").exists()
    assert writes(cs) == (0, 0)


def sibling(app, instance):
    return PendingAction.objects.create(
        kind=countersign.COUNTERSIGN,
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(instance.public_id),
        idempotency_key="synthetic-sibling",
    )


def test_sibling_observation_prevents_retry_after_a_definite_denial(cs, monkeypatch):
    app, instance, original = start(cs, monkeypatch)
    cs.fake.trpc_fault(FIELD, ("status", 429))
    assert step().status == "queued"
    newer = sibling(app, instance)
    cs.fake.sign(instance.envelope_id, 1)
    registry = {countersign.COUNTERSIGN: countersign.CountersignAgreement()}
    assert ledger.run_one(registry)
    newer.refresh_from_db()
    assert (newer.status, newer.last_error) == ("done", "already_signed")
    assert CountersignClaim.objects.get().state == "signed"
    env = cs.fake.envelopes[instance.envelope_id]
    env["status"] = "PENDING"
    env["recipients"][1]["signingStatus"] = "NOT_SIGNED"
    due_now(countersign.COUNTERSIGN)
    assert ledger.run_one(registry)
    original.refresh_from_db()
    assert original.status == "done"
    assert writes(cs) == (1, 0)
    assert not app.events.filter(kind="agreement_countersigned").exists()


@pytest.mark.parametrize("signed", [True, False])
def test_overlapping_read_cannot_lose_a_signature_or_mask_a_possible_effect(
    cs, monkeypatch, signed
):
    app, instance, older = start(cs, monkeypatch, attempts=2)
    owner = sibling(app, instance)
    handler = countersign.CountersignAgreement()
    registry = {countersign.COUNTERSIGN: handler}
    first = ledger.claim_next(registry)
    assert first.id == older.id
    view = provider.read(instance.envelope_id)
    applicant, company = view.recipients
    if signed:
        view = replace(
            view,
            status="COMPLETED",
            recipients=(applicant, replace(company, signing_status="SIGNED")),
        )
    else:
        view = replace(view, external_id="other")
    old_read = provider.read

    def late(*args):
        # The sibling has taken a reservation since the first reader started.
        monkeypatch.setattr(provider, "read", old_read)
        if signed:
            current = ledger.claim_next(registry)
            assert current.id == owner.id
            with transaction.atomic():
                assert countersign.take_claim(instance, current.id) == "taken"
            late.claim = current
        else:
            cs.fake.trpc_fault(FIELD, ("status", 500))
            assert ledger.run_one(registry)
        return view

    monkeypatch.setattr(provider, "read", late)
    handler.run(first)
    assert not StaffItem.objects.filter(reason_code=countersign.REFUSED).exists()
    if signed:
        assert CountersignClaim.objects.get().state == "signing"
        with pytest.raises(countersign._DispatchHeld):
            handler._check_before_write(
                late.claim, expected=old_read(instance.envelope_id), undispatched=True
            )
        assert writes(cs) == (0, 0)
    else:
        owner.refresh_from_db()
        assert owner.status == "queued"
        countersign_actions().filter(pk=owner.pk).update(max_attempts=2)
        due_now(countersign.COUNTERSIGN)
        assert ledger.run_one(registry)
        owner.refresh_from_db()
        assert owner.status == "uncertain"
        assert writes(cs) == (1, 0)
