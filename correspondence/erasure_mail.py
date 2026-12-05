"""Inventory a captured identity, then execute only a separately reviewed mailbox UID.

The retention login captures a request-bound address tag before local erasure. The owner login approves
the contents of one inventory item. The worker can read both records but cannot issue either decision.
Older subject-only deletion actions remain visible and refuse without contacting the provider.
"""

import hashlib
import hmac
import json
import re
from email import policy
from email.parser import BytesHeaderParser

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q

from applications.identity import email_key
from applications.models import Application, ApplicationEvent
from config.backup import RESTORE_HOLD
from workflow import journal, ledger
from workflow.models import AutomationPause, PendingAction

from .imap import NETWORK_ERRORS, MailboxClient, MailboxError, classify
from .models import (
    InboundMessageLocation,
    MailErasureDecision,
    MailErasureScope,
    OutboundMessage,
    StaffItem,
)

KIND = "erase_mail_copies"
SUBJECT_TYPE = "erasure"
INVENTORY = "mail_erasure_inventory"
PAGE = 50
UID_WINDOW = 256
MAX_BYTES = 2 * 1024 * 1024
HEX = re.compile("[0-9a-f]{64}")
CODE = re.compile("[a-z0-9_.:-]{3,64}")


class Refused(ValueError):
    """Safe fixed reason code."""


def _digest(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def address_tag(subject, request, address):
    return hmac.new(
        settings.SECRET_KEY.encode(),
        f"mail-erasure-v1\n{subject}\n{request}\n{email_key(address)}".encode(),
        hashlib.sha256,
    ).hexdigest()


def capture(conn, subject_ref, request_id, addresses):
    """Called inside the retention transaction with independently established pre-erasure identities."""
    if not HEX.fullmatch(request_id):
        raise Refused("request_invalid")
    if conn.execute(
        "SELECT EXISTS(SELECT 1 FROM public.correspondence_mailerasurescope WHERE subject_ref=%s AND request_ref=%s AND address_tag IS NULL)",
        [subject_ref, request_id],
    ).fetchone()[0]:
        return
    for address in addresses:
        conn.execute(
            "INSERT INTO public.correspondence_mailerasurescope(subject_ref, request_ref, address_tag)"
            " VALUES (%s,%s,%s) ON CONFLICT (subject_ref, request_ref, address_tag) DO NOTHING",
            [subject_ref, request_id, address_tag(subject_ref, request_id, address)],
        )


def _application(subject):
    app = Application.objects.filter(
        public_ref=subject, email_key=f"erased:{subject}"
    ).first()
    if app is None:
        raise Refused("not_erased")
    return app


def _request_entries(subject, request, *, fresh, folder=None):
    entries = journal.read()
    key = f"erasure:{subject}"
    anchor = next(
        (
            e
            for e in entries
            if e.hash == request and e.kind == "erasure_intent" and e.key == key
        ),
        None,
    )
    if not anchor or anchor.data.get("scope_version") != 1:
        raise Refused("request_journal_missing")
    if folder and "mail_" + folder not in anchor.data.get("handoffs", []):
        raise Refused("folder_outside_request")
    if fresh and (
        any(e.kind == "restore" and e.seq > anchor.seq for e in entries)
        or AutomationPause.objects.filter(
            subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]
        ).exists()
    ):
        raise Refused("restored_authority_needs_reconciliation")
    for entry in entries:
        if entry.seq <= anchor.seq or entry.key != key:
            continue
        if entry.kind == "erasure_intent":
            break
        if (
            entry.kind == "erasure_complete"
            and entry.data.get("subject") == anchor.data.get("subject")
            and entry.data.get("status") in ("erased", "already_erased")
        ):
            return entries
    raise Refused("local_completion_missing")


def scope_for(subject, request, address):
    _application(subject)
    if not HEX.fullmatch(request or ""):
        raise Refused("request_scope_missing")
    _request_entries(subject, request, fresh=True)
    scope = MailErasureScope.objects.filter(
        subject_ref=subject,
        request_ref=request,
        address_tag=address_tag(subject, request, address),
    ).first()
    if scope is None:
        raise Refused("address_outside_subject_scope")
    return scope


def _queue(scope, key, ref):
    return PendingAction.objects.get_or_create(
        idempotency_key=f"{KIND}:{key}",
        defaults={
            "kind": KIND,
            "subject_type": SUBJECT_TYPE,
            "subject_id": scope.subject_ref,
            "input_ref": ref,
        },
    )[0]


