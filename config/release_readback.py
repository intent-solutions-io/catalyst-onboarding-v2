"""Read-only release facts for the production rollout's host readback (bead dy7.16.1).

`manage.py catalyst_release readback <section>` runs in the TARGET image (`compose run --rm --no-deps`, or `exec` in
the serving worker for the serving section) and prints JSON facts. The host program `deploy/production/check-rollout`
judges them; this module judges nothing. Every section is read-only:

- the database is read inside one `SET TRANSACTION READ ONLY` transaction that is always rolled back, so any write
  raises (`read_only`);
- the SQL is raw and names only tables and columns that every release since the baseline has, so it also runs against a
  schema that is not yet migrated to the target (a table that does not exist holds no rows and is skipped);
- the files it reads (the effect journal, the custody key stores, the publication directory) are only read.

Output is booleans, counts, fixed codes, setting NAMES and digests (of chains, and one-way digests of row identities).
Never a setting value that could be a secret, an address, a path, a message or an applicant identifier (a failing
section prints only its exception class).

    fence        the activation fences in force in the target code, the restore hold and the pause count
    effects      pending-action ledger counts, the uncertainty sets, the effect journal's head; with a baseline, what
                 completed or failed since the fence and whether the journal still descends from the fenced head
    roles        the effective database role matrix, including the read-only source and capture roles
    custody      custody key store and effect journal health codes
    publication  the onboarding reconciliation directory as this process sees it (fail-closed or signed mode)
    serving      run in the serving worker: release receipt facts, heartbeat and every health anomaly code

The ledger classification (W1): every handler kind is exactly one of `LOCAL_KINDS` (reads, sweeps, reconciles),
`DECIDING_KINDS` (decide and queue: no provider effect of their own, and a pass may end DONE having done nothing; each
row they queue is judged on its own kind), `GUARDED_KINDS` (a kind whose handler itself sends mail, creates or
distributes an agreement, or creates or sets a mailbox or credential, behind the onboarding guard),
`EXEMPT_KINDS` (the guard's exempt effects), `UNGUARDED_EFFECT_KINDS` (effects the guard never holds: filing, custody,
cancellation, revocation, the CRM projection, the owner's recorded admission, private staff verification) or
`MESSAGE_KINDS` (a message send, which is
classed by the message it carries: an address-change confirmation is exempt, every other message is guarded). A kind this
module has never heard of counts as guarded, so a new handler can only make the comparison stricter, never blind.
tests/test_release_readback.py fails when the sets are not an exact partition of the registered handler kinds and when a
registered provider-effect site lives in a handler class of a `LOCAL_KINDS` kind (W4).

`effects` with a baseline also reports what completed or failed since the fence (by class, never by row) and whether the
effect journal still descends from the fenced head (W2). The uncertainty it reports is a set of one-way digests of row
identities (W3), so the judge compares sets and nothing identifying leaves the host.

Effect evidence (dy7.16.3). A finished ledger row is not the only trace of a leaked applicant-facing effect: a send still
`sending`, a retry queued after a provider refusal and a Documenso or mailbox call that has not finished leave no done or
failed row yet. So the fenced `effects` also records the highest id of every table that records such a call
(`EVIDENCE_TABLES`) and the guarded ledger rows already retried (as digests), and the serving `effects` reports, by class
and label and never by row, what was created after those ids: outbound message rows and the ledger kind that owns each
(an address-change confirmation and the withdrawal confirmation are exempt, every other message is guarded), Documenso
create and distribute attempts, countersignature claims, mailbox create attempts and credential series that moved past
being opened; the guarded ledger rows `running` under an expired lease or retried since the fence (a row running under a
live lease is reported, not counted: the guard decides on its first pass and that pass can be in progress at the moment
of the readback, and any effect it then has writes the evidence rows above first); and the journal entries since the
fenced head that are a send begun for anything but an address-change confirmation, or a community grant. The judge
refuses these in the fail-closed mode and only reports them in the signed mode.
"""

import hashlib
import json
import os
import re
import stat
from collections import Counter
from contextlib import contextmanager

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

SECTIONS = ("fence", "effects", "roles", "custody", "publication", "serving")

# Integer activation levels and boolean switches fixed in code (config/settings.py). Explicit names, never a scan of
# the settings: tests/test_release_readback.py fails when settings gains a `*_ACTIVATION` or `*_ENABLED` name that is
# missing here, and check-rollout refuses a name it has no expectation for.
FENCE_ACTIVATIONS = (
    "CATALYST_REPLY_INTERPRETATION_ACTIVATION",
    "CATALYST_AGENT_CORRESPONDENCE_ACTIVATION",
    "CATALYST_ASSESSMENT_LIVE_ACTIVATION",
    "CATALYST_ROUTINE_ADVANCE_ACTIVATION",
)
FENCE_SWITCHES = (
    "CATALYST_COMMUNITY_GRANTS_ENABLED",
    "CATALYST_HOLD_NOTICE_ENABLED",
    "CATALYST_ITEM_RESOLVER_ENABLED",
)
# (setting, the values it may report). Any other value is reported as "other", never echoed.
FENCE_MODES = (
    ("CATALYST_AGREEMENT_COUNTERSIGN", ("manual", "automatic")),
    ("CATALYST_RELEASE_MODE", ("owner", "automatic")),
    ("CATALYST_INTAKE_MODE", ("invitation", "open")),
    ("CATALYST_ONBOARDING_HISTORY_MODE", ("seven_sources", "v2_records")),
    (
        "CATALYST_PROVISIONING_CREDENTIAL_MODE",
        ("set_your_own", "one_time_password", "one_time_link"),
    ),
)
TAKEOVER_VALUE = "first-generation-poll-stopped"  # the one value config.guards accepts

