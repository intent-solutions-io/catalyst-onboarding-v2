"""Reply processing and staff resolution (016 section 4 D and C4, F; P2 task 2B.3; owner decisions D-27, D-28,
D-30, D-31). Synthetic only; no model call anywhere in P2.

- `ProcessReply` (`process_reply`, automated, so a pause holds it; internal and idempotent, D-27):
  D1, deterministic classification. A bounce for our message and the verified recipient: a hard bounce
  (5.x.x) pauses automation and opens `hard_bounce`; a soft bounce is recorded only; anything else is recorded
  with no effect. An automatic message is `automated_reply`, satisfies nothing, never suppresses or pauses on
  its own, and counts toward the loop threshold, which pauses automation and opens `loop_threshold`.
  D2, a person's trusted reply: one held `interpret_reply` per pending question (never claimed; P3 owns the
  interpreter) and `reply_needs_review` for staff.
- `confirm_question_outcome` (D3) and `close_reply_without_outcome` (D4): staff decide. Being trusted never
  satisfies a question; below activation level 2 only staff do (the 9kg.99 entry below is the one exception),
  and P2 changes no application stage (ADR-13).
- 9kg.99 (owner decision 2026-12-01, 037): at reply-interpretation activation level 2 the reply policy applies a
  completed reading through the same D3 effects (`_apply_outcomes`), under its own actor, only when every pending
  question is `satisfied`, nothing is flagged, the reply is `trusted` by rule (never `staff_associated`) and the
  routine-advance side's gate (`CATALYST_REPLY_APPLY_GATE`) says the case may continue without a person. Every other
  reading stays advice for staff, exactly as at level 1.
- `resolve_exception` (C4, F): one allow-list of resolution codes per reason, under the permission the reason
  needs. Associating a message links it to an application and nothing more: it never changes the verified
  identity, the recipient, adopted evidence or the stage. Every resolution writes the immutable record, with
  or without an application.
"""

import hashlib
import logging
import re
from uuid import UUID
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Protocol

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import BooleanField, ExpressionWrapper, F, Q
from django.db.models.functions import Least, Lower, Now
from django.utils.module_loading import import_string

from applications.identity import email_key
from applications.models import (
    TERMINAL_STAGES,
    Application,
    ApplicationEvent,
    MemberAgreementOnFile,
)
from config import authority
from firstgen.models import ImportedCase
from workflow import journal, ledger, provider_retry
from workflow.keeper import LeaseKeeper
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_guard import (
    PRIOR_PARTICIPATION,
    REPEAT_CONFIRMED,
    earlier_journey,
    unreconciled_repeat,
)

from . import association
from .inbound import (
    ANSWERABLE,
    PROCESS_REPLY,
    admit_trusted_reply,
    queue_processing,
    refresh_question_status,
)
from .models import (
    AddressChange,
    AddressRetention,
    AgentReply,
    InboundMessage,
    OutboundMessage,
    Question,
    QuestionReplyLink,
    ReplyInterpretation,
    StaffItem,
)
from .questions import answers_settled
from .common import Refused, actor_ref, require
from .messages import verified_address
from .scheduling import reschedule_on_resume
from .staff_items import (
    NOTE_LIMIT,
    OWNER_ACTION_REASON,
    clean_note,
    event,
    from_our_own_address,
    open_item,
    owner_action_key,
    resolve_item,
)

logger = logging.getLogger(__name__)
Status = PendingAction.Status
Inbound = InboundMessage.Status
INTERPRET_REPLY = "interpret_reply"
INTERPRET_MESSAGE = "interpret_message"  # P3 3B.3: one coalesced interpretation per reply derivative (018 5.4)
OUTCOMES = {
    "satisfied": "satisfied",
    "partial": "partial",
    "not_addressed": "not_addressed",
}
QUOTE_STRIP_VERSION = 2  # 2: a line that begins with "On" above a complete attribution is kept (bbl.25.18)
# 9kg.99: the actor recorded on everything the reply policy applies (links, the item resolution, the event).
REPLY_POLICY_VERSION = "1"
REPLY_POLICY_ACTOR = f"policy:reply_interpretation:v{REPLY_POLICY_VERSION}"
MATERIALITY_ACTOR = (
    "agent:bob:materiality"  # 039 slice F: config.authority.actor_ref("materiality")
)

# 016 F, reason-to-permission table (as amended in 2B.2 and 2B.3).
HARD_BOUNCE_REASON_MIN = 10
RESOLUTIONS = {
    # 9kg.3: a hard bounce blocks every send until a decision-maker records, with a reason, that the address may be
    # used again. It is never a routine acknowledgement. The automation pause it set is cleared separately (9kg.2).
    "hard_bounce": {"address_usable_again": "decide_uncertain_send"},
    # 9kg.2: an agreement declined, expired or cancelled at the provider set a system pause. Once the agreement side
    # is settled (reissue, cancel or stop on the agreements screen), the correspondence decision-maker records, with a
    # reason, that the cause is addressed; only then can the pause be resumed. The designated correspondence
    # decision-maker, decided by the owner (D-46); legal disputes escalate to the owner and counsel.
    "agreement_declined": {"agreement_decided": "decide_uncertain_send"},
    "agreement_expired": {"agreement_decided": "decide_uncertain_send"},
    "agreement_cancelled_at_provider": {"agreement_decided": "decide_uncertain_send"},
    "ambiguous_thread": {
        "dismiss": "resolve_identity_exception",
        "mark_spoof": "resolve_identity_exception",
    },
    "address_change_reply": {
        "dismiss": "resolve_identity_exception",
        "associate": "resolve_identity_exception",
    },
    "unmatched_review": {
        "dismiss": "resolve_exception",
        "associate": "resolve_identity_exception",
    },
    "unmatched": {
        "dismiss": "resolve_exception",
        "associate": "resolve_identity_exception",
    },
    # 9kg.106: mail from the address of exactly one open application, attached to that case for review.
    "unmatched_known_applicant": {
        "dismiss": "resolve_exception",
        "associate": "resolve_identity_exception",
    },
    "reply_unverified": {
        "associate": "resolve_identity_exception",
        "dismiss": "resolve_identity_exception",
        "mark_spoof": "resolve_identity_exception",
    },
    "reply_auth_failed": {
        "dismiss": "resolve_identity_exception",
        "mark_spoof": "resolve_identity_exception",
    },
    "sender_mismatch": {
        "mark_spoof": "resolve_identity_exception",
        "dismiss": "resolve_identity_exception",
    },
    # 039 slice G: an address change denied, contradictory or not confirmed in time; a person decides (Tier 3).
    "identity_conflict": {"acknowledge": "resolve_identity_exception"},
    # A person may say both submissions are this same case (`_confirm_same_case`); acknowledging says nothing, and
    # the case stays held as prior participation.
    "repeat_after_verification": {
        "acknowledge": "resolve_identity_exception",
        "same_case_repeat_confirmed": "resolve_identity_exception",
    },
    "repeat_after_decline": {
        "acknowledge": "resolve_identity_exception"
    },  # P3 3B.4, J-02 (P3-D-16)
    "newer_unverified_version": {"acknowledge": "resolve_identity_exception"},
    "contact_verified_existing_workflow": {"acknowledge": "resolve_identity_exception"},
    # oc4.11: the decline notice bounced permanently, so the declined applicant was not told. The decision-maker
    # records, with a note, how it was settled (told another way, or deliberately not); nothing is resent from here.
    "decline_not_notified": {"acknowledge": "decide_uncertain_send"},
    # bbl.22: the applicant was told a step was passed to the owner. Only a person records that it is done (the step
    # happens outside Catalyst and Bob cannot verify it); `resolve_item` refuses an agent actor for this reason too.
    "owner_action_promised": {"owner_action_recorded": "resolve_exception"},
    # bbl.24.5: one email delivered twice arrives as two sets of bytes. `same_message` settles the second copy once
    # `earlier_copy` finds its twin. It is never only acknowledged: that closed the item and left the copy holding the case.
    "message_id_conflict": {"same_message": "resolve_exception"},
}
# 9kg.100: how the owner-run re-check (`correspondence_retrust`) resolves a `reply_unverified` item whose reply passes
# the trust rule now in force. A system resolution like `confirmed`: deliberately not in RESOLUTIONS, so no staff
# screen offers it and no permission grants it.
RETRUSTED = "retrusted_by_rule"
RETRUST_ACTOR = "owner_command:correspondence_retrust"
# 9kg.47 review: items that are decided on the agreements screen (the decision services resolve them); the item page
# links the screen and offers no resolution of its own, so an item can never be acknowledged past its decision.
AGREEMENT_SCREEN_ITEMS = {
    "agreement_create_unknown",
    "agreement_distribute_unknown",
    "agreement_cancel_unknown",
    "agreement_orphan_watch_ended",
}  # duplicate envelopes: no screen action yet (9kg.53)
ACKNOWLEDGE_ONLY = {
    # bbl.25.31: a first-generation item with no v2 action of its own: a person settles the reply, then closes it
    "legacy_questions_waiting_existing_reply",
    "processing_error",
    "mailbox_uidvalidity_changed",
    "collector_stale",
    "filed_copy_failed",
    "inbound_oversize",
    "application_closed",
    "collector_pass_failed",
    "mailbox_history_out_of_scope",
    "loop_threshold",
    "escalate_unanswered",
    "reminder_refused",
    "reminder_failed",  # 2B.4 (escalation may also end by withdrawal)
    # bgl.7: the lapse and the signing reminder; a refused note or reminder looks again by itself
    "lapse_note_refused",
    "lapse_failed",
    "signing_reminder_unavailable",
    "signing_reminder_refused",
    "signing_reminder_failed",
    # P3 3B.1: acknowledged after staff act (a new submission with claims, or a re-fetch on /staff/p3/)
    "claims_missing",
    "adoption_changed",
    "evidence_collection_failed",
    # P3 3B.2: acknowledged by staff; also resolved by the system when a later run succeeds or staff rerun
    "assessment_failed",
    "assessment_input_changed",
    "assessment_pack_refused",
    # oc4.11: the decline notice could not be frozen (wording unavailable here, no verified address);
    # the send retries by itself and resolves the item once it is queued
    "decline_notice_refused",
    "decline_notice_member_on_file",
    # bgl.24: the still-in-review note could not be frozen (wording unavailable here, no verified address); it retries
    # by itself and resolves the item once it is queued
    "hold_notice_refused",
    # 9kg.66: the staff resend resolves it, and the sweep closes it once the applicant is verified or
    # the application closed; an acknowledgement records that staff saw it
    "verification_expired",
    # bgl.8: the service-sent link that failed, an incomplete read-back and an address-quality flag are
    # acknowledged after staff act on the agreements screen; none of them holds the sequence
    "agreement_link_send_failed",
    # bbl.26: the signer's copy that did not leave, or may not have; it holds nothing either, and a copy sent later
    # resolves it
    "signed_copy_send_failed",
    "agreement_details_readback_incomplete",
    "agreement_address_quality",
    # bgl.12: the routine-advance policy stopped (a daily cap, exhausted retries); the case is on the
    # decision screen either way, so an acknowledgement records that staff saw it
    "routine_advance_failed",
    "routine_send_cap_reached",
    "routine_request_cap_reached",
    # bgl.14: the Twenty projection's review cases, acknowledged once staff acted in Twenty or linked the
    # person (catalyst_twenty_link); the next projection reopens one whose cause remains
    "twenty_ambiguous_match",
    "twenty_person_linked_elsewhere",
    "twenty_linked_person_missing",
    "twenty_field_overwritten",
    "twenty_request_rejected",
    "twenty_projection_failed",
    # 039 slice F: the onboarding agent's Tier 3 hand-offs; the `agent_escalated` event states the facts, the policy,
    # what was attempted, the recommendation and the decision required, and a person acknowledges once they acted
    "agent_legal_interpretation",
    "agent_withdrawal",
    "agent_outside_authority",
    "agent_operational_blocker",
    # dy7.11.3: a member's password reset that needs a person; acknowledged once they helped the member
    "member_reset_needs_staff",
}
# 9kg.41 (owner decision on the PR #93 review): a suspended or capped snapshot closes only through the human-only
# decision on the decision screen (which resolves it) or a later successful run, never by an acknowledgement that would
# leave the case looking as if a run were coming.
DECISION_SCREEN_ITEMS = {
    "assessment_suspended",
    "assessment_capped",
    "sanctions_concern",
}
# 9kg.67 (029 appendix B, GAP 5): the words on each resolution button. The code stays the submitted value, the
# resolution record and the audit trail; only the button text is plain English. Every code in RESOLUTIONS and the
# acknowledgement have one (tested), and no label equals its code.
RESOLUTION_LABELS = {
    "address_usable_again": "Mark the address usable again",
    "agreement_decided": "Record that the agreement cause is settled",
    "dismiss": "Dismiss the message",
    "associate": "Link the message to the application",
    "mark_spoof": "Mark the message as spoofed",
    "acknowledge": "Acknowledge as seen",
    "owner_action_recorded": "Record that the owner's action is done",
    "same_message": "Settle as a second delivery of the same email",
    "same_case_repeat_confirmed": "Confirm both submissions are this same case",
}


