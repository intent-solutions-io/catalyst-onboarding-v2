# Production configuration

The [host proxy boot policy](proxy-boot/README.md) covers a delayed private
network after a host restart. Its installation is separate from the application
rollout and does not change the stack proxy or any route.

Production runs the base stack with the `parity.compose.yaml` overlay, which admits
the workflow through a mounted, digest-bound JSON file. The base stack alone is the
earlier wave-one configuration and does not serve applicants. The overlay does not approve models, templates, custody or case migration.
Those records and the provider canaries remain prerequisites to activation.

The operator supplies an absolute `CATALYST_PARITY_CONFIG` path and its SHA-256 as
`CATALYST_PARITY_SHA256`. The JSON has exactly two top-level keys: `decision` is `d54`
and `settings` holds the deployment values permitted by `config/parity.py`.
Credentials never belong in this file. Provider credentials are mounted on the worker
and owner-run management container; the public web and fetcher do not receive them.

Use both the base Compose file and the overlay when rendering the candidate stack.
The host wrapper must retain its existing host-specific volumes, routing and backup
configuration. Validate that rendered configuration before recreating services.
The overlay requires the separate custody directories and per-process secret files
named in the YAML. An absent profile retains the base configuration; a wrong digest,
unknown setting or invalid provider target refuses startup.
Once the onboarding sources are set up ([request 141](../../000-docs/141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md),
step 4), two of their units name the same file and digest. Change them in the release that changes the profile.
The sources give the evidence for a mailbox release only in the release mode `automatic`, so once the
V2-records mode has ended (March 31, 2027), nobody can get a mailbox in the mode `owner`.

## Public evidence sources

Add `CATALYST_EVIDENCE_ALLOWED_HOSTS` to the reviewed worker profile for the exact
public hosts that approved evidence-source definitions may fetch. Each source still
requires its own recorded approval, path prefix, content types and redirect list.
Private addresses, estate hosts, fixture addresses and custom trust stores remain refused.

Include `evidence.compose.yaml` for the isolated fetcher. Set
`CATALYST_EVIDENCE_PARITY_CONFIG` and `CATALYST_EVIDENCE_PARITY_SHA256` to a separate
digest-bound profile containing **only** `CATALYST_EVIDENCE_ALLOWED_HOSTS`, with the
same host list. The fetcher rejects profiles containing model or other provider settings;
it receives no provider credentials or custody keys. Its existing egress proxy remains
mandatory, with TLS verification and address checks on every fetch and redirect.

Before enabling the overlay, populate the operator's existing egress deny file with
the estate's current domains. The enabled egress healthcheck refuses an empty or broken
deny file. Verify a bounded approved public fetch before opening production intake.

## Staff certificates

For a staff host with an existing certificate, include `staff-tls.compose.yaml` after
the base Compose definition. Set `CATALYST_STAFF_TLS_DIR` to the absolute private
directory containing `cert.pem` and `key.pem`, readable by the proxy's UID 10001.
The directory must already exist. The overlay mounts it read-only into the proxy
alone and selects file-backed TLS only for the named staff site. Public and alias
sites retain their internal upstream certificates. Without the overlay, staff TLS
also uses the existing internal-certificate default.

Render the combined Compose configuration into the host's reviewed stack file before
using the deployment adapters, which accept one `CATALYST_COMPOSE_FILE`. Preserve the
host's existing volume names, addresses, ports and other settings. Use the repository
Caddyfile directly: remove the old host-local positional certificate rewrite before
regenerating the stack. Selecting the second site is unsafe now that a public alias
site precedes the staff site.

Validate Caddy with the actual mounted certificate, then verify the staff hostname
and certificate from an authorized device after deployment. Certificate renewal must
reload the proxy to load renewed files. This setting does not widen staff access or
replace the host's certificate-renewal and device restrictions.

## MiniMax usage and pacing

Production has no application-imposed input, output, cumulative or per-minute token
limits. No `max_tokens` is sent to MiniMax. Returned token usage is still recorded;
unknown usage stays unknown. The provider's model/context limits and throttling apply.
Synthetic environments retain token-budget fixtures for regression checks.

Assessment rounds, reply interpretations and routine correspondence default to unlimited
cumulative usage. Request timeouts, finite retries and duplicate-send protection remain.

Set `CATALYST_MINIMAX_REQUESTS_PER_MINUTE` from the actual account allocation. It defaults
to zero, refusing activation until configured. The profile no longer accepts
`CATALYST_MINIMAX_TOKENS_PER_MINUTE`. A credential shared with another application needs
a reserved request-rate allocation or a shared upstream limiter; this PostgreSQL limiter
coordinates only workers using this Catalyst database.

Assessment, clarification-draft, checking and reply-interpretation calls share one request
bucket. Preflight checks delay jobs without spending a retry attempt. Every actual call,
including repairs, reserves a request immediately before dispatch. Reservations count
through the request timeout plus 60 seconds. SDK retries are disabled; the job ledger
controls finite retries.

A provider throttle creates a shared cooldown, honoring `Retry-After` and recognized
MiniMax throttle codes. A later, shorter response cannot shorten the cooldown. A
throttle never changes an applicant's qualification decision. Bounded individual
requests and duplicate-send protection remain in force.

## Cutover evidence

Verify the candidate commit's required CI and image checks, then the activated provider
paths from the deployed stack. Reconcile every imported open case before retiring its
old writer. Record deployment, provider and case-continuation evidence in Beads; a
passing synthetic test is not a live canary or a completed migration.

The two exact `/request-access/assets/select-services-partner-` URLs ending in
`e4897387bbdb.svg` and `c96bbd4b0d98.png` are served from packaged, unchanged official
artwork. Their filename digests and response ETags are pinned in
`applications/brand_assets.py`. The public and alias proxy sites admit those two paths
only. Verify their full SHA-256 values, MIME types and immutable cache headers through
the real Learn route before retiring its old upstream. Preserve these URLs and bytes
on rollback; revised artwork requires a new content-addressed URL.

## Receiver-initiated journal transfer

The existing `catalyst_journal_ship --to` is for a verified off-host filesystem mount.
Never point it at an ordinary local directory and call that off-host protection. For
the estate's receiver-initiated pull model, use the separate staged transfer path below.
Its deployment destination remains an operator input; these commands do not provision
SSH access, install a timer or prove the receiver's physical location.
Choose one shipping method per source journal. Disable its direct-shipping timer
before enabling the pull sequence; the two methods must not update the watermark
concurrently.

The receiver owns its credentials and storage. The production host receives no login
that can write or delete receiver history. Use authenticated, host-key-pinned SSH with
a dedicated forced command on the source, limited to preparation, exporting the two
named files and returning a receipt for acknowledgment. Do not give the pull key a
general shell, database access, provider credentials or source deletion capability.

1. On the source, create a private staging directory (0700) outside the journal,
   application checkout and backup archive. Provision its marker once with the standalone tool, as the
   directory's owner. In production `catalyst_journal_ship --provision` refuses a local directory
   (`destination_not_off_host`). `--source` is required and not read for this step:

   ```bash
   docker run --rm --network none --read-only --user "$(id -u):$(id -g)" -v "$STAGE:/stage:rw" \
     "$PINNED_IMAGE" python -m workflow.journal_pull --source /tmp --to /stage --provision
   ```

2. Run `manage.py catalyst_journal_transfer --stage STAGE`. This takes a chain-verified
   snapshot and writes `effects.jsonl` and `transfer.json` into STAGE. Its receipt says
   `staged`; neither this command nor copying these files clears the shipping alert.
3. From the independent receiver, pull those two files into a private staging directory.
   Use the same approved, digest-pinned application image to run the standalone receiver:

   ```bash
   # Both mount paths are receiver-local directories, precreated with mode 0700.
   # Provision once; omit --provision for each subsequent verified receive.
   docker run --rm --network none --read-only --user "$(id -u):$(id -g)" \
     -v "$RECEIVER_STAGE:/transfer:ro" -v "$RECEIVER_COPY:/copy:rw" \
     "$PINNED_IMAGE" python -m workflow.journal_pull \
     --source /transfer --to /copy --provision
   docker run --rm --network none --read-only --user "$(id -u):$(id -g)" \
     -v "$RECEIVER_STAGE:/transfer:ro" -v "$RECEIVER_COPY:/copy:rw" \
     "$PINNED_IMAGE" python -m workflow.journal_pull \
     --source /transfer --to /copy
   ```

   The receiver loads no production settings or secrets and connects to no database.
   It checks the complete journal chain, package digest and exact head. It refuses an
   export that lacks its previously received head or belongs to another lineage. It
   fsyncs and reads back the journal, compatible `head.json`, and `receipt.json` before
   returning the receipt with state `received`. An interrupted operation returns no
   success; the journal itself anchors recovery if it is ahead of the head file.
