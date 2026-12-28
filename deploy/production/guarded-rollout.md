# Guarded production rollout

Use `deploy/production/guarded-rollout.sh run "$target"` in the approved host release
entry after authenticating the image, revision, operator, configuration and recovery
point. It replaces the historical rollout's drain, predeploy, apply, smoke and receipt
sequence. In particular, retire the old failure handler that restarted the previous
worker when the image pointer stayed unchanged. The operator must verify the installed
entry point and remove that old invocation from the active release path before the
first migration. A release package must not contain the historical `rollout.sh`. No
current serving configuration is changed by merging this source.

Use the existing host configuration for the Compose deployment, backup adapter,
release operation and estate wrapper. Bind `CATALYST_PREVIOUS_IMAGE` to the observed
content-addressed serving image, `CATALYST_EXPECTED_COMMIT` to the full approved
revision, `CATALYST_DEPLOY_ID` to this operation and `CATALYST_RELEASE_DIR` to its
protected, authenticated release directory (an absolute path). Supply an existing
`DW_STATE_DIR`, an absolute `CATALYST_COMPOSE_FILE`, the established `DW_STACK`, audit
and notification configuration, and `CATALYST_BACKUP_RECEIPTS` and
`CATALYST_DRILL_RECEIPTS` (the directories the health timer already reads). The outer
helper owns the existing release lock. Invoke it in place of the old locking sequence.
The estate wrapper retains its separate deployment lock and post-switch controls and
must pass these variables, including `CATALYST_RELEASE_MANIFEST_SHA256`, through to the
apply hook. Never set `CATALYST_ROLLOUT_REHEARSAL` on a host: it exists only for the
synthetic rehearsal and the guard refuses it anywhere else.

## The release manifest

`MANIFEST.sha256` (in the release directory, `sha256sum` format) lists exactly
these inputs, and no others:

- from the release directory: `check-rollout`, `apply.sh`, `smoke.sh`,
  `deploy-wrapper.sh` and the operator's `rollout-evidence.json`;