# --- the typed P3 interface (016 section 1); not implemented in P2 ---------------------------------------------
#
# Unit of work: one call per message with all of its pending questions (the held `interpret_reply` actions are
# per question only for staff visibility and cancellation). Spans are half-open Unicode code-point offsets
# into the full stored derivative (`InboundMessage.derived_text`, pinned by `derived_text_sha256`), never into
# a stripped view. Approved question text is immutable (the application role cannot update it). The reply is
# untrusted data. Staff still confirm every outcome while the staff-confirmation default holds.

MAX_SPANS = 10
MAX_SPAN_CHARS = 2000
MAX_USAGE_KEYS = 16


@dataclass(frozen=True)
class Span:
    start: int
    end: int


@dataclass(frozen=True)
class QuestionRef:
    id: str
    text: str
    requires_evidence: bool = False


@dataclass(frozen=True)
class InterpretRequest:
    message_id: str
    text: str
    text_sha256: str
    derivation_version: int
    redaction_version: int
    truncated: bool
    omitted_parts: tuple
    attachments: tuple
    questions: tuple  # of QuestionRef
    quoted: tuple = ()  # Spans of quoted material (quote_strip_version), for validation
    sent_body: str = ""  # our own sent text, which a span may not cite


@dataclass(frozen=True)
class QuestionProposal:
    question_id: str
    outcome: str
    spans: tuple = ()
    note: str = ""


@dataclass(frozen=True)
class Provenance:
    prompt_pack_version: str
    prompt_pack_sha256: str
    model_id: str
    usage: dict = field(default_factory=dict)
    quote_strip_version: int = 1
    text_sha256: str = ""


@dataclass(frozen=True)
class InterpretResult:
    proposals: tuple
    provenance: Provenance


@dataclass(frozen=True)
class InterpretUnavailable:
    code: str  # a reason code: the reply goes to staff without a proposal
    retry_after: int = (
        0  # provider throttling delays the job without recording a staff-only outcome
    )
    problems: tuple = ()  # 9kg.109: why the typed answer was refused, as reason codes
    # t1x.4: a provider failure waiting can fix (429, 5xx, timeout, connection); set only by the interpreter from
    # the typed provider error, never inferred from the code's text
    retryable: bool = False


class ReplyInterpreter(Protocol):
    def interpret(
        self, request: InterpretRequest
    ) -> "InterpretResult | InterpretUnavailable": ...

    def reserved(
        self,
    ) -> None: ...  # 9kg.33: the reservation is a fact; the budget floor is journaled


OWN_LINE_MIN = 15  # a sent line or question this long, found in a reply, is our text even unquoted (3B.3 review)
_LIST_MARKER = re.compile(r"^(?:\d+[.)]|[-*])\s+")


def own_text_ranges(text: str, sent_body: str, question_texts=()) -> list[Span]:
    """Where our own words appear in a reply, quoted or not: the sent body, each of its lines of at least
    OWN_LINE_MIN characters and each question text, matched with any run of whitespace standing for any other
    (clients re-wrap). A span inside these ranges cites us, not the applicant (018 5.2, 5.4)."""
    lines = [_LIST_MARKER.sub("", line.strip()) for line in sent_body.splitlines()]
    candidates = [sent_body.strip()] + [
        line for line in lines if len(line) >= OWN_LINE_MIN
    ]
    candidates += [
        q.strip() for q in question_texts if len(q.strip()) >= OWN_LINE_MIN
    ]  # "Why?" never masks an answer
    found = set()
    for candidate in candidates:
        words = candidate.split()
        if not words:
            continue
        # Clients re-wrap, re-case and number our text: any whitespace run, any case, an optional list marker.
        pattern = re.compile(
            r"(?:\d+[.)]\s*|[-*]\s+)?" + r"\s+".join(re.escape(w) for w in words), re.I
        )
        found.update(m.span() for m in pattern.finditer(text))
    return [Span(s, e) for s, e in sorted(found)]


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def eligible(message) -> bool:
    """Only an established, human, trusted or staff-associated reply awaiting processing, with non-empty,
    untruncated, undegraded text, may be interpreted; anything else goes to staff without a call."""
    degraded = any(
        p.get("reason")
        in ("oversize", "unparseable", "mime_defects", "depth_cap", "part_cap")
        for p in (message.omitted_parts or [])
    )
    return (
        message.identity_state == "established"
        and message.classification == "human"
        and message.trust_decision
        in ("trusted", "staff_associated", association.PROVED)
        and message.status == InboundMessage.Status.AWAITING_PROCESSING
        and bool(message.derived_text.strip())
        and not message.truncated
        and not degraded
    )


def validate_proposals(
    request: InterpretRequest, proposals, stored_sha256: str, provenance=None
) -> list[str]:
    """Pure, deterministic checks a P3 result must pass before staff see it; returns problem codes. Total: a
    wrongly typed result is a problem code, never an exception. `stored_sha256` is the message's stored
    `derived_text_sha256`, so a request built from other text is refused."""
    problems = []
    if not isinstance(proposals, (list, tuple)) or not all(
        isinstance(p, QuestionProposal) for p in proposals
    ):
        return ["malformed_result"]
    for p in proposals:
        if not (
            isinstance(p.question_id, str)
            and isinstance(p.outcome, str)
            and isinstance(p.note, str)
            and isinstance(p.spans, (list, tuple))
            and all(isinstance(sp, Span) for sp in p.spans)
            and all(type(sp.start) is int and type(sp.end) is int for sp in p.spans)
        ):
            return ["malformed_result"]
    wanted = [q.id for q in request.questions]
    seen = [p.question_id for p in proposals]
    if sorted(seen) != sorted(wanted) or len(set(seen)) != len(seen):
        problems.append("questions_do_not_match")
    if not (text_sha256(request.text) == request.text_sha256 == stored_sha256):
        problems.append("text_changed")
    if provenance is not None and (
        not isinstance(provenance.usage, dict) or len(provenance.usage) > MAX_USAGE_KEYS
    ):
        problems.append("usage_unbounded")
    sent = [
        (s.start, s.end)
        for s in own_text_ranges(
            request.text, request.sent_body, [q.text for q in request.questions]
        )
    ]
    for proposal in proposals:
        if proposal.outcome not in OUTCOMES:
            problems.append("unknown_outcome")
        if len(proposal.spans) > MAX_SPANS:
            problems.append("too_many_spans")
        try:
            if (
                clean_note(proposal.note) != proposal.note.strip()
                or len(proposal.note) > NOTE_LIMIT
            ):
                problems.append("note_not_clean")
        except Refused:
            problems.append("note_not_clean")
        if proposal.outcome == "not_addressed":
            if proposal.spans:
                problems.append("not_addressed_with_spans")
            if request.truncated:
                problems.append("not_addressed_on_truncated_text")
        elif not proposal.spans:
            problems.append("outcome_without_evidence")
        for span in proposal.spans:
            if not 0 <= span.start < span.end <= len(request.text):
                problems.append("span_out_of_bounds")
            elif span.end - span.start > MAX_SPAN_CHARS:
                problems.append("span_too_long")
            elif any(q.start < span.end and span.start < q.end for q in request.quoted):
                problems.append(
                    "span_inside_quoted_text"
                )  # any overlap with quoted material
            elif any(s < span.end and span.start < e for s, e in sent):
                problems.append("span_cites_our_own_text")
    return sorted(set(problems))


