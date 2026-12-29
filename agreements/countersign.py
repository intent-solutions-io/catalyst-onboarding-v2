"""The automated company countersignature (bead bgl.9; 034 row 30; first-generation decision 12, counsel-approved, carried
to v2 by the owner's YES of 2026-10-31). Off by default: `CATALYST_AGREEMENT_COUNTERSIGN` is "manual" and the owner
countersigns by hand at the provider, as before (029 section 4.5, the manual handoff).

Under "automatic":

- `CountersignSweep` (`countersign_sweep`, every `CATALYST_AGREEMENT_COUNTERSIGN_SWEEP_SECONDS`, 600 by default, like the
  first generation's timer) finds, from the database only, the issued v2 agreements that carry a company recipient and
  still wait for signatures, and queues one `countersign_agreement` per agreement (coalesced). A fresh read that shows the
  applicant signed queues one at once as well (`after_read`, called by `completion.apply_read`).
- `CountersignAgreement` (`countersign_agreement`, automated, so a paused case is never countersigned) reads the envelope
  afresh, signs nothing unless the read shows our envelope (v2's `ag_` key, our template, exactly our recipients),
  PENDING, the applicant signed and the company recipient not; then takes the single-writer claim (`CountersignClaim`,
  unique on the envelope, `ag_` keys only), journals the effect, signs as the company recipient through the provider
  (`provider.countersign`) and verifies by a second fresh read. The completed envelope is then verified by the ordinary
  read path (a read queued at once), never by this module.
- Only a proven pre-write failure or definite denial of the first request permits another write. Otherwise
  attempts are read-only. The existing retry interval, handoff window and attempt limit bound unresolved
  outcomes. A possible signature needs reconciliation before any manual action.
- A refusal (not our envelope, recipients changed, the company recipient expired or not signable, unexpected company
  fields) signs nothing and opens one staff item per agreement and reason (`agreement_countersign_refused`).

Single writer across services: the claim refuses any envelope whose key is not a v2 key, and both the read check and
`provider.countersign` compare the provider's `externalId` with the instance's key, so v2 never touches an envelope it
did not create. The first-generation bridge takes its own claim in the first generation's database and matches only its
own templates and `onb_` keys; that it cannot match a v2 envelope is the Documenso canary's negative control (029
section 6, `dy7.2`), not something this module can prove.
"""

import uuid
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.functions import Coalesce, Now

from applications.models import Application, Stage
from config import authority
from correspondence.models import StaffItem
from correspondence.staff_items import event, identity_held, open_item, resolve_item
from workflow import journal, ledger
from workflow.models import PendingAction

from . import provider
from .models import AgreementInstance, CountersignClaim

COUNTERSIGN = "countersign_agreement"
ACTION = "countersign_agreement"  # the config.authority action (a28.5); it shares its name with the ledger kind
SWEEP = "countersign_sweep"
SWEEP_SUBJECT = ("system", uuid.UUID("00000000-0000-0000-0000-00000000c051"))
HOLDER = "catalyst_v2"  # the writer recorded on the claim
JOURNAL_KIND = "agreement_countersign"
HANDED_OFF = "agreement_countersign_needs_owner"  # the owner countersigns by hand (the manual handoff)
REFUSED = "agreement_countersign_refused"
UNCERTAIN = "agreement_countersign_uncertain"
RESTORED = "restore_effect_countersign"
NO_WRITE = (
    "no_provider_write"  # only a fenced pre-dispatch outcome or a definite first denial
)
WAITING = ("not_started", "partially_signed")
Status = PendingAction.Status
State = CountersignClaim.State


def automatic() -> bool:
    return settings.CATALYST_AGREEMENT_COUNTERSIGN == "automatic"


def company(instance):
    """The company recipient (P4-D-3: a second recipient at order 2 once named), or None."""
    return instance.recipients.filter(who="staff").order_by("signing_order").first()


def _key(instance) -> str:
    return f"countersign:{instance.public_id}"


