# Inbox collector recovery runbook

The A09 owner directive governs consequential use of mail and two-destination changes. See the
[action and evidence matrix in report 099](000-aars/099-AA-AACR-remediation-a09-mail-trust-and-recovery.md).
Deployment and effective production policy are recorded separately.

This runbook describes collector recovery. Live operation requires the applicable release or incident authority under 009 §2.2 and 011 §4.6.

| Field | Value |
|---|---|
| Document | 038-OD-OPNS-inbox-collector-recovery-runbook |
| Date | 2026-12-01 (section 9 added 2026-12-13) |
| Status | Proposed. Written from the code on `main` at `a8eeea2` during the provider outage that began 2026-11-26 (bead `9kg.97`) and reviewed against the code by the operations specialist. **Not exercised against a real recovery.** Section 8 lists what is unverified. |
| Applies to | The applicant mailbox collector (`correspondence.inbound.Collect`) in any live environment |
| Classification | Public repository: no hosts, addresses, credentials or mailbox values |

Every step that changes production is marked **WRITE** and needs the owner's go at that moment. Reads of
production database rows or of the provider mailbox are outside the standing host preflight (`032` section 2.1
reads neither); they are run by the owner or under the owner's explicit go. Never paste a Message-ID, a
subject or an address into a bead, a pull request or this repository: record only UIDs, the UIDVALIDITY and
counts.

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
  never mistaken for "no reply". Each retries every ten minutes; on its sixth look, after five counted
  deferrals, it opens a `collector_stale` staff item and keeps waiting.
- Filing copies of sent mail and reconciling uncertain sends also need IMAP, so those wait too.

How to tell, read-only: the first line of the status wrapper, `correspondence_health` (the `collector`
section), or the cursor row on the staff queue (state, reason, watermark, failures).

## 2. Decide which case you are in

| What the cursor shows once IMAP answers again | Case | Go to |
|---|---|---|
| State `ok`, failures back to 0, `last_uid` rising | The mailbox kept its UIDVALIDITY | Section 3 |
| State `resync`, a `mailbox_uidvalidity_changed` item | UIDVALIDITY changed on a normal cursor | Section 4 |
| State `blocked`, `blocked_reason=takeover_uidvalidity_mismatch` | UIDVALIDITY changed on a takeover cursor | Sections 4 and 5 |
| State `blocked`, any other reason | Something else changed at the provider | Section 6 |

## 3. The normal return (the mailbox kept its UIDVALIDITY)

Nothing needs to be done to the collector. The next scheduled pass connects and collection resumes.

1. Passes run one poll interval apart (60 seconds by default), **50 messages per pass**
   (`CATALYST_MAIL_BATCH_SIZE`). A full batch does not trigger an immediate next pass, so a backlog of *n*
   messages takes about *n*/50 minutes.
2. Any pass that does not fail resets `consecutive_failures`, so `collector.failing` clears on the first one.
3. The watermark moves only on a **complete** pass: 50 or fewer messages left, no overrun, no fetch failure.
   Until then `collector.stale_watermark` stays, and reminders and lapses stay deferred. That is the design:
   a reminder must not go out while the applicant's reply is still in the backlog.
4. Each stored reply is associated, then trusted or held, by the rule in force (`016` section 4 C; `037`).
5. After the first complete pass, deferred reminders, escalations and lapses look again on their next retry.
   Quiet hours and the minimum gap between reminders still apply. A trusted backlog reply puts its questions
   in `reply_pending`, which holds their reminders; a lapse is cancelled because a trusted message from the
   applicant now exists after the lapse was scheduled.

**The held-reply re-check comes first (`037` sections 4.3 and 6).** `correspondence_retrust` reads stored
columns and does not need the collector. Run its dry run, show the owner the count, then `--apply
--approval-ref <reference>` (**WRITE**) **before collection resumes, or as soon as it does**: a released
reply holds the reminders for its questions, and the returning backlog does not protect replies that were
collected and held before the outage. At reply-reading activation level 2 every released reply whose reading
satisfies all its questions continues at once, unread by a person; `037` section 6 describes releasing at
level 1 first.

### Recovery is finished when