_ATTRIBUTION = re.compile(
    r"^\s*(on\b.{1,200}\bwrote:|-{2,}\s*original message\s*-{2,})\s*$", re.I
)
_ATTRIBUTION_START = re.compile(r"^\s*on\b.{1,200}$", re.I)


def _attribution_at(lines: list, i: int) -> bool:
    if _ATTRIBUTION.match(lines[i]):
        return True
    # A wrapped "On <date>, <name>\n wrote:" attribution. A line that begins with "On" above a complete one is the
    # person's own: "On second thought, I would like to withdraw." (bbl.25.18)
    return (
        i + 1 < len(lines)
        and _ATTRIBUTION_START.match(lines[i]) is not None
        and _ATTRIBUTION.match(lines[i + 1]) is None
        and lines[i + 1].strip().lower().endswith("wrote:")
    )


def quoted_ranges(text: str) -> list[Span]:
    """Spans (into `text` itself) of quoted material: '>' lines and everything from a reply attribution line.
    Offsets stay valid because nothing is rewritten."""
    spans, offset, lines = [], 0, text.split("\n")
    for i, line in enumerate(lines):
        if _attribution_at(lines, i):
            spans.append(Span(offset, len(text)))
            break
        if line.lstrip().startswith(">"):
            spans.append(Span(offset, offset + len(line)))
        offset += len(line) + 1
    return spans


def strip_quotes(text: str) -> str:
    """Quote-stripped display view, version QUOTE_STRIP_VERSION (TEST-P2-44): '>' lines and everything from a
    reply attribution ("On ... wrote:", also wrapped over two lines, or "-----Original Message-----") are
    dropped. A line that merely starts with "From:" is kept. Only a display helper: spans index the full text."""
    kept, lines = [], text.replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        if _attribution_at(lines, i):
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line)
    return "\n".join(kept).strip()


# --- the handler ------------------------------------------------------------------------------------------------


def _pause(application, reason: str) -> None:
    if not AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        journal.prepare(
            "automation_pause",
            f"pause:{application.public_ref}",
            {"state": "paused", "by": "system"},
        )
        AutomationPause.objects.create(
            subject_type="application",
            subject_id=application.public_ref,
            reason=reason,
            actor_ref="system:correspondence",
        )
        event(application, "automation_paused", {"reason": reason})
        journal.record(
            "automation_pause",
            f"pause:{application.public_ref}",
            {"state": "paused", "by": "system", "phase": "done"},
        )


def _before_decide(message) -> None:
    """Test seam (TEST-P2-32): called inside process_reply's transaction, with the application, its questions
    and the message locked, before the message is decided. A no-op in the application."""


class ProcessReply:
    kind = PROCESS_REPLY
    redeliverable = True  # internal and idempotent (D-27): it sends nothing
    automated = True

    def lock_subject(self, claim) -> None:
        """Application, then the questions of the message (016 section 5)."""
        application = (
            Application.objects.select_for_update(of=("self",))
            .filter(public_ref=claim.subject_id)
            .first()
        )
        if application is not None:
            list(
                Question.objects.select_for_update(of=("self",))
                .filter(reply_links__inbound_message__public_id=claim.input_ref)
                .order_by("id")
            )

    def record(self, claim, kind, data) -> None:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        event(application, kind, data, actor_ref=f"pending_action:{claim.id}")
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            # A reply processing could not decide never sits silently awaiting processing (2B.3 review).
            message = InboundMessage.objects.filter(
                public_id=claim.input_ref, status=Inbound.AWAITING_PROCESSING
            ).first()
            if message is not None:
                InboundMessage.objects.filter(pk=message.pk).update(
                    status=Inbound.EXCEPTION, exception_reason="processing_error"
                )
                open_item(
                    "processing_error",
                    f"inbound:{message.public_id}",
                    application=application,
                )

    def run(self, claim) -> None:
        def write():
            application = (
                Application.objects.select_for_update(of=("self",))
                .filter(public_ref=claim.subject_id)
                .first()
            )
            message = (
                InboundMessage.objects.select_for_update(of=("self",))
                .filter(public_id=claim.input_ref)
                .first()
            )
            if (
                application is None
                or message is None
                or message.application_id != application.pk
            ):
                return
            _before_decide(message)
            if message.status != Inbound.AWAITING_PROCESSING:
                return  # already decided (by staff or an earlier run): nothing to do
            if message.classification == "bounce":
                self._bounce(application, message)
            elif message.classification == "automatic":
                self._automatic(application, message)
            else:
                self._person(application, message)

        ledger.finish(claim, self, status=Status.DONE, write=write)

    def _bounce(self, application, message) -> None:
        markers = message.auto_markers or {}
        status = str(markers.get("dsn_status", ""))
        recipient = str(markers.get("dsn_final_recipient", "")).strip().lower()
        verified = (verified_address(application) or "").lower()
        ours = (
            message.approved_message_id is not None
            and bool(recipient)
            and bool(verified)
            and recipient == verified
        )
        InboundMessage.objects.filter(pk=message.pk).update(
            status=Inbound.PROCESSED, processed_at=Now()
        )
        if ours and status.startswith("5"):
            _pause(application, "hard_bounce")
            open_item(
                "hard_bounce", f"inbound:{message.public_id}", application=application
            )
        event(
            application,
            "bounce_recorded",
            {
                "message": str(message.public_id),
                "hard": ours and status.startswith("5"),
                "counted": ours,
            },
        )

    def _automatic(self, application, message) -> None:
        InboundMessage.objects.filter(pk=message.pk).update(
            status=Inbound.AUTOMATED_REPLY, processed_at=Now()
        )
        for link in QuestionReplyLink.objects.filter(
            inbound_message=message, state="pending"
        ):
            QuestionReplyLink.objects.filter(pk=link.pk).update(
                state="ignored_automated", updated_at=Now()
            )
            refresh_question_status(link.question)
        window = Now() - timedelta(seconds=settings.CATALYST_MAIL_LOOP_WINDOW_SECONDS)
        recent = InboundMessage.objects.filter(
            application=application, classification="automatic", received_at__gte=window
        )
        resolved = (
            StaffItem.objects.filter(
                application=application,
                reason_code="loop_threshold",
                status=StaffItem.Status.RESOLVED,
            )
            .values_list("resolution__resolved_at", flat=True)
            .order_by("-resolution__resolved_at")
            .first()
        )
        if (
            resolved is not None
        ):  # after staff resolve a loop and resume, earlier messages no longer count
            recent = recent.filter(received_at__gt=resolved)
        recent = recent.count()
        if recent >= settings.CATALYST_MAIL_LOOP_THRESHOLD:
            _pause(application, "loop_threshold")
            open_item(
                "loop_threshold",
                f"application:{application.public_ref}",
                application=application,
            )

    def _person(self, application, message) -> None:
        if eligible(message):
            # The held action pins the derivative it was created against (digest prefix and versions), so a
            # re-derivation is detectable before P3 interprets (016 section 1; 2B.3 P3-interface review).
            pin = f"{message.derived_text_sha256[:16]}:{message.derivation_version}.{message.redaction_version}"
            for link in QuestionReplyLink.objects.filter(
                inbound_message=message, state="pending"
            ).select_related("question"):
                try:
                    with transaction.atomic():
                        PendingAction.objects.create(
                            kind=INTERPRET_REPLY,
                            subject_type="application",
                            subject_id=application.public_ref,
                            input_ref=f"{message.public_id}:{link.question.public_id}:{pin}",
                            status=Status.HELD,
                            idempotency_key=f"{INTERPRET_REPLY}:{message.public_id}:{link.question.public_id}",
                        )
                except IntegrityError:
                    pass  # already held by an earlier run of this idempotent action
            create_interpretation(application, message)
        from .lifecycle import act_on_withdrawal_intent

        act_on_withdrawal_intent(
            application, message
        )  # 039 slice E: the link only; the click confirms
        open_item(
            "reply_needs_review",
            f"inbound:{message.public_id}",
            application=application,
        )
        seam = getattr(settings, "CATALYST_AGENT_REPLY_ENQUEUE", None)
        if seam:  # 039 slice F: the agent decides (its activation and the authority matrix); fixed in code
            import_string(seam)(application, message)


# --- P3 3B.3: coalesced, advisory reply interpretation (018 section 5.4) --------------------------------------
#
# One `interpret_message:<message>:<derivative digest>` action per reply derivative calls the P3 interpreter
# once for all of the reply's pending questions. Only `trusted` replies (not `staff_associated`, which
# `eligible()` admits) go to a model (P3-D-6). The proposals are advice stored on a `ReplyInterpretation`; they
# never touch `QuestionReplyLink`, and only staff confirm outcomes. The implementation is resolved through the
# code-fixed setting `CATALYST_REPLY_INTERPRETER` (pinned to `assessments.` by `dispatch_problems`).


def interpretable(message) -> bool:
    return eligible(message) and message.trust_decision == "trusted"


