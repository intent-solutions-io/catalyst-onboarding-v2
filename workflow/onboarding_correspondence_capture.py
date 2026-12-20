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
a credential or welcome by an earlier welcome or credential), and so is a closing notice (decline, lapse) to the case
itself and any mail this module cannot place (`unclassified`), for every effect. Another case's closing notice is the
guard's own prior-participation check, not an equivalent of this obligation. Earlier-stage mail is the ordinary history of the journey and is not reported
(a question's case was sent its verification). A frozen message adds its own attempts and any send of the same content.
The search is by the case and by every address the case holds (its intake key and each address it asked to change to),
across every application, because a send to the person's address from another case is the same person's history.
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
- `uncertain`: equivalent attempts left `sending`, `unknown` or `transport_blocked`, mail that cannot be placed, every
  credential series left unresolved (`invitation_sending`, `invitation_uncertain`, `set_pending`, `set_uncertain`) and
  every series past `invitation_pending` that no delivery event of its own accounts for.
- `suppression`: the case is withdrawn or has a withdrawal request open or used, a trusted reply from the applicant is
  awaiting a person, or a question has a reply pending or partly answered (a response is outstanding). An erased
  subject is refused (`subject_erased`) as the identity producer refuses it, never attested.

Wherever the stored state is ambiguous the capture holds: an unclassifiable mail, an unplaceable delivery, an unplaceable
Sent entry and every non-`active` or mismatched frozen message produce a record or no frozen record, and `qualify`
refuses either. Nothing here resolves or clears anything.

The supplier input, `sent_listing.json`, in `config["inputs"]`, owned by the supplier (`config["inputs_uid"]`, a third
identity beside the producer and the publisher), complete for the service mailbox's Sent folder as of `observed_at`:

    {"version": 1, "kind": "sent_listing", "canary": <CANARY_DIGEST>, "message_canary": <MESSAGE_CANARY_DIGEST>,
     "observed_at": <unix seconds>, "complete": true, "count": <n>,
     "entries": [{"message": <64 hex>, "recipient": <64 hex>, "date": <unix seconds>}]}

An entry is one (message, recipient) pair: `message` is `message_digest` of the Message-ID header, `recipient` is
`address_digest` of one address of the To header (`workflow.onboarding_identity_capture.address_digest`, the digest of the
identity key), and `date` is the server's internal date, not after `observed_at`. Pairs are unique. Two canaries prove the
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

from django.core.exceptions import (
    MultipleObjectsReturned,
    ObjectDoesNotExist,
    ValidationError,
)
from django.db import DatabaseError
from django.db.models import Q

from applications.identity import email_key
from applications.models import Application, ApplicationEvent
from correspondence.models import (
    AddressChange,
    ApprovedMessage,
    ApprovedMessageQuestion,
    InboundMessage,
    OutboundMessage,
    Question,
)
from provisioning.models import (
    CredentialSetup,
    ProvisioningRequest,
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
    "applications_applicationevent": ("application_id", "data", "kind"),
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
        "classification",
        "status",
        "trust_decision",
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
    "provisioning_credentialsetup": ("public_id", "request_id", "series", "state"),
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
ENDING, ONGOING, UNCLASSIFIED = "ending", "ongoing", "unclassified"
AFTER_SIGNING = frozenset({CREDENTIAL, WELCOME})
AFTER_QUESTION = AFTER_SIGNING | {SIGNING}
AFTER_RECEIPT = AFTER_QUESTION | {QUESTION}
# Per effect: the purposes whose earlier existence means the obligation was met or passed. Every discovered effect is here
# except `send_signing_link` (see the module docstring); a test holds the two sets together.
PASSED = {
    sources.VERIFY: AFTER_RECEIPT | {VERIFICATION, RECEIPT},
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
    ("send_message", "lapse_note"): ENDING,
    ("send_message", "reminder"): ONGOING,
    ("send_message", "hold_notice"): ONGOING,
    ("send_message", "agent_answer"): ONGOING,
    ("send_staff_message", "staff_message"): STAFF,
}
ACCEPTED = ("accepted", "accepted_by_server")
UNCERTAIN_ATTEMPT = ("sending", "unknown", "transport_blocked")
DELIVERY_EVENTS = ("provisioning_welcome_password_sent", "provisioning_setup_invited")
UNCERTAIN_SETUP = (
    "invitation_sending",
    "invitation_uncertain",
    "set_pending",
    "set_uncertain",
)
# A series in one of these states went past `invitation_pending`, so a credential may have reached the member; one with no
# delivery event of its own is a delivery nothing recorded, which is held, never read as "nothing was sent".
MAY_HAVE_REACHED = (
    "invitation_sending",
    "invited",
    "invitation_uncertain",
    "presented",
    "set_pending",
    "completed",
    "set_uncertain",
)
OWED_REPLY = ("reply_pending", "partially_answered")
OPEN_WITHDRAWAL = ("pending", "sent", "used", "uncertain")
# Bumped whenever a rule below changes what a capture says, so a pin from before the change is never accepted after it.
RULES = 1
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
        by_recipient, pairs = {}, set()
        for entry in doc["entries"]:
            sources.require(
                isinstance(entry, dict)
                and set(entry) == {"message", "recipient", "date"}
                and sources.hex_digest(entry["message"])
                and sources.hex_digest(entry["recipient"])
                and type(entry["date"]) is int
                and 0 < entry["date"] <= doc["observed_at"]
                and (entry["message"], entry["recipient"]) not in pairs
            )
            pairs.add((entry["message"], entry["recipient"]))
            by_recipient.setdefault(entry["recipient"], []).append(entry)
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
        digests = {receipts.digest(key)}
        for new_address in AddressChange.objects.filter(
            application_id=app["id"]
        ).values_list("new_address", flat=True):
            typed.add(new_address)
            digests.add(_address(new_address))

        frozen, message = self._frozen(app, key, request)
        attempts = self._attempts(app["id"], typed, digests, frozen=message)
        accounted = {a["message"] for a in attempts}
        wanted = PASSED[effect] | {UNCLASSIFIED}
        # A closing notice (decline, lapse) is the case's own history; another case's is for the guard's prior-participation
        # check, and is not an equivalent of this obligation.
        equivalent = [
            a
            for a in attempts
            if a["purpose"] in wanted
            or a["same"]
            or (a["purpose"] == ENDING and a["own"])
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
                if entry["message"] == attempt["message"]:
                    sent.append(row(attempt, date=entry["date"]))
        for digest in sorted(digests):
            for entry in state["sent"].get(digest, ()):
                if entry["message"] not in accounted:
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
                        if a["status"] in UNCERTAIN_ATTEMPT
                        or a["purpose"] == UNCLASSIFIED
                    ]
                    + uncertain_credentials
                ),
                "suppression": _ordered(self._suppression(case, app)),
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

    def _attempts(self, app_id, typed, digests, *, frozen):
        """Every attempt to the case or to any of its addresses, from any application, placed by purpose."""
        match = Q(application_id=app_id)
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
            attempts.append(
                {
                    "recipient": to,
                    "message": _message(message_id),
                    "status": status,
                    "accepted": status in ACCEPTED or accepted_at is not None,
                    "filing": filing if filing not in ("", "none") else "",
                    "purpose": purpose(pending_kind, approved_kind),
                    "own": own,
                    "same": same,
                }
            )
        return attempts

    def _credentials(self, case, app_id):
        """`(delivered, uncertain)` credential records of the case's own requests: one delivered record for each delivery
        event (never collapsed), and an uncertain record for each series that may have reached the member without an
        event saying so, or whose delivery was left unresolved."""
        requests = dict(
            ProvisioningRequest.objects.filter(application_id=app_id).values_list(
                "public_id", "id"
            )
        )
        setups = {
            (request, series): (public_id, state)
            for public_id, request, series, state in CredentialSetup.objects.filter(
                request_id__in=list(requests.values())
            ).values_list("public_id", "request_id", "series", "state")
        }
        by_ref = {str(public): pk for public, pk in requests.items()}
        delivered, covered = [], set()
        for _, data in ApplicationEvent.objects.filter(
            application_id=app_id, kind__in=DELIVERY_EVENTS
        ).values_list("kind", "data"):
            setup, series = "", -1
            if isinstance(data, dict):
                if type(data.get("series")) is int:
                    series = data["series"]
                found = setups.get((by_ref.get(str(data.get("request"))), series))
                if found is not None:
                    setup = str(found[0])
                    covered.add((by_ref[str(data["request"])], series))
            delivered.append(
                {"case": case, "setup": setup, "series": series, "kind": "credential"}
            )
        uncertain = [
            {
                "case": case,
                "kind": "credential",
                "setup": str(public_id),
                "series": series,
                "state": state,
            }
            for (request, series), (public_id, state) in setups.items()
            if state in UNCERTAIN_SETUP
            or (state in MAY_HAVE_REACHED and (request, series) not in covered)
        ]
        return delivered, uncertain

    def _suppression(self, case, app):
        rows = []
        if app["stage"] == "withdrawn":
            rows.append({"case": case, "kind": "withdrawn", "state": "stage"})
        rows += [
            {"case": case, "kind": "withdrawal_request", "state": state}
            for state in WithdrawalConfirmation.objects.filter(
                application_id=app["id"], state__in=OPEN_WITHDRAWAL
            ).values_list("state", flat=True)
        ]
        # A response is outstanding: a trusted human reply awaits a person, or a question's reply awaits (more of) an answer.
        rows += [
            {"case": case, "kind": "reply_awaiting", "state": status}
            for status in InboundMessage.objects.filter(
                application_id=app["id"],
                status__in=("received", "awaiting_processing"),
                classification="human",
                trust_decision__in=("trusted", "staff_associated"),
            ).values_list("status", flat=True)
        ]
        rows += [
            {"case": case, "kind": "question_response_outstanding", "state": status}
            for status in Question.objects.filter(
                application_id=app["id"], status__in=OWED_REPLY
            ).values_list("status", flat=True)
        ]
        return rows


DERIVER = CorrespondenceDeriver()