# Tables whose rows record a provider call or the series of one (dy7.16.3): (source name, table). The fenced readback
# records the highest id of each; the serving readback classifies what was created after it. A table the release does
# not have holds no rows. The names are the ones UNCERTAIN_SOURCES uses.
EVIDENCE_TABLES = (
    ("outbound_message", "correspondence_outboundmessage"),
    ("envelope_attempt", "agreements_envelopeattempt"),
    ("countersign_claim", "agreements_countersignclaim"),
    ("provisioning_attempt", "provisioning_provisioningattempt"),
    ("credential_setup", "provisioning_credentialsetup"),
)
EVIDENCE_NAMES = tuple(name for name, _ in EVIDENCE_TABLES)
# What serving reports besides the tables: guarded ledger rows (running with an expired lease, or retried since the
# fence) and guarded ledger rows running under a live lease (reported, never refused).
EVIDENCE_SOURCES = (*EVIDENCE_NAMES, "ledger_in_flight", "ledger_running_live")
# A credential series is opened `invitation_pending` and may be superseded, cancelled or expire without anything sent;
# any other state of a series created after the fence is a send or a set. An older series that is `invited` (or had a
# send start, fail or end uncertain) after the fence got there by a send; the states it reaches by an applicant's own
# act on the web (presented, set pending, completed) are not evidence, with one exception: in the two modes where the
# worker sets the password (`provision_welcome_password`), a series that entered `set_pending` at or after the fence
# (`set_started_at`) is the worker's welcome round, which is guarded, whatever state it has reached since. The applicant's
# own set is mode `set_your_own` only (a one-time-password series has no token to redeem and a link series refuses it).
SETUP_WORKER_ROUND_MODES = ("one_time_password", "one_time_link")
SETUP_NOT_AN_EFFECT = ("invitation_pending", "expired", "cancelled", "superseded")
SETUP_OLDER_EFFECT = (
    "invitation_sending",
    "invited",
    "invitation_uncertain",
    "invitation_failed",
    "set_uncertain",
)
SEND_KEY = re.compile(r"send:([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})")

