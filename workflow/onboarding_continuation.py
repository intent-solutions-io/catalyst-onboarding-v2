"""Native evidence for the continuation of a case already in progress.

After the first NDA, every onboarding effect of the same case (the next agreement, its
provider steps, countersignature, release, mailbox creation, activation and welcome) binds
the case's OWN prior history into its obligation scope, digest only. The six independent
custodians must attest exactly that history (onboarding_sources.qualify); a record of any
other person, case, mailbox or agreement refuses. This module never sends, approves or
writes. Its native checks run inside the publisher's repeatable read-only snapshot.
"""

from django.core.exceptions import (
    MultipleObjectsReturned,
    ObjectDoesNotExist,
    ValidationError,
)
from django.db.models import Q

from agreements.completion import (
    details_confirmed,
    gate_passed,
    latest_details_ref,
    next_step,
    prerequisites,
)
from agreements.models import AgreementInstance, AgreementType
from agreements.services import template_digest
from agreements.template_versions import approved_version
from applications.identity import email_key
from applications.models import Stage
from correspondence.models import ApprovedMessage
from correspondence.outbound import earlier_exchange
from firstgen.agreements import unadopted
from provisioning.models import CredentialSetup, ProvisioningRequest
from workflow.models import PendingAction
from workflow.onboarding_receipts import digest
from workflow.onboarding_sources import (
    ACTIVATE,
    ADVANCE,
    CONTINUATION,
    COUNTERSIGN,
    CREATE,
    RELEASE,
    WELCOME,
    awaiting_release,
    require,
)

AUTO_RELEASE = "auto_release"
AUTO_RELEASE_REFUSED = "provisioning_auto_release_refused"
SEND_MESSAGE = "send_message"
# Queued worker kinds whose undispatched attempt waits for a continuation receipt.
KINDS = {ADVANCE, COUNTERSIGN, AUTO_RELEASE, CREATE, ACTIVATE}
SCOPE_KEYS = (
    "history",
    "held",
    "template",
    "provisioning",
    "mailbox",
    "credential",
    "content",
)
# A malformed row of one case fails closed alone; it never stops another case's discovery.
UNRESOLVED = (
    ObjectDoesNotExist,
    MultipleObjectsReturned,
    ValidationError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
)


def _clean(condition):
    if not condition:
        raise ValueError("history_unresolved")


def _status(instance):
    """The native state the agreement custodian must show for one own instrument."""
    _clean(not instance.replaced_at and not instance.cancel_requested_at)
    issue, signing = instance.issue_status, instance.signing_status
    if issue == "create_pending" and not instance.envelope_id:
        _clean(signing == "not_started")
        return "create_pending"
    _clean(bool(instance.envelope_id))
    if issue == "distribute_pending" and signing == "not_started":
        return "distribute_pending"
    _clean(issue == "issued")
    if gate_passed(instance):
        return "completed"
    _clean(signing in ("not_started", "partially_signed"))
    return "issued"


def history(app, *, exclude=None):
    """Every own agreement instance, digest only. Unclean history (replaced, cancelled,
    reissued, declined or held) is never continued automatically: it raises."""
    items = []
    instances = AgreementInstance.objects.filter(application=app).select_related(
        "agreement_type", "template_version"
    )
    for instance in instances.order_by("pk"):
        if exclude is not None and instance.pk == exclude.pk:
            continue
        status = _status(instance)
        items.append(
            {
                "kind": instance.agreement_type.key,
                "instance": str(instance.public_id),
                "version": template_digest(instance.template_version),
                "envelope": digest(instance.envelope_id)
                if instance.envelope_id
                else "",
                "status": status,
                "custody": "document_verified"
                if status == "completed"
                and instance.custody_status == "stored_verified"
                else "",
            }
        )
    _clean(len({item["kind"] for item in items}) == len(items))
    return items


def _mailbox(request):
    return {
        "provisioning": str(request.public_id),
        "mailbox": digest(email_key(request.reservation.address)),
    }


def _credential(request, effect):
    """Bind only one completed setup. Replacements need positive history for every round."""
    setups = CredentialSetup.objects.filter(request=request)
    setup = setups.get(state="completed")
    if setup.series == 0:
        require(not setups.exclude(pk=setup.pk).exists())
    else:
        from provisioning.credentials import proven_link_replacement

        require(effect == ACTIVATE and proven_link_replacement(request, setup))
    return {"setup": str(setup.public_id), "series": setup.series}


def _welcome_request(app, send_ref):
    message = ApprovedMessage.objects.get(
        application=app,
        send_ref=send_ref,
        kind=ApprovedMessage.Kind.WELCOME,
        authority="system_policy",
    )
    require(message.authorized_by.startswith("pending_action:"))
    activation = app.events.get(
        kind="provisioning_activated",
        actor_ref=message.authorized_by,
        data__welcome="queued",
    )
    data = activation.data
    require(isinstance(data, dict) and isinstance(data.get("request"), str))
    request = app.provisioning_requests.select_related("reservation").get(
        public_id=data["request"]
    )
    return message, request


