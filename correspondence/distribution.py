"""One purpose, one V2 case selection, one reviewed message. This module sends nothing.

All addresses originate in V2. An independent current review can only narrow
the result. Files and digests are private. See document 039 for the ceremony.
"""

import hashlib
import os
import re
import time
from collections import Counter
from pathlib import Path
from uuid import UUID

from django.db import connection, transaction

from agreements.completion import stopped
from applications.identity import email_key, collision_key
from applications.models import Application, Stage, MemberAgreementOnFile
from firstgen.importer import restore_hold_active
from firstgen.mailboxes import confirmed_current_owner, current_request
from workflow import (
    onboarding_guard,
    onboarding_receipts as receipts,
    onboarding_sources as sources,
)
from workflow.models import AutomationPause

from .messages import verified_address
from .models import AddressRetention
from .ownership import contact_claims
from .staff_items import holding_items, identity_held, hard_bounce_open

ROOT = Path("/run/catalyst/distribution")
CLAIMS = Path("/var/lib/catalyst/distribution-claims")
LIFE = 300


def address_digest(address):
    """Bind the evidence for every contact. Only the selected address needs SMTP support."""
    return hashlib.sha256(email_key(address).encode()).hexdigest()


def delivery_key(address):
    """Expand known provider equivalences for collision checks only, never identity matching."""
    # Historical addresses may be valid for intake but outside the operator
    # transport's supported subset. Only apply that restriction to destinations.
    return hashlib.sha256(collision_key(address).encode()).hexdigest()


def _box(reservation):
    return f"{reservation.local_part}@{reservation.domain}"


def _membership(app):
    # Attachment can append coverage and an event without saving the dossier.
    # Pin the append-only revisions as well as Application.updated_at.
    coverage = (
        MemberAgreementOnFile.objects.filter(
            email_key=app.email_key, superseded_at__isnull=True
        )
        .order_by("pk")
        .values_list("pk", "covers", "completion_verified")
    )
    adoptions = (
        app.events.filter(kind="adopted_existing_member")
        .order_by("pk")
        .values_list("pk", "data__scope_sha256")
    )
    return receipts.digest([list(coverage), list(adoptions)])


def _local(app, claims, aliases, attachment):
    if (
        identity_held(app)
        or app.address_changes.filter(state__in=("pending", "conflict")).exists()
        or AddressRetention.objects.filter(
            application=app, state__in=("pending", "conflict")
        ).exists()
    ):
        return "identity_unresolved"
    if any(claims[collision_key(value)] != {app.pk} for value in aliases):
        return "overlapping_claims"
    if app.stage != Stage.ACTIVE:
        return "not_current"
    if (
        AutomationPause.objects.filter(
            subject_type="application", subject_id=app.public_ref
        ).exists()
        or stopped(app)
        or hard_bounce_open(app)
        or holding_items(app).exists()
        or app.withdrawals.exclude(state__in=("expired", "superseded")).exists()
    ):
        return "protected"
    contact = verified_address(app)
    if not contact:
        return "identity_unresolved"
    reservations = list(app.reservations.filter(released_at__isnull=True)[:2])
    if len(reservations) != 1:
        return "ownership_unresolved"
    box = reservations[0]
    request = current_request(box)
    if (
        not request
        or not confirmed_current_owner(request, attachment=attachment)
        or app.provisioning_requests.exclude(pk=request.pk)
        .filter(status="active")
        .exists()
    ):
        return "ownership_unresolved"
    if any(
        claims[collision_key(value)] != {app.pk}
        for value in (app.email_key, contact, _box(box))
    ):
        return "overlapping_claims"
    return contact, box, request


def review_binding(evidence, ref):
    """The custodian binds each underlying permission record to this exact use and search window."""
    item = evidence["reviews"][ref]
    return receipts.digest(
        [
            evidence["plan"],
            ref,
            evidence["observed_at"],
            evidence["expires_at"],
            {key: value for key, value in item.items() if key != "binding"},
        ]
    )


