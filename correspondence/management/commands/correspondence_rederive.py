"""Re-derive stored inbound text after a derivation or redaction version bump (016 3.5; owner decision D-28).

For each message derived under an older version: re-read the source from its mailbox location (read-only)
and replace the derivative. When the source is no longer at that location (another UIDVALIDITY, or gone), the
new redaction is applied to the stored derivative itself and that is recorded in `omitted_parts`. The old
text is never kept: it may hold the very secret the bump exists to remove.

Dry run by default: `--apply` writes. `--redaction-only` never opens the mailbox: it applies the current
redaction rules to the stored derivative of every message below the current redaction version (9kg.119). A
message whose text does not change only has its `redaction_version` stamped (no event, digest unchanged); one whose
text changes gets the new text, its digest, the redaction counts and the `inbound_rederived` event (old and new
digests, never text). The one output line holds counts only, never text, addresses or values. Synthetic only.

A derivation bump (for example 2, one alternative of a `multipart/alternative`, 9kg.120) makes the full mode select
every message stored under an older version: it re-reads each from the mailbox and changes digests that recorded
readings and decided outcomes pin, so read `with_proof_pins` in the dry run first and apply only on the owner's decision.

On the full mode's from-derivative path (the source can no longer be read at its location) the stored text is only
redacted again, not re-derived, so the row keeps its derivation version and only `redaction_version` advances (the
event records the versions actually stored). Such a row is selected again by every later full run; the summary counts
those rows as `source_unavailable` (full mode only). The path is idempotent: the flag is added once, no zero-valued
redaction key is added, and a row whose text, counts, omitted parts and redaction version are already as the run
would leave them is written no more and records no event (counted as `unchanged`, neither changed nor stamped).

`residual_suspects` counts examined messages whose text, after the rules, still has a password or passcode label
within about 200 characters before a mixed-case alphanumeric token of 12 to 72 characters: a pointer for the operator
to look, never a reason to hold the stamp. An apply writes a message only if its stored digest is still the one read
(compare and set); a message changed meanwhile is counted in `skipped_changed_meanwhile` and gets no event."""

import json

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from correspondence import mime
from correspondence.imap import MailboxClient, MailboxError
from correspondence.models import InboundMessage
from correspondence.staff_items import event

DERIVATIVE_FLAG = {"part": "derivative", "reason": "rederived_from_derivative"}


