# Catalyst a28: delegated authority tranche for Bob

> Bob is the deterministic coordinator agent that runs Catalyst's routine onboarding operations. On
> 2026-12-10 the owner directed that Bob be "as autonomous as possible", within one authority matrix
> that can deny any delegated action. This report covers the five pull requests merged that day toward
> that goal. The epic remains open.

- **Lane:** lightweight
- **Epic or milestone:** Approved knowledge and delegated agent authority (epic `catalyst-v2-a28`, open)
- **Acceptance test:** the epic's own test is not in the gathered evidence. Each bead's criteria are cited
  below. The `a28.5` criteria read: "Every guarded onboarding effect maps to exactly one ACTIONS entry and
  tier; a test fails on an unmapped system path or a never-consulted entry; actor attribution on each
  receipt is Bob or a named human; no reserved T3 action becomes delegated."
- **GitHub:** #303, #307, #308, #309, #310 (below)
- **Period:** 2026-12-10, 11:00:30Z → 20:42:18Z (merge times)
- **Author:** Claude Code operator session, drafted 2026-12-11 from PR and Bead records
- **Template:** 000-AA-TMPL v1.0.0

## What

| PR | Bead | Merge (short) | Merged (UTC) | Change |
|---|---|---|---|---|
| [#303](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/303) | `a28.5` | `8e79391` | 2026-12-10 11:00 | Bob's five system-run onboarding actions are added to `config/authority.py` as Tier 2 delegated actions (039 slice K): NDA issue, user-agreement issue, countersign, mailbox release and one-time-password delivery. Each service calls `authority.system_permitted` at its effect boundary, and a refusal holds the ledger row. Two dead entries are retired, and `RETIRED_ACTIONS` keeps old deny-list names valid at startup |
| [#307](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/307) | `a28.10` | `bc48d36` | 2026-12-10 14:47 | 039 v2.0.0 is reorganised around the owner's four decision classes: §10 lists class 4, §11 is a dated production profile snapshot, and §12 sets promotion criteria. 011 §5 v1.7.0 names the acting CTO for routine deploy, host configuration, merge and test selection. AGENTS.md and CLAUDE.md pointers were added. Documentation only |
| [#308](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/308) | `a28.3` (slice S1) | `8b98923` | 2026-12-10 17:23 | Adds `correspondence/item_resolver.py`, a delegated resolver for moot staff items. Its `ALLOWED` map of deterministic predicates is disjoint from `RESERVED`, and a test enforces that. It writes through the existing `resolve_item` path, runs in `ReconcileSweep` with a cap of 200 per sweep, and adds 039 v2.1.0 (slice M). Human replies on terminal cases stay open |
| [#309](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/309) | `a28.9` | `6406ee8` | 2026-12-10 19:53 | `workflow/standing_backfill.py` lets Bob run four owner backfill commands from the sweep. Each command must be enabled by name in `CATALYST_STANDING_BACKFILL_COMMANDS`, which is empty by default. The runner uses `skip_locked`, a 2 s `lock_timeout` and per-sweep caps. `registered_actor` refuses forged actors. 039 v2.2.0 adds slice N |
| [#310](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/310) | `a28.16` | `bb19de3` | 2026-12-10 20:42 | The held-row release step (from `bbl.12`, #305) evaluates rows unlocked, then locks with `skip_locked` in ledger order under a 2 s `lock_timeout`, examining at most 200 rows per sweep. The owner's interactive command keeps blocking locks |

**Release and activation status (Existing):** all five are merged on main. None is recorded as deployed.
The `a28.10` production receipt records production serving `cedaaf7` on 2026-12-10, and notes that
`CATALYST_AGENT_DISABLED_ACTIONS` support (#303) was absent from that release. After a release, the new
behaviour is gated as follows:

- **#308:** ships disabled behind `CATALYST_ITEM_RESOLVER_ENABLED`, which must be exactly `true`
  (default `false`; `config/settings.py:796` in the checked-out tree). The PR body predates this switch,
  which the bead records as a security-review fix.
- **#309:** inert until a command is listed by name.
- **#303 and #310:** take effect on release. #303 adds only deny paths.

## Why

The owner's directives were "Bob's controlled operational capabilities" (2026-12-09) and, on 2026-12-10,
item 8 (automate classes 1 to 3) and "as autonomous as possible in regards to bob". Before this tranche:

- the system-run actions sat outside the matrix, so 039 placed them at T3 on paper;
- moot staff items waited for a human only because software was missing;
- the owner backfills needed the owner to run them by hand.

The PRs record these alternatives:

- **Effect-boundary checks over ledger-dispatch checks (#303).** Dispatch sees only opaque kinds, and
  countersign must check under its subject lock.
- **A deterministic allow-list over a model classifier (#308).** It keeps resolution predictable and
  auditable.
- **A per-command positive list over a single switch (#309).** Low-risk commands can be enabled first.
- **Explicit numeric promotion criteria over case-by-case judgment (#307).** Each promotion then rests on
  evidence.

## Verification

Required checks recorded on each PR are identical across all five:

- SUCCESS: "Choose the CI lane", "Build and scan the image", "Markdown lint and doc index check", test
  shards 0/4 to 3/4, and "Runtime checks (Python 3.14.8, PostgreSQL 16.15)".
- SKIPPED: "Attest the image (main only)", by design on pull requests.

A CodeRabbit status also appears: NEUTRAL on #303, #307 and #309, and SUCCESS on #308 and #310. It is
not a gate (009 §2.1 retires CodeRabbit). Each bead records a safe-merge with 9 required checks. Which
nine checks the guard counts is not in the evidence.

| PR | Merged head | Local evidence (as the PR or bead reports it) | Independent review (bead) |
|---|---|---|---|
| #303 | `35774f7` | The PR reports "`771 passed, 1 failed`" on `d455f78`, where the failure was the new scan test, fixed, then "`54 passed`". After merging main it reports "`81 passed in 288.01s`" | Architecture APPROVE; security APPROVE, with policy findings ratified by the acting CTO |
| #307 | `226d83f` (tree equal to merge `bc48d36`) | The PR reports "`116 passed in 400.72s`". markdownlint, the index check and gitleaks are clean | Two review rounds returned BLOCK; the third returned APPROVE |
| #308 | `6bea5d3` (tree equal to merge `8b98923`) | The PR reports "`476 passed in 1312s`" on `7230a10` and "`65 passed`" on `733db60`. The bead reports 270 passed on `6bea5d3` | Security APPROVE after two BLOCKs; architecture APPROVE at `c0192c1` |
| #309 | `be08328` (tree equal to merge `6406ee8`) | The PR reports "`651 passed`" on `6f7bd7c` and "`512 passed in 1617s`" on `d48d029`. The bead reports 271 passed on `be08328` | Security APPROVE after one block round; architecture APPROVE after two (bead close reason) |
| #310 | `f153eb2` (tree equal to merge `bb19de3`) | The PR reports "`302 passed in 1091s`", including the new concurrency tests | Security APPROVE; two low findings filed as `a28.17` |

Not verified in this report: the merged-head SHA for #307 to #310, and tree equality between those heads
and their merge commits. Deployment and operational verification: NOT RUN.

## Rollback

Revert the merge commits in reverse order. None of these PRs adds a migration: the bodies of #303, #308, #309
and #310 record "No migration" or "No migration, settings change or dependency", and #307 is
documentation only. This drafting session could not run `git show --stat`, so that check was not
repeated.

1. `bb19de3` (#310). This restores the blocking-lock release step from #305.
2. `6406ee8` (#309). Alternatively, leave `CATALYST_STANDING_BACKFILL_COMMANDS` empty.
3. `8b98923` (#308). Alternatively, leave `CATALYST_ITEM_RESOLVER_ENABLED` unset or add
   `resolve_delegated_item` to `CATALYST_AGENT_DISABLED_ACTIONS`.
4. `bc48d36` (#307). Documentation only.
5. `8e79391` (#303). Revert this last. `bbl.12` (#305, `0e81601`) releases `outside_authority` holds
   through `authority.system_permitted`, so #305 depends on it.

Stored data does not change on revert, as #303 and #305 record. The rollback path was not exercised.

## Next

Open follow-ups recorded on the beads. Epic `a28` stays open.

- `a28.3`, still in progress:
  - S2, unmatched mail (prerequisite `a28.14`);
  - S3, `agent_withdrawal`;
  - enablement after release: run the resolver census, review the counts, set the switch, restart the
    worker, and record it on the bead.
- `a28.8`: the acknowledge-only tranche of moot predicates (open, P2, blocked by `a28.3`).
- `a28.9` enablement: after a census, settle and retrust first. Offer follows a reviewed `would_offer`
  count. Resume stays inert while the credential mode is under owner review.
- `a28.9`: move the selectors out of `workflow/` (bead filed; its ID is not in the evidence).
- `a28.17`: low findings from the `a28.16` security review.
- `a28.5` follow-ups without bead IDs in the evidence:
  - render `agent:bob:<policy>` in audit and staff views;
  - an AST-based scan test;
  - a shared refusal helper.
- `a28.4` (failed and uncertain action recovery) and `a28.6` (delegated technical retries), sequenced
  after `a28.3` on the `a28.5` bead. Their current state is not in the evidence.
- `nyf.5`: an optional proposal agent, blocked by `a28.3`.
- `bbl.14`: the credential delivery mode for the owner's ruling (in progress; see report 144).

## Required remediation record

| Section | Content |
|---|---|
| Identification | Not a numbered remediation. Beads `a28.5`, `a28.10`, `a28.3`, `a28.9` and `a28.16`; PRs and merges above |
| Findings addressed | Each PR's Why |
| Engineering verification | Above |
| Architecture impact | One authority matrix gains slices K, M and N. Three sweep steps share one lock pattern. Invariants preserved per the PRs: one ledger, one worker, no new scheduler, no inline send |
| Production impact | Merged; not deployed; not activated |
| Remaining risks | Per the PRs: a wrongly true resolver predicate, which the disjointness test, cap, immutable record and switch mitigate; held countersign rows accumulating while denied; process-local refusal memory |
| Governance compliance | Safe-merge recorded on each bead. All five merges rely on the owner's 2026-12-10 direction ("as autonomous as possible in regards to bob") and the acting-CTO delegation of the same date. No per-SHA owner authorization is recorded for them. Classification: Recorded but independently unverified |
| Owner decisions | Credential delivery mode (`bbl.14`); promotions of model-judgment activation levels (READY-and-report under 039 §12) |
| Completion | Partially complete; epic open |

## SDLC and CI/CD efficiency

- **Window and population:** five PRs merged 2026-12-10, 11:00Z to 20:43Z. Sources are the PR records
  and beads.
- **Risk and lanes:** authorization changes (#303, #308, #309) and locking (#310) ran focused PostgreSQL
  lanes locally. #308 records that `select_tests` selected the whole suite because of the 039 edit. #309
  records the hosted full suite as the gate. #303 and #310 name hosted CI as the gate. No local full-suite
  duplication is recorded.
- **Local durations reported by the PRs:** 288 s (#303), 401 s (#307), 1312 s (#308), 1617 s (#309) and
  1091 s (#310). No other local timing was recorded.
- **Review rounds:** the BLOCK rounds before approval were two for #307, two (security) for #308, and one
  (security) plus two (architecture) for #309, per the beads.
- **Reused evidence:** none claimed.
- **Hosted runner job-seconds, workflow wall time, cache hits, billed spend and agent compute:** not
  measured.
- **Cancelled or superseded hosted runs:** none recorded on these beads.
- **Proposed change to required controls:** none.
