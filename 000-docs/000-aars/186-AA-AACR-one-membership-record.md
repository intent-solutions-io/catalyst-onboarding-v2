# 186-AA-AACR — One membership record and controlled distribution

## Owner report

We stopped discretionary distributions from account lists and removed a retired roster from the
operator's status view. The earlier message went to **194 company and 158 personal addresses**.
There were 352 separate messages. We cannot reliably count distinct people from that evidence.
Of the 194 company addresses, 127 had a current V2 membership link and 67 lacked one.
The owner authorized the communication. The selection process never established permission for
each recipient for that purpose.

Each matching Sent copy had one recipient. We found no exposure of another recipient in the
addressing fields or message. One bounce and one possible external forwarding path need follow-up.
There is no confirmed inappropriate delivery. The available evidence cannot rule one out.
Keep the hold. Do not resend or send a correction. Continue individual support and ordinary onboarding.

The original 65 applications are all present. Twenty-seven independently signed User Agreements
have no originating case. We checked each one privately. All 27 remain held. Three also have a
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
| Applications, all stages | 219 | 219 | Includes all 65 original applications |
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
| Retired roster in status / discretionary sender | Included / unchecked | Removed / blocked | Operator controls changed locally |

## 3. Architecture and tradeoffs

The [adoption command](../../firstgen/management/commands/catalyst_member_adopt.py) discovers a
single private obligation outside the worker. [Seven separate producers](../../workflow/onboarding_adoption.py)
check the completed import, V2 case and erasure state, identity, membership authority, mailbox,
agreements and correspondence for the exact input. The usual new-applicant clearance cannot satisfy it.
[Attachment](../../firstgen/adoption.py) locks claims and rechecks current state. A new case is paused
and has no invented contact verification. An existing active case requires its explicit reference,
verified contact and matching evidence. Native agreement creation and recovery share the claim lock.
The audit event queues no work.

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
suspended imported mailbox cannot qualify. The transport rejects alternate envelopes,
raw messages, extra headers and alternate content before claiming. The installed clients
had fixed options. No evidence showed an override in the original distribution.

Focused retests cover these findings. The [PR](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/395)
records each specialist's disposition for the final revision. A separate independent
operational audit is still required.

## 5. Issues and root causes

Codex used an ad hoc audience and the installed operator client for repeated single messages without checking the whole audience. An auxiliary status
command appended a retired list and could hide a failed V2 lookup. The corrected command reported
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
No mailbox was disabled, renamed or reassigned.

Import preserved independently signed envelopes without creating a case. Worker discovery excluded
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
One lead, one model assistant and three independent specialists participated. Review was
limited to one initial pass and correction checks for named findings. Codex
performed the private comparison, integration, testing and publication work. The existing M Plan
served five MiniMax-M4 calls with 115,355 reported tokens. Four completed. One output reached
its limit and supplied only a partial collision analysis. The source separation, synthetic
erasure cases, envelope concurrency review and final evidence recheck informed the change.
We rejected automatic alias selection, owner-supplied clearance and a proposal to keep adoption
undiscoverable. Credits consumed in plan units were unavailable. No private record was supplied.

Work began at 07:35 UTC. The isolated tests used the existing PostgreSQL harness. The broader focused run
passed 195 checks and caught the contradictory fixture. Its corrected coverage and
the acceptance register passed 36 checks. Another 56 passed after testing the established ownership
rules, stopped agreements and both responses to a lost provider reply. The correction run passed
78 checks. Three transport tests and 24 offline checks against the installed clients passed.
The local Markdown glob included unrelated
Git metadata. Running the same script against the publication files passed with the index. Hosted CI
provides the full run for cross-cutting changes. Repeating the entire suite locally would duplicate
that work. The first commit was ready for independent review at 09:01 UTC. The PR records
elapsed time through the correction checks, integration, hosted runs and review decisions.
Billed minutes are unavailable. No required check was waived.

## PR handoff

Business acceptance: One guarded membership record, preserved history and no unsolicited onboarding or unapproved distribution.

Verification: Private read-only comparison, synthetic PostgreSQL, source publishers, operator clients and the exact revision receipts on the PR.

Migration: No new schema. Preserve existing migrations, role provisioning and receipt isolation through the consolidated release.

Privacy: Individual identity, provider and delivery evidence stays in the restricted companion.

Release prerequisites: Owner release authority, restore evidence, independent source commissioning and separate individual or audience authority.

Rollback and external effects: Withdraw decisions, preserve consumed claims and attachments, verify the hold and revert through the release guard. No production write or mail.
