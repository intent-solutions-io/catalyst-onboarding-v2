"""The correspondence source's deriver: frozen requests, prior sends and what is owed (dy7.9.7).

The correspondence source of the seven-source onboarding cycle attests, for one obligation, that no earlier equivalent
message was frozen, sent, accepted, copied, filed or left uncertain, and that nobody owes the applicant a reply.
`workflow.onboarding_capture` is the producer; this module is its deriver for the `correspondence` dataset. It reads a
read-only projection of V2's own records (`READS`; workflow migration 0013 grants its role exactly those columns) and one
supplier document, the service mailbox's Sent-folder listing, and it sends nothing, resends nothing and marks nothing:
its only writes are its own capture and pin. A message body is never read: the content of a frozen message is its stored
digest (`content_sha256`), which the request carries as well.

What `onboarding_sources.qualify` requires of the capture, and so what is derived for a request, by effect:
- Credentials (`provision_activate`, `initial_welcome`): `outbound` exactly one record `{case, setup, series, kind:
  "credential"}`, the case's one delivered credential, and any of `smtp`, `sent` and `filing` empty or that same record;
  `uncertain` and `suppression` empty; `frozen` the one welcome for the welcome and empty for the activation.
- The first clarification question and a staff service reply: `frozen` exactly one `{case, input, content, kind}` and every
  other stream empty.
- Every other discovered effect: every stream empty.
`send_signing_link` is the one discovered effect this producer does not derive: its frozen record binds the approved
wording and the signing origin, which are settings and notices outside the correspondence records. It is refused
(`not_derivable`, no pin), so it is held, never cleared. (A follow-up derives it from the agreement records.)

An earlier equivalent send is found, for each effect, by the one table `PASSED`: the purposes of mail that mean the
obligation was already met or passed. A send of the effect's own purpose, or of any later onboarding purpose, is
reported (a first verification is repeated by an earlier verification, a clarification question by any earlier question,
a credential or welcome by an earlier welcome or credential), and so is a closing notice to the case itself and any mail
this module cannot place (`unclassified`), for every effect. A decline holds permanently; a lapse note holds while the
case's stage is `lapsed` or terminal (`close_inactive` moves a lapsed case to closed), because only a reply or a signature
reopens a lapsed case, by design (`correspondence.lapse`,
`agreements.completion`), so the work that follows is not an equivalent of the notice. Another case's closing notice is the
guard's own prior-participation check, not an equivalent of this obligation. Earlier-stage mail is the ordinary history of
the journey and is not reported (a question's case was sent its verification, and a verification's case was sent its receipt
first). A frozen message adds its own attempts and any send of the same content.
The search is by the case and by every address the case holds (its intake key and each address it asked to change to),
across every application that holds one of them (found by the stored intake key or the requested address, then by case),
because a send to the person's address from another case is the same person's history.
`PASSED` is part of `QUERY_SHA256`, so changing what is held changes the pin's identity.

Streams (every row is digests, codes and counts; no address, no message id, no text):
- `frozen`: the approved message `input` names, only while it is active, bound to the case's own address, and (a question)
  with every linked question approved and open, (a staff reply) human-approved with its draft, (a welcome) the system's.
  Otherwise empty, which `qualify` refuses.
- `outbound`: each equivalent attempt `{case, kind, message, status, own}`, plus a credential record for every delivery
  the case's own events record (`provisioning_welcome_password_sent`, `provisioning_setup_invited`), never collapsed, so a
  second delivery is a second record. A delivery that cannot be tied to its setup is a record with an empty `setup`.
- `smtp`: the equivalent attempts the server accepted (`accepted`, `accepted_by_server` or an acceptance time), and the
  credential deliveries (their events are written only after the send was accepted).
- `sent`: the equivalent attempts whose message is in the Sent listing, and every Sent entry to one of the case's
  addresses that no attempt found for the case accounts for (`unmatched_sent`). Absence from the listing is never read as
  "not sent", and a Sent entry V2 cannot place holds every effect.
- `filing`: the equivalent attempts with a filed-copy state other than `none` (`pending`, `filed`, `failed`). A failed
  filing never authorizes a resend: it is a record, and a record holds.
- `uncertain`: equivalent attempts left `sending`, `unknown` or `transport_blocked` (an `unknown` attempt of a message that
  admissible provider evidence settled, `accepted_by_evidence`, is an acceptance and reads as `smtp`), mail that cannot be
  placed, and the credential series the delivery guard counts (see below).
- `suppression`: the case is withdrawn or has a withdrawal request open or used (every effect); and, for every effect but a
  staff service reply (whose answer is to that very message), mail from the person that nobody has dealt with (the case's
  own, a reply to its approved message, or from one of its addresses; received, awaiting processing or an exception;
  excluding only our own copies and automatic mail, the rule of `onboarding_nda.protected` and
  `onboarding_continuation._held`), or a question with a reply pending or partly answered. An erased subject is refused
  (`subject_erased`) as the identity producer refuses it, never attested.

Credential history is classified by `provisioning.credential_history`, the one pure function over plain rows that
`delivery_history_problem` runs too, so the two cannot drift: a series is unresolved when it ever held a token, was cancelled
after a set attempt, went past `invitation_pending` with no delivery event of its own, or was superseded for any reason but one
known to precede SMTP (`_supersede_and_reopen` moves a possibly delivered series to `superseded` without a delivery event); a
link series the guard lets a supervised reissue follow (an unopened expiry, a lost reveal, an unopenable sealed password) is
not. The one read of `applications_applicationevent.data` this needs is recorded in workflow migration 0013.

One failed statement refuses only its own request: each request is derived inside a savepoint of the pass's one repeatable
read transaction, so the next request is derived on the same snapshot and the failed one is refused with no pin.

Wherever the stored state is ambiguous the capture holds: an unclassifiable mail, an unplaceable delivery, an unplaceable
Sent entry and every non-`active` or mismatched frozen message produce a record or no frozen record, and `qualify`
refuses either. Nothing here resolves or clears anything.

The supplier input, `sent_listing.json`, in `config["inputs"]`, owned by the supplier (`config["inputs_uid"]`, a third
identity beside the producer and the publisher), complete for the service mailbox's Sent folder as of `observed_at`:

    {"version": 1, "kind": "sent_listing", "canary": <CANARY_DIGEST>, "message_canary": <MESSAGE_CANARY_DIGEST>,
     "observed_at": <unix seconds>, "complete": true, "count": <n>,
     "entries": [{"message": <64 hex>, "recipient": <64 hex>, "date": <unix seconds>}]}

The listing is every mail in the Sent folder, none left out, and covers the To header only (a Cc or Bcc recipient is not
listed, so mail copied to the person is not seen here). The file is at most 8 MiB (`workflow.onboarding_capture.INPUT_LIMIT`);
a larger one is refused, never truncated. An entry is one (message, recipient) pair: `message` is `message_digest` of the
Message-ID header, `recipient` is `address_digest` of one address of the To header
(`workflow.onboarding_identity_capture.address_digest`, the digest of the identity key), and `date` is the server's internal
date, not after `observed_at`. A mail with no Message-ID header, or one `message_key` cannot read, is still listed, with
`message` = `receipts.digest(["unkeyed", <a value the supplier defines, stable for that entry>])`; no record of ours can
match it, so it holds as `unmatched_sent`. A repeated pair is one pair (the later date stands), not a refusal; a Sent entry
is accounted for by an attempt only with the same message and the same recipient digest. Two canaries prove the
supplier's normalization before any record is read: `canary` (the identity producer's: NFKC, case folding and IDNA of one
fixed address) and `message_canary`, the digest of the key of one fixed Message-ID,

    CANARY_MESSAGE_ID = "  <Canary.Msg+1.Id@Example.TEST>  "     (surrounding whitespace, angle brackets, mixed case)
    key               = "Canary.Msg+1.Id@Example.TEST"           (whitespace and one pair of brackets removed, case kept)
    MESSAGE_CANARY_DIGEST = 1045dc491ad73df88f965695eee3fa4882646ab6532a72da84376011db25048e   (frozen by a test)

A document whose canary differs was digested another way and is refused (`input_malformed`); neither canary proves each
record. `message_key` is exactly what the supplier applies to the header and what this module applies to a stored message
id, once, so a key is never normalized twice.

Freshness: `SENT_MAX_AGE` is 180 seconds, the pin's own life (`workflow.onboarding_capture.LIFE`) and the provider proof's
bound. A pin rests on the listing for as long as the pin lives, and never past `observed_at + max age`, so a send made
after the listing can be unseen for at most the pin's own life; an older listing could not support a pin of that life. The
V2 side has no such window: an attempt is recorded before the SMTP exchange. A configured bound may only tighten it
(`sent_max_age_seconds`, an integer above zero and no larger than the default).
"""