def interpretation_key(message) -> str:
    return f"{INTERPRET_MESSAGE}:{message.public_id}:{message.derived_text_sha256[:16]}"


def read_again(code: str) -> bool:
    """9kg.109: an ending that says nothing about the reply, only that this reading did not arrive: the typed answer
    was refused after its repair, or the provider call itself failed. A reply too long to send, a model that may not
    be used and a spent budget are not such endings."""
    return code == "invalid_output_after_repair" or code.startswith("provider_")


def create_interpretation(application, message, again: bool = False) -> bool:
    """Queue the message-level interpretation when the activation version is in force (a code-fixed setting);
    earlier replies are released only by `activate_reply_interpretation`. Returns whether a row was created.

    `again` (9kg.109; the owner's `activate_reply_interpretation --again`): a new action for a reply whose newest
    reading ended `unavailable` for a reason `read_again` accepts, with no action for the reply still open. Its key
    carries the number of readings so far, so each such request is one action and a repeat of it creates none."""
    if getattr(
        settings, "CATALYST_REPLY_INTERPRETATION_ACTIVATION", 0
    ) < 1 or not interpretable(message):
        return False
    if not QuestionReplyLink.objects.filter(
        inbound_message=message, state="pending"
    ).exists():
        return False
    key = interpretation_key(message)
    if again:
        readings = ReplyInterpretation.objects.filter(message=message).order_by(
            "-attempt"
        )
        newest = readings.first()
        if (
            newest is None
            or newest.status != ReplyInterpretation.Status.UNAVAILABLE
            or not read_again(newest.code)
        ):
            return False
        if PendingAction.objects.filter(
            kind=INTERPRET_MESSAGE,
            input_ref__startswith=f"{message.public_id}:",
            status__in=(Status.QUEUED, Status.RUNNING, Status.HELD),
        ).exists():
            return False
        key = f"{key}:again:{readings.count()}"
    try:
        with transaction.atomic():
            PendingAction.objects.create(
                kind=INTERPRET_MESSAGE,
                subject_type="application",
                subject_id=application.public_ref,
                input_ref=f"{message.public_id}:{message.derived_text_sha256}",
                idempotency_key=key,
                max_attempts=2,
            )
    except IntegrityError:
        return False
    return True


def _evidence_flags(message, request, questions) -> list[str]:
    """018 5.4, the missing rule: a question that requires evidence, answered with no attachment or link of the
    applicant's own (a link in quoted text or in our own message does not count)."""
    excluded = list(request.quoted) + own_text_ranges(
        request.text, request.sent_body, [q.text for q in questions]
    )
    own_links = any(
        not any(x.start < m.end() and m.start() < x.end for x in excluded)
        for m in re.finditer(r"https?://|www\.", request.text, re.I)
    )
    linked = bool(message.attachments) or own_links
    return (
        []
        if linked
        else [
            f"evidence_required_but_absent:{q.public_id}"
            for q in questions
            if q.requires_evidence
        ]
    )


class InterpretMessage:
    kind = INTERPRET_MESSAGE
    automated = True  # a pause holds it
    redeliverable = (
        True  # within its attempt bound; every attempt is recorded before its call
    )

    def lock_subject(self, claim) -> None:
        """Application, then the message's questions, then the message (016 section 5)."""
        application = (
            Application.objects.select_for_update(of=("self",))
            .filter(public_ref=claim.subject_id)
            .first()
        )
        message_ref = claim.input_ref.split(":")[0]
        if application is not None:
            list(
                Question.objects.select_for_update(of=("self",))
                .filter(reply_links__inbound_message__public_id=message_ref)
                .order_by("id")
            )
            InboundMessage.objects.select_for_update(of=("self",)).filter(
                public_id=message_ref
            ).first()

    def record(self, claim, kind, data) -> None:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        event(application, kind, data, actor_ref=f"pending_action:{claim.id}")
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            ReplyInterpretation.objects.filter(
                message__public_id=claim.input_ref.split(":")[0], status="started"
            ).update(
                status=ReplyInterpretation.Status.ABANDONED,
                code="handler_error",
                finished_at=Now(),
            )

    def run(self, claim) -> None:
        try:
            with transaction.atomic():
                self.lock_subject(claim)
                ledger.fence(claim)
                early, prepared = self.precall(claim)
                if early is not None:
                    status, code, *wait = early
                    # A pause before anything is recorded returns the attempt (the 3B.2 rule for runs).
                    ledger.finish(
                        claim,
                        self,
                        status=status,
                        error=code,
                        refund_attempt=code
                        in ("automation_paused", "provider_rate_limited"),
                        due_in=timedelta(
                            seconds=wait[0]
                            if wait
                            else settings.CATALYST_WORKER_POLL_SECONDS
                        )
                        if status == Status.QUEUED
                        else None,
                    )
                    return
        except ledger.LeaseLost:
            return
        interpreter, interpretation, request, questions = prepared
        try:
            with LeaseKeeper(
                claim
            ):  # oc4.9: a heartbeat, and a lease fence before each model request and the repair
                outcome = interpreter.interpret(request)  # outside any transaction
        except ledger.LeaseLost:
            return  # another claim owns the action: nothing further is requested or recorded here
        if (
            isinstance(outcome, InterpretUnavailable)
            and outcome.retryable
            and provider_retry.is_provider_failure(outcome.code)
        ):
            # t1x.4: a failed provider call says nothing about the reply. It is read again on a widening schedule for
            # up to 24 h from the first such failure before the reply goes to a person.
            application = interpretation.application
            subject = f"inbound:{interpretation.message.public_id}"
            delay = provider_retry.next_retry(application, subject, outcome.retry_after)
            if delay is not None:
                code = (
                    "provider_rate_limited"
                    if outcome.retry_after
                    else outcome.code[:64]
                )

                def write():
                    ReplyInterpretation.objects.filter(pk=interpretation.pk).update(
                        status=ReplyInterpretation.Status.ABANDONED,
                        code=code,
                        problems=list(outcome.problems),
                        finished_at=Now(),
                    )
                    provider_retry.extend_attempts(claim)
                    provider_retry.record(
                        application,
                        subject,
                        code=code,
                        delay=delay,
                        attempt=claim.attempt,
                        actor_ref=f"pending_action:{claim.id}",
                    )

                ledger.finish(
                    claim,
                    self,
                    status=Status.QUEUED,
                    error=code,
                    due_in=delay,
                    write=write,
                )
                return
        elif (
            isinstance(outcome, InterpretUnavailable)
            and not claim.final
            and (outcome.retry_after or read_again(outcome.code))
        ):
            # A throttled call, and since 9kg.109 a refused answer or a failed provider call: the reading is asked
            # for once more before a person is. The attempt that failed stays counted as abandoned, with its reason.
            code = "provider_rate_limited" if outcome.retry_after else outcome.code[:64]
            ledger.finish(
                claim,
                self,
                status=Status.QUEUED,
                error=code,
                due_in=max(
                    ledger.retry_delay(claim.attempt),
                    timedelta(seconds=outcome.retry_after),
                ),
                write=lambda: ReplyInterpretation.objects.filter(
                    pk=interpretation.pk
                ).update(
                    status=ReplyInterpretation.Status.ABANDONED,
                    code=code,
                    problems=list(outcome.problems),
                    finished_at=Now(),
                ),
            )
            return
        ledger.finish(
            claim,
            self,
            status=Status.DONE,
            write=lambda: self._record(interpretation, request, questions, outcome),
        )

    def precall(self, claim):
        message_ref, _, digest = claim.input_ref.partition(":")
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        message = InboundMessage.objects.filter(public_id=message_ref).first()
        if (
            application is None
            or message is None
            or message.application_id != application.pk
        ):
            return (Status.FAILED, "message_not_found"), None
        if message.status != Inbound.AWAITING_PROCESSING:
            return (
                Status.CANCELLED,
                "decided_by_staff",
            ), None  # nothing is disclosed after staff decided (TEST-P3-55)
        if getattr(settings, "CATALYST_REPLY_INTERPRETATION_ACTIVATION", 0) < 1:
            return (
                Status.CANCELLED,
                "interpretation_not_active",
            ), None  # the suspension lever (019 section 10)
        if application.stage in TERMINAL_STAGES:
            return (Status.CANCELLED, "application_closed"), None
        if AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists():
            return (
                Status.QUEUED,
                "automation_paused",
            ), None  # nothing recorded yet for this attempt
        # Earlier attempts that never finished were possibly billed: they stay counted and are marked abandoned.
        ReplyInterpretation.objects.filter(message=message, status="started").update(
            status=ReplyInterpretation.Status.ABANDONED,
            code="interrupted",
            finished_at=Now(),
        )
        if message.derived_text_sha256 != digest:
            return (Status.DONE, "text_changed"), None
        if not interpretable(message):
            return (Status.DONE, "ineligible"), None
        links = list(
            QuestionReplyLink.objects.filter(inbound_message=message, state="pending")
            .select_related("question")
            .order_by("question_id")
        )
        if not links:
            return (Status.DONE, "no_pending_questions"), None
        if len(links) > 20:
            return (Status.DONE, "too_many_questions"), None
        interpreter = import_string(settings.CATALYST_REPLY_INTERPRETER)()
        refusal = interpreter.admit(
            application
        )  # model availability and the shared daily budget, before any record
        attempt = ReplyInterpretation.objects.filter(message=message).count() + 1
        if refusal:
            ReplyInterpretation.objects.create(
                message=message,
                application=application,
                attempt=attempt,
                text_sha256=message.derived_text_sha256,
                status="unavailable",
                code=refusal,
                finished_at=Now(),
            )
            return (Status.DONE, refusal), None
        delay = getattr(interpreter, "rate_wait", lambda: 0)()
        if delay:
            return (Status.QUEUED, "provider_rate_limited", delay), None
        interpretation = ReplyInterpretation.objects.create(
            message=message,
            application=application,
            attempt=attempt,
            text_sha256=message.derived_text_sha256,
            reserved_requests=interpreter.requests_per_attempt,
        )
        interpreter.reserved()  # 9kg.33: the shared daily budget's floor survives a restore (the effect journal)
        questions = [link.question for link in links]
        sent = (
            message.approved_message.frozen_body if message.approved_message_id else ""
        )
        request = InterpretRequest(
            message_id=str(message.public_id),
            text=message.derived_text,
            text_sha256=message.derived_text_sha256,
            derivation_version=message.derivation_version,
            redaction_version=message.redaction_version,
            truncated=message.truncated,
            omitted_parts=tuple(
                str(p.get("reason", "")) for p in message.omitted_parts or []
            ),
            attachments=tuple(
                str(a.get("type", "")) for a in message.attachments or []
            ),
            questions=tuple(
                QuestionRef(str(q.public_id), q.text, q.requires_evidence)
                for q in questions
            ),
            quoted=tuple(quoted_ranges(message.derived_text)),
            sent_body=sent,
        )
        return None, (interpreter, interpretation, request, questions)

    def _record(self, interpretation, request, questions, outcome) -> None:
        message = InboundMessage.objects.select_for_update(of=("self",)).get(
            pk=interpretation.message_id
        )

        def finish(status, **fields):
            ReplyInterpretation.objects.filter(
                pk=interpretation.pk, status="started"
            ).update(status=status, finished_at=Now(), **fields)

        if message.status != Inbound.AWAITING_PROCESSING:
            return finish(
                ReplyInterpretation.Status.SUPERSEDED, code="decided_by_staff"
            )
        if message.derived_text_sha256 != request.text_sha256:
            return finish(ReplyInterpretation.Status.TEXT_CHANGED, code="text_changed")
        if not interpretable(message):
            return finish(
                ReplyInterpretation.Status.SUPERSEDED, code="no_longer_eligible"
            )
        pending = set(
            QuestionReplyLink.objects.filter(
                inbound_message=message, state="pending"
            ).values_list("question__public_id", flat=True)
        )
        if {str(p) for p in pending} != {
            q.id for q in request.questions
        }:  # a question withdrawn mid-call
            return finish(
                ReplyInterpretation.Status.SUPERSEDED, code="questions_changed"
            )
        if isinstance(outcome, InterpretUnavailable):
            return finish(
                ReplyInterpretation.Status.UNAVAILABLE,
                code=outcome.code[:64],
                problems=list(outcome.problems),
            )
        problems = validate_proposals(
            request, outcome.proposals, message.derived_text_sha256, outcome.provenance
        )
        provenance = {k: v for k, v in vars(outcome.provenance).items()}
        if problems:
            return finish(
                ReplyInterpretation.Status.INVALID,
                problems=problems,
                provenance=provenance,
            )
        flags = _evidence_flags(message, request, questions)
        finish(
            ReplyInterpretation.Status.COMPLETED,
            provenance=provenance,
            flags=flags,
            proposals=[
                {
                    "question": p.question_id,
                    "outcome": p.outcome,
                    "spans": [[s.start, s.end] for s in p.spans],
                    "note": p.note,
                }
                for p in outcome.proposals
            ],
        )
        event(
            message.application,
            "reply_interpreted",
            {
                "message": str(message.public_id),
                "interpretation": str(interpretation.public_id),
            },
        )
        self._apply_by_policy(
            message, interpretation, outcome.proposals, flags, questions
        )

    def _apply_by_policy(
        self, message, interpretation, proposals, flags, questions
    ) -> None:
        """9kg.99: inside the record transaction (application, questions and message locked). Below level 2 nothing
        happens and nothing is recorded: the reading is advice. At level 2 the reading is applied or the reason it
        stays with staff is recorded; either way the review item says what a person still has to do."""
        if getattr(settings, "CATALYST_REPLY_INTERPRETATION_ACTIVATION", 0) < 2:
            return
        application = message.application
        ids = {
            "message": str(message.public_id),
            "interpretation": str(interpretation.public_id),
        }
        reason = reply_policy_refusal(application, message, proposals, flags, questions)
        links = list(
            QuestionReplyLink.objects.select_related("question")
            .filter(inbound_message=message, state="pending")
            .order_by("question_id")
        )
        by_ref = {str(link.question.public_id): link.question_id for link in links}
        if not reason and {p.question_id for p in proposals} != set(by_ref):
            reason = "questions_changed"  # unreachable under the locks (the record re-checked the pending set)
        if not reason:
            from . import proofs

            if not application.events.filter(
                kind=proofs.ACCEPT,
                actor_type="applicant",
                data__subject=str(interpretation.public_id),
                data__binding=proofs.reading_context(
                    ReplyInterpretation.objects.get(pk=interpretation.pk)
                ),
            ).exists():
                proofs.request_reading(application, interpretation)
                return
            try:
                with transaction.atomic():  # a failure leaves nothing half applied
                    partial = any(p.outcome == "partial" for p in proposals)
                    _apply_outcomes(
                        application,
                        message,
                        links,
                        {by_ref[p.question_id]: p.outcome for p in proposals},
                        actor=MATERIALITY_ACTOR if partial else REPLY_POLICY_ACTOR,
                        actor_type=ApplicationEvent.ActorType.AGENT
                        if partial
                        else ApplicationEvent.ActorType.SYSTEM,
                        resolution_code="confirmed_by_policy",
                        cancel_reason="decided_by_policy",
                        effects=ids,
                    )
                return
            except Refused as exc:
                reason = str(exc)
            except Exception as exc:  # noqa: BLE001
                # Anything else (the reassessment could not be queued, a stage moved) is rolled back to the savepoint
                # and the reading is kept as advice with the open review item, instead of failing the whole record,
                # losing the reading and paying for a second model call on redelivery. The class name is the record.
                # The class name only: mail code never logs a traceback (the reply text could ride in one).
                logger.warning(
                    "reply policy: applying a reading failed (%s); left for staff",
                    type(exc).__name__,
                )
                reason = f"apply_error:{type(exc).__name__}"
        event(
            application,
            "reply_reading_left_for_staff",
            {**ids, "reason": reason[:64]},
            actor_ref=REPLY_POLICY_ACTOR,
        )


