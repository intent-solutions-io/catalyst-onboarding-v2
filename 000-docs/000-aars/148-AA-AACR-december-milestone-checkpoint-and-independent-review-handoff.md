# 148-AA-AACR — December milestone checkpoint and independent engineering review handoff

> Catalyst v2 is the Django system that takes a practitioner from application to an active Intent Solutions
> member with signed agreements and a company mailbox. It has been the production system since the first-generation
> Flask service was retired on 2026-11-11. This report is an evidence-backed checkpoint for an independent senior
> engineer who has no access to the conversation history. It covers what changed since report 138 (2026-12-09), what
> production is actually running, how applicants are moving, what controls govern the system, and a candid assessment of
> where the engineering has gone right and wrong. It is a reporting and reconciliation deliverable: it changes no code,
> no production setting and no guard.

- **Lane:** full
- **Epic or milestone:** December milestone checkpoint and independent review handoff (bead `catalyst-v2-bbl.16.1`,
  child of `catalyst-v2-bbl.16`, "Reconcile Catalyst V2 engineering, tracker, memory and production state")
- **Acceptance test:** an independent senior engineer can determine from this report and its links alone what is in
  production, what is only on main, how applicants are progressing, what blocks the next release and which decisions
  belong to the owner, with every material claim traceable to evidence or marked unknown.
- **GitHub:** this report's PR (docs lane); material code PRs in the period are #284–#340.
- **Period:** 2026-12-09T00:00Z → evidence cutoff 2026-12-18T17:45Z
- **Author:** engineering agent (Claude Code session, acting-CTO delegation of 2026-12-10), with seven read-only
  specialist reviews (release operations, Django architecture, Django data, Beads, decision records, CI metrics, code
  inventory)
- **Template:** 000-AA-TMPL v1.0.0

Evidence classes used below: **Observed** (read live, read-only, at the cutoff), **Repository** (read from code or
documents at `579255f`), **Recorded** (taken from a Bead, AAR or decision record without re-verification),
**Unknown**. Applicant figures are aggregate counts only.

## Executive summary

1. **Accomplished since report 138.** 56 PRs merged (#284–#340, 57 commits). They delivered the one-time link
   credential delivery, fixes for the 2026-12-11 withdrawn-applicant incident, Bob's delegated actions (moot-item
   resolver, standing backfills, held-row release), the seven-source onboarding-history guard's coverage registry, a
   guarded production rollout with sealed evidence, journal-receiver tooling and a CI reuse lane that cut main-branch CI
   to about 6% of runner time. **None of it is in production.**
2. **Business functionality delivered to applicants in the period** came from the production release of 2026-12-04,
   not from this period's code. In the window, 23 applications were received and 23 cases reached active membership;
   50 agreements were issued, signed, countersigned and custody-verified; 25 mailboxes were created and verified.
3. **Running in production:** commit `cedaaf7` (image `sha256:c53a405a…5459e7`), deployed 2026-12-04T06:12:40Z.
   Intake is open; assessment and reply interpretation run at level 1 (advisory); routine advance and agent
   correspondence run at level 2; countersign and mailbox release are automatic; the credential is emailed as a
   plaintext password (`one_time_password` mode).
4. **On main but not in production:** 106 commits, about +24k production lines and 10 migrations. Every item in
   point 1 plus the duplicate-onboarding source guard. The oldest undeployed merge is 13.8 days old.
5. **Deployed but disabled:** Discord community grants (off), the "still in review" hold notice (off). The item
   resolver, standing backfills and link mode are not deployed at all.
6. **Operationally verified:** in production, end to end: intake → verification → assessment → admission → NDA and
   User Agreement → automatic countersign → mailbox creation → credential email → activation (23 activations in the
   window, observed). Not verified anywhere in production: the guarded rollout, link-mode delivery, Bob's resolver and
   backfills, off-host journal shipping and any restore of real data.
7. **Can eligible applicants complete onboarding?** Yes, on the production release. 11 of the 23 applications created
   in the window are already active. The next release cannot ship unchanged without holding new applicants (section 7).
8. **Where applicants are stuck:** externally, 29 issued agreements await signature and 18 cases await the applicant's
   answers. Internally: 25 replies await processing (oldest 2026-11-12), 4 cases await the owner's qualification
   decision (oldest about 14 days), 11 cases are paused (7 of them by the 2026-12-11 incident review, pending owner or
   counsel answers), 2 mailbox setups need staff, and 103 staff items are open, 48 of them probably moot
   `collector_stale` items.
9. **Needs Jeremy:** the guard-gap decision that blocks the release; the production deploy go; 4 qualification
   decisions; 2 Tier 3 items; answers for the paused applicants and the counsel handoff (bbl.18); link-mode rollout
   gates; activation promotions; custodian key enrolment for recovery (section 11 has the full list).
10. **Three greatest risks:** (a) production drift: a 106-commit, 10-migration first release through a 4,500-line
    rollout path that has never run in production; (b) recovery is unproven: the effect journal has never been shipped
    off-host and no restore of real data has been done; the owner has accepted this until 2027-01-15; (c) the human queue
    is the throughput limit, and production still emails plaintext passwords against the owner's rule.
11. **Three highest-value objectives:** (1) decide the guard gap and ship one guarded release of main; (2) drain the
    internal queue and turn on Bob's resolver after its census; (3) commission off-host journal shipping and the
    restore drill by 2027-01-15, which ends the one-deploy exception.
12. **Easier or harder to operate?** Harder today. Controls, switches and tooling grew while production stayed still,
    and the open staff queue rose to 103. Much of the new code exists to remove human work, but none of it is
    deployed. Whether operation becomes easier depends on shipping it.

## Checkpoint

