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
protected, authenticated release directory. Supply an existing `DW_STATE_DIR`,
the established `DW_STACK`, audit and notification configuration, and
`CATALYST_BACKUP_RECEIPTS` and `CATALYST_DRILL_RECEIPTS` (the directories the health
timer already reads). The outer helper owns the existing release lock. Invoke it in
place of the old locking sequence. The estate wrapper retains its separate deployment
lock and post-switch controls and must pass these variables, including
`CATALYST_RELEASE_MANIFEST_SHA256`, through to the apply hook.

## The release directory and its manifest

The release directory is owned by root and writable by nobody else. It holds the
reviewed native `apply.sh`, `smoke.sh` and `deploy-wrapper.sh`, the reviewed
`check-rollout` from this directory, the operator's `rollout-evidence.json` and a
`MANIFEST.sha256` in `sha256sum` format that lists exactly these six names: those five
files and `guarded-rollout.sh` itself. The release operator supplies the SHA-256 of
the manifest file out of band (the authenticated release approval) as
`CATALYST_RELEASE_MANIFEST_SHA256`.

Before it reserves the transition, takes a lock or stops anything, and again in the
apply hook, `guarded-rollout.sh` refuses unless the manifest hashes to that digest,
names exactly the six inputs, every file hashes as listed and is a regular file owned
by root or the invoking user and not group- or world-writable, and the release's
`check-rollout` is byte-identical to the reviewed one beside `guarded-rollout.sh`.
The last comparison is what stops a manifest that blesses a stand-in readback that
always succeeds. The staging adapters it sources come from the authenticated
repository checkout, as before.

## The readback

`check-rollout <stage> <target image>` is run by the guard at five stages. It observes
the host itself (image label and identity, serving pointer, running containers and
their images, container networks, free space and storage identity, the backup and
restore-drill receipts, the Compose definition's digest and rendered configuration)
and runs the target image's read-only `manage.py catalyst_release readback <section>`
for the database and journal facts (`fence`, `effects`, `roles`, `custody`,
`publication`, `serving`; `config/release_readback.py`). The readback runs in a
read-only transaction that is always rolled back and prints counts, codes and
booleans only. The one operator input is `rollout-evidence.json`, authenticated by the
manifest and bound to this deploy id, commit, target and previous image; it supplies
what cannot be observed (window, references, expectations) and is compared with what
is observed, never trusted over it. A refusal prints fixed codes, never data, and
exits non-zero, which stops the transition.

| Stage | Observed and judged |
| --- | --- |
| preflight | Image label and identity are the approved revision and target; the serving pointer and every running container are the baseline image and web and worker are up; free space and storage identity match the evidence; fresh backup and restore-drill receipts; the Compose definition's digest; the activation fences in the target's code equal the approved set; the publication mode (below); the maintenance window. |
| fenced | No worker, fetcher or web process; nothing attached to the mail network and nothing but the egress proxy on the provider networks; the pending record is this release's; zero running ledger rows and exactly the accepted number of uncertain effects; the effect journal readable. The ledger counts and the journal head are saved as the baseline. |
| migrated | Every Catalyst database role exists with no elevated attribute and no membership in another; the runtime and retention grants of the release contract; the read-only `catalyst_source` role holds no write privilege; custody and journal health codes are on the allow-list; the target's commit, no pending migration and no forward-only blocker; the pointer and Compose digest unchanged. |
| before-start | Still fenced; the target's rendered configuration names the target image for web, worker and fetcher; the publication mode again; the activation fences again. |
| serving | The pointer and every running container are the target; exactly one worker; the target's commit and no pending migration; a live worker heartbeat; every health anomaly code on the allow-list; the count of completed applicant-facing effects, the effect journal head and the uncertain count unchanged from the fenced baseline and no ledger row missing. |

**Publication modes.** `fail_closed` (the first release) mounts no publication
directory anywhere. The onboarding guard then finds no receipt, so every discovered or
held effect waits and then holds, and none is dispatched on an absent receipt. Only
the guard's exempt effects (withdrawal and identity confirmations, checklist creation)
still send. It needs `owner_approval_ref`, recorded in the evidence file and therefore
in the manifest the owner authenticated for this deploy id and commit. `signed`
requires the commissioned overlay: read-only bind mounts in web and worker, none
elsewhere, a root-owned directory and no hold marker. Verify the host's mounts,
ownership, publisher provenance and a scoped test receipt as in the README before
choosing it.

The activation fences are named in `config/release_readback.py` and judged against
`activations_approved` (default: every automatic step off). A name the readback
reports that this release does not know is a refusal. The effect classification is
fail-closed: a ledger kind not listed there as local counts as an effect.

A worker that finishes an applicant-facing effect between the fence and the serving
check, or any change to the journal head, holds the release even when that effect was
legitimate (for example a withdrawal confirmation): the operator reconciles it by
forward recovery as below. This is deliberate; the window is seconds long.

## Evidence file

`rollout-evidence.json` (schema `catalyst-rollout-evidence.v1`): `deploy_id`,
`commit`, `target` and `previous`; `window` (`start`, `end`, UTC, enforced before
serving); `recovery_point_ref`, `restore_drill_ref`, `rehearsal_ref`; `storage`
(`path`, `source` as `df` reports it, `min_free_bytes`); `compose_sha256`;
`publication_mode` and, for `fail_closed`, `owner_approval_ref`;
`activations_approved` (name to value, normally empty); `accepted_uncertain` (`count`
and, above zero, the reconciliation `ref`); `anomaly_allow_list` (health codes such as
`part.code` the owner accepts for this deploy). The owner approves the allow-list at
deploy time.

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
refuses the next run. `tests/test_or04_rollout.py` runs the same rehearsal.

The private release builder must ship `guarded-rollout.sh`, `check-rollout`, the
manifest and the evidence with the three native programs and must not ship the
historical `rollout.sh`.
