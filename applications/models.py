"""Applicant dossier models for the first slice (005 S1.4). Fields and constraints only: stage changes,
version allocation and adoption happen in services (S1-T4 onward), never here.

Protected history (ADR-14, D-17, D-22): SubmissionVersion and ApplicationEvent are append-only for the
application role, enforced by database privileges and a trigger (migration 0002). VersionAdoption is
append-only for every role, with no retention exception (migration 0003). RetentionAudit is written only
by the 0002 trigger and never changed. Stated limitation: the migration owner can alter these
protections and a superuser bypasses them; they are not administrator-proof.
"""

import uuid

from django.db import models
from django.db.models import Q
from django.db.models.functions import Now

from . import reference as references

# Journey stages (004 section 2). "Open" means any non-terminal stage, including `active` and `lapsed`: a lapsed
# application (bgl.7; 034 row 21) is quiet, not closed. It still holds its email key, a repeat submission from that
# address is a revision of it, and erasure and retention treat it as open. A reply or a signature reopens it to the
# stage it lapsed from (correspondence.lapse).
OPEN_STAGES = (
    "submitted",
    "contact_verified",
    "evidence",
    "assessing",
    "awaiting_answers",
    "awaiting_decision",
    "on_hold",
    "admitted",
    "agreements",
    "agreements_complete",
    "provisioning",
    "active",
    "lapsed",
)
TERMINAL_STAGES = ("declined", "withdrawn", "closed")
# Cases the coordinator and the staff-item resolver treat as having nothing left to do: terminal, or an active member.
DONE_STAGES = (*TERMINAL_STAGES, "active")


class Stage(models.TextChoices):
    SUBMITTED = "submitted"
    CONTACT_VERIFIED = "contact_verified"
    EVIDENCE = "evidence"
    ASSESSING = "assessing"
    AWAITING_ANSWERS = "awaiting_answers"
    AWAITING_DECISION = "awaiting_decision"
    ON_HOLD = "on_hold"
    ADMITTED = "admitted"
    AGREEMENTS = "agreements"
    AGREEMENTS_COMPLETE = "agreements_complete"
    PROVISIONING = "provisioning"
    ACTIVE = "active"
    LAPSED = "lapsed"  # bgl.7: quiet after the last reminder; open, reopened by a reply or a signature
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"
    CLOSED = "closed"


class Application(models.Model):
    public_ref = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # bgl.5: the applicant-facing `CAT-XXXX-XXXX` label (applications.reference), set once at creation; a label for
    # subjects and the dossier, never an authenticator. An imported first-generation application passes its own. The
    # INSERT trigger (migration 0011) also covers a previous image that omits the new column.
    reference = models.CharField(
        max_length=13,
        unique=True,
        default=references.new_reference,
        editable=False,
        db_default="",
    )
    email = models.CharField(max_length=320)  # as typed; used for sending
    email_key = models.CharField(max_length=320)  # normalized identity key (005 S1.3)
    display_name = models.CharField(max_length=200)
    stage = models.CharField(
        max_length=32, choices=Stage.choices, default=Stage.SUBMITTED
    )
    contact_verified_at = models.DateTimeField(null=True, blank=True)
    next_version_number = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["email_key"],
                condition=Q(stage__in=OPEN_STAGES),
                name="application_one_open_per_email_key",
            ),
            models.CheckConstraint(
                condition=Q(stage__in=OPEN_STAGES + TERMINAL_STAGES),
                name="application_stage_valid",
            ),
            models.CheckConstraint(
                condition=Q(next_version_number__gte=1),
                name="application_next_version_positive",
            ),
            # 9kg.32: an erased key is a tombstone (`erased:<public_ref>`, erasure.catalog), unique by construction and
            # held unique here, so a tombstone never collides with another or stands in for a real key (no `@`).
            models.UniqueConstraint(
                fields=["email_key"],
                condition=Q(email_key__startswith="erased:"),
                name="application_tombstone_key_unique",
            ),
            models.CheckConstraint(
                condition=Q(reference__regex=references.STORED_PATTERN),
                name="application_reference_format",
            ),
        ]

    def __str__(self):
        return f"{self.display_name} <{self.email}>"


