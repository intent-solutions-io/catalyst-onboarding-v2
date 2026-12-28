"""P5 staff and owner services for 5B.1 (023 sections 5 and 11; D-47). Synthetic only.

- `release` (the owner-run `activate_provisioning` command, step 1): a fresh Documenso read outside any transaction,
  then, under the application lock, the database checks, a reservation and one `ProvisioningRequest` awaiting
  approval, and the stage `agreements_complete -> provisioning`. For a case that keeps an existing mailbox
  (`provisioning.holders`) it attaches that address instead, `agreements_complete -> active`, or leaves it held.
- `reserve_exception`: a reviewed address for a name the rule cannot form (P5-D-1).
- `approve`: the exact address, limits, method and prerequisite digest the approver saw (P5-D-3).
- `record_checklist_creation` and `attest_checklist_verification`: the recorded checklist path, with a different named
  verifier (P5-D-5).
- `confirm_found_mailbox`: staff confirm, or refuse, a mailbox found by evidence after an unknown create (023 11.3).
- `supersede`: retire a live request after its prerequisites changed (023 11.11).
"""

import re
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models.functions import Now

from applications.models import Stage
from applications.stages import transition
from correspondence.models import StaffItem
from correspondence.staff_items import clean_note, resolve_item
from workflow import onboarding_guard
from workflow.models import PendingAction

from . import adapter, core, holders, naming
from .models import (
    AddressReservation,
    ProvisioningAttempt,
    ProvisioningEvidence,
    ProvisioningRequest,
)

REASON_MIN = 10


class Refused(Exception):
    pass


def can(user, permission: str) -> bool:
    from accounts.principals import human_permission

    return human_permission(user, f"provisioning.{permission}")


def require(user, permission: str) -> None:
    if not can(user, permission):
        raise PermissionDenied(permission)


def actor(user) -> str:
    return f"user:{user.pk}"


# A note goes into append-only history: anything that looks like a credential is refused, never stored (security
# review of PR #53). Staff are told on the screen not to type one.
CREDENTIAL_LIKE = re.compile(
    r"(?i)\b(pass(word|wd)?|pwd|secret|token|api[ _-]?key)\b\s*[:=]"
)


def _reason(text: str) -> str:
    note = clean_note(text or "")
    if len(note) < REASON_MIN:
        raise Refused("reason_needed")
    if CREDENTIAL_LIKE.search(note):
        raise Refused("note_looks_like_a_credential")
    return note


def _resolve(request, reason_code: str, code: str, who: str, note: str = "") -> None:
    for open_one in StaffItem.objects.filter(
        reason_code=reason_code,
        dedupe_key=f"provisioning:{request.public_id}",
        status=StaffItem.Status.OPEN,
    ):
        resolve_item(open_one, code=code, actor_ref=who, note=note)


# --- release ----------------------------------------------------------------------------------------------------


def _free(application, local_part: str, domain: str) -> bool:
    """Not reserved, not live for anyone (this application's own held addresses included), and never an address this
    application already tried: a provider conflict or a possible mailbox is never proposed again (QA review)."""
    if naming.reserved(local_part):
        return False
    same = AddressReservation.objects.filter(
        local_part__iexact=local_part, domain__iexact=domain
    )
    tried = same.filter(
        application=application, requests__attempts__step="create"
    ).exists()
    return not same.filter(released_at__isnull=True).exists() and not tried


def _taken_at_host(domain: str, candidates: list[str]) -> set[str]:
    """P5-D-1's host-side collision check (034 row 38; D-48's open item): the forwarder aliases of the domain, and each
    candidate that already is a mailbox there. Read-only, and never adopts: an address that exists at the host is
    skipped, whoever made it. Raises `AdapterError` when the host cannot answer; a 500 is never "absent"."""
    host = adapter.host()
    taken = {alias.lower() for alias, _ in host.list_forwarders(domain)}
    for candidate in candidates:
        if candidate not in taken and host.read(domain, candidate) is not None:
            taken.add(candidate)
    return taken