def materiality_by_agent() -> bool:
    """039 slice F: the agent may apply a partial answer (its activation at level 2 and the authority matrix)."""
    from accounts import principals

    return (
        int(getattr(settings, "CATALYST_AGENT_CORRESPONDENCE_ACTIVATION", 0) or 0) >= 2
        and principals.delegated("judge_answer_materiality")
        and principals.delegated("confirm_question_outcome")
    )


def reply_policy_refusal(application, message, proposals, flags, questions=()) -> str:
    """9kg.99: why a completed, valid reading stays with staff, or "" when the policy may apply it. The reading's own
    conditions are checked here; whether the case may continue without a person is the routine-advance side's answer
    (`CATALYST_REPLY_APPLY_GATE`), so its exclusions exist once. Everything fails closed: no gate, no limit, or a gate
    that answers anything but the empty string, and nothing is applied.

    - A question that requires evidence is never settled without a person: nothing reads the link or attachment a
      reply offers (the evidence path never fetches from inbound mail), so "a link is present" is not "the evidence
      is there".
    - `CATALYST_REPLY_POLICY_MAX_APPLIED`: after that many replies applied for one application, a person looks. It is
      the bound on the loop reply, reassessment, next question, reply, which no staff act interrupts any more; it is
      not a usage quota (production runs without those)."""
    if message.trust_decision != "trusted":
        return "not_trusted_by_rule"  # a staff-associated reply is never read by a model, nor applied by one
    if flags:
        return "flagged"
    if not proposals or any(p.outcome != "satisfied" for p in proposals):
        # 039 slice F: under the agent's activation a partial answer is applied as partial; the reassessment it starts
        # and the routine policy then judge whether the missing part matters (advance, or one focused follow-up
        # inside the round cap). A question left unaddressed still stays with a person.
        if not (
            materiality_by_agent()
            and proposals
            and all(p.outcome in ("satisfied", "partial") for p in proposals)
        ):
            return "not_every_question_satisfied"
    if any(q.requires_evidence for q in questions):
        return "evidence_needs_a_person"
    limit = getattr(settings, "CATALYST_REPLY_POLICY_MAX_APPLIED", 0)
    applied = (
        QuestionReplyLink.objects.filter(
            Q(actor_ref__startswith="policy:reply_interpretation:")
            | Q(actor_ref__startswith=MATERIALITY_ACTOR),
            question__application=application,
            state="applied",
        )
        .values("inbound_message_id")
        .distinct()
        .count()
    )
    if type(limit) is not int or applied >= limit:
        return "automatic_reply_limit"
    gate = getattr(settings, "CATALYST_REPLY_APPLY_GATE", None)
    if not gate:
        return "no_apply_gate"
    verdict = import_string(gate)(application, message.derived_text)
    return verdict if isinstance(verdict, str) else "gate_gave_no_answer"


# --- staff services ---------------------------------------------------------------------------------------------


def _cancel_interpretation(message, reason: str = "decided_by_staff") -> None:
    PendingAction.objects.filter(
        kind=INTERPRET_REPLY,
        input_ref__startswith=f"{message.public_id}:",
        status=Status.HELD,
    ).update(
        status=Status.CANCELLED,
        last_error=reason,
        completed_at=Now(),
        updated_at=Now(),
    )
    # P3 3B.3: queued message-level interpretation is cancelled too (a running one re-checks before and after its call).
    PendingAction.objects.filter(
        kind=INTERPRET_MESSAGE,
        input_ref__startswith=f"{message.public_id}:",
        status__in=(Status.QUEUED, Status.HELD),
    ).update(
        status=Status.CANCELLED,
        last_error=reason,
        completed_at=Now(),
        updated_at=Now(),
    )


