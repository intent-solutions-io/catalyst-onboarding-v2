"""Native evidence for first NDA handoff, service-mode envelopes and signing rounds.

The first NDA is the original case. A later agreement of the same case (the User Agreement)
uses the same provider evidence, bound to its own kind and the case's completed history.
"""

import hashlib
import hmac
import re

from django.conf import settings
from django.db.models import Q

from agreements.completion import (
    details_confirmed,
    latest_details_ref,
    referenced,
    stopped,
)
from agreements.services import template_digest
from agreements.template_versions import approved_version
from applications import notices
from applications.identity import email_key
from applications.models import Application, MemberAgreementOnFile, Stage
from config.backup import RESTORE_HOLD
from correspondence.models import (
    AddressChange,
    AddressRetention,
    InboundMessage,
    OutboundMessage,
)
from correspondence.staff_items import holding_items
from firstgen.agreements import unadopted
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_guard import earlier_journey, unreconciled_repeat
from workflow.onboarding_receipts import digest
from workflow.onboarding_sources import (
    NDA_STEPS,
    REMIND_SIGNING,
    SIGNING_STEPS,
    Held,
    awaiting_release,
)
from workflow.onboarding_signing import prior_links


def current_template(kind):
    version = approved_version(kind)
    return template_digest(version) if version else None


def nda_template():
    return current_template("nda")


def protected(app):
    pending_mail = InboundMessage.objects.filter(
        Q(application=app)
        | Q(approved_message__application=app)
        | Q(from_normalized=app.email_key),
        status__in=("received", "awaiting_processing", "exception"),
    ).exclude(classification__in=("own_copy", "automatic"))
    return (
        pending_mail.exists()
        or app.withdrawals.filter(
            state__in=("pending", "sent", "used", "uncertain")
        ).exists()
        or holding_items(app).exists()
        or AddressChange.unsettled()
        .filter(Q(application=app) | Q(new_address__iexact=app.email_key))
        .exists()
        or AddressRetention.objects.filter(application=app, state="pending").exists()
        or AutomationPause.objects.filter(
            Q(subject_type="application", subject_id=app.public_ref)
            | Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
        ).exists()
        or stopped(app)
    )


def _adopted_version(decision):
    """The adopted version as the caller loaded it, or (dy7.9.2) only the two columns checked, never the submitted
    answers: the source role cannot read them."""
    from applications.models import SubmissionVersion

    if type(decision).adopted_version.is_cached(decision):
        return decision.adopted_version
    return SubmissionVersion.objects.only("origin", "application_id").get(
        pk=decision.adopted_version_id
    )


# dy7.9.2: the decision columns the admission reads; never its rationale, reasons or inputs.
DECISION_FIELDS = (
    "application_id",
    "outcome",
    "public_id",
    "actor_ref",
    "adopted_version_id",
    "created_at",
    "policy_ref",
    "decision_digest",
)


def admission_problem(app, decision):
    """Case-level admission invariants shared by the first NDA and every continuation.

    A reason code, or "" when this exact native case was admitted once, from its own form
    submission, by a recorded actor, with no other person's history attached to it.
    """
    checks = (
        (
            "contact_unverified",
            lambda: (
                not app.contact_verified_at or email_key(app.email) != app.email_key
            ),
        ),
        ("decision_actor_missing", lambda: not decision.actor_ref),
        (
            "decision_not_single",
            lambda: app.qualification_decisions.exclude(pk=decision.pk).exists(),
        ),
        (
            "decision_version_foreign",
            lambda: (
                _adopted_version(decision).origin != "form"
                or _adopted_version(decision).application_id != app.pk
            ),
        ),
        ("first_generation_history", lambda: app.first_generation_records.exists()),
        (
            "decision_adoption_missing",
            lambda: (
                not app.adoptions.filter(
                    submission_version_id=decision.adopted_version_id
                ).exists()
            ),
        ),
        (
            "prior_journey",
            lambda: earlier_journey(app) or unreconciled_repeat(app),
        ),
        (
            "identity_shared",
            lambda: (
                Application.objects.filter(email_key=app.email_key)
                .exclude(pk=app.pk)
                .exists()
            ),
        ),
        (
            "existing_member",
            lambda: MemberAgreementOnFile.objects.filter(
                email_key=app.email_key
            ).exists(),
        ),
        ("member_reference", lambda: bool(referenced(app))),
    )
    for reason, failed in checks:
        if failed():
            return reason
    return ""


