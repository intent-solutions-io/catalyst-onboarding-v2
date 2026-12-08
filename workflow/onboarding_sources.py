"""Independent source adapters for initial contact verification and first mailbox credentials.

Each adapter reads an exact, custodian-owned capture from a protected export mount. It
derives a finding from named record streams; a positive verdict supplied by a caller
is never an input. Enrollment, capture completeness and upstream access are operational
prerequisites. No provider credentials or dispatch operations belong in this process.
"""

import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import onboarding_receipts as receipts


VERIFY = "send_verification"
CREDENTIALS = {"provision_invite", "provision_welcome_password"}
QUESTION = "question"
NDA = "issue_nda"
NDA_STEPS = {"create_agreement", "distribute_agreement", "send_signing_link"}
EFFECTS = {VERIFY, QUESTION, NDA, *CREDENTIALS, *NDA_STEPS}
STREAMS = {
    "flask_history": {
        "cases",
        "unattached",
        "intakes",
        "releases",
        "mailboxes",
        "agreements",
        "correspondence",
    },
    "identity": {"current", "aliases", "conflicts", "revocations"},
    "membership": {"roster", "adoptions", "community", "exceptions"},
    "mailbox": {
        "accounts",
        "aliases",
        "reservations",
        "creation",
        "verification",
        "prior_credentials",
    },
    "agreements": {"instruments", "envelopes", "signatures", "custody", "exceptions"},
    "correspondence": {
        "frozen",
        "outbound",
        "smtp",
        "sent",
        "filing",
        "uncertain",
        "suppression",
    },
}


def require(condition):
    if not condition:
        raise ValueError("unqualified source evidence")


def hex_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _single(rows, expected):
    return len(rows) == 1 and rows[0] == expected


def qualify(
    source,
    request,
    captured,
    *,
    required_versions=None,
    observed_at=None,
    provider_tenant=None,
):
    """Each stream covers all matches for this exact subject/aliases or obligation."""
    effect = request["effect"]
    require(effect in EFFECTS and source in STREAMS)
    rows = captured["streams"]
    require(isinstance(rows, dict) and set(rows) == STREAMS[source])
    require(all(isinstance(items, list) for items in rows.values()))
    if source == "flask_history":
        # The archive custodian covers the entire retired writer interval, including
        # unattached rows. Any match requires case-specific historical reconciliation.
        require(not any(rows.values()))
    elif source == "identity":
        state = "pending_first_challenge" if effect == VERIFY else "confirmed_recipient"
        require(
            _single(
                rows["current"],
                {
                    "case": request["case"],
                    "identities": request["identities"],
                    "state": state,
                    "input": request["input"],
                },
            )
        )
        require(not any(rows[s] for s in ("aliases", "conflicts", "revocations")))
    elif source == "membership":
        # Community access alone cannot prove ownership or absence of membership.
        require(not any(rows.values()))
    elif source == "mailbox" and effect in CREDENTIALS:
        mailbox = request["mailbox"]
        require(hex_digest(mailbox))
        binding = {
            "case": request["case"],
            "request": request["provisioning"],
            "mailbox": mailbox,
        }
        require(_single(rows["accounts"], {**binding, "state": "owned"}))
        require(_single(rows["reservations"], {**binding, "state": "reserved"}))
        require(
            _single(
                rows["creation"], {**binding, "state": "created_after_verified_absence"}
            )
        )
        require(
            _single(
                rows["verification"], {**binding, "state": "provider_read_verified"}
            )
        )
        require(not rows["aliases"] and not rows["prior_credentials"])
    elif source == "correspondence" and effect == QUESTION:
        require(hex_digest(request["content"]))
        require(
            _single(
                rows["frozen"],
                {
                    "case": request["case"],
                    "input": request["input"],
                    "content": request["content"],
                    "kind": "question",
                },
            )
        )
        require(not any(rows[s] for s in STREAMS[source] - {"frozen"}))
    elif source == "agreements" and effect in NDA_STEPS:
        native = request["provider"]
        require(
            isinstance(required_versions, dict)
            and required_versions.get("nda") == native["template"]
        )
        require(
            all(
                hex_digest(native[key])
                for key in ("template", "participants", "external", "document")
            )
        )
        require(
            hex_digest(provider_tenant)
            and native["tenant"] == provider_tenant
            and captured["tenant"] == provider_tenant
            and native["current_template"] == native["template"]
            and native["blocked"] is False
        )
        require(
            native["distribution"] == "service"
            and native["cancelled"] is False
            and native["signing"] == "not_started"
            and native["custody"] == "not_due"
        )
        instrument = {
            "kind": "nda",
            "case": request["case"],
            "instance": request["input"],
            "version": native["template"],
            "provider_pdf_sha256": native["document"],
            "participants": native["participants"],
            "external": native["external"],
        }
        require(_single(rows["instruments"], instrument))
        require(not any(rows[key] for key in ("signatures", "custody", "exceptions")))
        if effect == "create_agreement":
            require(
                native["issue"] == "create_pending"
                and native["envelope"] == ""
                and not rows["envelopes"]
            )
        else:
            draft = effect == "distribute_agreement"
            require(
                hex_digest(native["envelope"])
                and native["issue"] == ("distribute_pending" if draft else "issued")
            )
            require(
                _single(
                    rows["envelopes"],
                    {
                        **instrument,
                        "envelope": native["envelope"],
                        "status": "DRAFT" if draft else "PENDING",
                        "distribution": "NONE",
                        "all_slots_unsigned": True,
                    },
                )
            )
    elif source == "correspondence" and effect == "send_signing_link":
        native = request["provider"]
        wording = native["wording"]
        require(
            isinstance(wording, dict)
            and wording.get("status") == "approved"
            and wording.get("synthetic") is False
            and hex_digest(wording.get("sha256"))
            and hex_digest(native.get("signing_origin"))
        )
        require(
            _single(
                rows["frozen"],
                {
                    "case": request["case"],
                    "input": request["input"],
                    "envelope": native["envelope"],
                    "identities": request["identities"],
                    "participants": native["participants"],
                    "wording": wording["sha256"],
                    "signing_origin": native["signing_origin"],
                    "series": 0,
                },
            )
        )
        require(not any(rows[key] for key in STREAMS[source] - {"frozen"}))
    elif source == "agreements" and effect == NDA:
        require(isinstance(required_versions, dict) and hex_digest(request["template"]))
        require(
            required_versions.get("nda") == request["template"]
            and not any(rows.values())
        )
    elif source == "agreements" and effect in CREDENTIALS:
        require(
            isinstance(required_versions, dict)
            and set(required_versions) == {"nda", "user_agreement"}
        )
        by_kind = {}
        require(not rows["exceptions"] and len(rows["instruments"]) == 2)
        for instrument in rows["instruments"]:
            require(
                isinstance(instrument, dict)
                and set(instrument)
                == {"kind", "version", "envelope", "case", "issued_at", "completed_at"}
            )
            kind = instrument["kind"]
            require(kind in ("nda", "user_agreement") and kind not in by_kind)
            require(
                instrument["case"] == request["case"]
                and hex_digest(instrument["version"])
                and hex_digest(instrument["envelope"])
            )
            require(instrument["version"] == required_versions[kind])
            require(
                type(instrument["issued_at"]) is int
                and type(instrument["completed_at"]) is int
            )
            require(
                type(observed_at) is int
                and 0
                < instrument["issued_at"]
                <= instrument["completed_at"]
                <= observed_at
            )
            by_kind[kind] = instrument
        require(by_kind["nda"]["envelope"] != by_kind["user_agreement"]["envelope"])
        require(
            by_kind["nda"]["completed_at"] <= by_kind["user_agreement"]["issued_at"]
        )
        for stream, state in (
            ("envelopes", "completed"),
            ("signatures", "all_required_verified"),
            ("custody", "document_verified"),
        ):
            require(len(rows[stream]) == 2)
            for instrument in by_kind.values():
                require({**instrument, "state": state} in rows[stream])
    else:
        # Correspondence streams are searched under ALL identities for this exact
        # purpose and also for earlier welcome/credential/verification equivalents.
        # An SMTP acceptance plus a failed Sent filing must never authorize replay.
        require(not any(rows.values()))