def _review_items(message):
    return StaffItem.objects.select_for_update(of=("self",)).filter(
        status=StaffItem.Status.OPEN,
        reason_code="reply_needs_review",
        dedupe_key=f"inbound:{message.public_id}",
    )


def _decidable(message) -> None:
    """D3 and D4 decide a person's reply only; bounces and automatic messages belong to process_reply (D1)."""
    if message.classification != "human" or message.trust_decision not in (
        "trusted",
        "staff_associated",
        association.PROVED,
    ):
        raise Refused("only_a_trusted_or_associated_reply_is_decided_by_staff")


def confirm_question_outcome(
    message_id: int,
    outcomes: dict,
    user,
    note: str = "",
    expected_digest: str | None = None,
    *,
    legacy_staff_form: bool = False,
) -> InboundMessage:
    """D3: `outcomes` maps each pending question's id to `satisfied`, `partial` or `not_addressed`. A staff screen
    passes the digest of the derivative it showed, so a reply re-derived meanwhile is refused (2B.4)."""
    require(user, "confirm_question_outcome")
    actor = actor_ref(user)
    message = InboundMessage.objects.get(pk=message_id)
    if message.application_id is None:
        raise Refused("message_has_no_application")
    _decidable(message)
    if not outcomes:
        raise Refused("no_outcomes_use_close_reply_without_outcome")
    with transaction.atomic():
        application = Application.objects.select_for_update(of=("self",)).get(
            pk=message.application_id
        )
        if legacy_staff_form:
            from .staff_intervention import scoped_item

            message.refresh_from_db()
            if message.application_id != application.pk or scoped_item(message):
                raise Refused("use_current_clarification_review")
        links = list(
            QuestionReplyLink.objects.select_related("question")
            .filter(inbound_message_id=message_id, state="pending")
            .order_by("question_id")
        )
        list(
            Question.objects.select_for_update(of=("self",))
            .filter(pk__in=[link.question_id for link in links])
            .order_by("id")
        )
        if (
            expected_digest is not None
            and InboundMessage.objects.filter(pk=message_id)
            .values_list("derived_text_sha256", flat=True)
            .first()
            != expected_digest
        ):
            raise Refused("reply_text_changed_since_shown")
        require(user, "confirm_question_outcome")
        _apply_outcomes(
            application,
            message,
            links,
            outcomes,
            actor=actor,
            actor_type=ApplicationEvent.ActorType.STAFF,
            resolution_code="confirmed",
            note=note,
        )
    message.refresh_from_db()
    return message


def _apply_outcomes(
    application,
    message,
    links,
    outcomes: dict,
    *,
    actor: str,
    actor_type: str,
    resolution_code: str,
    note: str = "",
    cancel_reason: str = "decided_by_staff",
    effects: dict | None = None,
) -> None:
    """D3's effects, once, for staff (`confirm_question_outcome`) and for the reply policy (9kg.99): inside the
    caller's transaction with the application and the questions of `links` locked. `outcomes` maps each pending
    question's id to its outcome. The reply is decided, each link is applied under `actor`, the review item is
    resolved with `resolution_code`, and the round is handed to `answers_settled`. A `Refused` changes nothing the
    caller's transaction (or savepoint) keeps."""
    proof_binding = {}
    if actor_type in (
        ApplicationEvent.ActorType.SYSTEM,
        ApplicationEvent.ActorType.AGENT,
    ):
        from . import proofs

        reading = ReplyInterpretation.objects.filter(
            application=application,
            message=message,
            public_id=(effects or {}).get("interpretation"),
            status="completed",
        ).first()
        expected = {
            str(link.question.public_id): outcomes.get(link.question_id)
            for link in links
        }
        if (
            reading is None
            or not application.events.filter(
                kind=proofs.ACCEPT,
                actor_type="applicant",
                data__subject=str(reading.public_id),
                data__binding=proofs.reading_context(reading),
                data__outcomes=expected,
            ).exists()
        ):
            raise Refused("applicant_confirmation_required")
        proof_binding = {"binding": proofs.reading_context(reading)}
    if actor_type == ApplicationEvent.ActorType.AGENT and (
        actor != MATERIALITY_ACTOR
        or not materiality_by_agent()
        or message.application_id != application.pk
        or not interpretable(message)
    ):
        raise Refused("materiality_not_authorized")
    if not InboundMessage.objects.filter(
        pk=message.pk, status=Inbound.AWAITING_PROCESSING
    ).update(status=Inbound.PROCESSED, processed_at=Now()):
        raise Refused(
            "reply_already_decided"
        )  # a concurrent decision or process_reply won (TEST-P2-32)
    if {link.question_id for link in links} != set(outcomes) or not all(
        o in OUTCOMES for o in outcomes.values()
    ):
        raise Refused("an_outcome_is_needed_for_every_pending_question")
    for link in links:
        QuestionReplyLink.objects.filter(pk=link.pk).update(
            state="applied",
            outcome=OUTCOMES[outcomes[link.question_id]],
            actor_ref=actor,
            updated_at=Now(),
        )
        refresh_question_status(Question.objects.get(pk=link.question_id))
        journal.record(
            "reply_link_outcome",
            f"reply_link:{link.question.public_id}:{message.public_id}",
            {
                "state": "applied",
                "outcome": OUTCOMES[outcomes[link.question_id]],
                "authority": actor_type,
                **proof_binding,
            },
        )
    _cancel_interpretation(message, cancel_reason)
    for item in _review_items(message):
        resolve_item(
            item,
            code=resolution_code,
            actor_ref=actor,
            note=note,
            effects={
                **(effects or {}),
                "outcomes": {
                    str(Question.objects.get(pk=q).public_id): o
                    for q, o in outcomes.items()
                },
            },
            actor_type=actor_type,
        )
    event(
        application,
        "question_outcomes_confirmed",
        {
            "message": str(message.public_id),
            "count": len(links),
            "text_sha256": message.derived_text_sha256,
            "outcomes": {
                str(link.question.public_id): outcomes[link.question_id]
                for link in links
            },
            **(effects or {}),
        },
        actor_type=actor_type,
        actor_ref=actor,
    )
    answers_settled(application)  # P3 3B.3: may start reassessment (018 step 8)


CLOSE_REASONS = (
    "no_question_outcome",
    "questions_withdrawn",
    "no_questions",
    "informational_no_response",
    "staff_response_accepted",
    "passed_to_owner",
    "approved_referral",
)

# bbl.22: the accepted staff response told the applicant a step was passed to the owner. Closing the reply this way
# settles it and leaves one open `owner_action_promised` item, so the promise stays owned until a person records the
# action (`owner_action_recorded`); the external step itself happens outside Catalyst.
STAFF_RESPONSE_REASONS = ("staff_response_accepted", "passed_to_owner")


def close_reply_without_outcome(
    message_id: int,
    user,
    reason: str = "no_question_outcome",
    note: str = "",
    *,
    send_ref: str = "",
) -> InboundMessage:
    """D4: a reply with no pending link left (for example, all its questions were withdrawn) or with no
    questions at all. No question changes."""
    require(user, "confirm_question_outcome")
    actor = actor_ref(user)
    if reason not in CLOSE_REASONS:
        raise Refused("unknown_close_reason")
    application_id = InboundMessage.objects.values_list(
        "application_id", flat=True
    ).get(pk=message_id)
    with transaction.atomic():
        if application_id is not None:
            Application.objects.select_for_update(of=("self",)).get(pk=application_id)
        message = InboundMessage.objects.select_for_update(of=("self",)).get(
            pk=message_id
        )
        if message.application_id != application_id:
            raise Refused("reply_association_changed")
        _decidable(message)
        if QuestionReplyLink.objects.filter(
            inbound_message_id=message_id, state="pending"
        ).exists():
            raise Refused("pending_questions_need_outcomes")
        effects = {"reason": reason}
        if reason in ("approved_referral", "informational_no_response"):
            # A verified referral links the actual immutable reading, this message version
            # and its open specialist item. Closing the generic review never closes that item.
            referral_items = StaffItem.objects.filter(
                application_id=application_id,
                dedupe_key=f"inbound:{message.public_id}",
                status="open",
            ).values_list("pk", "reason_code")
            reasons = dict(referral_items)
            referrals = [
                item_id
                for item_id, code in AgentReply.objects.filter(
                    application_id=application_id,
                    message=message,
                    status="escalated",
                    text_sha256=message.derived_text_sha256,
                    staff_item_id__in=reasons,
                ).values_list("staff_item_id", "code")
                if reasons[item_id] == f"agent_{code}"
            ]
            if reason == "approved_referral":
                if not referrals:
                    raise Refused("linked_open_referral_required")
                effects["referral_items"] = sorted(set(referrals))
            elif referrals:
                raise Refused("substantive_referral_outstanding")
        if reason in STAFF_RESPONSE_REASONS:
            try:
                ref = UUID(str(send_ref))
            except ValueError:
                raise Refused("accepted_staff_response_required") from None
            # Staff attest that this specific response addressed this specific incoming
            # message. Case membership and a later timestamp alone never imply that link.
            if (
                message.application_id is None
                or not OutboundMessage.objects.filter(
                    application_id=message.application_id,
                    approved_message__application_id=message.application_id,
                    approved_message__send_ref=ref,
                    approved_message__kind="staff_message",
                    approved_message__authorized_at__gte=message.received_at,
                    approved_message__authority="staff",
                    status="accepted_by_server",
                    server_accepted_at__gte=message.received_at,
                ).exists()
            ):
                raise Refused("accepted_staff_response_required")
            effects["send_ref"] = str(ref)
        elif send_ref:
            raise Refused("unexpected_response_reference")
        items = list(_review_items(message).filter(application_id=application_id))
        if (
            reason
            in (
                *STAFF_RESPONSE_REASONS,
                "informational_no_response",
                "approved_referral",
            )
            and not items
        ):
            raise Refused("open_reply_review_required")
        if not InboundMessage.objects.filter(
            pk=message_id, status=Inbound.AWAITING_PROCESSING
        ).update(status=Inbound.PROCESSED, processed_at=Now()):
            raise Refused("reply_already_decided")
        _cancel_interpretation(message)
        for item in items:
            resolve_item(
                item,
                code="closed_without_outcome",
                actor_ref=actor,
                note=note,
                effects=effects,
            )
        if reason == "passed_to_owner":
            # Same transaction as the settlement: the reply is never settled without the promise being owned.
            open_item(
                OWNER_ACTION_REASON,
                owner_action_key(message),
                application=message.application,
            )
    message.refresh_from_db()
    return message


