# dy7.11.3: the member's own mailbox password reset (023 section 18). A new table only, so the release before this one is
# unaffected; its protection, grants and erasure functions are 0014.
import uuid

import django.db.models.deletion
import django.db.models.functions.datetime
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("provisioning", "0012_sealed_expiry_index")]

    operations = [
        migrations.CreateModel(
            name="MemberReset",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "public_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("recipient", models.CharField(max_length=320)),
                (
                    "state",
                    models.CharField(
                        db_default="pending", default="pending", max_length=16
                    ),
                ),
                (
                    "code",
                    models.CharField(
                        blank=True, db_default="", default="", max_length=64
                    ),
                ),
                (
                    "token_sha256",
                    models.CharField(
                        blank=True, db_default="", default="", max_length=64
                    ),
                ),
                (
                    "sealed",
                    models.BinaryField(blank=True, editable=False, null=True),
                ),
                (
                    "attempts",
                    models.PositiveSmallIntegerField(db_default=0, default=0),
                ),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("chosen_at", models.DateTimeField(blank=True, null=True)),
                ("set_started_at", models.DateTimeField(blank=True, null=True)),
                (
                    "created_at",
                    models.DateTimeField(
                        db_default=django.db.models.functions.datetime.Now()
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        db_default=django.db.models.functions.datetime.Now()
                    ),
                ),
                (
                    "request",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="member_resets",
                        to="provisioning.provisioningrequest",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(("state", "pending")),
                        fields=("request",),
                        name="member_reset_one_pending",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(
                            ("state__in", ["sent", "chosen", "setting"])
                        ),
                        fields=("request",),
                        name="member_reset_one_live",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(("token_sha256", ""), _negated=True),
                        fields=("token_sha256",),
                        name="member_reset_token_unique",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            (
                                "state__in",
                                (
                                    "pending",
                                    "send_unknown",
                                    "sent",
                                    "chosen",
                                    "setting",
                                    "done",
                                    "set_unknown",
                                    "failed",
                                    "superseded",
                                ),
                            )
                        ),
                        name="member_reset_state_valid",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("state", "chosen"), ("sealed__isnull", False)),
                            models.Q(
                                models.Q(("state", "chosen"), _negated=True),
                                ("sealed__isnull", True),
                            ),
                            _connector="OR",
                        ),
                        name="member_reset_sealed_only_chosen",
                    ),
                ],
            },
        ),
    ]
