"""Isolated publisher/discovery checks using exclusively synthetic subjects."""

import hashlib
import importlib
import json
import os
import stat
import struct
import time
from contextlib import contextmanager

import pytest

from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources


TENANT = receipts.digest("synthetic-native-team")


def _request(effect):
    r = {
        "effect": effect,
        "scope": receipts.digest(["scope", effect]),
        "input": "synthetic-input",
        "case": "synthetic-case",
        "identities": receipts.digest(["synthetic.invalid"]),
        "mailbox": receipts.digest("synthetic-mailbox"),
        "provisioning": "synthetic-provisioning",
        "content": receipts.digest("synthetic-question"),
        "template": receipts.digest(["nda", 1]),
        "action": 1,
    }

    if effect == sources.REMINDER:
        r["clarification"] = receipts.digest("prior question and current reminder")
    if effect in sources.CONTINUATION:
        r["history"] = _history(effect)
        r["held"] = False
        r["credential"] = {"setup": "synthetic-setup", "series": 0}
        if effect == sources.ADVANCE:
            r["input"] = "user_agreement"
            r["template"] = receipts.digest(["user_agreement", 1])
        if effect == sources.COUNTERSIGN:
            r["input"] = "synthetic-ua-instance"
    if effect in sources.NDA_STEPS:
        r["provider"] = {
            "template": r["template"],
            "current_template": r["template"],
            "document": receipts.digest("synthetic approved PDF"),
            "blocked": False,
            "tenant": TENANT,
            "participants": receipts.digest("ordered synthetic recipients"),
            "signing_origin": receipts.digest("https://signing.example.test"),
            "external": receipts.digest("synthetic-external-id"),
            "cancelled": False,
            "distribution": "service",
            "signing": "not_started",
            "custody": "not_due",
            "issue": {
                "create_agreement": "create_pending",
                "distribute_agreement": "distribute_pending",
                "send_signing_link": "issued",
                sources.REMIND_SIGNING: "issued",
            }[effect],
            "envelope": ""
            if effect == "create_agreement"
            else receipts.digest("sample envelope"),
            "wording": {
                "status": "approved",
                "synthetic": False,
                "version": 2,
                "sha256": receipts.digest("notice"),
            },
        }
    if effect == sources.REMIND_SIGNING:
        r["provider"]["series"] = 1
    return r


VERSIONS = {kind: receipts.digest([kind, 1]) for kind in ("nda", "user_agreement")}


def _instrument(kind, status, instance=None):
    """One own instrument of the synthetic case, as the native history describes it."""
    return {
        "kind": kind,
        "instance": instance or f"synthetic-{kind}-instance",
        "version": VERSIONS[kind],
        "envelope": "" if status == "create_pending" else receipts.digest(kind),
        "status": status,
        "custody": "document_verified" if status == "completed" else "",
    }


def _history(effect):
    nda = _instrument("nda", "completed")
    if effect == sources.ADVANCE:
        return [nda]
    if effect == sources.COUNTERSIGN:
        return [nda, _instrument("user_agreement", "issued", "synthetic-ua-instance")]
    return [nda, _instrument("user_agreement", "completed")]


def _ua_request(effect):
    """A later agreement's provider step: the User Agreement after the completed NDA."""
    r = _request(effect)
    r["template"] = VERSIONS["user_agreement"]
    r["provider"].update(
        kind="user_agreement",
        history=[_instrument("nda", "completed")],
        template=VERSIONS["user_agreement"],
        current_template=VERSIONS["user_agreement"],
    )
    return r


def _own_rows(r, history, countersign=None):
    """What a truthful agreement custodian shows for exactly this case's instruments."""
    rows = {key: [] for key in ("instruments", "envelopes", "signatures", "custody")}
    status = {
        "distribute_pending": "DRAFT",
        "issued": "PENDING",
        "completed": "COMPLETED",
    }
    for item in history:
        base = {
            "case": r["case"],
            **{k: item[k] for k in ("kind", "instance", "version", "envelope")},
        }
        rows["instruments"].append(base)
        if item["status"] in status:
            rows["envelopes"].append({**base, "status": status[item["status"]]})
        if item["status"] == "completed":
            rows["signatures"].append({**base, "state": "all_required_verified"})
        elif item["instance"] == countersign:
            rows["signatures"].append(
                {**base, "state": "applicant_verified_company_outstanding"}
            )
        if item["custody"]:
            rows["custody"].append({**base, "state": "document_verified"})
    return rows


def _streams(source, r):
    rows = {stream: [] for stream in sources.STREAMS[source]}
    if source == "identity":
        rows["current"] = [
            {
                "case": r["case"],
                "identities": r["identities"],
                "input": r["input"],
                "state": "pending_first_challenge"
                if r["effect"] == sources.VERIFY
                or (
                    r["effect"] == sources.RECEIPT
                    and r.get("stage") != "contact_verified"
                )
                else "confirmed_recipient",
            }
        ]
    if source == "mailbox" and r["effect"] in sources.CREDENTIALS:
        for stream, state in (
            ("accounts", "owned"),
            ("reservations", "reserved"),
            ("creation", "created_after_verified_absence"),
            ("verification", "provider_read_verified"),
        ):
            rows[stream] = [
                {
                    "case": r["case"],
                    "request": r["provisioning"],
                    "mailbox": r["mailbox"],
                    "state": state,
                }
            ]
    if source == "agreements" and r["effect"] in sources.NDA_STEPS:
        provider = r["provider"]
        own = _own_rows(r, provider.get("history", []))
        for stream in ("signatures", "custody"):
            rows[stream] = own[stream]
        instrument = {
            "case": r["case"],
            "instance": r["input"],
            "kind": provider.get("kind", "nda"),
            "version": provider["template"],
            "provider_pdf_sha256": provider["document"],
            "participants": provider["participants"],
            "external": provider["external"],
        }
        rows["instruments"] = [instrument, *own["instruments"]]
        rows["envelopes"] = own["envelopes"]
        if r["effect"] != "create_agreement":
            rows["envelopes"] = [
                {
                    **instrument,
                    "envelope": provider["envelope"],
                    "status": "DRAFT"
                    if r["effect"] == "distribute_agreement"
                    else "PENDING",
                    "distribution": "NONE",
                    "all_slots_unsigned": True,
                },
                *own["envelopes"],
            ]
    if source == "agreements" and r["effect"] in sources.CONTINUATION:
        countersign = r["input"] if r["effect"] == sources.COUNTERSIGN else None
        rows.update(_own_rows(r, r["history"], countersign))
    if source == "mailbox" and r["effect"] in sources.MAILBOX_CONTINUATION:
        binding = {
            "case": r["case"],
            "request": r["provisioning"],
            "mailbox": r["mailbox"],
        }
        rows["reservations"] = [{**binding, "state": "reserved"}]
        if r["effect"] != sources.CREATE:
            rows["accounts"] = [{**binding, "state": "owned"}]
            rows["creation"] = [{**binding, "state": "created_after_verified_absence"}]
            rows["verification"] = [{**binding, "state": "provider_read_verified"}]
            rows["prior_credentials"] = [
                {**binding, **r["credential"], "state": "delivered"}
            ]
    if source == "correspondence" and r["effect"] in (
        sources.ACTIVATE,
        sources.WELCOME,
    ):
        delivered = {"case": r["case"], **r["credential"], "kind": "credential"}
        rows["outbound"] = [delivered]
        rows["smtp"] = [delivered]
        rows["sent"] = [delivered]
        if r["effect"] == sources.WELCOME:
            rows["frozen"] = [
                {
                    "case": r["case"],
                    "input": r["input"],
                    "content": r["content"],
                    "kind": "welcome",
                }
            ]
    if source == "correspondence" and r["effect"] in sources.SIGNING_STEPS:
        provider = r["provider"]
        rows["frozen"] = [
            {
                "case": r["case"],
                "input": r["input"],
                "envelope": provider["envelope"],
                "identities": r["identities"],
                "participants": provider["participants"],
                "wording": provider["wording"]["sha256"],
                "signing_origin": provider["signing_origin"],
                "series": provider.get("series", 0),
            }
        ]
    if source == "agreements" and r["effect"] in sources.CREDENTIALS:
        for offset, kind in enumerate(VERSIONS):
            instrument = {
                "case": r["case"],
                "kind": kind,
                "version": VERSIONS[kind],
                "envelope": receipts.digest(kind),
                "issued_at": offset + 1,
                "completed_at": offset + 2,
            }
            rows["instruments"].append(instrument)
            for stream, state in (
                ("envelopes", "completed"),
                ("signatures", "all_required_verified"),
                ("custody", "document_verified"),
            ):
                rows[stream].append({**instrument, "state": state})
    if source == "correspondence" and r["effect"] in (
        sources.QUESTION,
        sources.REMINDER,
        sources.SERVICE_REPLY,
    ):
        rows["frozen"] = [
            {
                "case": r["case"],
                "input": r["input"],
                "content": r["content"],
                "kind": "staff_message"
                if r["effect"] == sources.SERVICE_REPLY
                else r["effect"],
            }
        ]
        if r["effect"] == sources.REMINDER:
            rows["frozen"][0]["clarification"] = r["clarification"]
    return rows