def _settled(instance) -> bool:
    """Nothing more for automation: signed or handed off, or a refusal or hand-off still open for staff."""
    if CountersignClaim.objects.filter(
        instance=instance, state__in=(State.SIGNED, State.HANDED_OFF)
    ).exists():
        return True
    # A concurrent reader can observe both signatures while another worker owns the
    # reservation. Its fenced outcome vetoes the owner's next write without taking its claim.
    # Older restores may have only an uncertain action, without a claim or a review item.
    if PendingAction.objects.filter(
        Q(status=Status.UNCERTAIN) | Q(status=Status.DONE, last_error="already_signed"),
        kind=COUNTERSIGN,
        input_ref=str(instance.public_id),
    ).exists():
        return True
    # Disposing a restore review never grants permission to repeat an outward action.
    if StaffItem.objects.filter(
        reason_code=RESTORED, dedupe_key=_key(instance)
    ).exists():
        return True
    return StaffItem.objects.filter(
        reason_code__in=(REFUSED, HANDED_OFF, UNCERTAIN),
        dedupe_key__startswith=_key(instance),
        status=StaffItem.Status.OPEN,
    ).exists()


def owned(instance) -> bool:
    if instance.external_key.startswith("ag_"):
        return True
    if not provider.legacy_owned(instance.envelope_id, instance.external_key):
        return False
    from firstgen.models import ImportedRecord

    record = ImportedRecord.objects.filter(
        application=instance.application,
        v1_table="agreement",
        data__provider_ref=instance.envelope_id,
        data__external_ref=instance.external_key,
    ).first()
    return bool(
        record
        and instance.application.events.filter(
            kind="legacy_envelope_adopted",
            data__record=record.pk,
            data__instance=str(instance.public_id),
            data__source_stopped_attested=True,
            data__mapping_reviewed=True,
        ).exists()
    )


def eligible(instance) -> str:
    """The database half: an empty string, or why this agreement is not one to countersign now."""
    if not owned(instance):
        return "not_a_v2_envelope"
    if (
        instance.issue_status != "issued"
        or not instance.envelope_id
        or instance.replaced_at
        or instance.signing_status not in WAITING
        or instance.cancel_requested_at
    ):
        return "not_waiting_for_signatures"
    if company(instance) is None:
        return "no_company_recipient"
    from .completion import stopped

    application = instance.application
    if application.stage != Stage.AGREEMENTS or stopped(application):
        return "not_in_agreements"
    return ""


def enqueue(instance, due_in: timedelta | None = None) -> PendingAction | None:
    """A held obligation must resume through release. Neither sweep nor reader can create a replacement."""
    if not automatic() or eligible(instance) or _settled(instance):
        return None
    ref = str(instance.public_id)
    live = PendingAction.objects.filter(
        kind=COUNTERSIGN,
        input_ref=ref,
        status__in=(Status.QUEUED, Status.RUNNING, Status.HELD),
    ).first()
    if live is not None:
        return live
    n = PendingAction.objects.filter(kind=COUNTERSIGN, input_ref=ref).count() + 1
    return PendingAction.objects.create(
        kind=COUNTERSIGN,
        subject_type="application",
        subject_id=instance.application.public_ref,
        input_ref=ref,
        idempotency_key=f"{COUNTERSIGN}:{ref}:{n}",
        due_at=Now() + (due_in or timedelta(0)),
        max_attempts=settings.CATALYST_AGREEMENT_COUNTERSIGN_ATTEMPTS,
    )


def after_read(instance, env: provider.Envelope) -> None:
    """Called by the read path (completion.apply_read) inside its result transaction: a read that shows the applicant
    signed and the company recipient not queues the countersignature now, rather than at the next sweep."""
    if not automatic() or env.status != "PENDING":
        return
    states = _signing_states(instance, env)
    if states == ("SIGNED", "NOT_SIGNED"):
        enqueue(
            AgreementInstance.objects.select_related("application").get(pk=instance.pk)
        )


def _signing_states(instance, env) -> tuple:
    """(the applicant's, the company recipient's) signing status in a provider view, matched by address and role."""
    ours = {(r.who, r.email.lower(), r.role) for r in instance.recipients.all()}
    found = {}
    for r in env.recipients:
        for who, email, role in ours:
            if r.email.lower() == email and r.role == role:
                found[who] = r
    applicant, staff = found.get("applicant"), found.get("staff")
    return (
        applicant.signing_status if applicant else "",
        staff.signing_status if staff else "",
    )


