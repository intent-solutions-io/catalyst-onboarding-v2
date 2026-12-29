"""Cross-generation onboarding preflight. Code-only refusals; no applicant data in the ledger.

The deployment's independently maintained, read-only reconciliation receipts are outside
the database and its backups. A missing source or receipt never establishes absence.
"""

import errno
import json
import logging
import os
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.utils import timezone
from django.db import connection
from django.db.models import Q
from django.db.models.functions import Lower

from applications.identity import email_key, lock_recipient
from applications.models import Application, Invitation, MemberAgreementOnFile, Stage
from correspondence.models import AddressChange, AddressRetention, ApprovedMessage
from config import guards
from firstgen.models import ImportedCase, ImportedRecord
from provisioning.models import CredentialSetup, ProvisioningRequest

from . import ledger
from . import onboarding_receipts as receipts
from .models import AutomationPause
from .onboarding_sources import (
    CHECKLIST_CREATE,
    CONTINUATION,
    MEMBER_SERVICE_REPLY,
    NDA_STEPS,
    PROVIDER_STEPS,
    REMIND_SIGNING,
    REMINDER,
    QUESTION,
    MEMBER_RESET,
    REVEAL,
    SERVICE_REPLY,
    SIGNED_COPY,
    V2_RECORDS_ELIGIBLE,
    VERIFY,
    category,
)

logger = logging.getLogger(__name__)

DIRECTORY = Path("/run/catalyst/onboarding-reconciliation")
HISTORY = "onboarding_history_unverified"
INVALID = "onboarding_source_evidence_invalid"
# The receipt mount could not be read (an I/O, permission or similar fault, not a missing or forged receipt). It is a
# wait, never a clearance and never a permanent hold: the lookup answers HISTORY, which backs off to the limit and then
# has Bob's and the owner's item (owner decision 2026-12-18).
UNREADABLE = "onboarding_source_unreadable"
# dy7.11.2: an effect in no registry category (onboarding_sources) is refused outright.
UNCLASSIFIED = "onboarding_effect_unclassified"
AMBIGUOUS = "onboarding_identity_ambiguous"
# dy7.11.8 slice 2: the checklist record is exempt only for an approved request with its approval event.
CHECKLIST_UNAPPROVED = "onboarding_checklist_approval_missing"
# bbl.14.4: the reveal is exempt only for a link series whose own welcome round was sent and armed.
REVEAL_UNSENT = "onboarding_reveal_welcome_missing"
RESET_NOT_MEMBER = "onboarding_reset_not_active_member"
# bbl.26: the signed copy is exempt only for an agreement of this case that is complete and in force.
COPY_NOT_COMPLETE = "onboarding_copy_agreement_not_complete"
# dy7.11.2: a staff message to an existing member or a prior mailbox owner is the registry's
# held effect. The refusal names it, so it reads as a suppression, not a wait for evidence.
MEMBER_SERVICE_HELD = f"onboarding_held_{MEMBER_SERVICE_REPLY}"
# 9kg.111.1: a case the applicant withdrew or the owner closed takes no onboarding effect on V2's own records. (A receipt
# binds the case's stage, so a stage change after discovery already voided it; the V2-records mode has no receipt.)
CASE_ENDED = "onboarding_case_ended"
# 9kg.111.1: V2's own records show the person took part before (a repeat submission after verification).
PRIOR_PARTICIPATION = "onboarding_prior_participation"
# The one effect each stage's closing notice is dispatched in: a declined case still gets its decline notice, a lapsed
# one its lapse note, a held one its hold notice. Every other effect stops there.
CLOSING_NOTICE = {
    Stage.DECLINED: "decline",
    Stage.LAPSED: "lapse_note",
    Stage.ON_HOLD: "hold_notice",
}
CREDENTIAL_EFFECTS = {
    "provision_invite",
    "provision_welcome_password",
    "provision_set_password",
}
AFTER_CREATE = CREDENTIAL_EFFECTS | {"provision_activate", "initial_welcome"}
# A staff message is routed to one of two registered effects: a service reply to a pre-NDA
# applicant (discovered) or to a member or later case (held). Both keep the same checks.
ROUTED = {ApprovedMessage.Kind.STAFF_MESSAGE: (SERVICE_REPLY, MEMBER_SERVICE_REPLY)}

NOTICE_STAGE = {notice: stage for stage, notice in CLOSING_NOTICE.items()}
NOTICE_STAGE_MOVED = "onboarding_notice_stage_moved"


def registered(effect):
    return effect in ROUTED or category(effect) is not None


TRUSTED_UID = 0


def has_post_admission_history(application):
    """The workflow owns cross-domain checks for work already started after admission."""
    return application.agreements.exists() or application.provisioning_requests.exists()


