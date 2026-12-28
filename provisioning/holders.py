"""A person who already holds a company mailbox keeps it (bead catalyst-v2-bbl.25.30).

The record is an `AddressReservation` with basis `existing_holder` plus the case's `existing_mailbox_*` events. The
latest of those events decides (`state`); nothing here is a queue, and no staff action queues, sends or writes at the
mail host: the host is only read.

- `record_existing_mailbox`: a named approver names the address. Anything that makes it unsafe holds the case with a
  code and one staff item. An address proved on the case verifies it; an attested record waits for a different named
  person (`confirm_existing_mailbox`).
- `clear_existing_mailbox`: "not an existing holder", the only way back to ordinary naming.
- `detach_wrong_holder`: undoes an attach to the wrong person.
- `attach_locked`: the release (`services.release`) attaches the mailbox instead of creating one: no create, no
  credential, no welcome.

Migration 0016 refuses every other request or reservation for a marked case. Each change is journaled
(`existing_mailbox_marked`), so a restore that lost it holds the case (`provisioning.restore`). Events carry codes,
references and actors, never an address or a digest of one.
"""

import re
from dataclasses import dataclass

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.db.models.functions import Now

from applications import members
from applications.identity import email_key
from applications.models import TERMINAL_STAGES, Application, Stage
from applications.stages import transition
from correspondence.messages import verified_address
from correspondence.models import AddressChange, AddressRetention, StaffItem
from correspondence.staff_items import identity_held, open_item, resolve_item
from workflow import journal, onboarding_guard
from workflow.models import PendingAction

from . import adapter, core, naming, services
from .models import (
    AddressReservation,
    ProvisioningEvidence,
    ProvisioningRequest,
)

RECORDED = "existing_mailbox_recorded"
HELD = "existing_mailbox_held"
CLEARED = "existing_mailbox_cleared"
MARKS = (RECORDED, HELD, CLEARED)
# The one-time reconciliation's event on a case it made (temporary code writes it; it stays on the record).
RECONCILED = "holder_reconciled"
ATTACHED = "provisioning_existing_mailbox_attached"
DETACHED = "provisioning_existing_mailbox_detached"
ITEM = "provisioning_existing_mailbox"
HOLDER = AddressReservation.Basis.EXISTING_HOLDER

PREFIX = "existing_mailbox_"
# The closed list of hold codes, each with the next step a person takes (the staff screen shows the latest).
HOLD_TEXT = {
    PREFIX + code: text
    for code, text in (
        ("absent", "the mail host has no mailbox at that address: check the address"),
        ("suspended", "the mailbox is suspended at the mail host: settle that first"),
        ("host_unreadable", "the mail host could not be read: record it again later"),
        (
            "restore_hold",
            "a restore is under review: record it again once it is lifted",
        ),
        (
            "reserved_address",
            "the address is a system, role, reserved or staff address: it is not a member's",
        ),
        (
            "claimed_elsewhere",
            "another case has that address: settle whose it is, then record it again",
        ),
        (
            "open_request",
            "this case already has a mailbox request: supersede it, then record again",
        ),
        (
            "identity_unsettled",
            "settle the case's identity (held item, address change or repeat), then record again",
        ),
        (
            "needs_confirmation",
            "a different named approver confirms the attested record",
        ),
        (
            "identity_changed",
            "the case's identity changed since the record: check it and record again",
        ),
        (
            "wrong_holder",
            "the attach was undone: record the right mailbox, or clear the mark",
        ),
        (
            "changed_since_backup",
            "a restore lost a change to this record: check it and record again",
        ),
        ("inconsistent", "the record does not agree with itself: record it again"),
    )
}
PROVED = "address_proved_on_case"  # checked by code
ATTESTED = ("signed_record_names_address", "owner_determination")  # a second person
EVIDENCE_KINDS = (PROVED, *ATTESTED)
NOT_A_HOLDER = "not_an_existing_holder"


@dataclass(frozen=True)
class State:
    name: str  # unmarked, verified, attached or held
    code: str = ""  # why it is held
    event: object = None  # the latest mark event
    reservation: object = None  # the live holder reservation