@pytest.mark.parametrize("effect", sorted(sources.NDA_STEPS))
def test_nda_provider_requires_native_tenant_ordered_participants_and_precise_state(
    effect,
):
    request = _request(effect)
    capture = {"streams": _streams("agreements", request), "tenant": TENANT}

    def qualify(r, c):
        sources.qualify(
            "agreements", r, c, provider_tenant=TENANT, required_versions=VERSIONS
        )

    qualify(request, capture)
    with pytest.raises(ValueError):
        qualify(request, {**capture, "tenant": receipts.digest("retired tenant")})
    for name, changed in (
        ("participants", receipts.digest("changed signer")),
        ("cancelled", True),
        ("current_template", receipts.digest("retired")),
        ("document", receipts.digest("substituted legal text")),
        ("blocked", True),
    ):
        with pytest.raises(ValueError):
            qualify(
                {**request, "provider": {**request["provider"], name: changed}}, capture
            )
    if effect != "create_agreement":
        envelope = capture["streams"]["envelopes"][0]
        for key, value in (
            ("envelope", receipts.digest("other")),
            ("status", "COMPLETED"),
            ("all_slots_unsigned", False),
            ("distribution", "EMAIL"),
        ):
            with pytest.raises(ValueError):
                qualify(
                    request,
                    {
                        **capture,
                        "streams": {
                            **capture["streams"],
                            "envelopes": [{**envelope, key: value}],
                        },
                    },
                )


def test_native_nda_reread_refuses_same_signer_roles_with_swapped_order(monkeypatch):
    from agreements import provider

    participants = [
        ("applicant@example.test", "SIGNER", 1),
        ("company@example.test", "SIGNER", 2),
    ]
    slots = (7, tuple(participants))
    raw = {
        "id": "envelope_12345",
        "externalId": "synthetic-key",
        "status": "PENDING",
        "type": "DOCUMENT",
        "documentMeta": {"distributionMethod": "NONE"},
        "templateId": 7,
        "recipients": [
            {
                "role": role,
                "email": address,
                "signingOrder": order,
                "signingStatus": "NOT_SIGNED",
            }
            for address, role, order in participants
        ],
    }
    raw["recipients"][0]["token"] = "synthetic-signing-fixture"
    monkeypatch.setattr(
        provider,
        "exchange",
        lambda *args, **kwargs: provider.Response(
            200, "application/json", json.dumps(raw).encode()
        ),
    )

    def read():
        return provider.signing_token(
            raw["id"],
            participants[0][0],
            outstanding_for="synthetic-key",
            first_nda=slots,
        )

    assert read() == "synthetic-signing-fixture"
    for index, value in enumerate((2, 1)):
        raw["recipients"][index]["signingOrder"] = value
    assert not provider.matches_nda_slots(provider.envelope(raw), slots)
    with pytest.raises(
        provider.ProviderError, match="onboarding_signer_history_unresolved"
    ):
        read()
    for index, value in enumerate((1, 2)):
        raw["recipients"][index]["signingOrder"] = value
    raw["templateId"] = 8
    with pytest.raises(
        provider.ProviderError, match="onboarding_signer_history_unresolved"
    ):
        read()


def test_six_source_adapters_bind_complete_inputs_and_refuse_contradictions():
    for effect in sorted(sources.EFFECTS):
        r = _request(effect)
        for role in sources.STREAMS:
            streams = _streams(role, r)
            sources.qualify(
                role,
                r,
                {"streams": streams, "tenant": TENANT},
                required_versions=VERSIONS,
                provider_tenant=TENANT,
                observed_at=10,
            )
            for stream in streams:
                other = {**streams, stream: [*streams[stream], {"unknown": "record"}]}
                with pytest.raises(ValueError):
                    sources.qualify(
                        role,
                        r,
                        {"streams": other, "tenant": TENANT},
                        required_versions=VERSIONS,
                        provider_tenant=TENANT,
                        observed_at=10,
                    )
            with pytest.raises(ValueError):
                sources.qualify(
                    role,
                    r,
                    {"streams": {}},
                    required_versions=VERSIONS,
                    provider_tenant=TENANT,
                    observed_at=10,
                )
    r = _request("provision_invite")
    with pytest.raises(ValueError):
        sources.qualify(
            "agreements",
            r,
            {"streams": _streams("agreements", r)},
            required_versions={**VERSIONS, "nda": receipts.digest("superseded")},
            observed_at=10,
        )
    with pytest.raises(ValueError):
        # UA completion is at epoch 3; a custodian observing at epoch 2 cannot attest it.
        sources.qualify(
            "agreements",
            r,
            {"streams": _streams("agreements", r)},
            required_versions=VERSIONS,
            observed_at=2,
        )
    with pytest.raises(ValueError):
        sources.qualify(
            "mailbox",
            {**r, "mailbox": receipts.digest("other mailbox")},
            {"streams": _streams("mailbox", r)},
        )
    # SMTP acceptance remains positive evidence even when the Sent copy failed.
    with pytest.raises(ValueError):
        sources.qualify(
            "correspondence",
            r,
            {
                "streams": {
                    **_streams("correspondence", r),
                    "smtp": [{"accepted": True}],
                    "filing": [{"failed": True}],
                }
            },
        )


def _qualifies(role, r, streams):
    sources.qualify(
        role,
        r,
        {"streams": streams, "tenant": TENANT},
        required_versions=VERSIONS,
        provider_tenant=TENANT,
        observed_at=10,
    )


def _refuses(role, r, streams):
    with pytest.raises(ValueError):
        _qualifies(role, r, streams)


@pytest.mark.parametrize("effect", sorted(sources.JOURNEY))
def test_dy7112_journey_sources_accept_the_first_time_obligation_and_refuse_history(
    effect,
):
    """dy7.11.2: the six external sources apply the first verification's rules to every journey effect: every
    stream empty except one identity `current` row in the effect's state (the service reply also has its one frozen
    reply). Another case, an alias, a conflict, a revocation, a wrong identity state or any other record refuses."""
    r = _request(effect)
    first = effect in (sources.VERIFY, sources.RECEIPT)
    for role in sources.STREAMS:
        streams = _streams(role, r)
        _qualifies(role, r, streams)
        for stream, rows in streams.items():
            # Any other record in any stream, the custodian's own or an unrelated one, refuses.
            _refuses(role, r, {**streams, stream: [*rows, {"unknown": "record"}]})
            if rows:
                _refuses(role, r, {**streams, stream: []})
    identity = _streams("identity", r)
    (current,) = identity["current"]
    for changed in (
        {"case": "another-synthetic-case"},
        {"identities": receipts.digest(["other.invalid"])},
        {"input": "another-input"},
        {"state": "confirmed_recipient" if first else "pending_first_challenge"},
        {"state": 0},
    ):
        _refuses("identity", r, {**identity, "current": [{**current, **changed}]})
    for stream in ("aliases", "conflicts", "revocations"):
        _refuses("identity", r, {**identity, stream: [{"case": r["case"]}]})
    _refuses("identity", r, {**identity, "current": [current, current]})
    if effect == sources.SERVICE_REPLY:
        reply = _streams("correspondence", r)
        (frozen,) = reply["frozen"]
        for changed in (
            {"kind": "question"},
            {"content": receipts.digest("other reply")},
            {"case": "another-synthetic-case"},
        ):
            _refuses("correspondence", r, {**reply, "frozen": [{**frozen, **changed}]})
        _refuses("correspondence", {**r, "content": "not-a-digest"}, reply)
    # The membership, mailbox and agreements custodians find nothing at all for a first-time obligation.
    for role in ("membership", "mailbox", "agreements", "flask_history"):
        assert not any(_streams(role, r).values())


