"""P5 provisioning records (023 sections 4 and 11; D-47). Synthetic only: the adapter is a local fake, no provider key
exists, and every address is in a configured `.test` domain.

- `AddressReservation`: one live reservation per normalized address. System and role addresses are refused by the
  naming rules before a row is written. Basis `existing_holder` (provisioning.holders) is a mailbox the case's person
  already holds: at most one live one per application, and migration 0016 lets nothing else name an address for a case
  marked that way.
- `ProvisioningRequest`: one live request per application. Its identity, method, limits and the prerequisite digest
  are fixed at insert; approval is written once, against the digest of what the approver saw. A changed prerequisite
  supersedes the request; it never mutates it.
- `ProvisioningAttempt`: each exchange with the mail host, committed `sending` before the call (a "never twice"
  record, as P4's envelope attempts).
- `ProvisioningEvidence`: what established a mailbox: the adapter's allowlisted read, or the checklist creator's
  record and a different named verifier's attestation. Append-only.
- `MemberReset` (023 section 18): one mailbox password reset an active member asked for. Not a credential series.
"""

import uuid

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Now

LIVE_REQUEST = (
    "awaiting_approval",
    "approved",
    "create_pending",
    "create_uncertain",
    "found_by_evidence",
    "created",
    "verify_uncertain",
    "verified",
    "setup_pending",
    "setup_complete",
    "stopping",
)
REQUEST_STATUSES = (
    *LIVE_REQUEST,
    "active",
    "conflict",
    "failed_needs_staff",
    "superseded",
    "stopped",
    "recovered_after_stop",
)


class AddressReservation(models.Model):
    class Basis(models.TextChoices):
        NAMING_RULE = "naming_rule"
        REVIEWED_EXCEPTION = "reviewed_exception"
        EXISTING_HOLDER = "existing_holder"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="reservations",
    )
    local_part = models.CharField(max_length=64)
    domain = models.CharField(max_length=253)
    basis = models.CharField(max_length=24, choices=Basis.choices)
    reviewed_by = models.CharField(max_length=200, blank=True, default="")
    released_at = models.DateTimeField(null=True, blank=True)
    released_by = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("local_part"),
                Lower("domain"),
                condition=Q(released_at__isnull=True),
                name="reservation_live_address_unique",
            ),
            models.UniqueConstraint(
                fields=["application"],
                condition=Q(basis="existing_holder", released_at__isnull=True),
                name="reservation_one_live_holder",
            ),
            models.CheckConstraint(
                condition=Q(
                    basis__in=["naming_rule", "reviewed_exception", "existing_holder"]
                ),
                name="reservation_basis_valid",
            ),
            models.CheckConstraint(
                condition=Q(basis="naming_rule") | ~Q(reviewed_by=""),
                name="reservation_exception_reviewed",
            ),
            models.CheckConstraint(
                condition=Q(
                    local_part__regex=r"^[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?$"
                )
                & ~Q(local_part__contains=".."),
                name="reservation_local_part_safe",
            ),
        ]

    @property
    def address(self) -> str:
        return f"{self.local_part}@{self.domain}"


class ProvisioningRequest(models.Model):
    class Method(models.TextChoices):
        API = "api"
        CHECKLIST = "checklist"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="provisioning_requests",
    )
    reservation = models.ForeignKey(
        AddressReservation, on_delete=models.PROTECT, related_name="requests"
    )
    method = models.CharField(max_length=16, choices=Method.choices)
    quota_mb = models.PositiveIntegerField()
    send_limit = models.PositiveIntegerField()
    prerequisite_digest = models.CharField(max_length=64)
    approval_digest = models.CharField(
        max_length=64
    )  # what the approver must confirm: address, limits, method, digest
    status = models.CharField(max_length=24, default="awaiting_approval")
    approved_by = models.CharField(max_length=200, blank=True, default="")
    approved_at = models.DateTimeField(null=True, blank=True)
    stop_requested_at = models.DateTimeField(
        null=True, blank=True
    )  # 023 11.5: orthogonal to the status
    superseded_by = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="supersedes",
    )
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        permissions = [
            (
                "approve_provisioning",
                "Approve the exact mailbox for an applicant (P5-D-3; named grant only)",
            ),
            (
                "operate_provisioning",
                "Record checklist provisioning, attest verification and decide conflicts",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["application"],
                condition=Q(status__in=LIVE_REQUEST),
                name="provisioning_one_live_request",
            ),
            models.CheckConstraint(
                condition=Q(status__in=REQUEST_STATUSES),
                name="provisioning_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(method__in=["api", "checklist"]),
                name="provisioning_method_valid",
            ),
            models.CheckConstraint(
                condition=Q(quota_mb__gte=1), name="provisioning_quota_positive"
            ),  # never unlimited
            models.CheckConstraint(
                condition=Q(send_limit__gte=1) & Q(send_limit__lte=9600),
                name="provisioning_send_limit_range",
            ),
            models.CheckConstraint(
                condition=(Q(approved_by="") & Q(approved_at__isnull=True))
                | (~Q(approved_by="") & Q(approved_at__isnull=False)),
                name="provisioning_approval_consistent",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["awaiting_approval", "superseded", "stopped"])
                | ~Q(approved_by=""),
                name="provisioning_progress_needs_approval",
            ),
            models.CheckConstraint(
                condition=~Q(superseded_by=F("id")),
                name="provisioning_not_self_superseding",
            ),
        ]