def admitted_case(app, decision=None):
    """(decision, activation) for a natively admitted case; raises ValueError(reason)."""
    if decision is None:
        decision = app.qualification_decisions.only(*DECISION_FIELDS).get(
            outcome="admit"
        )
    reason = admission_problem(app, decision)
    if reason:
        raise ValueError(reason)
    activation = app.events.get(
        kind="agreements_activated", occurred_at__gte=decision.created_at
    )
    auth = activation.data
    owner_activation = (
        activation.actor_type == "system"
        and activation.actor_ref == "owner_command"
        and auth.get("activation_version") in (1, "1")
    )
    bound_decision = (
        activation.actor_ref == decision.actor_ref
        and auth.get("mode") == "production_workflow"
        and auth.get("decision") == str(decision.public_id)
        and auth.get("approval_ref") == decision.policy_ref
        and auth.get("activation_version") == 1
    )
    if not auth.get("approval_ref") or not (owner_activation or bound_decision):
        raise ValueError("NDA handoff activation missing")
    return decision, activation


def _admission(app):
    decision, activation = admitted_case(app)
    version = approved_version("nda")
    if (
        protected(app)
        or unadopted(app, "nda")
        or app.provisioning_requests.exists()
        or version is None
        or not version.approved_by
        or not version.approved_at
        or not details_confirmed(app, version.agreement_type)
    ):
        raise ValueError("initial NDA handoff unresolved")
    return (
        decision,
        version,
        {
            "decision": str(decision.public_id),
            "decision_digest": decision.decision_digest,
            "activation": activation.pk,
            "template": template_digest(version),
            "details": latest_details_ref(app, version.agreement_type),
        },
    )


def nda_evidence(action, app):
    decision, _, evidence = _admission(app)
    if (
        action.kind != "issue_nda"
        or action.subject_type != "application"
        or action.subject_id != app.public_ref
        or not (action.status == "queued" or awaiting_release(action))
        or action.attempts != 0
        or action.idempotency_key != f"issue_nda:{app.public_ref}"
        or action.input_ref != str(decision.public_id)
        or app.stage != Stage.ADMITTED
        or app.events.filter(kind="agreements_started").exists()
        or app.agreements.exists()
    ):
        raise ValueError("initial NDA handoff unresolved")
    return evidence


def writer_tag(tenant):
    """Worker-only check of the credential/route enrolled for this tenant. Publishers receive no secret."""
    token = settings.CATALYST_AGREEMENT_PROVIDER_TOKEN
    if not token or not re.fullmatch("[0-9a-f]{64}", tenant):
        return ""
    audience = digest(
        [
            "documenso-native-writer-v1",
            tenant,
            settings.CATALYST_AGREEMENT_PROVIDER_URL.rstrip("/"),
            settings.CATALYST_AGREEMENT_PROVIDER_ADDRESS,
            settings.CATALYST_AGREEMENT_PROVIDER_CA_FILE,
        ]
    )
    return hmac.new(
        token.encode(), audience.encode("ascii"), hashlib.sha256
    ).hexdigest()


def first_provider_action(instance, effect, action_id):
    """Only the original native child of the instance's issuing action uses the new scope.

    The first NDA was issued by issue_nda; a later agreement by the case's advance. Preserve
    separately reconciled paths (other distribution modes, reminders, reissues).
    """
    if (
        effect == REMIND_SIGNING
        or settings.CATALYST_AGREEMENT_DISTRIBUTION != "service"
        or not action_id
    ):
        return False
    case = instance.application
    ref = str(instance.public_id)
    key = (
        f"{effect}:{ref}:{instance.external_key if effect == 'create_agreement' else 0}"
    )
    if not PendingAction.objects.filter(
        pk=action_id,
        kind=effect,
        input_ref=ref,
        subject_type="application",
        subject_id=case.public_ref,
        idempotency_key=key,
    ).exists():
        return False
    if instance.agreement_type.key != "nda":
        from workflow.onboarding_continuation import issuing_advance

        return issuing_advance(instance) is not None
    issue = PendingAction.objects.filter(
        kind="issue_nda",
        subject_type="application",
        subject_id=case.public_ref,
        idempotency_key=f"issue_nda:{case.public_ref}",
        status="done",
    ).first()
    if not issue:
        return False
    origin = f"pending_action:{issue.pk}"
    return case.events.filter(
        kind="agreement_instance_created", actor_ref=origin, data__instance=ref
    ).exists()


