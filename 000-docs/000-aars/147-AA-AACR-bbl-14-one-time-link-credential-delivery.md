# 147-AA-AACR — One-time link credential delivery (bbl.14) after-action report

> Catalyst v2 creates each new member's company mailbox with a generated password. Until now the welcome email
> carried that password in plain text, which conflicts with the owner's standing rule against emailing a plaintext
> password. On 2026-12-11 the owner decided to keep generating and proving the password the same way but to deliver
> it through a one-time, expiring link whose page shows it once. This report covers the six slices that built that
> delivery, the reviews and CI failures along the way, and the rollout gates that are still open. **Nothing is deployed.**
> As last recorded on 2026-12-10 (not re-read for this report), production emails the password.

- **Lane:** full
- **Epic or milestone:** Stop emailing a generated mailbox password in plaintext: deliver it through a one-time,
  expiring link that shows it once (bead `catalyst-v2-bbl.14`, in progress; child of the live-pipeline epic
  `catalyst-v2-bbl`)
- **Acceptance test:** not recorded as one line on the parent bead (**Unknown**). The working test, from the owner's
  decision of 2026-12-11 and the slice beads: with the link mode selected, a new member's welcome carries a link and never
  the password; the link's page shows the password once and activates the member; an unopened or lost link ends in a staff
  item and a fresh link with a fresh password, never in a stall or a second blind send; no secret reaches a log. Verified in
  synthetic tests only (section 4).
- **GitHub:** pull requests #311, #315, #319, #320, #321 (merged) and #322 (slice 6, this change; its merge SHA is
  recorded on the bead at merge). No umbrella issue is recorded on the bead.
- **Period:** 2026-12-11 → 2026-12-13 (slice 6 awaiting review)
- **Author:** Claude Code implementation session, drafted 2026-12-13 from bead and pull request records
- **Template:** 000-AA-TMPL v1.0.0

## 1. Summary and business value

The owner decision (recorded in `011`, "Owner decision on credential delivery by one-time link, December 11, 2026")
keeps the worker-generated password, set at the mail host and proven by an IMAP login, and changes only its delivery.
A new immutable credential mode, `one_time_link`, seals the password in the series row under a key derived from the custody
wrapping key, emails a one-time expiring link, and shows the password once on the link's page, where a mail scanner's
prefetch spends nothing. The member becomes active when the password is revealed. A link nobody opens, or a reveal whose
response was lost, opens a staff item, and the owner command `provisioning_link_reissue` (which Bob may run for the
stale-link item only, off until enabled) sends a fresh link with a fresh password.

