"""Send a fresh one-time link with a fresh password to a member whose link was never opened or whose password was lost
(bead catalyst-v2-bbl.14.5; owner decisions 2026-12-11: an unopened or lost link opens a staff item, and the owner-run
command `provisioning_link_reissue` re-sends, which Bob may run under the standing reference).

`reissue_link` is the one service function: the owner command (`provisioning_link_reissue`) and Bob's standing backfill
(`workflow.standing_backfill`) both call it, so they never disagree about a candidate. It opens exactly one new
`one_time_link` series through the ordinary opener (`credentials.open_setup`); the worker round then sets a new password
at the mail host, proves it by an IMAP login and mails a new link. Nothing is sent here and no password is touched here.
The old password is known to nobody (the database destroyed its sealed copy when the old series left `invited` and
`presented`), and the next round replaces it at the mailbox.

Four recoveries, and no other (`credentials.reissuable_link_series` is the delivery-history clause that lets the first
three through; the fourth needs none, see below; every other part of the duplicate-onboarding rule is unchanged):

- `expired_unopened`: the newest series expired with no reveal and opened one staff item (the expiry sweep). Bob and the
  owner command.
- `reveal_decrypt_failed`: the newest series is still live but its sealed password cannot be opened (a blob that does not
  authenticate for its token and row), and the reveal recorded why. The series is superseded here and replaced. Bob and
  the owner command. A custody key that is unavailable (`reveal_key_unavailable`) is refused: a new round could not seal
  either, so the key is restored first.
- `lost_reveal`: the reveal committed but the page's response was lost, and the member asks for another link. The
  member's request is what the approval reference records, so it is the owner command only (never Bob), one case at a
  time (`--case`), and only while the case is still in provisioning: once the member is active the lost password is the
  separate reset flow (`dy7.11.3`), not this command.
- `template_missing` (bead 9kg.118): the newest series was cancelled by the welcome round because no link welcome
  template was approved yet (`provisioning_welcome_password_refused`, reason `no_approved_link_welcome_template`),
  before any provider call: no attempt was counted (`set_attempts` 0, no `set_started_at`), no token was minted and
  nothing was sealed or mailed, so no credential exists anywhere. Bob and the owner command, with the same item and the
  same bounds as `expired_unopened`. Nothing opens until the approved link welcome passes
  `password_welcome.template_problem`; until then the outcome is `link_template_not_approved`, nothing is written, and
  Bob's sweep looks again at the next pass (the code is `TRANSIENT` there), so a round that would only cancel again is
  never opened. Only that one reason qualifies: a series cancelled for any other reason, or one whose round reached
  the host, is not a candidate. `delivery_history_problem` does not count such a series (no token, no set attempt, not
  in a counted state), so `reissuable_link_series` needs no clause for it.

Refusals, all counted by code and never by name or address: a terminal case, a stopped request, an automation pause, an
identity hold or a mailbox hold (`core.database_problem`), a round in progress, a request that is not waiting for its
credential, the series bound (`CATALYST_SETUP_INVITE_MAX_SERIES`, counted by `credentials.counted_series`; staff keep
the unbounded `credentials.reissue`), a recipient whose credential mode is not `one_time_link` (the global mode, or the
canary list's link mode for a listed recipient; the command never opens a round that would email a password), an
activation in flight, and any remaining delivery-history problem.

The bound counts the series that may have reached the member (bead 9kg.125). A series is left out only when the record
proves nothing was delivered: it was cancelled before any provider call for the missing link welcome template (the
`template_missing` test above), or it was superseded only by the login-host outage (`login_check_imap_unreachable`) with
no reveal, no token and no sent welcome. Every other series counts, and so does any series whose facts are missing or
unclear. Every round this command opens that sends a welcome counts afterwards, so Bob never causes more than the bound
of delivered rounds for one request. `credentials._supersede_and_reopen` still counts every series, so an outage cannot
loop. The expiry reopen is not changed: an expired series is delivery history that `open_setup` refuses, so counting less
there would change nothing.

A dry run by default: it prints what it would do and writes nothing. It runs every check `--apply` runs, including the
delivery-history clause, inside a transaction it then rolls back (the one write that cannot roll back, resolving the
staff item, is skipped), so the census never reports a case `--apply` would refuse. `--apply` needs `--approval-ref`. A
second run finds a live round and does nothing. Attribution: this command's own owner-command pair
(`owner_command:provisioning_link_reissue`, actor type system) for owner runs, `agent:bob:standing_backfill` for Bob's,
through `config.authority.registered_actor`.

`--approval-ref` is a recorded label, not a verified approval: nothing here checks that anyone approved anything. The
control is who can run the owner command at all, which is shell access to the host. The `lost_reveal` branch is reached
only by that exact owner pair, so Bob never reaches it.
"""