def check(instance, env: provider.Envelope) -> str:
    """The provider half, on a fresh read: an empty string when the company may countersign now; otherwise "waiting",
    "already_signed", "not_pending" (nothing for staff) or a refusal code."""
    from .completion import read_identity

    if not read_identity(instance, env) or not owned(instance):
        return "not_a_v2_envelope"
    if env.status not in ("PENDING", "COMPLETED"):
        return "not_pending"
    pair = provider.signer_pair(env)
    expected = [
        (r.who, r.signing_order, r.email.lower(), r.role)
        for r in instance.recipients.order_by("signing_order")
    ]
    if not pair or expected != [
        ("applicant", 1, *pair[0][:2]),
        ("staff", 2, *pair[1][:2]),
    ]:
        return "recipients_changed"
    if any(r.expired for r in env.recipients):
        return "recipient_expired"
    applicant, staff = _signing_states(instance, env)
    if env.status == "COMPLETED" or staff == "SIGNED":
        return (
            "already_signed"
            if applicant == staff == "SIGNED"
            else "signatures_inconsistent"
        )
    if applicant != "SIGNED":
        return "waiting"
    return "" if staff == "NOT_SIGNED" else "company_recipient_not_signable"


def unresolved_claims():
    """Older failure codes only describe the last attempt. They cannot exclude an earlier acceptance."""
    return CountersignClaim.objects.filter(
        state__in=(State.SIGNING, State.FAILED)
    ).exclude(state=State.FAILED, last_code=NO_WRITE)


def _other_writer(row, action_id):
    return (
        row.action_id != action_id
        and PendingAction.objects.filter(
            pk=row.action_id, status__in=(Status.QUEUED, Status.RUNNING)
        ).exists()
    )


def _no_write(claim, instance):
    # Called only inside ledger.finish's fenced transaction. Never clear a sibling's reservation.
    CountersignClaim.objects.filter(
        instance=instance, action_id=claim.id, holder=HOLDER, state=State.SIGNING
    ).update(state=State.FAILED, last_code=NO_WRITE, updated_at=Now())


def take_claim(instance, action_id: int) -> str:
    """The single-writer claim, inside the caller's transaction with the application and the instance locked. Returns
    "taken", or why not: another writer or action holds it, it is settled, or the envelope is not a v2 envelope (the
    database refuses that row as well)."""
    if not owned(instance):
        return "not_a_v2_envelope"
    row = (
        CountersignClaim.objects.select_for_update(of=("self",))
        .filter(envelope_id=instance.envelope_id)
        .first()
    )
    if row is None:
        try:
            with transaction.atomic():
                CountersignClaim.objects.create(
                    instance=instance,
                    envelope_id=instance.envelope_id,
                    external_key=instance.external_key,
                    holder=HOLDER,
                    action_id=action_id,
                    state=State.SIGNING,
                    attempts=1,
                )
        except IntegrityError:
            return "already_claimed"  # a concurrent writer inserted it first
        return "taken"
    if (
        row.instance_id != instance.pk
        or row.holder != HOLDER
        or row.external_key != instance.external_key
    ):
        return "already_claimed"
    if row.state in (State.SIGNED, State.HANDED_OFF):
        return f"claim_{row.state}"
    if _other_writer(row, action_id) or unresolved_claims().filter(pk=row.pk).exists():
        return "already_claimed"
    CountersignClaim.objects.filter(pk=row.pk).update(
        action_id=action_id,
        state=State.SIGNING,
        last_code="",
        attempts=F("attempts") + 1,
        updated_at=Now(),
    )
    return "taken"


