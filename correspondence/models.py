"""Correspondence records (005 S1.4; 016 sections 3.1 to 3.3 and 3.8, P2 task 2B.1).

S1: `OutboundMessage`, one record per send attempt, written by the send handler inside the lease-fenced
result transaction (`correspondence/verification.py`).

P2 (owner decisions D-27 to D-31; synthetic only):
- `MessageTemplate` and `MessageTemplateVersion`: owner-approved, immutable once approved (A1).
- `ApprovedMessage`: the one canonical, frozen record of a logical send, committed at enqueue and
  separate from its attempts (A-11). A worker rebuilds what to send from it alone.
- `ApprovedMessageQuestion`: which questions a message carried.
- `Question` (A-1) and, for inbound mail (2B.2, 2B.3), `MailboxCursor`, `InboundMessage`,
  `InboundMessageLocation` and `QuestionReplyLink`.
- `StaffItem` and `StaffItemResolution`: the staff exception queue with an immutable resolution record
  that exists with or without an application (A-2).

Grants (correspondence migration 0004) make every identity and content column INSERT-only for the
application role; no role may delete these rows.
"""

import uuid

from django.db import models
from django.db.models import Exists, F, OuterRef, Q
from django.db.models.functions import Now

# Variable names that carry a link or token. A template using any of them is secret-bearing (016 3.1):
# its rendered body is never stored or shown to staff.
LINK_VARIABLES = ["link", "confirmation_link", "token", "url"]

OUTBOUND_STATUSES = [
    "rendered",
    "accepted",
    "failed",
    "sending",
    "accepted_by_server",
    "rejected_temporary",
    "rejected_permanent",
    "transport_blocked",
    "unknown",
]
QUESTION_STATUSES = [
    "open",
    "reply_pending",
    "partially_answered",
    "satisfied",
    "withdrawn",
]
DISPOSITIONS = [
    "active",
    "accepted_by_server",
    "accepted_by_evidence",
    "rejected_permanent",
    "retries_exhausted",
    "transport_blocked",
    "operator_abandoned",
    "superseded",
]


class OutboundMessage(models.Model):
    """One send attempt. S1 rows use `accepted` and `failed`; P2 rows use the 016 A3 outcome classes and
    belong to an `ApprovedMessage`, numbered per message independently of the ledger's attempt count."""

    class Status(models.TextChoices):
        RENDERED = "rendered"
        ACCEPTED = "accepted"  # S1: accepted by the mail backend; not proof of delivery
        FAILED = "failed"  # S1
        SENDING = (
            "sending"  # P2: recorded before the SMTP exchange; left behind by a crash
        )
        ACCEPTED_BY_SERVER = (
            "accepted_by_server"  # a 250 after the end of data; never "delivered"
        )
        REJECTED_TEMPORARY = "rejected_temporary"
        REJECTED_PERMANENT = "rejected_permanent"
        TRANSPORT_BLOCKED = (
            "transport_blocked"  # a channel fault: not a verdict on the message
        )
        UNKNOWN = "unknown"  # the end-of-data marker was sent and no reply was observed

    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="outbound_messages",
    )
    pending_action = models.ForeignKey(
        "workflow.PendingAction",
        on_delete=models.PROTECT,
        related_name="outbound_messages",
    )
    attempt_number = models.PositiveIntegerField()
    template_key = models.CharField(max_length=64)
    template_version = models.CharField(max_length=32)
    recipient = models.CharField(max_length=320)
    message_id = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=24, choices=Status.choices)
    sent_at = models.DateTimeField(null=True, blank=True)
    # P2 (016 3.2)
    approved_message = models.ForeignKey(
        "ApprovedMessage",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="attempts",
    )
    attempt_series = models.PositiveIntegerField(
        db_default=0
    )  # database defaults keep S1 inserts valid
    protocol_phase_reached = models.CharField(max_length=16, blank=True, db_default="")
    smtp_reply_code = models.PositiveIntegerField(
        null=True, blank=True
    )  # the code only; reply text is never stored
    rendered_sha256 = models.CharField(max_length=64, blank=True, db_default="")
    server_accepted_at = models.DateTimeField(null=True, blank=True)
    filed_copy_state = models.CharField(
        max_length=16, blank=True, db_default="none"
    )  # 016 A4 (2B.2)
    created_at = models.DateTimeField(
        db_default=Now()
    )  # when the attempt row was written (G3 age)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["pending_action", "attempt_number"],
                name="outbound_unique_per_attempt",
            ),
            models.CheckConstraint(
                condition=Q(attempt_number__gte=1), name="outbound_attempt_positive"
            ),
            models.CheckConstraint(
                condition=Q(status__in=OUTBOUND_STATUSES), name="outbound_status_valid"
            ),
            models.UniqueConstraint(
                fields=["approved_message", "attempt_number"],
                condition=Q(approved_message__isnull=False),
                name="outbound_attempt_number_per_message",
            ),
        ]