def _propose(application, domain: str) -> str | None:
    """The first candidate of the configured policy that is free here and, when the host check is on, at the host.
    Outside any transaction (the host reads); the database check is repeated under the lock. None when the name needs a
    reviewed exception or every candidate is taken."""
    candidates = naming.candidates_for(application.display_name)
    if not candidates:
        return None
    taken = (
        _taken_at_host(domain, candidates)
        if settings.CATALYST_PROVISIONING_NAMING_HOST_CHECK
        else set()
    )
    return next(
        (c for c in candidates if c not in taken and _free(application, c, domain)),
        None,
    )


def _refused(
    application, reason: str, dry_run: bool, actor: str = "owner_command"
) -> str:
    """023 section 5 step 1: a refusal leaves the hand-off held, with a staff item and an event."""
    if not dry_run and reason not in ("not_held",):
        from correspondence.staff_items import open_item

        open_item(
            core.ITEM_BLOCKED,
            f"release:{application.public_ref}",
            application=application,
        )
        core.record(
            application, "provisioning_release_refused", {"reason": reason}, actor
        )
    return reason


def release(
    action_id: int,
    activation_version: int,
    approval_ref: str,
    dry_run: bool = False,
    actor: str = "owner_command",
) -> str:
    """One held hand-off. Returns a reason code ("released" or why it stays held). A dry run writes nothing. `actor` is
    the owner's command, or `auto-release` under CATALYST_RELEASE_MODE "automatic" (bgl.9, provisioning.auto_release)."""
    from agreements.completion import fresh_read_problem, prerequisites
    from applications.models import Application

    action = PendingAction.objects.get(pk=action_id)
    application = Application.objects.filter(public_ref=action.subject_id).first()
    if application is None:
        return "application_not_found"
    if actor == "auto-release":
        from . import auto_release

        if not auto_release.automatic() or (activation_version, approval_ref) != (
            auto_release.ACTIVATION_VERSION,
            auto_release.APPROVAL_REF,
        ):
            return "release_not_authorized"
    domain = settings.CATALYST_PROVISIONING_DOMAIN
    if not domain:
        return "no_domain_configured"
    read_digest = prerequisites(application)[1] if actor == "auto-release" else None
    problem = fresh_read_problem(application)  # B1: outside any transaction (023 11.4)
    if problem:
        return problem  # an integrity hold has already opened its own staff item
    holding = holders.state(application)
    if holding.name == "held":
        if not dry_run:
            with transaction.atomic():
                holders.ensure_item(core.lock(application.pk)[0])
        return "existing_mailbox_unresolved"
    if holding.name == "attached":
        return "existing_mailbox_attached"
    proposed = None
    if holding.name == "verified":  # no name is ever proposed for this case
        held_at = holding.reservation
        try:
            mailbox = adapter.host().read(held_at.domain, held_at.local_part)
        except adapter.AdapterError as exc:
            return _refused(application, f"host_read_{exc.code}", dry_run, actor)
        if mailbox is None or mailbox.suspended:
            if dry_run:
                return "existing_mailbox_unresolved"
            gone = "absent" if mailbox is None else "suspended"
            return holders.hold(
                application.pk, held_at.pk, holders.PREFIX + gone, actor
            )
    elif not AddressReservation.objects.filter(
        application=application, released_at__isnull=True, requests__isnull=True
    ).exists():
        try:
            proposed = _propose(
                application, domain
            )  # the policy's candidates, read at the host when configured
        except adapter.AdapterError as exc:  # the host could not answer: the hand-off stays held, nothing is reserved
            return _refused(application, f"host_read_{exc.code}", dry_run, actor)
    with transaction.atomic():
        application, _ = core.lock(application.pk)
        action = PendingAction.objects.select_for_update(of=("self",)).get(pk=action_id)
        if actor == "auto-release" and (
            action.kind != core.HANDOFF
            or action.subject_type != "application"
            or action.input_ref.startswith("returned:")
            or action.idempotency_key != f"{core.HANDOFF}:{application.public_ref}"
        ):
            return "not_initial_provisioning_handoff"
        if action.status != PendingAction.Status.HELD:
            return "not_held"
        if application.stage != Stage.AGREEMENTS_COMPLETE:
            return _refused(
                application, "stage_not_agreements_complete", dry_run, actor
            )
        problem = core.database_problem(application, automatic=actor == "auto-release")
        if problem:
            if actor == "auto-release" and problem in core.MAIL_WAITS:
                return problem  # the recurring automatic handoff owns this wait
            return _refused(application, problem, dry_run, actor)
        reason = onboarding_guard.problem(
            application, core.HANDOFF, input_ref=action.input_ref
        )
        if reason:
            return reason
        _, digest, _ = prerequisites(application)
        if read_digest is not None and digest != read_digest:
            return "prerequisites_changed_during_read"
        # The prerequisites must hold today (checked above). If they changed since the P4 hand-off (for example a D-43
        # replacement), that is recorded, and the approver confirms the new snapshot: the approval digest binds
        # today's prerequisite digest, never the hand-off's (QA review of PR #53).
        if (
            action.input_ref.startswith("agreements:")
            and action.input_ref != f"agreements:{digest}"
            and not dry_run
        ):
            core.record(
                application,
                "provisioning_prerequisites_changed_since_handoff",
                {"handoff": action.input_ref.split(":", 1)[1], "now": digest},
                actor,
            )
        current = holders.state(application)
        if (current.name, current.reservation) != (holding.name, holding.reservation):
            return "existing_mailbox_changed_meanwhile"
        if current.name == "verified":
            if dry_run:
                return "would_attach_existing_mailbox"
            return holders.attach_locked(application, action, digest, actor)
        # Reuse only a reviewed exception not yet used by any request; otherwise propose a fresh address.
        reservation = AddressReservation.objects.filter(
            application=application, released_at__isnull=True, requests__isnull=True
        ).first()
        if reservation is None:
            if proposed and not _free(
                application, proposed, domain
            ):  # reserved by someone since the read: run again
                return _refused(application, "address_taken_meanwhile", dry_run, actor)
            local = proposed
            if local is None:
                if not dry_run:
                    from correspondence.staff_items import open_item

                    open_item(
                        core.ITEM_NAME_REVIEW,
                        f"naming:{application.public_ref}",
                        application=application,
                    )
                return "name_needs_review"
            if dry_run:
                return "released"
            reservation = AddressReservation.objects.create(
                application=application,
                local_part=local,
                domain=domain,
                basis=AddressReservation.Basis.NAMING_RULE,
            )
        if dry_run:
            return "released"
        method = settings.CATALYST_PROVISIONING_METHOD
        quota, limit = (
            settings.CATALYST_PROVISIONING_QUOTA_MB,
            settings.CATALYST_PROVISIONING_SEND_LIMIT,
        )
        request = ProvisioningRequest.objects.create(
            application=application,
            reservation=reservation,
            method=method,
            quota_mb=quota,
            send_limit=limit,
            prerequisite_digest=digest,
            approval_digest=core.approval_digest(
                reservation.address, quota, limit, method, digest
            ),
        )
        transition(
            application.pk,
            (Stage.AGREEMENTS_COMPLETE,),
            Stage.PROVISIONING,
            event_kind="provisioning_released",
            data={
                "request": str(request.public_id),
                "activation_version": activation_version,
                "approval_ref": approval_ref,
            },
            actor_ref=actor,
        )
        PendingAction.objects.filter(pk=action.pk).update(
            status=PendingAction.Status.DONE,
            completed_at=Now(),
            updated_at=Now(),
            last_error="released",
        )
        for open_one in StaffItem.objects.filter(
            reason_code=core.ITEM_BLOCKED,
            dedupe_key=f"release:{application.public_ref}",
            status=StaffItem.Status.OPEN,
        ):
            resolve_item(
                open_one,
                code="released",
                actor_ref=actor,
                **({} if actor == "owner_command" else {"actor_type": "system"}),
            )
    return "released"