class SubmissionVersion(models.Model):
    class Origin(models.TextChoices):
        FORM = "form"
        REPEAT_AFTER_VERIFICATION = "repeat_after_verification"
        # catalyst-v2-bbl.23.2: a person who already held a company mailbox, recorded from verified evidence by the
        # one-time reconciliation. No form was submitted, so neither other value would be true.
        HOLDER_RECORD = "holder_record"

    application = models.ForeignKey(
        Application, on_delete=models.PROTECT, related_name="versions"
    )
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    version_number = models.PositiveIntegerField()
    origin = models.CharField(max_length=32, choices=Origin.choices)
    submitted_fields = models.JSONField()
    received_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["application", "version_number"],
                name="version_number_unique_per_application",
            ),
            models.CheckConstraint(
                condition=Q(version_number__gte=1), name="version_number_positive"
            ),
            models.CheckConstraint(
                condition=Q(
                    origin__in=["form", "repeat_after_verification", "holder_record"]
                ),
                name="version_origin_valid",
            ),
            # Target of the composite foreign key from VersionAdoption (same application).
            models.UniqueConstraint(
                fields=["id", "application"], name="version_id_application_unique"
            ),
        ]


class ContactChallenge(models.Model):
    application = models.ForeignKey(
        Application, on_delete=models.PROTECT, related_name="challenges"
    )
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email_at_issue = models.CharField(max_length=320)
    created_at = models.DateTimeField(db_default=Now())
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # "Active" = not used and not superseded; expiry is a time comparison and is not encoded here.
            models.UniqueConstraint(
                fields=["application"],
                condition=Q(used_at__isnull=True, superseded_at__isnull=True),
                name="challenge_one_active_per_application",
            ),
            models.CheckConstraint(
                condition=Q(expires_at__gt=models.F("created_at")),
                name="challenge_expires_after_creation",
            ),
            # Target of the composite foreign key from VersionAdoption (same application).
            models.UniqueConstraint(
                fields=["id", "application"], name="challenge_id_application_unique"
            ),
        ]


class VersionAdoption(models.Model):
    """The verified address owner explicitly confirmed this version (005 S1.2; REQ-033).

    Protected history (D-22): no role may update, delete or truncate it (migration 0003); there is no
    retention path for adoptions until POL-10 decides one for the connected records."""

    application = models.ForeignKey(
        Application, on_delete=models.PROTECT, related_name="adoptions"
    )
    submission_version = models.OneToOneField(
        SubmissionVersion, on_delete=models.PROTECT, related_name="adoption"
    )
    via_challenge = models.ForeignKey(
        ContactChallenge, on_delete=models.PROTECT, related_name="adoptions"
    )
    adopted_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            # S1: at most one adoption per application.
            models.UniqueConstraint(
                fields=["application"], name="adoption_one_per_application"
            ),
        ]
        # The adopted version and the challenge must belong to this same application: composite foreign
        # keys added by migration 0001 (Django has no composite foreign key field).


class CurrentTransactionId(models.Func):
    template = "pg_current_xact_id()::text::bigint"
    output_field = models.BigIntegerField()


class ApplicationEvent(models.Model):
    class ActorType(models.TextChoices):
        SYSTEM = "system"
        APPLICANT = "applicant"
        STAFF = "staff"
        AGENT = "agent"  # 039: Bob, the onboarding agent (config.authority); never a person, never the owner

    application = models.ForeignKey(
        Application, on_delete=models.PROTECT, related_name="events"
    )
    kind = models.CharField(max_length=64)
    actor_type = models.CharField(max_length=16, choices=ActorType.choices)
    actor_ref = models.CharField(max_length=200, blank=True, default="")
    occurred_at = models.DateTimeField(db_default=Now())
    data = models.JSONField(default=dict)  # never secrets or tokens
    # The top-level transaction that inserted the row (the same inside a savepoint), always the database's own
    # value (migration 0006 overwrites a supplied one). The pause guard (workflow 0005; 9kg.6) compares it with
    # the current transaction, as the decision backstop does (assessments 0008).
    created_txid = models.BigIntegerField(db_default=CurrentTransactionId())

    def recorded_atomically_with(self, other):
        """Compare persisted events on the same case without exposing the database marker."""
        return (
            not self._state.adding
            and not other._state.adding
            and self._state.db == other._state.db
            and self.application_id == other.application_id
            and self.created_txid == other.created_txid
        )

    class Meta:
        indexes = [
            models.Index(
                fields=["application", "occurred_at"], name="event_application_time"
            ),
            models.Index(
                fields=["application"],
                condition=Q(kind="needs_staff_attention"),
                name="event_staff_attention",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(actor_type__in=["system", "applicant", "staff", "agent"]),
                name="event_actor_type_valid",
            ),
        ]


