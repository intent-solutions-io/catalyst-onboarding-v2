# Milestone 1.5 guarded production release and applicant recovery

## Catalyst operational health — Attention required

The corrected application is serving. One blocked applicant completed activation. Twenty-one
of the original 22 cases still require company action. Two have missing address proofs.
The production release passed. Operational acceptance remains open on `catalyst-v2-bbl.24`.

### People needing owner attention

Three qualification decisions remain reserved for individual review. The evidence concerns
claims without corroboration, flagged source material and a repeated submission with a hold.
Delay keeps these applicants at decision. Preserve a separate existing business approval until
verified correspondence, question settlement and authenticated decision capture are possible.

### People waiting on Intent Solutions

Read-only censuses at 23:29:26 and 23:39:45 covered all 205 applications. Compare distinct verified
contacts with open duties, stages, unresolved inbound records, question links, interpretation
attempts, staff reasons, agreement states, setup histories and ledger actions using the method
in report 154. Worker settings and previews govern effective automation. A management container
has different defaults. Verified contact keys cannot independently prove person-level identity.

| Company duty | Before | After | Next responsible action |
|---|---:|---:|---|
| Replacement activation | 1 | 0 | Completed and verified |
| Address proof | 2 | 2 | Identity reviewer reconciles original address and pending proposal |
| Material answers | 8 | 8 | Authenticated reviewer records each question outcome |
| Qualification | 3 | 3 | Owner decides individually |
| Wording | 1 | 1 | Reviewer removes an unsupported commitment |
| Programme questions | 2 | 2 | Correspondence staff verify approved answers before lifting pauses |
| Agreements | 4 | 4 | Reconcile signer, thread and terms with agreement operations or counsel |
| Mailbox | 1 | 1 | Verify three unmatched messages before authorizing release |

After recovery, elapsed time since outstanding evidence was under one hour for zero cases,
one to four hours for zero, four to twelve hours for one, twelve to 24 hours for zero,
24 to 48 hours for two, two to seven days for seven, seven to fourteen days for five and
over fourteen days for six. The earliest evidence dates to November 17 at 03:38. An intervening
challenge prevents attributing that entire interval to the company. Exclusive wait remains
unknown (`catalyst-v2-0es.4`). No resolution date was established.

### Normal applicant waiting and inactivity

Both reads found 26 within scheduled windows, comprising 12 answer requests, 12 signature
requests and two unopened one-time links. The agent replaced two expired links at 22:14 UTC
before deployment. Both new sends were recorded, with expiry December 22 around 22:15 UTC.
Redemption remains outstanding. No operator resend occurred.

Thirteen other lapsed cases, five restrictions and one historical reminder commitment remain
separate. One additional lapsed case is in the proof group. The worker found zero eligible
inactivity or verification closures. None were executed. Keep the existing January 20 earliest
question closure boundary and the prospective timing rollout separate as in report 154.

### Automation health and business outcome

Active applications rose from 110 to 111 and open applications fell from 67 to 66. Fourteen
withdrawals and fourteen closures were unchanged. No queued or running terminal actions appeared
in the follow-up. The only stage change was the recovered activation. The approved dry run
found a current receipt for one held action after both instruments had verified signing and
custody, a single completed reveal and no stop request. The operator released that action alone
at 23:39:26. The worker completed it at 23:39:28. Application, provisioning request, activation
event and ledger agreed. Both associated wait items resolved. No second welcome was needed.

The proof warning correctly identified both prior challenge pairs. Both pairs had server
acceptance but neither contained the required confirmations. The existing deadlines are
December 23 and January 1. Expiry escalates a conflict. It cannot establish ownership.
Retain the verified original address, obtain an authenticated original-thread response and
resolve the identity hold through authorized review. Neither mismatch justifies inactivity.
No admission or envelope exists for the reported application.

Nine trusted messages across eight cases had completed advisory readings. Two earlier invalid
outputs were superseded. Five readings proposed all questions satisfied, three included partial
answers and one reported questions unaddressed. Three keyword referrals involved technical or
work contexts. Their review stays with authorized staff. No authority was inferred from a model
proposal. All five standing backfills were enabled. Preview found 12 replies still owned,
ten without resolved review and six without response evidence. Address offers excluded two
authentication failures and one old message. No eligible backfill remained.

Six unowned replies remained on paused cases. Two reconciliation gaps concerned already active
members. Unassociated records numbered 185 in both reads and cannot be counted as additional
people. The resolver refused three agreement lapse keys despite completed lapse actions.
These need verified staff acknowledgement or supported key handling, with no replay. One
countersignature preview refused a live sibling. The mailbox hold protected unresolved mail.
The absence of ownerless cases in the projection does not prove message settlement.

## Approved inputs and execution evidence