def digest_messages():
    """The rolling digest's mail that nobody has looked at yet: letters from somebody else first, then the notices from
    our own address (`own`, bbl.25.20), each oldest first."""
    return (
        InboundMessage.objects.filter(
            application__isnull=True,
            status=Inbound.EXCEPTION,
            exception_reason="unmatched",
        )
        .annotate(
            own=ExpressionWrapper(from_our_own_address(), output_field=BooleanField())
        )
        .order_by("own", "received_at", "pk")
    )


@transaction.atomic
def review_digest(item, public_ids, disposition, user):
    """Account for just the message examined. The rolling digest remains available for later arrivals."""
    from .inbound import UNMATCHED_DIGEST

    require(user, "resolve_exception")
    if disposition not in ("examined", "needs_review"):
        raise Refused("invalid_digest_disposition")
    digest = (
        StaffItem.objects.select_for_update()
        .filter(
            pk=item.pk,
            reason_code=UNMATCHED_DIGEST[0],
            dedupe_key=UNMATCHED_DIGEST[1],
            status="open",
        )
        .first()
    )
    if not digest or not 1 <= len(public_ids) <= 25 or None in public_ids:
        raise Refused("unexamined_message_required")
    rows = list(digest_messages().select_for_update().filter(public_id__in=public_ids))
    if len(rows) != len(set(public_ids)):
        raise Refused("unexamined_message_required")
    selected = InboundMessage.objects.filter(pk__in=[row.pk for row in rows])
    if disposition == "needs_review":
        for row in rows:
            open_item("unmatched_review", f"inbound:{row.public_id}")
        selected.update(exception_reason="unmatched_review")
    else:
        selected.update(
            status=Inbound.PROCESSED,
            processed_at=Now(),
            exception_reason="unmatched_examined",
        )
    resolve_item(
        digest,
        code=disposition,
        actor_ref=actor_ref(user),
        effects={"messages": [str(row.public_id) for row in rows]},
    )
    return open_item(*UNMATCHED_DIGEST)


# bbl.24.5: every stored part of a message that a person reads or that says who wrote it.
MESSAGE_CONTENT = (
    "from_address",
    "from_normalized",
    "in_reply_to",
    "references",
    "date_header",
    "derived_text",
    "derived_text_sha256",
    "derivation_version",
    "redaction_version",
    "redactions",
    "attachments",
    "auto_markers",
    "auth_evidence",
)


def _complete(message) -> bool:
    return bool(
        message.message_id_header
        and message.from_address  # empty when the headers name several senders
        and message.original_sha256
        and message.derived_text_sha256
        and message.identity_state == "established"
        and not message.truncated
        and not message.omitted_parts
    )


def earlier_copy(message):
    """The earlier message this conflicting copy repeats, or None. Both must be stored whole and every part in
    `MESSAGE_CONTENT` must be equal, so a difference or a missing part leaves the copy held."""
    if (
        message is None
        or message.status != Inbound.EXCEPTION
        or message.exception_reason != "message_id_conflict"
        or not _complete(message)
    ):
        return None
    for earlier in InboundMessage.objects.filter(
        mailbox_ref=message.mailbox_ref,
        message_id_header=message.message_id_header,
        pk__lt=message.pk,
    ).order_by("pk"):
        if _complete(earlier) and all(
            getattr(earlier, field) == getattr(message, field)
            for field in MESSAGE_CONTENT
        ):
            return earlier
    return None


def _not_the_same_case(application) -> str:
    """Why this case cannot be said to be one person's one journey, or "". Anything that suggests a different
    person or an earlier journey refuses. The case's own agreement or mailbox suggests neither. The other
    duplicate-onboarding checks still run at every dispatch."""
    aliases = {application.email_key} | {
        email_key(address)
        for address in AddressRetention.objects.filter(
            application=application, state="confirmed"
        ).values_list("other_address", flat=True)
    }
    if (
        Application.objects.exclude(pk=application.pk)
        .filter(email_key__in=aliases)
        .exists()
    ):
        return "repeat_other_application"
    if (
        AddressChange.unsettled().filter(application=application).exists()
        or AddressRetention.objects.filter(application=application)
        .exclude(state="confirmed")
        .exists()
        or AddressChange.objects.exclude(application=application)
        .annotate(normalized=Lower("new_address"))
        .filter(normalized__in=aliases)
        .exists()
        or AddressRetention.objects.exclude(application=application)
        .annotate(normalized=Lower("other_address"))
        .filter(normalized__in=aliases)
        .exists()
    ):
        return "repeat_address_unsettled"
    if MemberAgreementOnFile.objects.filter(email_key__in=aliases).exists():
        return "repeat_agreement_on_file"
    if (
        application.first_generation_records.exists()
        or ImportedCase.objects.filter(application=application).exists()
    ):
        return "repeat_first_generation_record"
    if (
        earlier_journey(application)
        or application.events.filter(
            kind="needs_staff_attention", data__reason="repeat_after_decline"
        ).exists()
    ):
        return "repeat_earlier_journey"
    return ""


def repeats_covered(item) -> tuple[list[int], list]:
    """The repeat submissions this item is about, as event keys and versions: every one recorded before its attention
    event, including any sent before the address was verified. The item page lists them, so a person confirms what they
    were shown. A later repeat is not covered and holds the case again."""
    application = item.application
    attention = (
        application.events.filter(
            pk=int(item.dedupe_key.removeprefix("event:")),
            kind="needs_staff_attention",
            data__reason="repeat_after_verification",
        ).first()
        if application is not None and re.fullmatch(r"event:[0-9]+", item.dedupe_key)
        else None
    )
    if attention is None:
        return [], []
    repeats = list(
        application.events.filter(kind="repeat_submission", pk__lt=attention.pk)
        .order_by("pk")
        .values_list("pk", "data")
    )
    return [pk for pk, _ in repeats], list(
        application.versions.filter(
            version_number__in=[data["version_number"] for _, data in repeats]
        ).order_by("version_number")
    )


def can_compare_submissions(user) -> bool:
    """A same-case confirmation is a comparison of the submitted answers, so it needs the right to read them."""
    from accounts.principals import human_permission

    return human_permission(user, "applications.view_submissionversion")


def _confirm_same_case(item, actor) -> dict:
    """Record which repeats a person says are this same case, and let the steps this hold stopped run again. The caller
    holds the application lock, which a submission also takes."""
    events, versions = repeats_covered(item)
    if not events:
        raise Refused("repeat_not_identified")
    if reason := _not_the_same_case(item.application):
        raise Refused(reason)
    confirmed = {
        "events": events,
        "versions": [str(version.public_id) for version in versions],
    }
    event(
        item.application,
        REPEAT_CONFIRMED,
        {"item": str(item.public_id), **confirmed},
        actor_type=ApplicationEvent.ActorType.STAFF,
        actor_ref=actor,
    )
    if unreconciled_repeat(item.application):
        return confirmed  # a form this item does not cover still holds the case
    # Every step is checked again when it runs, and keeps an attempt for it: a hold can count as one. A reminder or
    # closing note keeps the grace a lifted pause gives it.
    PendingAction.objects.filter(
        subject_type="application",
        subject_id=item.application.public_ref,
        status=Status.HELD,
        last_error=PRIOR_PARTICIPATION,
    ).update(
        status=Status.QUEUED,
        attempts=Least(F("attempts"), F("max_attempts") - 1),
        last_error="",
        due_at=Now(),
        updated_at=Now(),
        source_waits=0,
        source_wait_since=None,
    )
    reschedule_on_resume(item.application)
    return confirmed