class ProvisioningAttempt(models.Model):
    class Step(models.TextChoices):
        CREATE = "create"
        READ = "read"

    class Outcome(models.TextChoices):
        SENDING = "sending"
        SUCCEEDED = "succeeded"
        ABSENT = "absent"  # an authoritative read found no such mailbox
        CONFLICT = "conflict"
        REJECTED = "rejected"
        UNKNOWN = "unknown"
        FOUND_BY_EVIDENCE = "found_by_evidence"
        NOT_CREATED = "not_created"  # an unknown create later read as absent

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    request = models.ForeignKey(
        ProvisioningRequest, on_delete=models.PROTECT, related_name="attempts"
    )
    step = models.CharField(max_length=16, choices=Step.choices)
    series = models.PositiveIntegerField(default=0)
    outcome = models.CharField(
        max_length=24, choices=Outcome.choices, default=Outcome.SENDING
    )
    code = models.CharField(max_length=64, blank=True, default="")
    absent_before = models.BooleanField(
        default=False
    )  # 023 11.3: an authoritative absent read in the same claim
    started_at = models.DateTimeField(db_default=Now())
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(step__in=["create", "read"]),
                name="provisioning_attempt_step_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    outcome__in=[
                        "sending",
                        "succeeded",
                        "absent",
                        "conflict",
                        "rejected",
                        "unknown",
                        "found_by_evidence",
                        "not_created",
                    ]
                ),
                name="provisioning_attempt_outcome_valid",
            ),
            models.UniqueConstraint(
                fields=["request"],
                condition=Q(step="create", outcome__in=["sending", "unknown"]),
                name="provisioning_one_open_create",
            ),
        ]


class ProvisioningEvidence(models.Model):
    class Kind(models.TextChoices):
        ADAPTER_READ = "adapter_read"
        CHECKLIST_CREATED = "checklist_created"
        CHECKLIST_ATTESTED = "checklist_attested"
        STAFF_CONFIRMED = "staff_confirmed"  # a found_by_evidence outcome confirmed by staff (023 11.3)

    request = models.ForeignKey(
        ProvisioningRequest, on_delete=models.PROTECT, related_name="evidence"
    )
    kind = models.CharField(max_length=24, choices=Kind.choices)
    actor_ref = models.CharField(max_length=200)
    facts = models.JSONField(
        default=dict
    )  # allowlisted: name, quota, limit, suspended; never a credential
    note = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    kind__in=[
                        "adapter_read",
                        "checklist_created",
                        "checklist_attested",
                        "staff_confirmed",
                    ]
                ),
                name="provisioning_evidence_kind_valid",
            ),
            models.CheckConstraint(
                condition=~Q(actor_ref=""), name="provisioning_evidence_has_actor"
            ),
        ]


SETUP_STATES = (
    "invitation_pending",
    "invitation_sending",
    "invited",
    "invitation_uncertain",
    "invitation_failed",
    "presented",
    "set_pending",
    "completed",
    "set_uncertain",
    "expired",
    "cancelled",
    "superseded",
)
LIVE_SETUP = (
    "invitation_pending",
    "invitation_sending",
    "invited",
    "presented",
    "set_pending",
)