def scope_extra(app, effect, input_ref):
    """Own-history binding for a continuation scope. Unresolvable history binds None, so
    no custodian can attest it and the guard keeps the obligation waiting."""
    try:
        # Holds are bound like the first NDA's `blocked`: one arising after discovery
        # changes the digest, so the published receipt no longer applies at dispatch.
        extra = {"history": history(app), "held": _held(app)}
        if effect == ADVANCE:
            from workflow.onboarding_nda import current_template

            extra["template"] = current_template(input_ref)
        elif effect == WELCOME:
            message, request = _welcome_request(app, input_ref)
            extra.update(
                _mailbox(request),
                credential=_credential(request, effect),
                content=message.content_sha256,
            )
        elif effect in (CREATE, ACTIVATE):
            request = app.provisioning_requests.select_related("reservation").get(
                public_id=input_ref
            )
            extra.update(_mailbox(request))
            if effect == ACTIVATE:
                extra["credential"] = _credential(request, effect)
        return extra
    except UNRESOLVED:
        return {"history": None}


def obligation(action, app):
    """(effect, input_ref, scope action) for a queued worker kind, exactly as its handler
    asks the guard. The release and its automatic approval run with no claim."""
    if action.kind == ADVANCE:
        _, next_type, reason = next_step(app)
        require(next_type is not None and reason == "")
        return ADVANCE, next_type.key, action.pk
    if action.kind == AUTO_RELEASE:
        require(action.input_ref.isdigit())
        handoff = PendingAction.objects.get(
            pk=int(action.input_ref),
            kind=RELEASE,
            subject_type="application",
            subject_id=action.subject_id,
        )
        if handoff.status == PendingAction.Status.HELD:
            return RELEASE, handoff.input_ref, None
        request = (
            ProvisioningRequest.objects.filter(
                application=app, status="awaiting_approval"
            )
            .order_by("-id")
            .first()
        )
        require(request is not None)
        return CREATE, str(request.public_id), None
    if action.kind == SEND_MESSAGE:
        _welcome_request(app, action.input_ref)
        return WELCOME, action.input_ref, action.pk
    require(action.kind in (COUNTERSIGN, CREATE, ACTIVATE))
    return action.kind, action.input_ref, action.pk


def issuing_advance(instance):
    """The done advance action that issued this later agreement, its only instance of type."""
    app = instance.application
    created = (
        app.events.filter(
            kind="agreement_instance_created", data__instance=str(instance.public_id)
        )
        .values_list("actor_ref", flat=True)
        .first()
    )
    prefix, _, ref = (created or "").partition(":")
    if prefix != "pending_action" or not ref.isdigit():
        return None
    if (
        AgreementInstance.objects.filter(
            application=app, agreement_type=instance.agreement_type
        )
        .exclude(pk=instance.pk)
        .exists()
    ):
        return None
    return PendingAction.objects.filter(
        pk=int(ref),
        kind=ADVANCE,
        subject_type="application",
        subject_id=app.public_ref,
        status="done",
    ).first()