@pytest.mark.parametrize(
    "stage,state,other",
    [
        ("submitted", "pending_first_challenge", "confirmed_recipient"),
        ("contact_verified", "confirmed_recipient", "pending_first_challenge"),
    ],
)
def test_dy7112_the_receipt_expects_the_identity_state_of_the_stage_its_request_names(
    stage, state, other
):
    """The receipt may go out before or after the challenge is answered. The identity custodian attests the state
    that matches the stage the request names, and the other state refuses."""
    r = {**_request(sources.RECEIPT), "stage": stage}
    identity = _streams("identity", r)
    (current,) = identity["current"]
    assert current["state"] == state
    for role in sources.STREAMS:
        _qualifies(role, r, _streams(role, r))
    _refuses("identity", r, {**identity, "current": [{**current, "state": other}]})
    # A request that names no stage is the earlier one: the later state refuses.
    if stage == "contact_verified":
        bare = _request(sources.RECEIPT)
        _refuses("identity", bare, identity)


def test_dy7112_the_registry_classifies_every_effect_once_with_a_reason():
    names = [*sources.DISCOVERED, *sources.HELD, *sources.EXEMPT]
    assert len(names) == len(set(names))
    assert set(sources.DISCOVERED) == sources.EFFECTS | {sources.ADOPTION}
    assert sources.ADOPTION not in sources.DISCOVERY_KIND
    for effect in names:
        assert sources.category(effect) in sources.CATEGORIES
    assert sources.category("not_a_registered_effect") is None
    for category in sources.CATEGORIES.values():
        assert all(
            isinstance(reason, str) and reason.strip() for reason in category.values()
        )
    # Exempt and held effects are never requested: a discovery batch naming one is refused.
    for effect in (*sources.HELD, *sources.EXEMPT):
        with pytest.raises(ValueError):
            _qualifies(
                "identity", _request(effect), _streams("identity", _request(effect))
            )


CONTINUATION_REQUESTS = [
    *[(effect, _request) for effect in sorted(sources.CONTINUATION)],
    *[(effect, _ua_request) for effect in sorted(sources.NDA_STEPS)],
]


@pytest.mark.parametrize(
    "effect,build", CONTINUATION_REQUESTS, ids=[e for e, b in CONTINUATION_REQUESTS]
)
def test_continuation_sources_accept_own_history_and_refuse_another_case(effect, build):
    r = build(effect)
    other = "synthetic-other-case"
    for role in sources.STREAMS:
        _qualifies(role, r, _streams(role, r))
        if effect in sources.CONTINUATION:
            # A case held at discovery is never attested, by any custodian.
            _refuses(role, {**r, "held": True}, _streams(role, r))
            _refuses(
                role, {k: v for k, v in r.items() if k != "held"}, _streams(role, r)
            )
    if effect == sources.ADVANCE:
        # The next agreement only at its current approved version.
        _refuses(
            "agreements", {**r, "template": VERSIONS["nda"]}, _streams("agreements", r)
        )
    if effect in sources.MAILBOX_CONTINUATION - {sources.CREATE}:
        # The delivered credential's series is an exact integer: False or 0.0 is not 0.
        for series in (False, 0.0, "0"):
            changed = {**r, "credential": {**r["credential"], "series": series}}
            for role in ("mailbox", "correspondence"):
                _refuses(role, changed, _streams(role, r))
    agreements = _streams("agreements", r)
    # Another person's instrument, or this case's instrument attributed to another case.
    stranger = {**agreements["instruments"][-1], "case": other}
    _refuses(
        "agreements",
        r,
        {**agreements, "instruments": [*agreements["instruments"], stranger]},
    )
    _refuses(
        "agreements",
        r,
        {**agreements, "instruments": [*agreements["instruments"][:-1], stranger]},
    )
    # Own history that is missing a completed signature or carries an exception.
    _refuses(
        "agreements", r, {**agreements, "signatures": agreements["signatures"][1:]}
    )
    _refuses("agreements", r, {**agreements, "exceptions": [{"case": r["case"]}]})
    # Any membership record of another case, or any record before this case's activation.
    roster = {
        "case": other,
        "identities": r["identities"],
        "state": "activated_by_case",
    }
    membership = _streams("membership", r)
    _refuses("membership", r, {**membership, "roster": [roster]})
    own = {**roster, "case": r["case"]}
    if effect == sources.WELCOME:
        _qualifies("membership", r, {**membership, "roster": [own], "community": [own]})
    else:
        _refuses("membership", r, {**membership, "roster": [own]})
    mailbox = _streams("mailbox", r)
    correspondence = _streams("correspondence", r)
    if effect in sources.MAILBOX_CONTINUATION:
        # The mailbox, reservation or delivered credential of another case or setup.
        for stream in ("reservations", "accounts", "prior_credentials"):
            for rows in (mailbox[stream], [{"case": other}]):
                changed = [{**row, "case": other} for row in rows] or [{"case": other}]
                _refuses("mailbox", r, {**mailbox, stream: changed})
        _refuses(
            "mailbox",
            r,
            {**mailbox, "aliases": [{"case": other, "mailbox": r["mailbox"]}]},
        )
        if effect != sources.CREATE:
            second = {**mailbox["prior_credentials"][0], "setup": "synthetic-other"}
            _refuses(
                "mailbox",
                r,
                {
                    **mailbox,
                    "prior_credentials": [*mailbox["prior_credentials"], second],
                },
            )
            # A second credential delivery, or one of another setup, is not own history.
            delivered = correspondence["outbound"][0]
            for outbound in (
                [delivered, {**delivered, "setup": "synthetic-other"}],
                [{**delivered, "case": other}],
            ):
                _refuses("correspondence", r, {**correspondence, "outbound": outbound})
            _refuses("correspondence", r, {**correspondence, "uncertain": [delivered]})
    else:
        # Before creation there is no mailbox for this case at all.
        _refuses(
            "mailbox",
            r,
            {**mailbox, "reservations": [{"case": r["case"], "state": "reserved"}]},
        )
    if effect == sources.WELCOME:
        frozen = correspondence["frozen"][0]
        _refuses(
            "correspondence",
            r,
            {**correspondence, "frozen": [{**frozen, "content": receipts.digest("x")}]},
        )


def test_first_nda_agreement_custodian_admits_no_earlier_instrument():
    # The real first-NDA binding is asserted against the database in
    # test_onboarding_outcomes::test_first_nda_provider_binding_carries_no_continuation_fields.
    for effect in sorted(sources.NDA_STEPS):
        r = _request(effect)
        streams = _streams("agreements", r)
        assert [row["kind"] for row in streams["instruments"]] == ["nda"]
        _qualifies("agreements", r, streams)
        # The first NDA admits no earlier instrument, even one of its own case.
        completed = _own_rows(r, [_instrument("user_agreement", "completed")])
        for stream in ("instruments", "signatures", "custody"):
            _refuses(
                "agreements",
                r,
                {**streams, stream: [*streams[stream], *completed[stream]]},
            )
        # A history field smuggled into the first NDA's binding cannot widen it.
        widened = {
            **r,
            "provider": {**r["provider"], "history": [_instrument("nda", "completed")]},
        }
        _refuses("agreements", widened, streams)


