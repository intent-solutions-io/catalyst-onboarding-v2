# Status: Catalyst v2

The short entry point for an independent reviewer or a new engineering session. Facts here are a dated snapshot.
Details live in the linked documents; task state lives in Beads. The earlier snapshot (2026-11-01, workflow-boundary
tables) is in git history at `579255f`.

| Field | Value |
|---|---|
| Document | `006-LS-STAT-status` |
| Earlier snapshot | 2026-12-20T19:10Z (`catalyst_health` and named settings in the running worker, read-only counts, repository state) |
| Classification | Public; aggregate counts only |
| Latest operational review | 2026-12-27T19:15:32Z, cases rechecked after one ordinary admission. Provider comparisons completed at 19:16 UTC. |
| Membership review | [187](000-aars/187-AA-AACR-membership-and-identity-review.md) covers all 78 mailbox exceptions and 27 signed claims. The restricted register records individual findings. Discretionary distributions, attachments and deployment remain held. |
| Milestone reports | [185](000-aars/185-AA-AACR-mailbox-and-first-credential-evidence.md), [184](000-aars/184-AA-AACR-completed-import-and-membership.md), [183](000-aars/183-AA-AACR-the-alarm-tells-known-people-from-a-fault.md), [182](000-aars/182-AA-AACR-two-lists-that-show-who-is-already-known.md), [181](000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md), [180](000-aars/180-AA-AACR-a-broken-model-connection-is-retried.md), [179](000-aars/179-AA-AACR-a-password-link-without-a-confirmed-address.md), [178](000-aars/178-AA-AACR-letters-that-arrive-after-an-erasure.md), [177](000-aars/177-AA-AACR-independent-proof-of-stored-agreements.md), [176](000-aars/176-AA-AACR-release-live-and-recovery-closed.md), [175](000-aars/175-AA-AACR-operational-continuity-and-consolidated-release.md), [174](000-aars/174-AA-AACR-mail-without-an-application-stays-in-the-report.md), [173](000-aars/173-AA-AACR-signing-link-again-after-a-return.md), [172](000-aars/172-AA-AACR-line-breaks-of-an-html-only-reply.md), [171](000-aars/171-AA-AACR-shorter-times-for-new-requests-only.md), [170](000-aars/170-AA-AACR-fewer-of-our-own-notes-hold-a-step.md), [169](000-aars/169-AA-AACR-the-owners-answers-on-ai-tools-and-naming.md), [168](000-aars/168-AA-AACR-a-copy-of-every-signed-agreement.md), [167](000-aars/167-AA-AACR-two-corrections-before-the-next-release.md), [166](000-aars/166-AA-AACR-last-blocked-applicants-and-member-password-reset.md), [165](000-aars/165-AA-AACR-production-recovery-access-and-applicant-delivery.md), [164](000-aars/164-AA-AACR-permanent-journeys-and-reply-automation-readiness.md), [163](000-aars/163-AA-AACR-applicant-recovery-window-and-missing-operations.md), [162](000-aars/162-AA-AACR-reply-continuation-qualification-and-release-readiness.md), [161](000-aars/161-AA-AACR-autonomous-onboarding-operational-acceptance-and-applicant-backlog-recovery.md), [160](000-aars/160-AA-AACR-staff-assistance-and-mail-verification.md), [159](000-aars/159-AA-AACR-private-staff-browser-access.md), [158](000-aars/158-AA-AACR-approved-admissions-and-applicant-progression.md), [157](000-aars/157-AA-AACR-applicant-operations-and-correspondence.md), [156](000-aars/156-AA-AACR-operational-recovery-and-applicant-obligations.md), [155](000-aars/155-AA-AACR-production-release-and-applicant-recovery.md), [154](000-aars/154-AA-AACR-applicant-recovery-and-automation-integrity.md) |

## December 27 membership and distribution update