def reserve_exception(
    application_id: int, local_part: str, user, reason: str
) -> AddressReservation:
    """P5-D-1: a reviewed address for a one-part, non-Latin or preferred professional name. Same rules: safe, not
    reserved, not anyone else's."""
    from applications.models import Application

    require(user, "approve_provisioning")
    note = _reason(reason)
    try:
        local = naming.check(local_part)
    except naming.NamingRefused as exc:
        raise Refused(str(exc)) from None
    with transaction.atomic():
        application = Application.objects.select_for_update(of=("self",)).get(
            pk=application_id
        )
        if application.stage != Stage.AGREEMENTS_COMPLETE:
            raise Refused("stage_not_agreements_complete")
        if holders.marked(application):
            raise Refused("existing_mailbox_case")
        if AddressReservation.objects.filter(
            application=application, released_at__isnull=True, requests__isnull=True
        ).exists():
            raise Refused("already_reserved")
        domain = settings.CATALYST_PROVISIONING_DOMAIN
        if not _free(application, local, domain):
            raise Refused("address_taken")
        reservation = AddressReservation.objects.create(
            application=application,
            local_part=local,
            domain=domain,
            basis=AddressReservation.Basis.REVIEWED_EXCEPTION,
            reviewed_by=actor(user),
        )
        for open_one in StaffItem.objects.filter(
            reason_code=core.ITEM_NAME_REVIEW,
            dedupe_key=f"naming:{application.public_ref}",
            status="open",
        ):
            resolve_item(
                open_one, code="reviewed_exception", actor_ref=actor(user), note=note
            )
        core.record(
            application,
            "provisioning_address_exception",
            {"reservation": str(reservation.public_id)},
            actor(user),
            actor_type="staff",
        )
    return reservation