@pytest.fixture
def publisher_estate(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from workflow import onboarding_guard as guard

    # Hosted tests run unprivileged. Substitute only ownership metadata for the
    # distinct roles; the files, permissions, hashes, locks and renames are real.
    owner = os.geteuid()
    reader = [owner]
    permissions = {}
    real_fstat = os.fstat

    class Owned:
        def __init__(self, st, uid):
            self.st = st
            self.st_uid = uid

        def __getattr__(self, name):
            return getattr(self.st, name)

    def fstat(fd):
        st = real_fstat(fd)
        return Owned(st, permissions.get((st.st_dev, st.st_ino), owner))

    def mark(path, uid):
        st = path.stat()
        permissions[st.st_dev, st.st_ino] = uid

    def private(path, uid=owner):
        path.mkdir(mode=0o700)
        mark(path, uid)
        return path

    def put(directory, name, data, uid):
        path = directory / name
        path.write_bytes(data)
        path.chmod(0o640)
        mark(path, uid)

    def encode(data):
        return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()

    monkeypatch.setattr(os, "fstat", fstat)
    monkeypatch.setattr(os, "geteuid", lambda: reader[0])
    monkeypatch.setattr(receipts, "RUNTIME_OWNER", owner)
    call_replace = receipts.replace_json

    def write(fd, name, obj):
        call_replace(fd, name, obj)
        st = os.stat(name, dir_fd=fd)
        permissions[st.st_dev, st.st_ino] = reader[0]

    monkeypatch.setattr(receipts, "replace_json", write)
    ready = private(tmp_path / "compiled")
    source_root = private(tmp_path / "sources")
    queue = private(tmp_path / "batch")
    monkeypatch.setattr(guard, "DIRECTORY", ready)
    monkeypatch.setattr(guard, "TRUSTED_UID", owner)
    uids = {
        role: owner + index + 1 for index, role in enumerate(sorted(receipts.SOURCES))
    }
    assembler = {
        "publication_directory": ready,
        "source_directory": source_root,
        "publisher_uids": uids,
        "batch_directory": queue,
    }
    configs = {}
    for role, uid in uids.items():
        output = private(source_root / role, uid)
        private(output / "evidence", uid)
        cfg = configs[role] = {
            "source_directory": output,
            "batch_directory": queue,
            "revocation": "bounded",
        }
        if role != "django_history":
            capture_uid = owner + 50 + uid
            pins = private(tmp_path / (role + "-pins"), capture_uid)
            archive = private(tmp_path / (role + "-archive"), capture_uid)
            cfg.update(
                capture_uid=capture_uid,
                pins=pins,
                captures=archive,
                query_sha256=receipts.digest(role),
                dataset="test-v1",
            )
            if role == "flask_history":
                cfg.update(
                    dataset=sources.REGISTER_DATASET,
                    coverage_sha256=receipts.digest("reviewed coverage"),
                    inventory_sha256=receipts.digest("register"),
                    reviewed_at=1,
                )

    def capture(role, r, rows, now):
        cfg = configs[role]
        capture_uid = cfg["capture_uid"]
        archive, pins = cfg["captures"], cfg["pins"]
        capture = encode(
            {
                "scope": r["scope"],
                "source": role,
                "dataset": cfg["dataset"],
                "streams": rows,
                **(
                    {"tenant": cfg["provider_tenant_sha256"]}
                    if "provider_tenant_sha256" in cfg
                    else {}
                ),
            }
        )
        ref = hashlib.sha256(capture).hexdigest()
        put(archive, ref + ".json", capture, capture_uid)
        pin = {
            "source": role,
            "case": r["case"],
            "identities": r["identities"],
            "scope": r["scope"],
            "dataset": cfg["dataset"],
            "query_sha256": cfg["query_sha256"],
            "effect": r["effect"],
            "observed_at": now,
            "expires_at": now + 180,
            "complete": True,
            "unknown_intervals": [],
            **(
                dict(
                    register_sha256=sources.register_authority(cfg, now),
                    unattached_coverage=True,
                )
                if role == "flask_history"
                else {}
            ),
            "capture_sha256": ref,
            "counts": {k: len(v) for k, v in rows.items()},
        }
        if "writer_fence_sha256" in cfg:
            pin.update(
                tenant=cfg["provider_tenant_sha256"],
                writer_fence_sha256=cfg["writer_fence_sha256"],
                single_writer_until=pin["expires_at"],
            )
        put(pins, r["scope"] + ".json", encode(pin), capture_uid)

    return SimpleNamespace(
        configs=configs,
        owner=owner,
        reader=reader,
        ready=ready,
        queue=queue,
        put=put,
        private=private,
        mark=mark,
        encode=encode,
        uids=uids,
        assembler=assembler,
        capture=capture,
    )


def test_cycle_assembly_requires_same_generation_and_withdraws(publisher_estate):
    from workflow import onboarding_guard as guard

    estate = publisher_estate
    reader, owner, ready = estate.reader, estate.owner, estate.ready
    configs, uids, assembler = estate.configs, estate.uids, estate.assembler
    put, encode, queue = estate.put, estate.encode, estate.queue
    r = _request(sources.VERIFY)
    now = int(time.time())
    batch = {
        "issued_at": now,
        "expires_at": now + 180,
        "generation": receipts.digest("run1"),
        "requests": [r],
    }
    put(queue, "batch.json", encode(batch), owner)
    for role in sources.STREAMS:
        estate.capture(role, r, _streams(role, r), now)

    def run(role):
        reader[0] = uids[role]

        def native(request):
            return {
                "source": role,
                "effect": request["effect"],
                "scope": request["scope"],
                "finding": receipts.required_findings(request["effect"])[role],
                "observed_at": now,
                "expires_at": now + 180,
            }

        return sources.run_role(role, configs[role], native)["held"]

    def assemble():
        reader[0] = owner
        return sources.run_role("assemble", assembler)["held"]

    for role in uids:
        assert run(role) == 0
    assert assemble() == 0 and receipts.verified(
        guard.read_receipt(r["scope"]), r["scope"], r["effect"], now
    )
    # An owner-imposed immediate hold also blocks a formerly positive, still-fresh decision.
    (ready / "IMMEDIATE_HOLD").touch()
    assert guard.read_receipt(r["scope"]) == guard.INVALID
    (ready / "IMMEDIATE_HOLD").unlink()
    batch["generation"] = receipts.digest("run2")
    put(queue, "batch.json", encode(batch), owner)
    assert assemble() == 1 and guard.read_receipt(r["scope"]) is None
    for role in uids:
        assert run(role) == 0
    assert assemble() == 0
    cfg = configs["identity"]
    pin_file = cfg["pins"] / (r["scope"] + ".json")
    pin = json.loads(pin_file.read_bytes())
    for fields in (
        {"scope": receipts.digest("elsewhere")},
        {"query_sha256": receipts.digest("wrong")},
        {"expires_at": now - 1},
        {"unknown_intervals": ["gap"]},
        {"counts": {}},
        {"capture_sha256": receipts.digest("changed")},
        {"complete": False},
    ):
        put(cfg["pins"], pin_file.name, encode({**pin, **fields}), cfg["capture_uid"])
        assert run("identity") == 1
        assert assemble() == 1 and guard.read_receipt(r["scope"]) is None
    put(cfg["pins"], pin_file.name, encode(pin), cfg["capture_uid"])
    assert run("identity") == 0 and assemble() == 0
    cfg["revocation"] = "immediate"
    assert run("identity") == 1 and assemble() == 1


def test_discovery_wraps_without_mutating_native_obligations(
    tmp_path, client, monkeypatch, privileged_reset
):
    from datetime import timedelta
    from django.utils import timezone
    from tests.test_intake import post
    from workflow.management.commands import catalyst_onboarding_cycle as cycle
    from workflow.models import PendingAction

    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    queue = tmp_path / "batch"
    queue.mkdir(mode=0o700)
    cfg = {"batch_directory": queue, "limit": 1}
    for email in ("one@example.test", "two@example.test"):
        assert post(client, email=email).status_code == 302
    actions = PendingAction.objects.filter(kind=sources.VERIFY).order_by("pk")
    first, second = actions
    actions.filter(pk=first.pk).update(
        last_error="onboarding_history_unverified",
        due_at=timezone.now() + timedelta(seconds=60),
    )
    baseline = list(actions.values())
    receipts_seen = []
    for expected in (first, second, first):
        result = cycle.discover(cfg)
        batch = sources.load_batch(cfg)
        (r,) = batch["requests"]
        assert (
            result["generation"] == batch["generation"] and r["action"] == expected.pk
        )
        assert cycle.native(r)["scope"] == r["scope"]
        for key in ("case", "input", "identities", "scope"):
            with pytest.raises(ValueError):
                cycle.native({**r, key: receipts.digest("substitution")})
        receipts_seen.append(batch["generation"])
    assert len(set(receipts_seen)) == 3 and list(actions.values()) == baseline
    actions.filter(pk=first.pk).update(status="uncertain")
    with pytest.raises(ValueError):
        cycle.native(r)
    assert cycle.discover(cfg)["requested"] == 1
    assert sources.load_batch(cfg)["requests"][0]["action"] == second.pk


def test_dy7112_discovery_logs_and_counts_each_refusal_by_code_without_personal_data(
    tmp_path, client, monkeypatch, privileged_reset, caplog
):
    import logging
    import uuid

    from applications.models import Application
    from tests.test_intake import post
    from workflow.management.commands import catalyst_onboarding_cycle as cycle
    from workflow.models import PendingAction

    monkeypatch.setattr(receipts, "RUNTIME_OWNER", os.geteuid())
    queue = tmp_path / "batch"
    queue.mkdir(mode=0o700)
    cfg = {"batch_directory": queue, "limit": 128}
    assert post(client, email="one@example.test").status_code == 302
    app = Application.objects.get()
    # One row that finds no case, and one whose case is no longer where a receipt can follow.
    for ref in (uuid.uuid4(), app.public_ref):
        PendingAction.objects.create(
            kind=sources.RECEIPT,
            subject_type="application",
            subject_id=ref,
            input_ref=str(uuid.uuid4()),
            idempotency_key=f"synthetic-receipt:{ref}",
        )
    owner = privileged_reset.connect("owner", autocommit=True)
    owner.execute(
        "UPDATE applications_application SET stage = 'withdrawn' WHERE id = %s",
        [app.pk],
    )
    with caplog.at_level(logging.INFO, logger=cycle.logger.name):
        result = cycle.discover(cfg)
    assert result["examined"] == 3 and result["requested"] == 1
    assert result["refused"] == {"DoesNotExist": 1, "ValueError": 1}
    logged = sorted(
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("discovery refused")
    )
    assert logged == [
        f"discovery refused: {sources.RECEIPT} DoesNotExist",
        f"discovery refused: {sources.RECEIPT} ValueError",
    ]
    assert (
        "one@example.test" not in caplog.text and str(app.public_ref) not in caplog.text
    )
    # With nothing refused the result says so.
    PendingAction.objects.filter(kind=sources.RECEIPT).update(status="cancelled")
    assert cycle.discover(cfg)["refused"] == {}


# --- a supplier's key ------------------------------------------------------------------------------------------------


# Read from a key that systemd 255.4 handed to a service running as user 65534, on December 25, 2026.
HANDED_TO_65534 = "0200000001000400ffffffff02000400feff000004000000ffffffff10000400ffffffff20000000ffffffff"


def test_dy7_21_8_the_expected_access_list_is_the_one_the_service_manager_writes():
    assert sources.handed_over(65534).hex() == HANDED_TO_65534


@pytest.fixture
def handed(tmp_path, monkeypatch):
    """A key as systemd hands it over. The mode and the access list are real; that root owns it is told to the reader."""
    path = tmp_path / "key"

    def make(acl=None, mode=0o440, owner=(0, 0), text=b"synthetic-key\n"):
        path.unlink(missing_ok=True)
        path.write_bytes(text)
        path.chmod(mode)
        os.setxattr(
            path,
            sources.ACCESS_LIST,
            sources.handed_over(os.geteuid()) if acl is None else acl,
        )
        real = os.stat(path)
        shown = list(real)
        shown[4:6] = owner
        monkeypatch.setattr(sources.os, "fstat", lambda fd: os.stat_result(shown))
        return str(path)

    return make


def entries(*rows):
    return struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *row) for row in rows)