class MessageTemplate(models.Model):
    key = models.CharField(max_length=64, unique=True)
    purpose = models.CharField(max_length=200)
    secret_bearing = models.BooleanField(default=False)
    created_at = models.DateTimeField(db_default=Now())


class MessageTemplateVersion(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft"
        APPROVED = "approved"
        RETIRED = "retired"

    template = models.ForeignKey(
        MessageTemplate, on_delete=models.PROTECT, related_name="versions"
    )
    version = models.PositiveIntegerField()
    subject = models.CharField(
        max_length=200
    )  # static: no variables in subjects (016 A1)
    # bgl.5 (the owner's parity direction of 2026-10-31; amends 016 A1 for the reference only): the sender appends
    # " [CAT-XXXX-XXXX]", the application's reference, to the static subject. Part of the content digest
    # (correspondence.rendering.version_digest), so approving a version approves whether its subject carries it.
    subject_reference = models.BooleanField(default=False, db_default=False)
    body_text = models.TextField()
    # bgl.11: the optional HTML alternative (blank: a text-only message). The same `$name` allow-list as the text; a
    # value is HTML-escaped when substituted, and a link variable may stand only in an href the author wrote
    # (correspondence.rendering). Part of content_sha256 when not blank, so an approved version stays immutable.
    body_html = models.TextField(blank=True, default="", db_default="")
    variables = models.JSONField(
        default=list
    )  # the allow-list of $names the body may use
    # Copied from the template at creation (code keeps them equal) so the database can enforce 3.1's rule.
    secret_bearing = models.BooleanField(default=False)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.DRAFT
    )
    approved_by = models.CharField(max_length=200, blank=True, default="")
    approved_at = models.DateTimeField(null=True, blank=True)
    content_sha256 = models.CharField(max_length=64)
    synthetic = models.BooleanField(
        default=True
    )  # placeholder wording; real wording needs POL-06 and POL-17
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        permissions = [
            (
                "approve_template_version",
                "Approve a message template version (owner only, D-29)",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "version"], name="template_version_unique"
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1), name="template_version_positive"
            ),
            models.CheckConstraint(
                condition=Q(status__in=["draft", "approved", "retired"]),
                name="template_version_status_valid",
            ),
            models.CheckConstraint(
                condition=~Q(status="approved")
                | (~Q(approved_by="") & Q(approved_at__isnull=False)),
                name="template_version_approved_has_approver",
            ),
            models.CheckConstraint(
                condition=Q(secret_bearing=True)
                | ~Q(variables__has_any_keys=LINK_VARIABLES),
                name="template_version_link_is_secret_bearing",
            ),
        ]


class Question(models.Model):
    """016 3.3 (A-1). In 2B.1 only what outbound sends need: approval and the status column. Withdrawal
    fields exist so later tasks add no column; the withdrawal service arrives in 2B.4."""

    class Status(models.TextChoices):
        OPEN = "open"
        REPLY_PENDING = "reply_pending"
        PARTIALLY_ANSWERED = "partially_answered"
        SATISFIED = "satisfied"
        WITHDRAWN = "withdrawn"

    class Origin(models.TextChoices):
        STAFF = "staff"
        MODEL = "model"

    class Approval(models.TextChoices):
        PROPOSED = "proposed"
        APPROVED = "approved"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    application = models.ForeignKey(
        "applications.Application", on_delete=models.PROTECT, related_name="questions"
    )
    text = models.TextField()
    origin = models.CharField(
        max_length=16, choices=Origin.choices, default=Origin.STAFF
    )
    approval_state = models.CharField(
        max_length=16, choices=Approval.choices, default=Approval.PROPOSED
    )
    approved_by = models.CharField(max_length=200, blank=True, default="")
    approved_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=24, choices=Status.choices, default=Status.OPEN
    )
    withdrawn_by = models.CharField(max_length=200, blank=True, default="")
    withdrawn_reason = models.CharField(max_length=200, blank=True, default="")
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    # P3 3B.3 (018 section 4 steps 5 and 6, section 15; 019 section 5). Set at insert, never updated.
    criterion_id = models.CharField(max_length=40, blank=True, default="")
    evidence_gap = models.CharField(
        max_length=300, blank=True, default=""
    )  # why the question is asked
    alternative_route = models.CharField(
        max_length=300, blank=True, default=""
    )  # another way to show the same
    requires_evidence = models.BooleanField(
        default=False
    )  # an answer should carry a link or an attachment
    raised_by = models.CharField(
        max_length=80, blank=True, default=""
    )  # "run:<uuid>" or "staff"; empty in P2
    round = models.PositiveIntegerField(
        default=0
    )  # the clarification round; 0 for P2 questions
    text_key = models.CharField(
        max_length=400, blank=True, default=""
    )  # normalized text, for deduplication
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        permissions = [
            (
                "approve_question",
                "Approve an applicant-specific question (operators, D-29)",
            ),
            (
                "withdraw_question",
                "Withdraw a question; never an answer (operator, A-8)",
            ),
            (
                "author_question",
                "Author an applicant-specific clarification question (P3 3B.3)",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=QUESTION_STATUSES), name="question_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(approval_state__in=["proposed", "approved"]),
                name="question_approval_valid",
            ),
            models.CheckConstraint(
                condition=Q(origin__in=["staff", "model"]), name="question_origin_valid"
            ),
            models.CheckConstraint(
                condition=~Q(approval_state="approved")
                | (~Q(approved_by="") & Q(approved_at__isnull=False)),
                name="question_approved_has_approver",
            ),
            # One live question per normalized text per application (018 step 5); a withdrawn one may be re-asked.
            models.UniqueConstraint(
                fields=["application", "text_key"],
                condition=~Q(text_key="") & ~Q(status="withdrawn"),
                name="question_text_unique_while_live",
            ),
        ]