# --- approval -----------------------------------------------------------------------------------------------------


def approve(request_id: int, user, expected_digest: str) -> ProvisioningRequest:
    require(user, "approve_provisioning")
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        if request.status != "awaiting_approval":
            raise Refused("not_awaiting_approval")
        if expected_digest != request.approval_digest:
            raise Refused("changed_since_shown")
        problem = core.database_problem(application, request)
        if problem:
            raise Refused(problem)
        # dy7.11.8: a staff approval has no claim, so no receipt can match it here. For an API request the
        # approval only queues `provision_create`, whose worker re-guards at dispatch under its claim and waits
        # for the receipt the cycle publishes for that scope; so a missing receipt is tolerated and every local
        # refusal still refuses at once. A checklist request queues no worker action (a person creates the
        # mailbox and `record_checklist_creation` guards that), so it keeps the strict check.
        reason = onboarding_guard.problem(
            application,
            core.CREATE,
            input_ref=str(request.public_id),
            staff_intent=request.method == ProvisioningRequest.Method.API,
        )
        if reason:
            raise Refused(reason)
        _approved(application, request, actor(user), {}, actor_type="staff")
    return request


def _approved(application, request, who: str, extra: dict, **event_fields) -> None:
    core.set_status(request, "approved", approved_by=who, approved_at=Now())
    if request.method == ProvisioningRequest.Method.API:
        core.enqueue(core.CREATE, request, f"{core.CREATE}:{request.public_id}:0")
    else:
        core.item(core.ITEM_CHECKLIST, request)
    core.record(
        application,
        "provisioning_approved",
        {"request": str(request.public_id), "method": request.method, **extra},
        who,
        **event_fields,
    )