4. Only after successful receiver verification, return its exact `receipt.json` over the
   authenticated channel. On the source run
   `manage.py catalyst_journal_transfer --acknowledge RECEIPT_FILE`. The source requires
   the receipt to match its current pending export and still exist in its own chain.
   It cannot acknowledge a staged, superseded, altered or lost-tail export. Successful
   acknowledgment records the original export time, so replaying a receipt cannot
   refresh the health watermark and delayed transfer still shows its real age.
5. Run the receiver's complete pull/verify/acknowledge sequence every five minutes, with
   one timer owner and no overlapping invocation. The ratified journal lag page threshold
   is 15 minutes (033 Q9). Verify a successful copy and source readback, then induce a
   transfer failure and confirm the watermark does not advance and the existing health
   alert reports lag/staleness. Monitor the receiver's own failures independently.

The receipt protocol establishes content consistency. Receipt acknowledgment is an
operator privilege, not a cryptographic proof of a remote host's location or durability:
the host wrapper must accept receipts only from the authenticated receiver after its
successful command. Never fabricate a `received` receipt or acknowledge the source's
own staging files. Source staging and receipt files carry opaque references and digests;
keep them private and outside public logs.

Keep the receiver copy independent of the database-backup archive. Its `effects.jsonl`
and `head.json` remain compatible with `catalyst_restore --shipped-from`. Retained
receiver generations and pruning follow the separately approved retention policy;
production credentials must not gain authority over them. A lineage mismatch or lost
tail requires recovery from the receiver, or the existing explicit accepted-loss and
rebaseline procedure; no automatic rebaseline is provided here. Full off-host loss,
restore and alert drills remain deployment evidence, not claims made by unit tests.

### Restricted SSH transport

`workflow.journal_gateway` supplies the source gateway and receiver stream decoder.
Its version-one wire format is one JSON packet line followed by the exact journal
bytes. Metadata is limited to 4096 bytes; the journal has no transport size quota.
No remote filename or archive member is accepted. The full chain and digest are
checked before receiver staging changes, then the existing receive protocol persists
and reads back the independent copy before returning a receipt.

Install a dedicated source SSH key with `restrict` and a root-owned forced command.
The receiver alone holds the private key. The login must have no Docker-group access,
general sudo, writable wrapper/configuration, forwarding or other unrestricted key.
The forced command passes `SSH_ORIGINAL_COMMAND` as **one quoted operation argument**;
it must never evaluate it or use it as a container command. Only the exact strings
`export-v1` and `ack-v1` are accepted. Paths, image digest, container user and mounts
are fixed by the operator-owned wrapper, not by the SSH request or client environment.

The wrapper's fixed container invocation has this shape (replace the operator inputs
when provisioning; this is not an installation command):

```bash
# Wrapper-owned constants: approved image digest, journal volume, private staging path,
# and the uid:gid allowed to access only those mounts. No production env/secrets file.
exec /usr/bin/timeout --kill-after=5s 120s /usr/bin/docker run --rm -i \
  --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --user "$JOURNAL_UID_GID" --entrypoint python \
  --mount "type=volume,src=$JOURNAL_VOLUME,dst=/journal" \
  --mount "type=bind,src=$SOURCE_STAGE,dst=/stage" \
  "$PINNED_IMAGE" -m workflow.journal_gateway source \
  --journal /journal --stage /stage --operation="${SSH_ORIGINAL_COMMAND-}"
```

Provision the source stage as described above. The gateway loads no production
settings, opens no database and needs no provider or custody secret. An SSH transport
timeout must also terminate/clean its specific container; do not rely on killing the
Docker client alone to stop a daemon-managed container. The deployed wrapper must
use a unique container identity and bounded cleanup for that invocation.

On the receiver, precreate private, disjoint `/transfer` and `/copy` directories in
the isolated receiver container. Provision both once using the existing standalone
command (the reversed second invocation provisions staging, not another live journal):

```bash
python -m workflow.journal_pull --source /transfer --to /copy --provision
python -m workflow.journal_pull --source /copy --to /transfer --provision
```

For each serialized receiver cycle:

1. Pin the source host key, use the dedicated identity, batch mode and disabled
   forwarding. Request exactly `export-v1` over SSH and feed its stdout to the
   network-isolated receiver container's
   `python -m workflow.journal_gateway receive --stage /transfer --to /copy`.
2. Require **both** SSH and the receiver process to exit successfully (`pipefail` if
   piping). Save this invocation's returned receipt privately; never substitute a
   previous receipt when either process fails. A partial or corrupt stream cannot
   replace the receiver's copy. A source failure after emitting complete bytes may
   leave a valid copy, but still must not trigger acknowledgment from a failed cycle.
3. Only then request exactly `ack-v1`, sending that receipt on stdin and closing stdin.
   Require a successful source response. Failed acknowledgment leaves a durable
   receiver copy and the source alert outstanding; the next complete cycle may retry.

Keep a receiver-side lock across export, persistence and acknowledgment, and retain
the five-minute cadence and independent failure monitoring above. Local protocol
tests do not establish off-host custody, SSH restrictions, timer operation or recovery.
Those require the independently controlled destination and live host acceptance.

## Local alert rehearsal

Run `CATALYST_STACK_ENV=production bash scripts/alert_drill.sh` on the development
host to exercise the existing health and stale-check adapters against the production
image and Compose definition. Omitting the variable retains the staging drill.
Both modes refuse remote Docker contexts, a nonlocal daemon, and an existing production
stack or retained production journal before creating resources.

The production run uses synthetic credentials, loopback listeners and a separately
named, ownership-labelled external journal volume. It renders all required Compose
profiles, trusts only its local proxy's CA for the production probe, and verifies that
the unapproved intake answers 503 over valid TLS. Existing policy and unshipped-journal
warnings remain visible; worker recovery must return to that exact baseline. Unknown
baseline faults fail the run. Worker loss, overdue work, unresolved bounces, stopped
monitoring and content-free alert output are exercised using the recording stub.

This is local rehearsal evidence. No notification is delivered, no production timer is
installed, and no off-host recovery is demonstrated. Those checks remain open in
`catalyst-v2-9kg.78.4`; production restore and deploy drills also
remain unfinished. A passing local drill must not close these live acceptance gates.

### Application monitoring on the serving host

The host infrastructure timer checks container health, the public HTTP response and
disk space. The separate estate application-health timer runs the management health
report every 15 minutes. Its installer requires the dedicated application-health
receiver and the existing management wrapper. Installation, receiver provisioning
and notification routing require host authority. Preserve the infrastructure timer
and existing backup delivery. Verify that the application reporter sees the worker
heartbeat and collector watermark, and that the receiver observes the first two
scheduled reports. The documented grace period for the independent missing-check
alert is 45 minutes. Approve the exact set of standing findings before suppressing
any alerts.

The application timer reads the Django report. The host receipt checks additionally
require the reviewed `health.sh` and its sibling `health_receipts.py` on the host,
Python 3.11 or later, a recording-capable notification route and narrowly scoped
read access. Configure `CATALYST_BACKUP_RECEIPTS` for a trusted producer's receipt
directory, native backup sets, or the encrypted staging outbox. A detached native
receipt establishes a reported completion time. A native set also requires its
bound manifest. An outbox entry requires the ciphertext of the recorded size and
its matching checksum sidecar. These inexpensive observations use the 26-hour
window. The full byte verification and independent recovery exercise remain
separate. Configure `CATALYST_DRILL_RECEIPTS` for the restore receipts. In production
only a receipt of [`production_restore.sh`](production-restore.md) from the last 35 days
satisfies that check: a real backup set was restored and checked, and the receipt names
the effect journal it came from. The health check does not compare that journal with the
live one; the release preflight does. The staging stack accepts its own synthetic drill.
Both directory settings are optional in the adapter. Verify
their presence before accepting host coverage.

