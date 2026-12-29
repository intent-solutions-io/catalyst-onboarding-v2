"""Discover unsent native obligations, first-time and continuation, and observe Django history in read-only snapshots."""

import fcntl
import json
import logging
import os
import secrets
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import (
    ImproperlyConfigured,
    MultipleObjectsReturned,
    ObjectDoesNotExist,
    ValidationError,
)
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection, connections, transaction
from django.db.models import CharField, Exists, F, OuterRef, Q
from django.db.models.functions import Cast

from applications.identity import email_key
from applications.models import Application, MemberAgreementOnFile, Stage
from config import guards, runtime
from config.backup import RESTORE_HOLD
from assessments import coordinator
from correspondence.models import (
    AddressChange,
    AddressRetention,
    ApprovedMessage,
    OutboundMessage,
)
from correspondence.outbound import SEND_STAFF
from provisioning import auto_release, core
from provisioning.credentials import recipient_problem
from provisioning.models import CredentialSetup
from workflow import (
    ledger,
    onboarding_guard as guard,
    onboarding_receipts as receipts,
    onboarding_sources as sources,
)
from workflow import onboarding_continuation as continuation
from workflow import onboarding_journey as journey
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_nda import enrolled, nda_evidence, provider_evidence
from workflow.onboarding_question import question_evidence
from .catalyst_observe_first_verification import _observe

logger = logging.getLogger(__name__)
# dy7.9.2: the application columns the observer reads; never the name, reference or other personal columns.
APPLICATION_FIELDS = (
    "public_ref",
    "stage",
    "email",
    "email_key",
    "contact_verified_at",
)

# Look ahead only after a known no-effect source-evidence refund. All other due
# dates retain their existing meaning. Positive observations expire in 3 minutes.
LOOKAHEAD = 90
# Every ledger kind the cycle discovers. dy7.11.2 adds the pre-agreement journey: the intake
# receipt, evidence collection, the assessment run, the routine decision, the coordinator's
# own pre-decision actions and a staff service reply (onboarding_sources.DISCOVERY_KIND).
DUE_KINDS = (
    sources.VERIFY,
    sources.NDA,
    *sorted(sources.NDA_STEPS),
    "send_message",
    *sorted(sources.CREDENTIALS),
    *sorted(continuation.KINDS),
    sources.RECEIPT,
    sources.EVIDENCE,
    sources.ASSESS,
    sources.ROUTINE,
    coordinator.KIND,
    SEND_STAFF,
)
# A requeued action is still its case's one unfulfilled obligation (a retry, or a recovery after a
# lease expired), so these are rediscovered while attempts remain and take a fresh receipt. The
# send kinds are rediscovered only until a send was recorded for the action: an outbound row is the
# exactly-once fence, and nothing past it is rediscovered.
RETRIED = (
    *sources.NDA_STEPS,
    *continuation.KINDS,
    sources.EVIDENCE,
    sources.ASSESS,
    sources.ROUTINE,
    coordinator.KIND,
)
RETRIED_SENDS = (sources.RECEIPT, SEND_STAFF)
REFUSALS = (
    DatabaseError,
    ObjectDoesNotExist,
    MultipleObjectsReturned,
    ValidationError,
    ValueError,
)


def _snapshot():
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute("SELECT transaction_timestamp()")
        return cursor.fetchone()[0]


def _due(now):
    # A reply can defer an already frozen reminder. Offer that exact kind
    # again after settlement or a lost lease, never another send_message.
    reminders = (
        ApprovedMessage.objects.filter(
            application__public_ref=OuterRef("subject_id"),
            kind=ApprovedMessage.Kind.REMINDER,
            disposition=ApprovedMessage.Disposition.ACTIVE,
        )
        .annotate(ref=Cast("send_ref", CharField()))
        .filter(ref=OuterRef("input_ref"))
    )
    queued = Q(
        Q(due_at__lte=now)
        | Q(last_error=guard.HISTORY, due_at__lte=now + timedelta(seconds=LOOKAHEAD)),
        Q(attempts=0, last_error__in=("", guard.HISTORY))
        | Q(kind__in=RETRIED, attempts__lt=F("max_attempts"))
        | (Q(kind="send_message", attempts__lt=F("max_attempts")) & Exists(reminders))
        | (
            Q(kind__in=RETRIED_SENDS, attempts__lt=F("max_attempts"))
            & ~Exists(OutboundMessage.objects.filter(pending_action_id=OuterRef("pk")))
        ),
        status="queued",
    )
    # bbl.12: a row the ledger held at the wait limit is also offered, so a receipt can be published for its own scope
    # and the release (workflow.release_held) can find it. Discovery only publishes the scope: it never requeues the row,
    # and any other hold (a member, a prior mailbox, an invalid receipt, `outside_authority`) is still never offered.
    waiting = Q(status="held", last_error__in=ledger.SOURCE_WAIT_HELD)
    return PendingAction.objects.filter(
        queued | waiting,
        kind__in=DUE_KINDS,
        subject_type="application",
    )


