# 152-AA-AACR — December 20 milestone: the capture producers released, a census, and the January 15 risk

> Catalyst v2 is the Django system that takes a practitioner from application to an active Intent Solutions member
> with signed agreements and a company mailbox. "Bob" is its onboarding agent: the worker-side policies that act on
> routine cases. Report 151 recorded the release of `46ed92c` and the cause of the receipt step that stopped two
> guarded releases. This report records the three merges since then, their release to production as `e53b4e3`,
> the census taken afterwards, and a reconciliation of the seven history sources, the model configuration and the
> blueprint's epics. It is written for an independent engineer who has no access to the conversation history.

- **Lane:** full
- **Milestone:** production stabilization after the December 20 releases; owner directive
  `owner-2026-12-20-release-e53b4e3` (beads `catalyst-v2-dy7.9`, `catalyst-v2-0es.3`, `catalyst-v2-9kg.120`,
  `catalyst-v2-0es.2`, `catalyst-v2-dy7.21.3`, `catalyst-v2-9dx`; the census is recorded on `catalyst-v2-9kg.120`,
  the reply-interpretation bead)
- **Acceptance test:** a reviewer can tell from this report what production runs, what was observed in production
  rather than in tests, what is deployed but switched off, what threatens January 15, and what the owner must decide.
- **GitHub:** #354, #355, #356; this report's PR (records `e53b4e3` as the serving release in `config/release.py`)
- **Period:** 2026-12-20T03:20Z → evidence cutoff 2026-12-20T19:10Z
- **Author:** engineering agent (Claude Code session, acting-CTO delegation of 2026-12-10)
- **Template:** 000-AA-TMPL v1.0.0

Evidence classes: **Observed** (read on the production host; read-only transactions for every count; named
settings, aggregate counts and codes only), **Repository** (code or documents in main), **Recorded** (from a Bead
or decision record), **Inferred**, **Planned**, **Unknown**.

## 1. Executive summary

- **The release worked the first time.** `e53b4e3` went to production in one guarded attempt with no operator
  intervention and no hold file. The receipt step that stopped the previous two releases passed (`smoke_readback:
  pass`). Services were stopped for 4 minutes 34 seconds, the planned window for the protected backup and the two
  grant migrations (Observed).
- **The two capture producers are in production and switched off.** Their database roles exist and can only read
  (3 and 12 tables). No unit, input supplier or timer runs them, as the owner's approval required (Observed).
- **Applicants are not stuck on a provider, a model or a missing owner.** Of 64 open cases, 35 have an item
  waiting on Intent Solutions (oldest 44 days) and 26 wait only on the applicant (oldest 17 days) (Observed).
- **January 15 is at risk.** After that date every onboarding effect needs a receipt from all seven history
  sources. Four of the seven have no producer, no source has input suppliers, and production has no receipt mount
  (Inferred from the production profile and runbook 141; not read on the host).
  The estimated work exceeds the time to a December 30 freeze. An owner decision is needed by December 23
  (section 14).
- **Production runs MiniMax-M3, not M4.** All seven model purposes are approved for M3 and there is no independent
  fallback route (section 12).

## 2. Original initiative and business objectives

Catalyst v2 replaced the first-generation service on 2026-11-11 (Recorded, 9kg.31 closes). The business objective
is applicants moving through onboarding reliably with minimal owner intervention, protecting people who should not
progress (blueprint 011 §4.6; owner directives of 2026-12-09, 2026-12-19 and 2026-12-20). The temporary V2-records
history mode is a bridge to cross-generation evidence and expires on 2027-01-15 inclusive (011, decision of
2026-12-18).

## 3. Current production revision (Observed)

