"""Isolated publisher/discovery checks using exclusively synthetic subjects."""

import hashlib
import json
import os
import time

import pytest

from workflow import onboarding_receipts as receipts
from workflow import onboarding_sources as sources


def _request(effect):
    return {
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


VERSIONS = {kind: receipts.digest([kind, 1]) for kind in ("nda", "user_agreement")}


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
    if source == "correspondence" and r["effect"] == sources.QUESTION:
        rows["frozen"] = [
            {
                "case": r["case"],
                "input": r["input"],
                "content": r["content"],
                "kind": "question",
            }
        ]
    return rows


def test_six_source_adapters_bind_complete_inputs_and_refuse_contradictions():
    for effect in sorted(sources.EFFECTS):
        r = _request(effect)
        for role in sources.STREAMS:
            streams = _streams(role, r)
            sources.qualify(
                role,
                r,
                {"streams": streams},
                required_versions=VERSIONS,
                observed_at=10,
            )
            for stream in streams:
                other = {**streams, stream: [*streams[stream], {"unknown": "record"}]}
                with pytest.raises(ValueError):
                    sources.qualify(
                        role,
                        r,
                        {"streams": other},
                        required_versions=VERSIONS,
                        observed_at=10,
                    )
            with pytest.raises(ValueError):
                sources.qualify(
                    role, r, {"streams": {}}, required_versions=VERSIONS, observed_at=10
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


def test_cycle_assembly_requires_same_generation_and_withdraws(tmp_path, monkeypatch):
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
    r = _request(sources.VERIFY)
    now = int(time.time())
    batch = {
        "issued_at": now,
        "expires_at": now + 180,
        "generation": receipts.digest("run1"),
        "requests": [r],
    }
    put(queue, "batch.json", encode(batch), owner)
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
                retirement_receipt=receipts.digest("retired"),
                retired_at=1,
            )
            rows = _streams(role, r)
            capture = encode(
                {
                    "scope": r["scope"],
                    "source": role,
                    "dataset": cfg["dataset"],
                    "streams": rows,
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
                "retirement_receipt": cfg["retirement_receipt"],
                "through_retirement": 1,
                "unattached_coverage": True,
                "capture_sha256": ref,
                "counts": {k: len(v) for k, v in rows.items()},
            }
            put(pins, r["scope"] + ".json", encode(pin), capture_uid)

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