def _numbered_action(instance, effect, action_id):
    """Return a canonical due round anchored to the instance's original native send."""
    from agreements.signing_reminder import last_number

    ref = str(instance.public_id)
    rows = PendingAction.objects.filter(
        subject_type="application",
        subject_id=instance.application.public_ref,
    )
    current = (
        rows.filter(pk=action_id, kind=effect)
        .values_list("input_ref", "idempotency_key")
        .first()
    )
    if not current:
        return None
    value, key = current
    match = re.fullmatch(re.escape(f"{effect}:{ref}:") + "([1-9][0-9]*)", key)
    if not match:
        return None
    n = int(match[1])
    if value != (f"{ref}:{n}" if effect == REMIND_SIGNING else ref) or n > last_number(
        instance
    ):
        return None
    first = (
        rows.filter(
            kind="send_signing_link",
            input_ref=ref,
            status="done",
            idempotency_key=f"send_signing_link:{ref}:0",
        )
        .values_list("pk", flat=True)
        .first()
    )
    return n if first_provider_action(instance, "send_signing_link", first) else None


def _due_round(instance, series, sent_at):
    """Do not let a re-dated timer or a restored copy shorten the promised interval."""
    from agreements.signing_reminder import returns
    from correspondence.cadence import signing_reminder_days
    from workflow import business_days

    days = signing_reminder_days(instance)
    now = business_days.db_now()
    if sent_at > now:
        raise ValueError("future signing delivery")
    # A recorded return after a closing note requests an immediate link.
    returned = returns(instance).first()
    if returned and returned.data.get("n") == series:
        message = returned.data.get("message")
        if (
            type(returned.data["n"]) is not int
            or returned.actor_type != "system"
            or not isinstance(message, str)
            or returned.actor_ref != f"inbound:{message}"
            or not sent_at <= returned.occurred_at <= now
            or not instance.application.inbound_messages.filter(
                public_id=message
            ).exists()
        ):
            raise ValueError("unverified signing return")
        return ("return", returned.pk)
    if days <= 0 or business_days.after(sent_at, days) > now:
        raise ValueError("signing reminder not due")
    return ("business_days", days)


def _cancelled_copies(app, skipped, history):
    """A skip only accounts for a prior, completed instrument's exact pre-SMTP cancellation."""
    if not skipped:
        return []
    completed = {item["instance"] for item in history if item["status"] == "completed"}
    proof = []
    for (ref, series), (actor, attempt, reason) in sorted(skipped.items()):
        rows = PendingAction.objects.filter(
            subject_type="application",
            subject_id=app.public_ref,
            status="cancelled",
            kind="send_signing_link",
            input_ref=ref,
            idempotency_key=f"send_signing_link:{ref}:{series}",
            attempts=attempt,
            last_error=reason,
            completed_at__isnull=False,
        )
        pk = rows.values_list("pk", flat=True).first()
        if (
            ref not in completed
            or not pk
            or actor != f"pending_action:{pk}"
            or OutboundMessage.objects.filter(pending_action_id=pk).exists()
        ):
            raise ValueError("unverified signing cancellation")
        proof.append((ref, series, actor, attempt, reason))
    return proof