class CredentialSetupManager(models.Manager):
    """Never selects the sealed password unless a caller asks for it by name (`.undefer("reveal_ciphertext")` or an
    attribute read, which loads it lazily). Two reasons: the secret is not carried through code that has no use for it,
    and the source observer's database role (workflow 0009) may read every column of this table except that one, so an
    ordinary whole-row ORM read must not name it."""

    def get_queryset(self):
        return super().get_queryset().defer("reveal_ciphertext")


class CredentialSetup(models.Model):
    """023 sections 11.2, 11.5 and 11.7 (5B.2): one credential series for a verified mailbox, in one of three modes.

    `set_your_own` (P5-D-6, the default): a set-your-own-password invitation. The token is minted by the worker at send
    time and only its SHA-256 is stored, once. `one_time_password` (the first-generation alternative, 034 row 39): the
    worker sets a generated password, checks it by an IMAP login and sends it in the welcome; no token exists.
    `one_time_link` (bbl.14, owner decision 2026-12-11): the worker generates and sets the password and proves it by the
    same IMAP login, but the welcome carries a one-time, expiring link; the password is sealed under the link's own token
    (`provisioning.reveal`) into `reveal_ciphertext`, shown once on the link's page and destroyed by the database on every
    exit from invited and presented. Nothing selects this mode until bbl.14.4. In every mode the recipient is the
    verified external address at the moment the series was opened, and is fixed. The password is never stored in the
    clear anywhere: it travels only in the POST or the worker's memory and the in-process credential call, and in link
    mode additionally as an AES-256-GCM ciphertext that the stored token hash cannot open.
    """

    class Mode(models.TextChoices):
        SET_YOUR_OWN = "set_your_own"
        ONE_TIME_PASSWORD = "one_time_password"
        ONE_TIME_LINK = "one_time_link"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    request = models.ForeignKey(
        ProvisioningRequest, on_delete=models.PROTECT, related_name="setups"
    )
    series = models.PositiveIntegerField()
    # A database default too, so a row written without the column (the release before this one, during a deploy) is
    # the link flow it always was.
    mode = models.CharField(
        max_length=24,
        choices=Mode.choices,
        default=Mode.SET_YOUR_OWN,
        db_default=Mode.SET_YOUR_OWN,
    )
    recipient = models.CharField(max_length=320)
    token_sha256 = models.CharField(max_length=64, blank=True, default="")
    # bbl.14.1: the sealed password of a one_time_link series. Written once by the worker's result write (state invited),
    # read only by the reveal page, and set to NULL by the database on every other state (migration 0011). Older images
    # never write either column. Never selected by default (see CredentialSetupManager).
    reveal_ciphertext = models.BinaryField(null=True, blank=True, editable=False)
    revealed_at = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=24, default="invitation_pending")
    expires_at = models.DateTimeField(null=True, blank=True)
    set_attempts = models.PositiveIntegerField(default=0)
    set_started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    objects = CredentialSetupManager()

    class Meta:
        indexes = [
            # bbl.14.5: the health alarm for a series that is past its expiry and still holds a sealed password
            # (`config.system_health.link_health`) reads only the few rows that are armed, never the whole table.
            models.Index(
                fields=["expires_at"],
                condition=Q(reveal_ciphertext__isnull=False),
                name="setup_sealed_expiry_idx",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["request", "series"], name="setup_series_unique"
            ),
            models.UniqueConstraint(
                fields=["request"],
                condition=Q(state__in=LIVE_SETUP),
                name="setup_one_live_per_request",
            ),
            models.UniqueConstraint(
                fields=["token_sha256"],
                condition=~Q(token_sha256=""),
                name="setup_token_unique",
            ),
            models.CheckConstraint(
                condition=Q(state__in=SETUP_STATES), name="setup_state_valid"
            ),
            models.CheckConstraint(
                condition=Q(
                    mode__in=["set_your_own", "one_time_password", "one_time_link"]
                ),
                name="setup_mode_valid",
            ),
            # A link series carries its token once invited; a one-time-password series never has one. A one_time_link
            # series is also exempt in set_pending (bbl.14.1): the worker commits set_pending before any token exists
            # (password_welcome), so a timed-out round can be swept; the token and expiry arrive with `invited`.
            models.CheckConstraint(
                condition=Q(mode="one_time_password")
                | (Q(mode="one_time_link") & Q(state="set_pending"))
                | ~Q(state__in=["invited", "presented", "set_pending", "completed"])
                | (~Q(token_sha256="") & Q(expires_at__isnull=False)),
                name="setup_invited_has_token",
            ),
            models.CheckConstraint(
                condition=Q(state="completed") | Q(completed_at__isnull=True),
                name="setup_completed_consistent",
            ),
            # bbl.14.1: the sealed password exists only on a live link series, and the reveal time only on a completed
            # one. (The trigger of migration 0011 also nulls the ciphertext on any move out of invited or presented.)
            models.CheckConstraint(
                condition=Q(reveal_ciphertext__isnull=True)
                | (Q(mode="one_time_link") & Q(state__in=["invited", "presented"])),
                name="setup_reveal_ciphertext_live",
            ),
            models.CheckConstraint(
                condition=Q(revealed_at__isnull=True)
                | (Q(mode="one_time_link") & Q(state="completed")),
                name="setup_revealed_consistent",
            ),
        ]


