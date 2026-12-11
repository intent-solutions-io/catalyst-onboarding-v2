# Catalyst OR03.9: functional continuation

> This continues the OR03 series after report 140. Under the owner's functional directive, Catalyst v2
> must resume the original onboarding work for every applicant once the seven onboarding-history sources
> publish receipts, without replaying history blindly. Between 2026-12-10 00:18Z and 10:43Z, eight pull
> requests merged toward that goal:
>
> - source-evidence waits became bounded;
> - scheduled publication resumes the original row;
> - staff mailbox approval clears through the worker;
> - held address-change replies can be offered confirmation;
> - the PydanticAI boundary is pinned by tests;
> - every history role has a least-privilege unit definition and a commissioning request.

- **Lane:** lightweight
- **Epic or milestone:** OR03 functional directive. Epics: `catalyst-v2-dy7.10` (unattended publisher
  discovery and assembly), `dy7.11` (cover each committing boundary), `dy7.12` (complete Bob's authorized
  coordination), `dy7` (legacy data compatibility) and `nyf` (agent architecture and SDK evaluation).
- **Acceptance tests (bead text):**
  - `dy7.10.1`: "Use original obligation/scope; record limits, ownership and backoff without a second
    product queue."
  - `dy7.10.2`: "Use least-privileged owners, atomic publish, freshness, withdrawal and restart; scheduled
    cycles resume original work without recursive refresh."
  - `dy7.11.8`: criteria 1 to 5 on the bead.
  - `nyf.3`: "Tests fail when: any Agent gains tools or toolsets; Instrumentation, instrument_all or MCP is
    imported or used …; or an Agent is constructed outside the allow-listed site."
- **GitHub:** #295, #297, #298, #299, #300, #301, #302, #304 (below)
- **Period:** 2026-12-10 00:18:26Z → 10:42:57Z (merge times)
- **Author:** Claude Code operator session, drafted 2026-12-11 from PR and Bead records
- **Template:** 000-AA-TMPL v1.0.0

## What

