"""One independent, bounded seven-source review of one owner request (035 §17).

The owner can discover the obligation but supplies none of the seven observations.
Each enrolled custodian exports a fresh projection of the original records, with
negative searches and an audit reference. Its separate publisher derives the
finding. No worker action, provider credentials, or general onboarding batch.
"""

import hashlib
import os
import secrets
import time

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources

EFFECT = "historical_member_adoption"
LIFE = receipts.ADOPTION_SECONDS


def discovery(scope):
    now = int(time.time())
    return {
        "generation": secrets.token_hex(32),
        "issued_at": now,
        "expires_at": now + LIFE,
        "requests": [
            {"effect": EFFECT, "scope": receipts.digest(scope), "subject": scope}
        ],
    }


def validate(request):
    scope = request["subject"]
    require = sources.require
    require(set(request) == {"effect", "scope", "subject"})
    require(request["effect"] == EFFECT and receipts.digest(scope) == request["scope"])
    require(
        scope["effect"] == EFFECT
        and type(scope["version"]) is int
        and scope["version"] == 2
    )
    require(
        set(scope)
        == {
            "effect",
            "version",
            "ua_record",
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
            "reservation",
        }
    )
    require(type(scope["ua_record"]) is int and scope["ua_record"] > 0)
    for field in (
        "input",
        "identity",
        "name",
        "import",
        "ua",
        "ua_version",
        "native",
        "missing",
    ):
        require(sources.hex_digest(scope[field]))
    for field in ("case", "mailbox", "nda", "nda_version"):
        require(scope[field] is None or sources.hex_digest(scope[field]))
    require(bool(scope["nda"]) == bool(scope["nda_version"]))
    require(scope["reservation"] in ("absent", "owned"))
    require(scope["reservation"] == "absent" or (scope["case"] and scope["mailbox"]))


def qualify(source, scope, records):
    """Require the exact record set, including empty searches. Never accept a caller's clearance."""
    who, case = scope["identity"], scope["case"]
    ua = scope["ua"]
    box = scope["mailbox"]
    instruments = [
        {"type": key, "envelope": scope[key], "version": scope[key + "_version"]}
        for key in ("ua", "nda")
        if scope[key]
    ]
    expected = {
        "flask_history": {
            "captures": [
                {
                    "record": scope["ua_record"],
                    "envelope": ua,
                    "import": scope["import"],
                    "case": None,
                }
            ],
            "other_claims": [],
            "unplaced": [],
        },
        "django_history": {
            "snapshot": [
                {"case": case, "native": scope["native"], "missing": scope["missing"]}
            ],
            "prior_adoptions": [],
            "erasure_matches": [],
            "restore_gaps": [],
            "open_effects": [],
        },
        "identity": {
            "subjects": [
                {"contact": who, "name": scope["name"], "case": case, "signer": ua}
            ],
            "aliases_in_conflict": [],
            "other_people": [],
            "revocations": [],
        },
        "membership": {
            "members": [{"contact": who, "standing": "current", "agreement": ua}],
            "owner_decisions": [
                {"entry": scope["input"], "case": case, "purpose": EFFECT}
            ],
            "terminations": [],
            "other_claims": [],
        },
        "mailbox": {
            "accounts": [{"address": box, "owner": who, "status": "active"}]
            if box
            else [],
            "reservations": [{"address": box, "case": case}]
            if scope["reservation"] == "owned"
            else [],
            "other_accounts": [],
            "aliases": [],
            "pending_credentials": [],
            "uncertain_history": [],
        },
        "agreements": {
            "instruments": instruments,
            "executions": [
                {
                    "envelope": row["envelope"],
                    "signer": who,
                    "status": "completed",
                    "company": "completed",
                    "custody": "verified",
                }
                for row in instruments
            ],
            "superseded": [],
            "other_claims": [],
            "unplaced": [],
        },
        "correspondence": {
            "searches": [
                {"contact": who, "mailbox": box, "case": case, "entry": scope["input"]}
            ],
            "pending": [],
            "suppression": [],
            "holds": [],
            "uncertain": [],
        },
    }[source]
    sources.require(isinstance(records, dict) and records.keys() == expected.keys())
    for stream, wanted in expected.items():
        got = records[stream]
        sources.require(
            isinstance(got, list) and all(isinstance(row, dict) for row in got)
        )
        sources.require(
            sorted(map(receipts.digest, got)) == sorted(map(receipts.digest, wanted)),
            "held_by_case",
        )


