"""Bob answers applicant email from the approved knowledge base (039 slice F; config.authority).

`enqueue(application, message)` is called by `correspondence.processing.ProcessReply` through the code-fixed seam
`CATALYST_AGENT_REPLY_ENQUEUE` (correspondence never imports assessments) for every trusted human reply while
`CATALYST_AGENT_CORRESPONDENCE_ACTIVATION` is at least 1 and the authority matrix permits the agent to answer. One
`agent_reply` action per reply derivative. The handler:

1. pre-call transaction (application and message locked, lease fenced): the reply is still the same derivative and
   still trusted, the case is open and unpaused, the model may be used and the shared daily request budget allows the
   three passes; an `AgentReply` row is recorded before any call (it counts against the budget);
2. the model passes, outside any transaction, under a `LeaseKeeper`, through `agent.run_checked`
   (`assessments.respond`): read the email (intent and the applicant's own questions); for a question or a request
   for help, select the established knowledge entries deterministically (`correspondence.knowledge.select`); when the entire message is covered, use an exact established answer for a recognized standalone question, or
   draft and check a reply containing only complete approved entries;
3. the record transaction. At level 1 (shadow) the reading is recorded and nothing else happens. At level 2:
   - an exact or checked answer to fully covered questions is frozen as an `agent_answer` message (authority `agent`,
     signed as Bob with the disclosure line, the cited entry ids and versions and the knowledge digest in its
     reproducible inputs) and queued on the normal sender, within the per-application daily cap; the reply's review
     item is resolved when the reply answers no question of ours (otherwise the interpretation path still owns it);
   - a legal question, a withdrawal (the model's label or a deterministic keyword in the applicant's own text), a
     question no established entry covers or that also touches an unapproved topic, a draft the model could not
     ground, a check that did not pass, or a checked draft that states a number, price, date or commitment no cited
     entry states (`respond.grounding_problems`) becomes a Tier 3 staff item `agent_<code>` (039 section 4) with an
     `agent_escalated` event that states the facts, the policy, what was attempted, the recommendation and the
     decision required; the reply and its review item stay open for the person;
   - an answer, a correction or anything else is recorded; the existing paths handle it.

Only complete established knowledge entries leave. A model-selected answer also requires the checking pass. A failure of the model or
the budget leaves the reply with staff exactly as before, with the reason recorded.
"""

import logging
import re
import unicodedata
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models.functions import Now, TruncDate

from applications.models import Application, ApplicationEvent
from applications.reference import with_reference
from accounts import principals
from config import authority
from correspondence import knowledge, reply_review
from correspondence.messages import verified_address
from correspondence.models import (
    AgentReply,
    ApprovedMessage,
    InboundMessage,
    QuestionReplyLink,
    StaffItem,
)
from correspondence.rendering import canonical_digest, first_name
from correspondence.staff_items import (
    event,
    hard_bounce_open,
    identity_held,
    open_item,
    resolve_item,
)
from workflow import ledger
from workflow.keeper import LeaseKeeper, attempt_bound
from workflow.models import AutomationPause, PendingAction


logger = logging.getLogger(__name__)
Status = PendingAction.Status
KIND = "agent_reply"
POLICY = "correspondence"
ACTOR = authority.actor_ref(POLICY)
SUBJECT = "Your question about your Intent Solutions request"
DISCLOSURE = (
    "Bob is Intent Solutions' automated onboarding agent. Anything Bob cannot answer from our published "
    "program information goes to a person."
)
SIGNATURE = "Kind regards,\nBob\nOnboarding agent, Intent Solutions"
TERMINAL = ("declined", "withdrawn", "closed")
ANSWER_INTENTS = ("question", "help")
# N2 (security review): words that send an email to a person before any draft, whatever the model labelled it.
LEGAL_WORDS = (
    "indemn",
    "liabil",
    "liable",
    "clause",
    "terms",
    "negotiat",
    "amend",
    "contract",
    "subcontract",
    "illegal",
    "unlawful",
    "user agreement",
    "non-disclosure",
    "lawyer",
    "attorney",
    "legal",
)
WITHDRAWAL_WORDS = (
    "withdraw",
    "not proceed",
    "not continue",
    "delete my data",
    "delete my information",
    "remove my data",
    "unsubscribe",
)