| PR | Bead | Merge (short) | Merged (UTC) | Change |
|---|---|---|---|---|
| [#295](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/295) | `nyf.3` | `af82c67` | 00:18 | Test only. AST and runtime guards on pinned `pydantic-ai-slim` 2.77.0. The build fails on any of these: an `Agent` with tools, toolsets, MCP, capabilities, hooks or instrumentation; first-party use of `Instrumentation`, `instrument_all`, `logfire` or `mcp`; or an `Agent` constructed outside `assessments/agent.py` |
| [#297](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/297) | `dy7.12.6` part A | `2e9e31a` | 03:59 | Owner command `correspondence_offer_address_change`, which calls the existing `address_change.start()` for `sender_mismatch` replies held before slice G. It dry-runs by default, requires `--approval-ref` to apply, never offers twice, and reports named skip codes |
| [#298](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/298) | `dy7.10.1` | `5d710df` | 04:16 | `ledger.source_wait` doubles a HISTORY wait from 600 s to a 3600 s cap, and after 72 h finishes the row HELD with `onboarding_history_wait_exceeded`. The attempt is always refunded. **Migration `workflow/0011_source_waits`** adds two columns, granting SELECT to the source role and column-level UPDATE to the app role. Discover dedupes by original obligation |
| [#299](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/299) | `dy7.10.2` | `cac5143` | 05:15 | An expired receipt now maps to HISTORY and takes the bounded wait. Malformed or forged receipts, and `IMMEDIATE_HOLD`, stay INVALID. A symlink-safe stale sweep runs under the publication `flock` on every assemble. Discover runs as the SELECT-only source login (a drop-in definition, not installed) and fails closed |
| [#300](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/300) | `dy7.11.8` slice 1 | `b74abfc` | 05:43 | `onboarding_guard.problem(..., staff_intent=True)` tolerates only HISTORY for a staff mailbox approval. The worker's `CreateMailbox.run` re-guards at dispatch under its claim. An AST closure test covers every `claim=None` site |
| [#301](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/301) | `dy7.21` | `7bdb598` | 06:48 | Least-privilege systemd drop-ins for the six external sources and `assemble`. `run_role` reports held requests by reason. Adds doc [141](../141-OD-CHNG-commissioning-the-seven-onboarding-history-sources.md), the 10-step commissioning request. Definitions only |
| [#302](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/302) | `dy7.21` | `3c69488` | 10:16 | Doc 141 v0.1.1. Custodian identities are renamed `catalyst-cust-<ext>` to fit the host's 32-character limit, and step 4 adds the checksum-verified CPython 3.14.10 install |
| [#304](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/304) | `dy7.11.8` slices 2–3 | `7a1f39f` | 10:42 | `provision_checklist_create` is EXEMPT only for the case's own strictly approved request, with the member, prior-mailbox, identity, ambiguity and hold checks kept. `reissue_agreement` and `resolve_integrity` refuse by name (`reissue_history_clearance_unavailable`) when the guard answers HISTORY |

**Release and activation status (Existing):** all eight are merged on main. No application release
containing them is recorded. The `a28.10` receipt records production serving `cedaaf7` on 2026-12-10.
Migration `workflow/0011` is listed for the release inventory (`9kg.111`) and must run after the source
role exists.

**Host commissioning (recorded on `dy7.21`):** the host operator ran doc 141 steps 1 to 5 on 2026-12-10.

- **First attempt:** stopped at step 1, because `useradd` refused a 33-character name. It was rolled back
  to the preflight state, and steps 2 to 5 did not run.
- **Re-run on v0.1.1:** steps 1 to 5 PASS. That covered identities, the read-only database role,
  secrets, units with the timer disabled and inactive, and monitoring verification.
- **What stayed off:** the timer was never enabled, no publisher was started, and the serving stack was
  not touched.
- **Blocking finding for step 10:** the installed health report predates the onboarding block, so the
  repository version must be installed first.
- **Not yet run:** steps 6 to 10.

## Why

- **#298 and #299.** Before them, a HISTORY wait requeued every 600 s forever, and one duplicate scope
  refused the whole discovery batch. An expired receipt ended HELD as INVALID, which broke "resume
  original work".
  - *Chose* counters on the original row over a new kind or table, because a new kind would be a second
    queue.
  - *Chose* HELD at the limit over FAILED (redelivery) or DONE (a false "no prior onboarding").
  - *Chose* expired → wait, because aging is a freshness event, not evidence of a problem.
- **#300 and #304.** Staff sites passed `claim=None`, so no receipt could ever match them and they were
  held in practice. This defeated PRD 002 §7 REQ-013 and REQ-014.
  - *Chose* the worker re-guard over a staff-specific discovery path.
  - *Chose* a named refusal over a silent hold for reissue.
  - The slice 2 exemption is an acting-CTO decision under the owner's 2026-12-10 delegation, conditional
    on security review, which approved.
- **#297.** `start()` ran only at collection time, and a production census found a held real answer.
  *Chose* an owner-run command over an automatic sweep, because a sweep would replay history.
- **#295.** 2.77.0 ships tools, MCP and Instrumentation, and Instrumentation records message content by
  default. *Chose* AST plus runtime checks over grep.
- **#301 and #302.** README requires one unit definition per role. *Chose* per-role drop-ins, because
  separate users, filesystem views and secrets are only enforceable per unit.

## Verification

Required checks recorded on each PR are identical across all eight:

- SUCCESS: "Choose the CI lane", "Build and scan the image", "Markdown lint and doc index check", test
  shards 0/4 to 3/4, and "Runtime checks (Python 3.14.8, PostgreSQL 16.15)".
- SKIPPED: "Attest the image (main only)".

A CodeRabbit status is SUCCESS on #299, #301 and #302, and NEUTRAL on the rest. It is not a gate
(009 §2.1).

| PR | Merged head | Local evidence (as the PR or bead reports it) | Independent review (bead) |
|---|---|---|---|
| #295 | `cf47836` (owner bounded delegation; authorized `11189c6`) | The PR reports 191 passed on `f036192`. The bead reports 207 passed | Assessment-boundary review BLOCK on seven bypasses, closed; re-review APPROVE |
| #297 | `1e2d7b4` (owner-delegated) | The PR reports 109 passed. The bead reports 116 passed on `8c94860` | Correspondence APPROVE-WITH-NOTES, then APPROVE |
| #298 | `e98a284` (owner-delegated; changed-lines hash unchanged from authorized `acb07ad`) | The PR reports 167 passed. The bead reports 284 passed on `acb07ad`. "Full suite passed on c449787 hosted" | Ledger APPROVE; data APPROVE-WITH-NOTES; delta review APPROVE |
| #299 | `c6468a4` (owner-authorized) | The PR reports 323, 113 and 241 passed on successive heads. The bead reports 117 after the CI-lane fix | Security APPROVE; workflow APPROVE |
| #300 | `9ee307b` (owner-authorized) | The PR reports "`249 passed, 96 warnings`". The bead reports 184 passed after merging main | Security APPROVE; workflow APPROVE after two fix rounds |
| #301 | `1289ce4` | The PR reports "`205 passed in 225.47s`". `systemd-analyze verify` on all nine role instances shows no unit errors | Security BLOCK (seven findings), fixed in `1289ce4`; re-review APPROVE |
| #302 | `941f5fe` (tree equal to merge `3c69488`) | The PR reports `scripts/check-docs.sh` passing and every identity under 32 characters | None recorded |
| #304 | `3ce3383` | The PR reports `367 passed` (builder) and "`151 passed in 441.85s`" | Security APPROVE after the M1 and L1–L4 fixes |

The beads record a safe-merge with 9 required checks for #295 and #297 to #301, and for #304. The guard
result for #302 is not in the evidence (**Unknown**). Deployment, activation and operational verification
for the application changes: NOT RUN. The host steps 1 to 5 above are separate host evidence on
`dy7.21`.

## Rollback

Revert the merge commits in reverse merge order. This drafting session could not run `git show --stat`,
so the migration check rests on the PR bodies and on `workflow/migrations/0011_source_waits.py` being
present in the tree.

1. `7a1f39f` (#304), then `3c69488` (#302) and `7bdb598` (#301). These are definitions and documents.
   Host steps already executed are undone through doc 141's per-step rollback, not by a revert.
2. `b74abfc` (#300) and `cac5143` (#299).
3. `5d710df` (#298), **which carries migration `workflow/0011`**. Report 144's #305 and later work use
   `source_wait`, so revert those first. The migration only adds nullable or defaulted columns and
   grants. If it was ever applied to a database, migrate back to `workflow 0010` before deploying the
   revert. No production application of 0011 is recorded.
4. `2e9e31a` (#297) and `af82c67` (#295, tests only).

The rollback path was not exercised.

## Next

- `dy7.21`, in progress:
  - doc 141 steps 6 to 10 (step 10 first needs the repository health report installed);
  - capture the `bbl.8` host tooling in the host-request document;
  - non-blocking #301 review proposals: split a missing pins directory from a missing pin file, move the
    `revocation` config check, an allow-list filesystem view for `assemble`, and a drop-in key allow-list
    test.
- `dy7.12.6` part B: re-request oversize replies. This needs a new message kind, a migration and
  owner-approved wording.
- `dy7.10.3`: bound the countersign mid-dispatch requeue.
- `dy7.11.16`: let custodians attest retired agreement instances, then remove the named refusal.
- Unblocked by `dy7.11.8`:
  - `dy7.11.9` (reissue under a scoped clearance);
  - `dy7.11.10` (qualify staff approval and checklist paths);
  - `dy7.11.13` (membership and mailbox custodian contract).
- Unblocked by `dy7.10.2`:
  - `dy7.13.1` (in progress);
  - `dy7.14.1`;
  - `dy7.15.1`.
- `dy7.20.1`: present the exact functional acceptance candidate.
- `9kg.111`: release inventory and host commissioning.
- `bbl.11`: logging configuration.
- `nyf.4` to `nyf.6`: PydanticAI alignment follow-ups.

## Required remediation record

| Section | Content |
|---|---|
| Identification | OR03 functional continuation. Beads `nyf.3`, `dy7.12.6`, `dy7.10.1`, `dy7.10.2`, `dy7.11.8` and `dy7.21`; PRs and merges above |
| Findings addressed | Under Why |
| Engineering verification | Above |
| Architecture impact | Bounded waits live on the one ledger row, so there is no second queue. Discover runs as the source role. Staff approval is re-guarded by the worker. The exempt set grows by one scoped effect. Per-role unit isolation |
| Production impact | Code merged, not released. Host commissioning steps 1 to 5 ran with the timer disabled. Not activated |
| Remaining risks | Per the PRs: an expired receipt can wait up to 72 h; a persistent discover database error aborts the pass (fail-closed); static unit checks cannot prove the host's systemd and seccomp accept the locked Python (doc 141 steps 7 and 9(b)); auto-approved checklist requests qualify for the exemption |
| Governance compliance | Owner exact-SHA authorization (#299, #300) and the owner's bounded delegation (#295, #297, #298) are recorded on the beads. #301, #302 and #304 rely on the 2026-12-10 acting-CTO delegation. Classification: Recorded but independently unverified. Worktree concurrency exceptions are recorded on `dy7.10.1`, `dy7.21` and `a28.5` |
| Owner decisions | Release go; host steps 6 to 10; part B wording |
| Completion | Partially complete; `dy7.12.6` and `dy7.21` open |

## SDLC and CI/CD efficiency

- **Window and population:** eight PRs merged 2026-12-10 00:18Z to 10:43Z. Sources are the PR records and
  beads.
- **Lanes:** focused PostgreSQL lanes ran locally. `select_tests` mapped #297 to #300 to the whole suite
  (settings or `workflow/` changes), so the hosted full suite was the gate.
- **Hosted failures and re-runs recorded on the beads:**
  - **#298 at `c002ada`:** three shards failed in `test_fetcher_role`, because the new counter reset
    needed an UPDATE grant the fetcher role lacks. The local lane missed this module. The fix was
    `acb07ad`.
  - **#299 at `e2b6169`:** one shard failed on unclassified-document-reader enforcement.
  - **#300 at `6af8f42` and `531d0cc`:** red on the `bbl.13` flake (report 144).
- **Stacking cost:** #299's hosted full suite could not start until #298 merged and #299 was retargeted,
  because `ci.yml` runs only for PRs into main.
- **Local durations reported:** 441.85 s (#304) and 225.47 s (#301). Others not recorded.
- **Reused evidence:** the #295, #297 and #298 merges reused owner authorization across conflict-free
  main merges, verified by range-diff or changed-lines hash. Hosted checks re-ran on each merged head.
- **Runner job-seconds, wall time, cache hits, billed spend and agent compute:** not measured.
- **Remaining opportunity (proposed, no bead):** add `test_fetcher_role` to the local selection for
  ledger `finish()` changes.
