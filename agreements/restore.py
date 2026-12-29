"""9kg.33: envelopes after a restore (config.post_restore; 029 section 6.2), by provider read, outside the
post-restore transaction.

Every restored instance that is live is checked against Documenso:

- an instance with an envelope id is read by that id; an envelope whose status moved past what the restored record
  shows (completed, rejected, cancelled, or one the provider no longer has) opens one `restore_effect_envelope`
  item for the decision-maker, who settles it on the agreements screen before the hold lifts;
- an instance without an envelope id, whose create had not finished at the backup, is searched by its external
  key (the bounded listing the ordinary reconciliation uses); an envelope found there is one the restored system
  would create again, so it opens the same item.

Then every envelope Catalyst may have created after the backup is listed (9kg.76): the team's documents from every
template, newest first, back to an hour before the backup's start, so a template the restored tables do not know is
covered too. An envelope with Catalyst's key shape whose ID is absent from the restored instances, attempts and
positively matched case observations represents an unaccounted provider object; the restored system would create and distribute a
second one to the same signer, so it opens one `restore_effect_envelope` item keyed by the envelope id, which the
report also lists (the application is attached when exactly one verified applicant is a signer). The owner looks the
envelope up at Documenso and cancels or keeps it before the restored system issues its own, then resolves the item.

The listing fails closed (review of PR #119): it ends only on a short page or on an envelope older than the floor,
never on a page count the provider may omit; creation times must not increase down the listing, or the order is not
the one asked for; and the page limit is a limit, not an end. Each of those reports `incomplete:*`, and the lift
refuses.

A provider error leaves the evidence unreachable: reported, and the lift refuses. Nothing here writes to the
provider (029 section 6.2: no automatic repair of provider state).
"""

import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from correspondence.staff_items import event

from . import completion, countersign, handlers, provider
from .models import (
    NOT_LIVE,
    AgreementInstance,
    AgreementTemplateVersion,
    EnvelopeAttempt,
)

ACTOR = "catalyst_post_restore"
ITEM_ENVELOPE = "restore_effect_envelope"
# A provider status that is an effect, and the restored signing states that already reflect it.
MOVED = {
    "COMPLETED": ("signing_complete_observed", "signing_complete_verified"),
    "REJECTED": ("declined",),
    "CANCELLED": ("cancelled",),
}


KEY = re.compile(
    r"ag_[0-9a-f]{32}"
)  # handlers.new_key: an envelope without it is not Catalyst's (one writer per team)


def replay(entries, opener) -> dict:
    """Cover both sides of the backup boundary. A stale PENDING read cannot disprove an effect.

    A reservation can predate the anchor. A later begun or done entry can outlive the whole
    action and claim. Collapse both onto the same key as uncertain_outward, even after a rerun.
    """
    keys = {entry.key for entry in entries}
    keys.update(
        f"countersign:{ref}"
        for ref in countersign.unresolved_claims().values_list(
            "instance__public_id", flat=True
        )
    )
    report = {"items": 0, "reflected": 0, "target_missing": 0}
    for key in sorted(keys):
        try:
            ref = uuid.UUID(key.removeprefix("countersign:"))
        except ValueError:
            ref = None
        instance = (
            AgreementInstance.objects.select_related("application")
            .filter(public_id=ref)
            .first()
        )
        if instance is None:
            report["target_missing"] += 1
        elif (
            instance.signing_status == "signing_complete_verified"
            or instance.countersign_claims.filter(
                state__in=(countersign.State.SIGNED, countersign.State.HANDED_OFF)
            ).exists()
        ):
            report["reflected"] += 1
            continue
        if opener(
            countersign.RESTORED,
            countersign._key(instance) if instance else key,
            application=instance.application if instance else None,
        ):
            report["items"] += 1
    return report


def _direct_envelope(instance):
    """Return whether a case needs review and any gap that independently prevents lifting the hold."""
    binding = provider.legacy_binding(instance.envelope_id)
    if instance.external_key.startswith("ag_"):
        owned = not binding and KEY.fullmatch(instance.external_key)
    else:
        owned = countersign.owned(instance)
    if not owned:
        return True, "incomplete:envelope_ownership"
    try:
        env = provider.read(instance.envelope_id)
    except provider.ProviderError as exc:
        if exc.status == 404:
            # The lookup was bound to the correct account and instrument.
            return True, ""
        raise
    if not completion.read_identity(instance, env):
        return True, "incomplete:envelope_identity"
    if env.status not in provider.STATUSES:
        return True, "incomplete:envelope_status"
    if (
        not env.recipients
        or not completion.facts(instance, env.status, env.recipients, identity=True)[
            "recipients_match"
        ]
    ):
        return True, "incomplete:envelope_recipients"
    moved = (
        env.status in MOVED
        and instance.signing_status not in MOVED[env.status]
        and not (
            env.status == "CANCELLED" and instance.issue_status.startswith("cancel")
        )
    )
    return moved, ""