def _held(app):
    """onboarding_nda.protected, except the automatic release's own record of waiting
    for this evidence, which the release's mail holds also disregard."""
    from config.backup import RESTORE_HOLD
    from correspondence.models import AddressChange, AddressRetention, InboundMessage
    from correspondence.staff_items import holding_items
    from agreements.completion import stopped
    from workflow.models import AutomationPause

    return (
        InboundMessage.objects.filter(
            Q(application=app)
            | Q(approved_message__application=app)
            | Q(from_normalized=app.email_key),
            status__in=("received", "awaiting_processing", "exception"),
        )
        .exclude(classification__in=("own_copy", "automatic"))
        .exists()
        or app.withdrawals.filter(
            state__in=("pending", "sent", "used", "uncertain")
        ).exists()
        or holding_items(app).exclude(reason_code=AUTO_RELEASE_REFUSED).exists()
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


def native_nda(app, decision):
    """The case's one NDA was issued through its own guarded issue_nda handoff."""
    issue = PendingAction.objects.filter(
        kind="issue_nda",
        subject_type="application",
        subject_id=app.public_ref,
        input_ref=str(decision.public_id),
        idempotency_key=f"issue_nda:{app.public_ref}",
        status="done",
    ).first()
    ndas = list(
        AgreementInstance.objects.filter(application=app, agreement_type__key="nda")
    )
    if issue is None or len(ndas) != 1:
        return False
    origin = f"pending_action:{issue.pk}"
    started = list(
        app.events.filter(kind="agreements_started").values_list("actor_ref", flat=True)
    )
    return (
        started == [origin]
        and app.events.filter(
            kind="agreement_instance_created",
            actor_ref=origin,
            data__instance=str(ndas[0].public_id),
        ).exists()
    )


def _case(app):
    """The shared native admission invariants, plus the continuation's own: no hold, no
    first-generation envelope, and an NDA issued through this case's issue_nda."""
    from workflow.onboarding_nda import admitted_case

    decision, activation = admitted_case(app)
    if _held(app):
        raise ValueError("case_held")
    for kind in AgreementType.objects.values_list("key", flat=True):
        if unadopted(app, kind):
            raise ValueError("first_generation_envelope")
    if not native_nda(app, decision):
        raise ValueError("nda_not_natively_issued")
    return {
        "decision": str(decision.public_id),
        "decision_digest": decision.decision_digest,
        "activation": activation.pk,
    }


def agreement_admission(app, instance):
    """Native admission for a later agreement's provider steps: (version, evidence, origin)."""
    evidence = _case(app)
    advance = issuing_advance(instance)
    kind = instance.agreement_type.key
    version = approved_version(kind)
    own = history(app, exclude=instance)
    require(
        advance is not None
        and kind != "nda"
        and version is not None
        and version.approved_by
        and version.approved_at
        and details_confirmed(app, version.agreement_type)
        and own
        and all(item["status"] == "completed" for item in own)
        and not app.provisioning_requests.exists()
    )
    return (
        version,
        {
            **evidence,
            "template": template_digest(version),
            "details": latest_details_ref(app, version.agreement_type),
        },
        f"pending_action:{advance.pk}",
    )


def evidence(action, app, request):
    """Django history for one continuation obligation; raises unless it is this case's own."""
    effect = request["effect"]
    require(effect in CONTINUATION and isinstance(request["history"], list))
    require(
        action.subject_type == "application"
        and action.subject_id == app.public_ref
        and (action.status == "queued" or awaiting_release(action))
    )
    detail = _case(app)
    own = request["history"]
    completed = all(item["status"] == "completed" for item in own)
    if effect == ADVANCE:
        _, next_type, reason = next_step(app)
        version = approved_version(request["input"])
        require(
            action.kind == ADVANCE
            and app.stage == Stage.AGREEMENTS
            and next_type is not None
            and reason == ""
            and next_type.key == request["input"]
            and own
            and completed
            and version is not None
            and template_digest(version) == request["template"]
            and details_confirmed(app, next_type)
            and not app.provisioning_requests.exists()
        )
        detail["template"] = request["template"]
    elif effect == COUNTERSIGN:
        from agreements.countersign import _settled, eligible

        instance = app.agreements.get(public_id=request["input"])
        require(
            action.kind == COUNTERSIGN
            and action.input_ref == request["input"]
            and app.stage == Stage.AGREEMENTS
            and eligible(instance) == ""
            and not _settled(instance)
            and not app.provisioning_requests.exists()
        )
        detail["instance"] = request["input"]
    elif effect == RELEASE:
        from provisioning import auto_release, core

        handoff = PendingAction.objects.get(
            pk=int(action.input_ref),
            kind=RELEASE,
            status=PendingAction.Status.HELD,
            input_ref=request["input"],
            idempotency_key=f"{RELEASE}:{app.public_ref}",
        )
        _, prerequisite_digest, reason = prerequisites(app)
        require(
            action.kind == AUTO_RELEASE
            and auto_release.automatic()
            and app.stage == Stage.AGREEMENTS_COMPLETE
            and reason == ""
            and completed
            and not app.provisioning_requests.exists()
            and not core.database_problem(app, automatic=True)
        )
        detail.update(handoff=handoff.pk, prerequisites=prerequisite_digest)
    else:
        from provisioning import core
        from workflow.onboarding_guard import _mailbox_evidence, _new_mailbox

        if effect == WELCOME:
            message, provisioning = _welcome_request(app, request["input"])
            require(
                action.kind == SEND_MESSAGE
                and action.input_ref == request["input"]
                and action.attempts == 0
                and app.stage == Stage.ACTIVE
                and message.content_sha256 == request["content"]
                and _new_mailbox(app, WELCOME, request["input"])
                and not earlier_exchange(app, message, action)
            )
        else:
            provisioning = app.provisioning_requests.select_related("reservation").get(
                public_id=request["input"]
            )
            require(not core.database_problem(app, provisioning))
            if effect == CREATE:
                require(
                    app.stage == Stage.PROVISIONING
                    and provisioning.method == ProvisioningRequest.Method.API
                    and not provisioning.attempts.exclude(outcome="not_sent").exists()
                    and not _mailbox_evidence(app.provisioning_requests.all()).exists()
                    and (
                        action.kind == AUTO_RELEASE
                        and provisioning.status == "awaiting_approval"
                        and core.automatically_released(app, provisioning)
                        or action.kind == CREATE
                        and action.input_ref == request["input"]
                        and provisioning.status == "approved"
                    )
                )
            else:
                require(
                    action.kind == ACTIVATE
                    and action.input_ref == request["input"]
                    and app.stage == Stage.PROVISIONING
                    and provisioning.status == "setup_complete"
                    and _new_mailbox(app, ACTIVATE, request["input"])
                )
        require(
            completed
            and own
            and app.provisioning_requests.count() == 1
            and _mailbox(provisioning)
            == {k: request[k] for k in ("provisioning", "mailbox")}
        )
        if effect != CREATE:
            require(_credential(provisioning, effect) == request["credential"])
        detail.update(provisioning=request["provisioning"], mailbox=request["mailbox"])
    return detail