def approve_automatically(request_id: int, who: str, approval_ref: str) -> str:
    """bgl.9 (first-generation decision 13): the mailbox approval with no person, under CATALYST_RELEASE_MODE
    "automatic". The first generation's rule: only the address the naming rule derived (a reviewed exception is a
    person's choice and waits for the named approver, P5-D-3), the approval digest still the one the release computed,
    and every effect-boundary check as for a person. Returns "approved" or why the request waits for the approver."""
    from . import auto_release

    if not auto_release.automatic() or (who, approval_ref) != (
        auto_release.ACTOR,
        auto_release.APPROVAL_REF,
    ):
        return "release_not_authorized"
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        if not core.automatically_released(application, request):
            return "not_released_automatically"
        if request.status != "awaiting_approval":
            return "not_awaiting_approval"
        if request.reservation.basis != AddressReservation.Basis.NAMING_RULE:
            return "address_needs_approver"
        shown = core.approval_digest(
            request.reservation.address,
            request.quota_mb,
            request.send_limit,
            request.method,
            request.prerequisite_digest,
        )
        if shown != request.approval_digest:
            return "changed_since_release"
        problem = core.database_problem(application, request, automatic=True)
        if problem:
            return problem
        reason = onboarding_guard.problem(
            application, core.CREATE, input_ref=str(request.public_id)
        )
        if reason:
            return reason
        _approved(
            application, request, who, {"approval_ref": approval_ref, "by": "automatic"}
        )
    return "approved"


# --- the checklist path (P5-D-4 fallback, P5-D-5) ------------------------------------------------------------------


def record_checklist_creation(request_id: int, user, note: str) -> None:
    require(user, "operate_provisioning")
    text = _reason(note)
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        if (
            request.method != ProvisioningRequest.Method.CHECKLIST
            or request.status != "approved"
        ):
            raise Refused("not_an_approved_checklist_request")
        reason = onboarding_guard.problem(
            application, "provision_checklist_create", input_ref=str(request.public_id)
        )
        if reason:
            raise Refused(reason)
        problem = core.database_problem(
            application, request, handling_reason=core.ITEM_CHECKLIST
        )
        if problem:
            raise Refused(problem)
        ProvisioningEvidence.objects.create(
            request=request,
            kind=ProvisioningEvidence.Kind.CHECKLIST_CREATED,
            actor_ref=actor(user),
            note=text,
            facts={
                "address": request.reservation.address,
                "quota_mb": request.quota_mb,
                "send_limit": request.send_limit,
            },
        )
        core.set_status(request, "created")
        core.record(
            application,
            "provisioning_checklist_created",
            {"request": str(request.public_id)},
            actor(user),
            actor_type="staff",
        )


def attest_checklist_verification(request_id: int, user, note: str) -> None:
    """A different named staff member than the creator confirms the panel listing (P5-D-5). The database refuses the
    creator too."""
    require(user, "operate_provisioning")
    text = _reason(note)
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        if (
            request.method != ProvisioningRequest.Method.CHECKLIST
            or request.status != "created"
        ):
            raise Refused("not_a_created_checklist_request")
        created = request.evidence.filter(
            kind=ProvisioningEvidence.Kind.CHECKLIST_CREATED
        ).first()
        if created is None or created.actor_ref == actor(user):
            raise Refused("verifier_must_differ_from_creator")
        ProvisioningEvidence.objects.create(
            request=request,
            kind=ProvisioningEvidence.Kind.CHECKLIST_ATTESTED,
            actor_ref=actor(user),
            note=text,
        )
        core.set_status(request, "verified")
        _resolve(request, core.ITEM_CHECKLIST, "verified", actor(user))
        core.record(
            application,
            "provisioning_verified",
            {"request": str(request.public_id), "by": "checklist"},
            actor(user),
            actor_type="staff",
        )
        from .credentials import open_setup

        open_setup(request, actor(user))  # 5B.2


# --- found by evidence, conflicts and supersession -----------------------------------------------------------------