REVOCATION_KINDS = (
    "setup_links",
    "password_rotation",
    "owned_forwarders",
    "inbound_forwarders",
    "catch_all",
    "sessions",
    "app_credentials",
)
REVOCATION_STATES = (
    "requested",
    "pending",
    "applied_unverified",
    "verified",
    "not_applicable",
    "unsupported",
    "exception",
)


class AccessRevocation(models.Model):
    """023 sections 6 and 11.6 (5B.3): one obligation to remove access after withdrawal or closure. `verified` only for
    state that can be read back; `applied_unverified` for a write that cannot (a password rotation); `unsupported` for
    what no documented mechanism covers (sessions, app credentials), which ends only by an owner-accepted `exception`
    with a reason. Never a deletion of mailbox data."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    request = models.ForeignKey(
        ProvisioningRequest, on_delete=models.PROTECT, related_name="revocations"
    )
    kind = models.CharField(max_length=24)
    state = models.CharField(max_length=24, default="requested")
    note = models.CharField(max_length=500, blank=True, default="")
    decided_by = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        permissions = [
            (
                "close_application",
                "Withdraw or close an application on the applicant's behalf (POL-12)",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["request", "kind"], name="revocation_one_per_kind"
            ),
            models.CheckConstraint(
                condition=Q(kind__in=REVOCATION_KINDS), name="revocation_kind_valid"
            ),
            models.CheckConstraint(
                condition=Q(state__in=REVOCATION_STATES), name="revocation_state_valid"
            ),
            models.CheckConstraint(
                condition=~Q(state="exception") | ~Q(decided_by=""),
                name="revocation_exception_decided",
            ),
        ]


class WithdrawalConfirmation(models.Model):
    """P5-D-8 (5B.3): an explicit, verified withdrawal. Staff send a one-time link to the verified address on the
    applicant's request; GET shows what withdrawing means, POST commits. Only the token's SHA-256 is stored."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    application = models.ForeignKey(
        "applications.Application", on_delete=models.PROTECT, related_name="withdrawals"
    )
    recipient = models.CharField(max_length=320)
    token_sha256 = models.CharField(max_length=64, blank=True, default="")
    state = models.CharField(
        max_length=16, default="pending"
    )  # pending, sent, used, expired, superseded, uncertain
    expires_at = models.DateTimeField(null=True, blank=True)
    requested_by = models.CharField(max_length=200)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["token_sha256"],
                condition=~Q(token_sha256=""),
                name="withdrawal_token_unique",
            ),
            models.UniqueConstraint(
                fields=["application"],
                condition=Q(state__in=["pending", "sent"]),
                name="withdrawal_one_live_per_application",
            ),
            models.CheckConstraint(
                condition=Q(
                    state__in=[
                        "pending",
                        "sent",
                        "used",
                        "expired",
                        "superseded",
                        "uncertain",
                    ]
                ),
                name="withdrawal_state_valid",
            ),
            models.CheckConstraint(
                condition=~Q(requested_by=""), name="withdrawal_has_requester"
            ),
        ]