The estate timer accepts a JSON report command. Install `app-health-report.sh`
beside the reviewed adapter, receipt parser and its shell dependencies in the
protected host tools directory. Set `CATALYST_APP_HEALTH_CMD` to the absolute
bridge path in the timer configuration. Supply both receipt directories to the
service and restrict writes to their authorized producers. The bridge reads the
protected stack environment, the deploy-wrapper hold marker, both producer unit
results and the worker's global restore hold. Its output contains anomaly codes.
The timer owns notification credentials, persistence and delivery. Verify the
installed file digests, timer cadence and real receiver transitions after an
installation. Keep the separate infrastructure timer active.

Route failed backup and staging service runs at the producer, so a failure is visible
while an earlier good set remains fresh. Route a failed deploy operation from the
deploy wrapper after its smoke or receipt gate refuses. Verify each route using a
synthetic event and a test receiver. The application report exposes one
`queue.restore_hold` finding for a held restored database. An isolated target whose
processes remain stopped also requires a read-only hold check in the recovery
procedure. Keep hold handling and release authority in that procedure. Provider
signals describe local failures, unsettled effects and stale work. Provider
availability and external delivery require separate evidence.

### Recipient verification during restore review

Before lifting the existing restore hold, reconcile contact-address changes made after
the backup with the accepted confirmations and the effective recipient selected for
outward actions. Where those confirmations cannot be recovered, keep the hold and
obtain fresh identity evidence through the authorized procedure. Record the affected
scope and resolution in restricted restoration evidence. The risk and follow-up owners
are documented in [remediation 097](../../000-docs/000-aars/097-AA-AACR-remediation-a07-workflow-architecture-and-recovery.md).

### Ciphertext-only independent journal custody

The receiver-initiated v2 cycle uses the existing home backup receiver, age,
OpenSSH signatures and a separately authorized protected verifier. The v1 clear
export remains internal to the source helper. The receiver stores signed age
packets by digest. Among the machines, only the isolated verifier holds decryption
access; the recovery custodian keeps an independent key. Commission
this lane after candidate acceptance, using the estate custody and access controls.