def unverified_holder(application, request) -> bool:
    """A closed case's existing-holder request whose record a second person never stood behind: it was never approved
    (no attached member) and the record does not read verified. It does not establish whose mailbox this is."""
    return (
        request.reservation.basis == AddressReservation.Basis.EXISTING_HOLDER
        and not request.approved_by
        and holders.state(application).name != "verified"
    )


def confirm_found_mailbox(request_id: int, user, decision: str, reason: str) -> None:
    """023 11.3: after an unknown create, a mailbox read as present is ours only when staff confirm it. Also for a
    mailbox found under a stop or by a watch (5B.3): confirming it ours lets its revocation proceed; refusing it means
    nothing of ours is there."""
    require(user, "operate_provisioning")
    note = _reason(reason)
    if decision not in ("ours", "conflict"):
        raise Refused("unknown_decision")
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        late = StaffItem.objects.filter(
            dedupe_key=f"provisioning:{request.public_id}",
            status=StaffItem.Status.OPEN,
            reason_code__in=(core.ITEM_LATE_MAILBOX, core.ITEM_CONFIRM_FOUND),
        ).exists() or (
            request.attempts.filter(
                step="create",
                outcome="conflict",
                code__in=("present_but_not_provably_ours", "conflict_after_ours"),
            ).exists()
            and request.stop_requested_at is not None
        )
        from .closure import unproven_present

        # A closed case whose mailbox it already held: a person decides whether it loses access (bbl.25.30).
        held_before = (
            request.reservation.basis == AddressReservation.Basis.EXISTING_HOLDER
            and request.stop_requested_at is not None
            and unproven_present(request)
        )
        if request.status != "found_by_evidence" and not late and not held_before:
            raise Refused("not_found_by_evidence")
        if decision == "ours" and unverified_holder(application, request):
            # "Ours" rotates the password and removes forwarders at the host (bbl.25.30).
            raise Refused("mailbox_record_not_verified")
        ProvisioningEvidence.objects.create(
            request=request,
            kind=ProvisioningEvidence.Kind.STAFF_CONFIRMED,
            actor_ref=actor(user),
            note=note,
            facts={"decision": decision},
        )
        if request.status == "found_by_evidence":
            if decision == "ours":
                core.set_status(request, "created")
                core.enqueue(
                    core.VERIFY,
                    request,
                    f"{core.VERIFY}:{request.public_id}:0",
                    due_in=timedelta(
                        seconds=settings.CATALYST_PROVISIONING_RECONCILE_GRACE_SECONDS
                    ),
                )
            else:
                core.set_status(request, "conflict")
        elif request.stop_requested_at is not None or decision == "ours":
            from .closure import ensure_revocations

            ensure_revocations(
                request, actor(user)
            )  # proven ours: revoke; refused: settles as nothing of ours
        for code in (
            core.ITEM_CONFIRM_FOUND,
            core.ITEM_LATE_MAILBOX,
            core.ITEM_CONFLICT,
        ):
            _resolve(request, code, decision, actor(user), note)
        core.record(
            application,
            "provisioning_found_decided",
            {"request": str(request.public_id), "decision": decision},
            actor(user),
            actor_type="staff",
        )


# A create attempt after which a mailbox may exist for the address: anything but a definite rejection, or a conflict
# found before our create was ever sent (QA review: unknown outcomes resolved to not-created or conflict included).
FOREIGN_BEFORE_OURS = ("present_before_create",)


def _mailbox_may_exist(request) -> bool:
    attempts = (
        request.attempts.filter(step="create")
        .exclude(outcome=ProvisioningAttempt.Outcome.REJECTED)
        .exclude(
            outcome=ProvisioningAttempt.Outcome.CONFLICT, code__in=FOREIGN_BEFORE_OURS
        )
    )
    return attempts.exists() or request.status in (
        "found_by_evidence",
        "created",
        "verify_uncertain",
        "verified",
    )