def _json(raw):
    return json.loads(raw, object_pairs_hook=receipts._unique_fields)


def read_protected(directory, name, size, uid):
    with receipts.open_directory(directory, uid=uid) as fd:
        return receipts._read_file(fd, name, size, uid)


def store(directory, manifest):
    ref = receipts.digest(manifest)
    with receipts.open_directory(
        "evidence", parent=directory, uid=os.geteuid()
    ) as evidence:
        receipts.replace_json(evidence, ref + ".json", manifest)
    fact = {k: manifest[k] for k in ("scope", "finding", "observed_at", "expires_at")}
    receipts.replace_json(
        directory, manifest["scope"] + ".json", {**fact, "receipt_sha256": ref}
    )


def observe(source, request, batch, config):
    """Positive results never outlive the capture or the discovery that requested them."""
    key = request["scope"]
    with receipts.publication(config["source_directory"], key) as directory:
        authority = config["capture_uid"]
        require(type(authority) is int and authority >= 0 and authority != os.geteuid())
        require(config["revocation"] == "bounded")
        # Both paths are provisioned outside the applicant runtime. The pin identifies
        # the source, immutable byte capture, approved query and extraction coverage.
        raw_pin = read_protected(config["pins"], key + ".json", 8192, authority)
        pin = _json(raw_pin)
        now = int(time.time())
        require(pin["source"] == source and pin["dataset"] == config["dataset"])
        require(
            pin["query_sha256"] == config["query_sha256"]
            and hex_digest(config["query_sha256"])
        )
        require(pin["scope"] == key and pin["effect"] == request["effect"])
        require(
            pin["identities"] == request["identities"]
            and pin["case"] == request["case"]
        )
        require(pin["complete"] is True and pin["unknown_intervals"] == [])
        require(type(pin["observed_at"]) is int and type(pin["expires_at"]) is int)
        require(
            pin["observed_at"] <= now < pin["expires_at"] <= pin["observed_at"] + 900
        )
        if source == "flask_history":
            require(
                hex_digest(config["retirement_receipt"])
                and pin["retirement_receipt"] == config["retirement_receipt"]
            )
            require(
                type(config["retired_at"]) is int
                and 0 < config["retired_at"] <= pin["observed_at"]
            )
            require(
                pin["through_retirement"] == config["retired_at"]
                and pin["unattached_coverage"] is True
            )
        if source == "agreements" and request["effect"] in NDA_STEPS:
            # This nonsecret tenant is separately enrolled against the serving writer. A
            # retired tenant at the same URL can return a perfectly valid empty search.
            tenant = config.get("provider_tenant_sha256")
            require(
                hex_digest(tenant)
                and pin["tenant"] == tenant == request["provider"]["tenant"]
            )
            warrant = pin["writer_fence_sha256"]
            require(
                hex_digest(warrant) and warrant == config.get("writer_fence_sha256")
            )
            require(
                type(pin["single_writer_until"]) is int
                and pin["single_writer_until"] >= pin["expires_at"]
            )
        ref = pin["capture_sha256"]
        require(hex_digest(ref))
        raw = read_protected(config["captures"], ref + ".json", 262144, authority)
        require(hashlib.sha256(raw).hexdigest() == ref)
        capture = _json(raw)
        require(
            capture["scope"] == key
            and capture["source"] == source
            and capture["dataset"] == pin["dataset"]
        )
        qualify(
            source,
            request,
            capture,
            required_versions=config.get("required_versions"),
            observed_at=pin["observed_at"],
            provider_tenant=config.get("provider_tenant_sha256"),
        )
        require(
            isinstance(pin["counts"], dict)
            and all(type(v) is int and v >= 0 for v in pin["counts"].values())
        )
        require(
            pin["counts"]
            == {name: len(records) for name, records in capture["streams"].items()}
        )
        expires = min(pin["expires_at"], batch["expires_at"])
        require(now < expires)
        store(
            directory,
            {
                "source": source,
                "effect": request["effect"],
                "scope": key,
                "finding": receipts.required_findings(request["effect"])[source],
                "observed_at": pin["observed_at"],
                "expires_at": expires,
                "cycle": batch["generation"],
                "capture_sha256": ref,
                "pin_sha256": hashlib.sha256(raw_pin).hexdigest(),
                "query_sha256": config["query_sha256"],
            },
        )


