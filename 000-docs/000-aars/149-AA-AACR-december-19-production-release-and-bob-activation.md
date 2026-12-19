# 149-AA-AACR — December 19 production release of main and Bob's activation

> Catalyst v2 is the Django system that takes a practitioner from application to an active Intent Solutions member
> with signed agreements and a company mailbox. Until this release, production ran `cedaaf7` (2026-12-04), 106
> commits and 10 migrations behind main. This report records the release of main to production on 2026-12-19
> (`78b3cf5`), the configuration that followed it and the first operational work Bob did under the new switches.
> It is written for an independent engineer who has no access to the conversation history. Report 148 is the
> preceding checkpoint.

- **Lane:** full
- **Milestone:** next production release of main (bead `catalyst-v2-9kg.111`) and Bob's activation
  (`catalyst-v2-9kg.115`)
- **Acceptance test:** a reviewer can tell from this report what production now runs, how it got there, which
  attempts failed and why, what Bob now does, what is still off and why, and which actions only the owner can take.
- **GitHub:** #343 (V2-records mode and the 72-hour wait removal), #344 (noexec `/run`), #345 (socket volume);
  this report's PR (docs lane)
- **Period:** 2026-12-18 → evidence cutoff 2026-12-19T07:30Z
- **Author:** engineering agent (Claude Code session, acting-CTO delegation of 2026-12-10)
- **Template:** 000-AA-TMPL v1.0.0

Evidence classes: **Observed** (read live on the production host, named settings and aggregate counts only),
**Repository** (code or documents at `78b3cf5`), **Recorded** (from a Bead or decision record), **Unknown**.

## Executive summary

- **Production serves `78b3cf5`** (image `sha256:779b386514e9…920ea6`), with 0 pending migrations, since
  2026-12-19T06:46:42Z. It was deployed by the guarded rollout (deploy `20261219T064108Z-78b3cf5-v2rec3`) after
  four unsuccessful attempts that changed nothing. The serving check then refused, the guard stopped the application
  services, and the release was recovered forward at 06:50:53Z. *Observed.*
- **The temporary V2-records mode is in force** until 2027-01-15 in the running web and worker processes. The
  72-hour history wait is gone. *Observed.*
- **Bob does real work.** In the first sweep after the switches were enabled, Bob resolved 48 staff items (45 by
  the resolver, 2 by the backfills, 1 by the coordinator), resumed
  2 stalled credential setups and re-owned 12 replies. Open staff items fell from about 105 to 72. *Observed.*
- **Applicants moved.** After the deploy, one V2-native applicant's held mailbox release completed and the mailbox
  was created and verified, and one case went through issuing, signing, countersigning and storing an agreement.
  *Observed.*
- **The one-time link welcome is not yet live.** Its wording is loaded as a draft (template version 73) and waits for
  the owner's approval. Until then, 3 credential rounds were cancelled before any provider call and no password was
  emailed. *Observed.*
- **Downtime:** about 4–5 minutes on the first attempt and at most 10 minutes on the successful one.

## 1. Intent

The owner's decisions of 2026-12-18 and 2026-12-19:

- `owner-2026-12-18-catalyst-temporary-v2-history-mode`;
- `owner-2026-12-18-catalyst-remove-72h-history-wait`;
- the production go `owner-2026-12-18-catalyst-9dfd47b-production-go`, superseded for this commit by the
  2026-12-19 priority directive;
- `owner-2026-12-19-catalyst-78b3cf5-restore-drill-exception`.

Together they asked for:

- main released to production with a fresh protected backup, verified recovery material, migration safety and
  health verification;
- the time-limited V2-records mode, the one-time link credential mode, the agreement-writer enrolment and Builder 8;
- every qualified routine capability of Bob turned on, with the backlog worked rather than reported.

Recovery commissioning (journal shipping, independent recovery, the restore drill) stays deferred to 2027-01-15
under `owner-2026-12-18-catalyst-production-first`.