class ApprovedMessage(models.Model):
    """016 3.2 (A-11): the frozen, authorized logical message. Authorization is set at insert; only the
    disposition changes afterwards."""

    class Kind(models.TextChoices):
        QUESTION = "question"
        REMINDER = "reminder"  # 2B.4
        STAFF_MESSAGE = "staff_message"  # 2B.4
        WELCOME = "welcome"  # P5 5B.2: queued by activation, sent by the P2 sender
        DECLINE = "decline"  # oc4.11: frozen by assessments.decline, sent by the P2 sender to a declined applicant
        LAPSE_NOTE = "lapse_note"  # bgl.7: the one closing note of a lapse (correspondence.lapse), sent by the P2 sender
        HOLD_NOTICE = "hold_notice"  # bgl.24: the one still-in-review note of a hold (assessments.hold), by the P2 sender
        # 039 slice F: Bob's checked answer from established knowledge entries (assessments.agent_reply); no
        # template and no staff draft, automated (a pause holds it), marked Auto-Submitted like every automated mail
        AGENT_ANSWER = "agent_answer"

    class Authority(models.TextChoices):
        SYSTEM_POLICY = "system_policy"
        STAFF = "staff"
        AGENT = "agent"  # 039: authorized by the onboarding agent under config.authority, never a person

    class Disposition(models.TextChoices):
        ACTIVE = "active"
        ACCEPTED_BY_SERVER = "accepted_by_server"
        ACCEPTED_BY_EVIDENCE = "accepted_by_evidence"
        REJECTED_PERMANENT = "rejected_permanent"
        RETRIES_EXHAUSTED = "retries_exhausted"
        TRANSPORT_BLOCKED = "transport_blocked"
        OPERATOR_ABANDONED = "operator_abandoned"
        SUPERSEDED = "superseded"

    send_ref = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="approved_messages",
    )
    recipient = models.CharField(
        max_length=320
    )  # the verified address, frozen at approval
    template_version = models.ForeignKey(
        MessageTemplateVersion,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_messages",
    )
    frozen_subject = models.CharField(max_length=200, blank=True, default="")
    frozen_body = models.TextField(blank=True, default="")
    content_sha256 = models.CharField(max_length=64, blank=True, default="")
    reproducible_inputs = models.JSONField(
        default=dict
    )  # secret-bearing kinds: identifiers only, never the secret
    inputs_sha256 = models.CharField(max_length=64, blank=True, default="")
    authorized_by = models.CharField(max_length=200)
    authority = models.CharField(max_length=16, choices=Authority.choices)
    authorized_at = models.DateTimeField(db_default=Now())
    supersedes = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="superseded_by",
    )
    disposition = models.CharField(
        max_length=24, choices=Disposition.choices, default=Disposition.ACTIVE
    )
    disposition_at = models.DateTimeField(null=True, blank=True)
    disposition_by = models.CharField(max_length=200, blank=True, default="")
    # 016 3.4: a staff message is created only by confirming one preview, at most once.
    staff_draft = models.OneToOneField(
        "StaffMessageDraft",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_message",
    )

    class Meta:
        permissions = [
            (
                "decide_uncertain_send",
                "Decide an unknown, exhausted, blocked or rejected send (decision-maker, D-30)",
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    kind__in=[
                        "question",
                        "reminder",
                        "staff_message",
                        "welcome",
                        "decline",
                        "lapse_note",
                        "hold_notice",
                        "agent_answer",
                    ]
                ),
                name="approved_message_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(authority__in=["system_policy", "staff", "agent"]),
                name="approved_message_authority_valid",
            ),
            models.CheckConstraint(
                condition=Q(disposition__in=DISPOSITIONS),
                name="approved_message_disposition_valid",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["staff_message", "agent_answer"])
                | Q(template_version__isnull=False),
                name="approved_message_template_required",
            ),
            models.CheckConstraint(
                condition=~Q(content_sha256="") | ~Q(inputs_sha256=""),
                name="approved_message_has_content",
            ),
            models.CheckConstraint(
                condition=~Q(authorized_by=""), name="approved_message_authorized"
            ),
            models.CheckConstraint(
                condition=~Q(supersedes=F("id")),
                name="approved_message_not_self_superseding",
            ),
            models.CheckConstraint(
                condition=(Q(kind="staff_message") & Q(staff_draft__isnull=False))
                | (~Q(kind="staff_message") & Q(staff_draft__isnull=True)),
                name="approved_message_staff_draft_iff_staff_message",
            ),
        ]