| Item | Value |
|---|---|
| Commit | `e53b4e33b713fe14aaf93f3512bef9452da33b6f` |
| Image | `sha256:c526f483b9f7c8b1fbce751484110e7ccbd756cd4ee5958d870d38ccee15f73f` |
| Deploy | `20261220T182925Z-e53b4e3-r1`, serving since 2026-12-20T18:35:44Z |
| Manifest / configuration inputs | `a03171b4…fdb5` / `5f079151…a9f6` |
| Receipt | the release receipt for this deploy, written 2026-12-20T18:36:56Z, `smoke_readback: pass` |
| Migrations | every app at its repository head; `workflow` at `0013_capture_correspondence_role_grants` |

## 4. Current main revision (Repository)

Main is `e53b4e3`. This report's PR adds only `config/release.py` (`SERVING_LEAVES` set to the serving leaves,
which had stayed at `cedaaf760c90`) and documents.

## 5. Implemented since report 151 (Repository)

| PR | Merge | What |
|---|---|---|
| #354 | `c8c92bc` | The guard's verified tree carries `smoke.sh`; `receipt.sh` runs it through `bash` (the private tree sits on a `noexec` mount) and keeps its failing line |
| #355 | `d0185f5` | The capture kit and the identity source's producer; role `catalyst_capture_identity`; migration `workflow.0012` |
| #356 | `e53b4e3` | The correspondence source's producer; role `catalyst_capture_correspondence`; migration `workflow.0013`; credential-history classification moved into `provisioning/credential_history.py`, shared by the app's guard and the producer with unchanged outcomes |

Reviews: #355 and #356 each had security, data and release-operations reviews; #356 also had a correspondence
review. All approved the final heads (#356's data review approved the head before the last fix-up, which changed
producer rules only and was re-read by correspondence and security). The first #356 head was rejected by three
reviewers for one blocker: an uncertain credential round that was later replaced read as clean, so activation and
welcome could have cleared for a member who might already hold a credential (production holds 19 superseded rounds; how many of them were uncertain was not counted).

## 6. Everything deployed (Observed)

All three PRs above, in `e53b4e3`.

## 7. Deployed but disabled

| Capability | State |
|---|---|
| Identity and correspondence capture producers | Code and roles live; no host unit, input, configuration or timer (commissioning not authorized) |
| Seven-source receipt path | Production `fail_closed` with no receipt mount (Inferred from the profile and runbook; dy7.21.4) |
| Onboarding source cycle timer and its monitor | Disabled; `CATALYST_MONITOR_ONBOARDING_SOURCES` 0 (Recorded) |
| Community grants, hold notice | Switched off (Observed, fence readback) |

## 8. Merged but not deployed

None. Main equals production.

## 9. Production verification evidence (Observed)

- **Host preparation** under the owner's approval: two capture passwords added to the host's encrypted secret set
  (backup taken; generated on the host; never printed; distinct from each other and every other password); the provisioning service in the host compose given the three password mappings it needs (it lacked
  `source_password`, so a role provisioning run from that file could not have mounted it (Inferred); nothing else
  changed);
  provisioning with the target image: `8 roles ready`; both new roles can log in, are `NOINHERIT`, members of
  nothing, read-only by default and held no grants before migration.
- **Target-image readbacks before the fence:** migration plan exactly `workflow.0012` and `workflow.0013`; one
  pre-existing accepted uncertain journal intent; live switches equal to the staged activations.
- **Package:** every program the guard runs from its private tree is in its verified set and is invoked through
  `bash` or `python3`; `/run` is `noexec`.
- **Rollout rehearsal on the release commit:** `tests/test_or04_rollout.py`, 208 passed in 374 s (local run on
  `e53b4e3`, recorded on bead `catalyst-v2-dy7.9`).
- **Run:** 18:30:50 to 18:36:56Z, exit 0; services stopped 18:31:10Z, started 18:35:44Z; protected pre-deploy
  backup finished 18:34:32Z; nothing guarded observed since the fence; `check-rollout: serving ok`.