The current V2 census has 211 business application records after excluding nine tests from 220.
There are 127 active members, 39 open applications and 45 terminal applications. One erased
record stays anonymous. A shared contact across two cases remains protected. The estimate of
292 people across all participation evidence includes 68 provisional groups. Use the 127
verified memberships for membership reporting. No count supplies an audience.

Of 78 mailbox exceptions, one is a verified pending assignment and one has departure evidence.
Current control remains unproven for 76. All 27 standalone User Agreements have corroborating
execution evidence. None authorizes attachment. Five cases need company action. Three further
inquiries need individual triage and two members need outcome checks. Continue authorized
transactional work and hold all discretionary distributions, including repeated single sends.

See [187](000-aars/187-AA-AACR-membership-and-identity-review.md) for the corrections to
[186](000-aars/186-AA-AACR-one-membership-record.md), the restricted companion and the decisions.
Production serves `58e0ba5`. The reviewed release target is `3d7b5d0` from #395. Recovery,
release, commissioning and individual approval remain separate. Keep catalyst-v2-bbl.25.29
and catalyst-v2-dy7.11.15 first. Preserve the Milestone 2 return point catalyst-v2-dy7.9.17,
the User Agreement signing link, until operational acceptance. Earlier snapshots retain their dates.

## December 26 operational update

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
| Main at review | `5d69886` (#392, 2026-12-26), and the change that brought this page |
| Production | `58e0ba5` (#383), index `sha256:8496adfef475…9171`, deployment `20261225T090000Z-58e0ba5-r1`, live 2026-12-25T09:13Z, correspondence through 0034, provisioning through 0014, workflow through 0017 |
| Gap | Mailbox evidence (report 185, workflow 0020), the completed import and membership evidence (report 184, workflow 0019), the alarm of the sources that tells known people from a fault (report 183), the two lists of known addresses with the corrected key check of the collectors (report 182), the longer retry of a broken model connection (report 180), the password link for members who never confirmed an address (report 179), the decision about letters after an erasure with migration erasure 0013 (report 178), the proof of stored agreements with migration workflow 0018 (report 177), documents, and the list of migrations in production. Agreement capture remains disabled. Browser access to the staff site is deployed and not commissioned. |
| Released tag | `v0.2.0` (`21c29a5`) |

## Automation profile in production (named-setting readback)

Intake `open`; assessment level 1 (advisory; Builder 8 approved, record 35); reply interpretation level 1 (advisory;
the quote-location fix is live, bead `9kg.120`); routine advance level 2 (conforms on its record, 039 section 12.1; clarification questions restored, bead `9kg.124`);
agent correspondence level 2 (kept by the owner on 2026-12-19; the two knowledge-answer approvals were recorded
that day, and no answer had been sent by 2026-12-25T10:19Z); countersign `automatic`; mailbox release `automatic`; onboarding history mode `v2_records` until
2027-03-31 (moved once, by the owner's decision of December 23, in force since 2026-12-24T03:39Z); credential mode `one_time_link` with the complete link welcome
(second version, in use since 2026-12-25); Bob's moot-item resolver on; all five standing backfills on; community
grants off (not configured); hold notice off (wording not approved); the shorter waiting times off until about 2027-01-01. All of
them were read again on 2026-12-25 at 10:19 UTC. The table in 039 section 11 has most of them.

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
- **Letters after an erasure** can be settled by a recorded decision ([report 178](000-aars/178-AA-AACR-letters-that-arrive-after-an-erasure.md), `catalyst-v2-9kg.128`). It is built
  and not released, and the next restore of a real backup needs it.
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

Milestone 2 goes on one initiative at a time under document 009, in a fresh session. The next one is the User Agreement signing link (`catalyst-v2-dy7.9.17`). [Report 181](000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md), sections 16, 17 and 19, says how to start,
what follows and what the release needs. The next release needs its own owner approval, and either a receipt of a real restore or an exception for that one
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