def _refuse(claim, instance, code: str) -> None:
    """An earlier read must not interrupt a sibling's reservation or its read-only recovery."""
    row = CountersignClaim.objects.filter(instance=instance).first()
    if row is not None and (
        row.state in (State.SIGNED, State.HANDED_OFF)
        or (
            row.action_id != claim.id
            and (
                _other_writer(row, claim.id)
                or unresolved_claims().filter(pk=row.pk).exists()
            )
        )
    ):
        return
    key = f"{_key(instance)}:{code}"
    if not StaffItem.objects.filter(
        reason_code=REFUSED, dedupe_key=key, status=StaffItem.Status.OPEN
    ).exists():
        open_item(
            REFUSED, key, application=instance.application, pending_action_id=claim.id
        )
        event(
            instance.application,
            "agreement_countersign_refused",
            {"instance": str(instance.public_id), "reason": code},
            actor_ref=f"pending_action:{claim.id}",
        )
    _no_write(claim, instance)


def _hand_off(claim_id, instance, code: str, *, uncertain: bool) -> None:
    row = CountersignClaim.objects.filter(instance=instance).first()
    if row is not None:
        if (
            row.holder != HOLDER
            or row.state in (State.SIGNED, State.HANDED_OFF)
            or _other_writer(row, claim_id)
        ):
            return
        CountersignClaim.objects.filter(pk=row.pk).update(
            state=State.HANDED_OFF,
            last_code=code[:64],
            updated_at=Now(),
            finished_at=Now(),
        )
    reason = UNCERTAIN if uncertain else HANDED_OFF
    key = _key(instance)
    if not StaffItem.objects.filter(
        reason_code=reason, dedupe_key=key, status=StaffItem.Status.OPEN
    ).exists():
        open_item(
            reason,
            key,
            application=instance.application,
            pending_action_id=claim_id,
        )
        event(
            instance.application,
            "agreement_countersign_uncertain"
            if uncertain
            else "agreement_countersign_handed_off",
            {"instance": str(instance.public_id), "reason": code},
            actor_ref=f"pending_action:{claim_id}",
        )


class _DispatchHeld(Exception):
    """Local eligibility changed before a remaining recipient write."""


