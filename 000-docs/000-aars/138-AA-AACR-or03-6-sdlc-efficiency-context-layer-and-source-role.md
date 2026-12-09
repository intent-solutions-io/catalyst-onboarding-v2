# Catalyst OR03.6: SDLC efficiency, context layer and the read-only source role

## Scope and principals

This report records the December 9 work that followed PR #284. A Claude Code operator session was the integration lead. It delegated bounded builds and reviews to specialist subagents, then verified their results itself.

| Principal | What it did |
|---|---|
| Owner | Authorized the merge of `21b3af8` (#284). Issued the standing SDLC directive and three context-layer directives. Gave explicit consent to Bob's Big Brain auto-capture, and an explicit yes to a scoped brain member token. |
| Claude Code operator session | Integration, verification, publication, and every Bead and register record. |
| Builder subagents | The CI lanes (#286), the source role (`dy7.9.2`), and the knowledge entries (#287). |
| Review subagents | Independent security reviews of the CI lanes and of the source role, a QA review of the knowledge entries, a build-versus-reuse comparison, and the Brain capability inventory. |

The session made no production deployment, provider configuration, DNS, proxy or Catalyst secret change. This report contains no applicant data.

## Integrations

| PR | What | State |
|---|---|---|
| #284 | Continuation evidence for in-progress applicants (`dy7.11.1`) | Merged at `51f1fa5` under owner authorization of `21b3af8`. Main CI ran 3,188 tests once each, and all 341 acceptance groups passed. |
| #285 | Changelog for #205 to #284 | Merged at `4c83a8d`. |
| #286 | CI lane selection (`6dt.32.1`, `6dt.32.3`) | Merged at `41d37e8` through `safe-merge`, with nine required checks on head `8e4c365`. |
| #287 | Owner-decided knowledge entries (`dy7.12.4`) | Published at `ffbb32c`. Merges through `safe-merge` when green. |
| This PR | Read-only Django source role (`dy7.9.2`) and this report | Candidate |

## SDLC and CI efficiency

The measured baseline covered 60 hosted runs:

- Main re-ran the full four-shard suite on trees its PR had already tested. That was about 50% of CI runner-minutes.
- Documentation-only PRs ran the full suite, about 27%.
- Pytest takes about 93% of shard time.

These measurements are recorded on `6dt.32.1`, `6dt.32.2` and `6dt.32.3`.

PR #286 adds a lane classifier that falls back to the full suite in every unknown case:

- **Docs lane.** For PRs that change only allow-listed Markdown, it runs the four modules that read documents. It runs only when the parent is green on main's own push run, and only when every reader of documents in the tree has been reviewed.
- **Reuse lane.** A push to main reuses the PR's full-suite result only when the trees match exactly. The source run must be bound to the merged PR through GitHub's own records, not the receipt's claims.

The independent security review found no blocking issue, and every finding was fixed before publication:

| Finding | Severity | Fix |
|---|---|---|
| Reuse trusted the receipt's own claims, so a run against another base could be selected (H1) | High | The run is bound to the merged PR, base `main`, and the head SHA, branch and repository. The tested commit's tree and parents are checked through the API. `pull_request` triggers only for base `main`. |
| The release-gate wording overstated what green means, and the document-reader guard was a top-level regex (M1) | Medium | The wording is corrected, and the guard scans every tracked Python and shell file. It is still a text match, which is accepted because a new reader is a code change and takes the full lane. |
| "Parent is green" accepted check runs posted by PRs (M2) | Medium | Only the parent's main-push run counts. |
| Workflow edits depend on human review (M3) | Medium | Documented in 009. |
| The checkout token persisted on disk (L1) | Low | `persist-credentials: false` on every checkout. |
| Main could fall into the docs lane (L2) | Low | Main is reuse-or-full only. |
| Binding used `pull_requests[]`, which GitHub empties once a PR merges (N1) | Medium | Checked live on run 48231835673, whose list was empty after the merge. Binding now uses the run's own head. |
| The runtime job accepted the docs lane on push (N2) | Low | Accepted only on `pull_request`. |

The owner's standing SDLC directive was also added to the estate-level agent instructions: continuous execution, proportionate local verification, and no local full-suite duplication of the hosted run.

## Read-only source role (`dy7.9.2`)

The `django_history` observer now runs only as `catalyst_source`, a login that is SELECT-only, NOINHERIT and read-only by default. The `django_history` command refuses to run under any other login, and the source login is refused if it is a member of any role. Web, worker and post-restore processes refuse the source role. The source process is always denied the custody key, the CRM token, the mail password, webhook secrets and provider tokens. Workflow migration 0009 fails closed when the role is missing. Deploy order: create the source password secret, provision the roles, migrate, then point the observer unit at the source login.

The first build granted SELECT on whole tables. The security review rated that High, because it would have exposed submitted answers, inbound text, legacy payloads and assessment output to a leaked observer password. The grants are now column-level on all 37 tables, derived from the observer's traced queries. Eight estate tests replay the outcome suites under those grants and fail on any privilege denial. Columns the observer genuinely reads, such as approved-message bodies for hashing, are justified in the migration docstring.

## Knowledge entries (`dy7.12.4`)

PR #287 adds three established entries and one proposal:

- Liability and indemnity sections stay as written.
- The company sets no exam deadline.
- Members may share their own Credly certificate on LinkedIn and are welcome to mention Intent Solutions, with no approval step.
- The proposal covers uploading agreements to AI tools. It is never served.

QA found that the first badge wording did not match the recorded decision. The owner then clarified the decision: members may name the company without asking. The entry and its pinned test follow that clarification. Tests now pin key phrases, forbid digits in the deadline answer and private paths in any entry, and prove that a proposal cannot be frozen as an answer. The entries are not yet sent automatically, because no exact-question binding was added.

## Finding raised to P0 (`dy7.11.2`)

On main, the guard's problem check ends in an independent disposition for every gated effect. Several gated effects are never discovered:

- Receipts, withdrawal and identity confirmations.
- Staff messages.
- Assessment, evidence collection, routine advance and coordinator actions.
- Invitation and adoption.

As merged, main would stall new applicants before admission and block withdrawals. Report 137 understated this. The acting-CTO dispositions are recorded on the Bead, and implementation follows this PR because both changes touch the cycle command.

## Context layer and Bob's Big Brain

The owner approved a codebase-intelligence initiative (`6dt.32.4`) and then extended it three times: it must be self-updating, it must be self-improving, and it must reuse Bob's Big Brain as the institutional layer. The Bead carries the requirements. Its five children are:

- the code map and query CLI;
- lifecycle refresh;
- governed lesson capture;
- per-app context;
- the benchmark.

A bounded build-versus-reuse comparison selected Django metadata, the existing registries, the existing import graph and basedpyright. basedpyright 1.40.2 parsed PEP 758 syntax and real Catalyst modules on Python 3.14. SCIP and Jedi were rejected for Python 3.14 risk.

The Brain inventory found that capture, the inbox, the review agent, governance, transitions, receipts and the nightly compile exist and ran on December 8. The inbox has never processed a capture, and capture has no source-reference, revision or supersession fields. Those gaps belong to the Brain and Intent OS workstreams, not to Catalyst.

The inventory also found a live exposure. The nightly Brain compile read every Claude Code session transcript on the development host, Catalyst's included, and sent the extracted text to its model provider. Earlier compiles used xAI Grok; the December 8 run used MiniMax-M3. Catalyst operator sessions carry applicant names and case details.

| Action | Where | Effect |
|---|---|---|
| Custody exclusion in the compile's transcript scanner | Brain umbrella PR #142 | Already in effect before that night's compile. A live 24-hour scan returned no Catalyst project. |
| The same exclusion in the auto-capture hook, checked before any transcript is read | Brain plugin PR #110 | 25 capture tests passed. |
| Auto-capture enabled with the owner's typed consent, then paused on the development host | Host configuration | A governed Brain decision records that this host is the Brain's origin, where captures would skip quarantine and team mode would switch every session into proxy mode. Consent stands for other machines. |
| Member token `catalyst-lessons` issued | Brain API | Stored hashed, scoped to one tenant, expires December 2027. The secret is held only SOPS-encrypted. The startup log loaded 8 tokens. Smoke checks: health 200, invalid token 401, read and search 200, admin action 403. |

Team mode was already rolled out: the token register holds the core team's member and admin identities. Catalyst lessons will enter the Brain as structured, sanitized proposals through that member token, so they are quarantined and agent-reviewed. Raw transcripts will not be used.

## Deviations and corrections

- The auto-capture hook was enabled before the governed Brain decision against installing it on the origin host was found. It was inert, because team mode was not configured, and it was paused once the decision was read.
- The first Brain commit attempt failed on an ignored path. The fix was force-adding the already-tracked file.
- One plugin full-suite run hit three subprocess timeouts under host load. Run alone, the same tests passed (44 of 44).
- Catalyst transcripts already processed by earlier compiles cannot be recalled from the providers. Auditing existing Brain records derived from them remains open.

## Verification

| Item | Result |
|---|---|
| #286 | PASS: targeted lane 220 passed. Hosted CI green on head `8e4c365`. The first main run after merge (48246064784) took the reuse lane, reusing PR run 48244037073, and finished in about one minute instead of about thirteen. |
| #287 targeted lane | PASS: 132 passed. ruff and gitleaks clean. Hosted CI pending at writing. |
| Source role | PASS locally, except one environmental failure: the nine-module lane reported 266 passed and 1 failed. `test_6hl10` scans the working tree and matched 29 untracked agent worktree copies, which a clean checkout does not have. Hosted CI is the gate. |
| Brain scanner exclusion | PASS: live scan, no Catalyst project. |
| Plugin capture exclusion | PASS: 25 capture tests. The full plugin suite was 313 of 314 with load timeouts, which passed alone. |
| Token smoke | PASS: 200, 401, 200, 200, 403 as listed above. |
| Codebase intelligence | NOT RUN: no implementation yet. |

## Unfinished

- `dy7.11.2` (P0) dispatch coverage.
- The `6dt.32.4` children.
- `6dt.32.2` slow-test cuts.
- Auditing Brain records derived from Catalyst transcripts.
- Owner decision on the scope of the AI-upload answer.
- Exact-question bindings for the knowledge entries.
- Confirming that the docs lane fires on the first documentation-only PR.

## Engineering efficiency

The integration lead kept three implementation streams and five review or investigation agents running concurrently, with no file overlap. A Bead note recorded the one shared file, `ci.yml`, and its rebase order.

Local verification was proportionate under 009 §5.3: targeted lanes per change, the acceptance register, and no local full suite. Hosted CI is the merge gate. Every reported pass count was read from the pytest summary line, not from a wrapper's exit code.

Two reviews caught defects that tests alone would not have caught: table-wide grants and the badge-wording overstatement. A live API probe turned a theoretical reuse binding (N1) into a confirmed defect before merge.