- **After serving:** readback roles: source 38 readable / 0 writable, identity 3 / 0, correspondence 12 / 0;
  health anomalies the same five pre-existing allow-listed codes; public intake HTTP 200; ledger 71 done and 0
  failed in the first minutes (mail collection 7, Bob's reconcile sweep 1); named live settings equal to the
  staged values (intake open, one-time-link credentials, V2-records mode, mail takeover, item resolver on, routine
  advance 2, reply interpretation 1, assessment 1, agent correspondence 2, countersign automatic, release
  automatic); 38 model-use approval records, unchanged.
- **Restore-drill exception:** the owner's single-use exception for this deployment was consumed by it.

## 10. Applicant lifecycle and operational health (Observed, 2026-12-20 after 18:40Z)

Method: `config.onboarding_outcomes.case_explanation` for every non-terminal, non-active case, classified by every
owner it names (a case with any Intent Solutions item counts as waiting on Intent Solutions).

| Category | Cases | Oldest wait | Main reasons | Owner and next action |
|---|---|---|---|---|
| Waiting on Intent Solutions | 35 | 44.0 d | 11 unanswered-question escalations, 9 paused, 4 qualification decisions, reply review 13 codes, 3 declined agreements, 2 sender mismatches, 5 held for activation, 1 legal interpretation | Staff items; the four decisions and the Tier 3 item are the owner's |
| Waiting on the applicant | 26 | 17.0 d | 21 signatures, 11 lapsed, 5 open questions | Reminders and lapse are scheduled; a reply or signature reopens |
| System-queued | 3 | 0.9 d | Provisioning: the three live credential links | Bob's link reissue on expiry |
| Provider / model / approval-only / no owner / technical recovery | 0 | — | — | — |

- **Staff items:** 71 open: unanswered-question escalations 24, reply review 19, unmatched known applicant 10,
  sender mismatch 3, declined agreement 3, collector stale 3, repeat after verification 2, and one each of seven
  other reasons.
- **Retries exhausted (failed ledger rows):** CRM sync 18 (HTTP 400, internal only); filing copies 14 (13 mailbox
  unreachable, 1 erased; filing never causes a resend); assessment 5 (provider timeout, all five later succeeded);
  evidence fetch 1 and verification send 1 (both cases now active).
- **Held:** reply interpretation 11 (oldest 11.6 d); reminders, lapse and escalation 12 (a reply is pending); one
  provisioning action (11.3 d).
- **Earlier counts refreshed:** the 25 replies awaiting processing and 6 unowned human replies remain health codes
  `aged_waits.replies_awaiting_processing` and `replies.unowned_human_reply`; 69 open staff items became 71; the
  four qualification decisions and one Tier 3 item are unchanged and the owner's; credential rounds are 76
  completed, 19 superseded, 3 cancelled, 3 invited.
- **The three credential links:** see section 11.

## 11. Bob's effective authority and observed performance

- **Authority in force (Observed settings):** routine advance level 2, agent correspondence 2, reply interpretation
  1 (advisory), assessment 1 (advisory), countersign and release automatic, item resolver on.
- **Observed:** Bob's sweep runs; all five assessments that failed on a provider timeout were later completed by a
  retry; no case lacks an owner.
- **Not yet measured:** the share of journeys completed without owner action and time spent waiting on Intent
  Solutions (`fully_unattended_count` and exclusive wait seconds are null in the outcomes report; bead
  `catalyst-v2-0es.4`).
- **Gate g (the three link credentials expiring near 22:00Z):** not yet reached at the evidence cutoff. Bob's
  reissue of an unopened expired link is checked after expiry and recorded on bead `catalyst-v2-bbl.14`, which
  closes only on that evidence.

## 12. Model availability, configuration and fallback

- **Running (Observed):** `minimax:MiniMax-M3` at `https://api.minimax.io/v1`; 10 requests per minute; 120 s
  request timeout against a 480 s worker lease; seven purposes (assessment, interpretation, clarification draft and
  check, agent interpretation, knowledge-answer draft and check) approved for MiniMax-M3 (records 21, 31, 35 to
  39); last 14 days: 41 successful runs on M3, 32 refused before any call, 1 invalid output.
- **The M4 discrepancy (External: vendor documentation retrieved 2026-12-20, platform.minimax.io models and
  release-notes pages; not re-verified here):** MiniMax's official documentation lists MiniMax-M4 (released 2026-12-03) and labels M3
  "Legacy" on its models page. Catalyst neither configures nor approves M4. Switching would make every approval
  stale until the owner re-records them.
- **Fallback:** none. Every MiniMax model shares one key, quota, throttle and outage domain, and one cooldown key
  stops every purpose for five hours on quota code 2056. Provider failures never become negative assessments
  (assessment and interpretation retry for 24 hours, then open a staff item).
- **Recorded as an upcoming epic** (`catalyst-v2-9dx`), research and backlog only: owner decisions on key posture
  and routes; per-attempt telemetry; route registry and per-pool limits; per-route approvals; breaker and selector;
  per-attempt failover with a 2-minute route attempt and a 15-minute accountable exception; qualification of each
  route, including M4 against M3, on synthetic data.

## 13. Blueprint and epic reconciliation (Recorded, Beads database, 2026-12-20)

Before the hygiene below (snapshot about 18:47Z): 650 beads, 466 closed, 160 open, 18 in progress, 6 deferred.
The beads filed afterwards and the hygiene changed the open, in-progress and deferred counts; closed is unchanged.

| Epic | State | Next milestone |
|---|---|---|
| P0 (211) | 17 of 19 closed | POL-09 custody decision (owner) |
| P1, P2, P4, P5 | Closed | — |
| P3 (oc4) | 10 of 12 | Owner ratifies the capped-snapshot exit (oc4.8) |
| P6 (9kg) | 137 of 151 | Independent recovery by 2027-01-15 (9kg.127) |
| PL / OR03 (dy7) | 24 of 82 | January 15 decision (dy7.21.3), then producers and commissioning |
| Drop-in (bgl) | 40 of 49 | Journal shipping (bgl.18.14); hold-notice approval (bgl.24) |
| Bob (t1x, a28, nyf, y8i) | 22 of 43 | Failed and uncertain action recovery (a28.4) |
| Audit and register (6dt, 090) | 107 of 132 | Owner decides whether A18 to A21 are superseded by R18 to R21 |
| Pipeline health (bbl) | 24 of 39 | Gate g; unanswered replies (bbl.18.4) |
| Golden path (0es) | 0es.3 closed with production evidence | Wait instrumentation (0es.4); wrapper reduction (0es.1) |
| Selection quality (f1u), firm (q95, s1y), referral, alliance | Deferred | Undefer after the release is operational |
| Model continuity (9dx) | New | Owner key and route decision (9dx.1) |

**Owner requirements:** firm and individual pathways, firm agreements, lifecycle timestamps (dy7.15.2),
deployment simplification and wrapper reduction (0es.1), CI performance (0es.2), founder interventions (t1x.15,
0es.2), journey metrics (0es.4) and January 15 recovery (9kg.127) are tracked. Model fallback was untracked and is
now `catalyst-v2-9dx`.

**Hygiene applied:** 14 stale in-progress beads returned to open; three orphans re-parented; seven children of
deferred epics deferred; dead dependency edges on superseded launch beads removed; a missing dependency added;
one misleading title corrected. Left for the owner: closing audit items A18 to A21 as superseded, the repository
move bead, and the reconciliation epic bbl.16.

**Conflict for the owner:** 011 §11 requires the role profile and its evaluation before real candidate-impacting
model use; production runs advisory assessment on real applicants and the selection-quality epic is deferred.

## 14. Remaining January 15 dependencies

| Source | Publisher | Producer | Input supplier | Deployed | Commissioned |
|---|---|---|---|---|---|
| Django history | Yes | n/a | n/a | Yes | No |
| First-generation history | Yes | No | No | Publisher only | No |
| Identity | Yes | Yes | No | Yes, off | No |
| Membership | Yes | No | No | Publisher only | No |
| Mailbox | Yes | No | No | Publisher only | No |
| Agreements | Yes | No | No | Publisher only | No |
| Correspondence | Yes | Yes (signing link held) | No | Yes, off | No |

- **If nothing more ships:** from 2027-01-16 every discovered onboarding effect (verification, questions, NDA,
  credentials, continuations, staff service replies) is held for every applicant, immediately because the receipt
  mount is absent (Inferred, see section 7).
- **Outside the producers:** the receipt mount and signed mode (dy7.21.4); the host checkout and units (dy7.21.5);
  supplier identities and read-only provider access, including the age-encrypted first-generation archive whose
  restore is unproven (dy7.21.6); the cycle time budget (dy7.21.7); the Sent supplier (dy7.9.13); the signing-link
  derivation (dy7.9.12); the Sent-copy proof (dy7.9.14); bounded retry (dy7.9.15) and manual-mail reconciliation
  (dy7.9.16) as directed; owner decisions on digests and retention (dy7.21.1).
- **Estimate (Inferred):** about 19 to 28 engineer-days of build and 9 to 13 of host and commissioning work
  against about seven working days to a December 30 freeze, under the one-branch-at-a-time rule.
- **Owner decision by December 23 (dy7.21.3):** commission all seven sources by about January 6 (needs parallel
  builders, an exception to the sequential rule, and fast owner decisions on access), or approve an amendment of
  the temporary mode before it lapses. The owner has ruled out a silent extension, so an amendment is a code
  change and a release.

## 15. Recovery readiness and outstanding risks

Independent recovery remains deferred to 2027-01-15 under the production-first decision and is now held by one
milestone bead (`catalyst-v2-9kg.127`): journal shipping to the home-server receiver (9kg.78.6, bgl.18.14) and the
first production restore-drill receipt (9kg.78.4). Each release until then needs a fresh single-use restore-drill
exception. The same dates and owner time compete with section 14.

## 16. CI/CD and release-path performance (Observed)

- **CI on pull requests:** median 19.7 minutes wall clock per run (45 runs, 2026-12-17 to 12-20; GitHub Actions
  run timings read with `gh run list`, recorded on bead `catalyst-v2-0es.2`). Billed Actions
  minutes were not read.
- **Releases:** `78b3cf5` took five attempts; `46ed92c` one attempt with an unplanned receipt-step stop of 3
  minutes 17 seconds; `e53b4e3` one attempt with no unplanned stop.

## 17. Production incidents and root causes

No incident in this period. One latent host defect was found and corrected before use: the provisioning service in
the host's hand-maintained compose definition could not mount `source_password`.

## 18. Business outcome measurements (Observed, outcomes report, intake 2026-11-11 to 2026-12-20)

- Native cohort 116 (applications made in v2 since 2026-11-11; Inferred scope note: the 107 active members in 006 also include members
  carried over from the first generation; the census's 11 lapsed includes older lapsed cases outside this window): 60 active, 19 at agreements, 18 awaiting answers, 7 lapsed, 4 awaiting decision, 3
  provisioning, 2 withdrawn, 2 closed, 1 agreements complete.
- Median time from application to completed onboarding 13.8 hours (59 cases); intake to contact verification 79
  seconds; intake to verification send 4.9 seconds; mailbox creation attempt 3.3 seconds.
- Completed routes: 34 of 59 with no recorded staff action; 20 with intervention or actor unknown.
- Not measurable yet: journeys without owner action, time waiting on Intent Solutions, human interventions per
  applicant, qualification-to-agreement and agreement-to-mailbox durations (bead `catalyst-v2-0es.4`).

## 19. Technical debt and unnecessary complexity

- The host compose is a hand-maintained literal rendering that has drifted from `deploy/production/compose.yaml`.
- The release still depends on a private wrapper outside the repository (0es.1).
- One global model cooldown key (9dx).
- Duplicated release, deploy and journal checks (6dt.32.7).

## 20. Documentation versus reality

- Status 006 named `46ed92c` as serving and the correspondence producer as unbuilt; corrected in this PR.
- 011 §7 still lists the superseded launch chain as live.
- The register 090 rows say "Production HOLD" for remediations that later releases carried.
- The agent charter 007 §4 says no approved decisions exist; 011, 033 and 039 record them.
- Monitoring of the history sources: one decision says enable at step 6, runbook 141 says at step 10.

## 21. Outstanding owner decisions

1. January 15: commission or amend (dy7.21.3), by December 23; with it, who runs each input supplier and under
   which identity, the first-generation archive key custody, and keyed or unkeyed digests and retention (dy7.21.1).
2. Model continuity: key posture and routes, M3 or M4 as preferred, data terms per new provider, a spend ceiling
   (9dx.1).

   The owner replied on 2026-12-20 that the January 15 decision comes on December 23 and that headless Grok and
   headless Codex are available. Engineering observation: both are installed on the development box. They are
   recorded on 9dx.1 and 9dx.7 as candidate model routes to qualify on synthetic data, and on dy7.21.3 as possible
   extra builders under plan A. Neither is an approval for applicant data. Parallel branches still need the
   owner's exception to the one-branch rule.

3. From report 149, unchanged: hold-notice wording, one member's administrative approval in the external
   organization, community credentials, four qualification decisions, one Tier 3 item.
4. The selection-quality gate conflict (section 13) and the audit items A18 to A21.

## 22. Recommended next three milestones

1. The owner's January 15 decision and, under it, the first remaining producer (agreements, the largest) with its
   supplier access.
2. The signing-link derivation and the Sent supplier, both required by the owner before the transition.
3. Wait-time instrumentation (0es.4), so the next report can state time waiting on Intent Solutions.

## 23. References

PRs #354, #355, #356; commits `c8c92bc`, `d0185f5`, `e53b4e3`; beads `catalyst-v2-0es.3` (closed with production
evidence), `catalyst-v2-dy7.9.7` (closed), `catalyst-v2-dy7.9` (release record), `catalyst-v2-9kg.120` (reply interpretation; carries the census note),
`catalyst-v2-0es.2` (baselines), `catalyst-v2-dy7.21.3` to `.7`, `catalyst-v2-dy7.9.12` to `.16`,
`catalyst-v2-9dx` and children, `catalyst-v2-9kg.127`, `catalyst-v2-0es.4`; runbook 141 step 8a; report 151.

## 24. Independent reviewer instructions

- Confirm the release from the receipt on the host and the bead `catalyst-v2-dy7.9` note of 2026-12-20; re-run
  `catalyst_release readback roles` for the capture roles' read-only grants.
- Recompute the census with `config.onboarding_outcomes.case_explanation` in a read-only transaction; categories as
  in section 10.
- Check the seven-source table against `workflow/management/commands/catalyst_onboarding_capture.py`
  (`DERIVERS`) and `workflow/onboarding_receipts.py` (`SOURCES`).
- Check the model facts against the named settings and the latest `ModelUseApproval` per purpose.
- Everything marked Inferred or Planned is unverified.

## Engineering efficiency

- **Pull requests:** three code PRs and this report's PR, one at a time in one checkout.
- **Local checks:** targeted lanes only; the rollout rehearsal once on the release commit; the rollback tests once
  for the leaves change.
- **Review:** four specialists on #356; one blocker found independently by three of them; each fix-up delta
  re-read only by the reviewers it concerned.
- **Release:** one staging and one run; every read-only target-image check done before the fence.
- **Research:** three read-only reconciliations ran in parallel with the release record.
- **Waste:** none on the release. The latent compose defect was corrected before any provisioning run used it.
- **Outcome measure:** first clean guarded release; 0 applicants held by the release; January 15 risk surfaced
  26 days ahead.