import re

from django.conf import settings
from django.db import transaction
from django.db.models.functions import Now

from applications.models import ApplicationEvent, Stage
from config import authority

from correspondence.messages import verified_address
from correspondence.outbound import current_template_version

from . import core, password_welcome
from .credentials import (
    ACTIVATE,
    DECRYPT_FAILED,
    DECRYPT_FAILURES,
    EXPIRED_UNOPENED,
    ITEM_SETUP,
    LINK_REISSUE_ACTOR,
    LOST_REVEAL,
    ONE_TIME_LINK,
    REISSUED,
    REVEAL_FAILED,
    _outside_company,
    cancelled_for_missing_template,
    counted_series,
    delivery_history_problem,
    mode_for,
    open_setup,
)
from .models import LIVE_SETUP, CredentialSetup, ProvisioningRequest

ACTOR = LINK_REISSUE_ACTOR
RESOLUTION = "link_reissued"
APPROVAL_REF = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._:#/-]{0,63}"
)  # a plain label for the owner's go (the same shape `provisioning_setup_resume` accepts)
KEY_UNAVAILABLE = "reveal_key_unavailable"
TEMPLATE_MISSING = "template_missing"
TEMPLATE_NOT_APPROVED = "link_template_not_approved"  # held: nothing is written until the link welcome is approved


class _Refused(Exception):
    """A refusal found after the first write: the savepoint is rolled back and the code is the outcome."""


def _newest(request):
    return request.setups.order_by("-series").first()


def stale_kind(request) -> str:
    """What the request's newest series is, as one of `expired_unopened`, `reveal_decrypt_failed`, `lost_reveal`,
    `template_missing`, `reveal_key_unavailable`, or "" when it is none of them. Read from the application's own history; nothing is
    written. The caller holds the locks when it acts on the answer."""
    last = _newest(request)
    if last is None or last.mode != ONE_TIME_LINK:
        return ""
    events = request.application.events
    ref = {"data__request": str(request.public_id), "data__series": last.series}
    if last.state == "expired":
        return (
            EXPIRED_UNOPENED
            if last.revealed_at is None
            and events.filter(kind="provisioning_setup_expired", **ref).exists()
            else ""
        )
    if last.state in ("invited", "presented"):
        failures = set(
            events.filter(kind=REVEAL_FAILED, **ref).values_list(
                "data__code", flat=True
            )
        )
        if failures & set(DECRYPT_FAILURES):
            return DECRYPT_FAILED
        return KEY_UNAVAILABLE if KEY_UNAVAILABLE in failures else ""
    if last.state == "completed" and last.revealed_at is not None:
        return LOST_REVEAL
    if last.state == "cancelled":
        # Cancelled before the host was touched (no counted round, no token) for this one reason, by this series' own
        # refusal event. Any other reason, or a round that reached the host, is not this recovery.
        return TEMPLATE_MISSING if cancelled_for_missing_template(request, last) else ""
    return ""


def candidate_ids(public_ids: list[str]) -> list[int]:
    """The requests among `public_ids` whose newest series is an unopened expiry, a series that cannot be opened or a
    round cancelled for want of an approved link welcome: the ones a stale-link staff item can be about. Ids only. `lost_reveal` has no item and is never a candidate; the owner
    names that case."""
    found = []
    for request in (
        ProvisioningRequest.objects.filter(public_id__in=public_ids)
        .select_related("application")
        .order_by("pk")
    ):
        if stale_kind(request) in (EXPIRED_UNOPENED, DECRYPT_FAILED, TEMPLATE_MISSING):
            found.append(request.pk)
    return found