Six slices, one pull request each, built it inert-first: the schema and sealing module (#311), the template key and its gate
(#315), the worker link round (#319), the reveal page and selectable mode (#320), expiry and reissue (#321), and the canary
list, effective-mode reporting and documents (slice 6). **Existing:** the code for all of it is on `main` through #321 and
the slice-6 candidate. **Not existing:** any production use. Wording approval, rehearsal, release, canary, flip and watch are
separate reserved acts (section 9).

## 2. Scope — planned, completed, deferred

| Slice | Bead | Pull request | Head | Merge | Merged (UTC) | Size |
|---|---|---|---|---|---|---|
| 1 mode, columns, trigger, sealing, guard | `bbl.14.1` | #311 | `b0d97d3` | `c667474` | 2026-12-11 12:49 | 17 files, +1903 −62 |
| 2 template key and gate | `bbl.14.2` | #315 | `3662bb9` | `02b1168` | 2026-12-12 06:07 | 6 files, +676 −89 |
| 3 worker link round | `bbl.14.3` | #319 | `2bfc87f` | `4a66747` | 2026-12-13 08:31 | 7 files, +873 −41 |
| 4 reveal page, mode selectable | `bbl.14.4` | #320 | `e170df0` | `8b740e5` | 2026-12-13 10:44 | 28 files, +1476 −95 |
| 5 expiry, health, reissue, Bob entry | `bbl.14.5` | #321 | `16ca7c4` | `c0d6d17` | 2026-12-13 13:49 | 17 files, +1609 −75 |
| 6 canary, reporting, documents | `bbl.14.6` | #322 | pending | pending | pending | see the commit |

Completed as planned: every slice in the owner's plan of 2026-12-11. Slice 6 adds the canary setting
`CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS` (at most three verified recipients; parity profile only; empty by default;
validated in `config/guards.py`; the same custody-key guard as the link mode), one start-up INFO line and a health field that
report the effective credential mode and the canary count (no address), the settings comment block, and the documents
`034` row 39, `039` (2.3.1), `011` (1.7.1, new decision record), `023` (0.2.3, sections 11.5 and 11.8) and `038` (new
section 9). `027` already carried the custody-rotation caveat for link series (added in #311) and was not changed.

Deferred, each with its home: the lost-password reset for an active member (`dy7.11.3`, which the reveal slice now
blocks); retiring the set-your-own redemption route for onboarding (`dy7.11.12`, to be re-scoped now that the link mode
exists); the rollout gates (section 9); enabling Bob's `provisioning_link_reissue` after a census.

## 3. Architecture and tradeoffs

- **Inert first.** Each slice shipped behind a refusal that a later slice lifted: the mode was refused at `open_setup` and in
  the guards until the reveal page existed (#320), so no merge could route a member to a half-built path.
- **One ledger, one worker, no new queue.** The link round is the existing `provision_welcome_password` action; the expiry is
  a `setup_expire` job queued in the same fenced write that arms the link; reissue opens an ordinary series that the worker
  claims and re-guards. The reveal is a web compare-and-set and carries a registered EXEMPT effect
  (`provision_reveal_password`), not a ledger kind.
- **Seal before the host is touched.** The link is minted, the welcome rendered and the password sealed and opened again
  before the mail host is called, so a refusal burns nothing; the result transaction stores the token hash, the ciphertext
  and the expiry together. AES-256-GCM under a key derived (HKDF) from the custody wrapping key, with the series id and the
  token's hash as associated data, and a known-answer test pinning the labels.
- **The database holds the line.** Migration `provisioning/0011` adds the ciphertext and `revealed_at` columns, a widened
  mode CHECK, a "ciphertext only while live" CHECK and a trigger that destroys the ciphertext on every exit from a live link
  series and makes the reveal write-once. Chose a database trigger over an application-only wipe because an expiry, a
  supersede or a stop can each end a series, and one rule in one place cannot be forgotten by a new code path.
- **Delivery history.** `_arm_link` records the welcome as sent when it arms, so an expired, never-opened link looked delivered
  and refused every reissue. Chose a narrow exemption (`credentials.reissuable_link_series`: an unopened expiry, a lost
  reveal recorded by the owner command with an approval reference, a series closed because its password could not be opened)
  over loosening the duplicate-onboarding check, so every other part of the December 6 rule is unchanged.
- **Canary by recipient, not by process.** Chose a parity-profile list of at most three verified recipients over a second
  deployment or a global flip, so one synthetic case can run the real path in production before the flip. The list is
  resolved once, in `credentials.mode_for`, when a series opens and fixed on the row; the owner command's mode check uses the
  recipient's own mode, so a canary member can be recovered under the global password mode. Bob's `provisioning_setup_resume`
  still needs the global link mode.
- **Reporting from the running process.** Lesson of `bbl.8` (verify a setting in the running process): web and worker log one
  line, `credential delivery mode in force: mode=… link_canary_recipients=N process=…`, and system health reports the same two
  facts. Python drops an INFO record with no handler, so `config/settings.py` gives that one logger a stderr handler
  (`LOGGING`, which the project did not set before).
- **Key placement.** The web process holds the custody wrapping key (an acting-CTO decision of 2026-12-13, recorded in the
  `011` decision record); start-up guards refuse the mode and the canary without a valid key; rotation refuses while link series are
  outstanding unless `--supersede-link-series` (`027`).

## 4. Verification evidence

Hosted runs are the gate for each pull request; local counts are as recorded on the beads. Report each separately.

**PASS (hosted).** Final CI on each merged head: #311 run 48783220716, #315 run 48938310382, #319 run 49085779149, #320
run 49098256434, #321 run 49115624953, each with the Image check, and CodeQL where it ran; each merged through `safe-merge`
with the required checks passed on the exact head.

**FAIL (hosted), fixed before merge.** Four CI runs failed (section 5): #311 on `87a379f` (run 48741763872) and `8ca2fd5` (run
48773609043); #320 on `1dc6edc` (run 49094459166) and `30152f1` (run 49096289194). None reached `main`.

**PASS (local, as recorded).**

| Slice | Local result on the bead |
|---|---|
| 1 | 15 affected modules plus the new schema module: 1 failed, 500 passed (the failure pinned the old trigger body, fixed). After fix-ups: `118 passed, 4 warnings in 211.02s` on the new module, rotation, acceptance and selector tests; a wider lane before the last test-only edits had 10 failed, 474 passed (the failures were new tests, fixed). After the CI fix: `296 passed, 34 warnings in 653.00s` (11 modules, including the erasure handoffs before the source role). After the test-order fix: 101 passed |
| 3 | 11 modules `341 passed, 108 warnings in 1289.82s`; after comment-only edits, 53 passed; after review fixes `97 passed, 55 warnings in 843.49s` |
| 4 | 21 modules `666 passed, 154 warnings in 2711.34s`; after a test-only change, 76 passed; after review fixes `159 passed, 29 warnings in 455.06s` |
| 5 | 19 modules 522 passed, 3 failed (2 fixed; 1 the load-sensitive `test_9kg_57`, failing the same way on unmodified main, bead `bbl.20`); then `78 passed, 23 warnings in 569.50s`; after review fixes `137 passed, 26 warnings in 1220.65s` |
| 2 | no local count is recorded on the bead (**Unknown**); hosted CI passed |
| 6 | 15 modules (the new `test_link_canary` with 36 tests, link schema, reissue, welcome and reveal, parity activation, system health, start-up, worker, acceptance, selector, personal-data scan, staff roles, standing backfill, effect registry): `491 passed, 97 warnings in 1572.97s (0:26:12)`. A first attempt at the worker start-up test hung because it ran the real worker command without the role-checked fixture the worker tests use; fixed before this run (section 5). After the last edit to this report: personal-data scan, staff roles, acceptance and selector modules `79 passed in 303.46s (0:05:03)`, and the documents check clean (no Markdown lint findings, every filed document indexed). Review follow-up commit (ASCII-only canary match plus document corrections): canary, acceptance and selector modules `77 passed, 6 warnings in 141.45s (0:02:21)`; the personal-data scan and staff-roles modules passed in the same follow-up lane before a test-only edit (`115 passed, 1 failed` for that lane: the one failure was a wrong assertion in the new test, removed, and the three modules above re-run) |

**Independent reviews** (project specialists, read-only; every approval below is on the bead):

- Slice 1: `catalyst-django-data` and `catalyst-security-privacy`, no blocking findings, then approvals of the fix-up and of the
  cross-app migration edge. Defects found and fixed in the slice: the worker's start-up guard ran before the process declared
  itself a worker (S1, now re-run after `declare_process`); the sealing function did not compute or compare the token hash and
  had no known-answer test (S4); `open_setup` could select a mode nothing served (S6, refused until slice 3); erasure could
  destroy a subject while a sealed password existed (S3, now `CE012 credential_link_outstanding`); custody rotation would
  strand outstanding link series (S5, now refused unless `--supersede-link-series`); the token-hash check on `set_pending`
  needed a link-series exemption, and `revealed_at` needed tying to the completing transition (data review).
- Slice 2: `catalyst-workflow-correspondence` approved; suggestions applied in `86b0add`. Its findings became requirements for
  slice 3 (use the mode-aware template key, build values from the link variables only, validate the link value, render before
  sealing).
- Slice 3: `catalyst-security-privacy` and `catalyst-workflow-correspondence` approved with low findings, fixed in `2bfc87f`. The
  gates it had to meet came from earlier reviews: seal and open-check before the host call, and write `cancelled` (not
  `invited`) when a stop is requested or the request has left `setup_pending` (the closure race). Its review also found the
  expiry dead end (an armed but unrevealed link counted as delivered and could not be reissued), routed to slice 5.
- Slice 4: `catalyst-django-data` approved (rotation lock order, a state guard on the supersede); `catalyst-security-privacy`
  approved with conditions: a real two-connection race test (one 200 with the password, one uniform 404) in place of a
  deterministic stale-lookup test, and the acting-CTO decisions recorded (reveal EXEMPT from the seven-source receipt; web
  holds the custody wrapping key). The acting CTO also confirmed the owner's decision of 2026-12-11 that a lost link or
  reveal is recovered by a fresh link with a fresh password.
- Slice 5: `catalyst-security-privacy` and `catalyst-workflow-correspondence` approved; fixes in `16ca7c4`: actor checks narrowed
  to the command's own actor (`owner_command:provisioning_link_reissue`), a dry run that runs the delivery-history and recipient
  checks and rolls back (so the census never reports a case `--apply` would refuse), a held activation counted in the
  lost-reveal check, and the wording that `--approval-ref` is a recorded label whose control is shell access to the host.
- Slice 6 (PR #322): security APPROVE with two low findings (ASCII-only canary match; dated wording for the production
  state), both applied in `9dd7fda`; independent QA requested corrections to this report and the runbook, applied in `9dd7fda`
  and the following commit, then re-checked.

**NOT RUN / BLOCKED.** No hosted run of slice 6 yet. No rehearsal on the dev-box staging, no browser check against a real mail
client, no production read. The wording draft is not approved.

## 5. Issues and root causes

1. **An unregistered fixture person name failed `test_personal_data_scan`** on #311 (once) and #320 (on two consecutive
   heads). Root cause: a new test chose an invented name at write time; the registered list is checked only by that module,
   which was not in the local lane. Standing rule from this slice on: reuse a registered name and run
   `tests/test_personal_data_scan.py` in the lane.
2. **`test_bbl141_the_sealing_functions_hide_their_locals_from_crash_reports` depended on test order** (run 48773609043).
   Root cause: Django 5.2's `sensitive_variables` sets its marker at the first call, so the assertion held only when an
   earlier test had called the functions. Fixed by calling both first (`fd05e32`).
3. **A migration-order grant loss** (run 48741763872): a `source`-role read test failed after the erasure handoff tests
   reversed and reapplied the graph. Root cause: `workflow/0009`'s reverse revoked the whole `credentialsetup` table from the
   source role, so reverse-and-reapply dropped `provisioning/0011`'s `revealed_at` grant. Fixed first by making 0011 depend on
   0009 (`8ca2fd5`), which coupled their rollback (reversing `workflow/0008` first reverses 0011 and destroys sealed
   passwords); then decoupled in #320 by making 0009's reverse column-scoped, with the coupling recorded on the bead as a gate.
4. **The effect registry did not know the rekeyed rotation function** (same run): the custody rotation's journal writer moved
   to `_rotate_and_verify`. Root cause: a registered function was renamed in the slice without its registration. Fixed
   (`8ca2fd5`).
5. **Expiry dead end** (found by the slice 3 workflow review): `_arm_link` records the welcome as sent at arm time, so an
   armed, unrevealed, expired link looked delivered and reissue refused it. Root cause: the delivery-history guard could not
   tell "sent" from "opened". Fixed by the narrow exemption in slice 5, with a test that runs the expiry through reissue.
6. **A worker start-up test hung locally** (slice 6). Root cause: the worker command was run without `privileged_reset`, so its role-checked connection was refused and the worker loop retried instead of exiting when idle. Fixed by using the fixture `tests/test_worker.py` uses; two local lanes were lost to it (about 30 minutes, on a host under heavy load).
7. **A stale CI run consumed hosted time** on superseded heads (three cancelled runs on #315 and #319): pushes in quick
   succession while an earlier run was still going. Not a defect; see the efficiency section.

## 6. Lessons learned

- A slice that adds a trigger, a column and a grant must run the erasure handoff and source-role modules in its own lane;
  the grant loss only appeared after a reverse-and-reapply of the whole graph. Where it now lives: the regression test
  `test_bbl141_the_source_grant_survives_a_reverse_and_reapply_of_the_workflow_grants` and the column-scoped reverse.
- Security reviews turned "deterministic stale lookup" concurrency tests into real two-connection tests; for any reveal-like
  compare-and-set, write the two-connection test first.
- Gates written on the next slice's bead (for example the slice 1 findings that slice 3 and 4 had to meet) kept the review
  findings owned until a later slice closed them. Closed by a code or document change that the bead notes record, without a
  dedicated test of their own: the slice 1 rotation-supersede gate (M1: record `provisioning_setup_superseded` and open a staff
  item in the same transaction; done in slice 4, the notes do not name a test), L3 and L4 (a migration-reverse assertion and
  an erasure-replay docstring), the reveal path's redaction and no-store gate (14.4; `tests/test_reveal.py` pins the three
  redaction layers, but the notes do not say it was written for this gate) and the journal-registry prose for the welcome
  effect (a documentation gap). Whether each was verified beyond that is **Unknown** where the beads do not say.
- A setting is verified in the running process (`bbl.8`); this slice makes that a start-up line and a health field instead of
  a runbook step.
- Where each lives: `038` section 9 (rollout, abort, rollback), `027` (rotation), `039` slices K and N, `011` (decision),
  `config/guards.py` (`link_canary_problems`, `link_mode_problems`).

## 7. Operational impact, including cost

- **New automations:** none beyond the existing ledger kinds. `setup_expire` is a `provision_setup_sweep` row; reissue is an
  owner command with a Bob allow-list entry that ships disabled (`CATALYST_STANDING_BACKFILL_COMMANDS`).
- **Settings and processes:** `CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS` (empty default; parity profile only) and a
  `LOGGING` entry for one logger. Web gains the custody wrapping key requirement once the mode or the canary is used.
- **Migrations:** `provisioning/0011` (columns, CHECKs, trigger, column grants for the app role and the read-only source
  role) and the seeded empty template key `provisioning_welcome_link` (no wording in the public repository). Reversing 0011
  destroys sealed passwords; the release inventory says so.
- **Cost:** no provider spend added. The link round makes the same mail-host and IMAP calls as the password round.
  Attention: one staff item per unopened link until Bob's reissue is enabled.
- **Recovery objectives:** none changed. A restore that returns a sealed password for a series past its expiry is covered by
  the health alarm `link_expired_still_sealed`; after a restore the expiry job and post-restore supersede run as for other
  series.
- **Production impact, kept separate.** Code: on `main` through #321, slice 6 in review. Merge: as above. Deployment: **none**.
  Activation: **none**; `CATALYST_PROVISIONING_CREDENTIAL_MODE` is still `one_time_password` in production (recorded in the
  `bbl.14` security review of 2026-12-10, not re-read for this report). Operational verification: none.

## 8. Rollback procedure and validation

Undo the activation, not the code: set `CATALYST_PROVISIONING_CREDENTIAL_MODE` back to `one_time_password`, remove any canary
entries and restart (`038` section 9). A link series already open finishes as a link series, so keep the reveal page and the
custody key until `links_outstanding` is 0. Revert the image only at zero live link rows: reversing `provisioning/0011`
destroys sealed passwords and an older image has no reveal page.

**Exercised:** the reverse and reapply of migration 0011 and of the workflow grants run in the test suite
(`test_bbl141_migration_0011_reverses_to_0010_and_returns`, the source-grant test). **Not exercised:** the production flip back,
the abort conditions on a live member, a restore with live link rows. Argued impractical before the canary: they need the
release and the owner's go.

- **Last relevant restore drill:** not part of this change; no drill is claimed (**Unknown** here; see the restore beads).

## 9. Next steps

Gates a to g, in order (the same letters as `038` section 9). Gate a is engineering and completes when the slice 6 pull
request merges; gates b to g are reserved or operational, none done, and each needs its own go.

- **a. Build:** slices 1 to 6 merged. Incomplete until slice 6 merges.
- **b. Owner wording approval** of `provisioning_welcome_link` (`approve_template_version`; class 4). Draft prepared
  privately, not approved.
- **c. Rehearsal** on the dev-box staging with synthetic recipients and the browser check on a phone-sized screen; in the
  production layout, web holds no mail key or egress yet the reveal works, and a restore drill shows no revealable row.
- **d. Release** of the image through the release package, then a 48-hour soak with production still on
  `one_time_password` and its welcomes unchanged.
- **e. Canary** of one synthetic recipient through `CATALYST_PROVISIONING_LINK_MODE_RECIPIENTS`: GET twice, POST once, IMAP
  login with the shown password, second POST refused, ciphertext NULL, activation follows, logs clean.
- **f. Flip:** the parity profile and its digest change and web and worker are recreated (not restarted); the effective mode
  is confirmed in both running processes (start-up line, and `catalyst_health` run inside the live containers).
- **g. Watch** the first ten members (including 5xx and 429 on `/setup/` and held rows); abort on a reveal 5xx or decrypt
  failure, a link round held past the source-wait bound, a secret in a log, a duplicate welcome, or two of the first ten
  unopened at expiry with no working re-send.

Then:

- After a dry-run census, the acting CTO may enable Bob's `provisioning_link_reissue` by name (class 2 enablement).
- Follow-on beads: `dy7.11.3` (active member's lost-password reset, now unblocked by the reveal page), `dy7.11.12` (re-scope the
   retirement of set-your-own redemption for onboarding), `bbl.20` (a flaky test seen once in slice 5).

**Owner decisions needed:** the wording approval, the release, the canary and the flip. The lost-or-unopened-link recovery
(a staff item, then a fresh link with a fresh password sent by an owner command that Bob may run) is the owner's decision of
2026-12-11, confirmed by the acting CTO on 2026-12-13. The acting CTO's own decisions of 2026-12-13 are two: the reveal is
exempt from the seven-source receipt, and web holds the custody wrapping key. Both are recorded in `011` and on `bbl.14.4`.

**Remaining risks.**

- **Rotation race (slice 4 review, pre-existing):** a link series armed after custody rotation's unlocked scan is not
  superseded. The only mitigation is the `027` rule that rotation runs with web and worker stopped and only with no live link
  rows; nothing in code enforces it.
- **A series cancelled because the case left provisioning cannot be reissued, by design:** the case is no longer in
  provisioning, so `provisioning_link_reissue` does not apply; an active member's lost password is the separate reset flow
  (`dy7.11.3`).

## SDLC and CI/CD efficiency

- **Risk and contracts:** security and identity (a sealed credential, a trigger, a public reveal page), models and migrations,
  worker behaviour, start-up guards. Matrix rows of `009` section 5.7: authorization/security/identity, models and
  migrations, cross-component and worker behaviour.
- **Local checks and reasons:** the touched modules plus the erasure, source-role, acceptance, selector and personal-data
  modules, because the failures in section 5 came from modules a narrower lane would have skipped. Local counts and durations
  are in section 4; they ran from 3 to 45 minutes per lane. Slice 6 ran the canary, guard, health, reissue, welcome,
  parity, acceptance, selector, staff-roles and personal-data modules plus the documents check.
- **Reused evidence:** none. Each slice's lane ran on its own tree. Evidence from an earlier head was not reused after a code
  change.
- **Omitted:** the complete suite was never run locally; the hosted full suite is the gate and ran on every head.
- **Hosted CI (workflow wall time, createdAt to updatedAt; not runner job-seconds or billed spend, which are not measured
  here):** 16 CI runs across the five merged pull requests: 9 passed (about 161 minutes), 4 failed (about 73 minutes), 3 were
  cancelled when a newer head superseded them (about 11 minutes); about 245 minutes of workflow time in all, about 17 to 19
  minutes per full run. Failed runs were 25 percent of runs; each was a real failure, none a flake.
- **Cache hit rates, retained artifact bytes, agent usage:** not measured (**Unavailable**).
- **Duplicate or cancelled execution:** the three cancelled runs came from pushing a fix-up before the previous run finished.
  Waiting for the lane to finish locally before pushing would have avoided about 11 minutes of cancelled time, not the failed
  runs, which only the hosted full suite could see (an unregistered fixture name, a test-order dependency, the grant loss).
- **Opportunities and proposals:** include `tests/test_personal_data_scan.py` in any lane that adds a fixture person (done for
  slice 6); no change to a required control is proposed.