def state(application) -> State:
    """What the case's record says, from the database; the first match of the specification's table."""
    latest = application.events.filter(kind__in=MARKS).order_by("-id").first()
    holder = AddressReservation.objects.filter(
        application=application, basis=HOLDER, released_at__isnull=True
    ).first()
    if latest is not None and latest.kind == HELD:
        return State("held", latest.data.get("code", ""), latest, holder)
    if latest is not None and latest.kind == RECORDED and holder is not None:
        # The request a closure opens for a decision (`stop_unattached_locked`) attached nothing.
        own = holder.requests.exclude(status="stopped", approved_by="")
        if own.exclude(status="superseded").exists():
            return State("attached", "", latest, holder)
        if not own.exists():
            return State("verified", "", latest, holder)
    elif (latest is None or latest.kind == CLEARED) and holder is None:
        return State("unmarked", "", latest)
    return State("held", PREFIX + "inconsistent", latest, holder)


def marked(application) -> bool:
    return state(application).name != "unmarked"


def view(application) -> tuple[str, str]:
    """(state, reservation reference) as the effect journal records it; a restore compares the two."""
    current = state(application)
    if current.name == "unmarked":
        return "cleared", ""
    if current.code == PREFIX + "wrong_holder":
        return "detached", ""
    reference = str(current.reservation.public_id) if current.reservation else ""
    return {"verified": "recorded"}.get(current.name, current.name), reference


def _journal(application) -> None:
    """Inside the transaction that made the change: a restore that loses it then holds the case."""
    mark, reference = view(application)
    key = f"existing_mailbox:{application.public_ref}"
    journal.prepare(
        "existing_mailbox_marked", key, {"state": mark, "reservation": reference}
    )
    journal.record(
        "existing_mailbox_marked",
        key,
        {"state": mark, "reservation": reference, "phase": "done"},
    )


# --- the item -----------------------------------------------------------------------------------------------------


def _item_key(application) -> str:
    return f"existing_mailbox:{application.public_ref}"


def ensure_item(application) -> None:
    """The one item of a held case, opened again if somebody closed it another way."""
    if state(application).name == "held":
        open_item(ITEM, _item_key(application), application=application)


def _resolve_item(application, code: str, who: str, note: str = "") -> None:
    for item in StaffItem.objects.filter(
        reason_code=ITEM,
        dedupe_key=_item_key(application),
        status=StaffItem.Status.OPEN,
    ):
        resolve_item(
            item,
            code=code,
            actor_ref=who,
            note=note,
            **({} if who.startswith("user:") else {"actor_type": "system"}),
        )


def _event(application, kind: str, data: dict, who: str) -> None:
    core.record(
        application,
        kind,
        data,
        who,
        **({"actor_type": "staff"} if who.startswith("user:") else {}),
    )


def hold_locked(application, code: str, who: str, **data) -> str:
    """Hold the case with a code of the closed list. The caller holds the application lock."""
    holder = AddressReservation.objects.filter(
        application=application, basis=HOLDER, released_at__isnull=True
    ).first()
    if holder is not None:
        data.setdefault("reservation", str(holder.public_id))
    _event(application, HELD, {"code": code, **data}, who)
    ensure_item(application)
    _journal(application)
    return code


def hold(application_pk: int, reservation_pk: int, code: str, who: str) -> str:
    """The release found the verified mailbox absent or suspended at the host."""
    with transaction.atomic():
        application, _ = core.lock(application_pk)
        current = state(application)
        if current.name != "verified" or current.reservation.pk != reservation_pk:
            return PREFIX + "changed_meanwhile"
        hold_locked(application, code, who)
    return PREFIX + "unresolved"


# --- checks -------------------------------------------------------------------------------------------------------


def _names_address(text: str, local_part: str) -> bool:
    """Free text that goes into append-only events never carries an address or the mailbox's local part."""
    return "@" in text or bool(local_part) and local_part.lower() in text.lower()


def _reason_names_address(text: str, local_part: str) -> bool:
    """A reason is a sentence: the local part counts as a whole word, or a short one ("al") would be found in
    ordinary words and no reason could be given."""
    words = re.split(r"[^a-z0-9._-]+", text.lower())
    return "@" in text or (
        bool(local_part) and local_part.lower() in (w.strip("._-") for w in words)
    )