class StaffMessageDraft(models.Model):
    """016 3.4 (A-5): the exact preview of a staff message. INSERT-only: every preview is a new row and a draft
    is never edited, sent or counted as a message. Confirmation links it to one `ApprovedMessage`."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="staff_drafts",
    )
    author = models.CharField(max_length=200)
    subject = models.CharField(max_length=200)
    body = models.TextField()
    recipient = models.CharField(
        max_length=320
    )  # the verified address at preview, never typed
    content_sha256 = models.CharField(max_length=64)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        permissions = [
            (
                "send_staff_message",
                "Preview and confirm a staff message (operator, D-30, A-5)",
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(author="") & ~Q(content_sha256=""),
                name="staff_draft_complete",
            )
        ]


class ApprovedMessageQuestion(models.Model):
    class Purpose(models.TextChoices):
        INITIAL = "initial"
        REMINDER = "reminder"
        REVISION = "revision"  # a revised message superseding the initial one (016 3.2, A6 `revise`)

    approved_message = models.ForeignKey(
        ApprovedMessage, on_delete=models.PROTECT, related_name="question_links"
    )
    question = models.ForeignKey(
        Question, on_delete=models.PROTECT, related_name="message_links"
    )
    purpose = models.CharField(max_length=16, choices=Purpose.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["approved_message", "question"], name="message_question_unique"
            ),
            models.UniqueConstraint(
                fields=["question"],
                condition=Q(purpose="initial"),
                name="question_one_initial_message",
            ),
            models.CheckConstraint(
                condition=Q(purpose__in=["initial", "reminder", "revision"]),
                name="message_question_purpose_valid",
            ),
        ]


class StaffItem(models.Model):
    """016 3.8 (A-2). Carries identifiers and reason codes only: no address, subject or body."""

    class Status(models.TextChoices):
        OPEN = "open"
        RESOLVED = "resolved"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reason_code = models.CharField(max_length=64)
    dedupe_key = models.CharField(
        max_length=200
    )  # identifiers or digests only, never an address
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="staff_items",
    )
    approved_message = models.ForeignKey(
        ApprovedMessage,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="staff_items",
    )
    question_id = models.BigIntegerField(null=True, blank=True)
    pending_action_id = models.BigIntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.OPEN
    )
    opened_at = models.DateTimeField(db_default=Now())

    class Meta:
        permissions = [
            ("resolve_exception", "Resolve a non-identity staff item (operator, D-30)"),
            (
                "resolve_identity_exception",
                "Resolve an identity-affecting staff item (decision-maker, D-30, D-31)",
            ),
            (
                "pause_automation",
                "Pause automated correspondence for an application (operator, F)",
            ),
            (
                "resume_automation",
                "Resume automated correspondence for an application (operator, F, E4)",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["reason_code", "dedupe_key"],
                condition=Q(status="open"),
                name="staff_item_one_open_per_key",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["open", "resolved"]),
                name="staff_item_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["dedupe_key"],
                condition=Q(status="open"),
                name="staff_item_open_key",
            ),
            models.Index(
                fields=["application"],
                condition=Q(status="open"),
                name="staff_item_open_application",
            ),
        ]


class StaffItemResolution(models.Model):
    """Immutable: INSERT-only for the application role, one per item, with or without an application."""

    item = models.OneToOneField(
        StaffItem, on_delete=models.PROTECT, related_name="resolution"
    )
    resolution_code = models.CharField(max_length=64)
    resolved_by = models.CharField(max_length=200)
    resolved_at = models.DateTimeField(db_default=Now())
    note = models.CharField(max_length=500, blank=True, default="")
    effects = models.JSONField(default=dict)  # the identifiers changed

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(resolved_by=""), name="staff_item_resolution_has_actor"
            )
        ]


# --- P2 inbound (016 sections 3.3, 3.5, 3.6; task 2B.2) ---------------------------------------------------

# `InboundMessage.classification` values for mail a person did not write (the header rule, inbound.py): an automatic
# reply or notice, a delivery report, our own filed copy. Everything else, including a blank, is treated as a person's.
AUTOMATED_CLASSIFICATIONS = ("automatic", "bounce", "own_copy")

INBOUND_STATUSES = [
    "received",
    "awaiting_processing",
    "processed",
    "automated_reply",
    "exception",
]
CURSOR_STATES = ["ok", "resync", "recovery", "blocked"]
LINK_STATES = ["pending", "applied", "ignored_automated", "stale", "void_withdrawn"]


class MailboxCursor(models.Model):
    """016 3.6: one collected mailbox folder, its position and the completed-collection watermark."""

    class State(models.TextChoices):
        OK = "ok"
        RESYNC = "resync"
        RECOVERY = "recovery"
        BLOCKED = "blocked"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    mailbox_ref = models.CharField(max_length=64)
    folder = models.CharField(max_length=200)
    uidvalidity = models.BigIntegerField(null=True, blank=True)
    last_uid = models.BigIntegerField(default=0)
    complete_through_uid = models.BigIntegerField(null=True, blank=True)
    complete_through_at = models.DateTimeField(null=True, blank=True)
    state = models.CharField(max_length=16, choices=State.choices, default=State.OK)
    blocked_reason = models.CharField(max_length=64, blank=True, default="")
    epoch = models.PositiveIntegerField(default=0)
    pass_number = models.PositiveIntegerField(default=0)
    start_mode = models.CharField(
        max_length=16, blank=True, default=""
    )  # from_now | from_uid | recovery
    last_batch_at = models.DateTimeField(null=True, blank=True)
    last_error_code = models.CharField(max_length=64, blank=True, default="")
    consecutive_failures = models.PositiveIntegerField(default=0)
    duplicates_seen = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        permissions = [
            (
                "restart_collector",
                "Restart a blocked mailbox collector (decision-maker, D-30)",
            )
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["mailbox_ref", "folder"], name="cursor_one_per_folder"
            ),
            models.CheckConstraint(
                condition=Q(state__in=CURSOR_STATES), name="cursor_state_valid"
            ),
            models.CheckConstraint(
                condition=Q(last_uid__gte=0), name="cursor_last_uid_nonnegative"
            ),
        ]


class InboundMessage(models.Model):
    """016 3.5 (A-9): metadata, the digest of the original bytes, and a sanitized derivative of the content,
    labelled as a derivative. Original MIME bytes are never stored in synthetic P2."""

    class Status(models.TextChoices):
        RECEIVED = "received"
        AWAITING_PROCESSING = "awaiting_processing"
        PROCESSED = "processed"
        AUTOMATED_REPLY = "automated_reply"
        EXCEPTION = "exception"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    mailbox_ref = models.CharField(max_length=64)
    message_id_header = models.CharField(max_length=998, blank=True, default="")
    in_reply_to = models.TextField(blank=True, default="")
    references = models.TextField(blank=True, default="")
    from_address = models.CharField(max_length=320, blank=True, default="")
    from_normalized = models.CharField(max_length=320, blank=True, default="")
    auto_markers = models.JSONField(default=dict)
    date_header = models.CharField(
        max_length=200, blank=True, default=""
    )  # untrusted text, never used for ordering
    internal_date = models.CharField(max_length=64, blank=True, default="")
    received_at = models.DateTimeField(db_default=Now())
    size = models.BigIntegerField(default=0)
    original_sha256 = models.CharField(
        max_length=64, blank=True, default=""
    )  # empty when identity is unestablished
    derived_text = models.TextField(blank=True, default="")
    derived_text_sha256 = models.CharField(
        max_length=64, blank=True, db_default=""
    )  # pins spans (016 section 1)
    derivation_version = models.PositiveIntegerField(default=1)
    redaction_version = models.PositiveIntegerField(default=1)
    truncated = models.BooleanField(default=False)
    truncated_at_chars = models.PositiveIntegerField(null=True, blank=True)
    omitted_parts = models.JSONField(default=list)
    redactions = models.JSONField(default=dict)
    attachments = models.JSONField(
        default=list
    )  # metadata only: sanitized name, type, size, digest
    is_derivative = models.BooleanField(default=True)
    auth_evidence = models.CharField(max_length=24, blank=True, default="missing")
    trust_decision = models.CharField(max_length=24, blank=True, default="")
    from_matches_verified_address = models.BooleanField(default=False)
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="inbound_messages",
    )
    approved_message = models.ForeignKey(
        ApprovedMessage,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="replies",
    )
    classification = models.CharField(
        max_length=16, blank=True, default=""
    )  # human | automatic | bounce | own_copy
    status = models.CharField(
        max_length=24, choices=Status.choices, default=Status.RECEIVED
    )
    exception_reason = models.CharField(max_length=64, blank=True, default="")
    processed_at = models.DateTimeField(null=True, blank=True)
    identity_state = models.CharField(
        max_length=16, default="established"
    )  # established | unestablished

    class Meta:
        permissions = [
            (
                "confirm_question_outcome",
                "Confirm question outcomes or close a reply (operator, D-30)",
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=INBOUND_STATUSES), name="inbound_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(is_derivative=True), name="inbound_is_derivative"
            ),
            models.CheckConstraint(
                condition=Q(identity_state__in=["established", "unestablished"]),
                name="inbound_identity_state_valid",
            ),
            models.UniqueConstraint(
                fields=["mailbox_ref", "original_sha256"],
                condition=~Q(original_sha256=""),
                name="inbound_one_per_digest",
            ),
        ]
        indexes = [
            models.Index(
                fields=["mailbox_ref", "message_id_header"],
                condition=~Q(message_id_header=""),
                name="inbound_msgid_lookup",
            ),
            models.Index(
                fields=["received_at"],
                condition=Q(status="awaiting_processing"),
                name="inbound_awaiting",
            ),
        ]


class InboundMessageLocation(models.Model):
    """Every place a message was observed (016 3.5). INSERT-only."""

    message = models.ForeignKey(
        InboundMessage, on_delete=models.PROTECT, related_name="locations"
    )
    mailbox_ref = models.CharField(max_length=64)
    folder = models.CharField(max_length=200)
    uidvalidity = models.BigIntegerField()
    uid = models.BigIntegerField()
    observed_at = models.DateTimeField(db_default=Now())
    matched_by = models.CharField(max_length=16)  # new | digest | metadata

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["mailbox_ref", "folder", "uidvalidity", "uid"],
                name="inbound_location_unique",
            ),
            models.CheckConstraint(
                condition=Q(matched_by__in=["new", "digest", "metadata"]),
                name="inbound_location_matched_by_valid",
            ),
        ]


class QuestionReplyLink(models.Model):
    """016 3.3: a reply's relation to one question. `pending` makes the question `reply_pending`."""

    question = models.ForeignKey(
        Question, on_delete=models.PROTECT, related_name="reply_links"
    )
    inbound_message = models.ForeignKey(
        InboundMessage, on_delete=models.PROTECT, related_name="question_links"
    )
    state = models.CharField(max_length=24, default="pending")
    outcome = models.CharField(max_length=24, blank=True, default="")
    actor_ref = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(db_default=Now())
    updated_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["question", "inbound_message"], name="reply_link_unique"
            ),
            models.CheckConstraint(
                condition=Q(state__in=LINK_STATES), name="reply_link_state_valid"
            ),
            models.CheckConstraint(
                condition=Q(outcome__in=["", "satisfied", "partial", "not_addressed"]),
                name="reply_link_outcome_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["inbound_message"],
                condition=Q(state="pending"),
                name="reply_link_pending",
            )
        ]