- the cursor is `ok`, `blocked_reason` is empty, `consecutive_failures` is 0, `complete_through_at` is within
  three poll intervals of now, and `complete_through_uid` is not below `last_uid`;
- `correspondence_health` reports none of `collector.blocked`, `collector.failing`,
  `collector.stale_watermark`, `collector.broken_chain`;
- the reply section shows the backlog's replies leaving `awaiting_processing`, and the reminder section shows
  no growing count of overdue reminders.

### Clean-up a person must do (WRITE: staff acknowledgements)

- With `CATALYST_ITEM_RESOLVER_ENABLED=true` the `collector_stale` items opened during the outage close by themselves
  once the collector is healthy again, those of an unsigned agreement's lapse row since bbl.25.1. One whose row has failed
  or is uncertain stays open. Acknowledge what is left on the staff queue once recovery is finished.
- Until then such an item holds a question, the NDA and each later step of its case, because a reply or a withdrawal
  may be sitting uncollected. Cases without such an item go on. If nothing may leave during an outage, set the
  operator hold.
- Read the cases whose replies arrived in the backlog before trusting the queue to be current.

## 4. The mailbox comes back with a different UIDVALIDITY

A provider that rebuilds or moves a mailbox may issue a new UIDVALIDITY. UIDs then mean nothing across the
change. What happens depends on how the cursor was started.

