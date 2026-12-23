"""Association and trust (016 section 4 C; owner decisions D-28, D-31). Pure decisions over derived headers.

- C0: automatic messages and bounces are recognized first, from headers alone (RFC 3834 markers, list
  headers, delivery-status reports). A bounce is matched only through the original Message-ID it embeds.
- C1: association is an exact match of In-Reply-To, then References, against our own Message-IDs.
- C1 for first-generation threads (bgl.6, 034 section 3.2 (c)): when none of our own Message-IDs matched, an
  optional resolver (CATALYST_FOREIGN_THREAD_RESOLVER: the first-generation import app's module when installed) is
  asked for the application of the Message-IDs v2 did not issue, then (never for a bounce, C0) of a `[CAT-...]`
  subject reference. A match only associates; C2 and C3 below decide trust exactly as for any reply. No resolver:
  today's behaviour (the message is unmatched, for staff).
- C2: `From` must hold exactly one mailbox equal to the verified address (case-folded ASCII or IDNA form);
  any address that Unicode normalization would change counts as a mismatch, so a look-alike never matches.
- C3: each `Authentication-Results` header whose authserv-id equals the configured trusted id is
  read, and only its `dmarc=` result; Catalyst never computes alignment. The trust table decides the effect.
  Under `CATALYST_REPLY_TRUST = "sender_and_thread"` (the default; owner decision 2026-12-01, 037, the first
  generation's rule) a person's reply that answers a Message-ID we know, from the verified address, is trusted when
  the provider recorded no usable result; a provider `fail` still refuses it, and contradictory results stay
  unverified. `"provider_dmarc"` restores the earlier table, where only a provider `pass` trusts. The evidence is
  recorded either way, so the audit trail shows a reply that was trusted without a provider stamp.

No decision here changes the verified identity, the recipient, adopted evidence or the stage (C4).
"""

import re
import unicodedata
import uuid
from importlib import import_module

from django.conf import settings

TRUSTED = "trusted"
AUTH_FAILED = "auth_failed"
UNVERIFIED = "unverified"
SENDER_MISMATCH = "sender_mismatch"
# bbl.24.2: sent from another address, then both mailboxes proved (address_retention). Read like `staff_associated`.
PROVED = "proved_both_mailboxes"
# CATALYST_REPLY_TRUST: which C3 table is in force. Any other value behaves as the stricter one.
SENDER_AND_THREAD = "sender_and_thread"
PROVIDER_DMARC = "provider_dmarc"
REPLY_TRUST_RULES = (SENDER_AND_THREAD, PROVIDER_DMARC)
# 9kg.100: the application event written when a reply held under the earlier table is released by the re-check.
RETRUSTED_EVENT = "inbound_retrusted_by_rule"

_AUTO_SUBMITTED_NO = re.compile(r"^\s*no\s*(;|$)", re.I)
_SEND_REF = re.compile(r"^<c([0-9a-f]{32})@([^>]+)>$", re.I)
_COMMENT = re.compile(r"\([^()]*\)")
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"')


def is_automatic(markers: dict) -> bool:
    auto = markers.get("auto-submitted")
    if auto is not None and not _AUTO_SUBMITTED_NO.match(auto):
        return True
    if markers.get("precedence", "").strip().lower() in ("bulk", "junk", "auto_reply"):
        return True
    return any(
        name in markers
        for name in ("x-autoreply", "x-autorespond", "list-id", "list-unsubscribe")
    )


def send_ref_of(message_id: str):
    """Our Message-IDs are <c{send_ref hex}@{CATALYST_MAIL_DOMAIN}> (016 3.2). Anything else is not ours."""
    match = _SEND_REF.match(message_id.strip())
    if (
        not match
        or match.group(2).lower() != str(settings.CATALYST_MAIL_DOMAIN).lower()
    ):
        return None
    return uuid.UUID(match.group(1))


def candidate_refs(derived) -> list:
    ids = (
        derived.embedded_message_ids
        if derived.is_bounce
        else [*derived.in_reply_to, *reversed(derived.references)]
    )
    refs = []
    for message_id in ids:
        ref = send_ref_of(message_id)
        if ref is not None and ref not in refs:
            refs.append(ref)
    return refs


def foreign_message_ids(derived) -> list[str]:
    """The Message-IDs a reply points at that v2 did not issue, in C1 order (In-Reply-To, then References newest
    first; for a bounce, the ones it embeds), each once."""
    ids = (
        derived.embedded_message_ids
        if derived.is_bounce
        else [*derived.in_reply_to, *reversed(derived.references)]
    )
    found = []
    for message_id in ids:
        if message_id and send_ref_of(message_id) is None and message_id not in found:
            found.append(message_id)
    return found


def foreign_resolver():
    """The configured resolver module, or None. Loaded by the code-fixed path only (config.guards.dispatch_problems),
    so the first-generation app is never imported where it is not installed."""
    path = getattr(settings, "CATALYST_FOREIGN_THREAD_RESOLVER", "")
    return import_module(path) if path else None