# Every handler kind is in exactly one of these sets (module docstring).
LOCAL_KINDS = frozenset(
    {
        "verification_expiry_sweep",
        "reconcile_send",
        "collect",
        "process_reply",
        "escalate_unanswered",
        "fetch_evidence",
        "complete_evidence_collection",
        "interpret_message",
        "reconcile_agreement",
        "read_agreement",
        "provision_reconcile",
        "provision_verify",
        "provision_setup_sweep",
        "clear_sessions",
        "countersign_sweep",
        "reconcile_sweep",
    }
)
# Decide and queue. None has a provider effect site of its own in workflow/effects.py (a test pins that), and each can
# finish DONE on a pass that did nothing (superseded, ineligible, already finished), so a DONE row says nothing about an
# applicant-facing effect. What they queue (a message, an agreement step, a mailbox step) is a row of its own kind,
# judged there: that row is guarded, and the guard holds it in the fail-closed mode.
DECIDING_KINDS = frozenset(
    {
        "coordinate_case",
        "agent_reply",
        "routine_advance",
        "run_assessment",
        "start_evidence_collection",
        "remind",
        "lapse",
        "remind_signing",
        "send_decline",
        "send_hold_notice",
        "issue_nda",
        "advance_agreements",
        "auto_release",
        "provision_activate",
    }
)
# The handler itself sends mail, creates or distributes an agreement, or creates or sets a mailbox or credential, and
# passes the onboarding guard first (a test checks the registry site and the guard in the handler's module).
GUARDED_KINDS = frozenset(
    {
        "send_verification",
        "send_receipt",
        "create_agreement",
        "distribute_agreement",
        "send_signing_link",
        "countersign_agreement",
        "provision_create",
        "provision_invite",
        "provision_welcome_password",
    }
)
EXEMPT_KINDS = frozenset(
    {"provision_withdraw_send", "member_reset_send", "send_signed_copy"}
)
UNGUARDED_EFFECT_KINDS = frozenset(
    {
        "file_copy",
        "erase_mail_copies",
        "store_agreement",
        "cancel_envelope",
        "cancel_agreement",
        "provision_revoke",
        "member_reset_set",  # an exempt effect's mail host change (dy7.11.3)
        "community_reconcile",
        "community_revoke",
        "twenty_project",
        "twenty_details_fill",
        "execute_recorded_admission",
        "staff_verification",
    }
)
MESSAGE_KINDS = frozenset({"send_message", "send_staff_message"})
IDENTITY_CONFIRMATION = "identity_confirmation"
# The journal entries a serving release may append in its first minutes. Every kind written by a handler of an allowed
# class (derived from workflow/effects.py: a test fails when they disagree), and every kind staff write on the live web.
# Sends are judged through their ledger rows, so their begun-marker (`send_begun`) is expected. Not expected, so refused: a
# countersignature, any custody record, a restore marker or repair, a journal rotation. An owner-run erasure may happen in
# the window (it only removes), so its four records are expected. "genesis" is added by the judge only when the fenced
# journal was empty.
EXPECTED_JOURNAL_KINDS = frozenset(
    {
        # staff on the live web
        "staff_item_resolved",
        "staff_role_changed",
        "staff_message_confirmed",
        "question_withdrawn",
        "uncertain_send_decided",
        "community_revoked",
        "community_restricted",
        "recipient_change",
        "recipient_retention",
        "model_usage",
        # the allowed handlers (and the shared approve and pause helpers)
        "automation_pause",
        "question_approved",
        "reply_link_outcome",
        "reminder_queued",
        "mail_erasure_effect",
        "community_effect",
        "application_closed",
        "access_revocation",
        # bbl.25.30: an existing-mailbox record changed by an owner command or the automatic release
        "existing_mailbox_marked",
        # an owner-run erasure (erasure.record)
        "erasure_intent",
        "erasure_complete",
        "erasure_handoff",
        "erasure_letters",
        # every send is judged through its ledger row; its begun-marker is expected
        "send_begun",
    }
)
# Tables holding a provider attempt that may have left the process and is not yet known: (name, table, condition).
# Constants only; a table the release does not have is skipped. A community receipt is append-only (its "begun" row
# never changes) and a community effect is held by the ledger row that performs it, so neither is listed here.
UNCERTAIN_SOURCES = (
    ("ledger", "workflow_pendingaction", "status = 'uncertain'"),
    ("envelope_attempt", "agreements_envelopeattempt", "outcome = 'sending'"),
    (
        "provisioning_attempt",
        "provisioning_provisioningattempt",
        "outcome = 'sending'",
    ),
    (
        "outbound_message",
        "correspondence_outboundmessage",
        # A send whose ledger action holds a live lease is in flight (an exempt send the serving worker is making now),
        # not left behind: an expired or absent lease is.
        "status = 'sending' AND NOT EXISTS (SELECT 1 FROM workflow_pendingaction a "
        "WHERE a.id = pending_action_id AND a.status = 'running' AND a.lease_expires_at > now())",
    ),
    (
        "credential_setup",
        "provisioning_credentialsetup",
        "right(state, 10) = '_uncertain' OR state = 'invitation_sending'",
    ),
)
# Journal kinds written begun-then-done under one key: still open when the last phase is the begun one. An erasure is
# completed by an entry of its own kind under the same key (erasure/record.py). A release process holds no erasure key, so
# it reads that entry without verifying its mac: `catalyst_erasure_record --list-open`, run with the key, does.
JOURNAL_OPEN_PHASES = {
    "agreement_countersign": "begun",
    "erasure_intent": "intent",
}
JOURNAL_COMPLETES = {"erasure_complete": "erasure_intent"}
MAX_UNCERTAIN = (
    500  # per source; a larger set is reported as such, never silently truncated
)
# The roles that only read, by column grant (dy7.9.2, dy7.9.3, dy7.9.7): their grants are read back the same way after migrate.
READ_ONLY_ROLE_KEYS = (
    "source",
    "capture_identity",
    "capture_correspondence",
    "capture_agreements",
    "capture_flask_history",
    "capture_membership",
    "capture_mailbox",
)
ROLE_FLAGS = (
    "rolsuper",
    "rolcreaterole",
    "rolcreatedb",
    "rolbypassrls",
    "rolreplication",
)
STATEMENT_TIMEOUT_MS = 8000
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z")
HEX64 = re.compile(r"[0-9a-f]{64}")
DIGEST16 = re.compile(r"[0-9a-f]{16}")
CODE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