def _starts_a_word(words) -> re.Pattern:
    """Each entry is the start of a word or phrase. Matching it anywhere in the text made "reliable" and "reliability"
    count as "liable" and "liabil", and a reply about a dependable system went to a person as a question about
    agreement terms (2026-12-04)."""
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + ")")


_LEGAL = _starts_a_word(LEGAL_WORDS)
_NDA = re.compile(r"\bndas?\b")
# "in terms of cost" is ordinary prose, not a question about the terms of an agreement
_NOT_LEGAL = re.compile(
    r"\b(?:in terms of (?:use cases?|service reliability)|"
    r"in terms of(?! (?:service|use)\b)|api contract test(?:s|ing)?)\b"
)


def keyword_escalation(text: str) -> str:
    """The Tier 3 code a word in the applicant's own text forces, or ""."""
    normalized = unicodedata.normalize("NFKC", text or "").casefold()
    lowered = " ".join(
        "".join(c for c in normalized if unicodedata.category(c) != "Cf").split()
    )
    if any(term in lowered for term in WITHDRAWAL_WORDS):
        return "withdrawal"
    if _NDA.search(lowered) or _LEGAL.search(_NOT_LEGAL.sub(" ", lowered)):
        return "legal_interpretation"
    return ""


# 039 section 4: what each hand-off asks of a person. Codes and fixed sentences only; never applicant text.
ESCALATIONS = {
    "legal_interpretation": (
        "The applicant asks about agreement terms; the agent never interprets or negotiates them.",
        "Reply personally, with counsel where needed.",
        "How to answer the applicant's question about agreement terms.",
    ),
    "withdrawal": (
        "The applicant says they do not want to continue.",
        "Send the one-time withdrawal confirmation link and a short acknowledgment.",
        "Whether to send the withdrawal confirmation link.",
    ),
    "outside_authority": (
        "The applicant asks something no established knowledge entry answers, or the drafted answer did not pass "
        "its check.",
        "Answer the uncovered questions personally, then consider an approved knowledge entry for them.",
        "The answer to the questions the agent could not answer.",
    ),
    "operational_blocker": (
        "The agent did not send an answer: its wording differed from the complete approved entries, "
        "or a delivery, identity, pause or daily-limit safeguard intervened.",
        "Send the answer personally or clear the blocker.",
        "How the applicant gets their answer.",
    ),
}


def activation() -> int:
    return int(getattr(settings, "CATALYST_AGENT_CORRESPONDENCE_ACTIVATION", 0) or 0)


def enabled() -> bool:
    return activation() >= 1 and principals.delegated("answer_from_knowledge_base")


def enqueue(application, message) -> PendingAction | None:
    """Inside the reply's processing transaction: one action per reply derivative, none when inactive."""
    if not enabled() or message.classification != "human":
        return None
    if message.trust_decision != "trusted":
        return None  # a staff-associated or unverified reply is never read by the agent
    action, _ = PendingAction.objects.get_or_create(
        idempotency_key=f"{KIND}:{message.public_id}:{message.derived_text_sha256[:16]}",
        defaults={
            "kind": KIND,
            "subject_type": "application",
            "subject_id": application.public_ref,
            "input_ref": f"{message.public_id}:{message.derived_text_sha256}",
            "max_attempts": 2,
        },
    )
    return action


def answered_today(application) -> int:
    return (
        AgentReply.objects.filter(
            application=application, status=AgentReply.Status.ANSWERED
        )
        .annotate(day=TruncDate("finished_at"))
        .filter(day=TruncDate(Now()))
        .count()
    )


def compose(application, body: str) -> str:
    return (
        f"Hello {first_name(application.display_name)},\n\n{body.strip()}\n\n"
        f"{SIGNATURE}\n\n{DISCLOSURE}\n"
    )