class ReplyInterpretation(models.Model):
    """One message-level interpretation attempt (018 section 5.4; P3 3B.3). Recorded **before** the model call
    (it counts against the daily budget even if the worker dies). Its proposals are advisory: they are never
    written to `QuestionReplyLink`, and only staff confirm outcomes (`confirm_question_outcome`)."""

    class Status(models.TextChoices):
        STARTED = "started"
        COMPLETED = "completed"  # proposals passed `validate_proposals`; shown to staff as advice
        INVALID = "invalid"  # proposals failed the deterministic checks; nothing shown
        UNAVAILABLE = "unavailable"  # no model, budget, or a refusal: the reply goes to staff without a proposal
        SUPERSEDED = "superseded"  # staff decided the reply first
        TEXT_CHANGED = "text_changed"  # the reply was re-derived meanwhile
        ABANDONED = "abandoned"  # the attempt never finished, or (9kg.109) it failed and is being asked for again

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    message = models.ForeignKey(
        InboundMessage, on_delete=models.PROTECT, related_name="interpretations"
    )
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="reply_interpretations",
    )
    attempt = models.PositiveIntegerField()
    text_sha256 = models.CharField(max_length=64)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.STARTED
    )
    code = models.CharField(max_length=64, blank=True, default="")
    reserved_requests = models.PositiveIntegerField(default=0)
    proposals = models.JSONField(
        default=list
    )  # [{question, outcome, spans: [[start, end]], note}]
    problems = models.JSONField(default=list)  # reason codes only
    flags = models.JSONField(
        default=list
    )  # e.g. evidence_required_but_absent:<question>
    provenance = models.JSONField(default=dict)
    started_at = models.DateTimeField(db_default=Now())
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["message", "attempt"],
                name="reply_interpretation_one_per_attempt",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "started",
                        "completed",
                        "invalid",
                        "unavailable",
                        "superseded",
                        "text_changed",
                        "abandoned",
                    ]
                ),
                name="reply_interpretation_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(status="started") | Q(finished_at__isnull=False),
                name="reply_interpretation_finished_has_time",
            ),
        ]