def read_receipt(key):
    """Read one exact decision from the deployment custodian's immutable-to-runtime mount.

    No API for the web process, worker, operator screen or model to write a clearance.
    The commissioning operator must verify the mount's provenance before enabling it.
    """
    try:
        with receipts.open_directory(DIRECTORY, uid=TRUSTED_UID) as directory:
            # A hold also fences an already assembled and still current publication.
            try:
                os.stat("IMMEDIATE_HOLD", dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                return INVALID
            raw = receipts._read_file(directory, key + ".json", 8192, TRUSTED_UID)
            data = json.loads(raw, object_pairs_hook=receipts._unique_fields)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            return INVALID  # a link or a non-directory where the custodian's file belongs: forged, not a fault
        logger.warning(
            "receipt source unreadable: %s", errno.errorcode.get(exc.errno, "unknown")
        )
        return UNREADABLE
    except ValueError, RecursionError:
        return INVALID
    return data if isinstance(data, dict) else INVALID


def hold_active():
    """Whether the custodian's protected IMMEDIATE_HOLD fences every future lookup.

    A directory that does not exist holds nothing; one that cannot be read or trusted cannot
    say it does not, so it fences too.
    """
    try:
        directory = os.open(DIRECTORY, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    try:
        meta = os.fstat(directory)
        if meta.st_uid != TRUSTED_UID or meta.st_mode & 0o027:
            return True
        try:
            os.stat("IMMEDIATE_HOLD", dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return True
    finally:
        os.close(directory)


def independent_disposition(scope, *, service_reply=False):
    effect = SERVICE_REPLY if service_reply else scope["effect"]
    if not registered(effect):
        return UNCLASSIFIED
    return receipt_disposition(receipts.digest(scope), effect)


def receipt_disposition(key, effect):
    """The read-only receipt lookup for one scope digest: "" when a current receipt clears it, `HISTORY` when none
    does (missing or aged out) and `INVALID` otherwise. Nothing is written. bbl.12 asks it of a held row's own scope."""
    data = read_receipt(key)
    if data is None or data == UNREADABLE:
        return HISTORY
    state = receipts.assess(data, key, effect, timezone.now().timestamp())
    if state == receipts.EXPIRED:
        # dy7.10.2: a well-formed positive that only aged out is an absence of current evidence, exactly as a
        # missing receipt is. The row waits through the ledger's bounded source wait and resumes under the next
        # scheduled publication. It never dispatches on the expired positive. A malformed, forged or contradicting
        # receipt, or an operator hold, stays INVALID and is held.
        return HISTORY
    if state != receipts.OK:
        return INVALID
    return ""


def _approved_checklist_request(application, input_ref):
    """The approved checklist request a checklist record rests on, or None (dy7.11.8).

    That approval passed the strict guard, so the record needs no receipt of its own; it never stands for a
    request that was not approved. The request must be this case's own approved checklist request, its approver
    set, with the approval event this case's approval service wrote for exactly that approver and request, at
    or after the request's creation. Another case's event never counts: the lookup is through this case.
    """
    try:
        ref = UUID(str(input_ref))
    except ValueError:
        return None
    request = (
        application.provisioning_requests.filter(
            public_id=ref,
            method=ProvisioningRequest.Method.CHECKLIST,
            status="approved",
        )
        .exclude(approved_by="")
        .first()
    )
    if (
        request is None
        or not application.events.filter(
            kind="provisioning_approved",
            actor_ref=request.approved_by,
            data__request=str(ref),
            occurred_at__gte=request.created_at,
        ).exists()
    ):
        return None
    return request


def _completed_agreement(application, input_ref):
    """The agreement `input_ref` names is this case's own, a provider read verified it as complete, it is still the one
    in force, and no integrity hold on it is open."""
    from agreements import completion, signed_copy

    try:
        ref = UUID(str(input_ref))
    except ValueError:
        return False
    instance = application.agreements.filter(public_id=ref).first()
    return (
        instance is not None
        and signed_copy.verified(instance)
        and not completion.integrity_hold_open(instance)
    )


def _welcome_sent(application, input_ref):
    """The link series `input_ref` names is this case's own, and its welcome round was sent and armed: the series'
    `provisioning_welcome_password_sent` event says `delivery: link, armed: true` for its request and series."""
    try:
        ref = UUID(str(input_ref))
    except ValueError:
        return False
    setup = (
        CredentialSetup.objects.filter(
            public_id=ref,
            mode=CredentialSetup.Mode.ONE_TIME_LINK,
            request__application=application,
            request__reservation__application=application,
            request__reservation__released_at__isnull=True,
        )
        .select_related("request")
        .first()
    )
    return (
        setup is not None
        and application.events.filter(
            kind="provisioning_welcome_password_sent",
            data__request=str(setup.request.public_id),
            data__series=setup.series,
            data__delivery="link",
            data__armed=True,
        ).exists()
    )


def _new_mailbox(application, effect, input_ref):
    """The first credential is tied to this case's specific newly created and verified mailbox."""
    try:
        ref = UUID(str(input_ref))
    except ValueError:
        return False
    requests = ProvisioningRequest.objects.filter(
        application=application,
        reservation__application=application,
        reservation__released_at__isnull=True,
    )
    if effect in CREDENTIAL_EFFECTS:
        setup = CredentialSetup.objects.filter(
            request__in=requests, public_id=ref
        ).first()
        if setup is None:
            return False
        request = requests.get(pk=setup.request_id)
        from provisioning.credentials import delivery_history_problem

        if delivery_history_problem(
            application, setup, for_redemption=effect == "provision_set_password"
        ):
            return False
    elif effect == "initial_welcome":
        msg = ApprovedMessage.objects.filter(
            application=application,
            send_ref=ref,
            kind="welcome",
            authority="system_policy",
        ).first()
        if msg is None or not msg.authorized_by.startswith("pending_action:"):
            return False
        activation = (
            application.events.filter(
                kind="provisioning_activated",
                actor_ref=msg.authorized_by,
                data__welcome="queued",
            )
            .values_list("data__request", flat=True)
            .first()
        )
        try:
            req_ref = UUID(str(activation))
        except ValueError:
            return False
        request = requests.filter(public_id=req_ref).first()
        previous = application.approved_messages.filter(kind="welcome").exclude(
            pk=msg.pk
        )
        if previous.filter(
            Q(disposition__in=("accepted_by_server", "accepted_by_evidence"))
            | Q(
                attempts__status__in=(
                    "sending",
                    "unknown",
                    "accepted",
                    "accepted_by_server",
                )
            )
        ).exists():
            return False
    else:
        request = requests.filter(public_id=ref).first()
    if not request:
        return False
    if _mailbox_evidence(
        application.provisioning_requests.exclude(pk=request.pk)
    ).exists():
        return False
    if request.attempts.filter(
        step="create", outcome="found_by_evidence", absent_before=True
    ).exists():
        # The adapter timed out on this request's create. Only the affirmative staff
        # ownership decision followed by the worker's own verification settles it.
        decision = (
            request.evidence.filter(kind="staff_confirmed").order_by("-pk").first()
        )
        if not decision or decision.facts.get("decision") != "ours":
            return False
        verification = application.events.filter(
            kind="provisioning_verified",
            data__request=str(request.public_id),
            data__by="api",
            occurred_at__gte=decision.created_at,
        )
        return (
            application.events.filter(
                kind="provisioning_found_decided",
                actor_type="staff",
                actor_ref=decision.actor_ref,
                data__request=str(request.public_id),
                data__decision="ours",
            ).exists()
            and request.evidence.filter(
                kind="adapter_read",
                pk__gt=decision.pk,
                actor_ref__in=verification.values("actor_ref"),
                facts__local_part=request.reservation.local_part,
                facts__domain=request.reservation.domain,
                facts__quota_mb=request.quota_mb,
                facts__send_limit=request.send_limit,
                facts__suspended=False,
            ).exists()
        )
    return (
        request.attempts.filter(
            step="create", outcome="succeeded", absent_before=True
        ).exists()
        and request.evidence.filter(kind="adapter_read").exists()
    ) or (
        request.method == "checklist"
        and request.evidence.filter(kind="checklist_created").exists()
        and request.evidence.filter(kind="checklist_attested")
        .exclude(
            actor_ref__in=request.evidence.filter(kind="checklist_created").values(
                "actor_ref"
            )
        )
        .exists()
    )


# bbl.25.30: the effects for which an earlier agreement on file does not stop a verified existing mailbox holder, so
# the missing agreement is issued and the release attaches their mailbox. Every other check stays.
HOLDER_CREDIT = frozenset(
    {
        "issue_nda",
        "create_agreement",
        "distribute_agreement",
        "send_signing_link",
        "remind_signing",
        "advance_agreements",
        "countersign_agreement",
        "provision",
    }
)


def _credited_holder(application, effect):
    if effect not in HOLDER_CREDIT:
        return False
    from provisioning import holders

    current = holders.state(application)
    # The record counts only for the identity it was made against: a later confirmed address change or retention
    # brings addresses, and agreements on file under them, that nobody compared with this mailbox.
    return current.name == "verified" and current.event.data.get(
        "identity"
    ) == holders._binding(application)


def _member_problem(application, aliases, effect):
    """An existing member or a first-generation mailbox: a case with history this journey cannot cover."""
    if (
        MemberAgreementOnFile.objects.filter(
            email_key__in=aliases,
            superseded_at__isnull=True,
            covers__has_key="user_agreement",
        ).exists()
        and not _credited_holder(application, effect)
        or application.events.filter(kind="adopted_existing_member").exists()
        or application.stage == Stage.ACTIVE
        and effect != "initial_welcome"
    ):
        return "onboarding_existing_member"
    if ImportedRecord.objects.filter(
        application=application, v1_table="mailbox_account"
    ).exists():
        return "onboarding_prior_mailbox"
    return ""


def _mailbox_evidence(requests):
    # A holder's request is superseded only by `holders.detach_wrong_holder`: that mailbox was never this person's.
    return requests.exclude(
        status="superseded", reservation__basis="existing_holder"
    ).filter(
        Q(
            evidence__kind__in=(
                "adapter_read",
                "staff_confirmed",
                "checklist_created",
                "checklist_attested",
            )
        )
        | Q(
            attempts__step="create",
            attempts__outcome__in=("succeeded", "found_by_evidence", "unknown"),
        )
        | Q(
            status__in=(
                "active",
                "conflict",
                "create_uncertain",
                "recovered_after_stop",
            )
        )
    )


def _isolated_recipient(aliases):
    return settings.CATALYST_ENV == "test" and all(
        address.endswith(
            (".test", ".invalid", "@example.com", "@example.org", "@example.net")
        )
        for address in aliases
    )


def v2_native(application):
    """A case with no first-generation record and no adoption of an existing member. This says only that V2 itself
    holds nothing from the first generation for the case; it never says the person never took part before."""
    return not (
        ImportedRecord.objects.filter(application=application).exists()
        or ImportedCase.objects.filter(application=application).exists()
        or application.events.filter(kind="adopted_existing_member").exists()
    )


def records_answer(application):
    """Whether V2's own records may answer the history check for this case, while the mode is in force: a V2-native
    case, or (bbl.25.31) an imported case the owner named, unless it was adopted as an existing member or the import
    carries a mailbox or release record for it. Every case-level refusal of the mode still applies to both."""
    if v2_native(application):
        return True
    return (
        str(application.public_ref)
        in settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_CASES
        and not application.events.filter(kind="adopted_existing_member").exists()
        and not ImportedRecord.objects.filter(
            application=application, v1_table__in=("mailbox_account", "case_release")
        ).exists()
    )


def v2_records_in_force():
    """9kg.111.1: the owner's temporary V2-records mode is configured completely and its last day has not passed."""
    return guards.v2_records_in_force(settings, timezone.now())


# The application event a person's "both submissions are this same case" writes (correspondence.processing). It is an
# event, not the item resolution, because the read-only source role reads events and not resolutions.
REPEAT_CONFIRMED = "repeat_submissions_confirmed_same_case"


def unreconciled_repeat(application):
    """Whether any repeat submission is not named by a person's recorded same-case confirmation."""
    repeats = set(
        application.events.filter(kind="repeat_submission").values_list("pk", flat=True)
    )
    if not repeats:
        return False
    for data in application.events.filter(
        kind=REPEAT_CONFIRMED, actor_type="staff", actor_ref__startswith="user:"
    ).values_list("data", flat=True):
        repeats.difference_update(data["events"])
    return bool(repeats)


def earlier_journey(application):
    """Whether the case was adopted as an existing member, or an agreement issue was refused for any reason but an
    unconfirmed repeat: `unreconciled_repeat` answers for that one, and it ends with a person's confirmation."""
    return any(
        data.get("reason") != PRIOR_PARTICIPATION
        for data in application.events.filter(
            kind__in=("adopted_existing_member", "agreement_issue_refused")
        ).values_list("data", flat=True)
    )


def _restore_hold():
    from config.backup import RESTORE_HOLD

    return AutomationPause.objects.filter(
        subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
    ).exists()


def _v2_records_disposition(application, effect, scope, aliases, *, service_reply):
    """The V2-records mode's answer for one obligation, or None when the seven-source receipt must decide.

    It runs after every local check of `problem` and its provider writer check, so it only ever replaces the receipt
    lookup, and it re-asks for the case-level facts the seven-source observer attests (onboarding_journey.native_journey,
    onboarding_continuation): a V2-native case still waits or is refused for them.

    A staff-approved, content-bound service reply is a human-approved message, not an onboarding action: in the mode it
    passes for any case, imported or native, member or not. It does not pass a withdrawn case or the restore hold; an
    application pause does not hold it (correspondence.outbound, as the observer's `staff` rule).

    Every other effect passes only for an eligible effect of a V2-native case, and not while: its scope is held, blocked
    or unresolved, or the case is at a stage the effect does not belong to, or has repeated its submission, has an
    agreement on file for any of its addresses (superseded included), has another case's address change on its
    address or one of its own still pending, is paused (or the restore hold is on), has a hard bounce open (or, for the
    first question, any open staff item), or the operator's hold is present.
    """
    if not v2_records_in_force():
        return None
    if service_reply:
        if application.stage == Stage.WITHDRAWN:
            return CASE_ENDED
        if _restore_hold():
            return HISTORY
        return INVALID if hold_active() else ""
    if effect not in V2_RECORDS_ELIGIBLE or not records_answer(application):
        return None
    # The case's end and the operator's hold decide before anything may wait: a caller that tolerates a wait
    # (`staff_intent`) must not turn either into success.
    stage = application.stage
    if stage in (Stage.WITHDRAWN, Stage.CLOSED) or (
        stage in (Stage.DECLINED, Stage.LAPSED) and effect != CLOSING_NOTICE[stage]
    ):
        return CASE_ENDED
    if hold_active():
        return INVALID
    if effect in NOTICE_STAGE and stage != NOTICE_STAGE[effect]:
        # A closing notice belongs to its own stage: one queued before the case was reopened or moved is moot.
        return NOTICE_STAGE_MOVED
    if (
        scope.get("blocked")
        or (
            effect in CONTINUATION
            and (scope.get("held") is not False or scope.get("history") is None)
        )
        or (effect in PROVIDER_STEPS and "provider" not in scope)
    ):
        return HISTORY
    if stage == Stage.ON_HOLD and effect != CLOSING_NOTICE[stage]:
        return HISTORY
    if unreconciled_repeat(application):
        return PRIOR_PARTICIPATION
    if MemberAgreementOnFile.objects.filter(
        email_key__in=aliases
    ).exists() and not _credited_holder(application, effect):
        # A native application does not show the person never took part: an agreement on file for any address holds
        # it, a corrected (superseded) record as well.
        return "onboarding_existing_member"
    if (
        AddressChange.objects.exclude(application=application)
        .annotate(normalized=Lower("new_address"))
        .filter(normalized__in=aliases)
        .exists()
        or AddressRetention.objects.exclude(application=application)
        .annotate(normalized=Lower("other_address"))
        .filter(normalized__in=aliases)
        .exists()
    ):
        return AMBIGUOUS
    if (
        AddressChange.objects.filter(
            application=application, state=AddressChange.State.PENDING
        ).exists()
        or AddressRetention.objects.filter(
            application=application, state="pending"
        ).exists()
    ):
        return HISTORY  # the case's own identity is still changing
    from correspondence.staff_items import hard_bounce_open, holding_items

    if (
        _restore_hold()
        or AutomationPause.objects.filter(
            subject_type="application", subject_id=application.public_ref
        ).exists()
        or hard_bounce_open(application)
        or (effect == QUESTION and holding_items(application).exists())
    ):
        return HISTORY
    listed = str(application.public_ref) in (
        settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_CASES
    ) and not v2_native(application)
    logger.info(
        "onboarding guard cleared on V2 records: effect=%s ref=%s",
        effect,
        settings.CATALYST_ONBOARDING_HISTORY_IMPORTED_REF
        if listed
        else settings.CATALYST_ONBOARDING_HISTORY_MODE_REF,
    )
    return ""


def invitation_problem(key, mail):
    """An invitation can precede an application. Check before superseding or preparing mail."""
    lock_recipient(key)
    if (
        Application.objects.filter(email_key=key).exists()
        or AddressChange.objects.filter(
            state="confirmed", new_address__iexact=key
        ).exists()
        or AddressRetention.objects.filter(
            state="confirmed", other_address__iexact=key
        ).exists()
        or MemberAgreementOnFile.objects.filter(
            email_key=key, superseded_at__isnull=True
        ).exists()
        or Invitation.objects.filter(email_key=key, used_at__isnull=False).exists()
    ):
        return "onboarding_prior_application"
    if _isolated_recipient([key]):
        return ""
    if v2_records_in_force():
        # An invitee has no first-generation case here: V2's own records are the check. As for a case, an agreement on
        # file (superseded included) or an address change of any state to this address is prior participation, and the
        # restore hold waits.
        if (
            MemberAgreementOnFile.objects.filter(email_key=key).exists()
            or AddressChange.objects.filter(new_address__iexact=key).exists()
            or AddressRetention.objects.filter(other_address__iexact=key).exists()
        ):
            return "onboarding_prior_application"
        if _restore_hold():
            return HISTORY
        return INVALID if hold_active() else ""
    return independent_disposition(
        {
            "version": 1,
            "effect": "issue_invitation",
            "identity": receipts.digest(key),
            "template": mail.template.sha256,
            "notice": mail.notice.sha256,
            "previous": Invitation.objects.filter(email_key=key)
            .order_by("-pk")
            .values_list("pk", flat=True)
            .first(),
        }
    )


def before_dispatch(application, effect, *, input_ref, claim, service_digest=""):
    """Only an undispatched worker attempt may wait automatically for absent source evidence."""
    reason = problem(
        application,
        effect,
        input_ref=input_ref,
        claim=claim,
        service_digest=service_digest,
    )
    return undispatched_disposition(
        reason,
        application,
        effect,
        input_ref=input_ref,
        action_id=claim.id if claim else None,
    )


def undispatched_disposition(
    reason, application=None, effect=None, *, input_ref="", action_id=None
):
    if reason == HISTORY:
        raise ledger.AwaitingSourceEvidence(
            reason,
            wait_cause(application, effect, input_ref=input_ref, action_id=action_id),
        )
    return reason


def claim_wait_cause(claim, effect) -> str:
    """`wait_cause` for a handler that holds only its claim (the sites that call `ledger.source_wait` themselves)."""
    application = Application.objects.filter(public_ref=claim.subject_id).first()
    return wait_cause(
        application, effect, input_ref=claim.input_ref, action_id=claim.id
    )


def mode_disposition(application, effect, *, input_ref, claim=None):
    """The guard's own answer for a V2-native case's eligible effect under the owner's V2-records mode, asked read-only by
    bbl.12's release (no dispatch follows from it: the released row is re-guarded by the worker under its own claim)."""
    return problem(application, effect, input_ref=input_ref, claim=claim)


def receipt_source_present() -> bool:
    """Whether the receipt directory exists at all. Absent (the first release mounts none) means no publisher can ever
    supply a receipt, so a wait for one is not a wait that time resolves. Anything that exists but cannot be read or
    trusted is not absent: the lookup itself refuses it (INVALID)."""
    try:
        os.close(os.open(DIRECTORY, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW))
    except FileNotFoundError, NotADirectoryError:
        return False
    except OSError:
        return True
    return True


def owned_conditions(application) -> list:
    """The case-level conditions that have their own record and clear by themselves, as codes: a held stage, the
    restore hold, an automation pause or a stop, an open staff item that is about the case (a hard bounce included;
    internal bookkeeping items never count, owner rule 2026-12-04) and the case's own pending address change. The
    automatic release's item about its own refusal never counts either: it records this very wait (9kg.78.9)."""
    from agreements.completion import stopped
    from correspondence.staff_items import (
        INTERNAL_ONLY,
        hard_bounce_open,
        holding_items,
    )

    from .onboarding_continuation import AUTO_RELEASE_REFUSED

    found = []
    if application.stage == Stage.ON_HOLD:
        found.append("stage_on_hold")
    if _restore_hold():
        found.append("restore_hold")
    if AutomationPause.objects.filter(
        subject_type="application", subject_id=application.public_ref
    ).exists():
        found.append("automation_pause")
    if stopped(application):
        found.append("case_stopped")
    if hard_bounce_open(application):
        found.append("hard_bounce")
    if (
        holding_items(application)
        .exclude(reason_code__in=INTERNAL_ONLY | {AUTO_RELEASE_REFUSED})
        .exists()
    ):
        found.append("open_staff_item")
    if (
        AddressChange.objects.filter(
            application=application, state=AddressChange.State.PENDING
        ).exists()
        or AddressRetention.objects.filter(
            application=application, state="pending"
        ).exists()
    ):
        found.append("pending_address_change")
    return found


def _owned_condition(application) -> bool:
    return bool(owned_conditions(application))


def _verification_response_pending(application):
    """Current local counterparts of the correspondence source's unanswered mail and withdrawal checks."""
    from correspondence.common import OPEN_WITHDRAWAL_STATES
    from correspondence.models import InboundMessage, Question

    return (
        application.withdrawals.filter(state__in=OPEN_WITHDRAWAL_STATES).exists()
        or InboundMessage.objects.filter(
            Q(application=application)
            | Q(approved_message__application=application)
            | Q(application__isnull=True, from_normalized=application.email_key),
            status__in=("received", "awaiting_processing", "exception"),
        )
        .exclude(classification__in=("own_copy", "automatic"))
        .exists()
        or Question.objects.filter(
            application=application, status__in=("reply_pending", "partially_answered")
        ).exists()
    )


def verification_held(application):
    """Recheck at observation, release and dispatch. The wait and its escalation cannot block their own cure."""
    from correspondence.models import StaffItem
    from correspondence.staff_items import HELD_WAIT_REASON, reserved_items

    return StaffItem.objects.filter(
        application=application, status=StaffItem.Status.OPEN
    ).filter(reserved_items()).exclude(
        reason_code=HELD_WAIT_REASON
    ).exists() or _verification_response_pending(application)


def _unowned_cause(application, effect, scope) -> bool:
    """A cause of a wait that no record clears by itself: a blocked or unresolved scope, a provider binding that is not
    there, and, for a continuation, an unprocessed inbound message, a pending withdrawal link or a settled address
    change (the causes of its `held` flag that are not an owned condition)."""
    from correspondence.models import InboundMessage

    if scope.get("blocked") or (effect in PROVIDER_STEPS and "provider" not in scope):
        return True
    if effect == VERIFY:
        # Unassigned mail needs the bounded wait even beside a separate, owned staff condition.
        return _verification_response_pending(application)
    if effect not in CONTINUATION:
        return False
    if scope.get("history") is None:
        return True
    if scope.get("held") is False:
        return False
    return bool(
        InboundMessage.objects.filter(
            Q(application=application)
            | Q(approved_message__application=application)
            | Q(from_normalized=application.email_key),
            status__in=("received", "awaiting_processing", "exception"),
        )
        .exclude(classification__in=("own_copy", "automatic"))
        .exists()
        or application.withdrawals.filter(
            state__in=("pending", "sent", "used", "uncertain")
        ).exists()
        or AddressChange.unsettled()
        .filter(
            Q(application=application) | Q(new_address__iexact=application.email_key)
        )
        .exclude(
            state__in=(AddressChange.State.PENDING, AddressChange.State.SUPERSEDED)
        )
        .exists()
    )


def wait_cause(application, effect, *, input_ref="", action_id=None) -> str:
    """Why a wait for history evidence waits (owner decision 2026-12-18), asked after the guard answered HISTORY.

    A V2-native case under the owner's V2-records mode needs no receipt: it waits on a case-level condition. That is a
    CONDITION only when every cause present has its own record that clears it (an unowned cause anywhere makes it
    TRANSIENT even beside an owned one), and TRANSIENT otherwise: it then ends at the limit with an owned exception,
    never in an unowned wait. A staff reply held by the restore hold is a CONDITION too. A case that needs a receipt
    waits on one: UNAVAILABLE when there is no receipt directory for anything to publish into, TRANSIENT when there is
    one (or it cannot be read) and the receipt has not come yet."""
    if application is not None and v2_records_in_force():
        if effect in ROUTED and _restore_hold():
            return ledger.CONDITION
        if effect in V2_RECORDS_ELIGIBLE and records_answer(application):
            try:
                scope = obligation_scope(
                    application,
                    effect,
                    input_ref=input_ref,
                    aliases={application.email_key},
                    action_id=action_id,
                )
            except ObjectDoesNotExist, ValidationError, ValueError:
                return ledger.TRANSIENT
            if _unowned_cause(application, effect, scope):
                return ledger.TRANSIENT
            return (
                ledger.CONDITION if _owned_condition(application) else ledger.TRANSIENT
            )
    return ledger.TRANSIENT if receipt_source_present() else ledger.UNAVAILABLE


def problem(
    application,
    effect,
    *,
    input_ref="",
    claim=None,
    service_digest="",
    staff_intent=False,
):
    """Recheck local authoritative facts and the exact externally reconciled obligation before effect.

    `staff_intent` (dy7.11.8) is for a synchronous staff request that records an intent and queues the
    ledger action which performs the effect; it has no claim of its own. Every local refusal still
    refuses at once (identity, ambiguity, the operator's hold, membership, a prior mailbox, an invalid
    receipt). Only a missing receipt (HISTORY) is tolerated, because the queued action re-guards at
    dispatch under its own claim, and the cycle publishes a receipt for that exact scope. It never
    clears the effect: the worker still waits, and a wait never ends as done. Refused outright for
    a call that has a claim and for an effect that is not discovered (a held effect has no cycle
    request, so tolerating its missing receipt would let it through).
    """
    if staff_intent and (claim is not None or category(effect) != "discovered"):
        raise ValueError("staff_intent applies to a discovered effect with no claim")
    if not registered(effect):
        return UNCLASSIFIED
    if (
        not application
        or not application.email_key
        or application.email_key.startswith("erased:")
    ):
        return "onboarding_identity_unverified"
    aliases = {application.email_key}
    changes = AddressChange.objects.filter(application=application, state="confirmed")
    try:
        aliases.update(
            email_key(address)
            for address in changes.values_list("new_address", flat=True)
        )
        # bbl.24.2: a second mailbox the person proved is theirs, so duplicate prevention must see it.
        aliases.update(
            email_key(address)
            for address in AddressRetention.objects.filter(
                application=application, state="confirmed"
            ).values_list("other_address", flat=True)
        )
    except ValueError:
        return "onboarding_identity_unverified"
    if connection.in_atomic_block:
        for alias in sorted(aliases):
            lock_recipient(alias)
    competing_changes = (
        AddressChange.objects.exclude(application=application)
        .filter(state="confirmed")
        .annotate(normalized=Lower("new_address"))
        .filter(normalized__in=aliases)
    )
    if (
        Application.objects.exclude(pk=application.pk)
        .filter(email_key__in=aliases)
        .exists()
        or competing_changes.exists()
        or AddressRetention.objects.exclude(application=application)
        .filter(state="confirmed")
        .annotate(normalized=Lower("other_address"))
        .filter(normalized__in=aliases)
        .exists()
    ):
        return AMBIGUOUS
    if category(effect) == "exempt":
        # The seven-source receipt governs onboarding effects. An exempt effect keeps its
        # identity checks here, the operator's immediate hold, and its own local checks and
        # duplicate suppression.
        if effect == CHECKLIST_CREATE:
            request = _approved_checklist_request(application, input_ref)
            if request is None:
                return CHECKLIST_UNAPPROVED
            # Exempt from the receipt only. The duplicate-onboarding rule still requires a recheck of the
            # individual at provisioning (the checks the held effect ran): a member, or a mailbox this case
            # already had, refuses the record even after the approval.
            if reason := _member_problem(application, aliases, effect):
                return reason
            if _mailbox_evidence(
                application.provisioning_requests.exclude(pk=request.pk)
            ).exists():
                return "onboarding_prior_mailbox"
        if effect == MEMBER_RESET:
            # Exempt from the receipt only, and only for the one population it serves (dy7.11.3): an active member with
            # an active mailbox request. Anybody else, an applicant still in onboarding above all, is refused.
            if (
                application.stage != Stage.ACTIVE
                or not application.provisioning_requests.filter(
                    status="active"
                ).exists()
            ):
                return RESET_NOT_MEMBER
        if effect == SIGNED_COPY and not _completed_agreement(application, input_ref):
            return COPY_NOT_COMPLETE
        if effect == REVEAL:
            # Exempt from the receipt only, as the checklist record is: the person who opens their own link is the
            # one our welcome round already served. The duplicate-onboarding rule still has the guard recheck the
            # individual (a member or a mailbox this case already had refuses) and the specific obligation: this
            # series' own welcome must have been sent and armed. A missing event never establishes anything.
            if not _welcome_sent(application, input_ref):
                return REVEAL_UNSENT
            if reason := _member_problem(application, aliases, effect):
                return reason
        return INVALID if hold_active() else ""
    service_reply = False
    member_service = False
    if (
        effect == ApprovedMessage.Kind.STAFF_MESSAGE
        and service_digest
        and not _isolated_recipient(aliases)
    ):
        # An independent, purpose-specific decision can authorize replying to an existing
        # member. Bind it to the exact human-approved message, contents and recipient.
        service_reply = ApprovedMessage.objects.filter(
            application=application,
            send_ref=input_ref,
            kind=effect,
            authority="staff",
            staff_draft__isnull=False,
            content_sha256=service_digest,
        ).exists()
    if service_reply:
        # A reply to an existing member or prior mailbox owner goes out only on the custodian's
        # independent receipt bound to this exact message (below). Without one it is the held
        # member effect, named, rather than a wait for source evidence.
        member_service = bool(
            _member_problem(application, aliases, effect)
            or _mailbox_evidence(application.provisioning_requests.all()).exists()
        )
    else:
        if reason := _member_problem(application, aliases, effect):
            return reason
        if effect in AFTER_CREATE:
            if not _new_mailbox(application, effect, input_ref):
                return "onboarding_mailbox_delivery_unverified"
        elif _mailbox_evidence(application.provisioning_requests.all()).exists():
            return "onboarding_prior_mailbox"
    # All real deployments require independent evidence, even for a reserved-domain address.
    # A hermetic test estate has no external roster or first-generation service.
    if not service_reply and _isolated_recipient(aliases):
        if effect == VERIFY and verification_held(application):
            return INVALID if hold_active() else HISTORY
        return ""
    scope = obligation_scope(
        application,
        effect,
        input_ref=input_ref,
        aliases=aliases,
        action_id=claim.id if claim else None,
    )
    if "provider" in scope:
        from hmac import compare_digest
        from workflow.onboarding_nda import writer_tag

        binding = scope["provider"]
        expected = writer_tag(binding["tenant"])
        if (
            binding["blocked"]
            or not expected
            or not compare_digest(expected, settings.CATALYST_AGREEMENT_WRITER_SHA256)
        ):
            return HISTORY
    if service_reply:
        scope["content"] = service_digest
    disposition = _v2_records_disposition(
        application, effect, scope, aliases, service_reply=service_reply
    )
    if disposition is None:
        if effect == REMINDER:
            from workflow.onboarding_question import dispatch_ready

            if "reminder" not in scope or not dispatch_ready(application, input_ref):
                return HISTORY
        disposition = independent_disposition(scope, service_reply=service_reply)
    # A late case hold can veto a positive, never downgrade a malformed publication to a wait.
    if effect == VERIFY and not disposition and verification_held(application):
        return HISTORY
    if member_service and disposition == HISTORY:
        return MEMBER_SERVICE_HELD
    if staff_intent and disposition == HISTORY:
        return ""
    return disposition


def obligation_scope(application, effect, *, input_ref, aliases, action_id):
    """Stable through retries of one unfulfilled intent. Identity, effect and history remain bound."""
    extra = {}
    if effect == "issue_nda":
        from workflow.onboarding_nda import nda_template, protected

        extra["template"] = nda_template()
        if protected(application):
            extra["blocked"] = True
    elif effect == REMINDER and not (
        v2_records_in_force() and records_answer(application)
    ):
        from django.core.exceptions import (
            MultipleObjectsReturned,
            ObjectDoesNotExist,
            ValidationError,
        )
        from workflow.onboarding_question import reminder_binding

        try:
            extra["reminder"] = reminder_binding(application, input_ref, action_id)
        except ObjectDoesNotExist, MultipleObjectsReturned, ValidationError, ValueError:
            # No discovery can attest a blocked scope. A reply or a changed
            # timer invalidates the receipt even after the message was frozen.
            extra["blocked"] = True
    elif effect in NDA_STEPS and not (
        effect == REMIND_SIGNING
        and v2_records_in_force()
        and records_answer(application)
    ):
        # A V2-records timer keeps its original local checks, including the
        # provider-distribution path that records a withheld reminder.
        from django.core.exceptions import ObjectDoesNotExist, ValidationError
        from workflow.onboarding_nda import provider_binding

        try:
            binding = provider_binding(application, effect, input_ref, action_id)
        except ObjectDoesNotExist, ValidationError, ValueError:
            binding = None
        if binding is not None:
            extra["provider"] = binding
    elif effect in CONTINUATION:
        # A case already in progress binds its own digest-only history, so the receipt
        # attests exactly that history. A later agreement's provider steps bind it above.
        from workflow.onboarding_continuation import scope_extra

        extra.update(scope_extra(application, effect, input_ref))
    return {
        **extra,
        "version": 1,
        "case": str(application.public_ref),
        "effect": effect,
        "input": str(input_ref),
        "identities": receipts.digest(sorted(aliases)),
        "stage": application.stage,
        "action": action_id,
        "last_event": application.events.filter(
            kind__in=(
                "contact_verified",
                "address_change_confirmed",
                "adopted_existing_member",
                "verification_sent",
                "repeat_submission",
                "provisioning_activated",
                "provisioning_welcome_password_sent",
                "provisioning_setup_invited",
                "agreement_signing_verified",
                "message_accepted_by_server",
                "message_accepted_by_evidence",
                "staff_message_confirmed",
            )
        )
        .order_by("-pk")
        .values_list("pk", flat=True)
        .first(),
        "last_import": ImportedRecord.objects.filter(application=application)
        .order_by("-pk")
        .values_list("pk", flat=True)
        .first(),
    }