def foreign_match(derived) -> tuple[int | None, bool]:
    """The application a reply to a first-generation thread belongs to, or None (no resolver, no match, or an
    ambiguous one: the resolver answers None when its match names more than one application), and whether a
    Message-ID matched. A `[CAT-...]` subject reference associates but is not a thread match: it is printed in
    every applicant subject, so it never stands in for the Message-ID when trust is decided (C3)."""
    resolver = foreign_resolver()
    if resolver is None:
        return None, False
    ids = foreign_message_ids(derived)
    found = resolver.application_for_message_ids(ids) if ids else None
    if found is not None:
        return found, True
    if not derived.is_bounce and derived.subject and derived.subject_complete:
        return resolver.application_for_subject(derived.subject), False
    return None, False


def foreign_application_id(derived) -> int | None:
    return foreign_match(derived)[0]


def stored_thread_matches(message, application):
    """Re-resolve the retained identifiers before a historical message may leave its hold."""
    from .models import ApprovedMessage

    if len(message.in_reply_to) >= 4000 or len(message.references) >= 8000:
        return False  # the retained fields may be incomplete
    ids = set(message.in_reply_to.split()) | set(message.references.split())
    refs = {ref for mid in ids if (ref := send_ref_of(mid)) is not None}
    if message.approved_message_id and message.approved_message.send_ref not in refs:
        return False
    cases = set(
        ApprovedMessage.objects.filter(send_ref__in=refs).values_list(
            "application_id", flat=True
        )
    )
    resolver = foreign_resolver()
    foreign = [mid for mid in ids if send_ref_of(mid) is None]
    if foreign and resolver:
        cases.update(resolver.applications_for_message_ids(foreign))
    return cases == {application.pk}


def _ascii_form(address: str) -> str | None:
    if unicodedata.normalize("NFKC", address) != address:
        return None
    local, sep, domain = address.rpartition("@")
    if not sep or not local or not domain:
        return None
    try:
        domain = domain.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    if not local.isascii():
        return None
    return f"{local}@{domain}".casefold()


def from_matches(from_addresses: list, verified: str | None) -> bool:
    if verified is None or len(from_addresses) != 1:
        return False
    sender, expected = _ascii_form(from_addresses[0]), _ascii_form(verified)
    return sender is not None and sender == expected


def _resinfo(value: str) -> list[str]:
    """RFC 8601: `authserv-id [version]; resinfo; resinfo ...`. Quoted strings and comments are removed first,
    so text inside a property value (for example an address carrying "dmarc=pass") can never be read as a
    result."""
    cleaned = _QUOTED.sub('""', value)
    for _ in range(5):  # nested comments
        cleaned = _COMMENT.sub(" ", cleaned)
    return [part.strip() for part in cleaned.split(";")]


def auth_evidence(results: list) -> str:
    """The DMARC result reported by matching authserv-id headers, checked for disagreement. One entry starts with
    `dmarc=`. Several or conflicting DMARC entries count as `conflict` (unverified). `untrusted` when only
    other ids reported; `missing` when nothing did."""
    trusted_id = settings.CATALYST_MAIL_TRUSTED_AUTHSERV_ID.strip().lower()
    if len(results) > 50:
        return "conflict"
    if not results:
        return "missing"
    reported = []
    for value in results:
        parts = _resinfo(value)
        head = parts[0].split() if parts else []
        authserv = head[0].lower() if head else ""
        if not trusted_id or authserv != trusted_id:
            continue
        found = {
            m.group(1).lower()
            for m in (re.match(r"(?i)dmarc\s*=\s*([a-z]+)\b", p) for p in parts[1:])
            if m
        }
        reported.append(
            found.pop() if len(found) == 1 else ("conflict" if found else "none")
        )
    if not reported:
        return "untrusted"
    if reported[0] == "fail":
        return "fail"
    return reported[0] if len(set(reported)) == 1 else "conflict"


def reply_trust_rule() -> str:
    """The rule in force. config/settings.py always sets it (default `sender_and_thread`); a settings object without
    it reads as the stricter table."""
    return getattr(settings, "CATALYST_REPLY_TRUST", PROVIDER_DMARC)


def trust_decision(evidence: str, sender_ok: bool, threaded: bool = False) -> str:
    """016 C3 trust table. `threaded`: the reply answers a Message-ID we know (one of ours, or an imported
    first-generation one), not merely a subject reference."""
    if not sender_ok:
        return SENDER_MISMATCH
    if evidence == "fail":
        return AUTH_FAILED
    if evidence == "pass":
        return TRUSTED if threaded else UNVERIFIED
    if (
        threaded
        and evidence in ("missing", "none", "temperror", "permerror", "untrusted")
        and reply_trust_rule() == SENDER_AND_THREAD
    ):
        return TRUSTED
    return UNVERIFIED