def _signing_history(app, instance, effect, series, history):
    """Reconcile system events with exact completed ledger rows and native accepted sends.

    The correspondence role independently matches the attempt number, recipient,
    message key and Sent inventory. It has no access to ledger keys or subjects.
    """
    ref = str(instance.public_id)
    kinds = {item["instance"]: item["kind"] for item in history}
    kinds[ref] = instance.agreement_type.key
    sent, queued, skipped = prior_links(app.pk, kinds, ref, effect, series)
    expected = {
        actor: ("send_signing_link", instrument, f"send_signing_link:{instrument}:{n}")
        for (instrument, n), (actor, _) in sent.items()
    }
    expected.update(
        {
            actor: (
                REMIND_SIGNING,
                f"{instrument}:{n}",
                f"remind_signing:{instrument}:{n}",
            )
            for (instrument, n), actor in queued.items()
        }
    )
    rows = PendingAction.objects.filter(
        subject_type="application",
        subject_id=app.public_ref,
        status="done",
        kind__in=SIGNING_STEPS,
    ).values_list("pk", "kind", "input_ref", "idempotency_key")[: len(expected) + 1]
    actual = {
        f"pending_action:{pk}": (kind, value, key) for pk, kind, value, key in rows
    }
    if actual != expected:
        raise ValueError("unplaced signing action")
    accepted = {
        actor: f"agreement_link_{kinds[instrument]}"
        for (instrument, _), (actor, _) in sent.items()
    }
    deliveries = list(
        OutboundMessage.objects.filter(
            application=app,
            pending_action__kind="send_signing_link",
        )
        .order_by("pending_action_id")
        .values_list("pending_action_id", "template_key", "status", "sent_at")[
            : len(accepted) + 1
        ]
    )
    for pk, template, status, at in deliveries:
        if (
            status not in ("accepted", "accepted_by_server")
            or accepted.pop(f"pending_action:{pk}", None) != template
            or not at
        ):
            raise ValueError("unplaced signing delivery")
    if accepted:
        raise ValueError("missing signing delivery")
    timing = None
    if series:
        by_actor = {f"pending_action:{pk}": at for pk, _, _, at in deliveries}
        timing = _due_round(instance, series, by_actor[sent[ref, series - 1][0]])
    return digest(
        [
            timing,
            _cancelled_copies(app, skipped, history),
            sorted(
                (instrument, n, actor, attempt)
                for (instrument, n), (actor, attempt) in sent.items()
            ),
            sorted((instrument, n, actor) for (instrument, n), actor in queued.items()),
            [
                (pk, template, status, at.isoformat())
                for pk, template, status, at in deliveries
            ],
        ]
    )


def _local_records(app):
    from workflow.onboarding_guard import records_answer, v2_records_in_force

    return v2_records_in_force() and records_answer(app)


def own_provider_action(instance, effect, action_id):
    """The first provider action or, in the owner's V2-records mode only, a later step V2 itself recorded for the same
    envelope: a signing reminder's copy of the link, or a distribution a decision-maker ordered again.
    Numbered seven-source steps separately require the complete native history in provider_binding.
    """
    if first_provider_action(instance, effect, action_id):
        return True
    case = instance.application
    if not action_id or not _local_records(case):
        return False
    ref = str(instance.public_id)
    rows = PendingAction.objects.filter(
        kind=effect,
        input_ref=ref,
        subject_type="application",
        subject_id=case.public_ref,
    )
    key = rows.filter(pk=action_id).values_list("idempotency_key", flat=True).first()
    later = re.fullmatch(re.escape(f"{effect}:{ref}:") + "([1-9][0-9]*)", key or "")
    original = (
        rows.filter(idempotency_key=f"{effect}:{ref}:0")
        .values_list("pk", flat=True)
        .first()
    )
    if not later or not first_provider_action(instance, effect, original):
        return False
    number = int(later[1])
    if effect == "send_signing_link":
        from agreements.signing_reminder import last_number

        # The reminder writes this event in the transaction that queues its copy of the link, also after a return.
        return (
            number <= last_number(instance)
            and case.events.filter(
                kind="signing_reminder_queued", data__instance=ref, data__n=number
            ).exists()
        )
    if effect == "distribute_agreement":
        # Each decision queues one row, numbered by the rows before it: row n needs n decisions.
        decisions = case.events.filter(
            kind="agreement_distribute_decided",
            data__instance=ref,
            data__choice="redistribute",
        )
        return decisions.count() >= number
    return False  # an envelope is created once


def envelope_expectation(instance, effect, action_id):
    if not own_provider_action(instance, effect, action_id) and not (
        effect == "send_signing_link" and _numbered_action(instance, effect, action_id)
    ):
        return None
    participants = tuple(
        sorted(
            (r.email.casefold(), r.role, r.signing_order)
            for r in instance.recipients.all()
        )
    )
    return instance.template_version.provider_template_number, participants


def enrolled(effect):
    """The part of a provider step's binding that comes from this process's settings and not from the case."""
    writer = settings.CATALYST_AGREEMENT_WRITER_SHA256
    values = {
        "distribution": settings.CATALYST_AGREEMENT_DISTRIBUTION,
        "tenant": settings.CATALYST_AGREEMENT_TENANT_SHA256,
        "writer": digest(writer) if re.fullmatch("[0-9a-f]{64}", writer) else "",
        "company_recipient": digest(
            [
                settings.CATALYST_AGREEMENT_COMPANY_EMAIL,
                settings.CATALYST_AGREEMENT_COMPANY_NAME,
            ]
        ),
    }
    if effect in SIGNING_STEPS:
        values["signing_origin"] = digest(
            settings.CATALYST_AGREEMENT_SIGNING_BASE_URL.rstrip("/")
        )
    return values


