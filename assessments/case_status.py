"""One case's communication timeline and status (039 slice H; the tracked replacement for the dev-box status wrapper).

Read-only. It merges what PostgreSQL already records about a case (inbound and outbound mail, approved messages,
questions and their reply links, reply readings, application events and staff items) into one time-ordered list.
PII-safe by default: codes, states, timestamps and digests only, never a body, a subject, an address or a note.
"""

from applications.models import Application


def _iso(value):
    return value.isoformat() if value else ""


def timeline(application) -> list:
    from correspondence.models import (
        ApprovedMessage,
        InboundMessage,
        OutboundMessage,
        Question,
        QuestionReplyLink,
        ReplyInterpretation,
        StaffItem,
    )

    from correspondence.reply_review import response_evidence_for

    rows = []

    def add(at, source, kind, **facts):
        rows.append({"at": _iso(at), "source": source, "kind": kind, **facts})

    incoming = list(InboundMessage.objects.filter(application=application))
    responses = response_evidence_for(
        application.pk, (m for m in incoming if m.classification == "human")
    )
    for m in incoming:
        add(
            m.received_at,
            "inbound",
            m.classification or "received",
            status=m.status,
            trust=m.trust_decision,
            from_verified=m.from_matches_verified_address,
            text_sha256=m.derived_text_sha256,
            response_evidence=responses.get(m.pk),
        )
    for m in ApprovedMessage.objects.filter(application=application):
        add(
            m.authorized_at,
            "approved_message",
            m.kind,
            authority=m.authority,
            disposition=m.disposition,
        )
    for m in OutboundMessage.objects.filter(application=application):
        add(
            m.sent_at or m.created_at,
            "outbound",
            m.template_key,
            status=m.status,
            attempt=m.attempt_number,
            filed_copy=m.filed_copy_state,
        )
    for q in Question.objects.filter(application=application):
        add(
            q.created_at,
            "question",
            q.status,
            approval=q.approval_state,
            criterion=q.criterion_id,
            round=q.round,
        )
    for link in QuestionReplyLink.objects.filter(question__application=application):
        add(link.updated_at, "reply_link", link.state, outcome=link.outcome)
    for ri in ReplyInterpretation.objects.filter(application=application):
        add(
            ri.started_at, "interpretation", ri.status, code=ri.code, attempt=ri.attempt
        )
    for e in application.events.all():
        add(e.occurred_at, "event", e.kind, actor_type=e.actor_type)
    for s in StaffItem.objects.filter(application=application):
        add(s.opened_at, "staff_item", s.reason_code, status=s.status)
    rows.sort(key=lambda r: (r["at"], r["source"], r["kind"]))
    return rows


def summary(application) -> dict:
    from correspondence.models import StaffItem

    from config.onboarding_outcomes import case_explanation, with_origin

    conditions = case_explanation(application)
    return {
        "reference": application.reference,
        "stage": application.stage,
        "applied": _iso(application.created_at),
        "contact_verified": _iso(application.contact_verified_at),
        "origin": with_origin(Application.objects.filter(pk=application.pk))
        .values_list("onboarding_origin", flat=True)
        .get(),
        "classification": conditions[0]["code"],
        "state": conditions[0]["kind"],
        "obligations": conditions,
        "open_staff_items": sorted(
            StaffItem.objects.filter(
                application=application, status=StaffItem.Status.OPEN
            ).values_list("reason_code", flat=True)
        ),
    }


def find(reference: str) -> Application:
    return Application.objects.get(reference=reference.strip().upper())
