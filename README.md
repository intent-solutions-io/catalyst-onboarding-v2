# catalyst-onboarding-v2

For current requirements and evidence, start with [the PRD](000-docs/002-PP-PROD-product-requirements.md#7-traceability-matrix), [the dated decision register](000-docs/011-PP-PLAN-master-blueprint.md#46-controlling-decisions-and-historical-authority) and [the runtime authority crosswalk](000-docs/039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#9-source-and-policy-reconciliation).

<!-- intent-select-partner:start -->
[![Intent Solutions: Claude Partner Network Select Services Partner](https://raw.githubusercontent.com/intent-solutions-io/.github/b82af5d3e7951d85e39ea9e65cc24ee8278722a7/assets/brand/claude-select-partner.svg)](https://intentsolutions.io/)

Intent Solutions is a Claude Partner Network Select Services Partner.
<!-- intent-select-partner:end -->

The Solution Catalyst onboarding system for Intent Solutions: a Django and PostgreSQL application that takes a
person from an access request to a signed NDA and User Agreement and a working company mailbox, with an AI
assessment and email follow-up in between. It runs in production and replaced the first-generation Flask service,
which was retired on 2026-11-11.

## The journey

Every case is one application record in PostgreSQL that moves through these stages
(`applications/models.py`): `submitted`, `contact_verified`, `evidence`, `assessing`, `awaiting_answers`,
`awaiting_decision`, `on_hold`, `admitted`, `agreements`, `agreements_complete`, `provisioning`, `active`, plus
`lapsed`, `declined`, `withdrawn` and `closed`.

1. **Intake** (`applications/`): invitation or public request form, a single-use email verification link, abuse
   and geographic checks, and the applicant's claims (experience, links, answers).
2. **Evidence and assessment** (`assessments/`): evidence fetched only from approved public sources through an
   egress-controlled fetcher, then a bounded assessment by MiniMax through PydanticAI with typed, schema-checked
   output, per-run budgets and a recorded prompt version. Routine cases advance by policy; anything unclear, flagged
   or over budget goes to staff. Declines are always a human decision.
3. **Follow-up questions** (`correspondence/`): the assessment can ask the applicant questions by email. An inbox
   collector reads replies over IMAP, threads them to the mail we sent, trusts a reply threaded to our message from
   the applicant's verified address, and has the model read the answers. Production runs reply level 1: the reading
   is advice, and a person confirms each outcome. At level 2 a case whose questions are all satisfied would be
   assessed again with no staff click. Reminders, lapse and reopen, bounces and autoresponders are handled.
4. **Agreements** (`agreements/`): NDA, then User Agreement, through Documenso. One envelope per document, completion
   confirmed by a fresh provider read, automatic countersign, signing reminders, and Catalyst's own encrypted copy
   of each signed document with audited retrieval.
5. **Mailbox** (`provisioning/`): creates the company mailbox at MXroute, sets a generated password, checks the
   login and sends a welcome with a one-time link that shows the password once. The case becomes active when the
   member opens it. If the mail host is unreachable, setup waits and retries instead of failing.
   Withdrawal and closure revoke access.

## Around the journey

| Area | Code |
|---|---|
| Pending-action ledger and the single PostgreSQL-backed worker: leases, bounded retries, due times; no second queue | `workflow/` |
| Staff screens: dossier, exception items, question review, agreements, scorecard, talent search; Django admin with TOTP two-factor and role grants | `applications/staff.py`, `*/staff_views.py`, `accounts/` |
| Health: one report over the collector, outbound mail, ledger backlog, assessments, agreements and provisioning | `config/system_health.py`, `catalyst_health` |
| Effect journal: a hash-chained file outside the database so a restore can replay what happened after the backup | `workflow/journal.py`, `config/post_restore.py` |
| Backup, restore and erasure with replay after restore | `config/backup.py`, `erasure/` |
| First-generation import: cases, threads, agreements and mailboxes carried over with provenance | `firstgen/` |
| Twenty CRM projection and Discord community access, each behind its own switch | `crm/`, `provisioning/community*.py` |

Automation is gated by configuration, not code edits: each automatic step (assessment, routine advance, reply
interpretation, countersign, mailbox release) has an activation level and a start-up guard (`config/guards.py`,
`config/parity.py`). Owner-run management commands handle catch-up and recovery. `correspondence_retrust` and
`provisioning_setup_resume` do nothing without `--apply`. `activate_assessment` acts at once unless you pass
`--dry-run`. `activate_reply_interpretation` and `catalyst_mail_cursor_start` have no dry run and act at once.

## Stack

- Python 3.14, Django 5.2, PostgreSQL 16, psycopg 3; server-rendered pages, no front-end build.
- PydanticAI with MiniMax (OpenAI-compatible endpoint) for assessment, question drafting and reply reading.
- MXroute (SMTP, IMAP, mailbox API), Documenso, Twenty.
- One container image for every process kind (web, worker, fetcher, one-off commands), built and attested in CI.
- Deployed by hand from a release package to a dedicated host with Compose; the deploy drains the worker, takes a
  bound backup, migrates, smoke-tests and reverts itself on a failed smoke (`deploy/`, `scripts/release_check.py`).

## Run it

Docker is required. Tests run in digest-pinned Python and PostgreSQL containers that are created and removed per
run. No credentials are needed: mail, IMAP, Documenso, the mail host and the model are local fakes or test models.

```bash
python3 scripts/install_fast_checks.py                     # once per clone: staged-file format and lint hook
scripts/test.sh                                            # full suite with the per-gate acceptance report
PYTEST_ARGS="-v tests/test_intake.py" scripts/test.sh      # one area (reported, not gated)
git diff --name-only origin/main... | xargs python3 scripts/select_tests.py  # modules a branch reaches
scripts/check-docs.sh                                      # Markdown lint and document index check
ruff check .                                               # Python lint (version locked in requirements/lint.txt)
```

`tests/acceptance.py` maps every acceptance case to the tests that prove it. CI runs the suite in four shards,
builds and attests the image, and scans the full history for secrets.

## Layout

| Path | Purpose |
|---|---|
| `accounts/`, `applications/` | Staff users and roles; intake, verification, stages and the dossier |
| `workflow/` | Pending-action ledger, worker, effect journal |
| `correspondence/` | Outbound mail, inbox collection, reply association and interpretation, reminders, staff items |
| `assessments/` | Evidence sources and fetcher, model agent and schema, routine policy, decisions, scorecard |
| `agreements/` | Documenso client, signing, countersign, completion, custody |
| `provisioning/` | MXroute mailbox creation, password setup and welcome, release, withdrawal, closure, community access |
| `erasure/`, `firstgen/`, `crm/` | Erasure and retention, first-generation import, Twenty projection |
| `config/` | Settings, start-up guards, health, backup and restore, release checks, redaction |
| `deploy/` | Staging and production Compose files, Caddyfile, cutover snippets |
| `scripts/` | Test runner, docs check, release and image checks, drills |
| `tests/` | Synthetic runtime suite and local fakes |
| `000-docs/` | Specifications, decisions, runbooks and after-action reports; `000-INDEX.md` is the index |

## Working here

Read `CLAUDE.md` (or `AGENTS.md`), then `000-docs/011` (build contract) and `000-docs/009` (workflow and quality
contract). Work goes through pull requests; merges go through the estate merge guard after the required checks pass.
Task tracking uses Beads (`bd ready`).

This repository is public. No applicant data, agreement text, credentials or private paths belong in it.

## License

Apache-2.0. See `LICENSE`.