def _request(action):
    app = Application.objects.only(*APPLICATION_FIELDS).get(
        public_ref=action.subject_id
    )
    effect, ref = action.kind, action.input_ref
    scope_action = action.pk
    scope_effect = None
    extra = {}
    if (
        action.kind == "send_message"
        and ApprovedMessage.objects.filter(
            application=app, send_ref=ref, kind=ApprovedMessage.Kind.WELCOME
        ).exists()
    ):
        effect, ref, scope_action = continuation.obligation(action, app)
    elif action.kind == "send_message":
        message = ApprovedMessage.objects.get(
            application=app,
            send_ref=ref,
            kind__in=(ApprovedMessage.Kind.QUESTION, ApprovedMessage.Kind.REMINDER),
        )
        effect = message.kind
        extra["content"] = message.content_sha256
    elif action.kind == SEND_STAFF:
        # The guard binds a staff reply to its exact human-approved content (service_digest).
        message = ApprovedMessage.objects.only("content_sha256").get(
            application=app,
            send_ref=ref,
            kind=ApprovedMessage.Kind.STAFF_MESSAGE,
            authority=ApprovedMessage.Authority.STAFF,
            staff_draft__isnull=False,
        )
        effect = sources.SERVICE_REPLY
        scope_effect = ApprovedMessage.Kind.STAFF_MESSAGE
        extra["content"] = message.content_sha256
    elif action.kind == coordinator.KIND:
        # The coordinator asks the guard about its verdict's action; recompute it here, and
        # only for the stages its discovered actions can come from: the two pre-decision stages and,
        # for the routine-advance requeue (9kg.124), a case awaiting its decision that is due for it.
        # That stage is never classified otherwise: the imported-case branch of the classification reads
        # a first-generation table this role may not, and discovery must not meet it for an unrelated case.
        sources.require(
            app.stage in (Stage.CONTACT_VERIFIED, Stage.ASSESSING)
            or (
                app.stage == Stage.AWAITING_DECISION
                and coordinator.routine_requeue_due(app, approvals=False)
            )
        )
        effect = coordinator.classify(app, record_only=False, approvals=False).action
        sources.require(effect in sources.COORDINATOR)
    elif effect == sources.REMIND_SIGNING:
        # The ledger numbers the timer. The guard asks about its agreement.
        ref = ref.partition(":")[0]
    elif action.kind in continuation.KINDS:
        effect, ref, scope_action = continuation.obligation(action, app)
    elif effect in sources.CREDENTIALS:
        setup = CredentialSetup.objects.select_related("request__reservation").get(
            request__public_id=ref,
            request__application=app,
            series=0,
            state="invitation_pending",
        )
        ref = str(setup.public_id)
        extra = {
            "provisioning": str(setup.request.public_id),
            "mailbox": receipts.digest(email_key(setup.request.reservation.address)),
        }
    scope = guard.obligation_scope(
        app,
        scope_effect or effect,
        input_ref=ref,
        aliases={app.email_key},
        action_id=scope_action,
    )
    if effect == sources.REMINDER:
        sources.require("reminder" in scope)
        extra["clarification"] = scope["reminder"]["clarification"]
    if effect == sources.SERVICE_REPLY:
        scope["content"] = extra["content"]
    if effect == sources.RECEIPT:
        # The challenge may be answered before the receipt goes out; its custodians attest each.
        sources.require(app.stage in (Stage.SUBMITTED, Stage.CONTACT_VERIFIED))
        extra["stage"] = app.stage
    if effect in sources.CONTINUATION:
        sources.require(isinstance(scope["history"], list) and scope["held"] is False)
        if effect == sources.ADVANCE:
            sources.require(sources.hex_digest(scope["template"]))
        extra.update({k: scope[k] for k in continuation.SCOPE_KEYS if k in scope})
    if effect in sources.NDA_STEPS:
        sources.require("provider" in scope)
        extra["provider"] = scope["provider"]
        if effect in sources.SIGNING_STEPS:
            # dy7.9.12: the correspondence producer holds a link unless the case is in the stage it is sent in.
            extra["stage"] = app.stage
    if effect == sources.NDA:
        sources.require(sources.hex_digest(scope["template"]))
        extra["template"] = scope["template"]
    return {
        "scope": receipts.digest(scope),
        "effect": effect,
        "case": str(app.public_ref),
        "input": str(ref),
        "action": action.pk,
        "identities": scope["identities"],
        **extra,
    }