def inventory(scope, folder, after=0, previous=0, scan_ref="initial"):
    if (
        folder not in ("inbox", "sent")
        or after < 0
        or bool(after) != bool(previous)
        or not re.fullmatch(r"[a-z0-9_-]{1,32}", scan_ref or "")
    ):
        raise Refused("inventory_page_invalid")
    ref = f"inventory:{scope.pk}:{folder}:{after}:{previous}:{scan_ref}"
    return _queue(scope, ref, ref)


def reconcile(scope, decision_id, scan_ref):
    if (
        not re.fullmatch(r"[a-z0-9_-]{1,32}", scan_ref or "")
        or not MailErasureDecision.objects.filter(
            pk=decision_id, scope=scope, decision="approve"
        ).exists()
    ):
        raise Refused("approval_missing")
    return _queue(
        scope, f"reconcile:{decision_id}:{scan_ref}", f"reconcile:{decision_id}"
    )


def _folder(which):
    return (
        settings.CATALYST_MAIL_COLLECT_FOLDER
        if which == "inbox"
        else settings.CATALYST_MAIL_SENT_FOLDER
    )


def _mailbox(folder):
    return _digest(
        settings.CATALYST_MAIL_MAILBOX_REF,
        settings.CATALYST_MAIL_HOST,
        settings.CATALYST_MAIL_IMAP_PORT,
        settings.CATALYST_MAIL_USER,
        folder,
    )


def _hold(scope, app):
    if MailErasureDecision.objects.filter(
        scope__subject_ref=scope.subject_ref, decision="hold"
    ).exists():
        return True
    if (
        StaffItem.objects.filter(application=app)
        .filter(
            Q(reason_code__icontains="legal")
            | Q(reason_code__icontains="privacy")
            | Q(reason_code__icontains="security")
            | Q(reason_code__icontains="fraud")
            | Q(reason_code__icontains="identity")
        )
        .exists()
    ):
        return True
    return (
        app.stage == "on_hold"
        or AutomationPause.objects.filter(
            Q(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1])
            | Q(subject_type="application", subject_id=app.public_ref)
        ).exists()
        or StaffItem.objects.filter(application=app, status="open").exists()
    )


def _binding(scope, page, item):
    return _digest(
        scope.request_ref,
        str(scope.subject_ref),
        scope.address_tag,
        page["folder"],
        page["mailbox"],
        page["generation"],
        item["uid"],
        item["sha256"],
    )


def _decision_receipt(decision, *, allow_retired=False):
    event = decision.inventory
    if (
        not event
        or event.kind != INVENTORY
        or event.application.public_ref != decision.scope.subject_ref
    ):
        raise Refused("inventory_mismatch")
    page = event.data
    if page.get("scope") != decision.scope_id:
        raise Refused("scope_mismatch")
    item = next(
        (i for i in page.get("items", []) if i.get("uid") == decision.uid), None
    )
    if (
        not item
        or item.get("state") != "eligible"
        or item.get("binding") != decision.binding
        or not (allow_retired and not decision.scope.address_tag)
        and _binding(decision.scope, page, item) != decision.binding
    ):
        raise Refused("inventory_item_not_approved")
    return page, item


