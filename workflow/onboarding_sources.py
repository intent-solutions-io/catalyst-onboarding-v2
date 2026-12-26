"""Independent source adapters for first-time onboarding effects and their continuation.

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
import stat
import struct
import time
from pathlib import Path

from . import onboarding_receipts as receipts


VERIFY = "send_verification"
CREDENTIALS = {"provision_invite", "provision_welcome_password"}
QUESTION = "question"
NDA = "issue_nda"
NDA_STEPS = {"create_agreement", "distribute_agreement", "send_signing_link"}
# The continuation chain of a case already in progress. Each request carries the case's
# own digest-only history; custodians attest exactly that history and nothing else. The
# provider steps of a later agreement reuse NDA_STEPS with a native kind and history.
ADVANCE = "advance_agreements"
COUNTERSIGN = "countersign_agreement"
RELEASE = "provision"
CREATE = "provision_create"
ACTIVATE = "provision_activate"
WELCOME = "initial_welcome"
CONTINUATION = {ADVANCE, COUNTERSIGN, RELEASE, CREATE, ACTIVATE, WELCOME}
MAILBOX_CONTINUATION = {CREATE, ACTIVATE, WELCOME}
# dy7.11.2: the pre-agreement journey. Each is discovered for the first time exactly as
# the first verification is: one case, its own unfulfilled obligation, no other history.
RECEIPT = "send_receipt"
EVIDENCE = "start_evidence_collection"
ASSESS = "run_assessment"
ROUTINE = "routine_advance"
# The coordinator's own actions are its verdict, recomputed in the observer's snapshot.
# 9kg.124: `requeue_routine_advance` is the one coordinator action on an awaiting_decision case (a routine advance
# retried after only a model-use approval refusal exhausted it); the others are the two pre-decision actions.
COORDINATOR = {
    "requeue_missing_assessment",
    "proceed_without_claims",
    "requeue_routine_advance",
}
# A human-approved staff reply. The guard routes a staff message to one of two effects;
# only the reply to a pre-NDA applicant is ever discovered.
SERVICE_REPLY = "service_correspondence"
MEMBER_SERVICE_REPLY = "member_service_correspondence"
# dy7.11.8 slice 2: a person records that they created the approved checklist mailbox.
CHECKLIST_CREATE = "provision_checklist_create"
# bbl.14.4: the applicant opens the one-time link and sees the mailbox password their own guarded welcome round set and
# delivered. The page performs no provider call and sends nothing; it hands the applicant a credential once.
REVEAL = "provision_reveal_password"
# dy7.11.3: an active member's own reset of a lost mailbox password (`provisioning.member_reset`).
MEMBER_RESET = "member_password_reset"
# bbl.26: the signer's own copy of an agreement both sides signed (`agreements.signed_copy`; also its ledger kind).
SIGNED_COPY = "send_signed_copy"
JOURNEY = {RECEIPT, EVIDENCE, ASSESS, ROUTINE, *COORDINATOR, SERVICE_REPLY}
EFFECTS = {VERIFY, QUESTION, NDA, *CREDENTIALS, *NDA_STEPS, *CONTINUATION, *JOURNEY}
ENVELOPE_STATUS = {
    "distribute_pending": "DRAFT",
    "issued": "PENDING",
    "completed": "COMPLETED",
}
HISTORY_FIELDS = {"kind", "instance", "version", "envelope", "status", "custody"}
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


# dy7.11.2: every effect the onboarding guard can be asked about is in exactly one of three
# categories, each with its reason. The guard refuses an effect in none of them. DISCOVERED
# effects are requested by the cycle and attested by all seven sources. HELD effects keep
# the guard's receipt lookup, but nothing discovers them, so they wait for an owner path.
# EXEMPT effects pass after the guard's identity and ambiguity checks; their own local
# checks and duplicate suppression still apply at the dispatch site.
DISCOVERED = {
    VERIFY: "the first contact challenge of a new submission",
    QUESTION: "the first clarification question of a verified applicant",
    NDA: "the initial NDA of an admitted applicant",
    **{step: "a provider step of the case's own next agreement" for step in NDA_STEPS},
    **{
        effect: "the first credential for the case's own newly created mailbox"
        for effect in CREDENTIALS
    },
    **{
        effect: "the continuation of a case already in progress, bound to its own history"
        for effect in CONTINUATION
    },
    RECEIPT: "the one intake receipt of a new submission, before any challenge is answered",
    EVIDENCE: "evidence collection for the one adopted version of a verified applicant",
    ASSESS: "the case's own queued, uninvoked assessment run",
    ROUTINE: "the routine decision on the case's current succeeded run, with no decision yet",
    **{
        action: "a coordinator action on a pre-decision case (the routine requeue: a case awaiting its decision), recomputed in the snapshot"
        for action in COORDINATOR
    },
    SERVICE_REPLY: "a staff-approved service reply to a pre-NDA applicant, every other stream empty",
}
HELD = {
    "issue_invitation": "an owner path: an invitation can precede any application",
    "historical_member_adoption": "an owner path: adoption reconciles first-generation history",
    "continue_imported_assessment": "imported cases always carry first-generation history",
    "reprepare_legacy_review": "imported cases always carry first-generation history",
    "reminder": "a later message to an applicant already in correspondence",
    "decline": "a closing message after a decision; no first-time journey to discover",
    "lapse_note": "a closing message after a lapse; no first-time journey to discover",
    "hold_notice": "a message after a hold decision; no first-time journey to discover",
    "agent_answer": "an agent reply to an applicant already in correspondence",
    "lapse": "closes a case already in correspondence or signing",
    "remind_signing": "a later message to an applicant with an issued agreement",
    "provision_set_password": "web redemption; awaits the owner decision on its evidence",
    MEMBER_SERVICE_REPLY: "needs a membership and mailbox custodian contract first",
}
EXEMPT = {
    "withdrawal_confirmation": "a privacy right: blocking a withdrawal defeats it",
    "identity_confirmation": "confirms the applicant's own address change, not onboarding",
    CHECKLIST_CREATE: (
        "records a human act already authorised by an approval that passed the strict guard; credential "
        "delivery is still guarded. The guard exempts it only for a request whose approval event exists"
    ),
    REVEAL: (
        "the applicant retrieves, once, a credential their own guarded welcome round already set and delivered as a link "
        "(no provider call, nothing sent). The guard exempts it only for a series whose own welcome-sent event exists, and "
        "it still runs the identity, ambiguity, membership and operator-hold checks"
    ),
    MEMBER_RESET: (
        "member service, not onboarding: the receipt exists to stop a second onboarding and a reset starts none. The "
        "link goes only to the verified private address and nothing changes before it is used. The guard exempts it "
        "only for an active member with an active mailbox request, and keeps the identity, ambiguity and operator-hold "
        "checks"
    ),
    SIGNED_COPY: (
        "a copy of a document the person has already signed: it starts no onboarding step, and nothing waits for it. "
        "The guard exempts it only for this case's own agreement that a provider read verified as complete, still in "
        "force and without an open integrity hold, and keeps the identity, ambiguity and operator-hold checks"
    ),
}
CATEGORIES = {"discovered": DISCOVERED, "held": HELD, "exempt": EXEMPT}
# 9kg.111.1: the effects whose history requirement the temporary V2-records mode may stand in for, for a V2-native
# case only: every discovered and held effect except those that exist only because a case carries first-generation
# history, or that set a mailbox password on the web. Those keep the seven-source receipt in every mode.
V2_RECORDS_REQUIRED = {
    "historical_member_adoption": "reconciles first-generation history; a V2-native case has none",
    "continue_imported_assessment": "imported cases carry first-generation history by definition",
    "reprepare_legacy_review": "imported cases carry first-generation history by definition",
    "provision_set_password": "a web redemption of a credential; its evidence decision is still open",
}
V2_RECORDS_ELIGIBLE = frozenset(
    effect
    for effects in (DISCOVERED, HELD)
    for effect in effects
    if effect not in V2_RECORDS_REQUIRED
)
# The effects the receipt's custodians attest as a reply or confirmation to a person already in
# correspondence (membership and mailbox reconciled), not as a new journey's first effect.
SERVICE = {SERVICE_REPLY, MEMBER_SERVICE_REPLY, *EXEMPT}
# The ledger kind through which the cycle discovers each discovered effect.
DISCOVERY_KIND = {
    VERIFY: VERIFY,
    QUESTION: "send_message",
    NDA: NDA,
    **{step: step for step in NDA_STEPS},
    **{effect: effect for effect in CREDENTIALS},
    ADVANCE: ADVANCE,
    COUNTERSIGN: COUNTERSIGN,
    RELEASE: "auto_release",
    CREATE: CREATE,
    ACTIVATE: ACTIVATE,
    WELCOME: "send_message",
    RECEIPT: RECEIPT,
    EVIDENCE: EVIDENCE,
    ASSESS: ASSESS,
    ROUTINE: ROUTINE,
    **{action: "coordinate_case" for action in COORDINATOR},
    SERVICE_REPLY: "send_staff_message",
}


def awaiting_release(action):
    """bbl.12: a row the ledger held at the source-wait limit. Its obligation is still unfulfilled, so the observers
    accept it like a queued row and the cycle publishes a receipt for its own scope; the release decides, never this."""
    from .ledger import SOURCE_WAIT_HELD

    return action.status == "held" and action.last_error in SOURCE_WAIT_HELD


def category(effect):
    """The one category an effect is registered in, or None for an unregistered effect."""
    found = [name for name, effects in CATEGORIES.items() if effect in effects]
    return found[0] if len(found) == 1 else None


def require(condition):
    if not condition:
        raise ValueError("unqualified source evidence")


def hex_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _single(rows, expected):
    """Exactly one record, equal in value AND type: False or 0.0 never match 0."""
    return len(rows) == 1 and receipts.digest(rows[0]) == receipts.digest(expected)


def _same(rows, expected):
    """Exactly these records, in any order: a missing, extra or altered record refuses."""
    require(len(rows) == len(expected) and all(isinstance(r, dict) for r in rows))
    require(
        sorted(receipts.digest(r) for r in rows)
        == sorted(receipts.digest(e) for e in expected)
    )


def _own_history(case, history, *, countersign=None):
    """Expected agreement records for this case's own instruments, derived natively."""
    require(isinstance(history, list))
    expected = {"instruments": [], "envelopes": [], "signatures": [], "custody": []}
    kinds = set()
    for item in history:
        require(isinstance(item, dict) and set(item) == HISTORY_FIELDS)
        require(isinstance(item["kind"], str) and item["kind"] not in kinds)
        kinds.add(item["kind"])
        status = item["status"]
        require(status == "create_pending" or status in ENVELOPE_STATUS)
        require(hex_digest(item["version"]) and isinstance(item["instance"], str))
        base = {
            "case": case,
            "kind": item["kind"],
            "instance": item["instance"],
            "version": item["version"],
            "envelope": item["envelope"],
        }
        expected["instruments"].append(base)
        if status == "create_pending":
            require(item["envelope"] == "")
        else:
            require(hex_digest(item["envelope"]))
            expected["envelopes"].append({**base, "status": ENVELOPE_STATUS[status]})
        if status == "completed":
            expected["signatures"].append({**base, "state": "all_required_verified"})
        elif countersign is not None and item["instance"] == countersign:
            require(status == "issued")
            expected["signatures"].append(
                {**base, "state": "applicant_verified_company_outstanding"}
            )
        if item["custody"]:
            require(status == "completed" and item["custody"] == "document_verified")
            expected["custody"].append({**base, "state": "document_verified"})
        else:
            require(item["custody"] == "")
    return expected


