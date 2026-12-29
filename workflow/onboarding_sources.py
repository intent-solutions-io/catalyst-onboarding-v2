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
REMINDER = "reminder"
NDA = "issue_nda"
REMIND_SIGNING = "remind_signing"
SIGNING_STEPS = {"send_signing_link", REMIND_SIGNING}
PROVIDER_STEPS = {"create_agreement", "distribute_agreement", "send_signing_link"}
NDA_STEPS = {*PROVIDER_STEPS, REMIND_SIGNING}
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
# Worker discovery only. The owner discovers a single adoption separately.
ADOPTION = "historical_member_adoption"
EFFECTS = {
    VERIFY,
    QUESTION,
    REMINDER,
    NDA,
    *CREDENTIALS,
    *NDA_STEPS,
    *CONTINUATION,
    *JOURNEY,
}
ENVELOPE_STATUS = {
    "distribute_pending": "DRAFT",
    "issued": "PENDING",
    "completed": "COMPLETED",
}
HISTORY_FIELDS = {"kind", "instance", "version", "envelope", "status", "custody"}
# What each source shows. A person whose step several streams stop is counted under the first of them (dy7.9.23).
ORDER = {
    "flask_history": (
        "cases",
        "unattached",
        "intakes",
        "releases",
        "mailboxes",
        "agreements",
        "correspondence",
    ),
    "identity": ("conflicts", "aliases", "revocations", "current"),
    "membership": ("roster", "adoptions", "community", "exceptions"),
    "mailbox": (
        "accounts",
        "reservations",
        "creation",
        "verification",
        "aliases",
        "prior_credentials",
    ),
    "agreements": ("exceptions", "instruments", "envelopes", "signatures", "custody"),
    "correspondence": (
        "suppression",
        "uncertain",
        "outbound",
        "smtp",
        "sent",
        "filing",
        "frozen",
    ),
}
STREAMS = {source: set(streams) for source, streams in ORDER.items()}
# dy7.9.23: why a request is held, in two closed sets. Expected: the evidence is whole, and a record in it, or the
# application's own record, stops this step for this person. A run with only such holds ends well. Any other reason is a
# fault: the run ends with an error and the health report names the source. Neither publishes anything.
EXPECTED = frozenset(
    {
        "held_by_case",  # the application's own records: the case is not at this step
        "held_by_source",  # the assembler's: a source held the request, and that source's own run says why
        *(f"held_by_{stream}" for streams in ORDER.values() for stream in streams),
    }
)
# Two reasons in the agreements' exceptions are no person's own state, so they never pass for an expected hold.
FAULT_EXCEPTIONS = {
    "custody_mismatch": "held_custody_mismatch",
    "unplaceable": "held_unplaceable_history",
}
FAULTS = frozenset(
    {
        "held_unreadable_root",
        "held_bad_config",
        "held_no_pin",
        "held_pin_invalid",
        "held_no_capture",
        "held_capture_invalid",
        "held_native_refused",
        "held_unwritable",
        "held_no_source_file",
        "held_invalid_observations",
        *FAULT_EXCEPTIONS.values(),
    }
)