- `guarded-rollout.sh` itself;
- the adapters the guard sources or runs, as `adapters/lib.sh`, `adapters/stack.sh`,
  `adapters/predeploy.sh`, `adapters/capture.sh`, `adapters/receipt.sh`,
  `adapters/smoke.sh` (the program `receipt.sh` runs beside itself for its readback; it is
  not the release's `smoke.sh`, which is the estate promotion smoke) and
  `adapters/health_receipts.py`, read from `deploy/staging/adapters/` of the checkout
  beside this script;
- the reviewed code those adapters run, as `config/__init__.py`, `config/release.py` and
  `config/personal_data_scan.py`, read from `config/` of the same checkout.

The release operator supplies the SHA-256 of the manifest file out of band (the
authenticated release approval) as `CATALYST_RELEASE_MANIFEST_SHA256`.

Before it sources or runs anything, reserves the transition, takes a lock or stops a
container, and again in the apply hook, `guarded-rollout.sh` does the following in one
program. It reads the manifest once and hashes that buffer against the supplied digest,
then parses the same buffer. It reads each input once, through a descriptor whose owner
and mode it has checked, hashes the bytes it read and compares them with the manifest.
It requires every input file, its directory, and every parent directory up to the
filesystem root to belong to root and be writable by nobody else; the invoking user does
not count as an owner. It requires the readback beside the script to hash as the
manifest's `check-rollout`, so a manifest cannot bless a stand-in readback that always
succeeds. Finally it writes the same verified bytes into a private directory (mode 0700,
removed when the run ends) laid out as the repository is. That directory is made directly
inside `/run`, which belongs to root, never under `TMPDIR` or the working directory; the
program refuses (`private_directory_not_pinned`, `private_directory_missing`) unless the
directory is a real directory of the running owner, closed to everyone else, whose parent is
that protected base. Everything after that is
sourced or run from the private copy: the adapters, the reviewed code they import, the
readback, `apply.sh`, `smoke.sh`, `deploy-wrapper.sh` and the evidence. Nothing can
change between the check and the use. The apply hook, which the estate wrapper calls
later, is this script again from the release directory: it authenticates anew and runs
from a fresh private copy, so the delay before the switch is never trusted.
`deploy-wrapper.sh` runs from its private copy and must not read files beside itself.

## The readback

`check-rollout <stage> <target image>` is run by the guard at five stages. It observes
the host itself (image label and identity, serving pointer, running containers and
their images, container networks, free space and storage identity, the backup and
restore-drill receipts, the Compose definition's digest and rendered configuration)
and runs the target image's read-only `manage.py catalyst_release readback <section>`
for the database and journal facts (`fence`, `effects`, `roles`, `custody`,
`publication`, `serving`; `config/release_readback.py`). The readback runs in a
read-only transaction that is always rolled back and prints counts, codes, booleans and
one-way digests of row identities only. The one operator input is
`rollout-evidence.json`, authenticated by the manifest and bound to this deploy id,
commit, target and previous image; it supplies what cannot be observed (window,
references, expectations) and is compared with what is observed, never trusted over it.
A refusal prints fixed codes, never data, and exits non-zero, which stops the
transition.

| Stage | Observed and judged |
| --- | --- |
| preflight | Image label and identity are the approved revision and target; the serving pointer and the release's services (web, worker, fetcher and egress) are the baseline image and all four are up (the database and the proxy run their own images and are not judged; egress is a release service since dy7.16.7, so the first release after it needs egress recreated on the baseline image beforehand, see Egress below); free space and storage identity match the evidence; a fresh backup receipt and a fresh restore receipt for the live effect journal ([how one is written](production-restore.md)); the Compose definition's digest; the activation fences in the target's code equal the approved set; the publication mode (below); the maintenance window. |
| fenced | No worker, fetcher, web or egress process; nothing attached to the mail network and nothing but the (stopped) egress proxy on the provider networks; the pending record is this release's; zero running ledger rows; the set of uncertain effects (every source below) is exactly the accepted number; the effect journal readable. The ledger's highest id and the database time of the fence, the journal's identity, position and head, the identities of the uncertain effects, and the effect evidence (the highest id of each table that records a provider call, and the guarded ledger rows already retried, as digests) are saved as the baseline. |
| migrated | Every Catalyst database role exists with no elevated attribute and no membership in another; the runtime and retention grants of the release contract; the read-only `catalyst_source` role holds no write privilege; custody and journal health codes are on the allow-list; the target's commit, no pending migration and no forward-only blocker; the pointer and Compose digest unchanged. |
| before-start | Still fenced; the target's rendered configuration names the target image for web, worker, fetcher and egress; the publication mode again; the activation fences again. |
| serving | The pointer and the release's services (web, worker, fetcher and egress) are the target (the database and the proxy are not judged); exactly one worker, one fetcher, one egress and at least one web; Compose reports egress `healthy` (its own health check); the target's commit and no pending migration; a live worker heartbeat; every health anomaly code on the allow-list; what finished since the fence and the effect evidence since it (below); the fenced journal head is still in the current chain and only expected entry kinds followed it; no uncertain effect that was not in the fenced set. |

**Egress.** Egress (`python -m assessments.egress`) is the fetcher's outbound proxy and its
deny-list boundary, and it runs the Catalyst image. Every release stops it with worker,
fetcher and web, and the deploy adapter recreates it with them, so a change to its deny
logic always ships running. Stopping it in the window is safe: no service depends on it
in Compose, and its only user, the fetcher, is already stopped. The serving stage confirms
exactly one egress on the target image whose Compose health is `healthy`. Production's egress
already runs the serving image (read-only check 2026-12-17: `egress sha256:c53a405a… health=healthy`),
so the first release after this change needs no extra step; if a host's egress ever runs another
image, preflight refuses it (`running_image_is_not_the_baseline`) until it is recreated on the baseline.

**Uncertain effects.** The fenced stage counts, and the serving stage compares by
identity, every place an attempt that may have left the process is recorded as not yet
known: ledger rows in `uncertain`; agreement-envelope, mailbox-provisioning and outbound
mail attempts still `sending` (an outbound attempt whose ledger action is running under a
live lease is a send in flight, an exempt confirmation the serving worker is making now,
and is not counted; an expired lease or any other ledger state is); credential rounds left `*_uncertain` or
`invitation_sending`; and journal records begun and not done (a countersignature, an
erasure with no completion entry). `accepted_uncertain.count` in the evidence is the total
across these sources, as the target image counts them: read it with that image before the
window, never from the last release's evidence. A set larger than 500 per source is refused,
never truncated. A table this release does not have holds no rows.

**What finished since the fence.** The effects readback takes the baseline and
classifies every ledger row that is newer than the fenced highest id or last changed at
or after the fenced database time and is `done` or `failed`: a handler kind is exactly one
of local (reads, sweeps), deciding, guarded, exempt, unguarded (effects the guard never
holds: filing, custody, cancellation, revocation, the CRM projection, the owner's recorded
admission) or a message send, which is classified by what it carries (an address-change
confirmation is exempt; a question, reminder, receipt, decline, staff reply and every
other message is guarded). A deciding kind (`coordinate_case`, `agent_reply`,
`routine_advance`, `run_assessment`, `start_evidence_collection` and the other handlers
whose class has no provider effect of its own) decides and queues: it can finish `done`
on a pass that did nothing, so its `done` row is allowed, and what it queued is a row of
its own kind, judged there. A guarded kind is one whose handler class itself sends,
creates or distributes behind the onboarding guard; both classes are derived from the
effect registry by tests. A kind nobody classified is guarded. In `fail_closed` mode serving refuses any guarded row that
completed (`guarded_effect_completed_since_the_fence`) or failed
(`guarded_effect_failed_since_the_fence`); the exempt six and everything unguarded are
allowed and reported. The per-kind counts are printed (`observed completed since the
fence: guarded[...] exempt[...] allowed[...]`), as fixed labels and numbers, never rows.
In `signed` mode the guard decides on receipts, so a guarded completion is the guard's
own work: it is reported and not refused. The journal check is the same in both modes:
the baseline's identity, position and hash must be in the current chain
(`journal.verify_anchor`), and the kinds appended since may be only the expected ones
(the kinds staff write on the live web: item resolutions, role changes, message
confirmations, withdrawals, uncertain-send decisions, reply-link outcomes, community
revocations and restrictions, address changes and model usage; the kinds the allowed
handlers write: pauses, approvals, queued reminders, community effects, mail erasures,
application closures and access revocations; the four records of an owner-run
erasure, which only removes (`erasure_intent`, `erasure_complete`, `erasure_handoff`,
`erasure_letters`); and the begun marker of a send. A test derives the list from the effect
registry, so the two cannot disagree. A countersignature, a custody record, an erasure replay marker and a
restore or repair marker are refused). A journal
that was empty at the fence is fenced at the genesis hash with no identity and may gain
its `genesis` entry; in any other journal a `genesis` entry is refused. A journal that is
not the fenced one is refused; a journal that merely advanced is not.

**Effect evidence since the fence (dy7.16.3).** A leaked send that is still `sending`,
a retry queued after a provider refusal and a Documenso or mailbox call that has not
finished leave no `done` or `failed` row, so the serving readback also reports what was
created after the fenced ids, by class and label (never by row), and `check-rollout`
prints one line per source (`observed <source> rows since the fence: guarded[...]
exempt[...] allowed[...]`). The sources are:

| Source | Counted | Guarded | Exempt or allowed |
| --- | --- | --- | --- |
| `outbound_message` | message rows created after the fenced highest id, in any status, by the kind of the ledger row that owns each | every message but an exempt one, including a row owned by a kind that never writes a message | an address-change confirmation (`send_message.identity_confirmation`), `provision_withdraw_send`, `member_reset_send` and `send_signed_copy` |
| `envelope_attempt` | Documenso attempts created after the fenced id | `create` and `distribute` | `cancel` and a recorded `orphan_found` match |
| `countersign_claim` | countersignature claims | every one (`claim`) | none |
| `provisioning_attempt` | mailbox attempts | `create` | `read` |
| `credential_setup` | series created after the fenced id, and older series that reached a sent state after the fence | a series created in any state but opened, expired, cancelled or superseded, and an older one that is now `invited`, `invitation_sending`, `invitation_uncertain`, `invitation_failed` or `set_uncertain`, or one in mode `one_time_password` or `one_time_link` whose `set_started_at` is at or after the fence (the worker's welcome round, `provision_welcome_password`; the applicant's own set is mode `set_your_own` and is not counted) (`advanced`) | a series only opened (`opened`) |
| `ledger_in_flight` | guarded ledger rows `running` under an expired lease, and `queued` with an attempt that stands and was not already retried at the fence | those rows | an exempt row in the same state |
| `ledger_running_live` | guarded ledger rows `running` under a live lease | reported only, never refused: the guard's own first pass over a row is a running row, and any effect it then has writes the evidence rows above first | |
| journal | `send_begun` and `community_effect` entries after the fenced head | a send begun for any message but an address-change confirmation (a key that names no message counts), and a community `grant` | a send begun for an address-change confirmation; a community revocation; the erasure, access-revocation and application-closed entries |

In `fail_closed` mode serving refuses any guarded evidence, with one refusal code per
source (`guarded_outbound_message_since_the_fence`, `guarded_envelope_attempt_since_the_fence`,
`guarded_countersign_claim_since_the_fence`, `guarded_provisioning_attempt_since_the_fence`,
`guarded_credential_setup_since_the_fence`, `guarded_ledger_row_in_flight_since_the_fence`,
`guarded_send_begun_since_the_fence`, `community_grant_journalled_since_the_fence`), and
`effect_evidence_unreadable` when the readback does not carry every source. In `signed`
mode it is printed and not refused, except a community grant: in either mode a grant
entry in the journal is refused unless `activations_approved` in the evidence names
`CATALYST_COMMUNITY_GRANTS_ENABLED` true (the fence check has already compared that with
the target's setting). The fenced stage refuses a readback that does not
carry the evidence baseline (`effect_evidence_baseline_unreadable`) or has more than 500
retried guarded rows (`effect_evidence_baseline_too_large`). A countersignature journal
entry is refused in both modes as before (`unexpected_effect_journal_entry`). The
readback reads inside the same read-only transaction and prints counts and fixed labels
only.

**Publication modes.** `fail_closed` (the first release) mounts no publication
directory anywhere. The check refuses any mount, in any service of the Compose project,
whose target is the publication directory, a parent of it or a path under it. The
onboarding guard then finds no receipt, so every discovered or held effect waits and
then holds, and none is dispatched on an absent receipt. Only the guard's six exempt
effects still run: `withdrawal_confirmation`, `identity_confirmation`,
`provision_checklist_create`, `provision_reveal_password` (inert in production while the
credential mode is not the one-time link), `member_password_reset` (an active member's
own reset of a lost mailbox password; never onboarding) and `send_signed_copy` (the
signer's own copy of an agreement both sides signed). The set is
`workflow/onboarding_sources.py` `EXEMPT`, pinned by a test. It needs
`owner_approval_ref`, recorded in the evidence file and therefore in the manifest the
owner authenticated for this deploy id and commit. `signed` requires the commissioned
overlay: read-only bind mounts in web and worker, none in any other service and none
overlapping, a root-owned directory and no hold marker. Verify the host's mounts,
ownership, publisher provenance and a scoped test receipt as in the README before
choosing it.

**History mode.** The readback's `CATALYST_ONBOARDING_HISTORY_MODE` is the mode the guard
will run in: `seven_sources` (the default and the full policy) or `v2_records`, the owner's
temporary mode that lets a V2-native case pass on V2's own records (decision
`owner-2026-12-18-catalyst-temporary-v2-history-mode`). A configured `v2_records` whose last
day has passed, or whose date or reference is unusable, reads as `seven_sources`. Evidence
that approves the mode names `CATALYST_ONBOARDING_HISTORY_MODE: "v2_records"` in
`activations_approved`; any other state of the mode differing from the evidence is
`activation_differs_from_the_approved_set`. `catalyst_health` reports `onboarding_mode`
(mode, last day, days remaining) and pages seven days before the last day and after a lapse.

The last day the code accepts is March 31, 2027. An image from before `catalyst-v2-bbl.25.14` accepts January 15 at the
latest, and none of its processes starts with a later one. So the order matters:

1. Release the new image with the profile as it is, and verify it.
2. Change `CATALYST_ONBOARDING_HISTORY_MODE_UNTIL`, `CATALYST_ONBOARDING_HISTORY_MODE_REF` and the profile's digest, and
   recreate web and worker. `catalyst_health` must then report the new last day in both.
3. Before an older image is started again for any reason, put the earlier profile and its digest back first.

**Named imported cases (`catalyst-v2-bbl.25.31`).** While `v2_records` is in force,
`CATALYST_ONBOARDING_HISTORY_IMPORTED_CASES` lets the listed imported cases pass the same check on V2's own records.
It holds at most three distinct case references and is empty by default; `CATALYST_ONBOARDING_HISTORY_IMPORTED_REF`
names the owner's approval and is required when the list is not empty. No process starts with an unusable list.
A listed case that was adopted as an existing member, or whose import carries a mailbox or a release record, still
does not pass. Filling the list changes the owner's rule of December 18 and 23 for those cases, so it needs his own
decision, a profile change with a new digest and recreated web and worker, like the dates above. `catalyst_health`
reports how many cases are listed. Release the new image first and add the names afterwards.
Before an image from before this change is started again, put back a profile without either name, together with that
profile's digest. The rollout check does not read the list. It is bound only through the profile digest in the host's
compose definition, so compare the profile's list and the count in `catalyst_health` with the owner's approval after
the change and before building evidence. Before a case is listed, settle its waiting reply and acknowledge its old
waiting-reply item, and check the mail host and the records for a mailbox or membership of that person under another
address: the list replaces that check for the named cases. Once a case is listed, the next sweep releases its rows
held for missing source evidence, unless the case is paused, stopped or held for identity or another release refusal applies
(`workflow/release_held.py`); a held closing step then
closes the case and sends its closing note.

**Model-use approvals.** `catalyst_health` reports `model_use`: each purpose's recorded approval as `approved`,
`stale`, `revoked` or `never` against the terms the target image computes. The pre-fence health read with the target
image therefore names `model_use.model_use_approval_stale` or `model_use.model_use_not_approved` when an activation in
force calls a purpose whose approval no longer matches (a changed field list, pack or budget, or a revocation). Recording
an approval is the owner's act (`approve_model_use`); either fix it before the fence or allow-list the code by name in
the evidence's `anomaly_allow_list`.

The activation fences are named in `config/release_readback.py` and judged against
`activations_approved` (default: every automatic step off). A name the readback
reports that this release does not know is a refusal. The ledger classification is
fail-closed in the same way, and a test fails when a handler kind is unclassified or a
registered provider effect sits in a handler classified local.

A serving failure after a correct switch stops the stack (the guard's failure path), so
what serving refuses is limited to the guarded effects and journal and uncertainty facts
above; the operator reconciles by forward recovery as below.

## Evidence file

`rollout-evidence.json` (schema `catalyst-rollout-evidence.v1`): `deploy_id`,
`commit`, `target` and `previous`; `window` (`start`, `end`, UTC, enforced before
serving); `recovery_point_ref`, `restore_drill_ref`, `rehearsal_ref`; `storage`
(`path`, `source` as `df` reports it, `min_free_bytes`); `compose_sha256`;
`publication_mode` and, for `fail_closed`, `owner_approval_ref`;
`activations_approved` (name to value, normally empty); `accepted_uncertain` (`count`
across all sources and, above zero, the reconciliation `ref`); `anomaly_allow_list`
(health codes such as `part.code` the owner accepts for this deploy). The owner
approves the allow-list at deploy time.

## Owner exception for a missing or stale restore-drill receipt

The preflight refuses with `restore_drill_receipt_stale_or_missing` unless the host holds a restore receipt no older
than 35 days. [`scripts/production_restore.sh`](production-restore.md) writes it after it has restored a real backup set.
The receipt names the effect journal that set came from, and the preflight compares it with the journal it just read from
the live system. A receipt from a synthetic drill, a failed run or another system does not count. That stays the rule for
every release. Owner decision `owner-2026-12-18-catalyst-production-first` allows one deployment to proceed without the
receipt, under a recorded exception, because the monthly procedure needs the off-host journal copy, which does not exist
yet. That is a rule of the procedure: the command cannot see where a copy came from.

**What it covers.** The drill receipt only. The recovery (backup) receipt, the window, the storage check, the fence,
the publication mode and every other check are judged as before. An exception never changes `backup_ok`, so
`recovery_receipt_stale_or_missing` stays mandatory.

**How it is recorded.** `scripts/rollout_evidence.py` takes two optional options, and both or neither:
`--restore-drill-exception-ref REF` and `--restore-drill-exception-expires T` (the same time format as
`--window-end`). The reference must equal `--restore-drill-ref`. The expiry must fall after the window start and at
or before the window end, so the exception cannot outlive this deployment's window. The evidence then carries
`restore_drill_exception` with `owner_ref` and `expires_at`. Without the options the key is absent and the evidence
is unchanged. `--verify` applies the same rules to the sealed evidence, and the review summary shows a warning line.

**How it is bound.** The evidence is already bound to the deploy id, commit, target image and previous image, and the
manifest digest the owner supplies out of band covers the evidence file. A changed or added exception changes the
digest. At the preflight, `check-rollout` accepts a missing receipt only when the exception has exactly those two
keys, names the restore-drill reference, has not yet expired and expires at or before the window end. It then prints
one line, `restore-drill receipt missing: accepted for deploy <deploy id> under owner exception <ref> until <time>;
the standard requirement still applies to every other release`. Any other shape is refused with
`evidence_restore_drill_exception`, and an expired or overlong exception leaves the original refusal in place. When
a fresh receipt exists the exception changes nothing.

**Single use.** The digest only proves the sealed file is unchanged, so it cannot stop the same exception being
sealed into a second release. When the preflight passes under an exception, `check-rollout` records the reference
and the deploy id in `restore-drill-exception-uses.json` in the deploy wrapper's state directory, which outlives the
release. A later deploy whose evidence names a recorded reference is refused with
`restore_drill_exception_already_used`; re-running the preflight for the deploy that used it is accepted. An
unreadable record is refused with `restore_drill_exception_record_unreadable`. A new exception needs a new owner
reference.

**What does not change.** The default is unchanged: a release without the exception needs the receipt. The health
timer's `restore_drill.overdue` finding keeps reporting while the receipt is missing, so the gap stays visible. The
exception does not close the deferred recovery work.

## Failure and recovery

The transition records its ID, commit and target durably under the existing wrapper
state before touching the stack. Native migration, apply and smoke keep the
existing operation and fresh backup binding. A failed or interrupted migration
does not authorize any worker restart, even when zero commits were observed.
A rejected switch or failed smoke can cause the estate wrapper to request a
revert. Its target-bound apply hook rejects the previous image before the host
can install its configuration. The guard passes the wrapper a one-use pipe
only after checking the migrated schema, effective grants and the migrated
readback. Calling the apply hook directly with an interrupted operation's pending
record refuses startup.
After a failure, keep the persistent fences,
inspect the recorded stage, actual migration rows, conditional forward-only
boundaries, actual grants and external-effect ledger. A later attempt refuses
a pending marker or an estate HOLD. An operator may release them only after a
separately approved, evidence-backed forward-recovery or compatible fallback
decision. Database reversal and queue replay have no automatic path here.

## Rehearsal

`scripts/rollout_drill.sh` (dev box only, guarded like `scripts/staging_check.sh`)
drives the real guard and readback against synthetic stand-ins, one changed fact per
fault across all five stages and the manifest, and proves each one stops, keeps the
HOLD and pending record, never starts the previous image, writes no receipt and
refuses the next run. It also proves a program swapped in the release directory after
verification is never run. `tests/test_or04_rollout.py` runs the same rehearsal. An
unprivileged user cannot own files as root, so the rehearsal builds its host under
`/tmp` in a directory named `rollout-rehearsal-*` and sets
`CATALYST_ROLLOUT_REHEARSAL` to its own user id; the guard accepts that only for such
a host whose directory also holds the estate state directory (`DW_STATE_DIR`) and the
Compose definition (`CATALYST_COMPOSE_FILE`), the private tree is then made in that host
directory, and a fault proves each refusal, the same inputs without it included.

## Building the package

The package is built locally from a reviewed commit, in two commands (bead dy7.16.6). Neither
contacts a host, a registry or a provider.

```bash
uv run --python 3.14 --no-project python scripts/build_release_package.py <commit> --out <new directory> \
  --host-programs <directory with apply.sh smoke.sh deploy-wrapper.sh> \
  --previous-payload payload-sha256.json     # or, for a first release only: --first-release-unchecked
python3 scripts/rollout_evidence.py --release <out>/release --deploy-id <id> --commit <full commit> \
  --target <image> --previous-image <serving image> --window-start <UTC> --window-end <UTC> \
  --recovery-point-ref <ref> --restore-drill-ref <ref> --rehearsal-ref <ref> \
  --storage-path </abs> --storage-source <df source> --storage-min-free-bytes <n> \
  --compose-file <compose file> --publication-mode fail_closed --owner-approval-ref <ref> \
  [--allow part.code ...] [--activation NAME=VALUE ...] [--acknowledge-first-release-unchecked]
```

The first command writes `<out>/base` (the checkout the guard sits in: `deploy/production/guarded-rollout.sh`
and `check-rollout`, the adapters and the config files the guard lists), `<out>/release` (`check-rollout` and
the three host programs) and `<out>/install-map.json`. Every repository file is read from the
commit's tree object, never from the working tree, with no `GIT_*` variable of the caller's environment
(the git commands run in the checkout named by `--repo`). The commit must be an ancestor of `origin/main`;
`--allow-unmerged` exists for tests and rehearsals and is recorded in the map. The output directory may not
be inside the checkout. The file lists are read from the commit's own
`guarded-rollout.sh` (`RELEASE_FILES`, `ADAPTERS`, `CONFIG`, `EXECUTABLE`), so the package cannot drift
from what the guard verifies, and `rollout.sh` is never included. The three host programs belong to the
estate: they come from `--host-programs` and must hash exactly as the serving release recorded them in its
`payload-sha256.json` (`--previous-payload`, mandatory; a build without it is refused). Only a first
release, which has no serving release to compare with, may pass `--first-release-unchecked`; the map
records it, and the second command then refuses to run without `--acknowledge-first-release-unchecked`
(and refuses the acknowledgement for any other package) and prints a warning. The map also records the
health codes the commit can report, read from its `config/system_health.py` and
`correspondence/health.py`; that needs Python 3.14, the repository's own, hence `uv run --python 3.14`
where `python3` is older. The map lists every file with its tree (`base` or `release`), path, root owner
and group, and mode (`0755` programs, `0644` data) and the directories above them (`0755`, root).

The second command requires the map. It refuses a missing or invalid field with fixed codes
(check-rollout's own where it has one) and writes nothing. It also refuses a window longer than 12
hours, an anomaly allow-list of more than 10 codes or with a duplicate or a code the commit's health
sources do not report, and an activation that is not a fence check-rollout judges or has the wrong
type. Otherwise it prints a review summary to standard error (deploy id, commit, target, publication
mode, approval reference, allow-list, activations and window, and any warning above), writes
`rollout-evidence.json`, then `MANIFEST.sha256` over exactly the names the guard verifies, and
prints the manifest's SHA-256 alone on standard output: the value the owner supplies out of band as
`CATALYST_RELEASE_MANIFEST_SHA256`. It first checks that the release directory holds only the guard's
programs, that the readback beside the guard and the release's copy are the same bytes, that the map
names `--commit` and that nothing the builder made has changed since (the map's hashes). Run it again
after any change.

The private wrapper keeps the rest, and it needs the owner's go: verify the image artifact and its
attestation, upload the package and the digest to the host, install `base` and `release` with the map's
owners and modes (as root, in directories not writable by group or others up to `/`), compare the installed
files with the map, stage the image, and invoke `guarded-rollout.sh run` with the variables above.

## Private release builder (superseded)

The private builder's remaining job is the wrapper's list above. It must not ship the historical
`rollout.sh`, and it must install the package's `base` tree so every file the guard reads is owned by
root, mode 755 for programs and 644 otherwise, in directories owned by root and not writable by group
or others up to `/`. `check-rollout` and `guarded-rollout.sh` must be the same bytes in the checkout
and the release. The release runs as root on a host whose `/run` is root's own, as the release lock
already requires. `deploy-wrapper.sh` must be self-contained. The owner supplies the manifest digest.