def load_batch(config):
    batch = _json(
        read_protected(
            config["batch_directory"], "batch.json", 262144, receipts.RUNTIME_OWNER
        )
    )
    now = time.time()
    require(hex_digest(batch["generation"]))
    require(type(batch["issued_at"]) is int and type(batch["expires_at"]) is int)
    require(batch["issued_at"] <= now < batch["expires_at"] <= batch["issued_at"] + 300)
    requests = batch["requests"]
    require(isinstance(requests, list) and len(requests) <= 128)
    seen = set()
    for r in requests:
        require(
            isinstance(r, dict) and hex_digest(r["scope"]) and r["effect"] in EFFECTS
        )
        require(type(r["action"]) is int and r["action"] > 0 and r["scope"] not in seen)
        require(hex_digest(r["identities"]))
        seen.add(r["scope"])
    return batch


def read_config(path):
    # Bootstrap assets and their ancestors must be owned by the estate operator.
    return _json(read_protected(path.parent, path.name, 16384, receipts.RUNTIME_OWNER))


def run_role(role, config, native=None):
    batch = load_batch(config)
    held = 0
    for request in batch["requests"]:
        try:
            if role == "assemble":
                receipts.publish(
                    config["publication_directory"],
                    config["source_directory"],
                    config["publisher_uids"],
                    request["scope"],
                    request["effect"],
                    cycle=batch["generation"],
                )
            elif role == "django_history":
                require(native is not None)
                with receipts.publication(
                    config["source_directory"], request["scope"]
                ) as fd:
                    require(config["revocation"] == "bounded")
                    manifest = native(request)
                    manifest["cycle"] = batch["generation"]
                    manifest["expires_at"] = min(
                        manifest["expires_at"], batch["expires_at"]
                    )
                    require(int(time.time()) < manifest["expires_at"])
                    store(fd, manifest)
            else:
                observe(role, request, batch, config)
        except ValueError, OSError, KeyError, TypeError, RecursionError:
            held += 1
    return {
        "role": role,
        "generation": batch["generation"],
        "requested": len(batch["requests"]),
        "held": held,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=[*sorted(STREAMS), "assemble"])
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run_role(args.role, read_config(args.config))
    except ValueError, KeyError, TypeError, OSError, RecursionError:
        parser.exit(2, "source configuration or discovery batch unavailable\n")
    print(json.dumps(result, sort_keys=True))
    if result["held"]:
        parser.exit(1)


if __name__ == "__main__":
    main()