def _eligible(application) -> None:
    if application.stage == Stage.ACTIVE or application.stage in TERMINAL_STAGES:
        raise services.Refused("stage_not_eligible")
    if verified_address(application) is None:
        raise services.Refused("contact_not_verified")
    if not onboarding_guard.v2_native(application):
        raise services.Refused("case_imported_or_adopted")


def read_host(domain: str, local_part: str) -> str:
    """Outside any transaction: "" when the host has the mailbox and it is in use, else why not."""
    try:
        mailbox = adapter.host().read(domain, local_part)
    except adapter.AdapterError:
        return "host_unreadable"
    if mailbox is None:
        return "absent"
    return "suspended" if mailbox.suspended else ""


def _system_address(address: str) -> bool:
    """An address the deployment sends from, replies to or collects, or a staff account's."""
    from accounts.models import User

    ours = {
        settings.DEFAULT_FROM_EMAIL,
        settings.CATALYST_REPLY_TO,
        settings.CATALYST_MAIL_USER,
        settings.CATALYST_AGREEMENT_COMPANY_EMAIL,
    }
    return (
        address in {a.strip().lower() for a in ours if a}
        or User.objects.filter(is_staff=True, email__iexact=address).exists()
    )


def _claimed_by(application, local_part: str, domain: str):
    """Another case that has the address: its verified contact, a confirmed second or new address, or a mailbox
    reservation that is live or may have left a mailbox. An unverified contact address claims nothing."""
    from .closure import may_hold_ours

    address = f"{local_part}@{domain}"
    other = (
        Application.objects.exclude(pk=application.pk)
        .filter(email_key=email_key(address), contact_verified_at__isnull=False)
        .first()
    )
    if other is not None:
        return other
    for model, field in (
        (AddressChange, "new_address"),
        (AddressRetention, "other_address"),
    ):
        row = (
            model.objects.exclude(application=application)
            .filter(state="confirmed", **{f"{field}__iexact": address})
            .first()
        )
        if row is not None:
            return row.application
    for reservation in AddressReservation.objects.filter(
        local_part__iexact=local_part, domain__iexact=domain
    ).exclude(application=application):
        if reservation.released_at is None or any(
            may_hold_ours(request) for request in reservation.requests.all()
        ):
            return reservation.application
    return None


def _conflict(application, local_part: str, domain: str, seen: str) -> tuple[str, dict]:
    """(hold code, its data) for the first thing that stands in the way, or ("", {}). `seen` is `read_host`'s."""

    def held(code, **data):
        return PREFIX + code, data

    if onboarding_guard._restore_hold():
        return held("restore_hold")
    if seen == "host_unreadable":
        return held(seen)
    if naming.reserved(local_part) or _system_address(f"{local_part}@{domain}"):
        return held("reserved_address")
    if seen:
        return held(seen)
    if (
        identity_held(application)
        or application.address_changes.filter(state="pending").exists()
        or application.address_retentions.filter(state="pending").exists()
        or onboarding_guard.unreconciled_repeat(application)
    ):
        return held("identity_unsettled")
    if other := _claimed_by(application, local_part, domain):
        return held("claimed_elsewhere", other=str(other.public_ref))
    if application.provisioning_requests.exclude(status="superseded").exists():
        return held("open_request")
    return "", {}


def _binding(application) -> dict:
    """What the record was made against. A confirmed address change never alters `email_key`, so the rows count."""

    def last(rows):
        return rows.aggregate(last=Max("pk"))["last"] or 0

    return {
        "changes": last(application.address_changes.all()),
        "retentions": last(application.address_retentions.all()),
        "verified_at": application.contact_verified_at.isoformat(),
        "repeats": application.events.filter(kind="repeat_submission").count(),
    }


def _proved(application) -> set[str]:
    """The addresses this case has proved it receives."""
    addresses = [verified_address(application) or ""]
    addresses += application.address_changes.filter(state="confirmed").values_list(
        "new_address", flat=True
    )
    addresses += application.address_retentions.filter(state="confirmed").values_list(
        "other_address", flat=True
    )
    return {a.lower() for a in addresses if a}