class Command(BaseCommand):
    help = (
        "Re-derive inbound message text after a derivation or redaction version bump (016 3.5). "
        "Dry run unless --apply; --redaction-only rewrites only the stored derivative and never opens the mailbox."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="write the result (the default only counts)",
        )
        parser.add_argument(
            "--redaction-only",
            action="store_true",
            help="apply the current redaction rules to the stored derivative; never open the mailbox",
        )

    def handle(self, *args, **options):
        apply, redaction_only = options["apply"], options["redaction_only"]
        if redaction_only:
            stale = InboundMessage.objects.filter(
                redaction_version__lt=mime.REDACTION_VERSION
            )
        else:
            stale = InboundMessage.objects.filter(
                Q(redaction_version__lt=mime.REDACTION_VERSION)
                | Q(derivation_version__lt=mime.DERIVATION_VERSION)
            )
        stale = stale.select_related("application").order_by("id")
        tally = {
            "examined": 0,
            "changed": 0,
            "stamped": 0,
            "from_source": 0,
            "source_unavailable": 0,
            "unchanged": 0,
            "with_proof_pins": 0,
            "residual_suspects": 0,
            "skipped_changed_meanwhile": 0,
        }
        by_kind: dict = {}
        client = None
        try:
            if not redaction_only:
                try:
                    client = MailboxClient(
                        timeout=settings.CATALYST_MAIL_SEND_DEADLINE_SECONDS
                    )
                except MailboxError:
                    client = None
            validities = {}
            for message in stale:
                if redaction_only:
                    result = self._redact_stored(message, apply)
                else:
                    result = self._rederive(message, client, validities, apply)
                tally["examined"] += 1
                tally["residual_suspects"] += result["residual"]
                if result["skipped"]:
                    tally["skipped_changed_meanwhile"] += 1
                    continue
                if result.get("unchanged"):
                    tally["unchanged"] += (
                        1  # nothing to write and no event: neither changed nor stamped
                    )
                else:
                    tally["changed" if result["changed"] else "stamped"] += 1
                tally["from_source"] += result["from_source"]
                if not redaction_only and not result["from_source"]:
                    tally["source_unavailable"] += 1
                tally["with_proof_pins"] += result["changed"] and _has_proof_pins(
                    message
                )
                for kind, count in result["redactions"].items():
                    by_kind[kind] = by_kind.get(kind, 0) + count
        finally:
            if client is not None:
                client.close()
        out = {
            "mode": "apply" if apply else "dry_run",
            "redaction_only": redaction_only,
            "examined": tally["examined"],
        }
        out["changed" if apply else "would_change"] = tally["changed"]
        out["stamped" if apply else "would_stamp"] = tally["stamped"]
        out["from_source"] = tally["from_source"]
        if not redaction_only:
            out["source_unavailable"] = tally["source_unavailable"]
            out["unchanged"] = tally["unchanged"]
        out["with_proof_pins"] = tally["with_proof_pins"]
        out["residual_suspects"] = tally["residual_suspects"]
        out["skipped_changed_meanwhile"] = tally["skipped_changed_meanwhile"]
        out["redactions"] = dict(sorted(by_kind.items()))
        self.stdout.write(json.dumps(out))

    def _redact_stored(self, message, apply):
        """9kg.119: the current rules on the stored derivative, without decoding it a second time (that would change
        text holding no secret, and with it the digest that pins the text)."""
        text, counts = mime.redact_counts(message.derived_text, normalize=False)
        changed = text != message.derived_text
        skipped = False
        if apply:
            with transaction.atomic():
                if not changed:
                    fields = {"redaction_version": mime.REDACTION_VERSION}
                else:
                    omitted = message.omitted_parts
                    if DERIVATIVE_FLAG not in omitted:
                        omitted = [*omitted, DERIVATIVE_FLAG]
                    redactions = dict(message.redactions)
                    for kind, count in counts.items():
                        redactions[kind] = redactions.get(kind, 0) + count
                    fields = {
                        "derived_text": text,
                        "derived_text_sha256": mime.digest(text.encode()),
                        "omitted_parts": omitted,
                        "redactions": redactions,
                        "redaction_version": mime.REDACTION_VERSION,
                    }
                if not _compare_and_set(message, fields):
                    skipped = True
                elif changed:
                    _record(message, text, from_source=False, redaction_only=True)
        return {
            "changed": changed,
            "from_source": 0,
            "redactions": counts if changed else {},
            "residual": mime.residual_suspect(text),
            "skipped": skipped,
        }

    def _rederive(self, message, client, validities, apply):
        location = message.locations.order_by("-id").first()
        raw = None
        if client is not None and location is not None and message.original_sha256:
            try:
                if location.folder not in validities:
                    validities[location.folder] = client.examine(location.folder)[0]
                if validities[location.folder] == location.uidvalidity:
                    data = client.fetch(location.uid)
                    raw = data if mime.digest(data) == message.original_sha256 else None
            except MailboxError, OSError:
                raw = None
        if raw is not None:
            derived = mime.derive(
                raw, max_text_chars=settings.CATALYST_MAIL_MAX_TEXT_CHARS
            )
            text, omitted, redactions = (
                derived.text,
                derived.omitted_parts,
                derived.redactions,
            )
            truncated, truncated_at = derived.truncated, derived.truncated_at_chars
            found = dict(redactions)
        else:
            # the first pass decodes as before; a row already through this path holds decoded text, which a second
            # decoding would change (and with it the digest), so a later pass redacts it as it is
            text, counts = mime.redact_counts(
                message.derived_text,
                normalize=DERIVATIVE_FLAG not in message.omitted_parts,
            )
            omitted = list(message.omitted_parts)
            if DERIVATIVE_FLAG not in omitted:
                omitted.append(DERIVATIVE_FLAG)  # once: a later run finds it there
            redactions = dict(message.redactions)
            for kind in ("confirmation_link", "signing_link", "credential"):
                if counts.get(
                    kind
                ):  # never a zero-valued key that was not there before
                    redactions[kind] = redactions.get(kind, 0) + counts[kind]
            truncated, truncated_at = message.truncated, message.truncated_at_chars
            found = counts
        skipped = False
        # nothing to write: the text, the counts, the omitted parts and the redaction version are all as stored (a
        # source-unavailable row that an earlier run already handled), so no write and no event
        unchanged = (
            raw is None
            and text == message.derived_text
            and redactions == message.redactions
            and omitted == message.omitted_parts
            and message.redaction_version == mime.REDACTION_VERSION
        )
        fields = {
            "derived_text": text,
            "derived_text_sha256": mime.digest(text.encode()),
            "omitted_parts": omitted,
            "redactions": redactions,
            "truncated": truncated,
            "truncated_at_chars": truncated_at,
            "redaction_version": mime.REDACTION_VERSION,
        }
        if raw is not None:
            # only text derived again from the source carries the new derivation version: the stored derivative
            # was not re-derived (it still holds both copies of an alternative), so it keeps the version it has
            fields["derivation_version"] = mime.DERIVATION_VERSION
        if apply and not unchanged:
            with transaction.atomic():
                if _compare_and_set(message, fields):
                    _record(
                        message, text, from_source=raw is not None, redaction_only=False
                    )
                else:
                    skipped = True
        return {
            "changed": text != message.derived_text,
            "from_source": raw is not None,
            "redactions": found,
            "residual": mime.residual_suspect(text),
            "skipped": skipped,
            "unchanged": unchanged,
        }


def _compare_and_set(message, fields) -> bool:
    """Write only if the stored digest is still the one this run read: a concurrent writer wins, and nothing is
    recorded for the message."""
    return bool(
        InboundMessage.objects.filter(
            pk=message.pk, derived_text_sha256=message.derived_text_sha256
        ).update(**fields)
    )


def _record(message, text, *, from_source, redaction_only):
    data = {
        "message": str(message.public_id),
        "from_source": from_source,
        "old_versions": [message.derivation_version, message.redaction_version],
        "new_versions": [
            mime.DERIVATION_VERSION if from_source else message.derivation_version,
            mime.REDACTION_VERSION,
        ],
        "old_text_sha256": mime.digest(message.derived_text.encode()),
        "new_text_sha256": mime.digest(text.encode()),
    }
    if redaction_only:
        data["redaction_only"] = True
    event(message.application, "inbound_rederived", data)


def _has_proof_pins(message) -> bool:
    """A reading or a decided outcome pins the digest this run changes: reported so the owner sees it before applying."""
    return (
        message.interpretations.exists()
        or message.question_links.exclude(state="pending").exists()
    )
