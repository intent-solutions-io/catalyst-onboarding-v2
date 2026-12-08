# Guarded production rollout

Use `deploy/production/guarded-rollout.sh run "$target"` in the approved host release
entry after authenticating the image, revision, operator, configuration and recovery
point. It replaces the historical rollout's drain, predeploy, apply, smoke and receipt
sequence. In particular, retire the old failure handler that restarted the previous
worker when the image pointer stayed unchanged. The operator must verify the installed
entry point and remove that old invocation from the active release path before the
first migration. No current serving configuration is changed by merging this source.

Use the existing host configuration for the Compose deployment, backup adapter,
release operation and estate wrapper. Bind `CATALYST_PREVIOUS_IMAGE` to the observed
content-addressed serving image, `CATALYST_EXPECTED_COMMIT` to the full approved
revision, `CATALYST_DEPLOY_ID` to this operation and `CATALYST_RELEASE_DIR` to its
protected, authenticated release directory. Supply an existing `DW_STATE_DIR`,
the established `DW_STACK`, audit and notification configuration. The outer helper
owns the existing release lock. Invoke it in place of the old locking sequence.
The estate wrapper retains its separate deployment lock and post-switch controls.

The release directory contains the reviewed native `apply.sh`, `smoke.sh` and
`deploy-wrapper.sh` and a separately authenticated host readback executable
named `check-rollout`. The readback takes a stage name and the target image.
Supply it from the reviewed operation package. Its stages require this evidence:

| Stage | Required host evidence |
| --- | --- |
| preflight | Exact baseline identities and authorized image, independent recovery point, approved maintenance window, actual storage identity, capacity, historical-source publication and readable provenance, rehearsal and effective fence configuration. |
| fenced | Persistent maintenance and external-effect fences surviving a child or host interruption; zero in-flight uncertain effects or documented safe reconciliation, stopped application processes, no external dispatch routes. |
| migrated | Full effective role matrix for the operation, valid custody mounts, authorized migration inventory and applicable forward-only history; preserve the production containment configuration. |
| before-start | Verify the qualified storage, signed publication or expressly approved fail-closed configuration and separate action exclusions on the exact target. External effects remain fenced through startup. |
| serving | Verify the exact serving images and grants, effective holds, model permissions, worker selection, healthy collector/heartbeat, operational alerts, applicant-effect baseline and release receipt inputs. |

A nonzero readback stops the transition. Verify the protected ownership, access and
content digests of all four release programs in the release operator's existing
preflight. Bind qualifying evidence to the actual revision and observation window.
A generic success program cannot qualify these checks. The canonical transition
also compares the actual Catalyst migration names with the target image and checks
effective runtime and retention privileges with a read-only database transaction.

The transition records its ID, commit and target durably under the existing wrapper
state before touching the stack. Native migration, apply and smoke keep the
existing operation and fresh backup binding. A failed or interrupted migration
does not authorize any worker restart, even when zero commits were observed.
A rejected switch or failed smoke can cause the estate wrapper to request a
revert. Its target-bound apply hook rejects the previous image before the host
can install its configuration. The guard passes the wrapper a one-use pipe
only after checking the migrated schema and effective grants. Calling the
apply hook directly with an interrupted operation's pending record refuses startup.
After a failure, keep the persistent fences,
inspect the recorded stage, actual migration rows, conditional forward-only
boundaries, actual grants and external-effect ledger. A later attempt refuses
a pending marker or an estate HOLD. An operator may release them only after a
separately approved, evidence-backed forward-recovery or compatible fallback
decision. Database reversal and queue replay have no automatic path here.
