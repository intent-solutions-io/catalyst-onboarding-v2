# Inbox collector recovery runbook

| Field | Value |
|---|---|
| Document | 038-OD-OPNS-inbox-collector-recovery-runbook |
| Date | 2026-12-01 |
| Status | Proposed. Written from the code on `main` at `d957dfd` during the provider outage that began 2026-11-26 (bead `9kg.97`); not yet exercised against a real recovery. Section 7 lists what is unverified. |
| Applies to | The applicant mailbox collector (`correspondence.inbound.Collect`) in any live environment |
| Classification | Public repository: no hosts, addresses, credentials or mailbox values |

Every step that changes production is marked **WRITE** and needs the owner's go at that moment. Everything
else is read-only.

## 1. What an outage looks like

The mail provider's IMAP service is unreachable while SMTP still works. Outbound mail keeps flowing; inbound
replies wait in the mailbox, unread by Catalyst.

- Each pass fails with `unreachable`, adds one to the cursor's `consecutive_failures` and queues the next
  pass. After five failures in a row the retry interval becomes five minutes
  (`CATALYST_MAIL_COLLECT_FAILURE_LIMIT`). **`unreachable` never blocks the cursor**, however long it lasts.
- The cursor's state stays `ok`. Its position (`last_uid`) and its watermark (`complete_through_at`) do not
  move.
- **No staff item announces the outage.** It shows only in health: `correspondence_health` and
  `catalyst_health` report `collector.failing` and, once the watermark is older than three poll intervals,
  `collector.stale_watermark`. Without a scheduled health check nobody is told (bead `9kg.101`).
- Reminders, escalations and lapses whose due time is later than the watermark are deferred, so silence is
  never mistaken for "no reply". After six deferrals each opens a `collector_stale` staff item and keeps
  waiting.

How to tell, read-only: the first line of the status wrapper, or `correspondence_health` (the `collector`
section), or the cursor row on the staff queue (state, reason, watermark, failures).

## 2. The normal return (the mailbox keeps its UIDVALIDITY)

Nothing needs to be done. The next scheduled pass connects and collection resumes.

1. Passes run one poll interval apart (60 seconds by default), **50 messages per pass**
   (`CATALYST_MAIL_BATCH_SIZE`). A full batch does not trigger an immediate next pass, so a backlog of *n*
   messages takes about *n*/50 minutes.
2. The first pass that stores anything resets `consecutive_failures`, so `collector.failing` clears early.
3. The watermark moves only on a **complete** pass: 50 or fewer messages left, no overrun, no fetch failure.
   Until then `collector.stale_watermark` stays, and reminders and lapses stay deferred. That is the design:
   a reminder must not go out while the applicant's reply is still in the backlog.
4. Each stored reply is associated and trusted or held by the rule in force (`016` section 4 C; `037`).
5. After the first complete pass, deferred reminders, escalations and lapses look again on their next retry
   (ten minutes). Quiet hours and the minimum gap between reminders still apply. A case whose reply arrived in
   the backlog and was trusted is `reply_pending`, so its reminder is held and its lapse is cancelled.

**Order relative to the held-reply re-check (`037` section 4.3).** `correspondence_retrust` reads stored
columns and does not need the collector. Run it **before collection resumes, or as soon as it does**: a
released reply puts its questions in `reply_pending`, which holds their reminders. The returning backlog
does not protect replies that were collected and held before the outage.

### Recovery is finished when

- the cursor is `ok`, `blocked_reason` is empty, `consecutive_failures` is 0 and `complete_through_at` is
  within three poll intervals of now;
- `correspondence_health` reports none of `collector.blocked`, `collector.failing`,
  `collector.stale_watermark`, `collector.broken_chain`;
- the reply section shows the backlog's replies leaving `awaiting_processing`, and the reminder section shows
  no growing count of overdue reminders.

### Clean-up a person must do (WRITE: staff acknowledgements)

- The `collector_stale` items opened during the outage are **never resolved automatically**. Acknowledge them
  on the staff queue once recovery is finished.
- Read the cases whose replies arrived in the backlog before trusting the queue to be current.

## 3. The mailbox comes back with a different UIDVALIDITY

A provider that rebuilds or moves a mailbox may issue a new UIDVALIDITY. UIDs then mean nothing across the
change. What happens depends on how the cursor was started.