# dy7.11.2: every effect the onboarding guard can be asked about is in exactly one of three
# categories, each with its reason. The guard refuses an effect in none of them. DISCOVERED
# effects are requested by the cycle and attested by all seven sources. HELD effects keep
# the guard's receipt lookup, but nothing discovers them, so they wait for an owner path.
# EXEMPT effects pass after the guard's identity and ambiguity checks; their own local
# checks and duplicate suppression still apply at the dispatch site.
DISCOVERED = {
    ADOPTION: "one owner-discovered entry, never a pending action",
    VERIFY: "the first contact challenge of a new submission",
    QUESTION: "the first clarification question of a verified applicant",
    REMINDER: "one due reminder for a verified applicant’s approved question",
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
    "continue_imported_assessment": "imported cases always carry first-generation history",
    "reprepare_legacy_review": "imported cases always carry first-generation history",
    "decline": "a closing message after a decision; no first-time journey to discover",
    "lapse_note": "a closing message after a lapse; no first-time journey to discover",
    "hold_notice": "a message after a hold decision; no first-time journey to discover",
    "agent_answer": "an agent reply to an applicant already in correspondence",
    "lapse": "closes a case already in correspondence or signing",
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
    REMINDER: "send_message",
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


class Held(ValueError):
    """A request held for one of the closed reasons. The code is the whole message: no value, no path, no person."""

    def __init__(self, code):
        if code not in EXPECTED and code not in FAULTS:
            raise ValueError("unknown hold reason")
        super().__init__(code)
        self.code = code


def require(condition, code=None):
    """Refuse unless `condition` holds: for the reason named, or as evidence that cannot be relied on."""
    if not condition:
        raise Held(code) if code else ValueError("unqualified source evidence")


def hex_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


REGISTER_DATASET = "case-register-1"


def register_authority(config, observed_at):
    """Bind the reviewed V2 inventory, including records with no case, to one approval."""
    inventory = config["inventory_sha256"]
    approval = config["coverage_sha256"]
    reviewed = config["reviewed_at"]
    require(hex_digest(inventory) and hex_digest(approval) and inventory != approval)
    require(type(reviewed) is int and 0 < reviewed <= observed_at)
    return receipts.digest([REGISTER_DATASET, inventory, approval, reviewed])


def _streams(source, captured):
    """The capture's streams, whole: every stream of the source, each a list of records."""
    rows = captured["streams"]
    require(isinstance(rows, dict) and set(rows) == STREAMS[source])
    for records in rows.values():
        require(isinstance(records, list) and all(isinstance(r, dict) for r in records))
    return rows


def _exactly(rows, stream, expected=()):
    """Exactly these records in the stream, in any order, equal in value AND type (False or 0.0 never match 0). A
    missing, extra or altered record is why the person is held."""
    require(
        sorted(receipts.digest(r) for r in rows[stream])
        == sorted(receipts.digest(e) for e in expected),
        f"held_by_{stream}",
    )


def _approved(required_versions, kind, version):
    """The approved version the application names is the one this source was configured with. A difference holds
    everybody at this step, so it is the configuration's fault and nobody's own state."""
    require(
        isinstance(required_versions, dict)
        and hex_digest(version)
        and required_versions.get(kind) == version,
        "held_bad_config",
    )


def _credential(request):
    credential = request["credential"]
    require(
        isinstance(credential, dict)
        and set(credential) == {"setup", "series"}
        and isinstance(credential["setup"], str)
        and type(credential["series"]) is int
    )
    return credential


def _message(request, kind):
    """The one frozen message the request names."""
    require(hex_digest(request["content"]))
    return {
        "case": request["case"],
        "input": request["input"],
        "content": request["content"],
        "kind": kind,
    }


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
            require(status == "issued", "held_by_case")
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
    """Each stream covers all matches for this exact subject/aliases or obligation.

    dy7.9.23: first the evidence, the request and the configuration are checked, and what is wrong with them is a
    fault. Then the application's own state of the case, and then every stream, in `ORDER`, which must hold exactly the
    records this step rests on (none, unless a branch below names them). The first that does not is why this person is
    held."""
    effect = request["effect"]
    require(effect in EFFECTS and source in STREAMS)
    if effect in CONTINUATION:
        # Holds are bound into the scope; a held case is never attested.
        require(request.get("held") is False)
    rows = _streams(source, captured)
    case = request["case"]
    # The register custodian covers all V2 records, including unattached rows. Any match requires
    # case-specific historical reconciliation. Correspondence streams are searched under ALL identities for this exact
    # purpose and also for earlier welcome/credential/verification equivalents. An SMTP acceptance plus a failed Sent
    # filing must never authorize replay.
    records = {}
    if source == "agreements":
        for row in rows["exceptions"]:
            if row.get("reason") in FAULT_EXCEPTIONS:
                raise Held(FAULT_EXCEPTIONS[row["reason"]])
    if source == "identity":
        # The verification precedes the challenge. The receipt may go out before or after the
        # challenge is answered, so its request names the stage it was discovered at; a request
        # that does not is read as the earlier one. Every later journey effect follows the answer.
        first = effect == VERIFY or (
            effect == RECEIPT and request.get("stage") != "contact_verified"
        )
        records["current"] = [
            {
                "case": case,
                "identities": request["identities"],
                "state": "pending_first_challenge" if first else "confirmed_recipient",
                "input": request["input"],
            }
        ]
    elif source == "membership" and effect == WELCOME:
        # Community access alone cannot prove ownership or absence of membership. After
        # this case's own activation, the only acceptable record is that activation.
        own = {
            "case": case,
            "identities": request["identities"],
            "state": "activated_by_case",
        }
        records = {stream: [own] for stream in ("roster", "community") if rows[stream]}
    elif source == "mailbox" and (
        effect in CREDENTIALS or effect in MAILBOX_CONTINUATION
    ):
        require(
            hex_digest(request["mailbox"]) and isinstance(request["provisioning"], str)
        )
        binding = {
            "case": case,
            "request": request["provisioning"],
            "mailbox": request["mailbox"],
        }
        records["reservations"] = [{**binding, "state": "reserved"}]
        if effect != CREATE:
            # Before its creation a mailbox is only reserved: never created, read or credentialed.
            records["accounts"] = [{**binding, "state": "owned"}]
            records["creation"] = [
                {**binding, "state": "created_after_verified_absence"}
            ]
            records["verification"] = [{**binding, "state": "provider_read_verified"}]
        if effect in (ACTIVATE, WELCOME):
            # The one credential this case's own setup already delivered, nothing else.
            records["prior_credentials"] = [
                {**binding, **_credential(request), "state": "delivered"}
            ]
    elif source == "correspondence" and effect in (ACTIVATE, WELCOME):
        delivered = {"case": case, **_credential(request), "kind": "credential"}
        records["outbound"] = [delivered]
        for stream in ("smtp", "sent", "filing"):
            records[stream] = [delivered] if rows[stream] else []
        if effect == WELCOME:
            records["frozen"] = [_message(request, "welcome")]
    elif source == "correspondence" and effect == QUESTION:
        records["frozen"] = [_message(request, "question")]
    elif source == "correspondence" and effect == REMINDER:
        require(hex_digest(request["clarification"]))
        records["frozen"] = [
            {**_message(request, "reminder"), "clarification": request["clarification"]}
        ]
    elif source == "correspondence" and effect == SERVICE_REPLY:
        # The one frozen, human-approved reply; nothing else for this purpose or subject.
        records["frozen"] = [_message(request, "staff_message")]
    elif source == "correspondence" and effect in SIGNING_STEPS:
        native = request["provider"]
        series = native.get("series", 0)
        require(
            type(series) is int and series >= (1 if effect == REMIND_SIGNING else 0)
        )
        wording = native["wording"]
        require(
            isinstance(wording, dict)
            and wording.get("status") == "approved"
            and wording.get("synthetic") is False
            and hex_digest(wording.get("sha256"))
            and hex_digest(native.get("signing_origin"))
        )
        records["frozen"] = [
            {
                "case": case,
                "input": request["input"],
                "envelope": native["envelope"],
                "identities": request["identities"],
                "participants": native["participants"],
                "wording": wording["sha256"],
                "signing_origin": native["signing_origin"],
                "series": series,
            }
        ]
    elif source == "agreements" and effect in CONTINUATION:
        history = request["history"]
        countersign = request["input"] if effect == COUNTERSIGN else None
        records = _own_history(case, history, countersign=countersign)
        kinds = {item["kind"] for item in history}
        if effect == ADVANCE:
            # The next agreement is issued at its current approved version, as the NDA.
            _approved(required_versions, request["input"], request["template"])
            ready = _completed(history) and request["input"] not in kinds
        elif effect == COUNTERSIGN:
            ready = _completed(
                i for i in history if i["instance"] != countersign
            ) and any(i["instance"] == countersign for i in history)
        else:
            # Every required instrument of this case is complete. Whether first
            # credentials also need current template versions is decided elsewhere.
            require(
                isinstance(required_versions, dict) and kinds <= set(required_versions),
                "held_bad_config",
            )
            ready = _completed(history) and kinds == set(required_versions)
        require(history and ready, "held_by_case")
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
        records = _own_history(case, history)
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
            and native["distribution"] == "service",
            "held_bad_config",
        )
        _approved(required_versions, kind, native["current_template"])
        draft = effect == "distribute_agreement"
        create = effect == "create_agreement"
        require(
            # An agreement made from an older version of its text is never continued.
            native["template"] == native["current_template"]
            and native["blocked"] is False
            and native["cancelled"] is False
            and native["signing"] == "not_started"
            and native["custody"] == "not_due"
            and native["issue"]
            == (
                "create_pending"
                if create
                else "distribute_pending"
                if draft
                else "issued"
            )
            and (native["envelope"] == "" if create else hex_digest(native["envelope"]))
            and _completed(history)
            and kind not in {item["kind"] for item in history}
            and (kind == "nda" or history),
            "held_by_case",
        )
        # This step's version is the approved one here, so a collector that calls it wrong is configured with another.
        require(
            all(row.get("reason") != "wrong_template" for row in rows["exceptions"]),
            "held_bad_config",
        )
        instrument = {
            "kind": kind,
            "case": case,
            "instance": request["input"],
            "version": native["template"],
            "provider_pdf_sha256": native["document"],
            "participants": native["participants"],
            "external": native["external"],
        }
        records["instruments"].append(instrument)
        if not create:
            records["envelopes"].append(
                {
                    **instrument,
                    "envelope": native["envelope"],
                    "status": "DRAFT" if draft else "PENDING",
                    "distribution": "NONE",
                    "all_slots_unsigned": True,
                }
            )
    elif source == "agreements" and effect == NDA:
        _approved(required_versions, "nda", request["template"])
    elif source == "agreements" and effect in CREDENTIALS:
        require(
            isinstance(required_versions, dict)
            and set(required_versions) == {"nda", "user_agreement"},
            "held_bad_config",
        )
        for instrument in rows["instruments"]:
            require(
                set(instrument)
                == {"kind", "version", "envelope", "case", "issued_at", "completed_at"}
                and instrument["case"] == case
                and hex_digest(instrument["version"])
                and hex_digest(instrument["envelope"])
            )
            require(
                type(instrument["issued_at"]) is int
                and type(instrument["completed_at"]) is int
                and type(observed_at) is int
                and 0
                < instrument["issued_at"]
                <= instrument["completed_at"]
                <= observed_at
            )
        _exactly(rows, "exceptions")
        by_kind = {i["kind"]: i for i in rows["instruments"]}
        require(
            len(rows["instruments"]) == 2 and set(by_kind) == set(required_versions),
            "held_by_instruments",
        )
        for kind, instrument in by_kind.items():
            # An older version is one of the custodian's own exceptions, so here the two configurations disagree.
            _approved(required_versions, kind, instrument["version"])
        nda, user_agreement = by_kind["nda"], by_kind["user_agreement"]
        require(nda["envelope"] != user_agreement["envelope"])
        require(
            nda["completed_at"] <= user_agreement["issued_at"], "held_by_instruments"
        )
        records["instruments"] = rows["instruments"]
        for stream, state in (
            ("envelopes", "completed"),
            ("signatures", "all_required_verified"),
            ("custody", "document_verified"),
        ):
            records[stream] = [{**i, "state": state} for i in by_kind.values()]
    for stream in ORDER[source]:
        _exactly(rows, stream, records.get(stream, ()))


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