| Cursor | What the collector does | What you see |
|---|---|---|
| Normal (`start_mode` not `takeover`) | Re-walks the whole mailbox under the new validity. A message already stored is recognised by its content digest (a headers-only one by Message-ID, size and internal date) and has no second effect. | State `resync`, a `mailbox_uidvalidity_changed` item, then back to `ok`. Acknowledge the item. |
| Takeover (the cursor was started at a chosen UID so that an earlier system's history is not read as new mail) | **Stops before reading anything.** A re-walk from UID 1 would store the earlier system's history as new applicant mail. | State `blocked`, `blocked_reason=takeover_uidvalidity_mismatch`, a `collector_blocked` item, no further pass queued. |

A takeover cursor in this state stays blocked until an operator restarts it at a position proved against the
new validity. That is section 5.

**Do not** run `correspondence_mailbox recover` on a takeover cursor. It refuses a blocked cursor (its
refusal text names the restart action, which is the wrong tool for this block), and on an unblocked one it
rewinds to UID 1 with no guard on the rewind, which would ingest the earlier system's history.

**Do not** use the staff "restart collector" action for this block. It sets the state back to `ok` without
changing the stored validity, so the next pass blocks again.

## 5. Restarting a takeover cursor after a UIDVALIDITY change (WRITE; owner's go)

`catalyst_mail_cursor_start --from-uid N --uidvalidity V --override`

**There is no supported correction once a pass has read mail under `V`.** Prove `N` before running it.

- Run it **only** when the cursor is `blocked` with `takeover_uidvalidity_mismatch` or
  `takeover_cursor_not_set`. On a cursor that is still running, a pass in flight could write its own position
  over the new one.
- For `takeover_cursor_not_set` the position is proved the same way when Catalyst already holds mail from
  this mailbox. When it holds none, there is no stored run to anchor in: that is the first takeover, and its
  boundary is the handover procedure of `035` section 8.1, a separate act with its own go, not this runbook.
- `V` is the mailbox's new UIDVALIDITY. `N` is the first UID, under `V`, that Catalyst should read.
- The command makes **no connection**. It does not check `V` or `N` against the server. A wrong `V` blocks
  the next pass with nothing read, which is recoverable. **A wrong `N` cannot be detected by the code.**
- Its one refusal for a position (a stored location already exists at or after `N` under `V`) cannot fire
  after a reset, because nothing is stored under the new `V` yet. It protects nothing here.
- It sets the cursor to `V`, position `N - 1`, state `ok`, clears the block and the failure count, clears the
  watermark, opens a `mailbox_history_out_of_scope` item and queues a pass unless one is already queued or
  running. It writes a log line naming the host user, no application event and no journal entry: record the
  act in the private operations record.

### What a wrong N does

| Error | Effect |
|---|---|
| `N` before the original takeover boundary | The earlier system's messages have no stored digest, so they are stored as new mail. Any that thread to a known Message-ID from the verified address are trusted, can reopen a lapsed case, and at activation level 2 can be read and applied with nobody looking (`037`). |
| `N` after the first unread message | The mail before `N` is never read. The watermark passes it, and reminders and lapses treat those applicants as silent. Nothing detects it. |
| `N` anywhere inside the mail Catalyst already stored | Safe. Stored messages are recognised and have no second effect; everything after them is read. |

### Choosing N: inside what Catalyst already holds, near its end

Catalyst stored a contiguous run of messages from the original takeover boundary up to the outage. Every
position inside that run is safe, and the further from its start the further from the earlier system's
history. So:

1. From the database (read-only, owner's go): the stored messages in stored order, with each one's
   Message-ID, internal date and size. Keep the list off any public surface.
2. From the mailbox, without changing it: the new UIDVALIDITY (`V`) and the new UID of each of those
   messages. Use an IMAP client that opens the folder with `EXAMINE` and fetches with `BODY.PEEK` or headers
   only. **Webmail is not read-only: opening a message marks it seen.** A second IMAP login is an act on the
   provider account and belongs to the owner. Catalyst has no command that prints the server's values; they
   are read only inside a pass.
3. Check the whole mapping, not one pair:
   - every stored message is found, and the new UIDs are in the same order as the stored order;
   - internal dates do not decrease along the new UIDs across the stored run and into the outage window;
   - every message newer than the last stored one has a UID above that message's new UID;
   - the number of messages between the first and the last stored one matches what Catalyst holds, allowing
     only for messages that staff knowingly moved or deleted.
4. If all of that holds, **`N` = the new UID of about the fifth-latest stored message.** An error of a few
   positions either way still lands inside stored mail.
5. If any check fails, or a message cannot be found, **stop and leave the cursor blocked** (`035` section
   8.1): no contiguous boundary can be proved, and a person must decide what to do with the mailbox.

### Doing it

1. Stop the worker (**WRITE**), so the queued pass waits.
2. Run the command (**WRITE**).
3. Read the cursor back: `uidvalidity` is `V`, `last_uid` is `N - 1`, state `ok`, `start_mode` `takeover`.
4. Start the worker (**WRITE**).

### Checking it worked

- Among the locations stored under `V`, **none at or below the last stored message's new UID may be marked
  `new`.** Every one of those must be `digest` or `metadata` (recognised). `duplicates_seen` is cumulative,
  counts digest matches only and is not reset by the command, so do not judge by it.
- A `new` location in that range means a message Catalyst did not hold was ingested: either earlier-system
  history, or the provider rewrote the message bytes so a stored message no longer matches. The same
  Message-ID with different bytes shows as a `message_id_conflict` item and is not associated.
- If that happens: stop the worker (**WRITE**), pause automation for each application a wrongly stored
  message was attached to (**WRITE**), and resolve each on the staff queue (dismiss or mark as spoofed).
  Stored locations are insert-only; nothing is deleted. Then decide with the owner how to continue.
- After a clean start, check per `035` section 8.1: no duplicate reply, welcome or signing request went out,
  the pauses that existed are still in place, and replies to first-generation threads still associate.
- Then section 3 applies (backlog, watermark, reminders, clean-up).
- The old `collector_blocked` item is not resolved by the command, and the restart action that would resolve
  it is refused once the cursor is no longer blocked. It stays open until that gap is closed (section 8).
- Acknowledge the new `mailbox_history_out_of_scope` item.

## 6. Other reasons a returning collector blocks at once

A provider that moves a mailbox to new hardware may also change what the collector connects to. These block
on the **first** occurrence and queue no further pass:

| `blocked_reason` | Likely cause after a provider move | Who acts |
|---|---|---|
| `tls_refused` | A new certificate that does not verify for the configured host | Owner: confirm the provider's host name; never switch verification off |
| `peer_refused` | The host resolves to an address outside the allowed set | Owner: host configuration change (WRITE) |
| `auth_failed` | The mailbox password or login changed | Owner: credential change (WRITE, secret rotation per `027`) |
| `not_configured` | Mail configuration missing after a redeploy | Owner: configuration (WRITE) |
| `takeover_cursor_not_set` | The takeover setting is on but the cursor was not started by `catalyst_mail_cursor_start` (for example a cursor recreated after a restore) | Owner: section 5 when Catalyst already holds mail from the mailbox, otherwise the first-takeover procedure of `035` section 8.1; the restart action only blocks again |

`protocol_error` and `folder_missing` block after five failures in a row.

Once the cause is fixed, the staff "restart collector" action (WRITE) queues a pass again and resolves the
cursor's open items. It is the right tool for `tls_refused`, `peer_refused`, `auth_failed` and
`not_configured`, and the wrong one for the two takeover reasons.

### The same outage stops new mailboxes (one-time-password welcome)

The one-time-password welcome sets a password at the mail host and then checks it with an IMAP login as the new
mailbox. A production read on 2026-12-02 (codes and counts only) showed requests of applicants who had signed
both agreements stopped at `provisioning_setup_needs_staff`: with IMAP closed, each of the three allowed rounds
ended `login_check_imap_unreachable` within a minute.

Since bead `catalyst-v2-9kg.110` the action first asks whether the IMAP host answers: one connection, no
credential, every 15 minutes while a round waits. While the host does not answer, no password is set and no
round is used: the action waits `CATALYST_SETUP_OUTAGE_RETRY_SECONDS` (15 minutes) and asks again, and the
application's history carries one `provisioning_welcome_password_waiting` event for the round. Two limits:

- A round still waiting `CATALYST_SETUP_OUTAGE_WAIT_SECONDS` (14 days) after it was opened is cancelled and the
  staff item opens. Before that, a round waiting longer than the backlog target raises the health signal
  `provisioning.setup_waiting_for_login_host`; no staff item is open while it waits.
- The probe only shows that the host accepts a session. A host that answers it and then drops the login ends
  the round as before (a password was set, one round is used).

A host that answers with a certificate that does not verify is not an outage: the round runs and ends as it
always did. A host that accepts the connection and ends the handshake is treated as not answering.

For a request the outage already stopped, `provisioning_setup_resume` (dry run by default; `--apply
--approval-ref LABEL` is a WRITE and the owner's go) opens one new round and resolves the item as
`resumed_after_outage`. It acts only on a request whose newest round ended because the login host did not
answer (superseded with that code, or cancelled at the waiting limit). It leaves alone: a request not awaiting
setup, one on the checklist method, one staff stopped, one with a round in progress, one with no open item, one
that stopped for any other reason, a paused or closed application, one with an open hard bounce or changed
prerequisites, and one whose verified address is no longer usable. The round it opens is one beyond the bounded
rounds, once per run. That round waits by itself while the host is still down, so the command may be run before
IMAP returns. A mailbox finished while the provider serves webmail only works in webmail at once and in a mail
client when the provider reopens IMAP.

## 7. Every production write in this runbook

Each needs the owner's go when it is done: `correspondence_retrust --apply`; `provisioning_setup_resume
--apply`; `provisioning_link_reissue --apply`; a change to `CATALYST_PROVISIONING_CREDENTIAL_MODE` or `CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS` (section 9); `catalyst_record_applicant_instruction --apply`; stopping and starting the worker; `catalyst_mail_cursor_start --override`; the staff restart action; any host, credential or
environment change; any redeploy; any IMAP login to the provider; staff acknowledgements, resolutions and
pauses. Reads of the production database and of the mailbox are not writes but are still the owner's to run
or approve.

### Recording an applicant's pause or withdrawal received outside the onboarding mailbox (WRITE; owner's go)

Use `catalyst_record_applicant_instruction` when an applicant tells the owner to pause or withdraw by any route Catalyst
does not read (the owner's own mailbox, a call, a message elsewhere). Until it is recorded, the reminders, the lapse and
the signing mail go on. Run the dry run first (`--case <CAT-XXXX-XXXX> --instruction pause|withdraw --evidence-ref
<locator> --received-at <ISO date> --reason "<short note>"`): it prints the stage, whether the case is paused, the live
unsigned agreements and the queued signing follow-ups, and writes nothing. `--apply --approval-ref <reference>` then
records it in one transaction. `pause` is the staff pause step; `withdraw` is the native closure as withdrawn (unsigned
agreements are cancelled at the provider through the ledger, the signing reminder and lapse are cancelled, access is
revoked, a signed agreement is left alone). The evidence reference is a locator, never message content: a value with a
space, a newline or an at-sign is refused. The event `applicant_instruction_recorded` carries the locator, the received
date, the approval reference and `legal_effect: not_determined`: the command decides no legal question (for example
whether an NDA is terminated, or on what date); that stays with counsel. It sends nothing to the applicant. It is
attributed to `owner_command:record_applicant_instruction` (never a staff account or Bob), is owner-only (it is not in
Bob's standing backfill allow-list), and repeating the same case, instruction and locator changes nothing
(`already_recorded`). A terminal case is refused (`already_closed`). A withdrawal (not a pause) is also refused while an
identity hold is open on the case (`refused_identity_hold`; resolve the hold first). The apply runs under a five-second
lock timeout and answers `refused_lock_timeout` if the case is busy: run it again. A pause it records is attributed to
the owner command, so staff cannot lift it alone: lifting it needs the same decision-maker review and resume note as a
system pause, and a restore replays it with the same attribution.

## 8. Not verified, and gaps found while writing

- This runbook has not been exercised against a real recovery. The takeover block and restart are covered by
  synthetic tests only (`tests/test_legacy_mailbox_takeover.py`, `tests/test_mailbox_takeover.py`).
- Whether the provider's migration preserves message bytes, internal dates and UID order is unknown.
- No command prints the server's UIDVALIDITY, UIDNEXT or the UID of a stored message, and
  `catalyst_mail_cursor_start` has no dry run and no check against the server. A read-only inspection command
  that maps stored messages to server UIDs would remove the riskiest manual step in section 5.
- A wrong `--override` has no rollback once a pass has read.
- `collector_blocked` cannot be resolved after a takeover restart.
- `correspondence_mailbox recover` has no guard against rewinding a takeover cursor.
- UIDs reused under an unchanged UIDVALIDITY (a mailbox restored from a backup) are not detected; the
  watermark could advance over them.
- An `unreachable` outage opens no staff item; only a scheduled health check reveals it (bead `9kg.101`).
- The one-time link welcome of section 9 has run only in synthetic tests. Gate a is complete. The owner approved the
  content of the wording on 2026-12-17, but the exact version is not yet published or approved, and no rehearsal,
  release, canary or flip has happened. A read-only receipt of 2026-12-18 shows production still emails the password
  (`039` section 11).

## 9. The one-time link welcome: rollout gates, abort and rollback (bbl.14)

Owner decision of 2026-12-11 (`011`, "Owner decision on credential delivery by one-time link"): the welcome carries a
one-time expiring link instead of the mailbox password, and the link's page shows the password once. The code is in the
repository and inert while `CATALYST_PROVISIONING_CREDENTIAL_MODE` is not `one_time_link` and the canary list is empty.
Every gate after a is a separate act that needs the owner's go at that moment. As of 2026-12-18 gate a is complete
and gate b is half done: the owner approved the wording's content (bead `bbl.14`), and the exact version still has to
be published and approved.

**Gates a to g, in order** (the same letters as report 147).

- **a. Build.** Slices 1 to 6 merged. Complete when the slice 6 pull request (#322) merges. Engineering only; it changes
  nothing in production.
- **b. Wording.** The draft `provisioning_welcome_link` version is published as a draft; the owner approves it with
  `approve_template_version` (class 4, `039` section 10). Until then a link round cancels the series before it sets
  a password or sends anything, and opens a staff item.

  The owner's approved wording is not in this repository. The deploy-window operator publishes it as the draft from
  private files (outside any checkout of this repository: a path inside it is refused) with the command below, run
  as the one-off command of the released image. Replace the placeholders with the private paths and the decision code
  the owner gave for the wording:

  ```text
  manage.py catalyst_load_private_template --key provisioning_welcome_link \
      --subject-file <private-dir>/subject.txt --text-file <private-dir>/welcome.txt --html-file <private-dir>/welcome.html \
      --bind FIRST_NAME=first_name --bind MAILBOX_ADDRESS=mailbox_address --bind PASSWORD_LINK=link
  ```

  Without `--apply` this is a dry run: it writes nothing and prints the key, the version number it would add, the
  content digest, the variables and the secret-bearing flag, never the wording. Run it first and read the variables
  (`first_name`, `link`, `mailbox_address`). Then run the same line with `--apply --approval-ref <decision code>`
  appended: it adds one draft version, not approved. A second `--apply` adds nothing (it matches the digest). It
  refuses, and writes nothing, for an unbound `{{TOKEN}}`, a password variable, a version that does not place the link
  in the text and in an href of the HTML, or a path inside the repository. Authoring comments in the HTML are removed
  first. The owner then approves that draft on the staff template screen (`approve_template_version`, which pins the
  digest: it must match the digest the command printed). The command never approves.
- **c. Rehearsal** on the dev-box staging with synthetic recipients: the whole path, including the browser check of the
  reveal page on a phone-sized screen. In the production layout it also checks that the web process holds no mail key and
  has no egress to the mail host, yet the reveal works; and a restore drill shows no revealable row.
- **d. Release** of the image through the release package (`032`). No setting changes with it. Then a 48-hour soak with
  production still on `one_time_password` and its welcomes unchanged.
- **e. Canary.** Name one synthetic recipient, the verified personal address of a synthetic case, in
  `CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS` in the parity profile (at most three entries; the custody wrapping key
  must be present in web and worker or both refuse to start). The profile is digest-bound, so change the JSON and its
  digest and recreate web and worker. Confirm the start-up line (`credential delivery mode in force`, with
  `link_canary_recipients=1`) in both and `credential_mode` in `catalyst_health`. Then, for that one case: open the link
  with GET twice (the page shows a button and consumes nothing), POST once (the password is shown once), log in to the
  mailbox over IMAP with the password shown, POST again (refused, the same answer as an unknown link), check that the
  sealed password is gone (`reveal_ciphertext` is NULL for the series), check that activation follows (the member is active
  and the ready welcome is queued), and read the web, worker and proxy logs for the case: no password, token or link in any
  of them.
- **f. Flip.** Change `CATALYST_PROVISIONING_CREDENTIAL_MODE` to `one_time_link` in the parity profile: the parity JSON and
  its digest change, and web and worker are **recreated**, not restarted (a restart keeps the old environment and the old
  profile). Confirm the effective mode in both running processes, not in the file: read the start-up log line of each, and
  run `catalyst_health` inside the live web and worker containers.
- **g. Watch the first ten members:** every link opened or re-sent, no staff item left open, no duplicate welcome, 5xx and 429
  responses on `/setup/`, and held rows. Bob's `provisioning_link_reissue` stays off until the acting CTO enables it after a
  dry-run census.

**Abort at once** (flip back, below) on any of: a reveal answering 5xx or a decrypt failure (`reveal_decrypt_failed`);
a link round held past the source-wait bound; any secret (a password, a token, a link) in a log; a duplicate welcome to
one person; two of the first ten links unopened at their expiry with no working re-send.

**Roll back.** Set `CATALYST_PROVISIONING_CREDENTIAL_MODE` back to `one_time_password` and remove any canary entries (the
parity JSON and its digest change; recreate web and worker). A link series already open finishes as a link series (the mode is fixed on its row), so web keeps the reveal
page and the custody wrapping key until none is live: `catalyst_health` reports `links_outstanding` 0. Never revert the
image while a link series is live: an older image has no reveal page, and reversing migration `provisioning/0011` destroys
the sealed passwords. Do not rotate the custody key while a link series is outstanding (`027`).

Recoveries during the rollout need no gate of their own beyond the owner's go for each write: an unopened link opens a
staff item, and `provisioning_link_reissue` (dry run by default; `--apply --approval-ref LABEL`; `--case` for a lost reveal
the member reported) sends a fresh link with a fresh password. A fourth recovery (bead 9kg.118) covers a link round that
was cancelled before any provider call only because no link welcome template was approved yet
(`no_approved_link_welcome_template`): once the owner approves the link welcome, the same command, and Bob when he runs it,
open one new series for that request; until then the outcome is `link_template_not_approved` and nothing is written.
The series bound on that reissue (`CATALYST_SETUP_INVITE_MAX_SERIES`) counts only rounds that may have reached the member
(bead 9kg.125). A round cancelled before any provider call for the missing template, and a round ended only by the
login-host outage with nothing sent, are not counted. Every other round counts, including any whose record is unclear.