| Cursor | What the collector does | What you see |
|---|---|---|
| Normal (`start_mode` not `takeover`) | Re-walks the whole mailbox under the new validity. Messages already stored are recognised by their content digest and have no second effect. | State `resync`, a `mailbox_uidvalidity_changed` item, then back to `ok`. Acknowledge the item. |
| Takeover (the cursor was started at a chosen UID so that an earlier system's history is not read as new mail) | **Stops before reading anything.** A re-walk from UID 1 would store the earlier system's history as new applicant mail. | State `blocked`, `blocked_reason=takeover_uidvalidity_mismatch`, a `collector_blocked` item, no further pass queued. |

A takeover cursor in this state stays blocked until an operator restarts it at a position proved against the
new validity. That is section 4.

**Do not** run `correspondence_mailbox recover` on a takeover cursor. It refuses a blocked cursor, and on an
unblocked one it rewinds to UID 1 under the stored validity with no takeover guard, which would ingest the
earlier system's history.

**Do not** use the staff "restart collector" action for this block. It sets the state back to `ok` without
changing the stored validity, so the next pass blocks again.

## 4. Restarting a takeover cursor after a UIDVALIDITY change (WRITE; owner's go; get it right once)

`catalyst_mail_cursor_start --from-uid N --uidvalidity V --override`

- `V` is the mailbox's new UIDVALIDITY. `N` is the first UID, under `V`, that Catalyst should read.
- The command makes **no connection**. It does not check `V` or `N` against the server. A wrong `V` blocks
  the next pass with nothing read, which is recoverable. **A wrong `N` cannot be detected afterwards.**
- It refuses non-positive values, and refuses when a stored message location already exists at or after `N`
  under `V`.
- It sets the cursor to `V`, position `N - 1`, state `ok`, clears the block and the failure count, clears the
  watermark, opens a `mailbox_history_out_of_scope` item and queues a pass. It writes a log line naming the
  host user. It writes no application event and no journal entry, so record the act in the release notes
  (`032`).

### Choosing N

The two errors are not symmetric.

| Error | Effect | Detectable |
|---|---|---|
| `N` too early (before the original takeover boundary) | The earlier system's messages have no stored digest, so they are stored as new applicant mail: wrong replies on live cases. | Only by reading what was stored. |
| `N` too late | Mail before `N` is never read. The watermark passes it, and reminders and lapses treat those applicants as silent. | No. |
| `N` exactly at, or a little before, the first message Catalyst itself stored | Messages Catalyst already holds are recognised by digest (`duplicates_seen` rises, no second effect). Everything after them is read. | Yes: `duplicates_seen` equals the overlap. |

So the safe choice is: **`N` = the new UID of the earliest message Catalyst itself stored.** Everything from
there on is either already held (and deduplicated) or new. To find it:

1. Read-only, from the database: the earliest stored inbound message's `Message-ID`, internal date and size
   (the first row by stored location under the old validity).
2. Read-only, from the mailbox, with a client the owner already uses (webmail shows headers; an IMAP client
   can `EXAMINE` and `SEARCH HEADER Message-ID`): the mailbox's UIDVALIDITY (`V`) and the UID of that same
   message (`N`). Catalyst has no command that prints the server's values; they are read only inside a pass.
   A second IMAP login is an external act on the provider account and belongs to the owner.
3. Check the neighbours: the message after it in the mailbox should be the second one Catalyst stored. If the
   order does not match, or the message cannot be found, **stop and leave the cursor blocked** (`035` section
   8.1): no contiguous boundary can be proved, and a person must decide what to do with the mailbox.

Deduplication depends on the provider having preserved the message bytes. If it rewrote them (added headers,
re-encoded), the same `Message-ID` arrives with a different digest and is stored as a `message_id_conflict`
item, not associated. A burst of those right after the restart means exactly that; stop and read them before
going on.

### After the restart

- Watch the first passes: `duplicates_seen` should rise by the number of messages Catalyst already held, then
  stop rising.
- Then section 2 applies (backlog, watermark, reminders, clean-up).
- The old `collector_blocked` item is not resolved by the command and has no resolution on the staff queue.
  It stays open until that is fixed (section 7).
- Acknowledge the new `mailbox_history_out_of_scope` item.

## 5. Other reasons a returning collector blocks at once

A provider that moves a mailbox to new hardware may also change what the collector connects to. These block
on the **first** occurrence and queue no further pass:

| `blocked_reason` | Likely cause after a provider move | Who acts |
|---|---|---|
| `tls_refused` | A new certificate that does not verify for the configured host | Owner: confirm the provider's host name; never switch verification off |
| `peer_refused` | The host resolves to an address outside the allowed set | Owner: host configuration change (WRITE) |
| `auth_failed` | The mailbox password or login changed | Owner: credential change (WRITE, secret rotation per `027`) |
| `not_configured`, `takeover_cursor_not_set` | Configuration lost in a redeploy | Owner: configuration (WRITE) |

`protocol_error` and `folder_missing` block after five failures in a row.

Once the cause is fixed, the staff "restart collector" action (WRITE) queues a pass again. It is the right
tool for these blocks, and the wrong one for `takeover_uidvalidity_mismatch`.

## 6. Every production write in this runbook

Each needs the owner's go when it is done: `catalyst_mail_cursor_start --override`; the staff restart action;
any host, credential or environment change; any redeploy; any external IMAP login to the provider;
`correspondence_retrust --apply`; staff acknowledgements and pauses.

## 7. Not verified, and gaps found while writing

- This runbook has not been exercised against a real recovery. The takeover block and restart are covered by
  synthetic tests only (`tests/test_legacy_mailbox_takeover.py`, `tests/test_mailbox_takeover.py`).
- Whether the provider's migration preserves message bytes, internal dates and UID order is unknown.
- No command prints the server's UIDVALIDITY, UIDNEXT or the UID of a given `Message-ID`, and
  `catalyst_mail_cursor_start` has no dry run. A read-only inspection command would remove the riskiest
  manual step in section 4.
- `collector_blocked` has no staff resolution, so the item outlives a takeover restart.
- `correspondence_mailbox recover` has no takeover guard.
- An `unreachable` outage opens no staff item; only a scheduled health check reveals it (bead `9kg.101`).