def hold_code(exc, stage, scope=None):
    """dy7.21: a fixed reason for one held request, from where it stopped and in what way.

    The code is one of a closed set of names, never a value, a path, a scope or a person, so a cycle that publishes
    nothing says why (an unreadable source directory is not a missing pin) without leaking anything. A `Held` names its
    own reason; whatever else stopped a request is a fault (dy7.9.23).
    """
    if isinstance(exc, Held):
        return exc.code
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
    # The assembler reads seven source directories inside one call. One that is there and trusted but holds no file for
    # this scope belongs to a source that held the request; its own run says why (dy7.9.23).
    if missing:
        absent = exc.filename == f"{scope}.json"
        return "held_by_source" if absent else "held_no_source_file"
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
        if source == "mailbox" and pin["dataset"] == "mailbox-projection-1":
            require(
                hex_digest(config["domain_sha256"])
                and pin["domain"] == config["domain_sha256"]
            )
        if source == "membership" and pin["dataset"] == "membership-projection-2":
            require(
                hex_digest(config["provider_tenant_sha256"])
                and pin["tenant"] == config["provider_tenant_sha256"]
            )
        if source == "flask_history":
            require(pin["dataset"] == REGISTER_DATASET)
            require(
                pin["register_sha256"] == register_authority(config, pin["observed_at"])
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
        # dy7.9.23: the evidence is whole and in date before a record in it is judged, so that a broken capture is never
        # taken for a person who is held on purpose.
        streams = _streams(source, capture)
        require(
            isinstance(pin["counts"], dict)
            and all(type(v) is int and v >= 0 for v in pin["counts"].values())
        )
        require(
            pin["counts"] == {name: len(records) for name, records in streams.items()}
        )
        expires = min(pin["expires_at"], batch["expires_at"])
        require(now < expires)
        qualify(
            source,
            request,
            capture,
            required_versions=config.get("required_versions"),
            observed_at=pin["observed_at"],
            provider_tenant=config.get("provider_tenant_sha256"),
        )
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
    if config.get("adoption_only") is True:
        from . import onboarding_adoption

        require(set(batch) == {"generation", "issued_at", "expires_at", "requests"})
        require(len(requests) == 1 and isinstance(requests[0], dict))
        onboarding_adoption.validate(requests[0])
        return batch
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
    held = faults = 0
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
            elif request["effect"] == ADOPTION:
                from . import onboarding_adoption

                onboarding_adoption.observe(role, request, batch, config, stage)
            elif role == "django_history":
                require(native is not None)
                with receipts.publication(
                    config["source_directory"], request["scope"]
                ) as fd:
                    stage["at"] = "config"
                    require(config["revocation"] == "bounded")
                    stage["at"] = "native"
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
            code = hold_code(exc, stage["at"], request["scope"])
            faults += code not in EXPECTED
            reasons[code] = reasons.get(code, 0) + 1
    result = {
        "role": role,
        "generation": batch["generation"],
        "requested": len(batch["requests"]),
        "held": held,
        # dy7.9.23: the held requests whose reason is not an expected one. Only they end the run with an error: somebody
        # who is known already stays held for good, and an alarm that is always on would hide a real fault.
        "faults": faults,
        # dy7.21: why, by closed code and count only.
        "reasons": dict(sorted(reasons.items())),
    }
    if role == "assemble":
        # dy7.10.2: what the sweep did, by count only. Expired receipts (aged out) are counted apart from the
        # requests held for want of a source (`held`), so an operator can tell ordinary ageing from a missing source.
        result["swept"] = swept
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=[*sorted(receipts.SOURCES), "assemble"])
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run_role(args.role, read_config(args.config))
    except ValueError, KeyError, TypeError, OSError, RecursionError:
        parser.exit(2, "source configuration or discovery batch unavailable\n")
    print(json.dumps(result, sort_keys=True))
    if result["faults"]:
        parser.exit(1)


if __name__ == "__main__":
    # Use the imported module's Held class for adapters that import this module in turn.
    from .onboarding_sources import main as run_cli

    run_cli()
