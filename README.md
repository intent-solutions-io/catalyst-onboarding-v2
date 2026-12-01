# catalyst-onboarding-v2

<!-- intent-select-partner:start -->
[![Intent Solutions: Claude Partner Network Select Services Partner](https://raw.githubusercontent.com/intent-solutions-io/.github/b82af5d3e7951d85e39ea9e65cc24ee8278722a7/assets/brand/claude-select-partner.svg)](https://intentsolutions.io/)

Intent Solutions is a Claude Partner Network Select Services Partner.
<!-- intent-select-partner:end -->

> **Status (2026-11-03): Existing — V2 is live.** Public Learn intake and the onboarding mailbox
> switched to V2 on November 3. V1's web, worker and database are stopped with automatic restart disabled;
> encrypted recovery archives and original data are retained. The final import reconciled every legacy application.
> Imported unfinished cases still require contact confirmation and, where indicated, staff continuation.
> See [current workflow evidence](000-docs/006-LS-STAT-status.md) for verification and remaining limits.

A Django-native onboarding platform for Intent Solutions, from access request to signed agreements and account activation.

## What it does today

| Capability | Current evidence |
|---|---|
| Public intake and contact verification | Existing: Learn routes to V2; the post-cutover smoke received a real confirmation email and opened its confirmation page. |
| Research and correspondence | Existing: production MiniMax profile, shared request pacing and Retry-After handling, with no application-imposed token caps. Geographic review and safety exceptions remain human decisions. |
| NDA, then User Agreement | Existing: approved current templates, fresh provider completion reads, countersignature checks and encrypted custody. The full native journey passed a controlled provider canary. |
| Mailbox, credential setup and welcome | Existing: production adapters and controlled end-to-end canary; native continuation preserves existing accounts and signing envelopes. |
| Legacy handover | Existing: final frozen import, one V2 mailbox collector, verification requests sent to unfinished active cases, and owner holds retained. Confirmation does not imply every imported case has completed its workflow. |
| Operations | Existing: pinned image, protected CI, staff access controls, worker health, backup/recovery tooling and V1 retirement archive. Offline recovery copies and production effect-journal shipping remain owner-deferred work. |
| Community access | In development: implementation is merged, but the provider adapter is unconfigured/default-off. |

The full native canary used controlled identities and nonlegal test templates; approved production templates were
restored before public cutover. The post-cutover intake smoke did not sign an agreement. Archive decryption and
catalog checks passed; a full restore of the retirement archive was not run. These are separate proofs.

How the selection standard itself is governed and improved is set out in `000-docs/011` section 11 and
`000-docs/019` (approved D-35). Software gates passing is not evidence of selection quality.

## Run it

Install the local staged-file checks once per clone (also shared by its worktrees):

```bash
python3 scripts/install_fast_checks.py
```

This installs the hash-locked tools and chains an offline format and static-analysis check after Beads,
preserving any earlier chained hook. Commits check the staged Python content, including partially staged files;
they do not run the runtime suite. Re-run the installer when the lint lock or hook implementation changes.
See `000-docs/009` section 11 for cache scope, measurements and limitations.

Docker is required. Every run uses its own digest-pinned Python 3.14.10 and PostgreSQL 16.15 containers and removes
them afterwards. No credentials are needed. Dependency installation can contact the package index; test traffic
uses synthetic fixtures. Downloaded packages are cached, while each test run gets a fresh environment and database.

```bash
scripts/test.sh                                            # full suite; fails unless every acceptance case of every gate passes
PYTEST_ARGS="-v tests/test_p4_journey.py" scripts/test.sh  # one area (a selected run is reported, not gated)
git diff --name-only origin/main... | xargs python3 scripts/select_tests.py  # which test modules a branch's change reaches (009 section 5.3)
scripts/check-docs.sh                                      # Markdown lint and document index check
ruff check .                                               # Python lint (ruff 0.17.3, rules in pyproject.toml); pip-audit: 000-docs/009 section 5.1
```

`tests/acceptance.py` maps every acceptance case of GATE-S1 to GATE-P5 and GATE-STAGING to the tests that prove
it (one staging case, the dark deploy, is proven only by a live drill). A full run prints the per-gate report; read
it beside the after-action report's per-case table, because a PASS on a few staging cases pins the code's shape and
the drills carry the behaviour. The local demonstration of the P4 journey is described in `000-docs/021` section 19.

## Why a new repository

The first-generation service used Flask. An in-repository Django refactor was parked on 2026-10-09;
this repository implemented the replacement using documented legacy behaviour as its specification. The final
migration and public cutover completed on 2026-11-03. V2 is now the active system of record; V1 is retained for
recovery, with its writers stopped. The historical swap plan is `000-docs/024`, and the current evidence is `006`.

## Boundaries

- Production changes and provider actions require owner authorization under `000-docs/009`.
- No code copied from the first-generation repository.
- No secrets, applicant information, agreement contents or private audit material in this public repository.
- Django, PostgreSQL, server-rendered applicant pages and focused staff screens; a PostgreSQL-backed worker queue.
- MXroute, Documenso, MiniMax through PydanticAI, and Twenty projection have production adapters. Tests use local
  fakes or test models; individual activation and provider evidence are recorded separately in `006` and Beads.
- The build contract is `000-docs/011-PP-PLAN-master-blueprint.md`.

## Layout

| Path | Purpose |
|---|---|
| `000-docs/` | Filed documents (`NNN-CC-ABCD-description.md`); `000-INDEX.md` is the index; after-action reports in `000-aars/` |
| `accounts/`, `applications/`, `workflow/`, `config/` | Users, intake and verification, the pending-action ledger and worker, settings and start-up guards |
| `correspondence/` | P2: outbound and inbound mail, reply processing, reminders, staff actions |
| `assessments/` | P3: evidence, the bounded assessment, the qualification decision |
| `agreements/` | P4: agreement records, the Documenso client, completion, custody, the staff agreement screen |
| `provisioning/` | P5: the mail-host interface, mailbox creation, credential setup, activation, withdrawal and closure |
| `deploy/` | P6: the generated staging compose stack and Caddyfile, the estate deploy adapters, the cutover route snippets |
| `Dockerfile` | One image for every process kind; the staging target adds two local fakes |
| `tests/` | Runtime suite; `tests/acceptance.py` is the acceptance map; local fakes for SMTP, IMAP, Documenso and the mail host |
| `scripts/` | `test.sh`, `check-docs.sh`, database role provisioning, the release checks, the live staging drills |
| `.beads/` | Task tracking (beads); `bd ready` lists open work |
| `CLAUDE.md`, `AGENTS.md` | Working rules for agent sessions in this repository |

## Working here

Read `CLAUDE.md` first, then `000-docs/011` (start here) and `000-docs/009` (workflow and quality contract).

- Documents follow the Intent Solutions filing standard: each new document gets the next number and an index row.
- Work goes through pull requests only, and merges go through the estate merge guard after the required checks pass.
- Main's active ruleset requires a pull request, linear history, and passing documentation, runtime and image
  build/scan checks; force updates and deletion are blocked. The protected release environment requires the
  owner's review, a five-minute wait and the `main` branch (verified 2026-11-03).
- Releases are manual and dry-run by default. Version and changelog changes go through a normal PR; the release
  workflow publishes only the already-merged, CI-green commit. `v0.2.0` records the post-cutover feature set.

## License

Apache-2.0. See `LICENSE`.
