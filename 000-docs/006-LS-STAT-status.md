# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Earlier snapshot | 2026-12-20T19:10Z (`catalyst_health` and named settings in the running worker, read-only counts, repository state) |
| Classification | Public; aggregate counts only |
| Latest operational review | [188](000-aars/188-AA-AACR-production-release-and-member-support.md) covers individual support and the release verified on December 27 at 21:47 UTC. |
| Production | `cab5bee` (#401), deployment `20261228T190000Z-cab5bee-r1`, verified 2026-12-28T22:39Z ([193](000-aars/193-AA-AACR-release-live-and-holders-attached.md)). |
| Release and reconciliation | [193](000-aars/193-AA-AACR-release-live-and-holders-attached.md) records the release and the one-time reconciliation of December 28: 41 holders recorded on one case each, 5 active, 25 with an NDA to sign, 11 dated December 30. |
| Mailbox investigation | [189](000-aars/189-AA-AACR-company-mailbox-investigation.md) covers all 218 company mailboxes. |
| Existing mailbox recovery | [191](000-aars/191-AA-AACR-existing-mailboxes-kept-and-one-time-reconciliation.md) fixes the second-mailbox defect and builds the one-time reconciliation of the holders outside active membership. Released December 28; the run is reported in 193. |
| Activation after an outage | [192](000-aars/192-AA-AACR-activation-after-a-login-host-outage.md) lets a member become active after a login-host outage closed the first setup round. Released December 28; the member who waited is active. |
| Membership remediation | [190](000-aars/190-AA-AACR-membership-and-access-remediation.md) gives each of the 81 holders a status and a next action. The fix for catalyst-v2-bbl.25.30 is live since December 28. |
| Membership review | [187](000-aars/187-AA-AACR-membership-and-identity-review.md) supplies the baseline. The restricted register holds individual evidence. Discretionary distributions and unverified attachments remain suspended. |
| Milestone reports | [185](000-aars/185-AA-AACR-mailbox-and-first-credential-evidence.md), [184](000-aars/184-AA-AACR-completed-import-and-membership.md), [183](000-aars/183-AA-AACR-the-alarm-tells-known-people-from-a-fault.md), [182](000-aars/182-AA-AACR-two-lists-that-show-who-is-already-known.md), [181](000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md), [180](000-aars/180-AA-AACR-a-broken-model-connection-is-retried.md), [179](000-aars/179-AA-AACR-a-password-link-without-a-confirmed-address.md), [178](000-aars/178-AA-AACR-letters-that-arrive-after-an-erasure.md), [177](000-aars/177-AA-AACR-independent-proof-of-stored-agreements.md), [176](000-aars/176-AA-AACR-release-live-and-recovery-closed.md), [175](000-aars/175-AA-AACR-operational-continuity-and-consolidated-release.md), [174](000-aars/174-AA-AACR-mail-without-an-application-stays-in-the-report.md), [173](000-aars/173-AA-AACR-signing-link-again-after-a-return.md), [172](000-aars/172-AA-AACR-line-breaks-of-an-html-only-reply.md), [171](000-aars/171-AA-AACR-shorter-times-for-new-requests-only.md), [170](000-aars/170-AA-AACR-fewer-of-our-own-notes-hold-a-step.md), [169](000-aars/169-AA-AACR-the-owners-answers-on-ai-tools-and-naming.md), [168](000-aars/168-AA-AACR-a-copy-of-every-signed-agreement.md), [167](000-aars/167-AA-AACR-two-corrections-before-the-next-release.md), [166](000-aars/166-AA-AACR-last-blocked-applicants-and-member-password-reset.md), [165](000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md), [164](000-aars/164-AA-AACR-permanent-journeys-and-reply-automation-readiness.md), [163](000-aars/163-AA-AACR-applicant-recovery-window-and-missing-operations.md), [162](000-aars/162-AA-AACR-reply-continuation-qualification-and-release-readiness.md), [161](000-aars/161-AA-AACR-autonomous-onboarding-operational-acceptance-and-applicant-backlog-recovery.md), [160](000-aars/160-AA-AACR-staff-assistance-and-mail-verification.md), [159](000-aars/159-AA-AACR-private-staff-browser-access.md), [158](000-aars/158-AA-AACR-approved-admissions-and-applicant-progression.md), [157](000-aars/157-AA-AACR-applicant-operations-and-correspondence.md), [156](000-aars/156-AA-AACR-operational-recovery-and-applicant-obligations.md), [155](000-aars/155-AA-AACR-production-release-and-applicant-recovery.md), [154](000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md) |

## December 30 public intake

The request form and signing return served HTTP 200 again on December 30 after a
failed proxy start at boot. The application stayed on `cab5bee`. [Report 202](000-aars/202-AA-AACR-request-form-boot-recovery.md)
covers the incident and proposed persistent service policy. Check the [integration record](090-RA-REFF-remediation-register.md#operational-recovery-integration)
and `catalyst-v2-ck7` for installation evidence. `catalyst-v2-701` tracks the first
subsequent boot. No application release or change to admission follows from this work.

## December 29 engineering handoff

[Report 194](000-aars/194-AA-AACR-later-signing-links.md) resumed Milestone 2 with `catalyst-v2-dy7.9.17`.
[PR #404](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/404) integrated the later link check at
`02bf437bd46f3e3cc9298cee466b313bf2306b5b`. [Report 195](000-aars/195-AA-AACR-signing-reminder-evidence.md) covers
the signing timer and numbered link under `catalyst-v2-dy7.11.7.1`.
[PR #405](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/405) integrated both checks at
`f922fcc4b7e1922acfb23855a8eba6e3688df262`. Production deployment and trial of a real due reminder remain separate.
[Report 196](000-aars/196-AA-AACR-complete-sent-listing.md) covers the Sent reader under `catalyst-v2-dy7.9.18.1`.
[PR #406](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/406) integrated the counted listing at
`3c42c61e21d46c9f447ed2080e715e88d748aa18`. Real folder timing, credential isolation and the authorized copy trial
under `dy7.9.14` remain open. [Report 197](000-aars/197-AA-AACR-clarification-reminder-evidence.md) covers the engineering child of
`dy7.11.4`. It checks the outstanding question and earlier deliveries again when a reminder is due.
[PR #407](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/407) integrated this work at
`60be3f3bb5715cfcc42a4161291644c8058bd982`. The live trial still needs the installed sources and separate authority.
[Report 198](000-aars/198-AA-AACR-closing-after-accepted-reminders.md) covers `bbl.25.9` and `bbl.25.33`. Check the accepted final
signing reminder and any subsequent reply again before sending the closing note. The independent
evidence cycle for lapse and note remains open under `dy7.11.5`.
[PR #408](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/408) integrated the local checks at
`2779f5d3e2f9634c7c62032c567d3ef92bf0008d`. [Report 199](000-aars/199-AA-AACR-first-verification-evidence.md)
covers the first engineering child of `dy7.14.1`, `dy7.9.24` and `dy7.14.2`. The synthetic verification worker
waits on missing evidence and checks new holds after publication. Four source query identities change.
Follow [141 step 9](141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md#step-9-the-first-all-seven-cycle-under-hold-a-sandboxed-synthetic-positive-and-the-trials) before commissioning.
[PR #409](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/409) integrated the synthetic trial at
`5412c176347e2b32e33f8fa7a4c1f74957bc87d1`. [Report 200](000-aars/200-AA-AACR-countersignature-recovery.md)
covers `dy7.10.3` and `dy7.11.18`. An uncertain countersignature requires a fresh read or reconciliation.
[PR #410](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/410) integrated the change at
`b26a2d5426eaef743516f8fd9a5c6a76aed700f4`. An older image must keep automatic signing disabled during rollback.
The repository release `v0.3.0` at `4b20ba1` follows the serving revision `cab5bee` by documentation and version changes.
The independent cycle is disabled. [The PRD crosswalk](002-PP-PROD-product-requirements.md#operating-evidence-update-december-29-2026-utc)
tracks remaining acceptance. Operational dates and exceptions remain separate from engineering.

## December 28 release and reconciliation

Production runs `cab5bee` since December 28, 22:39 UTC. The one-time reconciliation recorded 41 holders of existing
company mailboxes on one case each: 5 are active, 25 have an NDA to sign, 11 are recorded and start on December 30
when their old User Agreement requests lapse (catalyst-v2-bbl.23.8). No holder received a second mailbox, a new
password or a request to apply again. Three listed cases finish under an allowance that ends March 31, 2027.
Obsolete training-site accounts are deactivated, reversibly. Work on separate mail credentials is tracked
(catalyst-v2-bbl.35). Three matters are held for counsel until at least January 4. The temporary
command stays until the dated steps end on January 13 (catalyst-v2-bbl.23.3, catalyst-v2-bbl.23.7).
See [193](000-aars/193-AA-AACR-release-live-and-holders-attached.md). The next engineering scope is recorded in report 194.

## December 28 existing mailbox recovery

A case can now carry a verified record of the person's existing mailbox. Release then attaches the case to that
mailbox and creates nothing (catalyst-v2-bbl.25.30). One temporary command reconciles the verified holders once from
the private register (catalyst-v2-bbl.23.2). Three unfinished imported cases can finish once the owner names them
(catalyst-v2-bbl.25.31); the list shipped empty and now names the three cases the owner approved. A member whose expired link was replaced on the staff screen becomes
active after setting the password (catalyst-v2-bbl.25.32). All of it was released on December 28 at
22:39 UTC ([193](000-aars/193-AA-AACR-release-live-and-holders-attached.md)). 18 holders received an individual confirmation request on December 28; day 14 is January 11.
A member whose first setup round was closed by a login-host outage became active with that release
(catalyst-v2-bbl.25.35, [192](000-aars/192-AA-AACR-activation-after-a-login-host-outage.md)).
See [191](000-aars/191-AA-AACR-existing-mailboxes-kept-and-one-time-reconciliation.md).

## December 28 membership remediation

All 81 holders outside active membership have a status, a next action and a responsible party. Two of their mailboxes
match existing cases, so 76 lack one. One waiting applicant was admitted and received the NDA. V2 would normally
create a second mailbox for an existing holder who finishes onboarding (catalyst-v2-bbl.25.30). Superseded on December 28 at 22:39 UTC: the fix is live, and a holder whose mailbox is recorded on
their case receives agreements ([193](000-aars/193-AA-AACR-release-live-and-holders-attached.md)). For a holder who is not recorded yet the rule stays: record and confirm the mailbox on the case first. That is an operating rule, since Catalyst protects only a mailbox it has on record. See [190](000-aars/190-AA-AACR-membership-and-access-remediation.md).

## December 28 mailbox investigation

The 218 mailboxes are 127 of active members, 81 held outside active membership and 10 functional ones. Of the 81,
74 predate the first NDA of September 28. Every active member's mailbox followed both signatures. Membership stays
at 127. The mailbox tool outside Catalyst now checks membership and
agreements (catalyst-v2-bbl.23). See [189](000-aars/189-AA-AACR-company-mailbox-investigation.md).

## December 27 release and member support

The guarded release of `3d7b5d0` passed. Both access follow-ups and the 33 members
who rely on their recorded agreement signer's address passed the relevant recovery
checks. A working route does not prove successful sign-in. Staff sent six individual
support messages and counsel was asked about two termination responses.
See [188](000-aars/188-AA-AACR-production-release-and-member-support.md) for the separate outcomes and deadlines.
The engineering agent verified submission and Sent copies. One applicant replied.
The owner selected an independent recovery key holder and confirmed their acceptance.
Physical testing, enrollment, journal verification and restore proof remain open.

At 02:10 UTC on December 28 all four serving processes still matched the release.
One supported case reached assessment. Separately, the system admitted one new
case and issued an NDA. Another case lapsed. Four people need a company decision,
one setup awaits readiness and two access outcomes remain unconfirmed. The first
scheduled backup passed local checks. The off-host result is pending.

The December 27 baseline in [187](000-aars/187-AA-AACR-membership-and-identity-review.md)
excludes nine tests. Of 211 business application records, 127 were active, 39 open
and 45 terminal. The estimate of 292 people includes 68 provisional groups. Account
and participation evidence overlap. The two records for one previously identified
shared contact remain suppressed. No count supplies an audience.

All 76 remaining mailbox ownership questions and 27 signed claims lack sufficient
authority for a new link. The independent inventory check also refuses 19 recorded
case-related failures. Do not replay them. Keep the seven independent checks,
the [restore conditions](../deploy/production/production-restore.md) and the
discretionary distribution hold. Keep catalyst-v2-bbl.25.29 and catalyst-v2-dy7.11.15
active. Stop for independent audit. The next session is limited to mailbox ownership,
access security and identity reconciliation. Keep catalyst-v2-dy7.9.17 paused.

## December 26 operational update (historical)

Production has served `58e0ba5` since December 25, 2026, 09:13 UTC, with everything from #375 to #383. `main` is ahead of it by six finished changes that need one release: the proof of stored agreements ([177](000-aars/177-AA-AACR-independent-proof-of-stored-agreements.md)), the decision about letters that arrive after an erasure ([178](000-aars/178-AA-AACR-letters-that-arrive-after-an-erasure.md)), the password link for members who never confirmed an address ([179](000-aars/179-AA-AACR-a-password-link-without-a-confirmed-address.md)), the longer retry of a broken connection to the model provider ([180](000-aars/180-AA-AACR-a-broken-model-connection-is-retried.md)), the two lists that show who is already known ([182](000-aars/182-AA-AACR-two-lists-that-show-who-is-already-known.md)) and an alarm of the sources that tells known people from a fault ([183](000-aars/183-AA-AACR-the-alarm-tells-known-people-from-a-fault.md)).

[Report 181](000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md) closes the session that did this work. It has every applicant in one table, the position of every phase, the open decisions, what the session cost, and how the next session starts.

**Catalyst operational health: attention required, for two people.** Two people asked early in December to end their signed NDA, and the final
confirmation is still open (`catalyst-v2-bbl.18.1`). Of the 216 applications, 123 have completed onboarding, 1 waits on us, 34 wait on the
person, 4 are held for good reason and 54 are inactive (read on December 25, 20:41 UTC). Nobody is stuck on a technical failure.

An earlier version of this page named a member who was waiting for a new mailbox password. That was wrong: the member had already been helped.
Whether they can sign in again is asked and not confirmed yet.

A member who loses the mailbox password can choose a new one alone on a page of ours, if they once confirmed a private address. 33 active members never did.
For them the link goes to the address that signed their User Agreement: built, not released. Every newly completed agreement brings its signer a way
to the signed document. Automatic answers to replies stay off: they need a newer assessment version and enough compared readings (`catalyst-v2-bbl.24.1`).

## Revisions

| Item | Value |
|---|---|
| Main at start of review | `cb9142f` (#396). The PR for report 188 records the integration revision. |
| Production | `cab5bee` (#401), runtime `sha256:a9c04e472f20…9607`, deployment `20261228T190000Z-cab5bee-r1`, verified 2026-12-28T22:39Z. Applications 0013, correspondence 0034, provisioning 0016, erasure 0013, workflow 0020. Before that: `3d7b5d0`, verified 2026-12-27T21:47Z. |
| Gap | No later application code in #396 or the report 188 change. The independent journal copy, successful restore, evidence commissioning and individual decisions still need proof. |
| Released tag | The [releases page](https://github.com/intent-solutions-io/catalyst-onboarding-v2/releases) is authoritative. `v0.2.0` is `21c29a5`; `v0.3.0` was prepared on December 28 (#403) and counts as released once it is listed there. A tag is a repository version, not a deployment. |

## Automation profile in production (named-setting readback)

The running worker confirmed the [named settings in 039 §11](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#11-effective-production-profile)
at 21:49 UTC on December 27. Intake remains open. Assessment and reply interpretation
are advisory. Routine advance and approved knowledge answers operate at level two.
Countersigning and mailbox release are automatic under their existing checks. Credential
delivery uses a one-time link. The five standing recovery commands and item resolver
remain enabled. Community grants, hold notices and shorter waits stay off. The
`v2_records` decision for ordinary work runs through March 31, 2027.

## Operational health on December 20 (historical)

| Area | State at last verification |
|---|---|
| Services | web, worker, fetcher, egress, proxy and database running on the serving image; worker heartbeat current; collector clean |
| Applicant flow | 107 active members; 64 open cases: 35 with an item waiting on Intent Solutions (oldest 44 days), 26 waiting only on the applicant (oldest 17 days), 3 in provisioning (each holding a live one-time link sent 2026-12-19); 0 waiting on a provider, a model or an unowned item (AAR 152 section 10) |
| Health anomalies | aged issued agreements, replies awaiting processing (25), unowned human replies (6), owed erasure handoffs (3), effect journal never shipped. The provisioning problem cleared with the three reissues |
| Internal queue | 71 operational records with overlapping responsibilities. See report 160 for the later operational review. |
| Stored credentials | contained: the 6 quoted initial passwords were all already dead (login-only check), and the purge removed them from the database on 2026-12-19 (bead `9kg.119`) |
| Backups | protected pre-deploy backup taken inside the release window, finished 2026-12-20T18:34:32Z and bound to the operation |
| Recovery | not proven: journal never shipped off-host; no production restore drill; owner accepted this risk until 2027-01-15 |

## Current initiative and blockers

- **Milestone 1.5** is closed with report 176. What was still open under it moved to the subject it belongs to.
- **Milestone 2** goes on. Four pieces are built and not set up on the server: the independent proof of stored agreements
  ([report 177](000-aars/177-AA-AACR-independent-proof-of-stored-agreements.md), `catalyst-v2-dy7.9.20`), the two lists that show who is already known
  ([report 182](000-aars/182-AA-AACR-two-lists-that-show-who-is-already-known.md), `catalyst-v2-dy7.9.21`) and an alarm that tells
  people who are held on purpose from a fault ([report 183](000-aars/183-AA-AACR-the-alarm-tells-known-people-from-a-fault.md), `catalyst-v2-dy7.9.23`). The completed import and membership
  evidence ([report 184](000-aars/184-AA-AACR-completed-import-and-membership.md), `catalyst-v2-dy7.9.1` and
  `catalyst-v2-dy7.9.4`) replace the archive address list. The mailbox source ([report 185](000-aars/185-AA-AACR-mailbox-and-first-credential-evidence.md),
  `catalyst-v2-dy7.9.5`) completes the seven implementation paths. Commissioning still needs provider coverage checks and owner decisions.
- **Letters after an erasure** can be settled by a recorded decision ([report 178](000-aars/178-AA-AACR-letters-that-arrive-after-an-erasure.md), `catalyst-v2-9kg.128`). It is deployed,
  and the next restore of a real backup needs it.
- **Model use** remains `minimax:MiniMax-M3` for all seven approved purposes. There is no
  independently qualified fallback route. See `catalyst-v2-9dx`.
- **March 31, 2027** is the last day of the temporary V2 history, for people who started in this system. It was moved once and is
  not extended again by itself. Agreement capture is
  deployed and disabled. Seven-source commissioning, independent recovery proof and journal
  shipment remain open: `catalyst-v2-9kg.127` for recovery.
- **Inactivity** uses the existing production intervals. The shorter ones are live and switched off. The owner said yes to
  switching them on about January 1, 2027. They apply only to people who are asked after the switch. Never shorten the
  general intervals: that would cut short what people were promised.
- **Earlier business matters** in report 149 include hold-notice wording and an external
  organization approval. This review supplies no evidence of closure for those matters.

## Next milestone

The dated reconciliation continues separately. After the signing reminder checks, prioritize Sent inventory
integrity (`dy7.9.18`), provider qualification (`dy7.9.14`) and the remaining lifecycle evidence before the trial in 141. The next release needs its own owner approval, and either a receipt of a real restore or an exception for that one
release. Review [register 090](090-RA-REFF-remediation-register.md) before any new implementation.

## Authoritative evidence

| Need | Source |
|---|---|
| Requirements and decisions | [002](002-PP-PROD-product-requirements.md), [011](011-PP-PLAN-master-blueprint.md) §4.6 |
| Authority and Bob | [039](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) |
| Release control and exceptions | [032](032-OD-CHNG-release-control-and-host-requests.md), [`deploy/production/guarded-rollout.md`](../deploy/production/guarded-rollout.md) |
| Engineering reports | [000-INDEX](000-INDEX.md), register [090](090-RA-REFF-remediation-register.md) |
| Live production state | `catalyst_health`, `catalyst_owner_digest`, `catalyst_case_status` on the production host (read-only) |
| Work state | Beads (`bd ready`, `bd show catalyst-v2-dy7.9`) |

Refresh this page at each material milestone. Do not add history here; history belongs in AARs.