def test_dy7_21_8_a_key_is_read_as_the_service_manager_hands_it_over(handed):
    path = handed()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o440
    assert sources.read_credential(path) == "synthetic-key"


@pytest.mark.parametrize(
    "case",
    [
        "another user",
        "a second user",
        "a group",
        "the owning group",
        "everybody",
        "may write",
        "no list",
        "another owner",
        "another owning group",
    ],
)
def test_dy7_21_8_a_key_that_somebody_else_could_read_is_refused(handed, case):
    me, nobody = os.geteuid(), 0xFFFFFFFF
    owner, group, mask, other = (
        (1, 4, nobody),
        (4, 0, nobody),
        (16, 4, nobody),
        (32, 0, nobody),
    )
    mine = (2, 4, me)
    lists = {
        "another user": entries(owner, (2, 4, me + 1), group, mask, other),
        "a second user": entries(owner, mine, (2, 4, me + 1), group, mask, other),
        "a group": entries(owner, mine, group, (8, 4, me + 1), mask, other),
        "the owning group": entries(owner, mine, (4, 4, nobody), mask, other),
        "everybody": entries(owner, mine, group, mask, (32, 4, nobody)),
        "may write": entries(owner, (2, 6, me), group, (16, 6, nobody), other),
    }
    owners = {"another owner": (me + 1, 0), "another owning group": (0, me + 1)}
    path = handed(lists.get(case), owner=owners.get(case, (0, 0)))
    if case == "no list":
        os.removexattr(path, sources.ACCESS_LIST)
        os.chmod(path, 0o440)
    with pytest.raises(ValueError):
        sources.read_credential(path)


@pytest.mark.parametrize("supplier", ["agreements", "sent", "mailhost"])
def test_dy7_21_8_every_supplier_with_a_key_reads_it_that_way(handed, supplier):
    module = importlib.import_module(f"workflow.onboarding_{supplier}_supplier")
    assert module.read_credential(handed()) == "synthetic-key"


def test_dy7_21_8_a_key_of_the_users_own_must_be_closed_to_everybody_else(tmp_path):
    path = tmp_path / "key"
    path.write_bytes(b"synthetic-key\n")
    path.chmod(0o600)
    assert sources.read_credential(str(path)) == "synthetic-key"
    path.chmod(0o400)
    os.setxattr(path, sources.ACCESS_LIST, sources.handed_over(os.geteuid() + 1))
    with pytest.raises(ValueError):  # its list lets somebody else read it
        sources.read_credential(str(path))


@pytest.fixture
def imported(privileged_reset, settings, request):
    with imported_register(
        privileged_reset, settings, jobs=getattr(request, "param", None)
    ) as state:
        yield state