def escalate(application, message, row, code: str, attempted: list) -> StaffItem:
    facts, recommendation, decision = ESCALATIONS[code]
    item = open_item(
        f"agent_{code}", f"inbound:{message.public_id}", application=application
    )
    event(
        application,
        "agent_escalated",
        {
            "message": str(message.public_id),
            "reply": str(row.public_id),
            "code": code,
            "facts": facts,
            "policy": "039 section 4; config.authority version "
            + str(authority.VERSION),
            "attempted": attempted,
            "recommendation": recommendation,
            "decision_required": decision,
        },
        actor_type=ApplicationEvent.ActorType.AGENT,
        actor_ref=ACTOR,
    )
    return item


def freeze_answer(application, message, result):
    """Authorize the exact facts, whole source, current case and recipient at the frozen-message boundary."""
    from correspondence.outbound import enqueue_send
    from . import respond

    reading = result["reading"].output
    questions = reading.applicant_questions
    attempted = ["read", "knowledge_selection"]
    entry = knowledge.reviewed_entry(questions)
    if entry is None or entry not in result["entries"]:
        return None, "outside_authority", attempted
    cited = [entry]
    if result.get("exact"):
        attempted.append("exact_approved_answer")
        if message.derived_text.strip() != questions[0].strip():
            return None, "outside_authority", attempted
        body, method = entry.answer, "exact_question"
    else:
        draft, check = result["draft"], result["check"]
        attempted.append("draft")
        if draft is None or draft.output.unanswerable:
            return None, "outside_authority", attempted
        attempted.append("check")
        if check is None or check.output.verdict != "pass":
            return None, "outside_authority", attempted
        if draft.output.cites != [entry.id]:
            return None, "outside_authority", attempted
        body, method = draft.output.body, "checked_entries"

    if (
        reading.intent not in ANSWER_INTENTS
        or any(a.outcome != "not_addressed" for a in reading.answers)
        or result["uncovered"]
        or keyword_escalation(message.derived_text)
        or not _whole_question(application, message, questions)
    ):
        return None, "outside_authority", attempted
    if (
        knowledge.approved_text(cited) != body
        or respond.body_problems(body, cited)
        or respond.grounding_problems(body, cited)
    ):
        return None, "operational_blocker", [*attempted, "grounding_screen"]

    recipient = verified_address(application)
    if (
        not enabled()
        or activation() != 2
        or recipient is None
        or hard_bounce_open(application)
        or identity_held(application)
        or application.stage in TERMINAL
        or AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists()
    ):
        return None, "operational_blocker", attempted
    text = compose(application, body)
    subject = with_reference(SUBJECT, application.reference)
    approved = ApprovedMessage.objects.create(
        kind=ApprovedMessage.Kind.AGENT_ANSWER,
        application=application,
        recipient=recipient,
        frozen_subject=subject,
        frozen_body=text,
        content_sha256=canonical_digest(subject, text),
        authorized_by=ACTOR,
        authority=ApprovedMessage.Authority.AGENT,
        reproducible_inputs={
            "knowledge": [e.ref for e in cited],
            "knowledge_digest": knowledge.digest(),
            "authority_version": authority.VERSION,
            "reply": str(message.public_id),
            "check": "pass" if method == "checked_entries" else "exact_question",
            "grounding": knowledge.GROUNDING_VERSION,
        },
    )
    enqueue_send(approved, 0)
    return approved, "", attempted


def _whole_question(application, message, questions):
    return (
        message.auto_markers.get("full_plain_reply") is True
        and reply_review.reviewable(message, application)
        and knowledge.covers_whole_message(message.derived_text, questions)
    )