import logging
import re
import uuid
from functools import reduce
from operator import or_

from django.core.exceptions import (
    MultipleObjectsReturned,
    ObjectDoesNotExist,
    ValidationError,
)
from django.db import DatabaseError, transaction
from django.db.models import BooleanField, Case, Q, Value, When

from applications.identity import email_key
from applications.models import TERMINAL_STAGES, Application, ApplicationEvent
from correspondence.models import (
    AddressChange,
    ApprovedMessage,
    ApprovedMessageQuestion,
    InboundMessage,
    OutboundMessage,
    Question,
)
from provisioning import credential_history as history
from provisioning.models import (
    CredentialSetup,
    WithdrawalConfirmation,
)

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources
from .onboarding_capture import Derived, Refusal, read_input, require_fresh
from .onboarding_identity_capture import CANARY_DIGEST, address_digest

logger = logging.getLogger(__name__)

DATASET = "correspondence-projection-1"
SENT_FILE = "sent_listing.json"
SENT_MAX_AGE = 180
MAX_ROWS = 500  # outbound attempts examined for one case and its addresses; more is refused, never truncated
# The one list of what the projection reads. Workflow migration 0013's COLUMNS is the grant, and a test holds the two equal.
READS = {
    "applications_application": ("email_key", "id", "public_ref", "stage"),
    "applications_applicationevent": (
        "actor_ref",
        "actor_type",
        "application_id",
        "data",
        "kind",
    ),
    "correspondence_addresschange": ("application_id", "new_address"),
    "correspondence_approvedmessage": (
        "application_id",
        "authority",
        "content_sha256",
        "disposition",
        "id",
        "kind",
        "recipient",
        "send_ref",
        "staff_draft_id",
    ),
    "correspondence_approvedmessagequestion": (
        "approved_message_id",
        "purpose",
        "question_id",
    ),
    "correspondence_inboundmessage": (
        "application_id",
        "approved_message_id",
        "classification",
        "from_normalized",
        "status",
    ),
    "correspondence_outboundmessage": (
        "application_id",
        "approved_message_id",
        "filed_copy_state",
        "message_id",
        "pending_action_id",
        "recipient",
        "rendered_sha256",
        "server_accepted_at",
        "status",
    ),
    "correspondence_question": (
        "application_id",
        "approval_state",
        "id",
        "round",
        "status",
    ),
    "provisioning_credentialsetup": (
        "mode",
        "public_id",
        "request_id",
        "revealed_at",
        "series",
        "set_attempts",
        "state",
        "token_sha256",
    ),
    "provisioning_provisioningrequest": ("application_id", "id", "public_id"),
    "provisioning_withdrawalconfirmation": ("application_id", "state"),
    "workflow_pendingaction": ("id", "kind"),
}