def observe(source, request, batch, config, stage):
    """Verify the export's custody, generation, search completeness and subject before publishing."""
    key = request["scope"]
    require = sources.require
    with receipts.publication(config["source_directory"], key) as directory:
        stage["at"] = "config"
        uid = config["capture_uid"]
        require(type(uid) is int and uid > 0 and uid != os.geteuid())
        require(config["revocation"] == "bounded" and config["role"] == source)
        require(sources.hex_digest(config["query_sha256"]))
        require(sources.hex_digest(config["authority_sha256"]))
        # Publish the immutable capture first and its pin last. An interrupted
        # refresh cannot silently switch a reviewed scope to different bytes.
        stage["at"] = "pin"
        pin = sources._json(
            sources.read_protected(config["pins"], key + ".json", 8192, uid)
        )
        ref = pin["capture_sha256"]
        require(sources.hex_digest(ref))
        require(
            pin
            == {
                "scope": key,
                "source": source,
                "generation": batch["generation"],
                "effect": EFFECT,
                "capture_sha256": ref,
            }
        )
        stage["at"] = "capture"
        raw = sources.read_protected(config["captures"], ref + ".json", 65536, uid)
        require(hashlib.sha256(raw).hexdigest() == ref)
        doc = sources._json(raw)
        require(
            isinstance(doc, dict)
            and set(doc)
            == {
                "source",
                "effect",
                "generation",
                "scope",
                "observed_at",
                "expires_at",
                "query_sha256",
                "authority_sha256",
                "evidence_sha256",
                "complete",
                "unknown_intervals",
                "counts",
                "records",
            }
        )
        now = int(time.time())
        at, end = doc["observed_at"], doc["expires_at"]
        require(type(at) is int and type(end) is int)
        require(batch["issued_at"] <= at <= now < end <= at + LIFE)
        require(doc["source"] == source and doc["effect"] == EFFECT)
        require(doc["generation"] == batch["generation"] and doc["scope"] == key)
        require(doc["query_sha256"] == config["query_sha256"])
        require(doc["authority_sha256"] == config["authority_sha256"])
        require(doc["complete"] is True and doc["unknown_intervals"] == [])
        require(sources.hex_digest(doc["evidence_sha256"]))
        if source == "flask_history":
            # Use the completed import and its retirement evidence. No legacy lookup.
            require(
                all(
                    sources.hex_digest(config[field])
                    for field in ("inventory_sha256", "retirement_receipt")
                )
            )
            require(
                doc["authority_sha256"]
                == receipts.digest(
                    [config["inventory_sha256"], config["retirement_receipt"]]
                )
            )
        rows = doc["records"]
        require(
            isinstance(rows, dict)
            and receipts.digest(doc["counts"])
            == receipts.digest({k: len(v) for k, v in rows.items()})
        )
        qualify(source, request["subject"], rows)
        stage["at"] = "pin"
        require(
            pin
            == sources._json(
                sources.read_protected(config["pins"], key + ".json", 8192, uid)
            )
        )
        require(time.time() < min(end, batch["expires_at"]))
        stage["at"] = "store"
        sources.store(
            directory,
            {
                "source": source,
                "scope": key,
                "effect": EFFECT,
                "finding": receipts.required_findings(EFFECT)[source],
                "cycle": batch["generation"],
                "observed_at": at,
                "expires_at": min(end, batch["expires_at"]),
                "evidence_sha256": doc["evidence_sha256"],
                "query_sha256": doc["query_sha256"],
                "authority_sha256": doc["authority_sha256"],
                "capture_sha256": ref,
                "capture_uid": uid,
            },
        )