def discover(config):
    limit = config["limit"]
    sources.require(type(limit) is int and 1 <= limit <= 128)
    with receipts.open_directory(
        config["batch_directory"], uid=receipts.RUNTIME_OWNER
    ) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            old = json.loads(
                receipts._read_file(fd, "batch.json", 262144, receipts.RUNTIME_OWNER)
            )
            cursor = old["cursor"]
            high_water = old["high_water"]
            sources.require(
                type(cursor) is int
                and type(high_water) is int
                and 0 <= cursor <= high_water
            )
        except FileNotFoundError:
            cursor = high_water = 0
        with transaction.atomic():
            now = _snapshot()
            actions = _due(now).order_by("pk")
            page = list(actions.filter(pk__gt=cursor, pk__lte=high_water)[:limit])
            if not page:
                # Freeze this pass's ceiling. A continuous arrival of new rows cannot
                # indefinitely postpone reconsideration of an earlier waiting scope.
                high_water = (
                    actions.order_by("-pk").values_list("pk", flat=True).first() or 0
                )
                page = list(actions.filter(pk__lte=high_water)[:limit])
            requests = []
            refused = {}
            owner = {}  # scope digest -> the request of the lowest-id action that owns it in this batch
            deduplicated = 0
            for action in page:
                try:
                    request = _request(action)
                    if request["scope"] in owner:
                        # dy7.10.1: rows that share one scope are one obligation's receipt. The lowest id (the page
                        # is in id order) owns it this cycle; the others stay queued and are looked at again, each
                        # against its own scope at dispatch. `load_batch` still refuses a duplicate it is handed.
                        # The digest binds case, effect, input, identities, stage, action and the provider or
                        # template binding, and every other field the observation uses derives from those, so a
                        # twin should be identical outside the digest too. If it is not, it is not collapsed: that
                        # row alone is refused, never silently merged under the other's receipt.
                        kept = owner[request["scope"]]
                        if {k: v for k, v in request.items() if k != "action"} != {
                            k: v for k, v in kept.items() if k != "action"
                        }:
                            refused["scope_conflict"] = (
                                refused.get("scope_conflict", 0) + 1
                            )
                            logger.info(
                                "discovery refused: %s scope_conflict", action.kind
                            )
                            continue
                        deduplicated += 1
                        continue
                    owner[request["scope"]] = request
                    requests.append(request)
                except (
                    ObjectDoesNotExist,
                    MultipleObjectsReturned,
                    ValidationError,
                    ValueError,
                    KeyError,
                    AttributeError,
                    TypeError,
                ) as exc:
                    # This row fails closed alone. The log and the result name its kind and a
                    # fixed code, never the case, the identity or any value.
                    code = refusal_code(exc)
                    refused[code] = refused.get(code, 0) + 1
                    logger.info("discovery refused: %s %s", action.kind, code)
            # Rows of this pass's frozen window that the per-pass limit left for a later pass.
            deferred = actions.filter(
                pk__gt=page[-1].pk if page else cursor, pk__lte=high_water
            ).count()
        start = int(now.timestamp())
        batch = {
            "generation": secrets.token_hex(32),
            "issued_at": start,
            "expires_at": start + 180,
            "cursor": page[-1].pk if page else 0,
            "high_water": high_water,
            "requests": requests,
        }
        receipts.replace_json(fd, "batch.json", batch)
    return {
        "role": "discover",
        "generation": batch["generation"],
        "examined": len(page),
        "requested": len(requests),
        "refused": dict(sorted(refused.items())),
        "deduplicated": deduplicated,
        "deferred": deferred,
    }