# The purposes of mail, as `purpose` places an attempt. `ending` and `unclassified` are held for every effect.
VERIFICATION, RECEIPT, QUESTION, SIGNING, CREDENTIAL, WELCOME, STAFF = (
    "verification",
    "receipt",
    "question",
    "signing_link",
    "credential",
    "welcome",
    "staff_message",
)
ENDING, LAPSE, ONGOING, UNCLASSIFIED = "ending", "lapse_note", "ongoing", "unclassified"
AFTER_SIGNING = frozenset({CREDENTIAL, WELCOME})
AFTER_QUESTION = AFTER_SIGNING | {SIGNING}
AFTER_RECEIPT = AFTER_QUESTION | {QUESTION}
# Per effect: the purposes whose earlier existence means the obligation was met or passed. Every discovered effect is here
# except `send_signing_link` (see the module docstring); a test holds the two sets together.
PASSED = {
    # A receipt is sent before the verification link by design, so it is the ordinary history of a verification.
    sources.VERIFY: AFTER_RECEIPT | {VERIFICATION},
    sources.RECEIPT: AFTER_RECEIPT | {RECEIPT},
    sources.QUESTION: AFTER_RECEIPT,
    sources.NDA: AFTER_QUESTION,
    "create_agreement": AFTER_SIGNING,
    "distribute_agreement": AFTER_SIGNING,
    sources.EVIDENCE: AFTER_QUESTION,
    sources.ASSESS: AFTER_QUESTION,
    sources.ROUTINE: AFTER_QUESTION,
    **dict.fromkeys(sources.COORDINATOR, AFTER_QUESTION),
    sources.ADVANCE: AFTER_SIGNING,
    sources.COUNTERSIGN: AFTER_SIGNING,
    sources.RELEASE: AFTER_SIGNING,
    sources.CREATE: AFTER_SIGNING,
    **dict.fromkeys(sources.CREDENTIALS, AFTER_SIGNING),
    sources.ACTIVATE: AFTER_SIGNING,
    sources.WELCOME: AFTER_SIGNING,
    sources.SERVICE_REPLY: AFTER_QUESTION,
}
# The effects whose own frozen approved message the capture binds, by the kind of that message.
FROZEN_KIND = {
    sources.QUESTION: ("question", "question"),
    sources.SERVICE_REPLY: ("staff_message", "staff_message"),
    sources.WELCOME: ("welcome", "welcome"),
}
NOT_DERIVED = frozenset({"send_signing_link"})
# The ledger kind that sent an attempt, and for a message kind the approved message's kind, give the attempt's purpose.
PURPOSE = {
    "send_verification": VERIFICATION,
    "send_receipt": RECEIPT,
    "send_signing_link": SIGNING,
}
BY_MESSAGE_KIND = {
    ("send_message", "question"): QUESTION,
    ("send_message", "welcome"): WELCOME,
    ("send_message", "decline"): ENDING,
    ("send_message", "lapse_note"): LAPSE,
    ("send_message", "reminder"): ONGOING,
    ("send_message", "hold_notice"): ONGOING,
    ("send_message", "agent_answer"): ONGOING,
    ("send_staff_message", "staff_message"): STAFF,
}
ACCEPTED = ("accepted", "accepted_by_server")
EVIDENCE_ACCEPTED = "accepted_by_evidence"  # an approved message's disposition once admissible provider evidence settled it
REPLY_STATUSES = ("received", "awaiting_processing", "exception")
NOT_A_REPLY = ("own_copy", "automatic")
UNCERTAIN_ATTEMPT = ("sending", "unknown", "transport_blocked")
DELIVERY_EVENTS = (history.SENT, history.INVITED)
UNCERTAIN_SETUP = (
    "invitation_sending",
    "invitation_uncertain",
    "set_pending",
    "set_uncertain",
)
OWED_REPLY = ("reply_pending", "partially_answered")
OPEN_WITHDRAWAL = ("pending", "sent", "used", "uncertain")
# Bumped whenever a rule below changes what a capture says, so a pin from before the change is never accepted after it.
RULES = 4
QUERY_SHA256 = receipts.digest(
    {
        "dataset": DATASET,
        "reads": READS,
        "rules": RULES,
        "passed": {effect: sorted(purposes) for effect, purposes in PASSED.items()},
    }
)