## 2. What was deployed

| Item | Value | Class |
|---|---|---|
| Commit | `78b3cf559bc97849e2216b092b8a6a10f352bde0` (PR #345) | Observed (serving receipt) |
| Image | `sha256:779b386514e989c4f3a32b38a8b8a6516a98785adbbfac89e1355bc5f056594d` | Observed (pointer and running containers) |
| Deploy | `20261219T064108Z-78b3cf5-v2rec3`; manifest `d0107b46…b9a2`; configuration inputs `5a64eac4…2c4c` | Observed |
| Migrations | 10 applied (accounts 0008; correspondence 0031–0032; erasure 0010–0011; provisioning 0011–0012; workflow 0009–0011); 0 pending | Observed |
| Pre-deploy backup | taken by the guarded rollout before migration and recorded in the operation's state directory | Observed |
| Recovery material | latest off-host ciphertext stream-decrypted with an enrolled recipient key: 242 entries, digest matches its receipt | Observed (2026-12-19T02:2xZ) |
| Parity profile | `499ea1a1c02c` → `c8ac70f3d688`: six keys changed (history mode, its expiry and reference, credential mode `one_time_link`, agreement tenant and writer digests) | Observed |
| Builder 8 | model-use approval record 35 for assessment on MiniMax-M3, terms digest `6eab2584…2d61`; the diff from record 30 was exactly `builder.version` 5 → 8 plus 8 added fields, under `owner-2026-12-16-catalyst-release` | Observed |

## 3. Chronology (UTC, 2026-12-19)

| Time | Event |
|---|---|
| 02:23 | Attempt 1 (`9dfd47b`) stops at preflight with exit 126. The guard's private copy lives under `/run`, which is mounted `noexec` on the host. No service change. Fixed in #344 (`f547081`). |
| 03:31 | Attempt 2 (`f547081`) is refused at preflight on two counts. (a) The approved activation set did not match the live configuration. (b) A named volume at `/run/catalyst`, the web socket shared by web and the proxy, sits above the receipt directory. No service change. Fixed in #345 (`78b3cf5`). The evidence was re-staged to approve the live values, including the mail takeover. |
| ~04:12–04:17 | Attempt 3 (`78b3cf5`) passes preflight, fences (stops web, worker, fetcher and egress), then refuses at the fenced stage: `uncertain_effects_differ_from_the_accepted_reconciliation`. One old effect-journal erasure intent has no completion. No migration; the pointer is unchanged. The same four containers were restarted on the previous image at about 04:17. **About 4–5 minutes of downtime.** |
| ~04:2x | Attempt 4 is refused at preflight with `restore_drill_exception_already_used`. Attempt 3 consumed the single-use exception although it changed nothing. Reusing that deploy id would have needed a change to the private wrapper, which auto mode refused as weakening oversight. The owner issued a replacement exception. |
| 06:41–06:46 | Attempt 5 (`78b3cf5`), after read-only prechecks with the new image (§4): preflight, fenced, migrated and before-start pass. Deploy starts 06:45:57; promoted 06:46:42. |
| ~06:49 | The serving check refuses with `health_anomaly_not_on_the_allow_list`. The new image added a health code, `replies.unowned_human_reply`, which was not on the allow-list. The guard stops the application services; the run ends 06:49:55. |
| 06:50:53 | Forward recovery: the schema was migrated and the pointer named the approved image, so the four application services were started on that image. Request-access answers 200. **Downtime at most 10 minutes**: the fence time was not captured, so this is bounded by the stage start at 06:41 and the restart. |
| 06:5x | Profile `c8ac70f3d688` installed; web and worker recreated. |
| ~06:57 | The held native mailbox release is released (dry run, then apply) and completes. |
| ~07:00 | Link welcome loaded as a draft; Builder 8 recorded; Bob's two switches enabled. |
| 07:06 | First coordinator sweep with the switches on (§6). |

## 4. Verification

**Read-only prechecks before attempt 5, all run with the new image against the live database:**

- `migrate --plan` listed the 10 expected migrations.
- The new credential constraints are looser than the old ones for every existing row.
- The two role-contract items still false are granted by the pending migrations themselves.
- The roles, custody and effects readbacks matched the evidence.

**After the release** (named-setting readback in the running web and worker; `catalyst_health`):

| Check | Result |
|---|---|
| Serving commit and image | `78b3cf5`, `779b3865…`; 0 pending migrations |
| Services | web, worker, fetcher and egress running on the target image; egress healthy; worker heartbeat 0 s; collector clean |
| Settings | history mode `v2_records` until 2027-01-15 with its reference; credential mode `one_time_link`; reply interpretation 1; agent correspondence 2; assessment 1; routine advance 2; countersign `automatic`; release `automatic`; intake `open`; mail takeover `first-generation-poll-stopped`; held-wait escalation 3600 s; agreement tenant and writer digests present |
| History mode health | `in_force` true, 27 days remaining, no anomaly |
| 72-hour hold | gone: one held row remained; it was released and completed |
| Withdrawn and closed protection | 28 ended cases, 0 queued, running or held ledger rows (subjects matched on `public_ref`, 300 of 300) |
| Effects since the fence | no guarded completion, no failure, no outbound mail, credential, provisioning or envelope row |
| Plaintext fallback | none: the 3 link rounds stopped with `no_approved_link_welcome_template` before any provider call; the only outbound mail in that hour was one agreement link |
| Uncertain sends | 0 |

**Not yet verified:**

- the controlled production link check: scanner-safe GET, one-time POST, mailbox login, refusal of a second
  reveal, state transition and clean logs. It needs the approved template.
- gate g, watching the first ten members.

## 5. Failed attempts and root causes

1. **`noexec /run`.** The rollout executed programs inside its private copy directly, and the production host mounts
   `/run` `noexec`. Rehearsals ran on a host without that mount. *Fix:* #344 runs every program through `bash`, with
   a test that nothing in the private copy is executed directly.
2. **Topology assumption in the publication check.** The fail-closed check refused any mount above the receipt
   directory. Production has a named socket volume there. *Fix:* #345 accepts a named volume strictly above the
   directory, provided the readback in web finds the directory absent. Bind mounts above it and any mount at or below
   it are still refused.
3. **Fence judged against live configuration.** Activations are judged at preflight, fence and before-start against
   the live configuration, while a profile change arrives only with the candidate configuration. The evidence
   therefore had to approve the live values, and the profile change was applied after serving.
4. **A historical effect stopped the whole release after services were down.** The open erasure intent (bead
   `9kg.117`) was readable at any time, but the check that reads it runs only after the fence.
5. **The single-use exception was consumed by an attempt that changed nothing**, and the retry path is tied to the
   deploy id.
6. **A new health code in the target image was not on the allow-list.** The allow-list is built from the
   *previous* image's health, so a code the target introduces can only appear after promotion. Here the guard
   stopped a working release.

Items 3–6 are recorded for the release-path audit (bead `catalyst-v2-0es.1`). None is a safety-check weakness to
remove; each is a check placed or scoped where it cannot help.

## 6. Bob: activation levels and work done

| Capability | Before | After | Mode | Evidence |
|---|---|---|---|---|
| Moot-item resolver (039 slice M) | off | **on** | execute | census on the worker `enabled`; sweep 07:06: 45 `staff_item_resolved` (`collector_stale` moot) |
| Standing backfills (039 slice N), all five commands | none | **all five** | execute | census `enabled`; sweep: 2 `provisioning_setup_resumed`, 2 items resolved |
| Coordinator (reconcile, re-own, held release) | on | on | execute | sweep: 12 `reply_review_reopened`, 1 item resolved; held release completed |
| Agent correspondence | 2 | 2 | execute | unchanged; §12 conformance check pending (`9kg.121`) |
| Routine advance | 2 | 2 | execute | unchanged; §12 conformance check pending (`9kg.121`) |
| Countersign, mailbox release | automatic | automatic | execute | one countersign done after deploy |
| Assessment | 1 | 1 | advise | stays advisory by policy; Builder 8 recorded |
| Reply interpretation | 1 | 1 | advise | **not READY** for level 2: 45 attempts, 21 completed (< 50); 19 invalid outputs after repair, 3 timeouts (`9kg.120`) |
| Community grants | off | off | — | no Discord credentials, adapter, identity key or release evidence configured |
| Hold notice | off | off | — | `hold_notice` wording v2 is a draft; the owner approves it, then the switch is set |
| One-time link welcome | — | mode on; template pending | hold | draft version 73 awaits owner approval |

Open staff items after the sweep: 72.

| Reason | Count |
|---|---|
| `escalate_unanswered` | 24 |
| `reply_needs_review` | 19 |
| `unmatched_known_applicant` | 9 |
| `sender_mismatch`, `agreement_declined`, `collector_stale`, `provisioning_setup_needs_staff` | 3 each |
| Other single items | 8 |

The reply items wait for a person, or for reply interpretation level 2. Both stay within the authority matrix.

## 7. Recovery posture and accepted risk

- **In place:** the pre-deploy backup, verified recovery material and an executable forward and backward path. The
  previous compose files are kept beside the stack: `compose.yaml.before-9kg111` and `compose.yaml.before-9kg115`.
  The previous image is still loaded.
- **Not in place, and accepted by the owner until 2027-01-15:** effect journal shipping (health still reports
  `effect_journal_never_shipped`), independent recovery verification and a production restore drill.
- **A downgrade is not a plain image swap** after the 10 migrations. Recovery from this point is forward.

## 8. Outstanding exceptions and owner actions

Owner-only actions are collected in one escalation:

- approve the link welcome (version 73);
- send new links for the 3 cancelled credential rounds;
- approve the hold-notice wording;
- one member's admin approval in the external organization;
- community credentials if wanted.

Tracked engineering items:

| Bead | Item |
|---|---|
| `9kg.117` | Finish the open erasure intent with case authority. Accepted as one uncertain effect for this release only; not marked complete. |
| `9kg.118` | Bob reopens rounds cancelled only for a missing template. |
| `9kg.119` | A quoted first-generation plaintext welcome password is stored in inbound reply text. Redact it and confirm rotation. |
| `9kg.120` | Reply interpretation invalid-output rate. |
| `9kg.121` | §12 conformance checks for agent correspondence and routine advance. |
| `9kg.113` | Staging check drift. |
| `dy7.9.1–7` | The six exporters. Needed before the mode expires on 2027-01-15, together with `dy7.21` commissioning. |

## 9. Next milestones

1. Owner approves template 73; then a controlled production link check, the 3 reissues and gate g (first ten
   members).
2. The six exporters and commissioning, before the V2-records mode expires on 2027-01-15.
3. Recovery commissioning by 2027-01-15.
4. Reply interpretation level 2 path (`9kg.120`, then the §12 record).
5. The release-path audit and measured baselines (`0es`).

## 10. Lessons

- A check that can run while production is up must run before the fence. Attempts 3 and 5 each found something a
  read-only pass could have found earlier.
- A single-use exception should be consumed by a deployment that changes production, not by an attempt.
- An allow-list derived from the previous image cannot cover the next image's new health codes. Either judge new
  codes separately or stage the allow-list from the target image's health definitions.
- Recovery forward on an approved, migrated release was faster and safer than any rollback would have been.

## 11. Engineering efficiency

- **Pull requests:** three code PRs in the period, each after a production finding, plus this report.
- **Local checks:** the rollout drill (159 rehearsals) and the rollout and register tests (226) ran for the
  release-tooling fixes.
- **No full local suite:** the hosted CI covered the full suite, so it was not run locally.
- **Cost:** five production attempts for one release. That is the measure the `0es` audit should bring to one.