class CountersignAgreement:
    kind = COUNTERSIGN
    automated = True  # a paused case is never countersigned: the claim waits
    redeliverable = (
        False  # a write whose outcome may be unknown: the next attempt reads first
    )

    def lock_subject(self, claim) -> None:
        application = (
            Application.objects.select_for_update(of=("self",))
            .filter(public_ref=claim.subject_id)
            .first()
        )
        if application is not None:
            AgreementInstance.objects.select_for_update(of=("self",)).filter(
                public_id=claim.input_ref, application=application
            ).first()

    def record(self, claim, kind, data) -> None:
        application = Application.objects.filter(public_ref=claim.subject_id).first()
        event(application, kind, data, actor_ref=f"pending_action:{claim.id}")
        if kind == "action_attempts_exhausted" or (
            kind == "action_failed" and data.get("final")
        ):
            instance = self._instance(claim)
            if instance is not None:
                _hand_off(
                    claim.id,
                    instance,
                    "attempts_exhausted",
                    uncertain=unresolved_claims().filter(instance=instance).exists(),
                )

    def _instance(self, claim):
        instance = (
            AgreementInstance.objects.select_related("application", "template_version")
            .filter(public_id=claim.input_ref)
            .first()
        )
        if instance is None or str(instance.application.public_ref) != str(
            claim.subject_id
        ):
            return None
        return instance

    def _failed(self, claim, instance, code: str, *, uncertain: bool = False) -> None:
        """A possible effect spends the attempt and can only be reconciled by reading."""
        window = timedelta(
            seconds=settings.CATALYST_AGREEMENT_COUNTERSIGN_HANDOFF_SECONDS
        )
        rows = CountersignClaim.objects.filter(instance=instance)
        first = (
            Coalesce("first_failure_at", "updated_at")
            if uncertain
            else F("first_failure_at")
        )
        terminal = (
            claim.final
            or rows.annotate(since=first).filter(since__lte=Now() - window).exists()
        )

        def write():
            if terminal:
                _hand_off(claim.id, instance, code, uncertain=uncertain)
                return
            rows.filter(
                action_id=claim.id,
                holder=HOLDER,
                state__in=(State.SIGNING, State.FAILED),
            ).update(
                state=State.FAILED,
                last_code=code[:64] if uncertain else NO_WRITE,
                first_failure_at=first
                if uncertain
                else Coalesce("first_failure_at", Now()),
                updated_at=Now(),
            )

        ledger.finish(
            claim,
            self,
            status=(Status.UNCERTAIN if uncertain else Status.FAILED)
            if terminal
            else Status.QUEUED,
            error=code,
            write=write,
            due_in=timedelta(
                seconds=settings.CATALYST_AGREEMENT_COUNTERSIGN_RETRY_SECONDS
            ),
        )

    def _identity_hold(self, claim) -> None:
        ledger.finish(
            claim,
            self,
            status=Status.QUEUED,
            error="identity_held",
            refund_attempt=True,
            due_in=timedelta(seconds=settings.CATALYST_RELEASE_RECHECK_SECONDS),
        )

    def _check_before_write(self, claim, *, expected=None, undispatched=False):
        from .handlers import onboarding_problem, paused

        with transaction.atomic():
            self.lock_subject(claim)
            ledger.fence(claim)
            instance = self._instance(claim)
            if instance is None:
                raise _DispatchHeld("instance_not_found")
            if expected is not None and (
                _settled(instance)
                or check(instance, expected)
                or not CountersignClaim.objects.filter(
                    instance=instance,
                    holder=HOLDER,
                    action_id=claim.id,
                    state=State.SIGNING,
                    envelope_id=expected.id,
                    external_key=expected.external_id,
                ).exists()
            ):
                raise _DispatchHeld("countersign_reservation_changed")
            if not automatic() or paused(instance.application):
                raise _DispatchHeld("automation_paused")
            if identity_held(instance.application):
                # bbl.18.5: a hold on the dispatch (the next worker looks again), never an `eligible` refusal, which would
                # end the countersign for good.
                raise _DispatchHeld("identity_held")
            reason = (
                eligible(instance)
                or ("" if authority.system_permitted(ACTION) else "outside_authority")
                or onboarding_problem(
                    instance.application,
                    self.kind,
                    instance.agreement_type.key,
                    input_ref=str(instance.public_id),
                    claim=claim,
                    undispatched=undispatched,
                )
            )
            if reason:
                raise _DispatchHeld(reason)

    def run(self, claim) -> None:
        instance = self._instance(claim)
        if instance is None or _settled(instance):
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error="settled" if instance else "instance_not_found",
            )
            return
        prior = unresolved_claims().filter(instance=instance).first()
        if prior is not None and _other_writer(prior, claim.id):
            ledger.finish(claim, self, status=Status.DONE, error="already_claimed")
            return
        reason = "countersign_manual" if not automatic() else eligible(instance)
        if (
            prior is not None
            and reason == "not_waiting_for_signatures"
            and instance.signing_status
            in ("signing_complete_observed", "signing_complete_verified")
        ):
            # The normal reader may have advanced during recovery. Verify the signers without dispatch.
            reason = ""
        if reason or identity_held(instance.application):
            if prior is not None:
                self._failed(claim, instance, reason or "identity_held", uncertain=True)
            elif reason:
                ledger.finish(claim, self, status=Status.DONE, error=reason)
            else:
                self._identity_hold(claim)
            return
        try:
            env = provider.read(instance.envelope_id)
        except provider.ProviderError as exc:
            self._failed(
                claim, instance, f"read_{exc.code}", uncertain=prior is not None
            )
            return
        problem = check(instance, env)
        if prior is not None and problem != "already_signed":
            self._failed(
                claim, instance, problem or "signature_unconfirmed", uncertain=True
            )
            return
        if problem in ("waiting", "not_pending"):
            ledger.finish(claim, self, status=Status.DONE, error=problem)
            return
        if (
            problem == "already_signed"
        ):  # by hand, or by an earlier attempt whose answer was lost
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error=problem,
                write=lambda: self._signed(claim, instance, False),
            )
            return
        if problem:
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error=problem,
                write=lambda: _refuse(claim, instance, problem),
            )
            return
        try:
            with transaction.atomic():
                self.lock_subject(claim)
                ledger.fence(claim)
                instance = self._instance(claim)
                if instance is None:
                    ledger.finish(
                        claim, self, status=Status.FAILED, error="instance_not_found"
                    )
                    return
                blocked = (
                    "countersign_manual" if not automatic() else eligible(instance)
                )
                if blocked or _settled(instance):
                    ledger.finish(
                        claim,
                        self,
                        status=Status.DONE,
                        error=blocked or "already_claimed",
                    )
                    return
                if identity_held(instance.application):
                    # a hold that opened during the read: no claim is taken and nothing is journaled
                    self._identity_hold(claim)
                    return
                from .handlers import onboarding_problem

                reason = (
                    "" if authority.system_permitted(ACTION) else "outside_authority"
                ) or onboarding_problem(
                    instance.application,
                    self.kind,
                    instance.agreement_type.key,
                    input_ref=str(instance.public_id),
                    claim=claim,
                    undispatched=True,
                )
                if reason:
                    ledger.finish(claim, self, status=Status.HELD, error=reason)
                    return
                taken = take_claim(instance, claim.id)
        except ledger.LeaseLost:
            return
        if taken != "taken":
            ledger.finish(claim, self, status=Status.DONE, error=taken)
            return
        # The reservation is already durable. A crash from here onwards permits only reads.
        entry = journal.append(JOURNAL_KIND, _key(instance), {"phase": "begun"})
        if entry is None and journal.configured():
            self._failed(claim, instance, "journal_unavailable")
            return
        recipient = company(instance)
        writes = 0

        def before_write():
            nonlocal writes
            self._check_before_write(claim, expected=env, undispatched=not writes)
            writes += 1

        try:
            result = provider.countersign(
                env,
                recipient.email,
                recipient.role,
                settings.CATALYST_AGREEMENT_COUNTERSIGN_SIGNATURE,
                before_write,
            )
        except ledger.LeaseLost:
            return
        except ledger.AwaitingSourceEvidence as exc:
            if writes:
                self._failed(claim, instance, str(exc), uncertain=True)
                return
            ledger.source_wait(
                claim,
                self,
                reason=str(exc),
                cause=exc.cause,
                write=lambda _: _no_write(claim, instance),
            )
            return
        except _DispatchHeld as exc:
            if writes:
                self._failed(claim, instance, str(exc), uncertain=True)
                return
            ledger.finish(
                claim,
                self,
                status=Status.QUEUED,
                error=str(exc),
                refund_attempt=True,
                due_in=timedelta(seconds=settings.CATALYST_RELEASE_RECHECK_SECONDS),
                write=lambda: _no_write(claim, instance),
            )
            return
        except provider.CountersignRefused as exc:
            if writes:
                self._failed(claim, instance, exc.code, uncertain=True)
                return
            code = exc.code
            ledger.finish(
                claim,
                self,
                status=Status.DONE,
                error=code,
                write=lambda: _refuse(claim, instance, code),
            )
            return
        except provider.ProviderError as exc:
            # A denial of a later request says nothing about the accepted fields before it.
            self._failed(
                claim,
                instance,
                exc.code,
                uncertain=writes > 1 or (writes == 1 and exc.unknown),
            )
            return
        try:
            after = provider.read(
                instance.envelope_id
            )  # verified by a fresh read, never by the call's answer
        except provider.ProviderError as exc:
            self._failed(claim, instance, f"verify_{exc.code}", uncertain=True)
            return
        if (
            check(instance, after) != "already_signed"
            or provider.signer_pair(after) != provider.signer_pair(env)
            or after.document_number != env.document_number
        ):
            self._failed(
                claim, instance, "not_signed_after_countersign", uncertain=True
            )
            return
        ledger.finish(
            claim,
            self,
            status=Status.DONE,
            write=lambda: self._signed(
                claim, instance, bool(writes) and result == "SIGNED"
            ),
        )

    def _signed(self, claim, instance, ours: bool) -> None:
        from .completion import enqueue_read

        # The first read can already prove both signatures. Make that observation durable
        # so a later stale PENDING response cannot make the sweep sign this envelope.
        row, created = CountersignClaim.objects.get_or_create(
            envelope_id=instance.envelope_id,
            defaults=dict(
                instance=instance,
                external_key=instance.external_key,
                holder=HOLDER,
                action_id=claim.id,
                state=State.SIGNED,
                last_code="observed_signed",
                finished_at=Now(),
            ),
        )
        if not created:
            if (
                row.holder != HOLDER
                or row.instance_id != instance.pk
                or row.external_key != instance.external_key
                or row.state in (State.SIGNED, State.HANDED_OFF)
                or (
                    _other_writer(row, claim.id)
                    and not (row.state == State.FAILED and row.last_code == NO_WRITE)
                )
            ):
                return
            CountersignClaim.objects.filter(pk=row.pk).update(
                state=State.SIGNED,
                last_code="" if ours else "observed_signed",
                updated_at=Now(),
                finished_at=Now(),
            )
        if ours:
            journal.record(
                JOURNAL_KIND, _key(instance), {"phase": "done", "outcome": "signed"}
            )
            event(
                instance.application,
                "agreement_countersigned",
                {"instance": str(instance.public_id), "by": HOLDER},
                actor_ref=f"pending_action:{claim.id}",
            )
        for item in StaffItem.objects.filter(
            reason_code__in=(REFUSED, HANDED_OFF),
            dedupe_key__startswith=_key(instance),
            status=StaffItem.Status.OPEN,
        ):
            resolve_item(
                item,
                code="countersigned",
                actor_ref=f"pending_action:{claim.id}",
                actor_type="system",
            )
        enqueue_read(
            AgreementInstance.objects.get(pk=instance.pk)
        )  # completion is verified by the read path