def _validate(plan, evidence, now):
    require = sources.require
    require(
        isinstance(plan, dict)
        and set(plan) == {"purpose", "message", "channel", "cases", "expected"}
    )
    require(
        re.fullmatch("[a-z][a-z0-9_-]{1,63}", plan["purpose"])
        and sources.hex_digest(plan["message"])
    )
    require(plan["channel"] in ("company", "personal"))
    cases = plan["cases"]
    require(
        isinstance(cases, list)
        and 0 < len(cases) <= 4096
        and len(cases) == len(set(cases))
    )
    require(all(isinstance(k, str) and str(UUID(k)) == k for k in cases))
    require(type(plan["expected"]) is int and 0 < plan["expected"] <= len(cases))
    require(
        isinstance(evidence, dict)
        and set(evidence)
        == {
            "plan",
            "proof",
            "observed_at",
            "expires_at",
            "complete",
            "reviews",
            "routes",
            "suppressed",
            "counts",
        }
    )
    require(
        evidence["plan"] == receipts.digest(plan)
        and sources.hex_digest(evidence["proof"])
    )
    start, end = evidence["observed_at"], evidence["expires_at"]
    require(
        type(start) is int and type(end) is int and start <= now < end <= start + LIFE
    )
    require(evidence["complete"] is True)
    require(
        receipts.digest(evidence["counts"])
        == receipts.digest(
            {key: len(evidence[key]) for key in ("reviews", "routes", "suppressed")}
        )
    )
    require(
        isinstance(evidence["reviews"], dict) and set(evidence["reviews"]) == set(cases)
    )
    for ref, item in evidence["reviews"].items():
        require(
            isinstance(item, dict)
            and set(item) - {"attachment"}
            == {
                "person",
                "contact",
                "account",
                "proof",
                "standing",
                "ownership",
                "account_state",
                "permission",
                "binding",
            }
        )
        require(
            sources.hex_digest(item["proof"])
            and ("attachment" not in item or sources.hex_digest(item["attachment"]))
            and item["binding"] == review_binding(evidence, ref)
        )
        for key in ("person", "contact", "account"):
            require(item[key] is None or sources.hex_digest(item[key]))
        require(item["standing"] in ("current", "ended", "unknown"))
        require(item["ownership"] in ("exclusive", "shared", "service", "unknown"))
        require(item["account_state"] in ("active", "suspended", "closed", "unknown"))
        require(item["permission"] in ("allowed", "denied", "unknown"))
    require(
        isinstance(evidence["suppressed"], list)
        and all(sources.hex_digest(k) for k in evidence["suppressed"])
    )
    require(isinstance(evidence["routes"], list))
    for route in evidence["routes"]:
        require(
            isinstance(route, list)
            and len(route) == 2
            and all(sources.hex_digest(k) for k in route)
        )


def evaluate(plan, evidence, now):
    """A new read on preview and on every claim. Never reduce an ambiguous audience silently."""
    _validate(plan, evidence, now)
    if restore_hold_active() or onboarding_guard.hold_active():
        raise ValueError("held")
    cases = plan["cases"]
    apps = {
        str(a.public_ref): a for a in Application.objects.filter(public_ref__in=cases)
    }
    claims, contacts = contact_claims()
    reviews = evidence["reviews"]
    people = Counter(item["person"] for item in reviews.values() if item["person"])
    # Do not traverse a forward to select its endpoint. Quarantine both ends of every route,
    # including intermediate vertices and cycles. Only direct, exclusive addresses qualify.
    routed = {d for pair in evidence["routes"] for d in pair}
    suppressed = set(evidence["suppressed"])
    selected, excluded = {}, {}
    for ref in sorted(cases):
        app = apps.get(ref)
        row = reviews[ref]
        aliases = contacts[app.pk] if app else set()
        facts = (
            _local(app, claims, aliases, row.get("attachment"))
            if app
            else "identity_unresolved"
        )
        person = row["person"]
        if not person or row["standing"] == "unknown" or row["ownership"] == "unknown":
            excluded[ref] = "identity_unresolved"
        elif people[person] > 1:
            excluded[ref] = "duplicate_person"
        elif isinstance(facts, str):
            excluded[ref] = facts
        else:
            contact, box, request = facts
            contacts_by_channel = {"company": _box(box), "personal": contact}
            addresses = {k: address_digest(v) for k, v in contacts_by_channel.items()}
            keys = {
                person,
                *addresses.values(),
                address_digest(app.email_key),
                delivery_key(contact),
                *(delivery_key(k) for k in aliases),
                *(hashlib.sha256(k.encode()).hexdigest() for k in aliases),
            }
            if (
                addresses["company"] != row["account"]
                or addresses["personal"] != row["contact"]
            ):
                excluded[ref] = "ownership_unresolved"
            elif row["standing"] != "current":
                excluded[ref] = "not_current"
            elif row["ownership"] != "exclusive":
                excluded[ref] = "non_personal"
            elif row["account_state"] == "unknown":
                excluded[ref] = "ownership_unresolved"
            elif row["account_state"] != "active":
                excluded[ref] = "inactive_account"
            elif keys & routed:
                excluded[ref] = "routing_review"
            elif keys & suppressed:
                excluded[ref] = "suppressed"
            elif row["permission"] != "allowed":
                excluded[ref] = "no_permission"
            elif not re.fullmatch(
                r"[a-z0-9._+%-]+@[a-z0-9.-]+",
                email_key(contacts_by_channel[plan["channel"]]),
            ):
                excluded[ref] = "unsupported_destination"
            else:
                selected[ref] = {
                    "person": person,
                    "membership": _membership(app),
                    "claims": receipts.digest(sorted(aliases)),
                    "destination": addresses[plan["channel"]],
                    "reservation": str(box.public_id),
                    "request": str(request.public_id),
                    "verified": app.contact_verified_at.isoformat(),
                    "updated": app.updated_at.isoformat(),
                }
    destinations = Counter(row["destination"] for row in selected.values())
    for ref, row in list(selected.items()):
        if destinations[row["destination"]] != 1:
            excluded[ref] = "duplicate_destination"
            del selected[ref]
    unresolved = {
        "identity_unresolved",
        "ownership_unresolved",
        "overlapping_claims",
        "duplicate_person",
        "duplicate_destination",
        "routing_review",
    }
    hold = (
        bool(unresolved.intersection(excluded.values()))
        or len(selected) != plan["expected"]
    )
    summary = {
        "plan": receipts.digest(plan),
        "purpose": plan["purpose"],
        "channel": plan["channel"],
        "expected": plan["expected"],
        "considered": len(cases),
        "eligible": len(selected),
        "distinct_people": len(people),
        "hold": hold,
        "reasons": dict(sorted(Counter(excluded.values()).items())),
        "exclusions": {
            receipts.digest(ref): reason for ref, reason in excluded.items()
        },
        "audience": receipts.digest([plan, evidence, selected, excluded]),
    }
    return summary, selected