def _completed(history):
    return all(item["status"] == "completed" for item in history)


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
    if effect in CONTINUATION:
        # Holds are bound into the scope; a held case is never attested.
        require(request.get("held") is False)
    rows = captured["streams"]
    require(isinstance(rows, dict) and set(rows) == STREAMS[source])
    require(all(isinstance(items, list) for items in rows.values()))
    if source == "flask_history":
        # The archive custodian covers the entire retired writer interval, including
        # unattached rows. Any match requires case-specific historical reconciliation.
        require(not any(rows.values()))
    elif source == "identity":
        # The verification precedes the challenge. The receipt may go out before or after the
        # challenge is answered, so its request names the stage it was discovered at; a request
        # that does not is read as the earlier one. Every later journey effect follows the answer.
        first = effect == VERIFY or (
            effect == RECEIPT and request.get("stage") != "contact_verified"
        )
        state = "pending_first_challenge" if first else "confirmed_recipient"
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
        # Community access alone cannot prove ownership or absence of membership. After
        # this case's own activation, the only acceptable record is that activation.
        own = {
            "case": request["case"],
            "identities": request["identities"],
            "state": "activated_by_case",
        }
        for stream, items in rows.items():
            if effect == WELCOME and stream in ("roster", "community") and items:
                require(_single(items, own))
            else:
                require(not items)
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
    elif source == "mailbox" and effect in MAILBOX_CONTINUATION:
        mailbox = request["mailbox"]
        require(hex_digest(mailbox) and isinstance(request["provisioning"], str))
        binding = {
            "case": request["case"],
            "request": request["provisioning"],
            "mailbox": mailbox,
        }
        require(_single(rows["reservations"], {**binding, "state": "reserved"}))
        require(not rows["aliases"])
        if effect == CREATE:
            # Reserved for this case and request; never created, read or credentialed.
            require(
                not any(
                    rows[s]
                    for s in (
                        "accounts",
                        "creation",
                        "verification",
                        "prior_credentials",
                    )
                )
            )
        else:
            credential = request["credential"]
            require(
                isinstance(credential, dict)
                and set(credential) == {"setup", "series"}
                and isinstance(credential["setup"], str)
                and type(credential["series"]) is int
            )
            require(_single(rows["accounts"], {**binding, "state": "owned"}))
            require(
                _single(
                    rows["creation"],
                    {**binding, "state": "created_after_verified_absence"},
                )
            )
            require(
                _single(
                    rows["verification"], {**binding, "state": "provider_read_verified"}
                )
            )
            # The one credential this case's own setup already delivered, nothing else.
            require(
                _single(
                    rows["prior_credentials"],
                    {**binding, **credential, "state": "delivered"},
                )
            )
    elif source == "correspondence" and effect in (ACTIVATE, WELCOME):
        credential = request["credential"]
        require(
            isinstance(credential, dict)
            and set(credential) == {"setup", "series"}
            and isinstance(credential["setup"], str)
            and type(credential["series"]) is int
        )
        delivered = {"case": request["case"], **credential, "kind": "credential"}
        require(_single(rows["outbound"], delivered))
        for stream in ("smtp", "sent", "filing"):
            require(not rows[stream] or _single(rows[stream], delivered))
        require(not rows["uncertain"] and not rows["suppression"])
        if effect == WELCOME:
            require(hex_digest(request["content"]))
            require(
                _single(
                    rows["frozen"],
                    {
                        "case": request["case"],
                        "input": request["input"],
                        "content": request["content"],
                        "kind": "welcome",
                    },
                )
            )
        else:
            require(not rows["frozen"])
    elif source == "agreements" and effect in CONTINUATION:
        history = request["history"]
        countersign = request["input"] if effect == COUNTERSIGN else None
        expected = _own_history(request["case"], history, countersign=countersign)
        for stream, records in expected.items():
            _same(rows[stream], records)
        require(history and not rows["exceptions"])
        kinds = {item["kind"] for item in history}
        if effect == ADVANCE:
            # The next agreement is issued at its current approved version, as the NDA.
            require(
                _completed(history)
                and request["input"] not in kinds
                and hex_digest(request["template"])
                and isinstance(required_versions, dict)
                and required_versions.get(request["input"]) == request["template"]
            )
        elif effect == COUNTERSIGN:
            require(
                _completed(i for i in history if i["instance"] != countersign)
                and any(i["instance"] == countersign for i in history)
            )
        else:
            # Every required instrument of this case is complete. Whether first
            # credentials also need current template versions is decided elsewhere.
            require(
                _completed(history)
                and isinstance(required_versions, dict)
                and kinds == set(required_versions)
            )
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
    elif source == "correspondence" and effect == SERVICE_REPLY:
        # The one frozen, human-approved reply; nothing else for this purpose or subject.
        require(hex_digest(request["content"]))
        require(
            _single(
                rows["frozen"],
                {
                    "case": request["case"],
                    "input": request["input"],
                    "content": request["content"],
                    "kind": "staff_message",
                },
            )
        )
        require(not any(rows[s] for s in STREAMS[source] - {"frozen"}))
    elif source == "agreements" and effect in NDA_STEPS:
        native = request["provider"]
        # The first NDA carries no kind or history. A later agreement names its own
        # kind and the case's own, already completed, earlier instruments.
        kind = native.get("kind", "nda")
        history = native.get("history", [])
        require(
            ("kind" in native) == (kind != "nda")
            and ("history" in native) == (kind != "nda")
        )
        own = _own_history(request["case"], history)
        require(
            _completed(history)
            and kind not in {item["kind"] for item in history}
            and (kind == "nda" or history)
        )
        require(
            isinstance(required_versions, dict)
            and required_versions.get(kind) == native["template"]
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
            "kind": kind,
            "case": request["case"],
            "instance": request["input"],
            "version": native["template"],
            "provider_pdf_sha256": native["document"],
            "participants": native["participants"],
            "external": native["external"],
        }
        _same(rows["instruments"], [instrument, *own["instruments"]])
        for key in ("signatures", "custody"):
            _same(rows[key], own[key])
        require(not rows["exceptions"])
        if effect == "create_agreement":
            require(native["issue"] == "create_pending" and native["envelope"] == "")
            _same(rows["envelopes"], own["envelopes"])
        else:
            draft = effect == "distribute_agreement"
            require(
                hex_digest(native["envelope"])
                and native["issue"] == ("distribute_pending" if draft else "issued")
            )
            _same(
                rows["envelopes"],
                [
                    {
                        **instrument,
                        "envelope": native["envelope"],
                        "status": "DRAFT" if draft else "PENDING",
                        "distribution": "NONE",
                        "all_slots_unsigned": True,
                    },
                    *own["envelopes"],
                ],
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


def hold_code(exc, stage):
    """dy7.21: a fixed reason for one held request, from where it stopped and in what way.

    The code is one of a closed set of names, never a value, a path, a scope or a person, so a cycle that publishes
    nothing says why (an unreadable source directory is not a missing pin) without leaking anything.
    """
    missing = isinstance(exc, FileNotFoundError)
    if stage == "root":
        return "held_unreadable_root"
    if stage == "config":
        return "held_bad_config"
    if stage == "pin":
        return "held_no_pin" if missing else "held_pin_invalid"
    if stage == "capture":
        return "held_no_capture" if missing else "held_capture_invalid"
    if stage == "native":
        return "held_native_refused"
    if stage == "store":
        return "held_unwritable"
    # The assembler reads seven source directories inside one call.
    if missing:
        return "held_no_source_file"
    if isinstance(exc, OSError) or str(exc) == "untrusted publication permissions":
        return "held_unreadable_root"
    return "held_invalid_observations"


def observe(source, request, batch, config, stage=None):
    """Positive results never outlive the capture or the discovery that requested them."""
    key = request["scope"]
    stage = {} if stage is None else stage
    stage["at"] = "root"
    with receipts.publication(config["source_directory"], key) as directory:
        stage["at"] = "config"
        authority = config["capture_uid"]
        require(type(authority) is int and authority >= 0 and authority != os.geteuid())
        require(config["revocation"] == "bounded")
        # Both paths are provisioned outside the applicant runtime. The pin identifies
        # the source, immutable byte capture, approved query and extraction coverage.
        stage["at"] = "pin"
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
        stage["at"] = "capture"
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
        stage["at"] = "store"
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


# --- a supplier's key ------------------------------------------------------------------------------------------------


CREDENTIAL_LIMIT = 4096
ACCESS_LIST = "system.posix_acl_access"


def handed_over(user):
    """The access list, as the kernel stores it, that systemd 255 leaves on a key it hands to the service user `user`
    (`LoadCredential=`): the owner root and this user may read, and the owning group and everybody else may not."""
    nobody = 0xFFFFFFFF
    entries = (
        (0x01, 4, nobody),  # the owner
        (0x02, 4, user),
        (0x04, 0, nobody),  # the owning group
        (0x10, 4, nobody),  # the mask, which `stat` shows as the group's mode
        (0x20, 0, nobody),  # everybody else
    )
    return struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *e) for e in entries)