def _requeue_release(application) -> None:
    from .auto_release import AUTO_RELEASE

    PendingAction.objects.filter(
        kind=AUTO_RELEASE,
        subject_id=application.public_ref,
        status=PendingAction.Status.HELD,
    ).update(
        status=PendingAction.Status.QUEUED,
        due_at=Now(),
        updated_at=Now(),
        last_error="",
        source_waits=0,
        source_wait_since=None,
    )


def _recorded(application, data: dict, who: str) -> str:
    _event(application, RECORDED, data, who)
    _resolve_item(application, "recorded", who)
    _journal(application)
    _requeue_release(application)
    return "recorded"


# --- the staff actions --------------------------------------------------------------------------------------------


def record_existing_mailbox(
    application_id: int,
    user,
    local_part: str,
    evidence_kind: str,
    evidence_ref: str,
    reason: str,
) -> str:
    """Returns "recorded", "unchanged" or the hold code. Raises `services.Refused`, with nothing written, only for
    what cannot be a record at all."""
    services.require(user, "approve_provisioning")
    note = services._reason(reason)
    domain = settings.CATALYST_PROVISIONING_DOMAIN
    if not domain:
        raise services.Refused("no_domain_configured")
    local = (local_part or "").strip().lower()
    if not naming.SAFE.fullmatch(local) or ".." in local:
        raise services.Refused("local_part_invalid")
    if evidence_kind not in EVIDENCE_KINDS:
        raise services.Refused("unknown_evidence_kind")
    if _names_address(evidence_ref or "", local):
        raise services.Refused("evidence_ref_names_the_address")
    if _reason_names_address(note, local):
        raise services.Refused("reason_names_the_address")
    try:
        ref = members.check_label(evidence_ref)
    except members.Refused:
        raise services.Refused("evidence_ref_invalid") from None

    def same(current) -> bool:
        return (
            current.name == "verified"
            and current.reservation.local_part == local
            and current.reservation.domain == domain
            and (
                current.event.data.get("evidence_kind"),
                current.event.data.get("evidence_ref"),
                current.event.data.get("reason"),
            )
            == (evidence_kind, ref, note)
        )

    application = Application.objects.get(pk=application_id)
    _eligible(application)
    if same(state(application)):
        return "unchanged"
    seen = read_host(domain, local)  # outside any transaction
    who = services.actor(user)
    with transaction.atomic():
        application, _ = core.lock(application_id)
        services.require(user, "approve_provisioning")
        _eligible(application)
        current = state(application)
        if current.name == "attached":
            raise services.Refused("already_attached")
        if same(current):
            return "unchanged"
        evidence = {
            "evidence_kind": evidence_kind,
            "evidence_ref": ref,
            "reason": note,
            "recorded_by": who,
        }
        code, data = _conflict(application, local, domain, seen)
        if code:
            return hold_locked(application, code, who, **evidence, **data)
        # The reconciliation's company-mailbox contact was attested: nobody ever proved they receive it.
        unproved = application.events.filter(
            kind=RECONCILED, data__contact_evidence="company_mailbox"
        ).exists()
        if evidence_kind == PROVED and (
            unproved or f"{local}@{domain}" not in _proved(application)
        ):
            raise services.Refused("address_not_proved_on_case")
        AddressReservation.objects.filter(
            application=application,
            released_at__isnull=True,
            requests__isnull=True,
            basis__in=(HOLDER, AddressReservation.Basis.REVIEWED_EXCEPTION),
        ).update(released_at=Now(), released_by=who)
        try:
            with transaction.atomic():
                reservation = AddressReservation.objects.create(
                    application=application,
                    local_part=local,
                    domain=domain,
                    basis=HOLDER,
                    reviewed_by=who,
                )
        except IntegrityError:
            own = AddressReservation.objects.filter(
                Q(basis=HOLDER) | Q(local_part__iexact=local, domain__iexact=domain),
                application=application,
                released_at__isnull=True,
            )
            code = "inconsistent" if own.exists() else "claimed_elsewhere"
            return hold_locked(application, PREFIX + code, who, **evidence)
        evidence |= {
            "reservation": str(reservation.public_id),
            "identity": _binding(application),
        }
        if evidence_kind in ATTESTED:
            return hold_locked(
                application, PREFIX + "needs_confirmation", who, **evidence
            )
        return _recorded(application, evidence, who)