class AddressChange(models.Model):
    """039 slice G (t1x.8): a reply from an address other than the verified one starts a two-sided confirmation.
    Both destinations receive separate action-bound confirmations. The associated applicant events bind the proof
    to the request and side. `new_address` is the conservative ASCII form of the held sender, checked before the change
    starts; it is personal data (mail derivatives) and is tombstoned on erasure."""

    class State(models.TextChoices):
        PENDING = "pending"
        CONFIRMED = "confirmed"
        CONFLICT = "conflict"  # denied, expired or contradictory: a Tier 3 `identity_conflict` item is open
        # bbl.24.2: replaced by an `AddressRetention` (the applicant keeps the verified address). Its links are dead.
        SUPERSEDED = "superseded"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="address_changes",
    )
    held_message = models.OneToOneField(
        InboundMessage, on_delete=models.PROTECT, related_name="address_change"
    )
    verified_request = models.ForeignKey(
        ApprovedMessage, on_delete=models.PROTECT, related_name="+"
    )
    new_address_challenge = models.ForeignKey(
        ApprovedMessage, on_delete=models.PROTECT, related_name="+"
    )
    new_address = models.CharField(max_length=254)
    state = models.CharField(
        max_length=16, choices=State.choices, default=State.PENDING
    )
    conflict_reason = models.CharField(max_length=32, blank=True, default="")
    created_at = models.DateTimeField(db_default=Now())
    expires_at = models.DateTimeField()
    verified_confirmed_at = models.DateTimeField(null=True, blank=True)
    new_confirmed_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def unsettled(cls):
        """Every change that still says something about its case: all of them, except a superseded one whose case then
        completed a two-mailbox retention for that same proposed address (bbl.24.2). A superseded change whose
        retention is pending, refused or expired still counts, as before."""
        return cls.objects.exclude(
            Q(state=cls.State.SUPERSEDED)
            & Q(
                Exists(
                    AddressRetention.objects.filter(
                        state="confirmed",
                        application_id=OuterRef("application_id"),
                        other_address__iexact=OuterRef("new_address"),
                    )
                )
            )
        )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["application"],
                condition=Q(state="pending"),
                name="address_change_one_pending_per_application",
            ),
            models.CheckConstraint(
                condition=Q(
                    state__in=["pending", "confirmed", "conflict", "superseded"]
                ),
                name="address_change_state_valid",
            ),
            models.CheckConstraint(
                condition=~Q(state="confirmed")
                | Q(
                    verified_confirmed_at__isnull=False, new_confirmed_at__isnull=False
                ),
                name="address_change_confirmed_needs_both_sides",
            ),
        ]