# --- the sweep ---------------------------------------------------------------------------------------------------


def schedule_sweep(n: int | None = None, delay: float = 0.0) -> bool:
    """Queue the next sweep unless one is queued or running; True when it queued one. Idempotent."""
    active = PendingAction.objects.filter(
        kind=SWEEP, status__in=(Status.QUEUED, Status.RUNNING)
    )
    if n is None and active.exists():
        return False
    n = n if n is not None else PendingAction.objects.filter(kind=SWEEP).count() + 1
    try:
        with transaction.atomic():
            PendingAction.objects.create(
                kind=SWEEP,
                subject_type=SWEEP_SUBJECT[0],
                subject_id=SWEEP_SUBJECT[1],
                input_ref="",
                idempotency_key=f"{SWEEP}:{n}",
                due_at=Now() + timedelta(seconds=delay),
            )
    except IntegrityError:
        return False
    return True


def candidates():
    return (
        AgreementInstance.objects.select_related("application", "template_version")
        .filter(
            issue_status="issued",
            signing_status__in=WAITING,
            replaced_at__isnull=True,
            cancel_requested_at__isnull=True,
            recipients__who="staff",
            application__stage=Stage.AGREEMENTS,
        )
        .exclude(envelope_id="")
        .distinct()
        .order_by("id")
    )