def read_envelopes(since, opener) -> dict:
    instances = list(
        AgreementInstance.objects.select_related("application", "template_version")
        .exclude(issue_status__in=NOT_LIVE)
        .filter(replaced_at__isnull=True)
    )
    if not provider.configured():
        # Nothing can be read here: fine only where agreements were never in use (no template, no instance).
        used = (
            bool(instances)
            or AgreementTemplateVersion.objects.exists()
            or AgreementInstance.objects.exists()
        )
        return {
            "status": "not_configured" if used else "ok",
            "checked": 0,
            "items": 0,
            "unknown": 0,
            "unknown_envelopes": [],
        }
    items, instance_gap = 0, ""
    case_envelope_ids = set()
    floor = since or timezone.now() - timedelta(days=30)
    for checked, instance in enumerate(instances):
        try:
            if instance.envelope_id:
                moved, gap = _direct_envelope(instance)
                review_ids = [instance.envelope_id] if moved else []
            else:
                found, complete = handlers.search(
                    instance, instance.external_key, floor
                )
                review_ids = sorted({env.id for env in found})
                gap = "" if complete else "incomplete:instance_listing"
                case_envelope_ids.update(review_ids)
            if gap and not instance_gap:
                instance_gap = gap
        except provider.ProviderError as exc:
            return {
                "status": f"unreachable:{exc.code}",
                "checked": checked,
                "items": items,
                "unknown": 0,
                "unknown_envelopes": [],
            }
        for envelope_id in review_ids:
            key = f"agreement:{instance.public_id}"
            details = {
                "instance": str(instance.public_id),
                "had_envelope": bool(instance.envelope_id),
            }
            if not instance.envelope_id:
                # A creation key can produce siblings. A previous disposition may clear only this concrete object.
                key = f"{key}:{envelope_id}"
                details["envelope_id"] = envelope_id
            with transaction.atomic():
                if opener(ITEM_ENVELOPE, key, application=instance.application):
                    event(
                        instance.application,
                        "restore_effect_envelope",
                        details,
                        actor_ref=ACTOR,
                    )
                    items += 1
    try:
        unknown, status = _unknown_envelopes(since, case_envelope_ids)
    except provider.ProviderError as exc:
        return {
            "status": f"unreachable:{exc.code}",
            "checked": len(instances),
            "items": items,
            "unknown": 0,
            "unknown_envelopes": [],
        }
    for env in unknown:
        application = _signer_application(env)
        with transaction.atomic():
            if opener(
                ITEM_ENVELOPE, f"unknown_envelope:{env.id}", application=application
            ):
                if application is not None:
                    event(
                        application,
                        "restore_effect_unknown_envelope",
                        {"envelope_id": env.id},
                        actor_ref=ACTOR,
                    )
                items += 1
    return {
        "status": instance_gap or status,
        "checked": len(instances),
        "items": items,
        "unknown": len(unknown),
        "unknown_envelopes": sorted(env.id for env in unknown),
    }


def _unknown_envelopes(since, case_envelope_ids) -> tuple[list, str]:
    """Catalyst-keyed envelopes created since an hour before the backup's start that no restored row names, and the
    listing's status: "ok" only when it provably reached the floor or its end."""
    floor = (since or (timezone.now() - timedelta(days=30))) - timedelta(hours=1)
    ids = set(
        AgreementInstance.objects.exclude(envelope_id="").values_list(
            "envelope_id", flat=True
        )
    ) | set(
        EnvelopeAttempt.objects.exclude(envelope_id="").values_list(
            "envelope_id", flat=True
        )
    )
    ids.update(case_envelope_ids)
    unknown, last = [], None
    for page in range(1, settings.CATALYST_AGREEMENT_LIST_PAGES + 1):
        batch, reached = provider.find_recent(page), False
        for env in batch:
            created = handlers._created_at(env.created_at)
            if created is not None:
                if last is not None and created > last:
                    return (
                        unknown,
                        "incomplete:listing_order",
                    )  # not newest first: the floor proves nothing
                last = created
                if created < floor:
                    reached = True
                    continue
            # An unreadable creation time counts as recent: an envelope is never dismissed for want of a date.
            if (
                env.type == "DOCUMENT"
                and KEY.fullmatch(env.external_id or "")
                and env.id not in ids
            ):
                unknown.append(env)
                ids.add(env.id)  # a repeated listing observation is one provider object
        if reached or len(batch) < settings.CATALYST_AGREEMENT_LIST_PAGE_SIZE:
            return (
                unknown,
                "ok",
            )  # past the floor (the order held), or a short page: the listing has ended
    return unknown, "incomplete:listing_limit"


def _signer_application(env):
    """The application whose verified address is one of the envelope's recipients, when exactly one matches."""
    from applications.models import Application
    from correspondence.messages import verified_address

    emails = {r.email.lower() for r in env.recipients if r.email}
    if not emails:
        return None
    found = [
        a
        for a in Application.objects.filter(contact_verified_at__isnull=False).order_by(
            "id"
        )
        if (verified_address(a) or "").lower() in emails
    ]
    return found[0] if len(found) == 1 else None