class CommunityAccess(models.Model):
    """Reviewed Discord binding and current desired grants; no implicit stage entitlement.

    The sealed identity contains the immutable user ID and reviewed membership epoch.
    identity_key is a keyed lookup digest, not an email or public username. This first
    slice permits one binding per application; replacing a person requires review.
    """

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    application = models.OneToOneField(
        "applications.Application", on_delete=models.PROTECT
    )
    guild_id = models.CharField(max_length=20)
    identity_key = models.CharField(max_length=64)
    sealed_identity = models.TextField()
    revision = models.PositiveIntegerField(default=1)
    desired_roles = models.JSONField(default=list)
    identity_evidence = models.CharField(max_length=64)
    decision_evidence = models.CharField(max_length=64)
    certified_evidence = models.CharField(max_length=64, blank=True, default="")
    leaders_evidence = models.CharField(max_length=64, blank=True, default="")
    reviewed_by = models.CharField(max_length=200)
    revoked = models.BooleanField(default=False)
    requires_review = models.BooleanField(default=False)
    verified_roles = models.JSONField(default=list)
    removal_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        permissions = [
            (
                "approve_community_access",
                "Review community identity and independent access grants",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["guild_id", "identity_key"],
                condition=~Q(identity_key=""),
                name="community_identity_unique",
            ),
            models.CheckConstraint(
                condition=Q(revision__gte=1), name="community_revision_positive"
            ),
            models.CheckConstraint(
                condition=~Q(reviewed_by=""), name="community_has_reviewer"
            ),
            models.CheckConstraint(
                condition=Q(revoked=False) | Q(desired_roles=[]),
                name="community_revoked_no_grants",
            ),
        ]


class CommunityReceipt(models.Model):
    """Append-only codes and references; no Discord identities or response payloads."""

    access = models.ForeignKey(
        CommunityAccess, on_delete=models.PROTECT, related_name="receipts"
    )
    action_id = models.PositiveBigIntegerField()
    revision = models.PositiveIntegerField()
    operation = models.CharField(max_length=16)
    role = models.CharField(max_length=16, blank=True, default="")
    outcome = models.CharField(max_length=64)
    created_at = models.DateTimeField(db_default=Now())


MEMBER_RESET_STATES = (
    "pending",
    "send_unknown",
    "sent",
    "chosen",
    "setting",
    "done",
    "set_unknown",
    "failed",
    "superseded",
)


class MemberResetManager(models.Manager):
    """Never selects the sealed password unless a caller asks for it by name, as `CredentialSetupManager` does."""

    def get_queryset(self):
        return super().get_queryset().defer("sealed")


class MemberReset(models.Model):
    """dy7.11.3 (023 section 18): an active member's own reset of a lost mailbox password. The link goes to the member's
    proven private address and only the token's SHA-256 is stored. The chosen password waits, sealed
    (`provisioning.reveal.seal_handover`), only while the row is `chosen`, for the worker that holds the mail host key.
    Deliberately separate from `CredentialSetup`: a reset is not a credential series, and onboarding rules count those."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    request = models.ForeignKey(
        ProvisioningRequest, on_delete=models.PROTECT, related_name="member_resets"
    )
    recipient = models.CharField(max_length=320)
    state = models.CharField(max_length=16, default="pending", db_default="pending")
    code = models.CharField(
        max_length=64, blank=True, default="", db_default=""
    )  # the reason of the last outcome
    token_sha256 = models.CharField(
        max_length=64, blank=True, default="", db_default=""
    )
    sealed = models.BinaryField(null=True, blank=True, editable=False)
    attempts = models.PositiveSmallIntegerField(default=0, db_default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    chosen_at = models.DateTimeField(null=True, blank=True)
    set_started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    objects = MemberResetManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["request"],
                condition=Q(state="pending"),
                name="member_reset_one_pending",
            ),
            models.UniqueConstraint(
                fields=["request"],
                condition=Q(state__in=["sent", "chosen", "setting"]),
                name="member_reset_one_live",
            ),
            models.UniqueConstraint(
                fields=["token_sha256"],
                condition=~Q(token_sha256=""),
                name="member_reset_token_unique",
            ),
            models.CheckConstraint(
                condition=Q(state__in=MEMBER_RESET_STATES),
                name="member_reset_state_valid",
            ),
            models.CheckConstraint(
                condition=(Q(state="chosen") & Q(sealed__isnull=False))
                | (~Q(state="chosen") & Q(sealed__isnull=True)),
                name="member_reset_sealed_only_chosen",
            ),
        ]