def confirm_existing_mailbox(application_id: int, user, reason: str) -> str:
    """The second named person of an attested record. Returns "recorded" or the hold code."""
    services.require(user, "approve_provisioning")
    note = services._reason(reason)
    who = services.actor(user)

    def waiting(application):
        current = state(application)
        if current.code != PREFIX + "needs_confirmation" or current.reservation is None:
            raise services.Refused("nothing_to_confirm")
        if current.event.actor_ref == who:
            raise services.Refused("confirmer_must_differ_from_recorder")
        return current

    application = Application.objects.get(pk=application_id)
    shown = waiting(application)
    _eligible(application)
    local, domain = shown.reservation.local_part, shown.reservation.domain
    if _reason_names_address(note, local):
        raise services.Refused("reason_names_the_address")
    seen = read_host(domain, local)  # outside any transaction
    with transaction.atomic():
        application, _ = core.lock(application_id)
        services.require(user, "approve_provisioning")
        current = waiting(application)
        if current.event.pk != shown.event.pk:
            raise services.Refused("changed_since_shown")
        _eligible(application)
        data = {
            key: current.event.data.get(key)
            for key in ("evidence_kind", "evidence_ref", "reason", "recorded_by")
        }
        if current.event.data.get("identity") != _binding(application):
            # Never rebind: what the recorder compared has changed. Record it again.
            return hold_locked(application, PREFIX + "identity_changed", who, **data)
        data |= {"confirmed_by": who, "confirmation_reason": note}
        code, extra = _conflict(application, local, domain, seen)
        if code:
            return hold_locked(application, code, who, **data, **extra)
        data |= {
            "reservation": str(current.reservation.public_id),
            "identity": _binding(application),
        }
        return _recorded(application, data, who)


def clear_existing_mailbox(
    application_id: int, user, disposition: str, reason: str
) -> None:
    """A decision that this is not an existing holder: ordinary naming applies again."""
    from .closure import refused_as_foreign

    services.require(user, "approve_provisioning")
    note = services._reason(reason)
    if disposition != NOT_A_HOLDER:
        raise services.Refused("unknown_disposition")
    who = services.actor(user)
    with transaction.atomic():
        application, _ = core.lock(application_id)
        services.require(user, "approve_provisioning")
        current = state(application)
        holder = current.reservation
        live = list(holder.requests.exclude(status="superseded")) if holder else []
        if current.name == "attached" or any(
            # A restore can leave an attached case held: only a detach may undo the attach.
            r.status != "stopped" or r.approved_by
            for r in live
        ):
            raise services.Refused("already_attached")
        if not all(refused_as_foreign(r) for r in live):
            # Closed before the attach: first a person says what happens to the mailbox.
            raise services.Refused("mailbox_decision_needed")
        if current.name == "unmarked":
            raise services.Refused("not_marked")
        if _reason_names_address(note, holder.local_part if holder else ""):
            raise services.Refused("reason_names_the_address")
        AddressReservation.objects.filter(
            Q(requests__isnull=True)
            | Q(requests__status="stopped", requests__approved_by=""),
            application=application,
            basis=HOLDER,
            released_at__isnull=True,
        ).update(released_at=Now(), released_by=who)
        _event(application, CLEARED, {"disposition": disposition, "reason": note}, who)
        _resolve_item(application, NOT_A_HOLDER, who, note)
        _journal(application)


def stop_unattached_locked(application, who: str) -> None:
    """A case closed or withdrawn with a mailbox recorded and not attached (bbl.31) ends like a closed member: a
    stopped request for the reservation, the revocation obligations and the one decision whether the person keeps the
    mailbox. Nothing is changed at the mail host, and the address is not released before that decision. The caller
    holds the application lock and has ended the case."""
    from .closure import ensure_revocations

    current = state(application)
    holder = current.reservation
    if (
        current.name not in ("verified", "held")
        or holder is None
        or application.provisioning_requests.exclude(status="superseded").exists()
    ):
        return
    method = ProvisioningRequest.Method.CHECKLIST
    quota, limit = (
        settings.CATALYST_PROVISIONING_QUOTA_MB,
        settings.CATALYST_PROVISIONING_SEND_LIMIT,
    )
    request = ProvisioningRequest.objects.create(
        application=application,
        reservation=holder,
        method=method,
        quota_mb=quota,
        send_limit=limit,
        approval_digest=core.approval_digest(holder.address, quota, limit, method, ""),
        status="stopped",
        stop_requested_at=Now(),
    )
    ensure_revocations(request, who)