@contextmanager
def read_only():
    """A cursor inside a read-only transaction that is rolled back on exit, whatever happens. A write raises; nothing
    is committed; inside an outer transaction (a test) the rollback of this savepoint also restores read-write."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}")
            yield cursor
        transaction.set_rollback(True)


def _mode(name, allowed):
    value = str(getattr(settings, name, ""))
    if name == "CATALYST_ONBOARDING_HISTORY_MODE" and value == "v2_records":
        # 9kg.111.1: the release evidence records the mode the guard will run in. A configured mode whose last day has
        # passed (or whose date or reference is unusable) is the seven-source policy, so it reads as that, never as in force.
        from config import guards

        if not guards.v2_records_in_force(settings, timezone.now()):
            return "seven_sources"
    return value if value in allowed else "other"


def fence(cursor) -> dict:
    from config.backup import RESTORE_HOLD

    cursor.execute(
        "SELECT count(*), count(*) FILTER (WHERE subject_type = %s AND subject_id = %s::uuid) "
        "FROM workflow_automationpause",
        [RESTORE_HOLD[0], RESTORE_HOLD[1]],
    )
    pauses, restore_hold = cursor.fetchone()
    return {
        "activations": {
            name: int(getattr(settings, name, 0)) for name in FENCE_ACTIVATIONS
        },
        "switches": {
            **{name: bool(getattr(settings, name, False)) for name in FENCE_SWITCHES},
            "CATALYST_MAIL_TAKEOVER": getattr(settings, "CATALYST_MAIL_TAKEOVER", "")
            == TAKEOVER_VALUE,
        },
        "modes": {name: _mode(name, allowed) for name, allowed in FENCE_MODES},
        "pauses": pauses,
        "restore_hold": bool(restore_hold),
    }


def _digest(*parts) -> str:
    text = ":".join(str(part) for part in parts)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def parse_baseline(raw: str) -> dict:
    """The fenced facts the host passes back to `effects`: the ledger's highest id and the database clock at the fence,
    the journal anchor (identity, seq, hash) and the effect evidence (the highest id of each evidence table and the
    digests of the guarded rows already retried). Strictly typed: anything else is refused, not interpreted."""
    value = json.loads(raw)
    ledger, anchor, evidence = value["ledger"], value["journal"], value["evidence"]
    ok = (
        set(value) == {"ledger", "journal", "evidence"}
        and isinstance(evidence, dict)
        and set(evidence) == {"max_ids", "retries"}
        and isinstance(evidence["max_ids"], dict)
        and set(evidence["max_ids"]) == set(EVIDENCE_NAMES)
        and all(type(n) is int and n >= 0 for n in evidence["max_ids"].values())
        and isinstance(evidence["retries"], list)
        and len(evidence["retries"]) <= MAX_UNCERTAIN
        and all(
            isinstance(d, str) and DIGEST16.fullmatch(d) for d in evidence["retries"]
        )
        and set(ledger) == {"max_id", "fenced_at"}
        and set(anchor) == {"identity", "seq", "hash"}
        and type(ledger["max_id"]) is int
        and ledger["max_id"] >= 0
        and isinstance(ledger["fenced_at"], str)
        and TIME.fullmatch(ledger["fenced_at"])
        and type(anchor["seq"]) is int
        and anchor["seq"] >= 0
        and isinstance(anchor["hash"], str)
        and HEX64.fullmatch(anchor["hash"])
        and isinstance(anchor["identity"], str)
        and (
            CODE.fullmatch(anchor["identity"])
            or (anchor["seq"] == 0 and anchor["identity"] == "")  # an empty journal
        )
    )
    if not ok:
        raise ValueError("baseline")
    return value


def journal_state(baseline=None):
    """(head facts, the digests of journal records begun and not done, the descent from the baseline or None, the
    entries appended since the baseline's position: empty unless the descent holds).

    The descent is `journal.verify_anchor`: the baseline's identity, seq and hash must be in the current chain at that
    position, so the entries appended since are descendants of the fenced head and a replaced, truncated or restored
    journal is `journal_mismatch`. The kinds appended since are counted, never listed with their keys."""
    from workflow import journal

    if not journal.configured():
        return (
            {"configured": False, "readable": False, "seq": 0, "hash": "", "id": ""},
            [],
            None,
            [],
        )
    try:
        entries = journal.read()
    except journal.JournalError as exc:
        return (
            {
                "configured": True,
                "readable": False,
                "seq": 0,
                "hash": "",
                "id": "",
                "code": exc.code,
            },
            [],
            None,
            [],
        )
    head = {
        "configured": True,
        "readable": True,
        "seq": entries[-1].seq if entries else 0,
        "hash": entries[-1].hash if entries else journal.GENESIS,
        "id": str(entries[0].data.get("id", "")) if entries else "",
    }
    last = {}
    for entry in entries:
        kind = JOURNAL_COMPLETES.get(entry.kind, entry.kind)
        if kind in JOURNAL_OPEN_PHASES:
            last[(kind, entry.key)] = entry.data.get("phase")
    open_ = sorted(
        _digest("journal", kind, key)
        for (kind, key), phase in last.items()
        if phase == JOURNAL_OPEN_PHASES[kind]
    )
    since, appended = None, []
    if baseline is not None:
        anchor = baseline["journal"]
        try:
            journal.verify_anchor(
                entries, anchor["identity"], anchor["seq"], anchor["hash"]
            )
            appended = entries[anchor["seq"] :]
            kinds = Counter(entry.kind for entry in appended)
            since = {
                "ancestor": True,
                "code": "",
                "new_kinds": dict(sorted(kinds.items())),
            }
        except journal.JournalError as exc:
            since = {"ancestor": False, "code": exc.code, "new_kinds": {}}
    return head, open_, since, appended


def _exists(cursor, table) -> bool:
    cursor.execute("SELECT to_regclass(%s) IS NOT NULL", [f"public.{table}"])
    return bool(cursor.fetchone()[0])


def uncertain_sets(cursor, journal_open) -> dict:
    """One-way digests of the identity of every attempt that may have left and is not known (W3), by source. The judge
    compares the fenced sets with the serving ones by identity, so a swap of one uncertain effect for another is seen
    where a count would not see it."""
    found = {}
    for name, table, condition in UNCERTAIN_SOURCES:
        if not _exists(cursor, table):
            found[name] = []
            continue
        cursor.execute(
            f"SELECT id FROM {table} WHERE {condition} ORDER BY id LIMIT {MAX_UNCERTAIN + 1}"  # noqa: S608
        )
        found[name] = [_digest(name, row[0]) for row in cursor.fetchall()]
    found["journal"] = journal_open
    return {
        "sets": {name: values[:MAX_UNCERTAIN] for name, values in found.items()},
        "too_many": any(len(values) > MAX_UNCERTAIN for values in found.values()),
    }


def classify(kind: str, identity: bool) -> tuple[str, str]:
    """(bucket, label) of one ledger row: `guarded`, `exempt` or `allowed`. A message is classed by what it carries."""
    if kind in MESSAGE_KINDS:
        if identity:
            return "exempt", f"{kind}.{IDENTITY_CONFIRMATION}"
        return "guarded", kind
    if kind in EXEMPT_KINDS:
        return "exempt", kind
    if kind in LOCAL_KINDS or kind in DECIDING_KINDS or kind in UNGUARDED_EFFECT_KINDS:
        return "allowed", kind
    return "guarded", kind  # GUARDED_KINDS and any kind this module has never heard of


def _identity_parts(cursor) -> tuple[str, str]:
    """(the SQL condition "this ledger row `a` carried an address-change confirmation", the join it needs). Without the
    two tables (a schema that has no address changes) no row is an identity confirmation."""
    if _exists(cursor, "correspondence_addresschange") and _exists(
        cursor, "correspondence_approvedmessage"
    ):
        identity = (
            "EXISTS (SELECT 1 FROM correspondence_addresschange c "
            "WHERE c.verified_request_id = m.id OR c.new_address_challenge_id = m.id)"
        )
        if _exists(cursor, "correspondence_addressretention"):
            identity += (
                " OR EXISTS (SELECT 1 FROM correspondence_addressretention r "
                "WHERE r.verified_request_id = m.id OR r.other_challenge_id = m.id)"
            )
        join = (
            "LEFT JOIN correspondence_approvedmessage m "
            "ON a.kind = ANY(%(messages)s) AND m.send_ref::text = a.input_ref"
        )
        return identity, join
    return "false", ""


def ledger_since(cursor, baseline) -> dict:
    """What finished since the fence, by class and kind: a row counts when it is newer than the fenced highest id or was
    last updated at or after the fenced database time (a row queued before the fence and finished after it counts)."""
    ledger = baseline["ledger"]
    identity, join = _identity_parts(cursor)
    cursor.execute(
        f"""
        SELECT a.kind, a.status, ({identity}) AS identity, count(*)
          FROM workflow_pendingaction a {join}
         WHERE a.status IN ('done', 'failed')
           AND (a.id > %(max_id)s OR a.updated_at >= %(since)s::timestamptz)
         GROUP BY 1, 2, 3
        """,  # noqa: S608
        {
            "messages": sorted(MESSAGE_KINDS),
            "max_id": ledger["max_id"],
            "since": ledger["fenced_at"],
        },
    )
    done = {"guarded": Counter(), "exempt": Counter(), "allowed": Counter()}
    failed = {"guarded": Counter(), "exempt": Counter(), "allowed": Counter()}
    for kind, status, is_identity, count in cursor.fetchall():
        bucket, label = classify(kind, bool(is_identity))
        (done if status == "done" else failed)[bucket][label] += count
    return {
        "done": {bucket: dict(sorted(c.items())) for bucket, c in done.items()},
        "failed": {bucket: dict(sorted(c.items())) for bucket, c in failed.items()},
    }


def _buckets() -> dict:
    return {"guarded": Counter(), "exempt": Counter(), "allowed": Counter()}


def _shown(buckets) -> dict:
    return {name: dict(sorted(found.items())) for name, found in buckets.items()}


def _known(value, allowed) -> str:
    """A database value as a label: one of the values the schema allows, else `other` (never echoed)."""
    return value if value in allowed else "other"


def _retried_guarded(cursor) -> list:
    """(digest, kind) of every guarded ledger row that is queued after an attempt was counted. A guard that waits
    refunds the attempt it took, so a row that waits keeps its attempts; a row whose attempt stands was dispatched, and
    a provider that refused it left it queued for another try."""
    identity, join = _identity_parts(cursor)
    cursor.execute(
        f"""
        SELECT a.id, a.kind, a.attempts, ({identity})
          FROM workflow_pendingaction a {join}
         WHERE a.status = 'queued' AND a.attempts > 0
         ORDER BY a.id
        """,  # noqa: S608
        {"messages": sorted(MESSAGE_KINDS)},
    )
    return [
        (_digest("retry", pk, attempts), kind)
        for pk, kind, attempts, is_identity in cursor.fetchall()
        if classify(kind, bool(is_identity))[0] == "guarded"
    ]


def evidence_baseline(cursor) -> dict:
    """The fenced effect evidence: the highest id of each evidence table and the digests of the guarded ledger rows
    already retried. Counts and digests only."""
    max_ids = {}
    for name, table in EVIDENCE_TABLES:
        if _exists(cursor, table):
            cursor.execute(f"SELECT coalesce(max(id), 0) FROM {table}")  # noqa: S608
            max_ids[name] = cursor.fetchone()[0]
        else:
            max_ids[name] = 0
    retried = sorted({digest for digest, _ in _retried_guarded(cursor)})
    return {
        "max_ids": max_ids,
        "retries": {
            "digests": retried[:MAX_UNCERTAIN],
            "too_many": len(retried) > MAX_UNCERTAIN,
        },
    }


def _outbound_since(cursor, max_id, found, identity, join):
    cursor.execute(
        f"""
        SELECT a.kind, ({identity}) AS identity, count(*)
          FROM correspondence_outboundmessage o
          JOIN workflow_pendingaction a ON a.id = o.pending_action_id {join}
         WHERE o.id > %(max_id)s
         GROUP BY 1, 2
        """,  # noqa: S608
        {"messages": sorted(MESSAGE_KINDS), "max_id": max_id},
    )
    for kind, is_identity, count in cursor.fetchall():
        bucket, label = classify(kind, bool(is_identity))
        # Exempt are the rows of an address-change confirmation and of the `EXEMPT_KINDS` that send (the withdrawal
        # confirmation, a member's password reset, the signed copy); a message row owned by any other kind of ledger row
        # is not an exempt send, whatever that kind is.
        found["exempt" if bucket == "exempt" else "guarded"][label] += count


def _count_since(cursor, sql, params, found, label_of):
    cursor.execute(sql, params)
    for *values, count in cursor.fetchall():
        bucket, label = label_of(*values)
        found[bucket][label] += count


def _ledger_running_since(cursor, retries, identity, join):
    """Guarded rows left or retried: `running` under an expired lease and `queued` with an attempt that stands, against
    the fenced digests; and, reported apart, the rows `running` now under a live lease. The fenced stage proved no row was
    running, so every running row was claimed after the fence."""
    in_flight, live = _buckets(), _buckets()
    cursor.execute(
        f"""
        SELECT a.kind, coalesce(a.lease_expires_at > now(), false), ({identity}), count(*)
          FROM workflow_pendingaction a {join}
         WHERE a.status = 'running'
         GROUP BY 1, 2, 3
        """,  # noqa: S608
        {"messages": sorted(MESSAGE_KINDS)},
    )
    for kind, leased, is_identity, count in cursor.fetchall():
        bucket, label = classify(kind, bool(is_identity))
        if bucket == "allowed":
            continue
        (live if leased else in_flight)[bucket][label] += count
    known = set(retries)
    for digest, kind in _retried_guarded(cursor):
        if digest not in known:
            in_flight["guarded"][kind] += 1
    return in_flight, live


def journal_evidence(cursor, appended) -> dict:
    """The entries since the fenced head that say a guarded effect began: a send begun for anything but an address-change
    confirmation (its key names the approved message, resolved here and never printed; a key that names none is
    guarded) and a community grant. A restrictive entry (a revocation, a restriction, an erasure) is neither."""
    refs, unresolved, grants = [], 0, 0
    for entry in appended:
        if entry.kind == "send_begun":
            named = SEND_KEY.fullmatch(entry.key)
            if named:
                refs.append(named.group(1))
            else:
                unresolved += 1
        elif (
            entry.kind == "community_effect" and entry.data.get("operation") == "grant"
        ):
            grants += 1
    identity, _ = _identity_parts(cursor)
    exempt_refs = set()
    if refs and identity != "false":
        cursor.execute(
            "SELECT m.send_ref::text FROM correspondence_approvedmessage m "  # noqa: S608
            f"WHERE m.send_ref::text = ANY(%s) AND ({identity})",
            [sorted(set(refs))],
        )
        exempt_refs = {value for (value,) in cursor.fetchall()}
    exempt = sum(1 for ref in refs if ref in exempt_refs)
    return {
        "sends": {"exempt": exempt, "guarded": len(refs) - exempt + unresolved},
        "community_grants": grants,
    }


def evidence_since(cursor, baseline, appended) -> dict:
    """What was created after the fence in each evidence table, and the guarded ledger rows still in flight, by class and
    label: counts, never rows (module docstring, dy7.16.3)."""
    evidence = baseline["evidence"]
    max_ids = evidence["max_ids"]
    since = baseline["ledger"]["fenced_at"]
    identity, join = _identity_parts(cursor)
    found = {name: _buckets() for name in EVIDENCE_SOURCES}
    if _exists(cursor, "correspondence_outboundmessage"):
        _outbound_since(
            cursor,
            max_ids["outbound_message"],
            found["outbound_message"],
            identity,
            join,
        )
    if _exists(cursor, "agreements_envelopeattempt"):

        def envelope(step, orphan):
            # A cancel is an effect the guard never holds; an orphan row records a match, not a call.
            if orphan:
                return "allowed", "orphan_found"
            label = _known(step, ("create", "distribute", "cancel"))
            return ("allowed" if label == "cancel" else "guarded"), label

        _count_since(
            cursor,
            "SELECT step, outcome = 'orphan_found', count(*) FROM agreements_envelopeattempt "
            "WHERE id > %s GROUP BY 1, 2",
            [max_ids["envelope_attempt"]],
            found["envelope_attempt"],
            envelope,
        )
    if _exists(cursor, "agreements_countersignclaim"):
        _count_since(
            cursor,
            "SELECT count(*) FROM agreements_countersignclaim WHERE id > %s",
            [max_ids["countersign_claim"]],
            found["countersign_claim"],
            lambda: ("guarded", "claim"),
        )
    if _exists(cursor, "provisioning_provisioningattempt"):
        _count_since(
            cursor,
            "SELECT step, count(*) FROM provisioning_provisioningattempt WHERE id > %s GROUP BY 1",
            [max_ids["provisioning_attempt"]],
            found["provisioning_attempt"],
            lambda step: (
                ("guarded", "create") if step == "create" else ("allowed", "read")
            ),
        )
    if _exists(cursor, "provisioning_credentialsetup"):
        _count_since(
            cursor,
            "SELECT id > %(max_id)s, state, count(*) FROM provisioning_credentialsetup "
            "WHERE id > %(max_id)s OR (updated_at >= %(since)s::timestamptz AND state = ANY(%(older)s)) "
            "OR (mode = ANY(%(rounds)s) AND set_started_at >= %(since)s::timestamptz) "
            "GROUP BY 1, 2",
            {
                "max_id": max_ids["credential_setup"],
                "since": since,
                "older": list(SETUP_OLDER_EFFECT),
                "rounds": list(SETUP_WORKER_ROUND_MODES),
            },
            found["credential_setup"],
            lambda new, state: (
                ("allowed", "opened")
                if new and state in SETUP_NOT_AN_EFFECT
                else ("guarded", "advanced")
            ),
        )
    in_flight, live = _ledger_running_since(cursor, evidence["retries"], identity, join)
    found["ledger_in_flight"], found["ledger_running_live"] = in_flight, live
    shown = {name: _shown(buckets) for name, buckets in found.items()}
    shown["journal"] = journal_evidence(cursor, appended)
    return shown


def effects(cursor, baseline=None) -> dict:
    cursor.execute(
        """
        SELECT count(*),
               count(*) FILTER (WHERE status = 'queued'),
               count(*) FILTER (WHERE status = 'running' AND lease_expires_at > now()),
               count(*) FILTER (WHERE status = 'running' AND (lease_expires_at IS NULL OR lease_expires_at <= now())),
               count(*) FILTER (WHERE status = 'uncertain'),
               count(*) FILTER (WHERE status = 'held'),
               count(*) FILTER (WHERE status = 'done'),
               coalesce(max(id), 0),
               to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')
          FROM workflow_pendingaction
        """
    )
    rows, queued, live, expired, uncertain, held, done, max_id, now = cursor.fetchone()
    head, journal_open, since_journal, appended = journal_state(baseline)
    facts = {
        "ledger": {
            "rows": rows,
            "queued": queued,
            "running_live_lease": live,
            "running_expired_lease": expired,
            "uncertain": uncertain,
            "held": held,
            "done": done,
            "max_id": max_id,
            "db_now": now,
        },
        "uncertain": uncertain_sets(cursor, journal_open),
        "journal": head,
    }
    if baseline is None:
        facts["evidence"] = evidence_baseline(cursor)
    else:
        facts["since"] = {
            "ledger": ledger_since(cursor, baseline),
            "journal": since_journal,
            "evidence": evidence_since(cursor, baseline, appended),
        }
    return facts


def roles(cursor) -> dict:
    configured = dict(settings.CATALYST_DB_ROLES)
    keys = sorted(configured)
    cursor.execute(
        f"""
        SELECT k.key, r.oid IS NOT NULL, {", ".join(f"coalesce(r.{flag}, false)" for flag in ROLE_FLAGS)}
          FROM unnest(%s::text[], %s::text[]) AS k(key, name)
          LEFT JOIN pg_roles r ON r.rolname = k.name
        """,
        [keys, [configured[key] for key in keys]],
    )
    found = {
        key: {"exists": exists, **dict(zip(ROLE_FLAGS, flags))}
        for key, exists, *flags in cursor.fetchall()
    }
    facts = {
        "roles": found,
        "contract": {},
        **{key: {} for key in READ_ONLY_ROLE_KEYS},
        "member_of": {},
    }
    if not all(found[key]["exists"] for key in keys):
        return facts  # the judge refuses a missing role; the grants cannot be asked of a role that does not exist
    app, owner, retention = (configured[key] for key in ("app", "owner", "retention"))
    facts["current_user_is_app"] = _scalar(cursor, "SELECT current_user = %s", [app])
    cursor.execute(
        """
        SELECT NOT pg_has_role(%(app)s, %(owner)s, 'MEMBER'),
               NOT pg_has_role(%(app)s, %(retention)s, 'MEMBER'),
               NOT has_schema_privilege(%(app)s, 'public', 'CREATE'),
               coalesce(has_table_privilege(%(retention)s, to_regclass('public.catalyst_retention_review_facts'), 'SELECT'), false),
               NOT coalesce(has_table_privilege(%(app)s, to_regclass('public.catalyst_retention_review_facts'), 'SELECT'), false),
               NOT coalesce(has_table_privilege(%(retention)s, to_regclass('public.catalyst_retention_review_facts'), 'UPDATE'), false),
               coalesce(has_table_privilege(%(app)s, to_regclass('public.correspondence_mailerasurescope'), 'SELECT'), false),
               NOT coalesce(has_table_privilege(%(app)s, to_regclass('public.correspondence_mailerasurescope'), 'INSERT,UPDATE,DELETE'), false),
               NOT coalesce(has_table_privilege(%(retention)s, to_regclass('public.correspondence_mailerasuredecision'), 'INSERT,UPDATE,DELETE'), false)
        """,
        {"app": app, "owner": owner, "retention": retention},
    )
    names = (
        "app_not_owner_member",
        "app_not_retention_member",
        "app_no_schema_create",
        "retention_reads_review_facts",
        "app_cannot_read_review_facts",
        "retention_cannot_update_review_facts",
        "app_reads_erasure_scope",
        "app_cannot_write_erasure_scope",
        "retention_cannot_write_erasure_decision",
    )
    facts["contract"] = dict(zip(names, cursor.fetchone()))
    # The read-only roles (the django_history observer's `source`, dy7.9.2, and each capture producer's own, dy7.9.3) read
    # by column grant and may never write: table counts, asked of each by the same query.
    for key in READ_ONLY_ROLE_KEYS:
        cursor.execute(
            """
            SELECT count(*) FILTER (WHERE has_any_column_privilege(%(role)s, c.oid, 'SELECT')),
                   count(*) FILTER (WHERE has_table_privilege(%(role)s, c.oid, 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
                                       OR has_any_column_privilege(%(role)s, c.oid, 'INSERT,UPDATE'))
              FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
            """,
            {"role": configured[key]},
        )
        readable, writable = cursor.fetchone()
        facts[key] = {
            "readable_tables": readable,
            "writable_tables": writable,
            "schema_create": _scalar(
                cursor,
                "SELECT has_schema_privilege(%s, 'public', 'CREATE')",
                [configured[key]],
            ),
        }
    # A role that is a member of another Catalyst role inherits its grants: only the owner may stand above the rest.
    cursor.execute(
        """
        SELECT a.key, array_agg(b.key ORDER BY b.key)
          FROM unnest(%(keys)s::text[], %(names)s::text[]) AS a(key, name)
          JOIN unnest(%(keys)s::text[], %(names)s::text[]) AS b(key, name)
            ON a.key <> b.key AND pg_has_role(a.name, b.name, 'MEMBER')
         GROUP BY a.key
        """,
        {"keys": keys, "names": [configured[key] for key in keys]},
    )
    facts["member_of"] = {key: members for key, members in cursor.fetchall()}
    return facts


def _scalar(cursor, sql, params=None):
    cursor.execute(sql, params)
    return bool(cursor.fetchone()[0])


def custody() -> dict:
    from config import system_health

    parts = {}
    for name, health in (
        ("custody", system_health.custody_health),
        ("journal", system_health.journal_health),
    ):
        report = health()
        parts[name] = {
            "configured": bool(report.get("configured")),
            "anomalies": sorted(report.get("anomalies", [])),
        }
    return {
        "parts": parts,
        "anomalies": sorted(
            f"{part}.{code}"
            for part, value in parts.items()
            for code in value["anomalies"]
        ),
    }


def publication() -> dict:
    """The directory the onboarding guard reads receipts from, as this process sees it. Absent is the fail-closed mode:
    the guard then waits and holds every discovered or held effect and never dispatches one on a missing receipt."""
    from workflow import onboarding_guard

    directory = onboarding_guard.DIRECTORY
    try:
        meta = os.lstat(directory)
    except FileNotFoundError:
        return {
            "directory_present": False,
            "trusted": False,
            "hold_marker": False,
            "receipts": 0,
            "guard_hold": False,
        }
    except OSError:
        return {
            "directory_present": True,
            "trusted": False,
            "hold_marker": False,
            "receipts": 0,
            "guard_hold": True,
        }
    present = stat.S_ISDIR(meta.st_mode) and not stat.S_ISLNK(meta.st_mode)
    trusted = (
        present
        and meta.st_uid == onboarding_guard.TRUSTED_UID
        and not meta.st_mode & 0o027
    )
    marker, receipts = False, 0
    if trusted:
        marker = os.path.lexists(directory / "IMMEDIATE_HOLD")
        try:
            receipts = sum(
                1 for entry in os.scandir(directory) if entry.name.endswith(".json")
            )
        except OSError:
            trusted = False
    return {
        "directory_present": True,
        "trusted": bool(trusted),
        "hold_marker": marker,
        "receipts": receipts,
        "guard_hold": onboarding_guard.hold_active(),
    }


def serving() -> dict:
    from config import system_health
    from config.management.commands.catalyst_release import receipt

    report = system_health.report()
    return {
        "receipt": receipt(),
        "heartbeat": {
            "configured": bool(report["worker"]["configured"]),
            "age_seconds": report["worker"]["age_seconds"],
        },
        "anomalies": sorted(
            f"{part}.{code}"
            for part, values in report.items()
            for code in values["anomalies"]
        ),
    }


def facts(section: str, baseline: str | None = None) -> dict:
    if section not in SECTIONS:
        raise ValueError("unknown readback section")
    if baseline is not None and section != "effects":
        raise ValueError("only the effects section takes a baseline")
    if section in ("custody", "publication"):
        with read_only():
            return custody() if section == "custody" else publication()
    with read_only() as cursor:
        if section == "serving":
            return serving()
        if section == "effects":
            return effects(cursor, parse_baseline(baseline) if baseline else None)
        return {"fence": fence, "roles": roles}[section](cursor)