def native(request):
    """The application's own history of one request, or a refusal.

    dy7.9.23: a rule or a missing record that says the case is not at this step is an expected hold (`held_by_case`). A
    database error, a denied grant, a record that exists twice, a broken row or a missing setting is a fault."""
    try:
        with transaction.atomic():
            if request["effect"] == sources.VERIFY:
                manifest = _observe(
                    request["action"], request["scope"], refunded_lookahead=LOOKAHEAD
                )
                sources.require(
                    request == _request(PendingAction.objects.get(pk=request["action"]))
                )
                return manifest
            if request["effect"] in sources.NDA_STEPS:
                # Discovery and this observer are enrolled separately. Other settings here hold everybody at this step.
                sources.require(
                    enrolled(request["effect"]).items() <= request["provider"].items(),
                    "held_bad_config",
                )
            if request["effect"] == sources.RELEASE:
                # The application queued this release by itself. Without that mode here every one of them would wait.
                sources.require(auto_release.automatic(), "held_bad_config")
            now = _snapshot()
            action = _due(now).get(pk=request["action"])
            sources.require(request == _request(action))
            app = Application.objects.only(*APPLICATION_FIELDS).get(
                public_ref=action.subject_id
            )
            if request["effect"] == sources.QUESTION:
                detail = question_evidence(action, app)
            elif request["effect"] == sources.REMINDER:
                # _request just recomputed the exact binding under this login.
                detail = {
                    "content": request["content"],
                    "clarification": request["clarification"],
                }
            elif request["effect"] == sources.NDA:
                detail = nda_evidence(action, app)
            elif request["effect"] in sources.NDA_STEPS:
                detail = provider_evidence(action, app)
            elif request["effect"] in sources.CONTINUATION:
                detail = continuation.evidence(action, app, request)
            elif request["effect"] in sources.JOURNEY:
                detail = journey.evidence(action, app, request)
            else:
                setup = CredentialSetup.objects.select_related(
                    "request__reservation"
                ).get(public_id=request["input"])
                provisioning = setup.request
                # bbl.14.3: a one_time_link series runs the same worker round (and key shape) as a one_time_password one
                otp = setup.mode in (
                    CredentialSetup.Mode.ONE_TIME_PASSWORD,
                    CredentialSetup.Mode.ONE_TIME_LINK,
                )
                expected_effect = (
                    "provision_welcome_password" if otp else "provision_invite"
                )
                prefix = "otp_welcome" if otp else "setup_invite"
                sources.require(
                    action.kind == expected_effect
                    and action.idempotency_key == f"{prefix}:{setup.public_id}:0"
                )
                sources.require(
                    app.stage == Stage.PROVISIONING
                    and app.contact_verified_at
                    and app.email_key == email_key(app.email)
                )
                sources.require(
                    provisioning.status == "setup_pending"
                    and provisioning.method == "api"
                    and provisioning.setups.count() == 1
                )
                sources.require(
                    not app.first_generation_records.exists()
                    and not app.events.filter(kind="adopted_existing_member").exists()
                    and not guard.unreconciled_repeat(app)
                )
                sources.require(
                    not Application.objects.filter(email_key=app.email_key)
                    .exclude(pk=app.pk)
                    .exists()
                )
                sources.require(
                    not AddressChange.unsettled()
                    .filter(Q(application=app) | Q(new_address__iexact=app.email_key))
                    .exists()
                )
                sources.require(
                    not AddressRetention.objects.filter(
                        application=app, state="pending"
                    ).exists()
                )
                sources.require(
                    not MemberAgreementOnFile.objects.filter(
                        email_key=app.email_key
                    ).exists()
                )
                sources.require(
                    not AutomationPause.objects.filter(
                        Q(subject_type="application", subject_id=app.public_ref)
                        | Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
                    ).exists()
                )
                sources.require(
                    not app.outbound_messages.filter(
                        pending_action__kind__in=sources.CREDENTIALS
                    ).exists()
                )
                sources.require(
                    not PendingAction.objects.filter(
                        subject_id=app.public_ref,
                        subject_type="application",
                        kind__in=sources.CREDENTIALS,
                    )
                    .exclude(pk=action.pk)
                    .exists()
                )
                sources.require(
                    not core.database_problem(app, provisioning)
                    and not recipient_problem(app, setup)
                )
                sources.require(guard._new_mailbox(app, action.kind, setup.public_id))
                detail = {
                    "provisioning": request["provisioning"],
                    "mailbox": request["mailbox"],
                    "setup": str(setup.public_id),
                }
            observed = int(now.timestamp())
            return {
                "source": "django_history",
                "effect": request["effect"],
                "scope": request["scope"],
                "action": action.pk,
                "finding": receipts.required_findings(request["effect"])[
                    "django_history"
                ],
                "observed_at": observed,
                "expires_at": observed + 180,
                **detail,
            }
    except sources.Held:
        raise
    except (*REFUSALS, KeyError, AttributeError, TypeError) as exc:
        # The refusal stays generic; the log names only its class, never the case (dy7.9.2), so a missing source
        # grant is told apart from a genuinely unqualified obligation. A fault is a warning, because the unit's log shows
        # nothing below one and whoever repairs it needs the class.
        expected = isinstance(exc, (ObjectDoesNotExist, ValueError)) and not any(
            isinstance(cause, DatabaseError) for cause in _causes(exc)
        )
        logger.log(
            logging.INFO if expected else logging.WARNING,
            "native history refused: %s",
            refusal_code(exc),
        )
        if expected:
            raise sources.Held("held_by_case") from None
        raise ValueError("native history refused") from None