CANARY_MESSAGE_ID = "  <Canary.Msg+1.Id@Example.TEST>  "


def message_key(value):
    """The key of one Message-ID header value: surrounding whitespace and one pair of angle brackets removed, the case
    kept (a Message-ID is compared exactly). Raises ValueError for anything that is not one. A key contains no bracket and
    no whitespace, so this is idempotent; it is still applied once, to the header."""
    if not isinstance(value, str):
        raise ValueError("not a message id")
    text = value.strip()
    if text.startswith("<") and text.endswith(">"):
        text = text[1:-1]
    if not re.fullmatch(r"[\x21-\x3b\x3d\x3f-\x7e]{1,998}", text):
        raise ValueError("not a message id")
    return text


def message_digest(value):
    """The digest a supplier's file carries for a Message-ID header: the digest of its key, never the id."""
    return receipts.digest(message_key(value))


MESSAGE_CANARY_DIGEST = message_digest(CANARY_MESSAGE_ID)


def _message(value):
    """The digest of a stored message id; one that is not a message id is digested as stored, never dropped."""
    try:
        return message_digest(value)
    except ValueError:
        return receipts.digest(["unkeyed", str(value)])


def _address(value):
    try:
        return address_digest(value)
    except ValueError, AttributeError:
        return receipts.digest(["unkeyed", str(value)])


def _limit(config, name, default):
    """A freshness bound: the default, or a configured one that can only tighten it."""
    value = config.get(name, default)
    sources.require(type(value) is int and 0 < value <= default)
    return value