def provider_binding(app, effect, ref, action_id):
    """Publications bind immutable participant slots and actual native agreement state; no signing URLs."""
    instance = app.agreements.select_related("agreement_type", "template_version").get(
        public_id=ref
    )
    series = 0
    if not own_provider_action(instance, effect, action_id):
        if effect not in SIGNING_STEPS or _local_records(app):
            return None
        series = _numbered_action(instance, effect, action_id)
        if not series:
            return None
    version = instance.template_version
    kind = instance.agreement_type.key
    notice = f"agreement_link_{kind}"
    rows = list(
        instance.recipients.order_by("signing_order").values(
            "who", "role", "signing_order", "required", "email", "name"
        )
    )
    attempts = instance.attempts.exclude(
        pending_action_id=action_id, step="distribute", outcome="sending"
    )
    conflicting_observations = instance.observations.filter(
        Q(all_required_signed=True)
        | Q(envelope_status__in=("COMPLETED", "REJECTED", "CANCELLED"))
        | Q(recipients__contains=[{"signing_status": "SIGNED"}])
        | Q(recipients__contains=[{"signing_status": "REJECTED"}])
        | Q(recipients__contains=[{"expired": True}])
    )
    binding = {
        "attempt_history": digest(
            list(
                attempts.order_by("pk").values_list(
                    "pk",
                    "step",
                    "outcome",
                    "outcome_code",
                    "envelope_id",
                    "external_key",
                    "pending_action_id",
                )
            )
        ),
        "provider_observation": instance.observations.order_by("-pk")
        .values_list("pk", flat=True)
        .first(),
        "sent_signing_notice": OutboundMessage.objects.filter(
            application=app, template_key=notice
        ).exists(),
        "legacy_route": bool(
            instance.envelope_id
            and instance.envelope_id in settings.CATALYST_AGREEMENT_LEGACY_ENVELOPES
        ),
        "template": template_digest(version),
        "participants": digest(rows),
        "document": version.pdf_sha256,
        "external": digest(instance.external_key),
        "envelope": digest(instance.envelope_id) if instance.envelope_id else "",
        "issue": instance.issue_status,
        "signing": instance.signing_status,
        "custody": instance.custody_status,
        "current_template": current_template(kind),
        "blocked": protected(app) or conflicting_observations.exists(),
        "cancelled": bool(instance.cancel_requested_at or instance.replaced_at),
        **enrolled(effect),
    }
    if effect in SIGNING_STEPS:
        binding["wording"] = notices.status(notice)
    if kind != "nda":
        from workflow.onboarding_continuation import history

        # The first NDA's binding is unchanged. A later agreement binds the case's own
        # other instruments, which custodians must show as this case's and complete.
        binding["kind"] = kind
        binding["history"] = history(app, exclude=instance)
    if series:
        binding["series"] = series
    if series or (
        effect == "send_signing_link"
        and "history" in binding
        and not _local_records(app)
    ):
        binding["link_history"] = _signing_history(
            app, instance, effect, series, binding.get("history", [])
        )
    return binding