def _access_list(fd):
    try:
        return os.getxattr(fd, ACCESS_LIST)
    except OSError:  # none, or a file system without them
        return b""


def read_credential(path):
    """One line of a key file that no other user can read, root aside.

    Either the file is this user's own and closed to everybody else, or it is as the service manager hands it over: root's,
    mode 0440, with exactly the access list that names this user alone. Any other file is refused (dy7.21.8)."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        meta = os.fstat(fd)
        user, mode = os.geteuid(), stat.S_IMODE(meta.st_mode)
        own = meta.st_uid == user and not mode & 0o077
        given = (meta.st_uid, meta.st_gid, mode) == (0, 0, 0o440) and (
            _access_list(fd) == handed_over(user)
        )
        require(
            stat.S_ISREG(meta.st_mode)
            and (own or given)
            and meta.st_nlink == 1
            and 0 < meta.st_size <= CREDENTIAL_LIMIT
        )
        raw = os.read(fd, CREDENTIAL_LIMIT + 1)
    finally:
        os.close(fd)
    text = raw.decode("utf-8")
    if text.endswith("\n"):
        text = text[:-1]
    require(bool(text) and not any(c in text for c in "\r\n\x00"))
    return text


def run_role(role, config, native=None):
    if role == "assemble":
        # dy7.10.2: first, before any batch is read, so a crash that left an expired batch or a half-written
        # temporary file is cleaned up by the very next run rather than waiting for one that can load a batch.
        swept = receipts.sweep(config["publication_directory"], time.time())
    batch = load_batch(config)
    held = 0
    reasons = {}
    for request in batch["requests"]:
        stage = {"at": "assemble" if role == "assemble" else "root"}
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
                    stage["at"] = "native"
                    require(config["revocation"] == "bounded")
                    manifest = native(request)
                    manifest["cycle"] = batch["generation"]
                    manifest["expires_at"] = min(
                        manifest["expires_at"], batch["expires_at"]
                    )
                    require(int(time.time()) < manifest["expires_at"])
                    stage["at"] = "store"
                    store(fd, manifest)
            else:
                observe(role, request, batch, config, stage)
        except (ValueError, OSError, KeyError, TypeError, RecursionError) as exc:
            held += 1
            code = hold_code(exc, stage["at"])
            reasons[code] = reasons.get(code, 0) + 1
    result = {
        "role": role,
        "generation": batch["generation"],
        "requested": len(batch["requests"]),
        "held": held,
        # dy7.21: why, by closed code and count only. `held` equal to `requested` is not a success: a cycle that
        # published nothing must show the expected reasons (a custodian that has not yet supplied a pin), never an
        # unreadable source directory or a bad configuration.
        "reasons": dict(sorted(reasons.items())),
    }
    if role == "assemble":
        # dy7.10.2: what the sweep did, by count only. Expired receipts (aged out) are counted apart from the
        # requests held for want of a source (`held`), so an operator can tell ordinary ageing from a missing source.
        result["swept"] = swept
    return result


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