All times are UTC on December 21, 2026 unless specified. [Report 154](154-AA-AACR-applicant-recovery-and-automation-integrity.md)
covers the diagnosis, regression evidence and prospective inactivity decision. Independent owner
review authorized each exact candidate. [PR 362](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/362#issuecomment-7925322112)
integrated at 20:18:28. [PR 363](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/363#issuecomment-7926757753)
integrated at 21:12:56. Only the latter's release tooling was needed to validate the activation warning.

| Evidence | Exact value |
|---|---|
| Application | `a46a45bd00a24640f03bd9f971fe3dc5a34623f1` |
| Application tree | `3dd900b2e8b61e74bc9ee0b3c0df30d13d3a88ad` |
| Release tooling | `0fdde52f8d3c1143a12ae92961dda345cae6e07c` |
| [Attested archive](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/50890041964) SHA-256 | `e1811c8754f5e9e9de5766ef85290bcf0f1a91ff05b865d9dd48a143b74b2226` |
| Production containerd index | `sha256:538a6323d65e41bf928289019e5b1b03c6dd39840eb1a7e38399be352558c125` |
| Platform manifest | `sha256:91599528f5e9bc79d8f5f55132875f08f564434657c9f69da5ded75c784af43a` |
| Docker configuration | `sha256:3bf386a9e74f410af7eee94cdf5650d29dbcbbd2dbf4fa54ff9152a6d233640b` |
| Sealed rollout manifest SHA-256 | `b038154b5ceeec62b0d1d2bed501d437d35c40ac2a42dfbe62dd558673efe1f6` |
| Deployment | `20261221T210000Z-a46a45b-r1` |
| Corrected GO | `owner-2026-12-21-catalyst-m15-a46a45b-r2` |
| Drill exception | `owner-2026-12-21-catalyst-m15-restore-a46a45b` through December 22 at 03:00 |

The first approval named the Docker configuration. The runtime reported the index. Promotion
stopped before interruption. Checking provenance, archive contents, platform, layer digests and
revision established that both belonged to the same build. The owner corrected the target.
[Release control §5](../032-OD-CHNG-release-control-and-host-requests.md#5-production-image-identity-for-release-approval)
now requires each identifier in future requests. No substitute image was built.

## Guarded rollout and recovery

The prior release was `e53b4e33b713fe14aaf93f3512bef9452da33b6f`. Revalidated the protected
configuration, isolated capture login, recovery access and sealed manifest. The wrapper found
the drill exception unused and recorded its use. The previous erasure intent remained the one
known uncertain journal entry. The release did not clear it.

| UTC | Observation |
|---|---|
| 23:33:33 | Guard started. Worker heartbeat and preflight passed before fencing |
| 23:33:43–23:33:47 | Last public 200 then first 502 on the application page |
| 23:36:58 | Fresh fenced backup bound to deployment before migrations |
| 23:38:04 | First observed public 200 after interruption |
| 23:39:05 | Host receipt recorded deployment check and smoke pass |
| 23:39:06 | Guard exited successfully without a hold |

The sampled interruption was approximately 257 seconds. The egress stop consumed about three
minutes of the interval. The encrypted backup passed ciphertext validation, owner decryption,
journal anchor, manifest, 72 table and 177 document checks. Independent journal shipping and
a full restore drill remain outstanding. Never reuse this exception. Preserve the migration
fence and use guarded forward recovery for incompatible schema or effects. Restore only under
the recovery procedure with journal reconciliation before reopening writers.

Workflow migrations 0014–0016 applied. No migration remained pending. The agreement capture
role could read nine tables and write none, without schema creation. The capture unit was
absent. No history commissioning occurred. The host receipt, running web, worker and fetcher
matched the approved commit and index. Database and egress were healthy. The collector and
agreement reads completed. Provider enrollment was configured. The ledger showed no expired
lease or new uncertain send. No live refusal, duplicate, withdrawal or credential test was induced.

Before interruption the worker flagged issued agreements, overdue activation, reply processing,
erasure handoff, absent journal shipment and unowned replies. Outstanding signatures and
correspondence require case review. Erasure handoff and journal shipment remain separate duties.
The new proof warning matched the two reconciled cases. The activation warning cleared on
promotion before actual activation. Only the later event established recovery.

MiniMax M3 remained advisory for assessment and interpretation. Seven model purposes read
approved. Routine progression and agent correspondence remained at level two. Countersigning
and mailbox release retained automatic mode. Credential delivery retained one-time links.
The worker retained V2 records through January 15, 2027 and the existing delegated permissions.
No new provider, model or authority was enabled.
The 23:44:58 coordinator sweep completed and queued its successor. Seven collection actions
and 64 agreement reads had completed since fencing by the follow-up read.

## Engineering efficiency and audit boundary

Reused [application CI](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/50890045835),
[CodeQL](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/50890041881)
and the attested build. Release rehearsal passed 212 synthetic checks in 365.71 seconds.
The release evidence change is documentation only. Validate Markdown, index, paths, staged
privacy and commit evidence locally. Hosted results and independent acceptance belong to
the exact publication revision. Keep restricted logs, applicant evidence and backup material
out of public history. See [register 090](../090-RA-REFF-remediation-register.md).

Keep `catalyst-v2-bbl.24` open with `bbl.18.4`, `bbl.14` and `0es.4` as related work.
Milestone 2 remains parked at `e12315b` for `dy7.9.20` and `dy7.9.21` pending audit and owner direction.

## PR handoff

Business acceptance: Verify production identity and the recovered activation while preserving unresolved obligations.

Verification: Guarded receipt, running image comparison, worker health, backup integrity, before and after censuses and documentation checks.

Migration: Production applied workflow 0014 through 0016. This report adds no migrations.

Privacy: Aggregate evidence only. Private records and recovery material stay outside Git and shared Beads.

Release prerequisites: This documentation requires no deployment. Any later deployment needs fresh recovery evidence and authority.

Rollback and external effects: Revert documentation through review. Preserve production receipts, holds and recorded effects. Do not replay.