def _read(directory, name, uid):
    return sources._json(sources.read_protected(ROOT / directory, name, 4194304, uid))


def _reserve(plan, destination, until):
    """Consume once before SMTP, including on timeout. A restore requires re-review."""
    name = receipts.digest([plan, destination])
    with receipts.open_directory(CLAIMS, uid=os.geteuid()) as directory:
        fd = os.open(
            name,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
            0o600,
            dir_fd=directory,
        )
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(directory)
    sources.require(time.time() < until)


def _snapshot(plan, evidence):
    with transaction.atomic(durable=True):
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return evaluate(plan, evidence, time.time())


def run(key, request=None):
    """Use fixed protected inputs. Clients cannot supply a review, audience, permission or approval."""
    require = sources.require
    require(sources.hex_digest(key))
    owner = receipts.RUNTIME_OWNER
    config = _read("", "config.json", owner)
    uid = config["evidence_uid"]
    require(
        type(uid) is int
        and uid > 0
        and uid not in (owner, os.geteuid())
        and os.geteuid() != owner
    )
    filename = key + ".json"
    plan = _read("plans", filename, owner)
    require(receipts.digest(plan) == key)
    evidence = _read("evidence", filename, uid)
    summary, selected = _snapshot(plan, evidence)
    if request is None:
        return summary
    require(not summary["hold"] and config["commissioned"] is True)
    require(
        set(request) == {"plan", "message", "destination", "nonce"}
        and all(sources.hex_digest(v) for v in request.values())
    )
    require(request["message"] == plan["message"] and request["plan"] == key)
    require(
        sum(r["destination"] == request["destination"] for r in selected.values()) == 1
    )
    decision = _read("approvals", filename, owner)
    require(
        isinstance(decision, dict)
        and set(decision) == {"audience", "authority", "approved_at", "expires_at"}
    )
    require(
        decision["audience"] == summary["audience"]
        and sources.hex_digest(decision["authority"])
    )
    start, end = decision["approved_at"], decision["expires_at"]
    now = time.time()
    require(
        type(start) is int
        and type(end) is int
        and evidence["observed_at"] <= start <= now < end <= evidence["expires_at"]
    )
    require(
        not onboarding_guard.hold_active()
        and _read("evidence", filename, uid) == evidence
    )
    until = min(end, int(now) + 10)
    _reserve(key, request["destination"], until)
    # Fail closed if anything moves while acquiring the durable single-use claim.
    # Even an uncertain claim remains spent, pending private delivery reconciliation.
    require(_snapshot(plan, evidence)[0] == summary)
    for directory, name, expected, reader in (
        ("", "config.json", config, owner),
        ("plans", filename, plan, owner),
        ("approvals", filename, decision, owner),
        ("evidence", filename, evidence, uid),
    ):
        require(
            receipts.digest(_read(directory, name, reader)) == receipts.digest(expected)
        )
    require(not onboarding_guard.hold_active() and not restore_hold_active())
    remaining = int((until - time.time()) * 1000)
    require(remaining > 0)
    return {"permit": request["nonce"], "until": until, "remaining_ms": remaining}