class Invitation(models.Model):
    """An address the owner invited to apply while intake is invitation-only (9kg.43; 029 sections 4.1 and 7).

    Bound to the email key, never a bearer token: the existing mail confirmation proves control of the address.
    Issued only by the owner-run `catalyst_invite` (the application role may not insert, migration 0005); a repeat
    issuance supersedes the live one. Consumed at confirmation by one conditional update (applications.invitations),
    never at acceptance, so an unconfirmed submission does not spend it. Identity, issuer, note and expiry are fixed by
    trigger; use, supersession and the consuming application are written once. The row is the audit record of the
    issuance: who, when, until when, and which wording the invitation mail carried (9kg.52: the version and content
    digest of the `data_notice` template rendered into the mail, and the `invitation` template's own digest; null
    and empty for a row issued before the notice existed). Fixed by trigger like the rest of the issuance (migration
    0008).
    """

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email_key = models.CharField(
        max_length=320
    )  # the identity key (applications.identity), as on Application
    issued_by = models.CharField(max_length=200)
    note = models.CharField(max_length=500, blank=True, default="")
    issued_at = models.DateTimeField(db_default=Now())
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)
    application = models.ForeignKey(
        Application,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invitations",
    )
    updated_at = models.DateTimeField(db_default=Now())
    notice_template_version = models.PositiveIntegerField(
        null=True, blank=True
    )  # 9kg.52: the data notice in the mail
    notice_sha256 = models.CharField(max_length=64, blank=True, db_default="")
    mail_template_sha256 = models.CharField(
        max_length=64, blank=True, db_default=""
    )  # 9kg.52: the invitation wording

    class Meta:
        constraints = [
            # "Live" = not used and not superseded; expiry is a time comparison and is not encoded here.
            models.UniqueConstraint(
                fields=["email_key"],
                condition=Q(used_at__isnull=True, superseded_at__isnull=True),
                name="invitation_one_live_per_email_key",
            ),
            models.CheckConstraint(
                condition=Q(expires_at__gt=models.F("issued_at")),
                name="invitation_expires_after_issue",
            ),
            models.CheckConstraint(
                condition=~Q(issued_by=""), name="invitation_has_issuer"
            ),
            models.UniqueConstraint(
                fields=["email_key"],
                condition=Q(email_key__startswith="erased:"),
                name="invitation_tombstone_key_unique",
            ),  # 9kg.32
        ]


class MemberAgreementOnFile(models.Model):
    """An invited member whose first-generation agreements are on file (9kg.52; 030 Q4, D-51): "referenced, not
    re-signed". The owner records it by hand from the private roster through the owner-run `catalyst_member_on_file`
    (the application role may not insert, migration 0008): which agreement types it covers, each with the version as
    an owner-typed plain label (`covers`: {"nda": "...", "user_agreement": "..."}), and that completion was verified
    off-system. No legacy identifier and no document copy enters v2; a member without a verified completion gets no
    row (a new participant). Keyed on the email key like Invitation; recorded only for an address v2 already knows
    (an invitation or an application). The row is the audit record: everything is fixed by trigger, a correction
    supersedes the live row (written once), nothing is ever deleted. The agreement path reads it (agreements.completion:
    a covered type is "referenced", never issued and never a verified instance); the dossier, the agreements screen
    and the decision form show it; the decision service refuses a decline for it (030 Q8).
    """

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email_key = models.CharField(max_length=320)
    covers = (
        models.JSONField()
    )  # {agreement type key: owner-typed version label}; never an identifier or a copy
    completion_verified = (
        models.BooleanField()
    )  # always true: the constraint is the rule, the command is the gate
    recorded_by = models.CharField(max_length=60)
    recorded_at = models.DateTimeField(db_default=Now())
    superseded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["email_key"],
                condition=Q(superseded_at__isnull=True),
                name="member_on_file_one_live_per_email_key",
            ),
            models.CheckConstraint(
                condition=Q(completion_verified=True),
                name="member_on_file_completion_verified",
            ),
            models.CheckConstraint(
                condition=~Q(covers={}), name="member_on_file_covers_something"
            ),
            models.CheckConstraint(
                condition=~Q(recorded_by=""), name="member_on_file_has_recorder"
            ),
            models.UniqueConstraint(
                fields=["email_key"],
                condition=Q(email_key__startswith="erased:"),
                name="member_on_file_tombstone_key_unique",
            ),  # 9kg.32
        ]


class RetentionAudit(models.Model):
    """One row per audited retention delete; inserted only by the protection trigger (migration 0002).
    Records which application's record was removed and a SHA-256 digest of the deleted row, never its content.

    9kg.32: the digest is unkeyed and the reason is free text, so for an erased subject both are tombstoned by the
    erasure (class `audit_residue`, erasure.catalog); the erasure's own audit (erasure.ErasureAudit) holds codes only
    and no row digest."""

    at = models.DateTimeField(db_default=Now())
    actor = models.CharField(max_length=128)
    table_name = models.CharField(max_length=128)
    row_id = models.BigIntegerField()
    application_id = models.BigIntegerField()
    row_sha256 = models.CharField(max_length=64)
    reason = models.TextField()
