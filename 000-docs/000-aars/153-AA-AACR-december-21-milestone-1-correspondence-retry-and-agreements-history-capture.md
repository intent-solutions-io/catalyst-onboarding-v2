# 153-AA-AACR — Milestone 1: correspondence retry completed and the agreements history capture producer

> Catalyst v2 is the Django system that takes a practitioner from application to active Intent Solutions member,
> with signed agreements and a company mailbox. Before any onboarding effect, a seven-source history check confirms
> that the person has not already received it; a capture producer is the component that supplies one source with
> independent evidence. This report closes the owner's Milestone 1 directive of 2026-12-21. Part A completed bounded
> automatic retry after a definitive mail refusal (PR #360). Part B built the agreements history capture producer
> and its read-only signing-service listing supplier (PR #361). The report also gives the seven-source readiness
> matrix, a January 15 forecast drawn from measured throughput, and the decisions that are the owner's to make. It is
> written for an independent auditor without access to the conversation.

- **Lane:** full
- **Milestone:** owner Milestone 1 directive (2026-12-21); beads `catalyst-v2-dy7.9.15` (Part A) and
  `catalyst-v2-dy7.9.6` (Part B), parent `catalyst-v2-dy7.9`
- **Acceptance test:** an auditor can establish from this report and its links what merged, what did not deploy,
  what each part proves and does not prove, and what January 15 still needs.
- **GitHub:** [#360](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/360) (merged),
  [#361](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/361) (this report's implementation PR)
- **Period:** 2026-12-21T00:12Z → evidence cutoff 2026-12-21T07:15Z (merge evidence for #361 is recorded on bead `catalyst-v2-dy7.9.6` and the PR, not here, to avoid a circular documentation change)
- **Author:** engineering agent (Claude Code session, acting-CTO delegation of 2026-12-10)
- **Template:** 000-AA-TMPL v1.0.0

Evidence classes, as the directive requires: **Observed** (read on the production host in a read-only transaction;
aggregate counts, shapes and codes only), **Independently verified** (an independent reviewer or hosted CI on the
exact revision), **Inferred**, **Estimated**, **Unverified**, **Blocked**, **Deferred**.

## 1. Executive summary

- **Part A: PASS, merged.** PR #360 merged as `c16111e`. Hosted CI passed all 11 required checks on the exact head
  `beb7634` (run `50725174987`), and safe-merge pinned the merge to that head. A message is retried automatically only
  when the provider definitively refused it before acceptance. A message that may already have been accepted is
  reconciled through the Sent folder and never resent. Independent review needed two rounds, and each found a real
  defect before merge: a path that could resend after an earlier non-refusal attempt, and a held message that staff
  could not act on.
- **Part B: implemented, reviewed and fixed; integrated by the PR that carries this report.** PR #361 adds the agreements capture producer and a GET-only Documenso listing supplier under
  its own identity. Independent review found two HIGH false-positive paths before merge. The custody path is fixed and the reviewer judged the fix sound. The imported-coverage path is fixed in code, but the placement of unattached legacy records is proven only by the commissioning canary:
  - custody was decided by the application's own column;
  - imported-agreement coverage was incomplete.
- **Nothing in this milestone is deployed or commissioned.** Production still serves `e53b4e3`. Migrations
  `workflow.0015` (#360) and `workflow.0016` (#361) are grant-only and ship with the next release, which needs its own
  owner go.
- **What the business gains today:** nothing visible to applicants until a release. The gain is risk removed:
  - after January 15, refused mail would otherwise have been held for good;
  - the agreements source would otherwise have had no producer, so every agreement-related step would hold.
- **Two findings change the January 15 picture:**
  1. **Custody.** Production's gate is `signing_and_custody` for both agreements (Observed). Until independent custody
     proof exists (`dy7.9.20`, now P0), every case past a signed NDA holds under plan A.
  2. **Unattached legacy records.** 27 imported user-agreement records have no case (Observed). If the envelope
     listing cannot place them, the agreements source holds every subject. Proving coverage needs a live listing read
     at commissioning.
- **A gap the Beads graph had not recorded:** nothing writes the identity producer's two input files. Bead
  `dy7.9.21` is filed.
- **Forecast:** measured throughput supports completing the remaining code in sequence well before January 15
  (section 18). The date is now limited by owner acts (credentials, release, commissioning, live canaries), not by
  engineering speed.

## 2. Original milestone objectives

From the directive:

- **A.** Complete PR #360 and its review findings, integrate it, and close its bead.
- **B.** Build the independent agreement-history capture producer through the existing architecture, prove positive
  and negative behaviour across the 20 listed cases, and integrate it.

Also required: measure timings, keep the seven-source matrix and the forecast current, record the owner decisions due
December 23, write this report, and stop at the milestone boundary.

## 3. Business requirements addressed

| Requirement (directive §3) | How this milestone bears on it |
|---|---|
| Automatic recovery from safely recoverable failures | Part A: a bounded ladder of 5 attempts over about 2 h 45 m, only after a definitive refusal |
| Prevention of duplicate effects | Part A: reconcile, never resend, on any non-refusal earlier attempt; Part B: repeat agreement requests hold |
| No silent failures or abandoned applicants | Part A: exhaustion opens one item; a withdrawal wait opens one actionable item after 24 h |
| Immediate suppression after withdrawal or ineligibility | Part A: withdrawal recheck before every retry claim, all kinds; Part B: `ended_stage` hold |
| Verified NDA before User Agreement, verified completion and custody | Part B: completion from the independent listing; custody never inferred from the application (`custody_unproven`) |
| Prevention of duplicate onboarding | Part B: all four imported-agreement tables are checked; unplaceable history holds |

## 4. Baseline revisions

- **Production (Observed, unchanged throughout):** `e53b4e3`, image `sha256:c526f483…f73f`, workflow leaf `0013`.
- **Main at start:** `cc62057`.
- **Main after Part A:** `c16111e`.
- **Shared Beads:** pulled from the Dolt remote at 2026-12-21T02:48Z before any change.

## 5. Existing architecture reviewed

Reviewed:

- the seven-source contract: `workflow/onboarding_sources.py` (`qualify`), `onboarding_receipts.py` and `onboarding_guard.py`;
- the capture kit `onboarding_capture.py` and the identity and correspondence producers;
- the Sent supplier;
- the outbound sender `correspondence/outbound.py` and transport classification `correspondence/transport.py`;
- the agreements models and provider;
- the first-generation importer;
- runbook 141, doc 035 §3.2 and §18, and AAR 152.

Both parts reuse the existing kit, roles and unit patterns. Part B adds no new stream, refusal code, service or
abstraction.

## 6. Implementation decisions (acting CTO, recorded on the beads)

- **Part A.** The definitive-refusal predicate:
  - covers a non-hard `transport_blocked` in a channel phase, and a 4yz at RCPT or DATA;
  - never covers a 5yz, `hard`, `sending`, `unknown`, or a 4yz after the final dot, which now reconciles instead of retrying blind.

  The ladder is 2 m, 10 m, 30 m, 2 h, as an engineering default that POL-06 may change. There is no new activation
  gate: it is the same handler and the same row, and nothing is newly delegated to Bob. The open-withdrawal states
  are pending, sent, used and uncertain, held as one shared constant.
- **Part B.**
  - The database proves intent only.
  - Provider state comes from an independent listing written by a separate GET-only supplier identity.
  - Historical, imported and legacy agreements hold.
  - The writer fence comes from producer configuration only.
  - Custody is deferred (`dy7.9.20`). Until then, completed instruments under a custody-requiring gate hold as
    `custody_unproven`.

## 7. Exact changes

- **#360 (`c16111e`):**
  - `correspondence/transport.py` (predicate) and `correspondence/outbound.py` (ladder, rechecks, reconcile guard, wait bound);
  - `correspondence/common.py` (shared states, `DECIDABLE`) and `correspondence/reply_review.py`;
  - `config/settings.py` adds `CATALYST_MAIL_REFUSAL_RETRY_SECONDS` and `CATALYST_MAIL_WITHDRAWAL_WAIT_SECONDS`, and
    removes the two transport-block settings, which were verified unset on the production host;
  - the capture and publishers treat a refused attempt as no earlier exchange (`RULES` 6);
  - migration `workflow.0015` (grants);
  - spec 016;
  - tests.
- **#361 (commits `5d3eb6b`, `ad4de02`, `6b90f42`, `8eb8649`, plus this report):**
  - `workflow/onboarding_agreements_capture.py` and `workflow/onboarding_agreements_supplier.py`;
  - migration `workflow.0016` (role `catalyst_capture_agreements`, column-level SELECT only);
  - runtime kind `supply_agreements`, its units, drop-ins, launcher and cycle-script entries, and a health check;
  - runbook 141 step 8a and `deploy/production/README.md`;
  - tests;
  - this report, the status document, the remediation register and the index.

## 8. Agreement evidence and trust boundaries

| Evidence | Source | Trust |
|---|---|---|
| Intent: instance, recipients, template, attempts | V2 database, read-only projection | Proves what V2 meant to do, never what happened at the provider |
| Envelope status, per-recipient signing, distribution, completion | Supplier listing (Documenso, GET-only, own token) | Independent of the application; a disagreement with the application holds (`status_conflict`) |
| Tenant | Configuration digest, anchored by reading each approved template | Proves the token sees the approved templates. Full-account coverage is proved only by the commissioning canary (Unverified) |
| Custody | Not produced (Deferred, `dy7.9.20`) | Completed instruments needing custody hold. The application's custody column is never read |
| Imported or legacy history | `firstgen_importedrecord` (`application_id`, `v1_table`, `v1_id`; never `data`) | Holds. An unattached record is placed by its envelope in the listing, and an unplaceable one holds every subject. Address-coverage limit: if the v1 envelope used a different address than the one the person applies with, the record is placed as another's and can be missed. A staff address on every envelope over-matches, which is safe |
| Gate | `agreements_agreementtype.gate` | Trusted because it changes only by migration (model docstring) |

Production evidence (Observed, counts and shapes only):

| Item | Value |
|---|---|
| Gate | `signing_and_custody` for both types |
| Imported records, attached / unattached | `agreement` 91 / 0; `legacy_agreement_import` 5 / 0; `signing_history` 91 / 0; `ua_details_capture` 33 / 27 |
| The 27 unattached ids | Share the v2 envelope id shape (all 209 native instances share it); none is legacy-bound; none is a v2 instance |

## 9. Correspondence retry corrections (Part A review history)

| Round | Reviewer | Finding | Disposition |
|---|---|---|---|
| 1 | Data | Settings validated at import, not in guards; legacy phase-end rows unknown | Accepted; production has 0 refused rows (Observed: accepted 418, accepted_by_server 133, failed 4) |
| 1 | Correspondence | MEDIUM: `check()` resent after a non-refusal prior attempt | Fixed: reconcile on any non-refusal attempt |
| 1 | Correspondence | LOW ×6: channel phase, wait bound, one state set, all-kind recheck, reply label, spec | Fixed |
| 2 | Correspondence | MEDIUM: wait-exceeded item not decidable, so the send was stranded | Fixed: decidable; the resend rechecks the withdrawal |
| 2 | Correspondence | LOW: an accepted row was overwritten on reconcile | Fixed |
| 3 | Correspondence | — | APPROVE; no duplicate-send path |

**Scope.** Part A does not retry credential welcomes (`dy7.9.19`). It does not resolve credential-link redemption or
inbox placement. The three applicants whose one-time links expired unopened on 2026-12-20 are unaffected by it
(section 20).

## 10. Independent review findings and dispositions (Part B)

| Reviewer | Round 1 | Round 2 | Final |
|---|---|---|---|
| Documents (primary) | HIGH custody via the application column; HIGH imported-coverage gap; MEDIUM test-only gate, tenant asserted, list shape unverified; LOW scale, versions | Custody fix sound; placement of unattached records sound in direction but unproven pending the canary; the hold-all outcome needs an owner decision | Re-review of `8eb8649` (legacy-coverage gate, unplaced count); the result is on the PR and bead |
| Security and privacy | MEDIUM README grant wording, token naming, egress, personal-data label; LOW rollback, step 9 | APPROVE, with two wording lows (fixed) | APPROVE |
| Independent QA | GAPS: test-gated clears, savepoint, pin expiry, unattributed holds, a root skip | PASS on gaps 1–5 | PASS |

## 11. Positive and negative test evidence (Part B)

The owner's 20 cases go through the real `qualify`, and where stated through the publisher and assembler.

| # | Case | Outcome under production configuration | Evidence |
|---|---|---|---|
| 1 | Eligible, complete evidence | Clears non-agreement effects (published) | `test_agreements_capture.py` case01 |
| 2 | Proven absence | Clears; absence is proven by a complete, fresh listing | case02 |
| 3 | Existing agreement | Holds the repeat request (attributed) | case03 |
| 4 | Signed NDA awaiting the UA | Holds `custody_unproven` until `dy7.9.20`. Under a signing-only gate (not production) the UA steps clear | case04 |
| 5 | Incomplete | Holds | case05 |
| 6 | Declined | Holds `declined` | case06 |
| 7 | Missing countersignature | Holds. Countersign clears only under a signing-only gate | case07 |
| 8 | Wrong version | Holds `wrong_template` | case08 |
| 9 | Identity or signatory mismatch | Holds or refuses | case09 |
| 10 | Duplicate or conflicting | Holds `duplicate_envelope` / `status_conflict` | case10 |
| 11 | Missing custody | Holds `custody_unproven` whatever the application says | case11 |
| 12 | Stale capture | Refuses `input_stale`; pin expiry bounded by listing age | case12 |
| 13 | Incomplete coverage | Refuses (pages, count, MAX_INSTANCES) | case13 + supplier tests |
| 14 | Bad integrity or provenance | Refuses (canary, tenant) | case14 |
| 15 | Withdrawn or ended | Holds `ended_stage` | case15 |
| 16 | Repeated or concurrent | Same pins; flock-held concurrency | case16 |
| 17 | Recovery after a failure | The next good pass publishes; a real SQL error refuses one request only | case17 |
| 18 | No erroneous positive | The application says signed and the listing says pending: holds, both directions | case18 |
| 19 | Publisher contract | Published and assembled with the existing publisher | case19 |
| 20 | Legitimate progression | NDA create, distribute and link clear for a fresh case (published) | case20 |

**Plain limitation (Independently verified by QA):** under production configuration, progression past the NDA's
first three steps is held until custody proof exists. This is honest, not a defect. The producer gates no live
applicant until it is commissioned, and production runs `v2_records` mode until 2027-01-15.

## 12. Regression and security verification

- **#360:**
  - hosted CI run `50725174987`: 11 of 11 required checks, test shards 13–16 min;
  - local lanes: `479 passed`, `1443 passed / 1 failed` (a new test's own fixture, fixed, then `86 passed`) and `804 passed`.
- **#361:**
  - local lanes: `4 failed, 1529 passed` (mapping and fixture names, fixed, then `191 passed`), then `1112 passed, 0 skipped`, then `834 passed, 0 skipped` on `8eb8649`;
  - hosted CI: the PR's final hosted run on its exact head; the run id is recorded on bead `dy7.9.6` at merge.
- **Security review:** no token or address logging, GET-only, credential-file checks, TLS pinning, no redirects, no
  provider token for the producer (guards), column grants match READS, and `data` is never granted.

## 13. Database and migration implications

`workflow.0015` grants three outbound columns to the source role and `protocol_phase_reached` to the capture role.
`workflow.0016` creates column-level SELECT for `catalyst_capture_agreements`. Both:

- are RunPython migrations with grants only, reversible, that refuse to run when a role is missing;
- add no schema change, so a `0013` image is unaffected.

`config/release.py` SERVING_LEAVES stays at `0013` because production does. The deploy drill's synthetic migrations
were renumbered.

## 14. Deployment and rollback implications

- **Next release:**
  - carries `0014`, `0015` and `0016`;
  - changes retry behaviour for questions, staff replies and welcome messages once it is serving;
  - needs the owner's release go and a fresh single-use restore-drill exception.
- **Rollback:** revert the PRs. All three migrations are grant-only.
- **The agreements supplier and producer** stay inert until commissioned. The rollback steps in 141 delete the
  listing and backoff files.

## 15. Actual production impact

**None.** No deployment, provider call, credential, commissioning or applicant communication took place. Production
reads were read-only transactions returning counts and shapes only.

## 16. Remaining production prerequisites (Blocked on owner acts)

- **Release:** the release go and restore-drill exception.
- **Agreements supplier identity and agreement-service token:**
  - Documenso read-only scope is unverified, so GET-only is enforced in code;
  - the scope canary is a commissioning gate.
- **Commissioning-time live listing read** proving:
  - legacy coverage (the 27 unattached records);
  - the real `GET /envelope` response shape against the installed version.
- **Producer configuration:** `writer_fence_sha256`, `single_writer_until`, `provider_tenant_sha256` and `required_versions`.
- **Role logins** through `scripts/provision_db_roles.py`.
- **Egress allow and deny** drop-in (recommended).
- **Retention** of the listing and capture files, and whether digests stay unkeyed (`dy7.21.1`).

## 17. Seven-source readiness matrix (2026-12-21)

Labels: Yes and No mean in main; Dep means deployed in `e53b4e3`.

| Source | Publisher | Producer | Input supplier | Access identified | Infra in repo | Deployed | Commissioned | Verified | Remaining blocker | Bead |
|---|---|---|---|---|---|---|---|---|---|---|
| Django history | Yes, Dep | Not needed (native, root config) | n/a | Yes (root config, batch dirs) | Yes | Yes | No | No | Receipt mount and signed mode; host checkout; commissioning | `dy7.9.2` (closed), `dy7.21.4`, `dy7.21.5` |
| First-generation (Flask) | Yes, Dep | **No** | No | Partly (retired archive custody) | Units only | Publisher only | No | No | Producer and archive export not built | `dy7.9.1` |
| Identity | Yes, Dep | Yes, Dep (#355) | **No** (provider proof, first-generation addresses) | Yes | Yes | Yes | No | No | Two input suppliers not built (newly found) | `dy7.9.3`, `dy7.9.21` |
| Membership | Yes, Dep | **No** | No | Partly | Units only | Publisher only | No | No | Producer not built | `dy7.9.4` |
| Mailbox | Yes, Dep | **No** | No | Partly (provider listing) | Units only | Publisher only | No | No | Producer not built | `dy7.9.5` |
| Agreements | Yes, Dep | Yes (#361, not deployed) | Yes (#361, not deployed) | Yes (section 16) | Yes | No | No | No | Custody proof; release; token; legacy canary | `dy7.9.6`, `dy7.9.20` |
| Correspondence | Yes, Dep | Yes, Dep (#356; signing link #358 and retry #360 not deployed) | Yes (#359, not deployed) | Yes (Sent credential pending) | Yes | Partly | No | No | UA signing link; supplier hardening; manual-mail reconciliation; release | `dy7.9.7`, `dy7.9.17`, `dy7.9.18`, `dy7.9.16` |

Shared prerequisites:

- the receipt mount and signed publication mode (`dy7.21.4`);
- the host checkout and units (`dy7.21.5`);
- supplier identities and provider access (`dy7.21.6`);
- the cycle budget for six producers (`dy7.21.7`);
- confinement and health (`dy7.21.2`);
- retention and keyed digests (`dy7.21.1`);
- monitoring and a dead-man per runbook 141 step 5.

## 18. January 15 forecast (Estimated, from measured throughput)

**Measured PR durations (branch life or brief-to-merge, wall clock):**

| PR | Duration |
|---|---|
| #355 | 1 h 33 m |
| #357 | 48 m |
| #358 | about 1 h 45 m |
| #359 | about 2 h 25 m |
| #360 | 4 h 08 m |
| #361 | about 3 h from build start to final candidate (04:25 to about 07:15), before CI and merge |
| #356 (outlier) | about 9 h 25 m |

Typical code PRs: median about 2.4 h, mean about 3 h. The hosted final CI run is 17–23 min with no queue.

**Remaining code, in dependency order, with estimates:**

| Item | Bead | Estimate |
|---|---|---|
| Custody proof | `dy7.9.20` | 5 h, novel |
| Identity input suppliers | `dy7.9.21` | 4 h |
| Membership producer | `dy7.9.4` | 4 h |
| Mailbox producer | `dy7.9.5` | 4 h |
| First-generation producer and export | `dy7.9.1` | 6 h, archive access unknown |
| UA signing link | `dy7.9.17` | 2 h |
| Sent supplier hardening | `dy7.9.18` | 2 h |
| Manual-mail reconciliation | `dy7.9.16` | 3 h |
| Address-dispute readability | `dy7.9.9` | 2 h |
| Cycle budget | `dy7.21.7` | 2 h |
| Receipt mount and signed mode | `dy7.21.4` | 3 h |
| Confinement and health | `dy7.21.2` | 2 h |

That is about 39 engineering hours across 12 sequential PRs.

**Calendar:** at 12–16 active engineering hours a day, code is complete in about 3–4 days (Estimated: 2026-12-24 to
12-26).

**Then, owner-gated:**

- one release with the restore-drill exception (about 0.5 day);
- host work: identities, credentials for at least four supplier identities, role logins, configuration (1–2 days, owner acts);
- live canaries (legacy coverage, token scope, list shape);
- two clean cycles under `IMMEDIATE_HOLD`, then lifting the hold (1–2 days).

**Plan A:** feasible by about 2027-01-05 to 01-08 if the owner acts land within about a day of request.

**Plan A blockers that time cannot fix:**

- the first-generation archive export;
- the custody design;
- the legacy-coverage canary result. If it fails, the agreements source would hold everyone, and plan B's amendment
  becomes necessary for that source.

**Assumptions:**

- one branch at a time;
- the measured review-round rate continues (1–2 fix rounds per PR);
- no production incident pre-empts.

**Minimum viable sequential path:**

1. custody;
2. identity suppliers;
3. membership;
4. mailbox;
5. first-generation;
6. correspondence remainder;
7. infrastructure beads;
8. one release;
9. commissioning;
10. canaries;
11. the hold-lifted cycles.

## 19. Engineering efficiency and CI/CD timing

**#360, 2026-12-21:**

| Phase | Timing |
|---|---|
| Design | 00:12–00:20 |
| Build 1 | about 00:30–02:03, including about 18 m of local lanes |
| Review round 1 | 02:05–02:11 (data 1.5 m, correspondence 6 m) |
| Fix 1 | 02:14–03:12, including a 44.5 m local lane |
| Re-review | 53 s |
| Fix 2 | 03:16–04:01, including a 21.8 m local lane |
| Re-review | 21 s |
| Hosted CI, final head | 04:02:08–04:19:12 (17 m, queue 0) |
| Merge | 04:20:28 |
| Total | 4 h 08 m |
| Owner wait | 0 |

**#361:**

| Phase | Timing |
|---|---|
| Design | 02:50–02:55, in parallel with #360, read-only |
| Build | 04:25–05:40, including a 23 m local lane |
| Reviews | 05:41–05:50, three in parallel |
| Fix 1 | 05:52–06:18, including a 14 m lane |
| Re-reviews | 06:19–06:25 |
| Fix 2 | 06:41–07:05 (unplaced-record count, legacy-coverage gate, README wording; 5.7 m lane) |
| Hosted CI | final head only, one run; recorded on the bead |
| Merge | safe-merge on the reviewed head; recorded on the bead |
| Owner wait | 0 |

**Where the time went:**

- Implementation and local lanes, not GitHub. Hosted CI plus merge eligibility added about 18–25 min per PR, against
  hours of engineering.
- Phases overlapped: design for Part B ran during Part A's fix rounds, and reviews ran in parallel.

**Avoidable rework:**

1. #360's first fix push started a CI run that the second fix superseded: one wasted run of about 17 min.
2. A 44.5 m local lane in fix 1 duplicated modules that hosted CI runs anyway.
3. Both PRs' first builds missed review-class defects that a narrower pre-review checklist would catch: an earlier
   attempt classified as no prior exchange, an application column standing in for evidence, and a root-skip.

**Accelerations for Milestone 2:**

- a written checklist for every producer (application columns never decide outcomes; every imported table; no
  `skipif`; production config in the tests);
- hold the push until reviews return when the review cycle is shorter than CI;
- cap local lanes to changed modules plus the register checks.

## 20. Remaining operational risks

- **Credential links (`bbl.14`).** Three engaged applicants' one-time credential links expired unopened on
  2026-12-20. Bob reissued them, with the new expiry about 2026-12-21T22:07Z. Inbox placement is unverified. Nothing in
  this milestone addresses it, and an owner's personal nudge remains the quickest fix.
- **Agreements source.** It could hold every subject after commissioning if legacy coverage fails (section 8).
- **Documenso.** The real list shape and token scope are unverified until commissioning.
- **Withdrawal state sets.** `provisioning/mail_holds.py` and `correspondence/lifecycle.py` still use their own sets,
  which differ from the new shared constant. They are recorded, not changed.

## 21. Beads

| Change | Beads |
|---|---|
| Closed | `dy7.9.15` (merged `c16111e`, evidence attached via bd-sync) |
| Opened | `dy7.9.19` (credential-welcome retry), `dy7.9.20` (custody proof, raised to P0), `dy7.9.21` (identity input suppliers) |
| Updated | `dy7.9.6` (design, reviews, production evidence), `dy7.9` (directive), `dy7.9.3` (stale claim returned to open: merged and released, not commissioned) |
| Remaining open in the seven-source epic | `dy7.9.1`, `.4`, `.5`, `.6` (closes on merge with code evidence only; commissioning is separate), `.8`, `.9`, `.10`, `.11`, `.14`, `.16`, `.17`, `.18`, `.19`, `.20`, `.21` |

No commissioning or operational-acceptance bead was closed on a merge.

## 22. Known technical debt

- The supplier backoff code is copied, not shared, between the two suppliers.
- The withdrawal state sets are split.
- The `unknown_attempts` display ignores legacy accepted rows (cosmetic).
- A partial unique index allowing one open attempt per message and series is deferred.
- The 6 s supplier pass deadline is a scale cliff, documented and failing closed.

## 23. Owner decisions genuinely required (by December 23 where marked)

1. **Plan A or plan B for January 15** (`dy7.21.3`, by 12-23). Section 18 now shows plan A as feasible in engineering
   terms. It is gated on items 2–5 and on the canary.
2. **Credentials to create at commissioning** (by 12-23 if plan A): the agreement-service token, the Sent-folder read
   credential, and the identity suppliers' provider and archive access. That includes accepting a token whose
   read-only scope Documenso cannot enforce.
3. **Retention** of capture, pin, input and listing files, and whether address digests stay unkeyed (`dy7.21.1`).
4. **The next release:** the go plus a single-use restore-drill exception, carrying `0014`–`0016` and the retry
   behaviour change.
5. **Commissioning-time live reads** of the provider listing for the canaries.
6. **If the legacy-coverage canary fails:** accept hold-all for the agreements source (every subject held until coverage is fixed), or approve a narrower rule. Ignoring unplaceable records would break the owner's "absence is not proof" rule, so it is not offered.

## 24. Recommended next milestone

**Milestone 2:** custody proof (`dy7.9.20`) and the identity input suppliers (`dy7.9.21`), sequentially.

**Why:** both are on every plan-A path. Without custody, every case past the NDA holds. Without the identity inputs,
the identity source refuses every pass. Neither needs an owner act to build. Membership and mailbox follow, then the
first-generation producer.

## 25. References

- PR #360, merged as `c16111e`, CI run `50725174987`.
- PR #361, merge commit and CI run recorded on bead `dy7.9.6`.
- Beads: `dy7.9.15`, `dy7.9.6`, `dy7.9.19`, `dy7.9.20`, `dy7.9.21`, `dy7.21.*`.
- Runbook 141; AAR 152; spec 016.

## 26. Final acceptance disposition

| Criterion (directive §13) | Disposition | Evidence |
|---|---|---|
| Correspondence retry completed and integrated | PASS | #360, `c16111e`, CI `50725174987`, bead closed |
| Agreements producer implemented through the existing architecture | PASS if this report is in main (it reaches main only through #361's guarded merge); run and commit on the bead | #361 |
| Positive and negative behaviour demonstrated | PASS | Section 11, QA PASS |
| Applicant protections intact | PASS | No change to `qualify` or the publishers' holds; reviews found no weakening |
| Required independent reviews satisfied | Conditional at writing: #361 merges only after every reviewer approves the final head, so presence in main implies PASS; verdicts on the bead | Section 10 |
| Required CI and security checks pass | Conditional at writing: safe-merge refuses unless all required checks pass on the exact head; run id on the bead | Section 12 |
| Authorized protected integration completed | Conditional at writing, as above | safe-merge |
| Main verified against integration evidence | Recorded post-merge on the bead (tree of the merge commit compared with the reviewed head) | Merge commit equals the reviewed head tree |
| Remaining production prerequisites documented | PASS | Section 16 |
| Seven-source matrix current | PASS | Section 17 |
| January 15 forecast from measured evidence | PASS (Estimated) | Section 18 |
| Beads and memory synchronized | PASS | Dolt push after each change |
| AAR committed and indexed | PASS | This file, index row |
| Deployed / commissioned / independently proven in production | NOT RUN (not authorized) | Section 15 |

## Engineering efficiency

- **Pull requests:** two implementation PRs, one at a time in one checkout. This report rides #361, with no
  reporting-only PR.
- **Local checks:** targeted lanes. One lane in #360 was broader than needed (section 19).
- **Review:** three to four independent specialists. Each fix delta was re-read only by the reviewers it concerned.
- **Waste:** one superseded CI run.
- **Outcome measure:** two HIGH false-positive paths and two MEDIUM duplicate or stranding paths were caught before
  merge. No applicant or production effect occurred.