@contextmanager
def imported_register(privileged_reset, settings, *, jobs=None, mailbox_history=None):
    """Seed the reviewed register before switching to the restricted capture login."""
    from applications.models import Application
    from psycopg.types.json import Jsonb
    from firstgen.models import ImportRun
    from firstgen.source import COUNTED, TABLES

    app = Application.objects.create(
        email="old@example.test",
        email_key="old@example.test",
        display_name="Example",
        stage="submitted",
    )
    Application.objects.create(
        email="new@example.test",
        email_key="new@example.test",
        display_name="New",
        stage="submitted",
    )
    tables = {
        name: dict(read=0, mapped=0, already_imported=0, skipped={}, unaccounted=0)
        for name in (*TABLES, *COUNTED)
    }
    for name in COUNTED:
        tables[name]["skipped"] = {"operational_not_imported": 0}
    for name in ("onboarding_case", "intake_request", "agreement"):
        tables[name].update(read=1, mapped=1)
    report = {
        "tables": tables,
        "failures": 0,
        "personal_rows_dropped_without_reason": 0,
        "jobs": {
            "open_or_failed_for_cases": {},
            "queued_in_v2": 0,
            "by_kind_status": {},
        },
        "created": {"firstgen.ImportedRecord": 4, "firstgen.ImportedCase": 1},
    }
    # Insert the original counts once. The register reader cannot fix or replace a run.
    if jobs is not None:
        total, counts, unsettled, queued = jobs
        tables["job"].update(read=total, skipped={"operational_not_imported": total})
        report["jobs"].update(
            by_kind_status=counts,
            open_or_failed_for_cases=unsettled,
            queued_in_v2=queued,
        )
    owner = privileged_reset.connect("owner", autocommit=True)
    ref = owner.execute(
        "INSERT INTO firstgen_importrun (public_id, actor_ref, source_ref, report) VALUES (gen_random_uuid(), 'owner', %s, %s) RETURNING public_id",
        [TENANT, Jsonb(report)],
    ).fetchone()[0]
    owner.execute(
        """INSERT INTO firstgen_importedcase
           (application_id, run_ref, reference, v1_case_id, v1_created_at, v1_state_changed_at,
            v1_state, v1_resume_state, v1_cohort, mapped_stage, crm_person_id, crm_note_id, findings)
           VALUES (%s, %s, 'CAT-1', 'old', now(), now(), 'submitted', '', '', 'submitted', '', '', '[]')""",
        [app.pk, ref],
    )
    owner.execute(
        """INSERT INTO firstgen_importedrecord
           (application_id, run_ref, v1_table, v1_id, kind, data, message_id, target)
           VALUES (%s, %s, 'intake_request', 'intake', 'intake', '{}', '', '')""",
        [app.pk, ref],
    )
    for table, key in (
        ("agreement", "signed"),
        ("signing_history", "signed:" + TENANT),
        ("mailbox_history", "old:" + TENANT),
    ):
        data = (
            mailbox_history
            if table == "mailbox_history" and mailbox_history is not None
            else {}
        )
        owner.execute(
            """INSERT INTO firstgen_importedrecord
            (application_id, run_ref, v1_table, v1_id, kind, data, message_id, target)
            VALUES (%s, %s, %s, %s, %s, %s, '', '')""",
            [
                app.pk,
                ref,
                table,
                key,
                table,
                Jsonb(data),
            ],
        )
    from tests.test_source_role import as_source
    from workflow.management.commands.catalyst_onboarding_capture import declare_capture

    with as_source(
        settings, role_key="capture_flask_history", process_role="capture_flask_history"
    ):
        declare_capture("flask_history")
        yield (
            app,
            ImportRun.objects.values(
                "public_id", "recorded_at", "report", "source_ref"
            ).get(public_id=ref),
        )


def history_request(app):
    return {
        **_request(sources.VERIFY),
        "case": str(app.public_ref),
        "identities": receipts.digest([app.email_key]),
    }


def test_dy791_register_is_bound_to_coverage_and_actual_rows(imported, monkeypatch):
    from applications.models import Application
    from firstgen import source
    from workflow import onboarding_capture, onboarding_history_capture as history

    def unexpected_read(*args, **kwargs):
        pytest.fail("a V2 decision must only consult V2 records")

    monkeypatch.setattr(source, "read", unexpected_read)
    monkeypatch.setattr(onboarding_capture, "read_input", unexpected_read)
    app, _ = imported
    deriver = history.CaseRegister()
    config = {
        "coverage_sha256": TENANT,
        "reviewed_at": 100,
        "inventory_sha256": history.inventory()[0],
    }
    deriver.check_config(config)
    with pytest.raises(ValueError):
        deriver.check_config({**config, "inputs": "unexpected"})
    state = deriver.prepare(config, 101)
    request = history_request(app)
    derived = deriver.derive(state, request, 101)
    assert derived["pin_extra"] == {
        "register_sha256": sources.register_authority(config, 101),
        "unattached_coverage": True,
    }
    changed = {**config, "coverage_sha256": receipts.digest("different review")}
    assert derived["pin_extra"]["register_sha256"] != sources.register_authority(
        changed, 101
    )
    assert len(derived["streams"]["agreements"]) == 2
    assert len(derived["streams"]["mailboxes"]) == 1
    with pytest.raises(sources.Held, match="held_by_cases"):
        sources.qualify(deriver.source, request, derived)
    fresh = Application.objects.only("public_ref", "email_key").get(
        email_key="new@example.test"
    )
    request = history_request(fresh)
    sources.qualify(deriver.source, request, deriver.derive(state, request, 101))
    for changed in (
        {"reviewed_at": 102},
        {"reviewed_at": True},
        {"coverage_sha256": ""},
        {"coverage_sha256": config["inventory_sha256"]},
        {"inventory_sha256": receipts.digest("other")},
    ):
        with pytest.raises(history.Refusal):
            deriver.prepare({**config, **changed}, 101)


@pytest.mark.parametrize(
    "imported,blocked",
    [
        pytest.param(
            (2, {"crm.project_case/succeeded": 1, "mailbox.poll/failed": 1}, {}, 0),
            False,
            id="unassigned-poll-still-needs-independent-coverage",
        ),
        pytest.param(
            (
                3,
                {"crm.project_case/failed": 2, "mailbox.poll/failed": 1},
                {"crm.project_case/failed": 2},
                0,
            ),
            True,
            id="balanced-counts-with-case-failures",
        ),
        pytest.param(
            (1, {"agreement_sync/queued": 1}, {"agreement_sync/queued": 1}, 0),
            True,
            id="unfinished-work",
        ),
        pytest.param(
            (1, {"crm.project_case/succeeded": 1}, {}, 1),
            True,
            id="queued-in-current-system",
        ),
        pytest.param(
            (2, {"mailbox.poll/succeeded": 1}, {}, 0),
            True,
            id="incomplete-job-count",
        ),
    ],
    indirect=["imported"],
)
def test_dy791_job_accounting_precedes_register_approval(imported, blocked):
    from workflow import onboarding_history_capture as history

    if blocked:
        with pytest.raises(ValueError):
            history.inventory()
        return

    # An inventory digest only describes the register. It cannot authorize coverage.
    digest, _, _ = history.inventory()
    config = {"inventory_sha256": digest, "reviewed_at": 100}
    with pytest.raises(history.Refusal, match="input_untrusted"):
        history.CaseRegister().prepare(config, 101)


@pytest.mark.parametrize(
    "fault", ["missing", "partial", "unknown", "unaccounted", "orphan", "count"]
)
def test_dy791_incomplete_history_refuses_every_subject(
    imported, fault, monkeypatch, privileged_reset
):
    from firstgen.models import ImportRun
    from workflow import onboarding_history_capture as history

    _, run = imported
    report = run["report"]
    if fault == "missing":
        report["tables"].pop("agreement")
    elif fault == "partial":
        report["failures"] = 1
    elif fault == "unknown":
        report["tables"]["unknown"] = {}
    elif fault == "unaccounted":
        report["tables"]["case_release"]["unaccounted"] = 1
    elif fault == "count":
        report["tables"]["intake_request"]["read"] = 2
    else:
        privileged_reset.connect("owner", autocommit=True).execute(
            """INSERT INTO firstgen_importedrecord (run_ref, v1_table, v1_id, kind, data, message_id, target)
               VALUES (%s, 'agreement', 'foreign', 'agreement', '{}', '', '')""",
            [run["public_id"]],
        )
    monkeypatch.setattr(
        ImportRun.objects,
        "order_by",
        lambda *args: type(
            "Runs",
            (),
            {
                "values_list": lambda self, *args: [
                    (run["public_id"], run["source_ref"], run["recorded_at"], report)
                ]
            },
        )(),
    )
    with pytest.raises(ValueError):
        history.inventory()