1. Bind the source, receiver and verifier SSH host keys and use three distinct
   role signing identities. Pin their public identities as `source`, `receiver`
   and `verifier` in an OpenSSH allowed-signers file. Bind the age recipients
   to the designated recovery custodian and verify recovery without the source.
   The custodian is a person the owner names, and the owner may be that person. The
   private key stays off every machine and out of every vault an operating agent can
   reach. The [monthly restore](production-restore.md#who-does-what) needs nothing from them.
   Enforce a fixed absolute executable path and trusted PATH on all endpoints.
2. For each remote principal install a root-owned wrapper with fixed environment
   and the literal role argument to `journal-cipher-command.sh`. Enroll a dedicated
   transport public key with `restrict,command="..."`. Disable shell/PTY,
   forwarding, user environment and unrelated operations. The source accepts
   `export-sealed-v2` and `ack-verified-v2`; the store accepts `fetch-stored-v2`
   from the verifier; the verifier accepts only `verify-stored-v2`. Never expose
   the native export or the local `recover` mode to a transport principal.
3. Configure absolute paths with the `CATALYST_JOURNAL_` prefix. The source
   needs `SOURCE_HELPER` (the native source gateway), `RECIPIENTS`,
   `SIGNING_KEY` and `ALLOWED_SIGNERS`. The ciphertext receiver needs `STORE`,
   `SIGNING_KEY`, `ALLOWED_SIGNERS` and a site-sized free-space floor
   `RESERVE_BYTES`. Use the designated independent mounted
   volume, restrict its private directory to the custodian, provision
   `.ciphertext-store` and `.cycle` there, and leave the bare mountpoint
   unprovisioned. Maintain the existing separate root sealing and access boundary.
4. The protected verifier needs `RECOVERY_IDENTITY`, `SIGNING_KEY`,
   `ALLOWED_SIGNERS`, `CHECK_HELPER` (pinned
   `python -m workflow.journal_gateway check`), `FETCH_HELPER` (pinned SSH to
   the receiving host, invoking `fetch-stored-v2`), `CHECKPOINT` and
   `BACKUP_ANCHOR`. Prevent core dumps, uncontrolled swap, terminal logging,
   applicant access and outbound application effects. Retain checkpoint and
   signed proofs independently of the source with custodian-controlled access.
   Seed mode-0700 checkpoint storage with the `.verifier` marker and, **only
   for attributable first enrollment**, `head.json` containing a `head` string
   in native identity:sequence:hash format. Pin the separate backup anchor
   from the independently authenticated recovery set. A bootstrap has no
   earlier independent-custody date. If state disappears or conflicts, stop
   and reconcile the independently retained evidence.
   Set `CATALYST_JOURNAL_FETCH_HELPER` to the absolute installed path of
   `journal-verifier-fetch`. Install a root-owned `fetch-ssh.conf` beside
   it with the `journal-receiver` host alias, the approved receiver address,
   port and restricted login, the pinned host key file and the verifier's
   dedicated transport identity. Restrict the verifier process to that
   endpoint and credential. The helper takes the packet ID on standard input
   and returns the signed ciphertext on standard output. Qualify this path
   with a separately signed synthetic packet before enabling journal cycles.
5. Schedule `journal-cipher-cycle.sh` on the receiver using the existing pull
   mechanism and pinned SSH aliases `journal-source` and `journal-verifier`
   in `CATALYST_JOURNAL_SSH_CONFIG`. The receiver host's timer, dead man and alert
   definitions are owned by intent-os (see "Receiver host definitions" below). Verify the mount, refusal boundaries,
   initial and subsequent scheduled receipts, independent fetch and lag before
   admitting the channel. Only a signed verification following actual readback,
   decryption and both anchor checks can acknowledge the native export.
   A missing predecessor, stale receipt, failed fsync, oversize transfer or
   inaccessible verifier requires operator reconciliation. Bound this whole-file
   transport to 64 MiB and monitor size and journal growth before reaching it.
   Each fresh cycle retains a full object even at an unchanged head. Estimate
   the capacity from packet size × scheduled cycles × retention horizon plus
   growth and reserve. Verify the filesystem quota, free-space alert, protection
   of the oldest recoverable anchor and separately approved expiry procedure
   before activation. The receiver refuses new objects below its reserve.
   This code never prunes the receiver.
6. During an approved drill, obtain the object digest from the current protected
   checkpoint. Pipe the digest to local `journal_ciphertext.py recover` in the
   isolated verifier. Stream its output directly to the native
   `journal_gateway receive --stage STAGE --to COPY` on the protected recovery
   target. Provision both private directories through the native procedure above.
   Keep plaintext out of the ciphertext store, logs and terminal.
   [`scripts/production_restore.sh`](production-restore.md) restores against that copy and
   writes the receipt. It never lifts the hold: destroyed keys, identities, erasures and
   external effects are reconciled before a lift is assessed.

#### Install the sealed source binding

The source administrator installs the files from `journal-source/` only after
guarded integration. Keep the receiver public-key list empty throughout staging.
Use the existing journal-only SSH login and root-owned native gateway. Provision
`catalyst-journal-seal` as a locked system identity without an interactive shell,
supplementary groups, Docker access or administrative credentials.

| Reviewed file | Source-host destination | Owner and mode |
|---|---|---|
| `journal-source/ssh-entry` | Existing Match ForceCommand at `/usr/local/libexec/catalyst-journal-ssh` | root, 0755 |
| `journal-source/sealed-source`, `journal-source/native-source` | Same filenames in `/usr/local/libexec/catalyst-journal/` | root, 0755 |
| `journal-cipher-command.sh`, `journal_ciphertext.py` | Same filenames in that directory | root, 0755 |
| `journal-source/sudoers` | Replace the former journal-specific sudoers entry | root, 0440 |

The native gateway streams readable journal records through an attached
container. The daemon's default log driver may persist that stream. In a
private staging directory, verify the estate `journal-source.py` against input
SHA-256 `c0dc27ca6f1e70a75d866aeb5b131d7c7fbf4a4646ea26fe217a1003675fdefa`.
Apply `journal-source/native-no-payload-log.patch` to the copy with
`patch --fuzz=0 -p1` and verify resulting SHA-256
`b0de8aeb484accd0c0932227fc7f27a14732cd16b7972bc16d0ed461a134188a`.
Install the verified output at the existing native helper path. A different
upstream revision needs review. Preserve the explicit container log driver
`none` across estate reinstalls. Retain ordinary invocation and disposition
audit. The two journal roles use sudo's `log_exit_status`. Before enrollment,
exercise success and refusal with isolated synthetic inputs and correlate each
invocation with its exit status in the host audit log. Verify that native
sudo grants disable input/output recording and that
no other session recorder or log collector spools the clear stream. Verify
effective container logging on a synthetic operation before enrollment.

Keep all executable parents root-owned and unwritable by either service account.
Use `/etc/catalyst-journal/` for the pinned `allowed-signers`, approved age
`recipients`, and restricted `source-signing-key`. The seal account needs read
access. The SSH login must have no direct access to private signing material,
native-helper privileges or writable configuration. The source needs no age
decryption identity. Provision source signing and pin public identities only
after the receiving and verifying custodians are identified. Read back installed
hashes against the integrated tree. Validate the replacement with `visudo -cf`
before adopting it, then validate the **whole** sudo policy. Check effective
grants with `sudo -l -U` for each identity, including groups and other includes.
The login may call only the two sealed operations as the sealer. Only the
sealer may call the two exact native operations as root.

Verify effective `sshd -T -C` for the actual login and client address. Require
the fixed ForceCommand, pinned public-key-only authentication, disabled
forwarding, PTY, user RC and user environment, and a root-controlled enrolled
key list. Test the installed role with isolated synthetic inputs before any live
enrollment. The local fixture `scripts/check-journal-source-binding.sh` exercises
both installed paths and renders the sudoers policy on Linux with bubblewrap,
visudo and cvtsudoers. The separate ciphertext drill exercises signing, age and
the real native journal protocol.

If a check fails before enrollment, keep transport closed and preserve the prior
configuration and pending export. After commissioning, suspend the dedicated
pull and key admission before changing any source binding. Retain the receiver
objects, verifier checkpoint, proofs and source watermark. Reconcile any
unacknowledged transfer through the verified channel before resumption. Never
reinstate a receiver credential against a legacy clear-export gateway.

### Receiver host definitions

The receiver host's units, configuration and installer are owned by intent-os, in `ops/backup/home-server/catalyst-custody`
(`deliver.sh` and `install.sh --check`), and are not kept in this repository. Catalyst owns the application side:
`journal-cipher-cycle.sh`, `journal_ciphertext.py`, the source binding (`journal-source/`), the `workflow.journal_*`
modules and `catalyst_journal_ship`, whose production off-host guard refuses a destination that is not a
network-filesystem mount (`destination_not_off_host`). The receiver runs the pull sequence alone: never the compose
`journal-ship` service, which is the other, direct-mount method, never both for one source journal.

### Local restore rehearsal

Run `CATALYST_STACK_ENV=production bash scripts/restore_drill.sh` on the development host to rehearse recovery against
the production image and Compose definition. Omitting the variable retains the staging drill, which is unchanged. It
applies the same daemon and ownership refusals as the alert rehearsal before it creates anything, uses synthetic
inputs only, and gives the run its own Compose project and a separately named, ownership-labelled external journal
volume. A synthetic backup and a synthetic copy of the journal, standing in for the receiver's recovered copy, are
restored into a second isolated stack. The restore always names the copy (`--shipped-from`), is given the manifest digest
(`--expect-manifest-sha256`) and never `--accept-journal-behind-shipped`. The erasure replay is given the out-of-band
head (`--expect-head`), the post-restore step runs as a review only and the restore hold stays in force. The run prints
counts and digests, never identifiers, and measures the backup, the recovery from an empty host and the two recovery
point gaps (database and journal). It ends by running `scripts/production_restore.sh` on its own synthetic set: a wrong
digest stops without a receipt, the right one writes a receipt, and that receipt is refused for any other journal.

This is local rehearsal evidence. It does not establish off-host custody, the receiver, a production backup or recovery
of the real data; those remain open in `catalyst-v2-9kg.78.4` and `catalyst-v2-bgl.18.14`.

### Changes while the application-health check remains down

Keep the host timer, dead-man alert and email transitions. On the already
authorized estate observer use the existing quarter-hour application-health
runner and its incident destination. Run `health_changes.py --state DIR`
with a custodian-owned mode-0700 directory and the pre-existing protected
project credential. Set `CATALYST_HEALTH_CHECK_ID`, `HC_API_KEY` and
`CATALYST_HEALTH_FLOOR_NOTIFY` (absolute path of the estate floor notifier)
there. Reading the confirmed ping body requires the project credential.
No additional secret belongs on the serving host. Bootstrap once with
`--bootstrap-at N` after confirming the current sample and active findings.
A changed set must reach the notifier before advancing its cursor. Gaps,
a replaced check, unexpected payloads or failed dispatch need an operator
alert from the existing job-failure route; never reset a cursor automatically.
A crash between notification and checkpoint can repeat the numbered alert.
Verify tagged additions and resolutions against the operator destination before
accepting this observer in production.

### Historical onboarding receipts

The optional `onboarding-history.compose.yaml` overlay mounts the approved publication directory
read-only in web and worker at `/run/catalyst/onboarding-reconciliation`. Set
`CATALYST_ONBOARDING_PUBLICATION_DIR` to the absolute path to the existing custodian-controlled
directory. Use the same base configuration and active overlays in a private
`docker compose ... config` preflight. Verify both mounts have the expected source and target,
`read_only: true` and `bind.create_host_path: false`. Validate root ownership, parent permissions,
filesystem identity, independent publisher provenance and the application's ability to read a
synthetic scoped receipt before requesting live activation. Keep signing or publishing identities
outside the application containers. Missing, incomplete, stale or conflicting evidence keeps
the onboarding action held. Deployment and applicant dispatch require separate authority.

#### Publish one independently observed obligation

Use the exact scope from `workflow.onboarding_guard.obligation_scope` and
`workflow.onboarding_receipts.digest`. For the service-reply route include the frozen content
digest. The scope binds one case, effect, input, identities, stage, action and relevant history.
Keep the case and underlying evidence in restricted custody.

The Django-history adapter derives a finding for a **first native contact-verification send**.
Run it as the designated Django-history publisher with a restricted read-only PostgreSQL role
against the authoritative database. It accepts one due, queued, unattempted ledger action.
It checks the original submission and challenge, matching identity and scope, prior effects,
imports, provisioning, pauses and the restore hold in a repeatable, read-only transaction.

```sh
python manage.py catalyst_observe_first_verification \
  --action-id "$ACTION_ID" --scope "$SCOPE" --source-directory "$SOURCE_ROOT/django_history"
```

Pre-create each source's private directory and its `evidence/` subdirectory, owned by its
approved publisher. This single-obligation command derives only the native Django observation.
The other six custodians must independently qualify their inputs. The bounded cycle below
includes adapters that derive their observations from protected, complete source captures. The [source commissioning table](../../000-docs/035-AT-DSGN-first-generation-import-mapping.md#18-commissioning-historical-evidence-for-a-single-outbound-obligation)
defines their positive and refusal evidence. Each issuer must retain what substantiates its finding.

For each source, `<source>/<scope>.json` contains exactly `scope`, `finding`, `observed_at`,
`expires_at` and `receipt_sha256`. The referenced `<source>/evidence/<receipt_sha256>.json`
is a regular file whose SHA-256 covers its exact bytes. Its JSON object identifies `source`
and `effect`, repeats the same scope, finding and two UTC epoch-second timestamps, and records
the source-specific evidence. Keep manifests within 8 KiB and observations within 2 KiB.
Retain restricted evidence under the corporate retention and hold rules. The native adapter
issues at most five minutes of validity, ending earlier if the challenge expires.

The independently controlled assembler uses the approved deployment UID mapping. Provide
seven distinct numeric source UIDs, each different from the assembler. The assembler owns
the trusted source root and runtime bundle directory. It must run as UID 0, and both
serving containers must see the mounted directory and its bundles as UID 0. Explicitly
check the mapping when an estate uses user namespaces. Keep the UID map in the assembler's
protected deployment configuration. Record which custodian approved each principal and which
authoritative source it can read. Source UIDs own their respective
directories, exports and evidence. Use 0700 directories for private evidence or 0750 for an
approved reader group, and 0640 regular files. Protect all ancestor paths and pin the
underlying mounts at commissioning. Only the assembler writes the runtime bundle directory.
Its group must permit the two service roles to traverse and read the finished 0640 bundles.

```sh
python -m workflow.onboarding_receipts --scope "$SCOPE" --effect "$EFFECT" \
  --observations "$SOURCE_ROOT" --publisher-uids "$(cat "$APPROVED_UID_MAP")" \
  --publish-to "$PUBLICATION_DIR"
```

Every source publisher must take the exclusive lock on its existing source directory
through publication or withdrawal, as the native adapter does. The assembler holds shared
locks on all seven source directories through commit. The protected mode checks kernel ownership, permissions, file types, links, receipt digests,
timestamps and semantic agreement before atomically replacing the scoped bundle and syncing
its directory. A failed recomputation withdraws an older positive for the same scope from the
writable target. Schedule refresh inside the shortest input validity, monitor producer failures,
and leave clearance withheld when a source is stale, ambiguous or unavailable. After a
successful source withdrawal, a previously assembled positive can still pass until the
next successful removal or its earliest original expiry. A stalled updater has the same
expiry bound. An already-dispatched effect cannot be recalled. If a purpose requires
immediate withdrawal, keep it inactive until its dispatch boundary can enforce that requirement.
The runtime checks freshness at dispatch, with a fifteen-minute ceiling. Clear stale output
under the restore hold and qualify the protected mount again before resuming authorized work.

#### Run the bounded source observation cycle

The optional `catalyst-onboarding-source-cycle.timer` scans the existing ledger. It covers
first contact verification, the initial frozen clarification question, the first provider-free
NDA handoff and the first invitation or password welcome for its verified new mailbox.
The NDA handoff creates local work. Envelope creation, distribution, later agreement steps,
assessment/model use, resends, adoption and ambiguous cases retain their separate gates.

Install the two `onboarding-source-*` executables under `/usr/local/libexec/catalyst/` and
the three matching `catalyst-onboarding-source*` unit files in the approved systemd unit
directory. Pin the reviewed checkout and locked Python environment at the paths used by
`onboarding-source-role`. Install the following root-owned JSON configurations under
`/etc/catalyst/onboarding-source/`. Protect all ancestor paths, verify actual backing mounts
and use group-read access only for approved readers. Use dedicated service credentials.

| Role file | Required settings and access |
|---|---|
| `discover.json` | `batch_directory` and integer `limit` from 1 to 128. Namespace-root writer of the batch file only. Runs as the SELECT-only `catalyst_source` role with `CATALYST_PROCESS_ROLE=source` (dy7.10.2), the same login as django_history; install `catalyst-onboarding-source@discover.service.d/source-role.conf`. It reads exactly the columns the source role is granted and writes no database row. |
| `django_history.json` | `batch_directory`, its own `source_directory`, `revocation` set to `bounded`. Runs as the SELECT-only `catalyst_source` role with `CATALYST_PROCESS_ROLE=source` (dy7.9.2); install `catalyst-onboarding-source@django_history.service.d/source-role.conf`. Of the history tree it sees the batch and its own directory only. No provider, mail, webhook, assessment or Twenty credential. |
| Each remaining source | Same three settings plus integer `capture_uid`, `pins`, `captures`, `dataset` and `query_sha256`. Independent custodian produces the protected projection and pin from the authoritative source. The publisher reads both and can write only its own source directory. |
| `flask_history.json` | Use the V2 case register with dataset `case-register-1`. Pin `inventory_sha256`, independent `coverage_sha256` and integer UTC `reviewed_at`. |
| `mailbox.json` | Pin `domain_sha256` for the company domain and the mailbox producer’s query. See document 141 for the shared inputs and the separate login. |
| `membership.json` | Pin `provider_tenant_sha256` for the signing account and the membership producer’s query. |
| `agreements.json` | Also supply `required_versions` with approved `nda` and `user_agreement` template-tuple digests. |
| `assemble.json` | `batch_directory`, common `source_directory`, `publication_directory` and `publisher_uids`. Register the seven independent issuer UIDs. The assembler supplies UID 0 in both consumer namespaces. |

For each role install its restricted group memberships and its systemd instance drop-in.
Use `User=root` for discover and assemble; keep the seven publisher UIDs distinct and
unprivileged. Set `ReadWritePaths` only for its designated output. The repository carries
one `catalyst-onboarding-source@<role>.service.d/source-role.conf` for every role (dy7.21):
the six external publishers and the assembler have no database, no secret and no network
(`PrivateNetwork=yes`), see only their own pins, captures and publication directory, and
drop every capability; only discover and django_history reach the database. Their layout,
ownership and commissioning order are in
[the host request](../../000-docs/141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md). Give only discover and
django_history database settings. Discover and django_history each connect only as `catalyst_source`
(provisioned by `scripts/provision_db_roles.py` from `source_password`, SELECT on the
observed columns only, read-only by default, a member of no role) with its password and
the Django secret key loaded as systemd credentials from
`/etc/catalyst/onboarding-source/secrets/` (root, 0600); each refuses to start under any
other login, process role or held secret. Provision the role before migrating: workflow
migration 0009 grants to it and fails if it is missing. Set compiler output to the
existing read-only web/worker bind. Keep capture roots outside both runtime containers.

The identity source also has its own capture producer (dy7.9.3), so its pin and capture no longer come from a
hand-placed file. `catalyst-onboarding-capture@identity.service` (one template plus
`catalyst-onboarding-capture@identity.service.d/capture-role.conf`, started by `onboarding-source-cycle` after discover
and before the publishers) runs `manage.py catalyst_onboarding_capture identity` as the custodian identity
`catalyst-cust-identity` and as the SELECT-only `catalyst_capture_identity` login, a different principal from
`catalyst_source` (provisioned from `capture_identity_password`; workflow migration 0012 grants it exactly the columns its
projection reads and fails if the role is missing). It writes only
`/srv/catalyst/onboarding-capture/identity/{pins,captures}`. It reads the mail host listing. `provider_proof.json` in
`/srv/catalyst/onboarding-capture/identity/inputs` is the mail host's complete list of company mailboxes and forwarders, written
in every cycle by the identity supplier (below) and at most 180 seconds old. It holds digests. The `canary`
the listing must carry (the digest of one fixed synthetic address, which proves that the tool normalizes addresses as the
producer does; it does not prove each record) and the freshness rules are the module docstring of
`workflow/onboarding_identity_capture.py`. The supplier is a third identity, `catalyst-supply-identity` (`inputs_uid`), different
from the producer and from the publisher: it owns the `inputs` directory (0750, group `catalyst-capture-identity`, so the producer
reads and cannot write it) and its file in it (0640, one link). The producer never owns its inputs and the supplier can never write a
pin or a capture. Without the listing the producer refuses, withdraws every pin it can and exits non-zero (a failure before the
configuration is read cannot withdraw anything: those pins end by their own life, at most 180 seconds). Its configuration is
`/etc/catalyst/onboarding-source/identity-capture.json` (`root:catalyst-capture-identity`, 0640; the publisher of that source, a member
of that group, can read it: it holds no secret): `capture_uid`, `inputs_uid`, `publisher_uid` (three different uids; `publisher_uid` is
checked for distinctness only), `pins`, `captures`, `inputs`, `batch_directory`, `dataset` (`identity-projection-1`),
optionally `provider_max_age_seconds` (an integer that can only shorten the default). The unit's own timeout is 20 seconds, so the cycle's 135 seconds hold with the seven publishers, and the
producer bounds its own pass at 14 seconds. The producer prints the `query_sha256` it pins; the identity publisher's own
`identity.json` must carry that same value.

The identity supplier (dy7.9.21) is `workflow.onboarding_mailhost_supplier`, run as
`catalyst-onboarding-supply@identity.service` (the template `catalyst-onboarding-supply@.service`, the drop-in
`catalyst-onboarding-supply@identity.service.d/supply-role.conf` and the launcher `onboarding-supply-role identity`) as its own user
`catalyst-supply-identity`. It asks the mail host for one domain's mailboxes and forwarders, two reads and nothing else, and writes
`provider_proof.json` atomically (0640, one link) in the producer's `inputs`, the one place it can write. It opens no database and
imports no model. Its one secret is a second copy of the application's mail-host key,
`/etc/catalyst/onboarding-source/secrets/supply_identity_password` (`root`, 0600), loaded by the unit as the credential
`mail_host_key`. **That key can also create and delete mailboxes: no key that only reads exists there, so only the supplier's own code
keeps it to these two reads.** The unit limits what it can see and write on the host, not what it sends. When the key is replaced, both
copies are replaced in the same go. The unit's mount
view is empty by default and holds only what it needs, without the publishers' configuration and so without the first system's
list. The supplier refuses (`view_too_wide`) when one of the custody supplier's `HIDDEN_PATHS` exists for it. Its network isn't
limited to the mail host's addresses yet (an open host item). Its configuration is `/etc/catalyst/onboarding-supply/identity.json`
(`root:catalyst-supply-identity`, 0640, in the shared directory) with `environment`, `api_url`, `server`, `account`, `key_file`,
`domain`, `inputs`, `known_mailboxes`, `min_mailboxes` and `min_forwarders`, and optionally `allowed_hosts`. The mail host gives no
total, so a list that was cut short shows only by the two floors and the known names: a cut above the floors that keeps those names
passes. A refused or partial read writes nothing, the old file ages out in 180 seconds and the producer then holds. After a refused
key it waits 5 minutes, doubling to 1 hour, and a fixed minute after a network fault or a rate limit (`auth_backoff`,
`network_backoff`, a state file in its own directory). `onboarding-source-cycle` starts it beside discovery and the other suppliers
(the budget is unchanged) and names it when it fails; there is no timer of its own. `app-health-report.sh` reports
`onboarding.supply_identity_failed` or `_stale` when source monitoring is on. The commissioning steps and the way back are docs 141
step 8c.

The correspondence source has its own capture producer too (dy7.9.7), built on the same kit.
`catalyst-onboarding-capture@correspondence.service` (the same template plus
`catalyst-onboarding-capture@correspondence.service.d/capture-role.conf`, started by `onboarding-source-cycle` together
with the identity producer, so the pair costs one 20-second slot, not two: 12 + 20 + 7 x 12 + 12 = 128 of the cycle's 135
seconds) runs `manage.py catalyst_onboarding_capture correspondence` as `catalyst-cust-correspondence` and as the
SELECT-only `catalyst_capture_correspondence` login (provisioned from `capture_correspondence_password`; workflow
migrations 0013, 0014, 0015 and 0021 grant it exactly the columns its projection reads, never a message body, and fails if the role is
missing; its read of the event `data` column is a recorded, bounded exception). It writes only `/srv/catalyst/onboarding-capture/correspondence/{pins,captures}`, sends and resends nothing, opens
no mailbox connection and marks nothing; an erased subject is refused and a withdrawn one, or one with a response
outstanding, is captured as suppression. It reads one supplier document in
`/srv/catalyst/onboarding-capture/correspondence/inputs`: `sent_listing.json`, the service mailbox's complete Sent-folder
listing as digests (a `message` digest of each Message-ID key, a `recipient` digest of each To address and the server's
`date`; every Sent mail is listed, the To header only, at most 8 MiB, and a mail with no usable Message-ID is listed with
an `unkeyed` message digest and so holds as an unmatched Sent entry), with `version`, `kind`, `observed_at`, `complete`,
`count` and two canaries (the identity producer's address
canary and a Message-ID canary that proves the supplier's normalization). The contract, the frozen Message-ID
normalization and the 180-second freshness bound (the pin's own life) are the module docstring of
`workflow/onboarding_correspondence_capture.py`. The supplier is a third identity (`inputs_uid`), owns the `inputs`
directory (0750, group `catalyst-capture-correspondence`) and the file (0640, one link). Without a fresh listing the
producer refuses and the correspondence publisher holds every obligation. Its configuration is
`/etc/catalyst/onboarding-source/correspondence-capture.json` (`root:catalyst-capture-correspondence`, 0640; the publisher of that source can read it: it holds no secret): `capture_uid`,
`inputs_uid`, `publisher_uid` (three different uids), `pins`, `captures`, `inputs`, `batch_directory`, `dataset`
(`correspondence-projection-1`), `signing_base_url` and optionally `sent_max_age_seconds` (an integer that can only
shorten the default). `signing_base_url` is the origin the agreement service signs at (https, a host and nothing else),
the same value as `CATALYST_AGREEMENT_SIGNING_BASE_URL`; the producer digests it itself and never reads the application's
settings. The first link for a later agreement needs the case's verified NDA and complete earlier instruments.
Only accepted attempts matching those earlier instruments and their send events count as prior steps.
An unresolved link still holds. Without `signing_base_url` the link is refused (`signing_origin_unconfigured`).
After migration 0021 verify the correspondence query digest against the installed producer before enabling the cycle.
For rollback stop the cycle, reverse the grant to 0020 and restore the matching producer and publisher configuration.

The correspondence source's supplier is in the repository too (dy7.9.13): `workflow.onboarding_sent_supplier`, run as
`catalyst-onboarding-supply@correspondence.service` (the template `catalyst-onboarding-supply@.service`, the drop-in
`catalyst-onboarding-supply@correspondence.service.d/supply-role.conf` and the launcher `onboarding-supply-role`) as its own
user `catalyst-supply-correspondence`, the producer's `inputs_uid` and a member of `catalyst-capture-correspondence`, so it is
a third identity beside the producer (`catalyst-cust-correspondence`) and the publisher (`catalyst-source-correspondence`).
It lists the service mailbox's Sent folder read-only through a view of the mail client with only EXAMINE, UID SEARCH and a
UID FETCH with BODY.PEEK of the internal date and the Message-ID and To header fields (never a body, and no way to reach the
client's other commands), searching twice around the fetch and refusing a listing that is not whole, and writes `sent_listing.json` atomically (a temporary file in
the same directory, fsynced, mode 0640, one link, `os.replace`) in the producer's `inputs` directory, the one place it can
write. It digests with `workflow.onboarding_digests`, the same functions the producer imports, and refuses, writing nothing,
on any mailbox failure, a document over 8 MiB (never truncated), a read that does not finish in 6 seconds or a mail whose date
it cannot read. It opens no database connection, imports no model and reads none of the application's `CATALYST_*` settings
or secrets: its configuration is `/etc/catalyst/onboarding-supply/correspondence.json` (`root:catalyst-supply-correspondence`,
0640, in the directory the four suppliers share, `root:catalyst-onboarding-supply` 0750, so it is not in the publishers'
configuration group; each supplier's drop-in names its own group and the shared one) with `environment`, `host`, `user`, `password_file`, `folder` (the Sent folder's name) and `inputs`, and optionally
`imap_port`, `allowed_hosts`, `user_sha256`, `denied_user_sha256`, `takeover`, `ca_file` and `test_host`, which mean what the
application's `CATALYST_ENV`, `CATALYST_MAIL_ALLOWED_HOSTS`, `CATALYST_MAIL_USER_SHA256`, `CATALYST_MAIL_DENIED_USER_SHA256`,
`CATALYST_MAIL_TAKEOVER` and `CATALYST_MAIL_CA_FILE` mean and are judged by the same rules, and the same client checks apply
(implicit TLS with a verifying context, the allow-listed host for the declared kind `supply_correspondence`, which may read
the Sent folder and send nothing, and the connected peer before the login). Its one secret is the service mailbox's credential,
`/etc/catalyst/onboarding-source/secrets/supply_correspondence_password` (`root`, 0600), loaded by the unit as the systemd
credential `imap_password`; no other unit loads it and the producer never holds it. `onboarding-source-cycle` starts the supplier
beside discovery and waits for it before either producer, so the listing is refreshed in every cycle and the cycle's 135 seconds
still hold (12 + 20 + 7 x 12 + 12 = 128: the supplier takes discovery's own 12-second slot; started after it, the total would be 140).
A supplier that fails is named in the cycle's output and the cycle carries on: the producer refuses the stale listing and the
correspondence publisher holds. There is deliberately no timer of its own (one scheduler, the cycle's), because a listing refreshed
on a separate schedule is older when the producer reads it and the pin may rest on it for 180 seconds from its `observed_at`.
After a refused login the supplier backs off (5 minutes doubling to 1 hour; a fixed minute for an unreachable or untrusted host;
a state file in its own directory; a success clears it) and ends `auth_backoff` or `network_backoff` without connecting;
MXroute's limits are not known. The production launcher passes `--require-environment production`. The recipient digests are
pseudonymous, not anonymous (unsalted SHA-256; keyed digests are an owner decision, bead `dy7.21.1`), and the supplier's
network is not IP-restricted yet (an open host item). `app-health-report.sh` reports the supplier's unit as
`onboarding.supply_correspondence_failed` or `_stale` when source monitoring is on.
The one item the owner must supply is a read-only credential for the service mailbox's Sent folder: see docs 141 step 8a.

The agreements source has its own capture producer too (dy7.9.6, slice 1), built on the same kit.
`catalyst-onboarding-capture@agreements.service` (the same template plus
`catalyst-onboarding-capture@agreements.service.d/capture-role.conf`, started by `onboarding-source-cycle` together with the
five other producers, so the six share one 20-second slot: 12 + 20 + 7 x 12 + 12 = 128 of the
cycle's 135 seconds; one after the other they would take 228) runs `manage.py catalyst_onboarding_capture agreements` as
`catalyst-cust-agreements` and as the SELECT-only `catalyst_capture_agreements` login (provisioned from
`capture_agreements_password`; workflow migration 0016 grants it exactly the columns its projection reads and fails if the
role is missing). Those columns DO include personal data, read for digesting and matching only and never emitted, logged
or put in an error (a capture carries digests and counts): each instance's recipient `name` and `email`, an address change's
`new_address` and the case's `email_key`. It also reads the imported first-generation record's `v1_id` (the query reads it for a
record of no case only: that restriction is enforced in the query, not by the grant, which is column-level and covers every
record; the value is the legacy envelope id, used to place the record by the listing) and the agreement type's `gate`. It never reads a
record's `data`, a provider key, a document, a signing token or any custody column beyond the nine the proof needs (workflow
migration 0018 grants exactly `agreements_storeddocument` `id`, `instance_id`, `application_id`, `envelope_id`, `item_id` and
`agreements_custodyenvelope` `document_id`, `storage_key`, `cipher_sha256`, `cipher_size`; never the key reference, the wrapping
key's id, the scheme, the plaintext digest or size, and no write; it fails if the role is missing). It writes only
`/srv/catalyst/onboarding-capture/agreements/{pins,captures}` and holds the agreement service's own state nowhere: instruments,
envelopes and signatures come from the application's intent rows joined to the supplier's listing, and the provider's state
comes from the listing alone, never from the application's own status columns. It proves custody independently (dy7.9.20): a
completed instrument of a type whose gate is `signing_and_custody` (production's setting for both the NDA and the User
Agreement, "no signing-only override") gets a custody row only when (1) the application recorded stored documents for that
instance, its case and its envelope, (2) the set of those documents' items is exactly the set of items the provider lists on the
completed envelope (the envelope listing's `items` digests: no missing, extra or unknown item), (3) every document has a custody
record and (4) the sealed file that record names is in `custody_listing.json` with the record's ciphertext digest and size. The
application's own `custody_status` and `signing_status` never decide it. Anything less is an `exceptions` row and the case
stays held: `custody_unproven` with no stored document (an imported or adopted instrument, or an application that says
`stored_verified` with nothing behind it), `custody_mismatch` when what is stored does not prove it, which is a fault.
What this proves and what it does not: the sealed object is
unchanged since it was sealed and is bound to an insert-only row of its case, instance, envelope and item; it does not prove the
plaintext equals the provider's PDF (that digest was checked once, when the document was stored), and an application able to
write both the database and the volume could fabricate a matching pair. A pin rests on the custody listing as well as the
envelope listing and never outlives either. The custody listing is required only for a request that has a completed gated
instance with stored documents, so the custody supplier being down never holds a person with nothing stored. After a restore,
hold the cycle (disable its timer) until a fresh custody listing has been written from the restored volume. Its
`exceptions` stream is the universal hold (duplicate or foreign envelopes, a status that disagrees with the provider, an
unknown outcome, a declined, expired, cancelled or replaced agreement, a recipient mismatch, historical records it cannot see
(a member-on-file record, or an imported first-generation record of the person in any of `agreement`,
`legacy_agreement_import`, `ua_details_capture` or `signing_history`), an ended stage, a wrong template, `custody_unproven`,
`custody_mismatch`, and `unplaceable`: a record of no case that the listing cannot place by its envelope). The pass's JSON line
carries `"counts": {"unplaceable_unattached_records": N}` while any imported record of no case cannot be placed (a code and an
integer, no identifier): while N is above zero every subject is held, and the publisher reports that as the fault
`held_unplaceable_history`.
It reads one supplier document in `/srv/catalyst/onboarding-capture/agreements/inputs`: `envelope_listing.json`, the agreement
service's complete envelope listing as digests (version 2 carries each envelope's `items` as digests; at most 8 MiB, newer than 180
seconds, with the address canary and the account's `tenant`), and one in `/srv/catalyst/onboarding-capture/agreements/custody_inputs`:
`custody_listing.json`, the custody supplier's measurement of every sealed file (below). Its configuration is
`/etc/catalyst/onboarding-source/agreements-capture.json`
(`root:catalyst-capture-agreements`, 0640; the publisher of that source can read it: it holds no secret): `capture_uid`, `inputs_uid`, `publisher_uid`, `custody_inputs_uid` (four different
uids), `pins`, `captures`, `inputs`, `custody_inputs` (four different directories), `batch_directory`, `dataset`
(`agreements-projection-1`), `provider_tenant_sha256` (the enrolled account),
`writer_fence_sha256`, `single_writer_until` (an integer time: after it the pass is refused and no pin outlives it),
`required_versions` (the digest of each agreement kind's approved template version) and optionally `listing_max_age_seconds` and
`custody_max_age_seconds` (integers that can only shorten the default 180). The publisher's own configuration must carry the same
tenant and fence.

The custody supplier (dy7.9.20) is `workflow.onboarding_custody_supplier`, run as `catalyst-onboarding-supply@custody.service`
(the same template, the drop-in `catalyst-onboarding-supply@custody.service.d/supply-role.conf` and the launcher
`onboarding-supply-role custody`) as its own user `catalyst-supply-custody`, the producer's `custody_inputs_uid` and a member of
`catalyst-capture-agreements`. It lists every sealed agreement file in the custody volume (name digest, SHA-256 of the exact bytes,
size) into `custody_listing.json` in `custody_inputs` (atomically, 0640, one link) and writes nothing else. It holds no key, opens
no database, reads no secret and has no network (`PrivateNetwork=yes`, `RestrictAddressFamilies=AF_UNIX`). The one thing it holds
that no other identity does is read access to the application's custody volume, which is mode 0700: the unit grants it
`CAP_DAC_READ_SEARCH` and nothing else. That capability overrides every file mode, so the unit's mount view is empty by default
and holds only the system's programs and libraries (of `/usr/local` its launcher alone), the onboarding interpreter,
environment and checkout, its one configuration file, the custody volume's data directory read-only (the path is a commissioning
parameter of the host's container runtime) and its own `custody_inputs`; `/dev/shm` and the configuration directory are replaced
too, the message queues are its own and the root-only parts of `/sys` are closed. It denies
`open_by_handle_at` and `name_to_handle_at` (a process with `CAP_DAC_READ_SEARCH` could otherwise open any file on the host by
handle), and the supplier itself refuses (`view_too_wide`) when one of the paths in its `HIDDEN_PATHS` exists for it, such as
`/etc/shadow`, `/home`, the publishers' configuration, the container socket or the host's logs. Its configuration is `/etc/catalyst/onboarding-supply/custody.json` (`root:catalyst-supply-custody`, 0640, in the
shared directory) with `environment`, `storage` (the host path of the application's `CATALYST_AGREEMENT_STORAGE_DIR`, which
may be a subdirectory of the volume; a subdirectory of `storage` is not read) and `inputs`. It measures every file on every
pass, with no cache, in 6 seconds; it refuses (writing nothing; the old file ages out in 180 seconds and the producer then
holds) a file it cannot read or that the group or others may read or write, more than 20000 files, a document over 8 MiB or a
pass that is not whole in time. `onboarding-source-cycle` starts it beside discovery and the other suppliers (the budget is
unchanged) and names it when it fails; there is no timer of its own. `app-health-report.sh` reports
`onboarding.supply_custody_failed` or `_stale` when source monitoring is on. The commissioning steps, their gates and the way
back are docs 141 step 8b.

The agreements supplier is in the repository too: `workflow.onboarding_agreements_supplier`, run as
`catalyst-onboarding-supply@agreements.service` (the template `catalyst-onboarding-supply@.service`, the drop-in
`catalyst-onboarding-supply@agreements.service.d/supply-role.conf` and the launcher `onboarding-supply-role`) as its own user
`catalyst-supply-agreements`, the producer's `inputs_uid` and a member of `catalyst-capture-agreements`. It reads the agreement
service by three exchanges, all reads: `GET /envelope` (a page of the list), `GET /envelope/{reference}` (each approved
template, which anchors the tenant) and `POST /envelope/get-many` (up to 20 documents by id, at most four requests at once;
it only reads). The list carries neither `documentMeta` nor `envelopeItems`, so the DRAFT, PENDING and COMPLETED documents are
read by id for the distribution method and the items. It holds one secret, the agreement-service token `/etc/catalyst/onboarding-source/secrets/supply_agreements_password` (`root`, 0600, loaded by
the unit as the systemd credential `provider_token`), opens no database connection and writes `envelope_listing.json`
atomically (0640, one link) only when the last page was reached and the count matches; it refuses, writing nothing, an
incomplete listing, a document over 8 MiB or a read that does not finish in 6 seconds. Its configuration is
`/etc/catalyst/onboarding-supply/agreements.json` (`root:catalyst-supply-agreements`, 0640, in the shared directory) with `environment`,
`provider_url`, `provider_address`, `ca_file`, `token_file`, `inputs`, `tenant_sha256` and `template_refs`, and optionally
`allowed_hosts` and `page_size` (100 by default). `onboarding-source-cycle` starts it beside discovery, so the budget is unchanged, and a
failing supplier is named in the cycle's output while the producer refuses the stale listing and the agreements publisher
holds. There is deliberately no timer of its own (one scheduler, the cycle's). After a refused token it backs off as the Sent
supplier does. `app-health-report.sh` reports its unit as `onboarding.supply_agreements_failed` or `_stale` when source
monitoring is on. The owner supplies the supplier identity, the agreement-service token, the `capture_agreements_password` login and the
configuration keys above: see docs 141 step 8a. The token's scope is unverified (whether the agreement service can issue a token
that reads and cannot write is not known for the installed version): the code, not the token, keeps the supplier to these three reads.
Commissioning gate, before the supplier or the producer is enabled: canary the token's scope (record what a write attempt is
refused with, on a synthetic envelope only, or record that the service cannot restrict it), and confirm a known first-generation
envelope and a known v2 envelope both appear in the listing the supplier wrote (tenant coverage: an account that does not
cover the legacy envelopes holds everybody, as `held_unplaceable_history`; the account has to be put right, not the supplier).
Canary with a real write, never with the grouped read's POST. Also verify the real `GET /envelope` list shape and the real `POST /envelope/get-many` answer against the installed agreement-service version before enabling: the supplier
refuses a page it does not recognise, so a shape the code was not written for shows as a refused listing, never as an empty one.
Scale: the supplier's whole read must finish within 6 seconds (`deadline_exceeded`) and the document within 8 MiB; an account
too large for either is refused, so the producer and the publisher hold (fails closed) until the bound is deliberately raised.
An operator may install a drop-in for the supplier unit that limits its network to the agreement service
(`IPAddressDeny=any` and `IPAddressAllow=<the pinned provider address>`, the same address the configuration pins); it is not
shipped here because the address is the operator's own.

Record effective Unix and database identities plus test reads and refused writes before
requesting activation. On the isolated host, run one cycle and inspect each role:

```sh
systemctl start catalyst-onboarding-source-cycle.service
systemctl show catalyst-onboarding-source@identity.service -p Result -p ExecMainStatus
journalctl -u catalyst-onboarding-source@identity.service --since today
systemctl list-timers catalyst-onboarding-source-cycle.timer
```

The discovery command uses a bounded primary-key cursor, wraps and publishes a new generation
in a repeatable read-only transaction. Only unattempted queued obligations qualify. A retry
refunded for missing source evidence may be observed up to 90 seconds before its due time.
Queued work retains its original dispatch time. For each role, the current batch identifies
the case, effect, input, action and scoped identity digest. The upstream approved query must
resolve the case through the custodian’s approved identity source, verify the complete normalized
alias set hashes to the requested identity digest, then search the exact obligation and earlier
equivalent sends. A digest alone cannot establish identity or authorize a negative result. Each external role reads `pins/<scope>.json` and `captures/<capture_sha256>.json`
from independently protected read-only access. Its capture includes `source`, `dataset`,
`scope` and the complete named `streams` object below. The pin repeats the source, dataset,
scope, case, effect and identity digest. It supplies `complete`, `unknown_intervals`, per-stream
`counts`, `query_sha256`, `capture_sha256`, `observed_at` and `expires_at`. The case register
pin also supplies `register_sha256` and `unattached_coverage` as described in [141](../../000-docs/141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md#history-and-membership-prerequisites).

| Custodian projection | Required streams |
|---|---|
| V2 case register | All cases, unassigned records, intakes, releases, mailboxes, agreements and correspondence within the approved inventory. |
| Identity | Current verified binding or initial challenge, aliases, conflicts and revocations. |
| Membership | Authoritative roster, adoptions, community status and exceptions. |
| Mailbox | Accounts, aliases, reservations, creation, provider verification and prior credentials. |
| Agreements | Instruments, envelopes, signatures, protected custody and exceptions. Both completed instruments must be version-bound and correctly sequenced before first credentials. |
| Correspondence | Frozen requests, outbound attempts, SMTP, Sent copies, filing, uncertainty and suppression. Earlier accepted or uncertain equivalents inhibit replay. |

These adapters qualify independently acquired captures. Production enrollment still needs
each custodian's authoritative extraction, coverage, access and scheduled refresh. Monitor
output capacity, available inodes and retained evidence under the approved retention schedule. Keep
unavailable sources held. Inspect role, generation, requested count, held count, `faults`, `reasons` and the
service exit status through the existing monitoring route; verify the cycle timer and data
freshness independently. The cycle's unit names every unit it starts in `After=`. That is what makes systemd
remember when each one last ended, which the health report asks; it starts nothing. The report waits for the end of a
run under way, and reads once more when one began during the reading, because systemd shows neither the end nor the result
of a unit's last run while it runs.

A publisher's run ends with an error for a fault only: evidence that is missing, broken or out of date, a configuration
that does not fit, or a record that is nobody's own state. The health report then names the source. Members, people from the
first system and everybody with an earlier letter or agreement are held on purpose, many of them for good. They are counted
in `held` and, by reason, in `reasons`, and the run ends well, so that the alarm stays free for faults (dy7.9.23). Neither a
fault nor a hold publishes anything. Document 141, step 9, lists every reason with what it means and what somebody does.

A failed source still permits a subsequent assembly attempt to
withdraw the old decision. Every assembly run first deletes expired receipts and orphaned
`.observation-*` temporary files from the publication directory under its lock, even when the
batch cannot be loaded after a crash. A row whose receipt expired waits through the ledger's
bounded source wait and resumes under the next publication; only a malformed receipt or an
`IMMEDIATE_HOLD` holds it. A stalled cycle leaves a maximum three-minute batch validity,
shortened by the earliest source expiry. For any purpose needing synchronous upstream
revocation, keep it inactive. Before changing an active bounded policy, install the
root-controlled `IMMEDIATE_HOLD` marker in the protected publication directory and verify
both runtime readers refuse. Its presence blocks every new protected receipt lookup.
Removal requires authorized reconciliation. A provider request already underway retains
its existing uncertainty and receipt.