class AddressRetention(models.Model):
    """bbl.24.2: the applicant answered from a second address and keeps the verified one. Both mailboxes are proved,
    then the held reply or replies count as the applicant's (`correspondence.address_retention`). This is never an
    address change: no recipient, email key or contact record moves. `other_address` is personal data."""

    class State(models.TextChoices):
        PENDING = "pending"
        CONFIRMED = "confirmed"
        CONFLICT = "conflict"
        EXPIRED = "expired"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="address_retentions",
    )
    approval_ref = models.CharField(
        max_length=64
    )  # the owner's go; a restart needs a new one
    held_message = models.ForeignKey(
        InboundMessage, on_delete=models.PROTECT, related_name="address_retentions"
    )
    held_messages = models.JSONField()  # public ids, `held_message` included
    held_sha256 = models.CharField(max_length=64)  # over those ids and their text
    evidence = models.JSONField()  # the submission version and recipient generation
    verified_request = models.ForeignKey(
        ApprovedMessage, on_delete=models.PROTECT, related_name="+"
    )
    other_challenge = models.ForeignKey(
        ApprovedMessage, on_delete=models.PROTECT, related_name="+"
    )
    other_address = models.CharField(max_length=254)
    state = models.CharField(
        max_length=16, choices=State.choices, default=State.PENDING
    )
    conflict_reason = models.CharField(max_length=32, blank=True, default="")
    created_at = models.DateTimeField(db_default=Now())
    expires_at = models.DateTimeField()
    verified_confirmed_at = models.DateTimeField(null=True, blank=True)
    other_confirmed_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["application"],
                condition=Q(state="pending"),
                name="address_retention_one_pending_per_application",
            ),
            models.UniqueConstraint(
                fields=["application", "approval_ref"],
                name="address_retention_one_per_approval",
            ),
            models.CheckConstraint(
                condition=Q(state__in=["pending", "confirmed", "conflict", "expired"]),
                name="address_retention_state_valid",
            ),
            models.CheckConstraint(
                condition=~Q(state="confirmed")
                | Q(
                    verified_confirmed_at__isnull=False,
                    other_confirmed_at__isnull=False,
                ),
                name="address_retention_confirmed_needs_both_sides",
            ),
        ]