@pytest.mark.parametrize(
    "status,stream",
    [("COMPLETED", "roster"), ("UNKNOWN", "exceptions"), ("PENDING", None)],
)
def test_dy794_membership_distinguishes_prior_signatures_and_uncertainty(
    db, status, stream
):
    from applications.models import Application
    from tests.test_agreements_capture import other_entry
    from workflow import onboarding_history_capture as history

    app = Application.objects.create(
        email="new@example.test",
        email_key="new@example.test",
        display_name="New",
        stage="submitted",
    )
    entry = other_entry(app.email_key, status=status)
    if status == "COMPLETED":
        entry["completed_at"] = int(time.time())
        entry["recipients"][0]["signing"] = "SIGNED"
    state = {
        "tenant": TENANT,
        "until": 200,
        "boxes": set(),
        "forwards": set(),
        "by_envelope": {entry["envelope"]: [entry]},
        "by_address": {receipts.digest(app.email_key): [entry]},
    }
    request = history_request(app)
    producer = history.Membership()
    result = producer.derive(state, request, 100)
    claims = producer.for_address(state, app.email_key.upper())[
        receipts.digest(app.email_key)
    ]
    assert {"state": "known_case"} in claims["exceptions"]
    if stream:
        assert claims[stream]
        with pytest.raises(sources.Held, match="held_by_" + stream):
            sources.qualify("membership", request, result)
    else:
        sources.qualify("membership", request, result)
    state["boxes"].add(receipts.digest(app.email_key))
    with pytest.raises(sources.Held, match="held_by_roster"):
        sources.qualify(
            "membership", request, history.Membership().derive(state, request, 100)
        )


def test_dy794_historical_records_do_not_authorize_member_service(imported, settings):
    from workflow import onboarding_history_capture as history

    app, _ = imported
    state = {
        "tenant": TENANT,
        "until": 200,
        "boxes": set(),
        "forwards": set(),
        "by_envelope": {},
        "by_address": {},
    }
    request = history_request(app)
    request["effect"] = sources.MEMBER_SERVICE_REPLY
    from tests.test_source_role import as_source
    from workflow.management.commands.catalyst_onboarding_capture import declare_capture

    with as_source(
        settings, role_key="capture_membership", process_role="capture_membership"
    ):
        declare_capture("membership")
        result = history.Membership().derive(state, request, 100)
    with pytest.raises(ValueError):
        sources.qualify("membership", request, result)


def test_dy791_failed_recheck_withdraws_the_previous_pin(imported, publisher_estate):
    from workflow import onboarding_capture as capture
    from workflow import onboarding_history_capture as history

    app, _ = imported
    estate = publisher_estate
    deriver = history.CaseRegister()
    config = estate.configs[deriver.source]
    config.update(
        dataset=deriver.dataset,
        publisher_uid=estate.uids[deriver.source],
        inventory_sha256=history.inventory()[0],
        query_sha256=deriver.query_sha256,
    )
    now = int(time.time())
    request = history_request(app)
    batch = {
        "generation": TENANT,
        "issued_at": now,
        "expires_at": now + 180,
        "requests": [request],
    }
    estate.put(estate.queue, "batch.json", estate.encode(batch), estate.owner)
    estate.reader[0] = config["capture_uid"]
    assert capture.run(deriver, config, now=now)["captured"] == 1
    pin = config["pins"] / (request["scope"] + ".json")
    assert pin.exists()
    assert capture.run(
        deriver, {**config, "inventory_sha256": receipts.digest("wrong")}, now=now
    )["reasons"] == {"input_untrusted": 1}
    assert not pin.exists()


def test_dy794_activation_is_specific_to_the_case_and_welcome(db):
    from applications.models import Application
    from workflow import onboarding_history_capture as history

    app = Application.objects.create(
        email="known@example.test",
        email_key="known@example.test",
        display_name="Known",
        stage="active",
    )
    state = {
        "tenant": TENANT,
        "until": 200,
        "boxes": set(),
        "forwards": set(),
        "by_envelope": {},
        "by_address": {},
    }
    request = history_request(app)
    result = history.Membership().derive(state, request, 100)
    with pytest.raises(sources.Held, match="held_by_roster"):
        sources.qualify("membership", request, result)
    sources.qualify(
        "membership", {**request, "effect": sources.WELCOME, "held": False}, result
    )
    state["forwards"].add(receipts.digest(app.email_key))
    with pytest.raises(sources.Held, match="held_by_exceptions"):
        sources.qualify(
            "membership",
            {**request, "effect": sources.WELCOME, "held": False},
            history.Membership().derive(state, request, 100),
        )


def test_dy795_missing_or_inconsistent_listing_is_a_fault(tmp_path):
    from workflow import onboarding_mailhost_supplier as supplier
    from workflow.onboarding_capture import Refusal
    from workflow.onboarding_mailbox_capture import Mailbox

    directory = tmp_path / "inputs"
    directory.mkdir(mode=0o700)
    config = {
        "inputs": str(directory),
        "inputs_uid": os.geteuid(),
        "domain_sha256": receipts.digest("example.test"),
    }
    producer = Mailbox()
    with pytest.raises(Refusal, match="input_missing"):
        producer.prepare(config, 100)
    proof = supplier.build_document([], [], 100)
    extra = supplier.mailbox_document("example.test", [], [], proof)
    with receipts.open_directory(directory) as fd:
        receipts.replace_json(fd, supplier.PROOF_FILE, proof)
        receipts.replace_json(fd, supplier.MAILBOX_FILE, extra)
        assert producer.prepare(config, 100)["until"] == 280
        with pytest.raises(Refusal, match="input_stale"):
            producer.prepare(config, 281)
        for change in (
            {"listing": "x"},
            {"suspended": [receipts.digest("unknown")]},
            {"domain": receipts.digest("other.test")},
            {"destinations": [False]},
        ):
            receipts.replace_json(fd, supplier.MAILBOX_FILE, {**extra, **change})
            with pytest.raises(Refusal, match="input_malformed"):
                producer.prepare(config, 100)


def test_dy795_delivery_payload_must_match_the_verified_setup_mode():
    from provisioning.models import CredentialSetup
    from workflow.onboarding_mailbox_capture import Mailbox
    from provisioning import credential_history

    binding = {"request": "synthetic-request"}
    app = {"email_key": "test@example.test"}
    setup = {
        "series": 0,
        "state": "completed",
        "completed_at": True,
        "recipient": app["email_key"],
        "public_id": "synthetic-setup",
        "mode": CredentialSetup.Mode.ONE_TIME_PASSWORD,
        "revealed_at": None,
    }
    request = {"effect": sources.ACTIVATE}
    sent = {**binding, "series": 0}
    for mode, delivery, expected in (
        (CredentialSetup.Mode.ONE_TIME_PASSWORD, sent, True),
        (CredentialSetup.Mode.ONE_TIME_PASSWORD, {**sent, "armed": False}, False),
        (CredentialSetup.Mode.ONE_TIME_LINK, {**sent, "armed": True}, False),
        (
            CredentialSetup.Mode.ONE_TIME_LINK,
            {**sent, "delivery": "link", "armed": True},
            True,
        ),
    ):
        events = [(credential_history.SENT, delivery)]
        link = mode == CredentialSetup.Mode.ONE_TIME_LINK
        if link:
            events.append(("provisioning_password_revealed", sent))
        streams = {"prior_credentials": []}
        Mailbox._credentials(
            request,
            app,
            [{**setup, "mode": mode, "revealed_at": link}],
            events,
            binding,
            streams,
        )
        assert bool(streams["prior_credentials"]) is expected


