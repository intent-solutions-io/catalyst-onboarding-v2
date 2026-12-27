# 186-AA-AACR — One membership record and controlled distribution

## Owner report

We blocked discretionary distributions from account lists. The operator's status view now
uses only Catalyst. The earlier message went to **194 company and 158 personal addresses**.
There were 352 separate messages. We cannot reliably count distinct people from that evidence.
Of the 194 company addresses, 127 had a current V2 membership link and 67 lacked one.
The owner authorized the communication. The selection process never established permission for
each recipient for that purpose.

Each of the 352 Sent copies had one recipient. We found no exposure of another recipient in the
addressing fields or message. One bounce and one possible external forwarding path need follow-up.
There is no confirmed inappropriate delivery. The available evidence cannot rule one out.
Keep the hold. Do not resend or send a correction. Continue individual support and ordinary onboarding.

All 65 audited application references match V2 cases. Twenty-seven independently signed User
Agreements lack a case link. We checked each one privately. All 27 remain held. Three also have a
conflicting name or forwarding evidence. We resolved six missing agreement version labels without
altering a document. No person was merged, newly enrolled, contacted or moved by this work.
The service still runs [58e0ba5](https://github.com/intent-solutions-io/catalyst-onboarding-v2/commit/58e0ba560a2dafa5546a1e7e117ea3fa390701be).

The restricted companion contains the ledger, before-and-after view and grouped decisions.
Keep individual approvals pending until independent ownership and current standing are established.
Preserve the two outstanding termination questions for counsel. Review a consolidated release
separately from approval of any individual or audience. This incident remains open.

- **Lane** — full incident report, 000-AA-TMPL v1.0.0, December 27, 2026 UTC, Codex.
- **Work** — catalyst-v2-bbl.25.29 and catalyst-v2-dy7.11.15, branch
  `feat/catalyst-v2-bbl.25.29-membership`, starting at `d2b8471`.
- **Acceptance** — account for all four inventories, preserve protected people and prove a single
  verified attachment with no external effect. Refuse an unauthorized or changed audience.
- **Integration** — [implementation PR](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/395)
  and [register 090](../090-RA-REFF-remediation-register.md). The PR and shared Beads carry the
  exact reviewed revision, checks and eventual merge receipt under 009 §2.3.

## 1. Summary and business value

V2 is the sole operational population. A verified existing member can be recorded without restarting
onboarding or requesting another signature. A mailbox alone supplies no authority. Historical records
remain evidence for custody, conflicts and suppression.

## 2. Scope and results

The first and second read-only observations were at 07:39 and 08:24 UTC. The second includes
local containment and additional evidence checks. Production records remained unchanged by us.
Rows overlap except for the seven mailbox classes. No row can establish a total number of people.

| Measure | Before | After | Interpretation |
|---|---:|---:|---|
| Distinct natural persons | Unknown | Unknown | Identity disputes stay separate |
| Active V2 members with verified primary ownership | 127 | 127 | 94 have contact verification times, 33 lack them |
| Open applications outside active membership | 38 | 38 | Current dossiers, all intake paths |
| Applications, all stages | 219 | 219 | Includes the 65 audited references and eight synthetic cases |
| Company accounts | 218 | 218 | Includes 24 omitted from the send |
| Primary / verified additional | 127 / 0 | 127 / 0 | One possible additional account remains unresolved |
| Shared / service / administrative | 3 / 5 / 2 | 3 / 5 / 2 | Functional classifications are provisional |
| Inactive / unresolved ownership | 3 / 78 | 3 / 78 | Includes accounts requiring suppression review |
| Forwarding and alias rules | 15 | 15 | Separate from account counts |
| No active V2 primary link | 91 | 91 | Includes non-person accounts |
| Confirmed duplicate V2 identities | Unknown | Unknown | No automatic merges |
| Directly verified active NDA / User Agreement coverage | 126 / 126 | 126 / 126 | Same denominator of 127 |
| Active files with paperwork in question | 1 | 1 | Manual evidence requires review, absence unproved |
| Executed agreements / without direct case link | 312 / 39 | 312 / 39 | Includes 27 standalone User Agreements |
| Missing independent execution custody | 4 | 4 | Provider evidence retained |
| Agreement versions unresolved | 6 | 0 | Five explicit signed headers and one exact original-file match |
| Earlier distribution messages / without active links | 352 / 114 | 352 / 114 | 67 company and 47 personal addresses lack a link |
| Purpose checks missing / priority reviews | 352 / 146 | 352 / 146 | Review by destination and person separately |
| Confirmed inappropriate deliveries | 0 established | 0 established | Actual end recipients remain uncertain |
| Open obligations | Held | Held | Ownership, authority, custody, permissions and two counsel decisions |
| Extra list in status / discretionary sender | Included / unchecked | Removed / blocked | Operator controls changed locally |

## 3. Architecture and tradeoffs

The [adoption command](../../firstgen/management/commands/catalyst_member_adopt.py) discovers a
single private obligation outside the worker. [Seven separate producers](../../workflow/onboarding_adoption.py)
check the V2 case register, current case and erasure state, identity, membership authority, mailbox,
agreements and correspondence for the exact input. The usual new-applicant clearance cannot satisfy it.
[Attachment](../../firstgen/adoption.py) locks claims and rechecks current state. A new case is paused
and has no invented contact verification. An existing active case requires its explicit reference,
verified contact and matching evidence. Native agreement creation and recovery share the claim lock.
The audit event queues no work.

Staff see the current case reference, stage, outstanding action and agreements on file. The
independent register check binds the reviewed V2 inventory, coverage digest and review date.
It checks unassigned records too. No other application or address directory is consulted.
Stable internal role and receipt identifiers preserve the existing access boundaries.

The [mailbox check](../../firstgen/mailboxes.py) reuses the existing recovery and
revocation evidence. A bare provider read cannot establish ownership. A staff rejection
or contradictory account observation blocks the link. A historical checklist alone never
authorizes recovery or a distribution.

The [audience command](../../correspondence/distribution.py) starts with a purpose and V2 references.
It checks permissions, ownership, competing claims, suppression, destinations and routes. The
[operator guard](../../scripts/discretionary-mail.cjs) requires a fresh decision before release.
There is no general audience export or new scheduler. A failed handoff may consume an authorization.
Keep it consumed until the sender reconciles the attempt.

## 4. Verification evidence

- PASS — Both private censuses, custody checks and the read-only production preflight. All 27
  proof records were present. Twenty-four cleared local overlap checks alone. No fresh independent
  source bundle was available. The live image lacks the new discovery command.
- PASS — [Synthetic PostgreSQL attachment and rollback](../../tests/test_member_adopt.py),
  [seven-source isolation](../../tests/test_onboarding_sources.py),
  [distribution selection](../../tests/test_distribution.py) and
  [sender checks](../../scripts/test-discretionary-mail.cjs). The selection, acceptance, ordinary
  cycle and workflow inventory run passed 152 tests. Offline operator tests exercised three entry paths.
- PASS — [Isolated publisher rehearsal](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md#owner-requested-member-attachment)
  with real Unix identities, claim expiry, a termination hold and a missing pin fault.
- FAIL then corrected — The first fixture expected obsolete command text. A second used an invalid
  protected transition. Another fixture labeled an existing User Agreement as an NDA. The
  revised fixture adds the contradictory capture later, preserving the competing-claim test.
- NOT RUN — Live attachment, provider changes, message transmission and production release.
- BLOCKED — Operational completion requires individual evidence, deployment and independent acceptance.
  [Hosted checks and specialist decisions](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/395)
  apply only to their recorded revision.

### Independent review

The security, data and workflow reviewers requested changes on `ed81765`. The
revision now checks intake, changed and retained contacts and reservations in both
directions. It locks the affected destinations in order and rechecks them at commit.
An unresolved identity holds the whole audience even if the projected count matches.
Changing member coverage or adoption history invalidates a prior approval. A valid
historical address outside the sender's formats can still participate in collision checks.

A direct provider response and recovery now both use the agreement attempt's duplicate
hold. The latest account observation includes staff-recorded provider evidence, so a
suspended mailbox cannot qualify. The transport rejects alternate envelopes,
raw messages, extra headers and alternate content before claiming. The installed clients
had fixed options. No evidence showed an override in the original distribution.

The three specialists approved `4ff976c` after corrections. Automated review then identified
three more gaps. Replaced requests now require one uninterrupted ownership chain. A checklist
link needs the exact recorded approval and current agreement plus a separate audience decision.
A valid contact can expose a collision even when the sender cannot address it. The client also
rechecks local authorization after claiming. The cutoff and uncertain delivery procedure are
in [039](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#organizational-mail-and-discretionary-distribution-hold-owner-december-27-2026).

On `3eafb35` the data reviewer found an incoming request from another reservation could
go undetected. The workflow reviewer found an outdated decision prompt after withdrawal.
We reproduced both with synthetic PostgreSQL records. Validation now checks the beginning
of each ownership chain for any outside predecessor. Current stage and reviewer authority
control staff guidance. A withdrawal removes decision prompts. A held case remains reviewable.

Focused retests cover these findings. The [PR](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/395)
records each specialist's disposition for the final revision. A separate independent
operational audit is still required.

## 5. Issues and root causes

Codex used an ad hoc audience and the installed operator client for repeated single messages without checking the whole audience. An auxiliary status
command appended a second list and could hide a failed V2 lookup. The corrected command reported
219 cases and propagated simulated upstream failures. The original exclusion work file was
unavailable. The private companion labels the 24 exclusions as reconstructed and preserves the
actual manifest, content, message identifiers, Sent copies and bounce evidence separately.

The evidence linked 111 active dossiers to both company and personal copies and 16
to one copy each. Another 46 pairs have no active link. Those 157 known or possible
pairs, 37 company-only destinations and one personal-only destination account for all
352 messages. No literal destination repeated. One personal address was associated
with an excluded company account. Verify ownership independently. Four prior opt-out
or departure leads had no observed direct or paired message.

The first priority count was 144 messages. At 08:55 UTC we applied the operational ownership
checks to all identified primary requests. They confirmed ownership for 127 and revealed
an existing correspondence hold affecting two more messages. The original snapshots
both show that hold. The corrected count in both columns is **146**. The disjoint
groups are 114 unlinked, two with earlier withdrawal history, 27 personal destinations
missing verification time, one bounce and two subject to the additional hold.
These 146 comprise 69 company and 77 personal addresses. The other 206 still lack a purpose
decision. Fifty-two consistency checks compared the ledger, case coverage, instruments,
mailboxes, saved message identifiers and content digests. No mailbox was disabled,
renamed or reassigned.

An independently signed agreement does not automatically create a case. Worker discovery excluded
the owner-only purpose. The original command also refused known addresses. Creating a duplicate
case or using the input file to clear the guard would defeat the identity check.

## 6. Lessons learned

Record the audience decision and exclusions before sending. Recheck the approved purpose, message,
person and destination immediately before each handoff. [AGENTS](../../AGENTS.md),
[CLAUDE](../../CLAUDE.md), the operating matrix and shared memory apply the same hold.
A completed signature, current membership, control of a contact and permission to communicate
each need their own evidence.

## 7. Operational impact and cost

Of 396 matching instruments, ten were synthetic. Of 386 retained candidates, 312 were completed,
58 awaited signature, 13 were cancelled and three declined. Independent custody covered 308
executions. The 209 stored files and 110 historical packets overlap. An older version alone
cannot justify reissue. Neither a recorded signature nor an inferred date settles termination.

No new production service, scheduled task or database migration. Retain the private observations,
approval records and one-use claims under restricted access. Recovering claims and revoking stale
approvals are additional restore checks. No recovery objective changed. Operator effort, retention
cost and incremental billed spend were unmeasured.

## 8. Rollback and validation

Keep the discretionary hold, withdraw approval access and block claims. Revoke adoption observations,
verify the same input is held, then roll back code through the guarded release procedure. Retain
claims and adoption events through restore. Never undo an attachment by deleting a case or
replaying a message. The synthetic dry run rolls back all writes. The negative publication tests
withdraw a formerly valid observation. No production rollback or new restore measurement occurred.
A separate PostgreSQL rehearsal used a synthetic row written by the serving code. We applied
the four pending migrations, read the row with the candidate, switched back to the serving
code and returned to the candidate. The same row remained readable with no queued effect.
This tests schema compatibility only.
The [December 25 restore drill](176-AA-AACR-release-live-and-recovery-closed.md#the-first-restore-of-a-real-backup)
stopped at erasure replay. No end-to-end recovery time or release receipt was established.

## 9. Next steps

Keep catalyst-v2-bbl.25.29 and catalyst-v2-dy7.11.15 open through verified disposition.
Resolve the 14 off-case pending User Agreements, including the twelve tracked by catalyst-v2-bgl.18.5,
without automatic reissue. Preserve the retirement evidence in catalyst-v2-bgl.18.19 and the
termination decisions in catalyst-v2-bbl.18.1. Stop for independent audit. The preserved return
point is catalyst-v2-dy7.9.17, the User Agreement signing link after verified NDA execution.

## SDLC and CI/CD efficiency

The change affects identity, privacy, agreement ownership, restore safety and dispatch.
One lead, one model assistant and three independent specialists participated. Each
specialist reviewed the implementation once and revisited only corrections and their impact. Codex
performed the private comparison, integration, testing and publication work. The existing M Plan
served five MiniMax-M4 calls with 115,355 reported tokens. Four completed. One output reached
its limit and supplied only a partial collision analysis. The source separation, synthetic
erasure cases, envelope concurrency review and final evidence recheck informed the change.
We rejected automatic alias selection, owner-supplied clearance and a proposal to keep adoption
undiscoverable. Credits consumed in plan units were unavailable. No private record was supplied.

Work began at 07:35 UTC on December 27. The first candidate was ready at 09:01.
The first correction reviews ended at 09:18. The table records overlapping selections,
never a sum of distinct tests. Local runs used `scripts/test.sh` with `PYTEST_ARGS` and
synthetic PostgreSQL 16.15. The pinned runtime reported Python 3.14.10. The root check
used the same Compose services with the hosted UID and an isolated staged tree.

| Start UTC | Working revision and selection | Measured result and pytest seconds |
|---|---|---|
| 08:00, 08:03 | `d2b8471` plus edits, attachment fixtures | 4 passed / 1 failed in 69.32, 91 / 1 in 389.14 |
| 08:12, 08:15 | Audience and ownership claims | 14 passed in 111.56, 23 in 287.67 |
| 08:29, 08:39 | Selection, dispatch, acceptance and owner paths | 152 passed in 185.79, 195 / 1 in 680.52 |
| 08:47, 08:54, 09:00 | Database roles, restrictions and aliases | 36 passed in 153.66, 56 in 224.73, 115 in 64.50 |
| 09:07 | `ed81765` plus review fixes | 78 passed in 386.67 |
| 09:32, 09:38 | `4ff976c` plus audience and register edits | 18 passed in 114.83, 133 in 192.36 |
| 09:43 | Staff wording and coverage | Interrupted after 65 passes and one stale capitalization assertion |
| 09:48, 09:54 | Tree `4c77591`, hosted failures, runbook, roles and test inventories | 47 passes before interruption, 126 in 202.87 on resumption, 170 distinct passes |
| 09:57 | Staff screens, owner command and agreement holds | 7 passed in 96.93 |
| 10:04 | `3eafb35` with regression tests for both findings | All three failed as expected in 55.62 |
| 10:06 | Tree `f3aadd2`, ownership, current stage, protected forms and inventories | 53 passed in 284.46 |

The [first hosted runtime run](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/52087124851)
on `4ff976c` passed 6,979 and failed six in 27m 17s. Seven jobs used 5,563 runner seconds
and retained four artifacts totaling 8,611,076 bytes. We should have included root identity,
the durable claim writer, the receipt mode inventory and application import boundaries
in the first local selection. We fixed all four causes. Two local test processes stopped
early. One invalid local selector stopped before collection. The affected checks ran again
after correcting the selection or resuming the suite.

Four synthetic transport tests and 24 offline installed-client checks passed. The local
Markdown glob included unrelated Git metadata. The publication snapshot passed with
the index. The full hosted suite is necessary for shared identity and dispatch code.
A second local full suite would duplicate it. The PR records final timing, exact revisions,
review decisions, hosted results and integration. Cache rates and billed minutes were
unavailable at publication. No required check was waived.

## PR handoff

Business acceptance: One guarded membership record, preserved history and no unsolicited onboarding or unapproved distribution.

Verification: Private read-only comparison, synthetic PostgreSQL, source publishers, operator clients and the exact revision receipts on the PR.

Migration: No new schema. Preserve existing migrations, role provisioning and receipt isolation through the consolidated release.

Privacy: Individual identity, provider and delivery evidence stays in the restricted companion.

Release prerequisites: Owner release authority, restore evidence, independent source commissioning and separate individual or audience authority.

Rollback and external effects: Withdraw decisions, preserve consumed claims and attachments, verify the hold and revert through the release guard. No production write or mail.