def resolve_exception(
    item_id: int,
    code: str,
    user,
    note: str = "",
    target_application_id: int | None = None,
) -> StaffItem:
    """C4 and F: the permission comes from the reason and the code; staff never change identity here."""
    item = StaffItem.objects.get(pk=item_id)
    if item.reason_code in RESOLUTIONS:
        permission = RESOLUTIONS[item.reason_code].get(code)
    elif item.reason_code in ACKNOWLEDGE_ONLY and code == "acknowledge":
        permission = "resolve_exception"
    else:
        permission = None
    if permission is None:
        raise Refused("resolution_not_allowed_for_this_reason")
    require(user, permission)
    if code == "same_case_repeat_confirmed" and not can_compare_submissions(user):
        raise PermissionDenied("view_submissionversion")
    actor = actor_ref(user)
    with transaction.atomic():
        lock_app = item.application_id or target_application_id
        if lock_app is not None:
            Application.objects.select_for_update(of=("self",)).get(pk=lock_app)
        item = StaffItem.objects.select_for_update(of=("self",)).get(pk=item_id)
        if item.status != StaffItem.Status.OPEN:
            raise Refused("item_already_resolved")
        message = None
        if item.dedupe_key.startswith("inbound:"):
            message = (
                InboundMessage.objects.select_for_update(of=("self",))
                .filter(public_id=item.dedupe_key.split(":")[1])
                .first()
            )
        effects = {"reason": item.reason_code}
        if code == "associate":
            effects.update(
                _associate_by_staff(message, item, target_application_id, actor)
            )
        elif code == "agreement_decided":
            if len(clean_note(note)) < HARD_BOUNCE_REASON_MIN:
                raise Refused("reason_needed")
            note = clean_note(note)
        elif item.reason_code == "legacy_questions_waiting_existing_reply":
            # The only mark that a reply was waiting: say how it was settled.
            if len(clean_note(note)) < HARD_BOUNCE_REASON_MIN:
                raise Refused("reason_needed")
            note = clean_note(note)
        elif code == "same_case_repeat_confirmed":
            if len(clean_note(note)) < HARD_BOUNCE_REASON_MIN:
                raise Refused("reason_needed")
            note = clean_note(note)
            effects.update(_confirm_same_case(item, actor))
        elif code == "same_message":
            # The subject and an unused alternative part are not stored, so the note says how the originals compared.
            if len(clean_note(note)) < HARD_BOUNCE_REASON_MIN:
                raise Refused("reason_needed")
            note = clean_note(note)
            earlier = earlier_copy(message)
            if earlier is None:
                raise Refused("not_the_same_message")
            # The earlier message keeps its own state and its own item: only the second copy is settled.
            InboundMessage.objects.filter(pk=message.pk).update(
                status=Inbound.PROCESSED, processed_at=Now()
            )
            effects.update(
                message=str(message.public_id),
                same_as=str(earlier.public_id),
                originals=[earlier.original_sha256, message.original_sha256],
                text=message.derived_text_sha256,
            )
        elif code == "address_usable_again":
            if len(clean_note(note)) < HARD_BOUNCE_REASON_MIN:
                raise Refused("reason_needed")
            note = clean_note(note)
            if (
                item.application_id is not None
                and not StaffItem.objects.filter(
                    application_id=item.application_id,
                    reason_code="hard_bounce",
                    status=StaffItem.Status.OPEN,
                )
                .exclude(pk=item.pk)
                .exists()
            ):
                # The last open hard bounce: held sends look again now (each re-checks everything under lock).
                from applications.services import SEND_RECEIPT, SEND_VERIFICATION

                from .outbound import SEND_KINDS

                effects["released_sends"] = PendingAction.objects.filter(
                    kind__in=(*SEND_KINDS, SEND_VERIFICATION, SEND_RECEIPT),
                    subject_id=item.application.public_ref,
                    status=PendingAction.Status.QUEUED,
                    last_error__in=("hard_bounce_open", "hard bounce open"),
                ).update(due_at=Now(), updated_at=Now())
        elif (
            code in ("dismiss", "mark_spoof")
            and message is not None
            and message.status == Inbound.EXCEPTION
        ):
            fields = {"status": Inbound.PROCESSED, "processed_at": Now()}
            if code == "mark_spoof":
                fields["exception_reason"] = "marked_spoof"
            InboundMessage.objects.filter(pk=message.pk).update(**fields)
            effects["message"] = str(message.public_id)
        resolve_item(item, code=code, actor_ref=actor, note=note, effects=effects)
    item.refresh_from_db()
    return item


def _associate_by_staff(message, item, target_application_id, actor) -> dict:
    """Link a message to an application and let it behave as trusted for this message only (016 C3, C4). It
    never changes the verified address, the recipient, an adoption or the stage."""
    if message is None:
        raise Refused("nothing_to_associate")
    if message.status != Inbound.EXCEPTION:
        raise Refused("only_an_exception_message_is_associated")
    if message.auth_evidence in ("fail", "conflict"):
        raise Refused("independent_identity_evidence_required")
    if message.classification != "human":
        raise Refused(
            "only_a_persons_message_is_associated"
        )  # an automatic message would feed another loop count
    application_id = message.application_id or target_application_id
    if application_id is None:
        raise Refused("a_target_application_is_needed")
    application = Application.objects.select_for_update(of=("self",)).get(
        pk=application_id
    )
    if application.stage in TERMINAL_STAGES:
        raise Refused("application_closed")
    if (
        message.approved_message_id is not None
        and message.approved_message.application_id != application.pk
    ):
        raise Refused("message_belongs_to_another_application")
    questions = (
        list(
            Question.objects.select_for_update(of=("self",))
            .filter(message_links__approved_message_id=message.approved_message_id)
            .order_by("id")
        )
        if message.approved_message_id
        else []
    )
    prior = {
        "prior_trust_decision": message.trust_decision,
        "prior_status": message.status,
        "prior_exception_reason": message.exception_reason,
    }
    InboundMessage.objects.filter(pk=message.pk).update(
        application_id=application.pk,
        status=Inbound.AWAITING_PROCESSING,
        trust_decision="staff_associated",
    )
    for question in questions:
        if question.status in ANSWERABLE:
            QuestionReplyLink.objects.get_or_create(
                question=question,
                inbound_message=message,
                defaults={"state": "pending"},
            )
            refresh_question_status(question)
    if PendingAction.objects.filter(
        idempotency_key=f"{PROCESS_REPLY}:{message.public_id}"
    ).exists():
        raise Refused(
            "already_processed_once"
        )  # an exception message was never queued; anything else is a defect
    message.refresh_from_db()
    queue_processing(message, application)
    event(
        application,
        "inbound_associated_by_staff",
        {"message": str(message.public_id)},
        actor_type=ApplicationEvent.ActorType.STAFF,
        actor_ref=actor,
    )
    return {
        "message": str(message.public_id),
        "application": str(application.public_ref),
        "actor": actor,
        **prior,
    }


def retrust_held_reply(
    message_pk: int,
    *,
    apply: bool,
    approval_ref: str = "",
    actor_ref: str = RETRUST_ACTOR,
    actor_type: str = ApplicationEvent.ActorType.SYSTEM,
) -> str:
    """9kg.100 (owner decision 2026-12-01, 037): re-check one reply held as `reply_unverified` under the trust rule in
    force, from stored columns only (no mailbox access). Returns "released" (or "would_release" without `apply`), or
    the reason it stays held. A released reply goes through `admit_trusted_reply`, the collector's own step: a lapsed
    case reopens, the questions of the answered message are linked, processing is queued. Its staff item is resolved
    as `retrusted_by_rule` and the application gets an event. Like every decision here it never changes the verified
    identity, the recipient, an adoption or (beyond reopening a lapse) the stage. Lock order: application, questions,
    message (016 section 5). Two callers: the owner command (the defaults record `RETRUST_ACTOR` as a system actor) and
    Bob's standing backfill (a28.9, `workflow.standing_backfill`), which passes its own actor and its standing reference."""
    actor_ref, actor_type = authority.registered_actor(actor_ref, actor_type)
    seen = (
        InboundMessage.objects.filter(pk=message_pk)
        .values("application_id", "approved_message_id")
        .first()
    )
    if seen is None or seen["application_id"] is None:
        return "not_associated"
    with transaction.atomic():
        application = Application.objects.select_for_update(of=("self",)).get(
            pk=seen["application_id"]
        )
        questions = (
            list(
                Question.objects.select_for_update(of=("self",))
                .filter(message_links__approved_message_id=seen["approved_message_id"])
                .order_by("id")
            )
            if seen["approved_message_id"]
            else []  # a reply to a first-generation thread links no v2 question (bgl.6)
        )
        message = InboundMessage.objects.select_for_update(of=("self",)).get(
            pk=message_pk
        )
        if (message.status, message.exception_reason) != (
            Inbound.EXCEPTION,
            "reply_unverified",
        ):
            return "already_decided"
        if (message.application_id, message.approved_message_id) != (
            seen["application_id"],
            seen["approved_message_id"],
        ):
            return "changed_meanwhile"
        if message.classification != "human" or message.identity_state != "established":
            return "not_a_persons_reply"
        if application.stage in TERMINAL_STAGES:
            return "application_closed"
        from .staff_items import identity_held

        if (
            identity_held(application)
            or AutomationPause.objects.filter(
                subject_type="application", subject_id=application.public_ref
            ).exists()
        ):
            return "case_held"
        threaded = association.stored_thread_matches(message, application)
        # The sender is judged against the address verified now, not the flag stored at collection: an address
        # changed since then never inherits the old match. The stored flag must agree too.
        sender_ok = message.from_matches_verified_address and association.from_matches(
            [message.from_address] if message.from_address else [],
            verified_address(application),
        )
        decision = association.trust_decision(
            message.auth_evidence, sender_ok, threaded
        )
        if decision != association.TRUSTED:
            return f"still_{decision}"
        if PendingAction.objects.filter(
            idempotency_key=f"{PROCESS_REPLY}:{message.public_id}"
        ).exists():
            return "already_processed_once"  # an exception message was never queued; anything else is a defect
        if not apply:
            return "would_release"
        prior = {
            "prior_trust_decision": message.trust_decision,
            "prior_status": message.status,
            "prior_exception_reason": message.exception_reason,
        }
        stage_before = application.stage
        InboundMessage.objects.filter(pk=message.pk).update(
            trust_decision=association.TRUSTED
        )
        admit_trusted_reply(message, application, questions)
        effects = {
            "message": str(message.public_id),
            "rule": association.reply_trust_rule(),
            "auth_evidence": message.auth_evidence,
            "approval_ref": approval_ref,
            "reopened": application.stage != stage_before,
            **prior,
        }
        for item in StaffItem.objects.select_for_update(of=("self",)).filter(
            status=StaffItem.Status.OPEN,
            reason_code="reply_unverified",
            dedupe_key=f"inbound:{message.public_id}",
        ):
            resolve_item(
                item,
                code=RETRUSTED,
                actor_ref=actor_ref,
                effects=effects,
                actor_type=actor_type,
            )
        event(
            application,
            association.RETRUSTED_EVENT,
            effects,
            actor_type=actor_type,
            actor_ref=actor_ref,
        )
    return "released"