class AgentReply(models.Model):
    """One reading of an applicant's email by the onboarding agent (039 slice F; assessments.agent_reply). Recorded
    **before** the first model call, so its requests count against the shared daily budget even if the worker dies.
    It holds codes, entry references and identifiers only: the answer text is the `ApprovedMessage` it sent, and the
    applicant's text stays on the `InboundMessage`."""

    class Status(models.TextChoices):
        STARTED = "started"
        ANSWERED = (
            "answered"  # a checked answer was frozen and queued (approved_message)
        )
        ESCALATED = (
            "escalated"  # Tier 3 or uncovered: a staff item says why (staff_item_id)
        )
        RECORDED = "recorded"  # read and recorded; nothing for the agent to send (an answer, a correction, other)
        UNAVAILABLE = "unavailable"  # no model, budget, a refused output or a provider failure: left for staff
        SHADOW = (
            "shadow"  # activation level 1: read and recorded, nothing sent or opened
        )

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    message = models.ForeignKey(
        InboundMessage, on_delete=models.PROTECT, related_name="agent_replies"
    )
    application = models.ForeignKey(
        "applications.Application",
        on_delete=models.PROTECT,
        related_name="agent_replies",
    )
    attempt = models.PositiveIntegerField()
    text_sha256 = models.CharField(max_length=64)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.STARTED
    )
    intent = models.CharField(max_length=16, blank=True, default="")
    code = models.CharField(max_length=64, blank=True, default="")
    reserved_requests = models.PositiveIntegerField(default=0)
    entries = models.JSONField(
        default=list
    )  # [{id, version}] of the knowledge entries the answer cited
    approved_message = models.ForeignKey(
        ApprovedMessage, null=True, blank=True, on_delete=models.PROTECT
    )
    staff_item_id = models.BigIntegerField(null=True, blank=True)
    provenance = models.JSONField(
        default=dict
    )  # model, packs, usage, authority version; never text
    started_at = models.DateTimeField(db_default=Now())
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["message", "attempt"], name="agent_reply_one_per_attempt"
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "started",
                        "answered",
                        "escalated",
                        "recorded",
                        "unavailable",
                        "shadow",
                    ]
                ),
                name="agent_reply_status_valid",
            ),
        ]


class MailErasureScope(models.Model):
    """Retention-login capture linked to one signed erasure request, before identity scrubbing."""

    subject_ref = models.UUIDField()
    request_ref = models.CharField(max_length=64)
    address_tag = models.CharField(max_length=64, null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("subject_ref", "request_ref", "address_tag"),
                name="mail_erasure_request_scope",
            ),
        ]


class MailErasureDecision(models.Model):
    """Owner-only append. A review binds one inventory item; a hold covers the subject."""

    scope = models.ForeignKey(MailErasureScope, on_delete=models.PROTECT)
    inventory = models.ForeignKey(
        "applications.ApplicationEvent", null=True, on_delete=models.PROTECT
    )
    uid = models.PositiveBigIntegerField()
    decision = models.CharField(
        max_length=8,
        choices=(("approve", "Approve"), ("hold", "Hold"), ("retire", "Retire")),
    )
    binding = models.CharField(max_length=64)
    evidence_sha256 = models.CharField(max_length=64)
    approval_ref = models.CharField(max_length=64)
    actor = models.CharField(max_length=128)
    created_at = models.DateTimeField(db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("scope", "binding", "decision"),
                name="mail_erasure_one_decision",
            ),
        ]