def provider_evidence(action, app):
    effect = action.kind
    ref = (
        action.input_ref.partition(":")[0]
        if effect == REMIND_SIGNING
        else action.input_ref
    )
    instance = app.agreements.select_related("agreement_type").get(public_id=ref)
    if instance.agreement_type.key == "nda":
        decision, version, evidence = _admission(app)
        original = PendingAction.objects.get(
            kind="issue_nda",
            subject_type="application",
            subject_id=app.public_ref,
            input_ref=str(decision.public_id),
            idempotency_key=f"issue_nda:{app.public_ref}",
            status="done",
        )
        origin = f"pending_action:{original.pk}"
        if (
            app.agreements.count() != 1
            or app.events.get(kind="agreements_started").actor_ref != origin
        ):
            raise ValueError("native provider obligation unresolved")
    else:
        from workflow.onboarding_continuation import agreement_admission

        version, evidence, origin = agreement_admission(app, instance)
    binding = provider_binding(app, effect, ref, action.pk)
    series = binding.get("series", 0) if binding else 0
    if binding is not None and not all(
        re.fullmatch(r"[0-9a-f]{64}", binding[key]) for key in ("tenant", "writer")
    ):
        # dy7.9.23: without these settings every case's step would look like one that is not at its turn.
        raise Held("held_bad_config")
    states = {
        "create_agreement": "create_pending",
        "distribute_agreement": "distribute_pending",
        "send_signing_link": "issued",
        REMIND_SIGNING: "issued",
    }
    create = effect == "create_agreement"
    signing = effect in SIGNING_STEPS
    if (
        effect not in NDA_STEPS
        or app.stage != Stage.AGREEMENTS
        or binding is None
        or ref != str(instance.public_id)
        or (effect == REMIND_SIGNING and not series)
        or action.idempotency_key
        != f"{effect}:{instance.public_id}:{instance.external_key if create else series}"
        or instance.template_version_id != version.pk
        or binding["legacy_route"]
        or binding["sent_signing_notice"] != bool(series)
        or binding["blocked"]
        or binding["current_template"] != binding["template"]
        or binding["distribution"] != "service"
        or binding["issue"] != states[effect]
        or binding["signing"] != "not_started"
        or binding["custody"] != "not_due"
        or binding["cancelled"]
        or bool(instance.envelope_id) == create
        or not re.fullmatch(r"ag_[0-9a-f]{32}", instance.external_key)
        or not app.events.filter(
            kind="agreement_instance_created",
            actor_ref=origin,
            data__instance=str(instance.public_id),
        ).exists()
    ):
        raise ValueError("native provider obligation unresolved")
    recipients = list(instance.recipients.order_by("signing_order"))
    slots = version.recipient_slots or {}
    if (
        not recipients
        or len(recipients) > 2
        or len(recipients) != len(slots)
        or any(type(n) is not int or n < 1 for n in slots.values())
        or len(set(slots.values())) != len(slots)
    ):
        raise ValueError("agreement recipient slots unresolved")
    for order, recipient in enumerate(recipients, 1):
        expected = (
            app.email if order == 1 else settings.CATALYST_AGREEMENT_COMPANY_EMAIL
        )
        if order == 2 and not expected:
            raise Held("held_bad_config")
        if (
            recipient.signing_order != order
            or not recipient.required
            or recipient.who != ("applicant" if order == 1 else "staff")
            or recipient.role
            not in (("SIGNER",) if order == 1 else ("APPROVER", "SIGNER"))
            or f"{recipient.role}:{order}" not in slots
            or not expected
            or email_key(expected) != email_key(recipient.email)
            or (order == 2 and email_key(expected) == app.email_key)
        ):
            raise ValueError("agreement participant ownership unresolved")
    expected_steps = [] if create else [("create_agreement", "create", "created")]
    if signing:
        expected_steps.append(("distribute_agreement", "distribute", "distributed"))
        wording = binding["wording"]
        if (
            wording["status"] != "approved"
            or wording["synthetic"]
            or not wording["sha256"]
        ):
            raise ValueError("agreement signing wording unresolved")
    # Retain exact first-action attempts which the fenced service recorded as never
    # sent (including expiry during the distribution reread). Unknown exchanges stay held.
    attempts = instance.attempts.all()
    for step, key in (("create", instance.external_key), ("distribute", "0")):
        kind = f"{step}_agreement"
        action_ids = PendingAction.objects.filter(
            kind=kind,
            subject_type="application",
            subject_id=app.public_ref,
            input_ref=ref,
            idempotency_key=f"{kind}:{instance.public_id}:{key}",
        ).values("pk")
        attempts = attempts.exclude(
            step=step,
            pending_action_id__in=action_ids,
            external_key=instance.external_key,
            envelope_id="" if step == "create" else instance.envelope_id,
            outcome="not_sent",
            finished_at__isnull=False,
        )
    if attempts.count() != len(expected_steps):
        raise ValueError("agreement attempt history unresolved")
    for kind, step, code in expected_steps:
        prior = PendingAction.objects.get(
            kind=kind,
            subject_type="application",
            subject_id=app.public_ref,
            input_ref=ref,
            status="done",
            idempotency_key=f"{kind}:{instance.public_id}:{instance.external_key if step == 'create' else 0}",
        )
        instance.attempts.get(
            step=step,
            external_key=instance.external_key,
            envelope_id=instance.envelope_id,
            outcome="succeeded",
            outcome_code=code,
            pending_action_id=prior.pk,
            finished_at__isnull=False,
        )
    return {**evidence, "provider": binding}