| Item | Value | Evidence |
|---|---|---|
| Previous relevant AAR | [138](138-AA-AACR-or03-6-sdlc-efficiency-context-layer-and-source-role.md) (2026-12-09; last measured efficiency baseline). Also 139–147 in the period. | Repository |
| Starting revision | `1af8e28` (main at 2026-12-08T22:59Z, PR #283) | Repository |
| Ending / current main | `579255f` (PR #340, 2026-12-18T16:15Z) | Repository |
| Production revision | `cedaaf760c904d4b7f5f323d535faee4c0f7be1f` (PR #236), image `sha256:c53a405a68ee69255f15afe6ca42a93d4d8bc7b7eda315c3ed426ed2f45459e7`, deploy id `20261204T061112Z-cedaaf7-internal-items`, receipt 2026-12-04T06:12:40Z | Observed: container label, image record and receipt on the host |
| Previous production revision | `416f9348` (2026-12-03T17:31:39Z); five releases on 2026-12-02 and 2026-12-03 before it | Observed |
| Container restarts | web and worker recreated 2026-12-10T20:43Z on the same image (consistent with the incident-142 key rotation; cause not re-verified) | Observed |
| Ordering caveat | `cedaaf7` is an **ancestor** of `1af8e28`: production predates the previous checkpoint | Repository |
| Release tag | `v0.2.0` (`21c29a5`, 2026-12-11) is published but not deployed | Repository |
| Migrations in production | 134 applied, 0 pending for the serving image | Observed (`showmigrations`) |
| Active branches and worktrees | main checkout; two agent worktrees from other sessions (`fix/release-restore-drill-exception`, merged as #340; `feat/catalyst-v2-9kg.78.6-journal-cycle-restore-drill`, merged as #336); this report's branch. No open PRs before this one. | Observed |
| Related repositories | intent-os (host, backup, alert floor and `catalyst-custody`, which now owns the journal receiver per #339); Bob's Big Brain umbrella PR #142 and plugin PR #110 (custody exclusion of Catalyst transcripts) | Recorded |
| Operating environment | production host `catalyst-us` (PostgreSQL 16.15, Caddy, web, worker, fetcher, egress); releases built and staged from the development host by a private wrapper | Observed |

**Intended, default, deployed and observed configuration** are reported separately in section 7.

**Compared with report 138.** Improvements: main CI time collapsed through the reuse lane; delegated-agent code and
link-mode delivery are complete on main; one more incident (146) was contained and corrected in code. Regressions:
production drift grew from 49 to 106 commits; the open staff queue and the reply backlog grew; CI runner time per
merged PR rose from 109 to 127 minutes. Unresolved: the release itself, the recovery chain, and the guard's
dependence on unbuilt exporters. Direction changed: the owner moved from "recovery before release" to
production-first on 2026-12-18.

## 1. Summary and business value

The period produced a large amount of reviewed, tested engineering on main. Its business value has not yet been
realized, because no release has shipped since 2026-12-04. Applicants are still served by the 2026-12-04 code, which
works end to end: in the window it activated 23 members, and 11 of the 23 new applications were active within
nine days of applying.

The value waiting on main is concrete:

- an end to emailing plaintext passwords (bbl.14), after a 48-hour soak, a canary and a separate mode flip;
- the fixes that stop onboarding mail reaching applicants who withdrew outside the mailbox (#312, #313);
- Bob clearing moot staff items and running owner-approved repairs without the owner (039 slices K–N);
- a duplicate-onboarding guard;
- a fenced, evidence-bound release process.

The release is blocked on one owner decision about that guard (section 7).

## 2. Scope — planned, completed, deferred

**Planned in this report:** the owner directive of 2026-12-18 (sections 3–17 of that directive). **Completed:** this
report; the current-state reference [006](../006-LS-STAT-status.md) rewritten; the Beads reconciliation in
section 12 below; lessons recorded in Beads memory and the governed brain. **Deferred and tracked:** every engineering
recommendation, as Beads (section 9). **Not done by design:** no production change, no guard or activation change,
no new tooling, no CI runs beyond this PR's own checks.

Required documentation rows skipped: the template's "Required remediation record" applies to numbered remediations.
This is not one; its table is completed below as far as it applies.

## 3. Architecture and tradeoffs

The architecture is described in [003](../003-AT-ARCH-architecture.md), [011](../011-PP-PLAN-master-blueprint.md),
[039](../039-AT-DECR-autonomous-operating-model-and-authority-matrix.md) and the repository `CLAUDE.md`. In brief:

- one Django project with domain apps (`applications`, `correspondence`, `assessments`, `agreements`,
  `provisioning`, `workflow`, `erasure`, `firstgen`, `crm`, `accounts`, `config`);
- PostgreSQL as the only authoritative store;
- one pending-action ledger claimed by one worker with `SKIP LOCKED` leases;
- a hash-chained effect journal outside the database for restore replay;
- start-up guards that refuse unsafe settings;
- external providers behind adapters: MXroute (SMTP, IMAP, mailbox API), Documenso, MiniMax through PydanticAI,
  Twenty and Discord.

```mermaid
flowchart LR
  subgraph repo["catalyst-onboarding-v2 (this repo, public)"]
    app["Django apps\napplications · correspondence · assessments\nagreements · provisioning · workflow"]
    rel["release tooling\nbuild_release_package · rollout_evidence\nguarded-rollout.sh · check-rollout"]
  end
  subgraph host["production host catalyst-us"]
    web[web] --- db[(PostgreSQL 16)]
    worker["worker\n(one ledger, SKIP LOCKED)"] --- db
    fetcher --- egress
    worker --- journal[["effect journal\n(host file, never shipped)"]]
    timers["timers: health 15 min · backup nightly\noff-host stage nightly"]
  end
  dev["development host\nprivate release wrapper"] -->|stage + deploy| host
  intentos["intent-os\ncatalyst-custody (receiver), alert floor"] -.->|not yet commissioned| journal
  worker --> mx[MXroute] & docu[Documenso] & mm["MiniMax (PydanticAI)"] & tw[Twenty]
```

**Applicant lifecycle and where cases sit now** (observed counts, 193 applications):

```mermaid
flowchart LR
  S[submitted] --> V[contact verified] --> E[evidence] --> A[assessing] --> Q{"awaiting_answers 18\nawaiting_decision 4"}
  Q --> G["agreements 21"] --> GC["agreements_complete 2"] --> P["provisioning 2"] --> ACT["active 106"]
  Q -.-> L["lapsed 12"]
  G -.-> W["withdrawn 14 / closed 14"]
```

**Measured inventory** (repository, by `git archive` of each revision; test functions are a grep approximation):

| Metric | `cedaaf7` (production) | `1af8e28` (12-08) | `579255f` (main) | Δ production → main |
|---|---|---|---|---|
| Production Python code lines (tokei; excl. tests, migrations, scripts) | 56,312 | 69,615 | 78,322 | +22,010 (+39%) |
| Test code lines | 57,469 | 70,625 | 95,902 | +38,433 (+67%) |
| Test functions (approx.) | 2,065 | 2,202 | 3,020 | +955 |
| Models / migrations | 62 / 110 | 64 / 114 | 64 / 120 | +2 / +10 |
| Ledger handlers / management commands | 52 / 57 | 53 / 59 | 53 / 67 | +1 / +10 |
| Behaviour switches (named) | 13 | 14 | 17 | +4 |
| `CATALYST_*` setting names | 265 | 268 | 278 | +13 |
| `scripts/` + `deploy/` files | 24 + 22 | 33 + 45 | 39 + 55 | +15 + 33 |
| 000-docs files (AARs) | 41 (6) | 107 (71) | 118 (81) | +77 |

Integrations are unchanged in kind (MXroute, Documenso, MiniMax, Twenty, Discord, evidence fetch). Scheduled jobs: 4
`schedule_*` commands plus host timers (health every 15 minutes, nightly backup, nightly off-host ciphertext stage,
link-key retirement, certificate renewal).

**Complexity growth since `1af8e28`, and its justification.**

- Tests grew three times faster than code (+36% against +12.5%). That is justified where it pins incident fixes and
  authority boundaries. It is not justified where it rehearses tooling that has never run: `rollout_rehearsal.py`
  alone is 1,641 lines.
- The schema barely changed: no new models and 6 migrations. Growth was behaviour inside existing kinds.
- Bob's delegated-agent surface was the largest functional addition: `item_resolver`, `standing_backfill` and
  `release_held` total about 1,470 lines, and the coordinator grew from 679 to 1,627 lines since production. The
  business justification is the owner's 2026-12-10 directive to make Bob "as autonomous as possible" and the 103-item
  staff queue it should shrink.
- Release and recovery tooling grew around the application: about 4,500 lines across `check-rollout`,
  `release_readback.py`, `rollout_evidence.py`, `build_release_package.py` and `guarded-rollout.sh`, plus adapters.
  The justification is a fenced, evidence-bound first release with ten forward-only migrations. The layering exceeds
  that risk in places (section 13).

**Technical debt.** Introduced: three journal transports; duplicated release checks; the legacy `interpret_reply`
ledger kind (never claimed; it still inflates health counts); dead authority-matrix entries; seven distinct hold
concepts. Resolved: CI duplicate execution on main; the withdrawn-applicant gap in code; the plaintext-password
practice in code. Deferred: everything in production that waits on the release.

## 4. Verification evidence

### Capability delivery matrix

"Prod" means the code is in `cedaaf7`. "Active" is the production setting observed at the cutoff. "Op-verified" means
observed working on real cases in production in this period (event counts in the window).

| Capability | Designed | Implemented / tested | In prod | Active in prod | Op-verified | Limitation |
|---|---|---|---|---|---|---|
| Intake | 002, 004 | `applications/views.py` / `test_intake` | Yes | `INTAKE_MODE=open` | Yes (23 received) | — |
| Email verification | 016 | `correspondence/verification.py` | Yes | Yes | Yes (24 verified) | 1 failed send in the ledger |
| Identity reconciliation and duplicate prevention | 011 §4.6, 034, 035 | identity, members, `firstgen/`; source guard `workflow/onboarding_*` | Partial (no source guard) | Member and mailbox checks only | Partial | The seven-source guard is main-only and needs unbuilt exporters |
| Assessments | 018, 019 | `assessments/runs.py`, `live.py` | Yes | Level 1 (advisory) | Yes (35 completed) | 5 failed runs |
| Reply interpretation | 037 | `assessments/interpret.py` (`interpret_message`) | Yes | Level 1 | Partial (34 done overall) | Advisory, so staff confirm every outcome; 25 replies wait |
| Automated correspondence (agent replies) | 016, 039 | `assessments/agent_reply.py` | Yes | Level 2 | Yes (22 agent replies overall) | Knowledge-answer drafting approval revoked (decision row 1), so level 2 may be partly nominal |
| Routine advancement | 037 | `assessments/routine.py` | Yes | Level 2 | Yes (24 advanced) | — |
| Clarification handling | 018 | `assessments/clarification.py` | Yes | Yes | Yes (20 proposed, 14 approved) | — |
| NDA execution | 021 | `agreements/services.py` | Yes | Automatic | Yes | — |
| User Agreement execution | 021 | `agreements/` | Yes | Automatic | Yes (50 signed and verified) | 29 issued agreements await applicant signature |
| Countersigning | 021, D-54 | `agreements/countersign.py` | Yes | `automatic` | Yes (50) | Counsel scope for automated countersignature open |
| Mailbox provisioning | 023 | `provisioning/mxroute.py`, `auto_release.py` | Yes | `RELEASE_MODE=automatic` | Yes (25 created and verified) | 2 auto-releases refused; 2 setups need staff |
| Credential delivery: plaintext password | 023 | `provisioning/password_welcome.py` | Yes | `one_time_password` | Yes (23 sent) | Contrary to the owner's 2026-12-11 rule |
| Credential delivery: one-time link | 011, AAR 147 | `provisioning/reveal.py`, `link_reissue.py` | **No** | — | No | Rollout gates open |
| Applicant profile completion | 034 | Twenty details fill (`crm/`) | Yes | Yes | Partial | 18 failed `twenty_project` rows; no applicant-facing profile flow |
| Community and resource access | 036 | `provisioning/community*.py` | Yes | **Off** | No (0 rows) | Not authorized |
| Certification-related workflows | 034, 036 | intake fields and CRM labels only | Data only | — | No | No dedicated workflow exists |
| Withdrawal and suppression | 011 §4.6, AAR 146 | `withdraw_urls.py`; owner instruction command (#313) | Partial | Yes | Partial (1 confirmation) | Off-channel withdrawal fix is main-only |
| Suspension and offboarding | 023 | `provisioning/closure.py` | Yes | Yes | Partial (2 revocations) | 2 revocation steps unsupported by the provider, 2 applied but unverified |
| Staff escalation | 016, 039 | `staff_items.py`, `lapse.py` | Yes | Yes | Yes (103 opened, 62 resolved) | Queue grows faster than it drains |
| Bob: coordinator | 039 | `assessments/coordinator.py` | Yes | Yes | Yes (10 coordinations) | Main version is 2.4× larger |
| Bob: item resolver, standing backfill, held release | 039 K–N | `item_resolver.py`, `standing_backfill.py`, `release_held.py` | **No** | — | No | Ship off; enable after census |
| Workflow recovery | 026, 032 | journal, `post_restore.py`, restore drill | Core yes | Journal on | **No** | Journal never shipped; no real-data restore |
| Monitoring and reconciliation | 026, 039 | `system_health.py`, digest, reconcile sweep | Yes | Yes | Yes (timers succeed; alerts fire) | Health anomalies persist for weeks without an owner |

### Production and applicant health (observed 2026-12-18T17:35Z, read-only)

Collected with `catalyst_health`, `catalyst_owner_digest` and two aggregate count scripts, each in a `READ ONLY`
transaction, plus named-setting readbacks. No settings were read by prefix.

**Services:**

| Service | Uptime | Health |
|---|---|---|
| web, worker | 7 days | Running |
| fetcher | 2 weeks | Running |
| egress | 2 weeks | Healthy |
| proxy, database | 6 weeks | Database healthy |

Other service facts:

- No pending migrations.
- The worker heartbeat is fresh.
- Queue: no expired leases; oldest due action 5 seconds; 8 paused-due actions.
- The inbox collector is healthy: 1 cursor, none failing or stale. It was stale around 2026-12-10, which opened 48
  staff items.
- Mail: 122 messages accepted by the server; no uncertain or held sends; no hard bounces.

**Health anomalies (5).**

| Anomaly | Detail |
|---|---|
| `issued_agreements` | 29 aged, oldest 44.7 days; pages |
| `replies_awaiting_processing` | 25, oldest 2026-11-12; pages |
| `erasure.handoff_owed` | 1 |
| `journal.effect_journal_never_shipped` | — |
| `provisioning.provisioning_problem` | 2 |

**Ledger, not done.**

| State | Rows |
|---|---|
| Failed | `twenty_project` 18, `file_copy` 14, `run_assessment` 5, `fetch_evidence` 1, `send_verification` 1 |
| Held | `interpret_reply` 11 (legacy, never claimed), `remind` 6, `escalate_unanswered` 3, `lapse` 3, `provision` 2 |
| Queued | `lapse` 48, `read_agreement` 29, `remind_signing` 21, `remind` 5 |

**Applicants** (aggregate; 193 applications created 2026-10-01 to 2026-12-17; 65 imported from the first generation):

| Measure | Value |
|---|---|
| Active members (onboarded) | 106 (40 imported, 66 v2-native) |
| Open cases | 59 |
| Progressing or waiting on the applicant (external) | agreements 21 (29 issued agreements unsigned), awaiting_answers 18 (oldest 42 days), lapsed 12 |
| Waiting on Intent Solutions (internal) | awaiting_decision 4 (oldest 14.3 days), replies awaiting processing 25, provisioning needing staff 2, Tier 3 items 2 |
| Stalled by configuration or policy | paused 11 (3 agreement declined, 7 incident-review protective pauses, 1 replacement-agreement reconciliation); 2 provisioning held |
| Stalled by technical conditions | none observed at the cutoff; the 2026-12-10 collector outage left 48 `collector_stale` items |
| Agreements | 204 instances (114 NDA, 90 User Agreement), 168 documents in custody, 0 custody failures |
| Mailboxes / credentials | 110 provisioning requests (106 active, 2 setup pending, 2 stopped); 94 credential deliveries completed |
| Withdrawn / closed | 14 / 14; 1 withdrawal confirmation sent |
| Unowned correspondence | 8 `unmatched_known_applicant`, 1 unmatched digest, 4 replies from unestablished identities |
| Cases needing manual reconciliation | 2 record gaps (`reply_without_outcome`), 1 owed erasure handoff |
| Activity in window, by actor | system 1,235 events, staff 89, applicant 49, agent 22 |

**Backups and recovery.** The nightly logical backup and the off-host ciphertext staging last succeeded at
2026-12-18T08:25Z. The effect journal has never been shipped. No restore of real rows has been performed. Restore
evidence is synthetic only (report 132 gates 13–17 were blocked as of 2026-12-08; recorded).

**Open incidents.**

- bbl.18 (withdrawn applicants mailed, 2026-12-11): contained; correction merged but not deployed; counsel items open.
- bbl.8 / report 142 (signing-key exposure): key rotated; `catalyst_close_links` and the exposure-window review not
  run (recorded).

### Lifecycle timestamp evidence

Read-only code assessment of `579255f`. The full table is in the bead `catalyst-v2-dy7.15.2`. Summary:

- **Clock.** Almost every timestamp defaults to the database's `statement_timestamp()` (pinned by
  `tests/test_data_model.py::test_timestamps_default_to_the_database_clock`). That is the start time of the SQL
  statement that wrote the row, not the event time. Rows written by one statement share a time, so ordering keeps the
  row id as the tie-breaker. The worker commits after the provider call, so recorded times trail the real effect by an
  unmeasured gap.
- **Reliable, append-only histories:** submission versions; contact adoption; stage transitions (`ApplicationEvent`
  with from, to, actor type and reference); qualification decisions; document custody and access; staff-item
  resolutions; staff role grants; pause and resume events; one-time reveal; activation.
- **Times kept by kind:**
  - Inbound mail keeps ingestion time, the sender-claimed `Date` header and the server's `internal_date`. The
    `internal_date` is stored as text.
  - First-generation imports keep their original v1 times.
  - Uncertain sends are preserved as `sending` or `unknown` rows.

**Gaps, ranked by business impact:**

1. No provider-side signing or completion times; the Documenso webhook `createdAt` is discarded. This is the weakest
   point for an agreement dispute.
2. Imported rows put v1 times into recording-time columns with no marker.
3. The importer substitutes the import time where v1 has none, for example a reservation or approval time.
4. Mailbox IMAP login proof is not persisted.
5. The credential welcome bypasses `OutboundMessage`: no Message-ID and no server reply are stored.
6. Activation and settings changes leave no database record.
7. Several status columns change in place without history: provisioning, agreement signing, credential and
   withdrawal state.
8. Production releases have no database record.
9. Staff-item resolution actor type is a string convention, not a column.
10. The journal's host clock and the database clock are not reconciled.

### Verification of this report

| Check | Result |
|---|---|
| Production reads | All read-only: read-only transactions, named settings only, counts only |
| Repository and CI figures | Read with `git` and `gh api`; no CI was triggered for measurement |
| Documentation checks | `scripts/check-docs.sh` PASS on this branch |
| Runtime tests | NOT RUN (docs-only change) |
| Personal-data review | PASS, manual diff review: no applicant identity, case reference, agreement text, credential or private path |

## 5. Issues and root causes

- **The release is blocked by the guard's dependency on unbuilt exporters.** On 2026-12-06 the owner required that no
  first-time applicant effect proceed without receipts from seven history sources. The guard was built always-on, but
  six source exporters (dy7.9.1–7) were not, so main cannot ship without holding new applicants. That would breach the
  release criterion "no applicant freeze from the deploy" (011 §5). Root cause: guard and exporters were sequenced as
  separate tracks, and nothing tested the combined "deploy main" outcome until release preparation.
- **Production drift.** Root cause: every release since 2026-12-04 was gated on recovery and custody prerequisites, plus
  successive release-tooling hardening (#329–#340). Twelve PRs refined the rollout path while no rollout happened. The
  owner's 2026-12-18 production-first decision addresses the recovery half.
- **The staff queue grows.** 103 items were opened and 62 resolved in the window. Root causes:
  - reply interpretation at level 1 sends every outcome to a person;
  - a collector outage left 48 items that are probably now moot;
  - the resolver that would clear moot items is not deployed.
- **Review found a control that was documented but not enforced** (PR #340): the single-use limit on the drill
  exception existed only in the documentation until CodeRabbit flagged it. It was fixed before merge.
- **Agent-caused incident** (report 142): an agent session printed a live signing key with a prefix-matched settings
  dump. A standing rule now forbids prefix dumps.

## 6. Lessons learned and candid retrospective

**Where Catalyst is overengineered.**

- *The seven-source onboarding-history guard.* It uses thirteen host identities and six custodian exporters to protect
  a roster of about 200 cases after the first generation was retired. Existing member, mailbox, invitation and
  duplicate-suppression checks already cover much of it, and it now blocks the release.
- *The release path.* About 4,500 lines, three duplicated checks (commit label, backup freshness, smoke readback),
  hard-coded lists maintained in two files and a 1,641-line rehearsal, all with no production use.
- *Journal transports.* Three exist for one journal. A receiver was added and then removed as a duplicate within hours
  (#336, #339).
- *Holds and switches.*
  - There are seven distinct hold concepts.
  - Each of Bob's deterministic actions sits behind four gates: switch, matrix, delegated role and deny list.
- *Documentation.* 81 AARs, ten of them in this ten-day window.

**What may be unnecessary.**

- The first-generation activation commands (`activate_*`) once their held rows are zero.
- The legacy `interpret_reply` kind.
- The canary recipient list after the link-mode flip.
- Two of the three journal transports.
- Effect-evidence judging that could become before/after counts in fail-closed mode.

**What took disproportionately long.**

- Release preparation: two weeks, and still no release.
- The recovery and custody chain: from OR01 in November to now, still uncommissioned.

**How owner instructions contributed to complexity.**

- Absolute rules collided with no ranking between them: "never freeze applicants", "a missing receipt never proves
  absence", "never weaken a gate" and "recovery before release" (until 2026-12-18).
- Exact-SHA owner authorization for numbered remediations, and a full AAR per tranche, multiplied ceremony per change.
- The 2026-12-10 "act as CTO" delegation and the 2026-12-18 production-first decision were the right corrections.

**How my own implementation decisions created rework.**

- 6 of 56 PRs (10.7%) were explicit same-window follow-ups to earlier PRs.
- 37 of 56 PRs needed at least one fix-up push after opening.
- The receiver was built twice.
- The #340 exception shipped first without enforcement.
- Release tooling was hardened repeatedly ahead of any production use, where one early guarded deploy would have shown
  which layers matter.
- CI runner time per merged PR rose from 109 to 127 minutes.

**What I would eliminate or simplify** (all proposals, tracked as beads, none started):

- collapse effect-evidence judging into before/after counts;
- remove duplicated release checks (6dt.32.7);
- keep one journal transport;
- consolidate Bob's switches into one family while keeping the deny list;
- ask the owner to amend the guard design (dy7.9.8).

**What I would absolutely preserve:**

- one PostgreSQL ledger and one worker;
- the effect journal and its restore replay;
- start-up guards;
- class-4 human decisions;
- the custodian `IMMEDIATE_HOLD`;
- the fence, HOLD and pending record of the rollout;
- `safe-merge` and exact-head checks;
- the one-time link credential delivery.

**What we repeatedly fix:**

- reply ownership and settlement (bbl.17, bbl.21, bbl.22);
- collector staleness handling;
- release tooling residuals (#326, #330, #338, #339, #340).

**What remains fragile:**

- the human queue;
- single-host custody of the journal and keys;
- hand-run releases through a private wrapper;
- the gap between production and main.

**Largest risks.**

| Kind | Risk |
|---|---|
| Architectural | Coupling every first-time applicant effect to external exporters that do not exist |
| Operational | A first guarded release with ten forward-only migrations and no proven restore |
| Business | Applicants waiting on internal steps for weeks, the plaintext-password practice continuing, and decisions concentrated in the founder |

**What could prevent onboarding 100 more practitioners.** Human handling scales linearly: 89 staff-actor events for
23 activations in the window, about 3.9 per activation. On top of that, owner qualification decisions, the reply
backlog and the release block all hold cases.

**What could prevent onboarding 10 partner firms.** No firm model exists. Agreements, recipients and mailboxes are
individual only, and firm onboarding (epic s1y) is deliberately deferred.

**If I owned the budget:** (1) ship one release; (2) drain and automate the queue; (3) finish recovery; (4) freeze new
governance tooling and reporting ceremony until production catches up.

## 7. Operational impact, including cost

### Controls inventory (condensed; full reviews are recorded on bead `catalyst-v2-bbl.16.1`)

| Control | Purpose | Owner repo | Active in prod | Consequence and duplication | Recommendation |
|---|---|---|---|---|---|
| Authority matrix `config/authority.py` (tiers 0–3, slices A–N) | What Bob may do | this | Older version | Sound; three dead entries | Retain; remove dead entries |
| Activation levels (assessment, reply interpretation, routine advance, agent correspondence) | Bound model-driven automation | this, set by digest-pinned profile | 1 / 1 / 2 / 2 | Level 1 reply interpretation causes the reply backlog | Retain; promote reply interpretation to 2 only with 039 §12 evidence |
| `activate_*` one-shot release commands | Release rows held before a slice shipped | this | Yes | Duplicate the D-54 automatic issue and release | Retire when held rows are zero |
| Item resolver / standing backfill switches | Bob clears moot items and runs repairs | this | Not deployed | Four gates for deterministic predicates | Consolidate; enable after census |
| `CATALYST_AGENT_DISABLED_ACTIONS` | Per-action kill switch | this | Not deployed | Only no-release kill switch | Retain |
| Credential mode and canary list | How the first credential reaches the member | this | `one_time_password` | Canary redundant after the flip | Flip to link; retire the canary list |
| Start-up guards (`config/guards.py`, `parity.py`) | Refuse unsafe settings | this | Yes | Settings declared twice | Retain; consolidate later |
| Seven-source onboarding-history guard | Never re-onboard a known person | this | Not deployed | Holds first-time effects without exporters; overlaps member and mailbox checks | **Review; owner decision** |
| Holds (pause, identity, mail, custodian, restore, legal, ledger HELD) | Stop effects per case or globally | this | Yes | Seven concepts, mostly cleared by humans | Review; keep `IMMEDIATE_HOLD` |
| Effect registry and journal | Restore replay without duplicate effects | this | Yes | Deliberate duplicate of the ledger | Retain; ship off-host |
| Guarded rollout (`guarded-rollout.sh`, `check-rollout` five stages) | Fenced, evidence-bound release | this | Never used | Duplicated checks; large rehearsal | Retain fence, HOLD, pending record, manifest; simplify the rest after first use |
| Release package and sealed evidence | Bind the release to one commit and window | this, plus private wrapper | Never used | Two scripts and an install map produce one digest | Simplify |
| Single-use restore-drill exception (#340) | One production-first deploy | this | Defined | Covers the drill receipt only | Retain as is |
| Journal receiver kit | Off-host journal custody | intent-os `catalyst-custody` | Not installed | Gate to ending the exception | Commission first |
| Merge guard `safe-merge` | Exact-head required checks | estate | Yes | — | Retain |

**Configurations compared** (A observed; B code defaults; C highest the owner has authorized; D recommended):

| Setting | A production | B automation off (code default) | C max authorized | D recommended |
|---|---|---|---|---|
| Intake mode | open | invitation | open | open |
| Assessment | 1 | 0 | 1 (advisory, D-04) | 1 |
| Reply interpretation | 1 | 0 | 2 (037) | 2 after 039 §12 record |
| Routine advance | 2 | 0 | 2 | 2 |
| Agent correspondence | 2 | 0 | 2 with drafting approval | 1 until drafting is approved |
| Countersign / mailbox release | automatic / automatic | manual / owner | automatic / automatic | automatic / automatic |
| Credential mode | one_time_password | set_your_own | one_time_link | one_time_link after canary |
| Item resolver | absent | off | on (039 §10.2) | on after census |
| Standing backfill | absent | none | all five | three now, two with link mode |
| Hold notice | off | off | on after wording | on after wording approval |
| Community grants | off | off | off (not authorized) | off |
| Seven-source guard | absent | always on | on, commissioned | owner to decide scope |

**Barriers to D:**

- **Code not deployed:** the resolver, backfills, link mode, held release, the guard and the owner-action item.
- **Owner decisions:** the guard gap; the reply-interpretation promotion; the knowledge-drafting model-use approval;
  the hold-notice wording; amending 039 so Bob can clear system-set pauses.
- **Provider proof:** the link canary with a real IMAP login; a live countersign canary.
- **Recovery:** journal shipping and the restore drill, needed for every release after the first.

**Manual owner steps per release today:**

- release go, window and approval reference;
- the manifest digest supplied out of band;
- origin/main confirmation;
- forward-recovery approval after a failure.

The origin/main check and the image attestation and upload are mechanizable. Whether an agent may supply the digest
through an independent recorded channel is a class-4 question for the owner (bead `catalyst-v2-t1x.15`).

**Cost.**

- GitHub Actions: 8,157 billed Linux minutes in 2026-12-09 to 12-18, gross $48.94, net $0.00 (public repository).
- Model and provider spend for production was not measured for this report.
- Attention burden rose: 103 open staff items.
- **Recovery objectives:** RPO is bounded by the nightly backup (last 08:25Z) plus an unshipped journal. RTO is
  **unknown**: there is no production restore drill, so recovery is not verified.

## 8. Rollback procedure and validation

This report changes documentation and Beads only. Roll back by reverting its PR. The Beads changes are reversible: the
`dy7.17.1` dependency edges can be re-added, and `9kg.78.6` and `f1u.7` can return to `in_progress`. For the
production system, the rollback position is the 2026-12-04 release. The next release's migrations are forward-only,
so after it an image-only rollback will not be possible.

- **Last relevant restore drill:** none on production data. Synthetic drills only (`scripts/restore_drill.sh`;
  report 132). Measured production RTO: none.

## 9. Next steps

**Recommended next three objectives:**

1. **Decide the guard gap, then ship one guarded release of main** (owner decision, then bead `catalyst-v2-9kg.111`).
   This deploys the withdrawal fixes, Bob's resolver and backfills and the link-mode code, and replaces a 106-commit
   gap with a working release path. Deploying does not by itself end plaintext-password emails: per report 147,
   production keeps `one_time_password` through a 48-hour soak, then needs a canary and a separate credential-mode flip. My recommendation is option (a): a time-limited v2-records
   mode. v2-native cases pass on v2's own history, imported cases stay held, and the mode expires when the exporters
   are commissioned. It is the smallest step that avoids freezing applicants without removing protection for the cases
   most at risk of duplicate onboarding. It is the owner's decision because it amends the 2026-12-06 directive and the
   acting-CTO call of 2026-12-10 against interim deactivation.
2. **Drain the internal queue.**
   - The owner records the 4 qualification decisions and the 2 Tier 3 items.
   - Answer the paused applicants (bbl.18.4).
   - After the release, review the resolver's census and enable it to clear the probably-moot `collector_stale` items.
   - Find why 25 replies wait (`reply_needs_review`, unestablished identity or pauses). The cause is unknown.
3. **Commission recovery by 2027-01-15** (9kg.78.4, 9kg.78.6, bgl.18.14, dy7.17): custodian key enrolment,
   receiver install, first off-host journal cycle, production restore drill with a measured RTO. Every later release
   needs a real drill receipt.

**Strategic requirements and where they live:**

| Requirement | Tracking | Status |
|---|---|---|
| Firm-level and individual pathways; partner firm relationships | s1y (epic), q95, kai | Deferred by owner decision |
| Firm-level versus practitioner agreements | s1y.1 (new) | Deferred |
| Lifecycle timestamp coverage | dy7.15.2 (new) | Open, after release |
| Guard effectiveness and friction | dy7.9.8 (new) | Open, after first release |
| Wrapper and abstraction consolidation | 6dt.32.7 (new) | Open, P3 |
| Continuous CI/CD efficiency | 6dt.32.2, 6dt.32.6 | Open |
| Maximum authorized autonomy for Bob | t1x (epic), a28.* | Open |
| Deferred independent recovery | 9kg.78.4, 9kg.78.6, bgl.18.14, dy7.17 | Open, milestone 2027-01-15 |
| Fewer founder-dependent procedures | t1x.15 (new) | Open |

## 10. Decision register (2026-12-09 → 2026-12-18)

Type: EOD explicit owner decision · ACTO acting-CTO decision under delegation · ENG engineering choice · TMP temporary
exception · RISK accepted risk · UNR unresolved. Sources: 011 §4.6, 039, 032 §4, AARs 138–147, Beads, governed brain.

| Date | Type | Decision | Consequence | Evidence |
|---|---|---|---|---|
| 12-09 | EOD | Lift the 12-06 model-use revocation for five purposes; knowledge-answer drafting stays revoked | Agent correspondence level 2 may be partly nominal | 011 §4.6 |
| 12-09 | EOD | Knowledge entries: no exam deadline; liability terms not negotiable; members may share their certificate and mention Intent Solutions | PR #287 | 138 |
| 12-09 | ENG | Exclude Catalyst session transcripts from the governed brain's compile and capture | Brain PRs #142, #110 | 138 |
| 12-10 | EOD | Acting-CTO delegation: decide and merge through safe-merge; deploy, providers, secrets, wording and legal acts stay reserved | Decisions below | 011 §5 |
| 12-10 | EOD | Bob "as autonomous as possible": classes 1–3 automated, class 4 human | 039 slices K–N, shipped off | 039 |
| 12-10 | ACTO | Commission sources first; no interim guard deactivation | Contributes to the release block | Bead 9kg.111 |
| 12-10 | EOD | Rotate the exposed signing key | Rotated; exposed key kept as a bounded fallback, departing from runbook 027 §3; ACTO ruled 12-11 that a leaked key is never a fallback | 142 |
| 12-11 | EOD | Deliver the credential through a one-time expiring link; no plaintext passwords by email | On main, not deployed | 147 |
| 12-11 | EOD / ACTO | Incident containment for withdrawn applicants; counsel handoff | #312, #313 on main; counsel items open | 146 |
| 12-13 | ACTO | Link reveal exempt from the source receipt; lost reveal gets a fresh link and password | In 011 §4.6 | 011 |
| 12-16 | ACTO | `passed_to_owner` close opens an owner-owned item Bob cannot resolve | In 039 | 039 |
| 12-16/17 | EOD | Conditional production GO bound to the exact qualified revision; Builder 8 approved under an exact-diff condition; link welcome wording approved | Recovery sequencing superseded 12-18 | Beads |
| 12-17 | ACTO | First release in fail-closed mode; egress recreated each release | Applicant effects held during the window | Beads |
| 12-18 | EOD | Production first: deploy before independent recovery; recovery deferred to 2027-01-15 | Recovery beads relate to, not block, the release | 032 §4 |
| 12-18 | RISK | Owner accepts operating without proven independent recovery | Open until the deferred items complete | 032 §4 |
| 12-18 | TMP | One deployment may proceed without a restore-drill receipt (single use, host-recorded) | PR #340 | 032 §4, guarded-rollout.md |
| 12-18 | UNR | Guard gap: (a) time-limited v2-records mode, (b) build exporters first, (c) deploy and accept the pause | **Blocks the release** | Bead 9kg.111 |

**Unresolved and awaiting the owner:**

- the guard gap;
- the deploy go and approval reference;
- counsel scope for automated countersignature;
- the counsel determinations from the 12-11 handoff (bbl.18.1–.4);
- independent counsel review of retention and privacy;
- reconciling runbook 027 with the leaked-key ruling, and running `catalyst_close_links` and the exposure-window
  review;
- the link-mode rollout gates;
- activation promotions;
- an audit of brain records derived from Catalyst transcripts;
- the attribution gap 6dt.6.2.

**Documentation drift found (not corrected here):**

- 011 §5 still lists journal shipping and a restore drill as release criteria, superseded on 12-18.
- 039 §11 is a 12-10 snapshot.
- 011 and 038 say the link wording awaits approval; Beads record approval on 12-17.
- 011 has no §4.6 entries for 12-16 or 12-18.

Recorded on bead `catalyst-v2-bbl.16.1` for correction in a separate change.

## 11. Beads, documentation and memory reconciliation

Live Beads database: 617 issues; 141 open, 18 in progress, 6 deferred, 452 closed; 43 blocked by open dependencies;
98 ready.

**Findings:**

- 158 beads closed in the window; 154 cite a PR, commit or test.
- All 15 PRs #326–#340 are referenced by beads.
- There are no stale blockers.
- The release-readiness bead 9kg.111 is correctly not blocked by recovery beads.
- 14 in-progress beads have had no update for more than three days. Most are legitimately waiting on the release,
  the host or the owner.
- `bd find-duplicates` reports 11 pairs, all parent/child false positives.
- Synchronization: a Dolt remote is configured (`refs/dolt/data` present); the last push time is unknown.

**Corrections made** (one change per command, export between each):

- Removed the deferred recovery bead `dy7.17.1` as a blocker of the release candidates `dy7.19.1` and `dy7.20.1`, which
  the production-first decision requires.
- Returned `9kg.78.6` to open, matching its deferral.
- Returned the idle pilot bead `f1u.7` to open.
- Added close evidence to `bgl.19`.
- Created five beads for strategic requirements that had none: dy7.15.2, dy7.9.8, 6dt.32.7, t1x.15 and s1y.1.

**Records updated:**

- the current-state reference [006](../006-LS-STAT-status.md) is rewritten;
- the index and register 090 are updated;
- the cross-session journal has an entry;
- lessons are recorded with `bd remember` and in the governed brain (no applicant data).

## Required remediation record

| Section | Content |
|---|---|
| Identification | Not a numbered remediation. Bead `catalyst-v2-bbl.16.1`; branch `docs/catalyst-v2-december-milestone-aar`; starting commit `579255f`; PR and merge SHA recorded on the bead. |
| Findings addressed | Reporting and Beads reconciliation only (section 11). |
| Engineering verification | `scripts/check-docs.sh`; read-only production commands listed in section 4. |
| Architecture impact | None. |
| Production impact | None: no code, merge to production, deployment, activation or setting changed. |
| Remaining risks | Section 6 and the executive summary. |
| Governance compliance | One bead, one branch, one docs-lane PR, merged only through `safe-merge`. |
| Owner decisions | Section 10, unresolved list. |
| Completion | Complete when the PR merges; the bead closes with the merge SHA. |

## SDLC and CI/CD efficiency and business scorecard

Window 2026-12-09T00:00Z → 2026-12-18T17:00Z. Sources: `gh api` runs, jobs, PR timelines and organization billing
usage; production reads above. Prior baselines: [096](096-AA-AACR-remediation-a06-operator-authority-effects-and-engineering-efficiency.md)
and [138](138-AA-AACR-or03-6-sdlc-efficiency-context-layer-and-source-role.md).

| Measure (direction wanted) | Definition and population | Baseline | Current | Direction |
|---|---|---|---|---|
| Merge → production (decrease) | Age of the oldest undeployed merge on main | none | 13.8 days (106 commits) | worse |
| Merge → deploy, last release | `cedaaf7` merge to receipt | none | 15 min | — |
| Ready → merge (decrease) | 56 merged PRs | 096 used a different proxy | median 0.33 h, p90 3.17 h | — |
| Open → merge | 56 merged PRs | none | median 0.76 h, p90 5.09 h | — |
| Deployment duration (decrease) | — | — | NOT MEASURED (no deploy in window) | — |
| Runner job-minutes per merged PR (decrease) | Pull-request plus main runs / 56 | 109 (096) | 127 | worse |
| Main-branch share of runner time (decrease) | Main pushes / adjusted total | about 50% (138) | 5.9% (52 of 56 main pushes reused the PR result) | better |
| Failed or cancelled runner time (decrease) | Share of 7,309 adjusted job-min | — | 23.9% (cancelled: 27 superseded runs) | — |
| CI wall time | Pull-request CI runs | 096 mean 9.37 min | median 16.1, p90 19.5 min | worse (suite grew +46%) |
| Billed Actions minutes | Org billing usage, repo filter | 4,881 (Dec 1–5) | 8,157 (Dec 9–18), net $0 | — |
| Rework (decrease) | Explicit same-window follow-up PRs | none | 6 of 56 (10.7%); 0 reverts | — |
| Unresolved production blockers (decrease) | Owner decisions blocking the release | — | 1 (guard gap) | — |
| Human interventions per activation (decrease) | Staff-actor events / transitions to active, in window | none | 89 / 23 ≈ 3.9 (proxy) | baseline |
| Internal waiting (decrease) | Oldest internal wait | none | reply 36 days; owner decision 14.3 days | baseline |
| Stalled workflows (decrease) | Paused + held provisioning | none | 11 + 2 | baseline |
| Automated journeys (increase) | Transitions to active in window | none | 23 | baseline |
| Agent-actor events (increase) | Events by `agent` actors in window | none | 22 of 1,395 | baseline |
| Deployment success rate (increase) | — | — | NOT MEASURED (no deploy) | — |

**Limitations.**

- Billed minutes are counted on whole days and rounded per job, so they do not equal runner job-minutes.
- A 938-minute Release run (`48796771747`) executed no steps and is excluded from the adjusted figure.
- Not measured: tests per run, cache hits, artifact bytes, agent compute, model spend and escaped defects.

**This report's own verification:** documentation checks only. No local test suite was run and no CI run was
commissioned, consistent with 009 §5.7.

## Limitations an independent reviewer cannot verify through GitHub alone

- Production state: the revision, settings, health and applicant counts. These were read by the author on the private
  host; the reviewer needs host access or a fresh read-only readback.
- The private release wrapper on the development host and the estate deploy programs.
- Owner decisions recorded only in Beads, the governed brain or conversation, and their primary text.
- Counsel's positions and any agreement or applicant record (deliberately excluded from this public repository).
- Billing beyond GitHub Actions; provider-side state (MXroute, Documenso, MiniMax, Twenty).