def _causes(exc):
    """The exception, then each one it was raised from or while handling, once."""
    seen = []
    while exc is not None and not any(exc is one for one in seen):
        seen.append(exc)
        exc = exc.__cause__ or exc.__context__
    return seen


def refusal_code(exc):
    """A fixed diagnostic code for a refusal: `insufficient_privilege` when the database denied the source role a
    read, otherwise the exception's class name. Never a value, a query or a person."""
    if any(getattr(cause, "sqlstate", None) == "42501" for cause in _causes(exc)):
        return "insufficient_privilege"
    return type(exc).__name__


def declare_source():
    """dy7.9.2, dy7.10.2: both roles of this command are independent of the runtime principal. Discovery reads the
    ledger and the case, and the django_history observer reads the same history; neither writes the database, so each
    runs only with CATALYST_PROCESS_ROLE=source, declares the `source` kind before any query, re-runs the start-up
    guards for that kind (they ran at start-up as `management`, so a held secret is refused here), and opens its first
    connection at once: config.runtime refuses it unless it is exactly the SELECT-only source role (catalyst.E002
    contract). Discovery's one write is the batch file, which is not a database write."""
    if settings.CATALYST_PROCESS_ROLE != "source":
        raise CommandError(
            "the onboarding source commands run only as CATALYST_PROCESS_ROLE=source"
        )
    runtime.declare_process("source")
    connections.close_all()  # nothing opened before the declaration is reused unchecked
    problems = guards.all_problems(settings, os.environ)
    if problems:
        raise CommandError(
            "the source observer refuses to start: " + "; ".join(problems)
        )
    try:
        connection.ensure_connection()
    except ImproperlyConfigured as exc:
        raise CommandError(str(exc)) from None


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("role", choices=("discover", "django_history"))
        parser.add_argument("--config", type=Path, required=True)

    def handle(self, role, config, **options):
        declare_source()  # every role: discover and django_history both run as the SELECT-only source login
        try:
            conf = sources.read_config(config)
            result = (
                discover(conf)
                if role == "discover"
                else sources.run_role(role, conf, native)
            )
        except (OSError, KeyError, TypeError, RecursionError, *REFUSALS) as exc:
            # Fail closed exactly as before: no row is skipped and the batch is not rewritten. The cause goes to the
            # log as a fixed code only (never a value, a query or a person), so a denied grant, a held lock and a bad
            # configuration are told apart. A warning, because the process has no handler below that level.
            logger.warning("source role %s refused: %s", role, refusal_code(exc))
            raise CommandError("source configuration or batch unavailable") from None
        self.stdout.write(json.dumps(result, sort_keys=True))
        if result.get("faults"):
            raise CommandError("one or more scopes are held by a fault")