def adoption_estate(estate, batch):
    """Seven unrelated custodians attest synthetic rows over the same protected batch."""
    r = batch["requests"][0]
    scope = r["subject"]
    box, who, case, ua = (scope[k] for k in ("mailbox", "identity", "case", "ua"))
    instruments = [
        {"type": k, "version": scope[k + "_version"], "envelope": scope[k]}
        for k in ["nda", "ua"]
        if scope[k]
    ]
    streams = {
        "identity": dict(
            subjects=[dict(contact=who, case=case, name=scope["name"], signer=ua)],
            other_people=[],
            aliases_in_conflict=[],
            revocations=[],
        ),
        "membership": dict(
            members=[dict(contact=who, standing="current", agreement=ua)],
            owner_decisions=[
                dict(entry=scope["input"], case=case, purpose=r["effect"])
            ],
            terminations=[],
            other_claims=[],
        ),
        "django_history": dict(
            snapshot=[
                dict(case=case, native=scope["native"], missing=scope["missing"])
            ],
            prior_adoptions=[],
            erasure_matches=[],
            restore_gaps=[],
            open_effects=[],
        ),
        "flask_history": dict(
            captures=[
                {
                    "record": scope["ua_record"],
                    "import": scope["import"],
                    "case": None,
                    "envelope": ua,
                }
            ],
            other_claims=[],
            unplaced=[],
        ),
        "mailbox": dict(
            accounts=[dict(address=box, owner=who, status="active")] if box else [],
            reservations=[dict(address=box, case=case)]
            if scope["reservation"] == "owned"
            else [],
            aliases=[],
            pending_credentials=[],
            other_accounts=[],
            uncertain_history=[],
        ),
        "correspondence": dict(
            searches=[dict(contact=who, case=case, mailbox=box, entry=scope["input"])],
            suppression=[],
            pending=[],
            uncertain=[],
            holds=[],
        ),
        "agreements": dict(
            instruments=instruments,
            executions=[
                dict(
                    envelope=i["envelope"],
                    status="completed",
                    signer=who,
                    company="completed",
                    custody="verified",
                )
                for i in instruments
            ],
            superseded=[],
            other_claims=[],
            unplaced=[],
        ),
    }
    estate.put(estate.queue, "batch.json", estate.encode(batch), estate.owner)
    # An otherwise valid discovery cannot enter the normal worker cycle.
    with pytest.raises(ValueError):
        sources.load_batch(estate.assembler)
    estate.assembler.update(adoption_only=True)
    docs = {}
    for role, rows in streams.items():
        cfg = estate.configs[role]
        uid = estate.uids[role] + 100
        cfg.update(
            adoption_only=True,
            role=role,
            capture_uid=uid,
            captures=estate.private(
                estate.queue.parent / ("adoption-captures-" + role), uid
            ),
            pins=estate.private(estate.queue.parent / ("adoption-pins-" + role), uid),
            query_sha256=receipts.digest([role, "query"]),
            authority_sha256=receipts.digest([role, "authority"]),
        )
        if role == "flask_history":
            cfg["inventory_sha256"] = receipts.digest("inventory")
            cfg["coverage_sha256"] = receipts.digest("independent coverage")
            cfg["reviewed_at"] = 1
            cfg["authority_sha256"] = sources.register_authority(
                cfg, batch["issued_at"]
            )
        docs[role] = dict(
            scope=r["scope"],
            effect=r["effect"],
            source=role,
            generation=batch["generation"],
            query_sha256=cfg["query_sha256"],
            authority_sha256=cfg["authority_sha256"],
            observed_at=batch["issued_at"],
            expires_at=batch["expires_at"],
            complete=True,
            evidence_sha256=receipts.digest([role, "records"]),
            unknown_intervals=[],
            records=rows,
            counts={k: len(v) for k, v in rows.items()},
        )

    def publish(role, doc=None):
        if role == "assemble":
            estate.reader[0] = estate.owner
            return sources.run_role(role, estate.assembler)
        cfg = estate.configs[role]
        export = docs[role] if doc is None else doc
        ref = receipts.digest(export)
        pin = dict(
            scope=r["scope"],
            source=role,
            generation=batch["generation"],
            effect=r["effect"],
            capture_sha256=ref,
        )
        estate.put(
            cfg["captures"], ref + ".json", estate.encode(export), cfg["capture_uid"]
        )
        estate.put(
            cfg["pins"], r["scope"] + ".json", estate.encode(pin), cfg["capture_uid"]
        )
        estate.reader[0] = estate.uids[role]
        return sources.run_role(role, cfg)

    for role in docs:
        assert publish(role)["held"] == 0
    assert publish("assemble")["held"] == 0
    return publish, docs


def test_owner_obligation_requires_independent_complete_source_evidence(
    publisher_estate,
):
    from copy import deepcopy
    from workflow import onboarding_adoption, onboarding_guard

    estate = publisher_estate
    scope = {
        k: receipts.digest(k)
        for k in (
            "input",
            "identity",
            "name",
            "import",
            "ua",
            "ua_version",
            "native",
            "missing",
            "case",
            "mailbox",
            "nda",
            "nda_version",
        )
    }
    scope.update(version=2, ua_record=1, effect=sources.ADOPTION, reservation="owned")
    batch = onboarding_adoption.discovery(scope)
    publish, docs = adoption_estate(estate, batch)
    assert onboarding_guard.independent_disposition(scope) == ""
    assert (
        onboarding_guard.independent_disposition(dict(scope, case=None))
        == onboarding_guard.HISTORY
    )
    for role, stream in {
        "flask_history": "other_claims",
        "django_history": "erasure_matches",
        "identity": "aliases_in_conflict",
        "membership": "terminations",
        "mailbox": "other_accounts",
        "agreements": "superseded",
        "correspondence": "suppression",
    }.items():
        wrong = deepcopy(docs[role])
        wrong["records"][stream].append({"other": True})
        wrong["counts"][stream] += 1
        result = publish(role, wrong)
        assert result["held"] == 1 and result["faults"] == 0, result
        assert publish("assemble")["held"] == 1
        assert (
            onboarding_guard.independent_disposition(scope) == onboarding_guard.HISTORY
        )
        assert publish(role)["held"] == 0
        assert publish("assemble")["held"] == 0
    for patch in (
        dict(complete=False),
        dict(unknown_intervals=[1]),
        dict(authority_sha256="wrong"),
        dict(generation=receipts.digest("other")),
        dict(source="mailbox"),
        dict(records={}),
        dict(counts={}),
        dict(expires_at=0),
        dict(observed_at=0),
        dict(extra="unknown"),
    ):
        assert publish("identity", dict(docs["identity"], **patch))["faults"] == 1
        assert publish("assemble")["held"] == 1
    doc = deepcopy(docs["agreements"])
    doc["records"]["executions"][0]["company"] = "pending"
    assert publish("agreements", doc)["reasons"] == {"held_by_case": 1}
    assert publish("agreements")["held"] == 0
    assert publish("identity")["held"] == 0
    cfg = estate.configs["flask_history"]
    mark = cfg["coverage_sha256"]
    cfg["coverage_sha256"] = receipts.digest("wrong coverage")
    assert publish("flask_history")["faults"] == 1
    cfg["coverage_sha256"] = mark
    assert publish("flask_history")["held"] == 0
    cfg = estate.configs["identity"]
    name = receipts.digest(docs["identity"]) + ".json"
    estate.put(
        cfg["captures"],
        name,
        estate.encode(dict(docs["identity"], evidence_sha256=mark)),
        cfg["capture_uid"],
    )
    estate.reader[0] = estate.uids["identity"]
    assert sources.run_role("identity", cfg)["reasons"] == {"held_capture_invalid": 1}
    assert publish("assemble")["held"] == 1
    assert publish("identity")["held"] == 0
    assert publish("assemble")["held"] == 0
    cfg = estate.configs["membership"]
    cfg["capture_uid"] = estate.configs["identity"]["capture_uid"]
    for directory in ("pins", "captures"):
        estate.mark(cfg[directory], cfg["capture_uid"])
    assert publish("membership")["held"] == 0
    assert publish("assemble")["faults"] == 1
    assert onboarding_guard.independent_disposition(scope) == onboarding_guard.HISTORY