def detach_wrong_holder(request_id: int, user, reason: str) -> None:
    """The mailbox was attached to the wrong person: the request is retired, the address freed and the case goes back
    to complete agreements, held. No host call: the mailbox stays as it is for whoever owns it."""
    from .community import revoke_locked

    services.require(user, "approve_provisioning")
    note = services._reason(reason)
    who = services.actor(user)
    request = ProvisioningRequest.objects.get(pk=request_id)
    with transaction.atomic():
        application, request = core.lock(request.application_id, request.pk)
        services.require(user, "approve_provisioning")
        if request.reservation.basis != HOLDER or request.status != "active":
            raise services.Refused("not_an_attached_mailbox")
        if _reason_names_address(note, request.reservation.local_part):
            raise services.Refused("reason_names_the_address")
        ProvisioningEvidence.objects.create(
            request=request,
            kind=ProvisioningEvidence.Kind.STAFF_CONFIRMED,
            actor_ref=who,
            note=note,
            facts={"decision": "conflict"},
        )
        core.set_status(request, "superseded")
        AddressReservation.objects.filter(
            pk=request.reservation_id, released_at__isnull=True
        ).update(released_at=Now(), released_by=who)
        revoke_locked(application)
        transition(
            application.pk,
            (Stage.ACTIVE,),
            Stage.AGREEMENTS_COMPLETE,
            event_kind=DETACHED,
            data={
                "request": str(request.public_id),
                "reservation": str(request.reservation.public_id),
                "reason": note,
            },
            actor_type="staff",
            actor_ref=who,
        )
        core.held_handoff(application)
        hold_locked(application, PREFIX + "wrong_holder", who)


# --- the attach (services.release) --------------------------------------------------------------------------------


def attach_locked(application, action, digest: str, who: str) -> str:
    """Inside `services.release`'s transaction, the application locked, after every check of the release and the host
    read. Attaches the verified mailbox and activates the case, or holds it when anything changed since the record."""
    from .community import activation_locked

    current = state(application)
    reservation, recorded = current.reservation, current.event.data
    code, data = _conflict(
        application, reservation.local_part, reservation.domain, seen=""
    )
    if not code and recorded.get("identity") != _binding(application):
        code = PREFIX + "identity_changed"
    if code:
        hold_locked(application, code, who, **data)
        return PREFIX + "unresolved"
    method = ProvisioningRequest.Method.CHECKLIST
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
        status="active",
        approved_by=reservation.reviewed_by,
        approved_at=Now(),
    )
    ProvisioningEvidence.objects.create(
        request=request,
        kind=ProvisioningEvidence.Kind.ADAPTER_READ,
        actor_ref=who,
        facts={
            "local_part": reservation.local_part,
            "domain": reservation.domain,
            "suspended": False,
        },
    )
    transition(
        application.pk,
        (Stage.AGREEMENTS_COMPLETE,),
        Stage.ACTIVE,
        event_kind=ATTACHED,
        data={
            "request": str(request.public_id),
            "reservation": str(reservation.public_id),
            "recorded_by": recorded.get("recorded_by"),
            "confirmed_by": recorded.get("confirmed_by"),
            "released_by": who,
            "evidence_kind": recorded.get("evidence_kind"),
        },
        actor_ref=who,
    )
    application.stage = Stage.ACTIVE
    PendingAction.objects.filter(pk=action.pk).update(
        status=PendingAction.Status.DONE,
        completed_at=Now(),
        updated_at=Now(),
        last_error="attached_existing_mailbox",
    )
    for reason_code, key in (
        (core.ITEM_BLOCKED, f"release:{application.public_ref}"),
        (core.ITEM_NAME_REVIEW, f"naming:{application.public_ref}"),
    ):
        for item in StaffItem.objects.filter(
            reason_code=reason_code, dedupe_key=key, status=StaffItem.Status.OPEN
        ):
            resolve_item(
                item,
                code="attached_existing_mailbox",
                actor_ref=who,
                actor_type="system",
            )
    _journal(application)
    activation_locked(application)
    return "attached_existing_mailbox"
