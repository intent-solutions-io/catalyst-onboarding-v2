"""Publish the Django-history observation for one new, unfulfilled contact challenge."""

import os
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from django.core.exceptions import MultipleObjectsReturned, ObjectDoesNotExist
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection, transaction
from django.db.models import Q

from applications.identity import email_key
from applications.models import Application, MemberAgreementOnFile, Stage
from applications.services import SEND_VERIFICATION, send_verification_key
from config.backup import RESTORE_HOLD
from correspondence.models import AddressChange
from correspondence.staff_items import hard_bounce_open
from workflow import onboarding_receipts as receipts
from workflow.models import AutomationPause, PendingAction
from workflow.onboarding_guard import obligation_scope


def _observe(action_id, expected, *, refunded_lookahead=0):
    """All reads use the same authoritative snapshot; no worker or provider is invoked."""
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        cursor.execute("SELECT transaction_timestamp()")
        now = cursor.fetchone()[0]
    action = PendingAction.objects.only(
        "kind", "subject_type", "subject_id", "input_ref", "idempotency_key"
    ).get(
        Q(due_at__lte=now)
        | Q(
            last_error="onboarding_history_unverified",
            due_at__lte=now + timedelta(seconds=refunded_lookahead),
        ),
        pk=action_id,
        kind=SEND_VERIFICATION,
        subject_type="application",
        status=PendingAction.Status.QUEUED,
        attempts=0,
        last_error__in=("", "onboarding_history_unverified"),
    )
    app = Application.objects.only("public_ref", "stage", "email_key", "email").get(
        public_ref=action.subject_id,
        stage=Stage.SUBMITTED,
        contact_verified_at=None,
        first_generation__isnull=True,
    )
    challenge = app.challenges.only("public_id", "email_at_issue", "expires_at").get(
        public_id=UUID(action.input_ref),
        used_at=None,
        superseded_at=None,
        expires_at__gt=now,
    )
    received = app.events.only("pk").get(
        kind="submission_received", actor_type="applicant", data__version_number=1
    )
    version = app.versions.only("public_id").get(version_number=1, origin="form")
    scope = obligation_scope(
        app,
        action.kind,
        input_ref=action.input_ref,
        aliases={app.email_key},
        action_id=action.pk,
    )
    if (
        receipts.digest(scope) != expected
        or not app.email_key
        or email_key(challenge.email_at_issue) != app.email_key
        or email_key(app.email) != app.email_key
        or action.idempotency_key != send_verification_key(challenge.public_id)
        or app.challenges.exclude(pk=challenge.pk).exists()
        or app.versions.exclude(pk=version.pk).exists()
        or app.first_generation_records.exists()
        or app.events.filter(
            kind__in=(
                "repeat_submission",
                "contact_verified",
                "verification_sent",
                "adopted_existing_member",
            )
        ).exists()
        or Application.objects.filter(email_key=app.email_key)
        .exclude(pk=app.pk)
        .exists()
        or AddressChange.objects.filter(
            Q(application=app) | Q(new_address__iexact=app.email_key)
        ).exists()
        or MemberAgreementOnFile.objects.filter(email_key=app.email_key).exists()
        or app.provisioning_requests.exists()
        or app.outbound_messages.filter(
            Q(pending_action=action) | Q(pending_action__kind=SEND_VERIFICATION)
        ).exists()
        or PendingAction.objects.filter(
            kind=action.kind,
            subject_type=action.subject_type,
            subject_id=app.public_ref,
        )
        .exclude(pk=action.pk)
        .exists()
        or AutomationPause.objects.filter(
            Q(subject_type=action.subject_type, subject_id=app.public_ref)
            | Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
        ).exists()
        or hard_bounce_open(app)
    ):
        raise ValueError("unreconciled native history")
    observed = int(now.timestamp())
    expires = min(observed + 300, int(challenge.expires_at.timestamp()))
    if expires <= observed:
        raise ValueError("expired")
    manifest = {
        "source": "django_history",
        "effect": SEND_VERIFICATION,
        "finding": receipts.required_findings(SEND_VERIFICATION)["django_history"],
        "adapter": "django-first-verification-v1",
        "scope": expected,
        "action": action.pk,
        "submitted_event": received.pk,
        "version": str(version.public_id),
        "challenge": str(challenge.public_id),
        "observed_at": observed,
        "expires_at": expires,
    }
    return manifest


class Command(BaseCommand):
    help = "Publish one native-history observation for an exact first verification; read-only PostgreSQL."

    def add_arguments(self, parser):
        parser.add_argument("--action-id", type=int, required=True)
        parser.add_argument("--scope", required=True)
        parser.add_argument("--source-directory", type=Path, required=True)

    def handle(self, action_id, scope, source_directory, **options):
        try:
            with receipts.publication(source_directory, scope) as directory:
                with transaction.atomic():
                    manifest = _observe(action_id, scope)
                ref = receipts.digest(manifest)
                with receipts.open_directory(
                    "evidence", parent=directory, uid=os.geteuid()
                ) as evidence:
                    receipts.replace_json(evidence, ref + ".json", manifest)
                receipts.replace_json(
                    directory,
                    scope + ".json",
                    {
                        "scope": scope,
                        "finding": manifest["finding"],
                        "receipt_sha256": ref,
                        "observed_at": manifest["observed_at"],
                        "expires_at": manifest["expires_at"],
                    },
                )
        except (
            OSError,
            DatabaseError,
            ObjectDoesNotExist,
            MultipleObjectsReturned,
            ValueError,
        ):
            raise CommandError(
                "Django history could not establish this first verification"
            ) from None