def reissue_link(
    request_pk: int,
    *,
    apply: bool,
    approval_ref: str = "",
    actor_ref: str = ACTOR,
    actor_type=ApplicationEvent.ActorType.SYSTEM,
    require_item: bool = True,
) -> str:
    """One request: open one new link series and resolve its stale-link item, or say why not. Returns an outcome code
    (`would_reissue` for a dry run, `reissued` for a write); with `apply` false nothing changes. `require_item` is True
    for the stale-link sweep (Bob and the owner command's own selection) and False when the owner names the case."""
    from correspondence.models import StaffItem
    from correspondence.staff_items import resolve_item
    from workflow.models import PendingAction

    actor_ref, actor_type = authority.registered_actor(actor_ref, actor_type)
    if apply and not APPROVAL_REF.fullmatch(approval_ref or ""):
        return "approval_ref_required"
    # Only this command's own pair: another owner command's pair is registered for its own service and never decides a
    # member's request here.
    owner = actor_ref == LINK_REISSUE_ACTOR and actor_type == authority.SYSTEM_TYPE
    try:
        with transaction.atomic():
            found = ProvisioningRequest.objects.filter(pk=request_pk).first()
            if found is None:
                return "not_found"
            application, request = core.lock(found.application_id, found.pk)
            if mode_for(verified_address(application)) != ONE_TIME_LINK:
                return "credential_mode_not_link"  # the recipient's own mode: the global one, or the canary's (bbl.14.6)
            problem = core.database_problem(
                application, request, handling_reason=ITEM_SETUP
            )
            if problem:
                return f"held_{problem}"
            if application.stage != Stage.PROVISIONING:
                return "not_in_provisioning"  # an active member's lost password is the separate reset flow
            if request.method != ProvisioningRequest.Method.API:
                return "not_awaiting_setup"
            kind = stale_kind(request)
            if kind == KEY_UNAVAILABLE:
                return KEY_UNAVAILABLE
            if not kind:
                return "no_stale_link"
            if kind == LOST_REVEAL:
                if not owner:
                    return "lost_reveal_needs_owner"  # the member's request is the owner's to record
                if request.status != "setup_complete":
                    return "not_awaiting_setup"
                if PendingAction.objects.filter(
                    kind=ACTIVATE,
                    input_ref=str(request.public_id),
                    status__in=(
                        PendingAction.Status.QUEUED,
                        PendingAction.Status.RUNNING,
                        PendingAction.Status.HELD,  # held for a hold or a wait, still the case's activation
                    ),
                ).exists():
                    return "activation_in_flight"
            elif request.status != "setup_pending":
                return "not_awaiting_setup"
            if (
                kind != DECRYPT_FAILED
                and request.setups.filter(state__in=LIVE_SETUP).exists()
            ):
                return "round_in_progress"
            items = list(
                StaffItem.objects.filter(
                    reason_code=ITEM_SETUP,
                    dedupe_key=f"provisioning:{request.public_id}",
                    status=StaffItem.Status.OPEN,
                )
            )
            if require_item and not items:
                return "no_open_item"
            if counted_series(request) >= settings.CATALYST_SETUP_INVITE_MAX_SERIES:
                return "series_limit_reached"
            if kind == TEMPLATE_MISSING and password_welcome.template_problem(
                current_template_version(
                    password_welcome.welcome_template_key(ONE_TIME_LINK)
                ),
                ONE_TIME_LINK,
            ):
                # Held, not refused for good: a round opened now would be cancelled by the same check. Nothing has been
                # written, so the next look (after the owner approves the link welcome) starts clean.
                return TEMPLATE_NOT_APPROVED
            old = _newest(request)
            if kind == DECRYPT_FAILED:
                # The database destroys the unreadable ciphertext with the state change (migration 0011).
                CredentialSetup.objects.filter(
                    pk=old.pk, state__in=("invited", "presented")
                ).update(state="superseded", updated_at=Now())
                core.record(
                    application,
                    "provisioning_setup_superseded",
                    {
                        "request": str(request.public_id),
                        "series": old.series,
                        "code": DECRYPT_FAILED,
                    },
                    actor_ref,
                    actor_type=actor_type,
                )
            # Written before the delivery-history check, which reads it for `lost_reveal` (the owner's record that the
            # member asked), and in the same transaction as the new series, so no round exists without it.
            core.record(
                application,
                REISSUED,
                {
                    "request": str(request.public_id),
                    "series": old.series,
                    "code": kind,
                    "approval_ref": approval_ref
                    or "dry-run",  # a dry run is rolled back below
                },
                actor_ref,
                actor_type=actor_type,
            )
            problem = delivery_history_problem(application)
            if problem:
                raise _Refused(problem)
            recipient = verified_address(application)
            if not recipient or not _outside_company(recipient):
                raise _Refused("recipient_not_usable")
            if not apply:
                # Every check above is the one `--apply` makes; the opener's own are the mode, method, history and
                # recipient just checked. Roll it all back: nothing was written, and nothing was resolved or journaled.
                raise _Refused("would_reissue")
            setup = open_setup(request, actor_ref, actor_type)
            if setup is None:
                raise _Refused("recipient_not_usable")
            for item in items:
                resolve_item(
                    item,
                    code=RESOLUTION,
                    actor_ref=actor_ref,
                    note=approval_ref,
                    actor_type=actor_type,
                )
            return "reissued"
    except _Refused as refused:
        return str(refused)