@transaction.atomic
def decide(scope, decision, ref, *, event=None, uid=0, binding="", review=None):
    evidence_digest = ""
    if not CODE.fullmatch(ref or ""):
        raise Refused("case_specific_authority_required")
    with connection.cursor() as c:
        c.execute(
            "SELECT session_user,pg_has_role(session_user,%s,'MEMBER')",
            [settings.CATALYST_DB_ROLES["owner"]],
        )
        actor, owner = c.fetchone()
    if not owner:
        raise Refused("owner_login_required")
    app = Application.objects.select_for_update().get(public_ref=scope.subject_ref)
    if decision == "approve":
        _request_entries(scope.subject_ref, scope.request_ref, fresh=True)
        if (
            not scope.address_tag
            or not MailErasureScope.objects.filter(
                pk=scope.pk, address_tag=scope.address_tag
            ).exists()
        ):
            raise Refused("scope_retired")
        if _hold(scope, app):
            raise Refused("subject_held")
        if not HEX.fullmatch(binding) or uid <= 0:
            raise Refused("reviewed_inventory_binding_required")
        expected = {
            "subject": str(scope.subject_ref),
            "request": scope.request_ref,
            "inventory": event.pk if event else None,
            "uid": uid,
            "binding": binding,
            "authority_ref": ref,
            "whole_message_reviewed": True,
            "single_subject_confirmed": True,
            "third_party_or_shared_interests": "none",
            "agreement_security_and_privacy_evidence": "cleared",
            "retention_and_legal_holds": "cleared",
        }
        if not isinstance(review, dict) or json.dumps(
            review, sort_keys=True
        ) != json.dumps(expected, sort_keys=True):
            raise Refused("case_specific_review_incomplete")
        evidence_digest = hashlib.sha256(
            json.dumps(review, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    elif decision in ("hold", "retire"):
        binding = _digest(str(scope.subject_ref), "hold")
    else:
        raise Refused("decision_invalid")
    row = MailErasureDecision(
        scope=scope,
        inventory=event,
        uid=uid,
        decision=decision,
        binding=binding,
        approval_ref=ref,
        actor=actor,
        evidence_sha256=evidence_digest,
    )
    if decision == "approve":
        _decision_receipt(row)
    row, _ = MailErasureDecision.objects.get_or_create(
        scope=scope,
        decision=decision,
        binding=binding,
        defaults={
            "inventory": event,
            "uid": uid,
            "approval_ref": ref,
            "actor": actor,
            "evidence_sha256": evidence_digest,
        },
    )
    if decision == "approve":
        return _queue(scope, binding, f"decision:{row.pk}")
    if decision == "retire":
        MailErasureScope.objects.filter(pk=scope.pk).update(address_tag=None)
    return row


def _parties(scope, headers, which):
    parties = {}
    ambiguous = False
    for name in ("From", "To", "Sender", "Reply-To", "Cc", "Bcc"):
        fields = headers.get_all(name, [])
        if len(fields) > 1:
            ambiguous = True
        try:
            parties[name] = [
                email_key(a.addr_spec) for f in fields for a in f.addresses
            ]
            ambiguous |= any(f.defects for f in fields)
        except AttributeError, ValueError:
            ambiguous = True
            parties[name] = []

    def belongs(addr):
        return hmac.compare_digest(
            address_tag(scope.subject_ref, scope.request_ref, addr), scope.address_tag
        )

    all_addresses = [a for entries in parties.values() for a in entries]
    if not any(belongs(a) for a in all_addresses):
        return "unrelated"
    try:
        ours = email_key(settings.DEFAULT_FROM_EMAIL)
    except ValueError:
        return "unknown_mailbox"
    if (
        ambiguous
        or headers.defects
        or any(k.lower().startswith(("resent-", "list-")) for k in headers)
    ):
        return "ambiguous"
    if any(not belongs(a) and a != ours for a in all_addresses):
        return "shared"
    if (
        len(parties["From"]) != 1
        or len(parties["To"]) != 1
        or parties["Cc"]
        or parties["Bcc"]
    ):
        return "shared"
    inbound = which == "inbox"
    if not (
        belongs(parties["From" if inbound else "To"][0])
        and parties["To" if inbound else "From"] == [ours]
    ):
        return "ambiguous"
    if headers.get_content_type() != "text/plain" or headers.get("Content-Disposition"):
        return "protected_content"
    return "candidate"


def _item(client, scope, app, page, uid):
    which = page["folder"]
    size, _ = client.meta(uid)
    if size > MAX_BYTES:
        return {"uid": uid, "state": "size_needs_review"}
    headers = BytesHeaderParser(policy=policy.default).parsebytes(
        client.fetch_headers(uid)
    )
    state = _parties(scope, headers, which)
    item = {"uid": uid, "state": state}
    if state != "candidate":
        return item
    raw = client.fetch(uid)
    if len(raw) != size:
        raise Refused("incomplete_fetch")
    fingerprint = hashlib.sha256(raw).hexdigest()
    if which == "inbox":
        sources = InboundMessageLocation.objects.filter(
            mailbox_ref=settings.CATALYST_MAIL_MAILBOX_REF,
            folder=_folder(which),
            uidvalidity=page["generation"],
            uid=uid,
            message__original_sha256=fingerprint,
        ).select_related("message")
        loc = sources.first()
        if loc and loc.message.application_id != app.pk:
            return dict(item, state="other_or_unassociated")
        eligible = (
            loc
            and loc.matched_by in ("new", "digest")
            and loc.message.trust_decision == "trusted"
            and loc.message.classification == "human"
            and not loc.message.exception_reason
        )
    else:
        from .sent_reader import record_from_bytes

        evidence = record_from_bytes(raw)
        rows = OutboundMessage.objects.filter(
            rendered_sha256=evidence.content_sha256, message_id=evidence.message_id
        )
        if rows.exclude(application=app).exists():
            return dict(item, state="other_subject")
        eligible = rows.filter(
            application=app,
            approved_message__kind__in=("question", "reminder", "agent_answer"),
            status="accepted_by_server",
            filed_copy_state="filed",
        ).exists()
    if not eligible:
        return dict(item, state="source_unproved")
    if _hold(scope, app):
        return dict(item, state="held")
    return dict(item, state="eligible", sha256=fingerprint)


class EraseMailCopies:
    kind = KIND
    redeliverable = False
    automated = False

    def lock_subject(self, claim):
        Application.objects.select_for_update().filter(
            public_ref=claim.subject_id
        ).first()

    def record(self, claim, kind, data):
        pass

    def run(self, claim):
        try:
            app = _application(claim.subject_id)
            parts = claim.input_ref.split(":")
            if (
                len(parts) == 6
                and parts[0] == "inventory"
                and parts[1].isdigit()
                and parts[2] in ("inbox", "sent")
                and parts[3].isdigit()
                and parts[4].isdigit()
                and re.fullmatch(r"[a-z0-9_-]{1,32}", parts[5])
            ):
                scope = MailErasureScope.objects.filter(
                    pk=int(parts[1]), subject_ref=app.public_ref
                ).first()
                if scope is None or not scope.address_tag:
                    raise Refused("scope_missing")
                self.scan(
                    claim, app, scope, parts[2], int(parts[3]), int(parts[4]), parts[5]
                )
            elif (
                len(parts) == 2
                and parts[0] in ("decision", "reconcile")
                and parts[1].isdigit()
            ):
                row = (
                    MailErasureDecision.objects.select_related(
                        "scope", "inventory__application"
                    )
                    .filter(
                        pk=int(parts[1]),
                        decision="approve",
                        scope__subject_ref=app.public_ref,
                    )
                    .first()
                )
                if row is None:
                    raise Refused("approval_missing")
                self.execute(claim, app, row, reconcile_only=parts[0] == "reconcile")
            else:
                raise Refused("historical_scope_requires_review")
        except Refused as exc:
            ledger.finish(claim, self, status="held", error=str(exc))
        except (MailboxError, *NETWORK_ERRORS) as exc:
            ledger.fail_or_retry(claim, self, f"mailbox:{classify(exc).code}")
        except journal.JournalError:
            ledger.finish(claim, self, status="held", error="journal_unavailable")

    def scan(self, claim, app, scope, which, after, previous, scan_ref):
        _request_entries(scope.subject_ref, scope.request_ref, fresh=True, folder=which)
        folder = _folder(which)
        if not folder:
            raise Refused("folder_unconfigured")
        with MailboxClient(
            timeout=settings.CATALYST_MAIL_SEND_DEADLINE_SECONDS
        ) as client:
            generation, upper = client.examine(folder)
            if after or previous:
                last = ApplicationEvent.objects.filter(
                    application=app, kind=INVENTORY, pk=previous
                ).first()
                if (
                    not last
                    or last.data.get("scope") != scope.pk
                    or last.data.get("folder") != which
                    or last.data.get("scan") != scan_ref
                    or last.data.get("next_after") != after
                    or last.data.get("generation") != generation
                    or last.data.get("mailbox") != _mailbox(folder)
                ):
                    raise Refused("inventory_continuation_invalid")
                upper = last.data["uidnext"]
            page = {
                "scan": scan_ref,
                "uidnext": upper,
                "scope": scope.pk,
                "folder": which,
                "mailbox": _mailbox(folder),
                "generation": generation,
                "items": [],
            }
            last = min(after + UID_WINDOW, upper - 1)
            uids = client.uids_between(after + 1, last)
            for uid in uids[:PAGE]:
                item = _item(client, scope, app, page, uid)
                if item["state"] != "unrelated":
                    if item["state"] == "eligible":
                        item["binding"] = _binding(scope, page, item)
                    page["items"].append(item)
            page["next_after"] = (
                uids[PAGE - 1]
                if len(uids) > PAGE
                else (last if last < upper - 1 else None)
            )

        def record_page():
            # The in-flight EXAMINE may already have read bytes. Do not publish a new
            # identity linkage if purpose ended or a restore intervened during that read.
            if not MailErasureScope.objects.filter(
                pk=scope.pk, address_tag=scope.address_tag
            ).exists():
                raise Refused("scope_retired")
            _request_entries(
                scope.subject_ref, scope.request_ref, fresh=True, folder=which
            )
            ApplicationEvent.objects.create(
                application=app,
                kind=INVENTORY,
                actor_type="system",
                data={**page, "action": claim.id},
            )

        ledger.finish(
            claim, self, status="done", error="inventory_recorded", write=record_page
        )

    def execute(self, claim, app, row, *, reconcile_only=False):
        if (
            not reconcile_only
            and not PendingAction.objects.filter(
                pk=claim.id, idempotency_key=f"{KIND}:{row.binding}"
            ).exists()
        ):
            raise Refused("action_scope_mismatch")
        if not reconcile_only and not row.scope.address_tag:
            raise Refused("scope_retired")
        page, item = _decision_receipt(row, allow_retired=reconcile_only)
        folder = _folder(page["folder"])
        if not folder or page["mailbox"] != _mailbox(folder):
            raise Refused("mailbox_changed")
        key = f"mail_erasure:{row.binding}"
        # Before any external mutation, the independently durable journal must still contain the exact
        # request anchor captured by the retention login, even after a database restore.
        entries = _request_entries(
            row.scope.subject_ref,
            row.scope.request_ref,
            fresh=not reconcile_only,
            folder=page["folder"],
        )
        phases = [
            e.data.get("phase")
            for e in entries
            if e.kind == "mail_erasure_effect" and e.key == key
        ]
        if "completed" in phases:
            ledger.finish(claim, self, status="done", error="verified_uid_absent")
            return
        if phases:
            with MailboxClient(
                timeout=settings.CATALYST_MAIL_SEND_DEADLINE_SECONDS
            ) as client:
                generation, _ = client.examine(folder)
                if generation != page["generation"]:
                    raise Refused("folder_generation_changed")
                if client.contains_uid(row.uid):
                    ledger.finish(
                        claim,
                        self,
                        status="uncertain",
                        error="dispatched_uid_still_present",
                    )
                else:
                    ledger.finish(
                        claim,
                        self,
                        status="done",
                        error="uid_absent_after_uncertain_dispatch",
                    )
            return
        if reconcile_only:
            raise Refused("no_dispatch_to_reconcile")
        with MailboxClient(
            timeout=settings.CATALYST_MAIL_SEND_DEADLINE_SECONDS
        ) as client:
            generation = client.select(folder)
            if generation != page["generation"]:
                raise Refused("folder_generation_changed")
            if not client.contains_uid(row.uid):
                ledger.finish(
                    claim, self, status="done", error="already_absent_without_dispatch"
                )
                return
            client.require_scoped_expunge()
            observed = _item(client, row.scope, app, page, row.uid)
            if observed["state"] != "eligible" or observed["sha256"] != item["sha256"]:
                raise Refused("current_item_refused")
            with transaction.atomic():
                app = Application.objects.select_for_update().get(pk=app.pk)
                ledger.fence_subject(
                    claim,
                    kind=KIND,
                    subject_type=SUBJECT_TYPE,
                    subject_id=app.public_ref,
                )
                if app.email_key != f"erased:{app.public_ref}" or _hold(row.scope, app):
                    raise Refused("subject_held_or_changed")
                if not MailErasureScope.objects.filter(
                    pk=row.scope_id, address_tag=row.scope.address_tag
                ).exists():
                    raise Refused("scope_retired")
                entries = _request_entries(
                    row.scope.subject_ref,
                    row.scope.request_ref,
                    fresh=True,
                    folder=page["folder"],
                )
                if any(
                    e.kind == "mail_erasure_effect" and e.key == key for e in entries
                ):
                    raise Refused("prior_dispatch_requires_reconciliation")
                if (
                    journal.append("mail_erasure_effect", key, {"phase": "begun"})
                    is None
                ):
                    raise Refused("dispatch_journal_unavailable")
            try:
                client.delete_uids([row.uid])
                if client.contains_uid(row.uid):
                    raise MailboxError("protocol_error")
            except (MailboxError, *NETWORK_ERRORS):
                ledger.finish(
                    claim,
                    self,
                    status="uncertain",
                    error="dispatched_reconciliation_required",
                )
                return
            if (
                journal.append("mail_erasure_effect", key, {"phase": "completed"})
                is None
            ):
                ledger.finish(
                    claim, self, status="uncertain", error="receipt_unavailable"
                )
                return
        ledger.finish(claim, self, status="done", error="verified_uid_absent")