def _sent(config, now):
    """The supplier's Sent listing, checked once: entries by recipient digest, and the time its pin may rest on."""
    doc = read_input(config, SENT_FILE)
    try:
        sources.require(
            isinstance(doc, dict)
            and set(doc)
            == {
                "version",
                "kind",
                "canary",
                "message_canary",
                "observed_at",
                "complete",
                "count",
                "entries",
            }
            and doc["version"] == 1
            and doc["kind"] == "sent_listing"
            and doc["canary"] == CANARY_DIGEST
            and doc["message_canary"] == MESSAGE_CANARY_DIGEST
            and doc["complete"] is True
            and isinstance(doc["entries"], list)
            and type(doc["count"]) is int
            and doc["count"] == len(doc["entries"])
            and type(doc["observed_at"]) is int
        )
        pairs = {}
        for entry in doc["entries"]:
            sources.require(
                isinstance(entry, dict)
                and set(entry) == {"message", "recipient", "date"}
                and sources.hex_digest(entry["message"])
                and sources.hex_digest(entry["recipient"])
                and type(entry["date"]) is int
                and 0 < entry["date"] <= doc["observed_at"]
            )
            # One mail copied to the same address twice (a repeated Sent entry) is one pair: the later date stands, so a
            # listing never refuses for listing a mail twice, and never reports it twice.
            pair = (entry["message"], entry["recipient"])
            if pair not in pairs or entry["date"] > pairs[pair]["date"]:
                pairs[pair] = {
                    "message": entry["message"],
                    "recipient": entry["recipient"],
                    "date": entry["date"],
                }
        by_recipient = {}
        for pair in sorted(pairs):
            by_recipient.setdefault(pair[1], []).append(pairs[pair])
    except ValueError:
        raise Refusal("input_malformed") from None
    max_age = _limit(config, "sent_max_age_seconds", SENT_MAX_AGE)
    require_fresh(doc["observed_at"], now, max_age)
    return by_recipient, doc["observed_at"] + max_age


def purpose(pending_kind, message_kind):
    """The purpose of one attempt, from the ledger kind that sent it and (for a message) its approved message's kind."""
    if pending_kind in PURPOSE:
        return PURPOSE[pending_kind]
    return BY_MESSAGE_KIND.get((pending_kind, message_kind), UNCLASSIFIED)


def _ordered(rows):
    """Deterministic and never collapsed: two identical records are two records (a credential delivered twice)."""
    return sorted(rows, key=receipts.digest)