def _open_actions(request) -> bool:
    return (
        PendingAction.objects.filter(
            input_ref=str(request.public_id),
            status__in=(
                PendingAction.Status.QUEUED,
                PendingAction.Status.RUNNING,
                PendingAction.Status.HELD,
            ),
        )
        .exclude(idempotency_key__contains=":watch:")
        .exclude(idempotency_key__startswith="setup_expire:")
        .exists()
    )


def supersede(request_id: int, user, reason: str) -> None:
    """023 11.11: retire a live request (its prerequisites changed, or a conflict needs a new address). The
    reservation stays held, and a bounded watch runs, while a mailbox may exist for it; otherwise it is released. The
    stage returns, with a new held hand-off, only when no live request and no watch remain."""
    require(user, "operate_provisioning")
    note = _reason(reason)
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        from firstgen.mailboxes import ownership_unreviewed

        if ownership_unreviewed(request):
            raise Refused("legacy_mailbox_review_required")
        if request.status in (
            "active",
            "superseded",
            "stopped",
            "recovered_after_stop",
        ):
            raise Refused("request_closed")
        if _open_actions(request):
            raise Refused(
                "work_in_flight"
            )  # a create, reconcile or verify is still due: let it settle first
        may_exist = _mailbox_may_exist(request)
        core.set_status(request, "superseded")
        if may_exist:
            core.enqueue(
                core.RECONCILE,
                request,
                f"{core.RECONCILE}:{request.public_id}:watch:0",
                due_in=timedelta(
                    seconds=settings.CATALYST_PROVISIONING_RECONCILE_GRACE_SECONDS
                ),
            )
        else:
            AddressReservation.objects.filter(
                pk=request.reservation_id, released_at__isnull=True
            ).update(released_at=Now(), released_by=actor(user))
        for code in (
            core.ITEM_CONFLICT,
            core.ITEM_FAILED,
            core.ITEM_BLOCKED,
            core.ITEM_CHECKLIST,
            core.ITEM_CONFIRM_FOUND,
        ):
            _resolve(request, code, "superseded", actor(user), note)
        core.record(
            application,
            "provisioning_superseded",
            {"request": str(request.public_id), "watched": may_exist},
            actor(user),
            actor_type="staff",
        )
        core.return_stage_if_idle(application, actor(user))


def release_address(request_id: int, user, reason: str) -> None:
    """After a superseded request's watch found a mailbox (or ended), staff release its address, with a reason, so the
    application can move on to another. Releasing is safe: the next create anywhere reads the address first and never
    adopts an existing mailbox. A mailbox of ours found late keeps its revocation obligations (5B.3)."""
    require(user, "operate_provisioning")
    note = _reason(reason)
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        if request.superseded_by_id is not None:
            raise Refused("address_transferred_to_successor")
        from firstgen.mailboxes import ownership_unreviewed

        if ownership_unreviewed(request):
            raise Refused("legacy_mailbox_review_required")
        if request.status not in (
            "superseded",
            "recovered_after_stop",
            "stopped",
            "conflict",
            "failed_needs_staff",
        ):
            raise Refused(
                "request_still_live"
            )  # failed_needs_staff: e.g. a rejected create left on a closed application
        if core.watch_open(application):
            raise Refused("watch_open")
        from .closure import revocation_complete

        if (
            request.reservation.basis == AddressReservation.Basis.EXISTING_HOLDER
            and request.reservation.released_at is None
            and not revocation_complete(request)
        ):
            raise Refused("revocation_incomplete")
        if not AddressReservation.objects.filter(
            pk=request.reservation_id, released_at__isnull=True
        ).update(released_at=Now(), released_by=actor(user)):
            raise Refused("already_released")
        _resolve(request, core.ITEM_LATE_MAILBOX, "address_released", actor(user), note)
        core.record(
            application,
            "provisioning_address_released",
            {"request": str(request.public_id)},
            actor(user),
            actor_type="staff",
        )
        core.return_stage_if_idle(application, actor(user))