class AgentReplyAction:
    kind = KIND
    automated = True  # a pause holds it
    redeliverable = (
        True  # within its attempt bound; every attempt is recorded before its call
    )

    def lock_subject(self, claim) -> None:
        Application.objects.select_for_update(of=("self",)).filter(
            public_ref=claim.subject_id
        ).first()
        InboundMessage.objects.select_for_update(of=("self",)).filter(
            public_id=claim.input_ref.split(":")[0]
        ).first()

    def record(self, claim, kind, data) -> None:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        event(application, kind, data, actor_ref=f"pending_action:{claim.id}")
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            AgentReply.objects.filter(
                message__public_id=claim.input_ref.split(":")[0], status="started"
            ).update(
                status=AgentReply.Status.UNAVAILABLE,
                code="handler_error",
                finished_at=Now(),
            )

    def run(self, claim) -> None:
        from . import agent

        try:
            with transaction.atomic():
                self.lock_subject(claim)
                ledger.fence(claim)
                early, prepared = self.precall(claim)
                if early is not None:
                    status, code, *wait = early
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
        row, request, names = prepared
        try:
            with LeaseKeeper(claim, max_seconds=attempt_bound(row.reserved_requests)):
                result = self.passes(request, names, row.application_id)
        except ledger.LeaseLost:
            return
        except (
            agent.ModelUnavailable,
            agent.InvalidOutput,
            agent.BudgetStop,
            agent.ProviderError,
        ) as exc:
            code = exc.code if isinstance(exc, agent.InvalidOutput) else str(exc)
            problems = list(getattr(exc, "problems", []))[:16]
            if isinstance(exc, agent.ProviderError):
                code = f"provider_{exc}"
            retry = not claim.final and (
                code == "invalid_output_after_repair" or code.startswith("provider_")
            )
            ledger.finish(
                claim,
                self,
                status=Status.QUEUED if retry else Status.DONE,
                error=code[:64],
                due_in=ledger.retry_delay(claim.attempt) if retry else None,
                write=lambda: AgentReply.objects.filter(
                    pk=row.pk, status="started"
                ).update(
                    status=AgentReply.Status.UNAVAILABLE,
                    code=code[:64],
                    # fixed reason codes only (agent.InvalidOutput), never the model's words
                    provenance={"problems": problems},
                    finished_at=Now(),
                ),
            )
            return
        ledger.finish(
            claim,
            self,
            status=Status.DONE,
            write=lambda: self._record(row, request, result),
        )

    def precall(self, claim):
        from correspondence.processing import (
            InterpretRequest,
            QuestionRef,
            quoted_ranges,
        )

        from . import agent, interpret, rate_limits, snapshot
        from . import pack as packs
        from .quotas import exceeds

        message_ref, _, digest = claim.input_ref.partition(":")
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        message = InboundMessage.objects.filter(public_id=message_ref).first()
        if (
            application is None
            or message is None
            or message.application_id != application.pk
        ):
            return (Status.FAILED, "message_not_found"), None
        if not enabled():
            return (Status.CANCELLED, "agent_correspondence_not_active"), None
        if application.stage in TERMINAL:
            return (Status.CANCELLED, "application_closed"), None
        if AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists():
            return (Status.QUEUED, "automation_paused"), None
        AgentReply.objects.filter(message=message, status="started").update(
            status=AgentReply.Status.UNAVAILABLE, code="interrupted", finished_at=Now()
        )
        if message.derived_text_sha256 != digest:
            return (Status.DONE, "text_changed"), None
        if message.trust_decision != "trusted" or message.classification != "human":
            return (Status.DONE, "ineligible"), None
        attempt = AgentReply.objects.filter(message=message).count() + 1
        requests = 3 * agent.approval.REQUESTS_PER_ATTEMPT
        refusal = ""
        try:
            agent.build_model(agent.approval.Use.current("agent_interpretation"))
        except (agent.ModelUnavailable, packs.PackRefused) as exc:
            refusal = str(exc)[:64] or type(exc).__name__
        if not refusal:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(%s)", [interpret.GLOBAL_LOCK]
                )
            if exceeds(
                interpret.daily_requests_used() + requests,
                settings.CATALYST_ASSESSMENT_DAILY_REQUESTS,
            ):
                refusal = "daily_request_budget"
            elif exceeds(
                interpret._today(AgentReply, application) + requests,
                settings.CATALYST_AGENT_DAILY_REQUESTS_PER_APPLICATION,
            ):
                # one applicant's mail cannot spend everyone else's budget (the interpreter's rule, 3B.3 review)
                refusal = "application_daily_request_budget"
        if refusal:
            AgentReply.objects.create(
                message=message,
                application=application,
                attempt=attempt,
                text_sha256=message.derived_text_sha256,
                status=AgentReply.Status.UNAVAILABLE,
                code=refusal,
                finished_at=Now(),
            )
            return (Status.DONE, refusal), None
        delay = rate_limits.reserve(
            requests,
            requests * settings.CATALYST_ASSESSMENT_REQUEST_TIMEOUT_SECONDS,
            commit=False,
        )
        if delay:
            return (Status.QUEUED, "provider_rate_limited", delay), None
        row = AgentReply.objects.create(
            message=message,
            application=application,
            attempt=attempt,
            text_sha256=message.derived_text_sha256,
            reserved_requests=requests,
        )
        interpret.record_usage()
        links = list(
            QuestionReplyLink.objects.filter(inbound_message=message, state="pending")
            .select_related("question")
            .order_by("question_id")
        )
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
                QuestionRef(
                    str(link.question.public_id),
                    link.question.text,
                    link.question.requires_evidence,
                )
                for link in links
            ),
            quoted=tuple(quoted_ranges(message.derived_text)),
            sent_body=sent,
        )
        return None, (row, request, snapshot._names(application))

    def passes(self, request, names, application_id) -> dict:
        """The model passes; outside any transaction. Returns what the record step needs."""
        from . import interpret, respond

        def permitted_call(minimum_level):
            return (
                activation() >= minimum_level
                and enabled()
                and InboundMessage.objects.filter(
                    public_id=request.message_id,
                    application_id=application_id,
                    derived_text_sha256=request.text_sha256,
                    classification="human",
                    trust_decision="trusted",
                )
                .exclude(application__stage__in=TERMINAL)
                .exclude(
                    application__public_ref__in=AutomationPause.objects.filter(
                        subject_type="application"
                    ).values("subject_id")
                )
                .exists()
            )

        if not permitted_call(1):
            from . import agent

            raise agent.ModelUnavailable("agent_authority_unavailable")
        reading = respond.read(request, names)
        out = {
            "reading": reading,
            "entries": (),
            "uncovered": (),
            "draft": None,
            "check": None,
        }
        intent = reading.output.intent
        questions = list(reading.output.applicant_questions)
        out["keyword"] = keyword_escalation(
            " ".join([interpret._visible(request), *questions])
        )
        if (
            activation() < 2
            or out["keyword"]
            or intent not in ANSWER_INTENTS
            or not questions
        ):
            return (
                out  # shadow reads only: no draft is paid for that could never be sent
            )
        entries, uncovered = knowledge.select(questions)
        out["entries"], out["uncovered"] = entries, uncovered
        if uncovered or not entries or not permitted_call(2):
            return out
        message = InboundMessage.objects.select_related("application").get(
            public_id=request.message_id
        )
        if any(
            a.outcome != "not_addressed" for a in reading.output.answers
        ) or not _whole_question(message.application, message, questions):
            out["uncovered"] = questions
            return out
        entry = knowledge.reviewed_entry(questions)
        if entry is None or entry not in entries:
            out["uncovered"] = questions
            return out
        if message.derived_text.strip() == questions[0].strip():
            out["exact"] = True
            return out
        out["entries"] = (entry,)
        draft = respond.draft(questions, (entry,), names)
        out["draft"] = draft
        if draft.output.unanswerable or not permitted_call(2):
            return out
        cited = [e for e in entries if e.id in set(draft.output.cites)]
        out["check"] = respond.check(questions, cited, names, draft.output.body)
        return out

    def _record(self, row, request, result) -> None:
        message = InboundMessage.objects.select_for_update(of=("self",)).get(
            pk=row.message_id
        )
        application = Application.objects.select_for_update(of=("self",)).get(
            pk=row.application_id
        )
        reading = result["reading"]
        intent = reading.output.intent
        outcomes = [
            result[k] for k in ("reading", "draft", "check") if result[k] is not None
        ]
        provenance = {
            "model_id": reading.model_id[:100],
            "provider": reading.provider,
            "usage": [[o.requests, o.input_tokens + o.output_tokens] for o in outcomes],
            "authority_version": authority.VERSION,
            "knowledge_digest": knowledge.digest(),
        }

        def finish(status, code="", **fields):
            AgentReply.objects.filter(pk=row.pk, status="started").update(
                status=status,
                intent=intent,
                code=code,
                provenance=provenance,
                finished_at=Now(),
                **fields,
            )

        if (
            not enabled()
            or AutomationPause.objects.filter(
                subject_type="application", subject_id=application.public_ref
            ).exists()
        ):
            return finish(AgentReply.Status.UNAVAILABLE, "agent_authority_unavailable")
        if (
            message.trust_decision != "trusted"
            or message.application_id != application.pk
        ):
            return finish(AgentReply.Status.UNAVAILABLE, "message_not_trusted")
        if message.derived_text_sha256 != request.text_sha256:
            return finish(AgentReply.Status.UNAVAILABLE, "text_changed")
        if application.stage in TERMINAL:
            return finish(AgentReply.Status.RECORDED, "application_closed")
        event(
            application,
            "agent_reply_read",
            {
                "message": str(message.public_id),
                "reply": str(row.public_id),
                "intent": intent,
            },
            actor_type=ApplicationEvent.ActorType.AGENT,
            actor_ref=ACTOR,
        )
        if activation() < 2:
            return finish(AgentReply.Status.SHADOW, "shadow")
        attempted = ["read"]
        code = ""
        if intent == "withdrawal":
            code = "withdrawal"
        elif result.get("keyword"):  # N2: the words decide, not the model's label
            attempted.append("keyword_screen")
            code = result["keyword"]
        elif intent == "legal":
            code = "legal_interpretation"
        elif intent in ANSWER_INTENTS and reading.output.applicant_questions:
            attempted.append("knowledge_selection")
            limit = getattr(settings, "CATALYST_AGENT_REPLIES_PER_APPLICATION_DAILY", 0)
            approved = None
            if result["uncovered"] or not result["entries"]:
                code = "outside_authority"
            elif type(limit) is not int or answered_today(application) >= limit:
                code = "operational_blocker"
                if type(limit) is int:
                    provenance["mail_hold_cause"] = "answer_daily_cap"
            else:
                approved, code, attempted = freeze_answer(application, message, result)
            if approved is not None:
                refs = approved.reproducible_inputs["knowledge"]
                finish(
                    AgentReply.Status.ANSWERED, entries=refs, approved_message=approved
                )
                event(
                    application,
                    "agent_answer_queued",
                    {
                        "message": str(message.public_id),
                        "reply": str(row.public_id),
                        "send_ref": str(approved.send_ref),
                        "knowledge": refs,
                    },
                    actor_type=ApplicationEvent.ActorType.AGENT,
                    actor_ref=ACTOR,
                )
                if reply_review.needs_personal_review(application, message):
                    return None
                self._settle_review(message, approved)
                return None
        if code:
            item = escalate(application, message, row, code, attempted)
            finish(AgentReply.Status.ESCALATED, code, staff_item_id=item.pk)
            # The reply stays undecided and its review item open: a person answers it, the Tier 3 item says why.
            return None
        return finish(AgentReply.Status.RECORDED, "nothing_to_send")

    @staticmethod
    def _settle_review(message, approved) -> None:
        """The reply's review item says what a person still has to do: when the reply answers no question of ours,
        the agent's answer (or its Tier 3 item) replaces it; otherwise the interpretation path still owns it."""
        if QuestionReplyLink.objects.filter(
            inbound_message=message, state="pending"
        ).exists():
            return
        # The reply asked us something and answered nothing of ours: it is decided now (the D4 close, by the agent).
        InboundMessage.objects.filter(
            pk=message.pk, status=InboundMessage.Status.AWAITING_PROCESSING
        ).update(status=InboundMessage.Status.PROCESSED, processed_at=Now())
        for item in StaffItem.objects.filter(
            application_id=message.application_id,
            reason_code="reply_needs_review",
            dedupe_key=f"inbound:{message.public_id}",
            status=StaffItem.Status.OPEN,
        ):
            resolve_item(
                item,
                code="agent_answer_queued",
                effects={"send_ref": str(approved.send_ref)},
                actor_ref=ACTOR,
                actor_type=ApplicationEvent.ActorType.AGENT,
            )
