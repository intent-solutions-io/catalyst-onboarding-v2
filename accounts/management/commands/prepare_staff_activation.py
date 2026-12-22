"""Prepare an existing, verified human roster entry. Never replace an authenticator."""

import logging
import re

from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts import grants
from accounts.browser_access import eligible, invitation_name, mailbox_unique
from applications.identity import lock_recipient


class Command(BaseCommand):
    help = "Owner only. Bind a separately verified address and prepare first enrollment for 30 minutes."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--verified-email", required=True)
        parser.add_argument("--approval-ref", required=True)

    @transaction.atomic
    def handle(self, username, verified_email, approval_ref, **options):
        ref = grants.require_approval(approval_ref)
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", ref):
            raise CommandError("Use an opaque approval reference.")
        validate_email(verified_email)
        lock_recipient(verified_email)
        user = eligible().select_for_update().filter(username=username).first()
        if (
            not user
            or user.has_usable_password()
            or user.last_login
            or (user.email and user.email.casefold() != verified_email.casefold())
            or not mailbox_unique(user, verified_email)
            or TOTPDevice.objects.filter(user=user).exists()
            or StaticDevice.objects.filter(user=user).exists()
        ):
            raise CommandError(
                "First enrollment refused. Check roster, identity and existing credentials."
            )
        user.email = verified_email
        user.set_unusable_password()
        user.save(update_fields=["email", "password"])
        # Only the protected owner role can create devices. No login until both proofs succeed.
        TOTPDevice.objects.create(user=user, name=invitation_name(user), confirmed=True)
        recovery = StaticDevice.objects.create(
            user=user, name="recovery codes", confirmed=True
        )
        StaticToken.objects.bulk_create(
            [
                StaticToken(device=recovery, token=StaticToken.random_token())
                for _ in range(10)
            ]
        )
        logging.getLogger("accounts.staff_access").warning(
            "Staff activation prepared account=%s approval=%s", user.pk, ref
        )
        self.stdout.write(
            "Enrollment prepared. Use the private setup page within 30 minutes."
        )
