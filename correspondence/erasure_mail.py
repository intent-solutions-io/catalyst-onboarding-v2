"""Delete an erased person's mail copies from the applicant mailbox (bead asa; POL-10 provider handoffs).

`catalyst_erase` records two mail handoffs it cannot do itself: `mail_sent` (the filed copies of what was sent to the
person) and `mail_inbox` (what the person sent us). Only the worker may open the mailbox (one writer per mailbox:
`MailboxClient` refuses a management process in a live environment), so the deletion is a ledger action the worker runs.

The address never rests in the database: the owner's command (`catalyst_erase_mail_copies`) queues the action with a
keyed digest of the person's identity key (HMAC-SHA256 under the application's secret key), and the worker reads each
message's address headers in the filed-sent folder and the collected folder, compares their digests, flags exactly the
matching UIDs deleted and expunges exactly them. The result is counts only. Recording the handoffs needs the erasure
key, which only the retention login holds, so the owner's command records them afterwards (`--record`).
"""

import hashlib
import hmac
from email.parser import BytesHeaderParser
from email.utils import getaddresses

from django.conf import settings

from applications.identity import email_key
from workflow import ledger
from workflow.models import PendingAction

from .imap import NETWORK_ERRORS, MailboxClient, MailboxError, classify

KIND = "erase_mail_copies"
SUBJECT_TYPE = "erasure"
PREFIX = "hmac-sha256:"
ADDRESS_HEADERS = ("from", "sender", "reply-to", "to", "cc", "bcc")


def address_digest(address: str) -> str:
    """The keyed digest of an address's identity key; raises ValueError for a non-address."""
    return hmac.new(
        settings.SECRET_KEY.encode(), email_key(address).encode(), hashlib.sha256
    ).hexdigest()


def queue(subject_ref: str, address: str) -> PendingAction:
    """Queue (once per subject) the deletion of the subject's mail copies. Only the digest is stored."""
    action, _ = PendingAction.objects.get_or_create(
        idempotency_key=f"{KIND}:{subject_ref}",
        defaults={
            "kind": KIND,
            "subject_type": SUBJECT_TYPE,
            "subject_id": subject_ref,
            "input_ref": PREFIX + address_digest(address),
        },
    )
    return action


def matches(header_bytes: bytes, digest: str) -> bool:
    headers = BytesHeaderParser().parsebytes(header_bytes)
    values = [str(v) for name in ADDRESS_HEADERS for v in (headers.get_all(name) or [])]
    for _, address in getaddresses(values):
        try:
            if hmac.compare_digest(address_digest(address), digest):
                return True
        except ValueError:
            continue
    return False


class EraseMailCopies:
    kind = KIND
    redeliverable = True  # a repeat finds nothing left to delete
    automated = False  # not applicant-facing: an erased subject has no application pause to wait on

    def lock_subject(self, claim) -> None:
        pass

    def record(self, claim, kind, data) -> None:
        pass

    def run(self, claim) -> None:
        digest = claim.input_ref.removeprefix(PREFIX)
        if not claim.input_ref.startswith(PREFIX) or len(digest) != 64:
            ledger.finish(
                claim, self, status=PendingAction.Status.FAILED, error="malformed_input"
            )
            return
        folders = [
            f
            for f in (
                settings.CATALYST_MAIL_SENT_FOLDER,
                settings.CATALYST_MAIL_COLLECT_FOLDER,
            )
            if f
        ]
        counts = []
        try:
            with MailboxClient(
                timeout=settings.CATALYST_MAIL_SEND_DEADLINE_SECONDS
            ) as client:
                for folder in folders:
                    client.select(folder)
                    hits = [
                        u
                        for u in client.uids_after(0)
                        if matches(client.fetch_headers(u), digest)
                    ]
                    client.delete_uids(hits)
                    counts.append(len(hits))
        except (MailboxError, *NETWORK_ERRORS) as exc:
            ledger.fail_or_retry(claim, self, f"mailbox:{classify(exc).code}")
            return
        # counts only, in folder order (filed-sent, collected)
        result = "deleted_" + "_".join(str(n) for n in counts)
        ledger.finish(claim, self, status=PendingAction.Status.DONE, error=result)