class CountersignSweep:
    kind = SWEEP
    automated = True
    redeliverable = (
        True  # database only: it queues countersign actions, it signs nothing
    )

    def lock_subject(self, claim) -> None:
        pass

    def _n(self, claim) -> int:
        key = (
            PendingAction.objects.filter(pk=claim.id)
            .values_list("idempotency_key", flat=True)
            .first()
            or ""
        )
        tail = key.rsplit(":", 1)[-1]
        return int(tail) if tail.isdigit() else 0

    def record(self, claim, kind, data) -> None:
        if automatic() and (
            kind == "action_attempts_exhausted"
            or (kind == "action_failed" and data.get("final"))
        ):
            schedule_sweep(
                self._n(claim) + 1,
                settings.CATALYST_AGREEMENT_COUNTERSIGN_SWEEP_SECONDS,
            )

    def run(self, claim) -> None:
        if not automatic():  # manual mode: the chain ends here
            ledger.finish(claim, self, status=Status.DONE, error="countersign_manual")
            return
        for instance in candidates():
            with transaction.atomic():
                Application.objects.select_for_update(of=("self",)).filter(
                    pk=instance.application_id
                ).first()
                enqueue(instance)
        n = self._n(claim)
        ledger.finish(
            claim,
            self,
            status=Status.DONE,
            write=lambda: schedule_sweep(
                n + 1, settings.CATALYST_AGREEMENT_COUNTERSIGN_SWEEP_SECONDS
            ),
        )