class CorrespondenceDeriver:
    source = "correspondence"
    dataset = DATASET
    query_sha256 = QUERY_SHA256

    def check_config(self, config):
        """The bound is checked with the rest of the configuration, before anything is read."""
        _limit(config, "sent_max_age_seconds", SENT_MAX_AGE)

    def prepare(self, config, now):
        by_recipient, until = _sent(config, now)
        return {"sent": by_recipient, "until": until}

    def derive(self, state, request, now):
        try:
            # A savepoint inside the pass's one REPEATABLE READ transaction: a statement that fails (a timeout, a lock)
            # rolls back to it, so the next request is derived on the same snapshot and only this one is refused.
            with transaction.atomic():
                return self._derive(state, request)
        except (
            DatabaseError,
            ObjectDoesNotExist,
            MultipleObjectsReturned,
            ValidationError,
        ) as exc:
            # A fixed class name only: never the case, the address or the query.
            logger.info("correspondence capture refused: %s", type(exc).__name__)
            raise Refusal("not_derivable") from None

    def _derive(self, state, request):
        effect, case = request["effect"], request["case"]
        if effect in NOT_DERIVED or effect not in PASSED:
            raise Refusal("not_derivable")
        try:
            public_ref = uuid.UUID(case)
        except ValueError, AttributeError, TypeError:
            raise Refusal("subject_unknown") from None
        app = (
            Application.objects.filter(public_ref=public_ref)
            .values("id", "email_key", "stage")
            .first()
        )
        if app is None:
            raise Refusal("subject_unknown")
        key = app["email_key"]
        if key.startswith("erased:"):
            raise Refusal("subject_erased")
        if "@" not in key:
            raise Refusal("subject_key_invalid")
        identities = receipts.digest(sorted({key}))
        if identities != request["identities"]:
            raise Refusal("identity_mismatch")

        # The stored key as it is; an address change is digested as typed (the supplier's own rule), as the identity
        # producer does. Every address the case holds is searched.
        typed = {key}
        keys = {key}
        digests = {receipts.digest(key)}
        for new_address in AddressChange.objects.filter(
            application_id=app["id"]
        ).values_list("new_address", flat=True):
            typed.add(new_address)
            digests.add(_address(new_address))
            try:
                keys.add(email_key(new_address))
            except ValueError, AttributeError:
                pass  # a reply's sender is stored as a key, so an address with no key matches none; its digest still searches

        frozen, message = self._frozen(app, key, request)
        attempts = self._attempts(app["id"], typed, keys, digests, frozen=message)
        # A Sent entry is accounted for by a (message, recipient) pair, never by the message alone: the same mail copied to
        # another of the person's addresses is a send nothing recorded.
        # An attempt whose stored id is not a message id (blank, or text the supplier cannot key) is digested by the unkeyed
        # fallback and accounts for no Sent entry: a blank id must never match a supplier entry that has none.
        accounted = {(a["message"], a["recipient"]) for a in attempts if a["keyed"]}
        wanted = PASSED[effect] | {UNCLASSIFIED}
        # A lapsed case, and one that went on to a terminal stage (`close_inactive` moves lapsed to closed), is not reopened.
        not_reopened = app["stage"] == "lapsed" or app["stage"] in TERMINAL_STAGES
        # A closing notice is the case's own history; another case's is for the guard's prior-participation check, and is
        # not an equivalent of this obligation. A decline is permanent. A lapse note holds while the case is lapsed or terminal:
        # a reply or a signature reopens it by design (correspondence.lapse, agreements.completion), so its later work
        # is not an equivalent of the notice.
        equivalent = [
            a
            for a in attempts
            if a["purpose"] in wanted
            or a["same"]
            or (a["purpose"] == ENDING and a["own"])
            or (a["purpose"] == LAPSE and a["own"] and not_reopened)
        ]
        # Every `PASSED` set holds the credential purpose, so every effect is asked about the case's credential history.
        delivered, uncertain_credentials = self._credentials(case, app["id"])

        def row(attempt, **extra):
            return {
                "case": case,
                "kind": attempt["purpose"],
                "message": attempt["message"],
                "own": attempt["own"],
                **extra,
            }

        sent = []
        for attempt in equivalent:
            for entry in state["sent"].get(attempt["recipient"], ()):
                if attempt["keyed"] and entry["message"] == attempt["message"]:
                    sent.append(row(attempt, date=entry["date"]))
        for digest in sorted(digests):
            for entry in state["sent"].get(digest, ()):
                if (entry["message"], digest) not in accounted:
                    sent.append(
                        {
                            "case": case,
                            "kind": "unmatched_sent",
                            "message": entry["message"],
                            "own": False,
                            "date": entry["date"],
                        }
                    )
        return Derived(
            identities=identities,
            lives_until=state["until"],
            streams={
                "frozen": frozen,
                "outbound": _ordered(
                    [row(a, status=a["status"]) for a in equivalent] + delivered
                ),
                "smtp": _ordered(
                    [row(a) for a in equivalent if a["accepted"]] + delivered
                ),
                "sent": _ordered(sent),
                "filing": _ordered(
                    [row(a, state=a["filing"]) for a in equivalent if a["filing"]]
                ),
                "uncertain": _ordered(
                    [
                        row(a, status=a["status"])
                        for a in equivalent
                        if a["uncertain"] or a["purpose"] == UNCLASSIFIED
                    ]
                    + uncertain_credentials
                ),
                "suppression": _ordered(self._suppression(case, app, keys, effect)),
            },
        )

    def _frozen(self, app, key, request):
        """`(frozen records, the approved message the input names or None)` for an effect that binds one."""
        spec = FROZEN_KIND.get(request["effect"])
        if spec is None:
            return [], None
        kind, label = spec
        try:
            send_ref = uuid.UUID(str(request["input"]))
        except ValueError:
            return [], None
        message = (
            ApprovedMessage.objects.filter(application_id=app["id"], send_ref=send_ref)
            .values(
                "id",
                "kind",
                "authority",
                "staff_draft_id",
                "content_sha256",
                "disposition",
                "recipient",
            )
            .first()
        )
        if message is None:
            return [], None
        if message["kind"] != kind:
            return [], message
        try:
            to_the_case = email_key(message["recipient"]) == key
        except ValueError:
            to_the_case = False
        if not to_the_case:
            # A message frozen for another address is not this case's obligation, and is not attested as one.
            raise Refusal("identity_mismatch")
        live = message["disposition"] == ApprovedMessage.Disposition.ACTIVE
        if kind == "staff_message":
            live = live and (
                message["authority"] == "staff"
                and message["staff_draft_id"] is not None
            )
        elif kind == "welcome":
            live = live and message["authority"] == "system_policy"
        elif kind == "question":
            links = list(
                ApprovedMessageQuestion.objects.filter(
                    approved_message_id=message["id"]
                ).values_list(
                    "purpose",
                    "question__approval_state",
                    "question__status",
                    "question__application_id",
                    "question__round",
                )
            )
            live = live and bool(links)
            for purpose_, approval, status, owner, number in links:
                live = live and (
                    purpose_ == "initial"
                    and approval == "approved"
                    and status == "open"
                    and owner == app["id"]
                    and number == 1
                )
        if not live:
            return [], message
        return [
            {
                "case": request["case"],
                "input": request["input"],
                "content": message["content_sha256"],
                "kind": label,
            }
        ], message

    def _attempts(self, app_id, typed, keys, digests, *, frozen):
        """Every attempt to the case or to any of its addresses, from any application, placed by purpose.

        Found two ways, together and never one instead of the other: by case (this one, every other whose stored intake key
        is one of the keys, every one that asked to change to one of the typed addresses: an indexed lookup) and by
        recipient (any attempt addressed to one of the typed addresses, whatever case sent it). The second covers a case
        that holds neither the person's key nor an address change to it yet wrote to them, which the Sent listing cannot
        catch (that mail is accounted under the other case's own record). The recipient scan is bounded by the table and
        runs inside the request's savepoint; an attempt of another case that is not to one of this person's addresses is
        dropped below."""
        cases = {app_id}
        cases |= set(
            Application.objects.filter(email_key__in=sorted(keys)).values_list(
                "id", flat=True
            )
        )
        changed = reduce(or_, (Q(new_address__iexact=a) for a in sorted(typed)))
        cases |= set(
            AddressChange.objects.filter(changed).values_list(
                "application_id", flat=True
            )
        )
        match = Q(application_id__in=sorted(cases))
        for address in sorted(typed):
            match |= Q(recipient__iexact=address)
        found = list(
            OutboundMessage.objects.filter(match).values_list(
                "application_id",
                "recipient",
                "message_id",
                "status",
                "server_accepted_at",
                "filed_copy_state",
                "rendered_sha256",
                "pending_action__kind",
                "approved_message_id",
                "approved_message__kind",
                "approved_message__content_sha256",
                "approved_message__disposition",
            )[: MAX_ROWS + 1]
        )
        if len(found) > MAX_ROWS:
            raise Refusal("capture_too_large")
        attempts = []
        for (
            owner,
            recipient,
            message_id,
            status,
            accepted_at,
            filing,
            rendered,
            pending_kind,
            approved_id,
            approved_kind,
            approved_content,
            disposition,
        ) in found:
            to = _address(recipient)
            own = owner == app_id
            if not own and to not in digests:
                continue  # matched case-insensitively but is not one of this person's addresses
            same = frozen is not None and (
                approved_id == frozen["id"]
                or (
                    bool(frozen["content_sha256"])
                    and frozen["content_sha256"] in (approved_content, rendered)
                )
            )
            # Admissible provider evidence settles the message as accepted and leaves its attempts `unknown` (it shows the
            # message was accepted, not which attempt): such an attempt is an acceptance, not an unresolved send.
            try:
                message_key(message_id)
                keyed = True
            except ValueError:
                keyed = False
            settled = status == "unknown" and disposition == EVIDENCE_ACCEPTED
            attempts.append(
                {
                    "recipient": to,
                    "message": _message(message_id),
                    "keyed": keyed,
                    "status": status,
                    "uncertain": status in UNCERTAIN_ATTEMPT and not settled,
                    "accepted": status in ACCEPTED
                    or accepted_at is not None
                    or settled,
                    "filing": filing if filing not in ("", "none") else "",
                    "purpose": purpose(pending_kind, approved_kind),
                    "own": own,
                    "same": same,
                }
            )
        return attempts

    def _credentials(self, case, app_id):
        """`(delivered, uncertain)` credential records of the case's own requests.

        The classification is `provisioning.credential_history`, the code `delivery_history_problem` itself runs, over this
        case's rows, so the capture and the delivery guard cannot disagree about which series reached the member:

        - `delivered`: one record for each delivery event (`provisioning_welcome_password_sent`, `provisioning_setup_invited`)
          and never collapsed, so a second delivery is a second record; except the sent event of a link series the guard
          itself lets a supervised reissue follow (an unopened expiry, a lost reveal, an unopenable sealed password);
        - `uncertain`: every series left unresolved (`invitation_sending`, `invitation_uncertain`, `set_pending`,
          `set_uncertain`), and every earlier series the guard counts that no delivery event of its own accounts for: one
          that held a token, was cancelled after a set attempt, went past `invitation_pending`, or was superseded for any
          reason but one known to precede SMTP (a superseded series moves out of `invitation_uncertain` with no delivery
          event, so without this a possibly delivered credential would read clean); a completion event no delivery event
          explains; and one record when a supersede event cannot be placed."""
        rows = [
            {
                "pk": str(public_id),
                "request": str(request),
                "series": series,
                "state": state,
                "token": token,
                "attempts": attempts,
                "mode": mode,
                "revealed": revealed is not None,
            }
            for public_id, request, series, state, token, attempts, mode, revealed in CredentialSetup.objects.filter(
                request__application_id=app_id
            )
            .annotate(
                held_token=Case(
                    When(~Q(token_sha256=""), then=Value(True)),
                    default=Value(False),
                    output_field=BooleanField(),
                )
            )
            .values_list(
                "public_id",
                "request__public_id",
                "series",
                "state",
                "held_token",
                "set_attempts",
                "mode",
                "revealed_at",
            )
        ]
        events = list(
            ApplicationEvent.objects.filter(
                application_id=app_id, kind__in=history.KINDS
            ).values_list("kind", "data", "actor_type", "actor_ref")
        )
        recoverable = history.recoverable_link_series(rows, events)
        unresolved, orphan = history.unresolved_series(rows, events, recoverable)
        by_key = {(row["request"], row["series"]): row for row in rows}
        delivered, covered, reported = [], set(), set()
        for kind, data, _, _ in events:
            if kind not in DELIVERY_EVENTS:
                continue
            if kind == history.SENT and any(
                history.about(data, r, q) for r, q in recoverable
            ):
                continue
            setup, series, ref = "", -1, None
            if isinstance(data, dict):
                if type(data.get("series")) is int:
                    series = data["series"]
                ref = (str(data.get("request")), series)
                found = by_key.get(ref)
                if found is not None:
                    setup = found["pk"]
                    covered.add(found["pk"])
            reported.add(ref)
            delivered.append(
                {"case": case, "setup": setup, "series": series, "kind": "credential"}
            )
        uncertain = []

        def record(setup, series, state):
            uncertain.append(
                {
                    "case": case,
                    "kind": "credential",
                    "setup": setup,
                    "series": series,
                    "state": state,
                }
            )

        flagged = set()
        for row in rows:
            if row["state"] in UNCERTAIN_SETUP or (
                row["pk"] in unresolved and row["pk"] not in covered
            ):
                flagged.add(row["pk"])
                record(row["pk"], row["series"], row["state"])
        for kind, data, _, _ in events:
            if kind == history.COMPLETED:
                if isinstance(data, dict) and "series" not in data:
                    # The real completion event names its request and no series (`provisioning.credentials`): it is
                    # explained by any delivery of that request.
                    request = str(data.get("request"))
                    if any(r is not None and r[0] == request for r in reported):
                        continue
                    ref = None
                else:
                    ref = (
                        (str(data.get("request")), data["series"])
                        if isinstance(data, dict) and type(data.get("series")) is int
                        else None
                    )
                found = by_key.get(ref)
                if ref not in reported and not (found and found["pk"] in flagged):
                    record(
                        found["pk"] if found else "",
                        found["series"] if found else -1,
                        "completion_without_delivery",
                    )
        if orphan:
            record("", -1, "supersede_unplaceable")
        return delivered, uncertain

    def _suppression(self, case, app, keys, effect):
        rows = []
        if app["stage"] == "withdrawn":
            rows.append({"case": case, "kind": "withdrawn", "state": "stage"})
        rows += [
            {"case": case, "kind": "withdrawal_request", "state": state}
            for state in WithdrawalConfirmation.objects.filter(
                application_id=app["id"], state__in=OPEN_WITHDRAWAL
            ).values_list("state", flat=True)
        ]
        if effect == sources.SERVICE_REPLY:
            # A staff reply is the answer to the person's message, so the message awaiting it is no reason to hold it:
            # only a withdrawal stops it (`workflow.onboarding_journey`).
            return rows
        # A response is outstanding: any mail from the person that nobody has dealt with, or a question's reply awaiting
        # (more of) an answer. This is `onboarding_nda.protected` and `onboarding_continuation._held` for mail: the case's
        # own, a reply to its approved message, or anything from one of its addresses; received, awaiting processing or
        # an exception; excluding only our own copies and automatic mail. Trust is not required: an unmatched or
        # unclassified sender is exactly what a person still has to look at.
        rows += [
            {"case": case, "kind": "reply_awaiting", "state": status}
            for status in InboundMessage.objects.filter(
                Q(application_id=app["id"])
                | Q(approved_message__application_id=app["id"])
                | (
                    Q(from_normalized__in=sorted(keys))
                    & (Q(application__isnull=True) | Q(application_id=app["id"]))
                ),
                status__in=REPLY_STATUSES,
            )
            .exclude(classification__in=NOT_A_REPLY)
            .values_list("status", flat=True)
        ]
        rows += [
            {"case": case, "kind": "question_response_outstanding", "state": status}
            for status in Question.objects.filter(
                application_id=app["id"], status__in=OWED_REPLY
            ).values_list("status", flat=True)
        ]
        return rows


DERIVER = CorrespondenceDeriver()
