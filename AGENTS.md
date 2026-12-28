# AGENTS.md

Bob owns individual onboarding at agreements@intentsolutions.io. Use 039 §4 for Ops Desk assistance and escalation. Keep routine mail and replies out of the owner inbox. An assistant email is advisory and cannot authenticate a case action.

Use the PRD (002 §7) for requirements, the blueprint (011 §4.6) for controlling decisions and 039 §9 for delegated actions. Engineering reports are repository-only under 009 §2.1. Publish the indexed AAR through its implementation PR, link register 090 and shared Beads, and report the revision and gate status for the current stage under 009 §2.3. This rule covers engineering reports only.

Entry point for Codex and other coding agents. Claude Code uses `CLAUDE.md`.

Catalyst v2 is the Django-native Solution Catalyst onboarding platform. This repository is public.
`AGENTS.md` and `CLAUDE.md` are separate entry points; keep their shared guidance aligned and use the
canonical documents below for detailed requirements and decisions.

Apply document 009 §§2.4 and 5.7 for exceptional operators, risk-based local checks, evidence reuse and the engineering efficiency section required in every AAR. Record the verification rationale in Beads. Open every AAR with the complete report the owner reads (009 §10).

Numbered remediations from A05 stop at the published candidate by default. Follow [009 §2.3](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#23-numbered-remediation-pre-merge-acceptance) for exact-revision independent review and explicit owner authorization for that SHA, or for a later owner directive that specifically delegates a bounded intermediate merge. Keep the Bead open through guarded integration and verified main.

Follow [039 §4](000-docs/039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#4-escalation) for business outcomes, accountability and closure.
Bob handles routine work. The active engineering agent investigates and remedies authorized failures before
escalating reserved decisions. Report people by obligation and deadline, never queue size as owner workload.

## Sequential development

The owner requires one authorized initiative, one active implementation branch and one implementation
PR through reviewed merge and evidence-backed closure. Before editing, run the session preflight in
[the workflow contract](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#owner-governance-for-sequential-development-2026-12-04).
Resume the active Bead after handoff. Inventory conflicts and preserve unique work. Owner-authorized
exceptions require a recorded return path. This policy takes precedence over managed Beads defaults.

## Standing engineering preferences

Follow [009 §2.5](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#25-standing-engineering-preferences-owner-december-25-2026) (owner, December 25, 2026).
Start a substantial initiative in a fresh session, with one bounded objective and its completion criteria in the Bead first. Begin with the
latest session closeout ([report 181](000-docs/000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md))
and the status page `006`. Read what is recorded and don't investigate it again. Run cheap tests and a trial of the deployment steps before a review.
Give a routine change one qualified independent review, a sensitive one its specialists, and start a further round only for a named finding.
Record other discoveries in their Bead. Standing grants survive a change of session within their scope; a recommendation is never an approval.
Also, as an engineering practice and not an owner order: finish all texts before publishing.

## Privacy and retention

Use the owner decision in [blueprint 011 §4.6](000-docs/011-PP-PLAN-master-blueprint.md#corporate-retention-and-privacy-decision-december-5-2026) and the published corporate retention policy for privacy work. Verify subject scope, record class, minimization, access, holds, third-party interests, provider evidence, retries, immutable receipts and restore suppression. Eligibility, case-specific authority, operational activation and external completion require separate evidence.

## Discretionary distribution hold (owner, 2026-12-27)

Bob, Claude, Codex and all assistants must use Catalyst V2 for organizational audiences. Stop
discretionary bulk mail, including repeated single sends, unless a purpose-specific V2 decision
covers the exact audience and message, current permissions, ownership, suppression, withdrawals,
duplicate people and destinations, shared addresses and forwarding. Show exclusions and the
audience count before approval. Revalidate at dispatch. Hold on any unexpected size, unresolved
identity or material change. Never select recipients from mailbox listings, old rosters or prior
mail. No repeat or correction of the feedback distribution without specific owner approval.
Continue authorized transactional onboarding, agreements, credentials and individual support.
Use [039 §4](000-docs/039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#4-escalation)
for the V2 preview and one-use dispatch decision. Attach a verified existing member only through
[035 §17](000-docs/035-AT-DSGN-first-generation-import-mapping.md#17-existing-members-outside-any-case-attachment-dy75)
with individual authority and seven independent findings. Keep historical evidence out of routine lists.

## Individual support evidence

For an approved individual reply, recheck the current obligation and the last messages in the
relevant role mailboxes. Match the recipient, thread and approved wording to the Sent copy.
Record acceptance, a verified copy and the person's outcome separately. Investigate uncertain
submission before retrying. A staff message outside the case ledger may support a human review.
It cannot establish the missing thread in V2 or authorize an identity decision.

Use the verified Catalyst Ops Desk (Grok) route for exception review under
[039 §4](000-docs/039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#4-escalation).
Keep requests synthetic until the route and data scope are approved and verified. Preserve the
hold when a case requires an authenticated human decision.

Keep [independent recovery custody](deploy/production/production-restore.md#who-does-what)
separate from permission to review cases. An invitation grants neither. The holder keeps
the private key offline. Never ask for it, record it or observe its creation or use.

## Duplicate onboarding prevention

Use one current V2 case reference in routine work. Describe people by their current status and obligations.
Do not divide the population by entry date, origin or application route. The V2 case register stands
on its own. Its independent coverage review includes unlinked records and unresolved claims.
When reporting membership, separate people, contact groups, applications, signed documents,
accounts and deliveries. Exclude verified tests. Preserve erasures and show uncertain links
separately. Use only allowlisted aggregates in diagnostics and public reports. Private record keys
can identify a person even when they appear as field names. See [187](000-docs/000-aars/187-AA-AACR-membership-and-identity-review.md).

Before applicant-facing communication or automated onboarding, reconcile the V2 case register, current case, verified identities, membership, existing company mailboxes, executed agreements and previous correspondence. Recheck the individual and the specific outstanding obligation at dispatch and provisioning, including older queued actions after migration or restore. Existing members, prior mailbox owners, completed steps and ambiguous history require suppression of redundant onboarding. Never blindly replay historical work. A genuinely new applicant may automatically receive the verified first credential delivery once for the same newly created mailbox. Exercise remediation, migration, recovery and deployment checks with synthetic recipients only. See the controlling owner decision in blueprint 011.

## Read first

| Need | Document |
|---|---|
| Build contract, authority, policies and phases | `000-docs/011-PP-PLAN-master-blueprint.md` (links the PRD, architecture, journey and first-slice specification) |
| Working agreement, publication policy and checks | `000-docs/009-DR-STND-developer-workflow-and-quality-contract.md` (section 2 is canonical) |
| Hooks and memory responsibilities | `000-docs/010-DR-REFF-hook-and-memory-responsibility-register.md` |
| Release and host evidence | `000-docs/032-OD-CHNG-release-control-and-host-requests.md` |
| Monthly production restore, and the receipt every release needs | `deploy/production/production-restore.md` (only that command writes a receipt; never write, edit or copy one by hand) |
| Who decides what: the four authority classes (class 4 stays with a person), production profile snapshot, promotion criteria | `000-docs/039-AT-DECR-autonomous-operating-model-and-authority-matrix.md` (sections 3, 10, 11 and 12) |
| Launch decisions and their scope | `000-docs/033-AT-DECR-council-record-launch-decision-backlog-2026-10-28.md` |
| First-generation parity work | `000-docs/034-RA-ANLY-first-generation-to-v2-drop-in-parity-inventory.md` |
| Specialist rules and roster | `000-docs/007-DR-STND-agent-operating-charter.md`, `000-docs/008-RA-REPT-agent-registry-and-validation-report.md` |
| Filed documents | `000-docs/000-INDEX.md` |

Read dates and evidence status: older planning banners are snapshots, and later recorded owner
decisions may supersede them. Do not infer current deployment state, enabled providers or permission
from an entry-point summary. Task state lives in Beads; inspect the relevant bead and current code.
A proposal is not an approval, and a synthetic gate pass is not authorization for live use.

## Boundaries

- Django with PostgreSQL as the authoritative database; no SQLite substitute for database tests.
  Background work uses one PostgreSQL-backed job system. Staff use Django admin and focused views.
- MXroute, Documenso and MiniMax through PydanticAI are external integrations. Use local fakes or
  test models for ordinary development; live provider actions need separate authorization.
- The November cutover superseded the parallel-build assumption. Preserve one writer per case, mailbox, envelope,
  callback and timer. Describe legacy behaviour from sanitized evidence; do not copy legacy code
  or read the private implementation without its separately authorized task.
- No applicant data, agreement text, credentials, private paths, brain content or transcripts in
  this public repository, PRs or Beads history.
- Product jobs (inbox polling, reminders, signing checks) are application jobs, never agent hooks.
  Preserve guards, feature switches and human decision boundaries unless the task authorizes a change.
- The owner does not sign in to the staff site. His typed approval is his decision, and an agent enters
  exactly that through a staff account of its own, for one session (`011` section 4.6).
- Under his standing decisions of December 25, 2026 (same section) act on your own: admissions after a complete answer,
  self-service passwords, model tests with invented applicants, restore tests. Bring him only genuine exceptions.
- `main` can be ahead of production. Read the status page `006` before you call something live.

## Working agreement (canonical: `009` section 2)

Use the [evidence requirements in document 009 §2.1](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims) for engineering claims, reviewer eligibility, public disclosure, canonical GitHub reports and Bead closure.

The current authorized task sets scope and what may be published. Preserve unrelated work. Commit
and push only the authorized change set; pull requests are drafts unless told otherwise; subagents
never publish. Apply an explicit active Git authority profile before the managed Beads default.
No force-push, history rewrite, merge-guard bypass, production, provider, DNS, proxy or secret change
without separate authorization. Commit approval, architecture approval and deployment approval are
separate acts. Report PASS, FAIL, SKIPPED, NOT RUN and BLOCKED separately.

Check branches and worktrees under workflow contract sections 8 and “Owner governance for sequential development.”
Additional implementation worktrees require an explicit owner exception. Preserve unique work.

## Repository map

| Path | Purpose |
|---|---|
| `accounts/`, `applications/` | Users, intake, invitations, verification and application dossier |
| `workflow/` | Pending-action ledger and background worker |
| `correspondence/` | Inbound/outbound mail, replies and reminders |
| `assessments/` | Evidence, bounded assessment and qualification decisions |
| `agreements/` | Documenso integration, signing, custody and staff screens |
| `provisioning/` | Mailbox provisioning, credential setup, activation and closure |
| `config/` | Settings, guards, database roles, health and recovery |
| `tests/` | Synthetic runtime suite; `acceptance.py` maps acceptance cases to tests |
| `scripts/`, `deploy/` | Check scripts, release tooling and deployment definitions; live operations require authorization |
| `requirements/`, `pyproject.toml`, `compose.yaml` | Hash-locked dependencies, Python tooling and isolated test containers |
| `000-docs/` | Indexed specifications, decisions, evidence and after-action reports |
| `erasure/`, `firstgen/`, `crm/` | Erasure and retention, first-generation import with provenance, Twenty CRM projection |

## Architecture in brief

Read `README.md` for the applicant journey. These cross-cutting mechanisms span several apps:

- **One case record.** Each case is an application in `applications/models.py`. Its stages run from
  `submitted` to `active`, plus terminal and paused stages. Intake, assessment, correspondence,
  agreements and provisioning each move the case through their own stages.
- **Pending-action ledger, one worker.** Every background step is a row in the `workflow/` ledger.
  `manage.py run_worker` claims rows with `SKIP LOCKED` under a lease and runs the handler outside
  any transaction. It finishes the row in a single fenced transaction, so a worker with a stale lease
  records nothing. What its handler already did at a provider is not undone: every handler has to be safe
  to repeat or end as uncertain. Action kinds map to handlers in `config/settings.py`
  (`CATALYST_ACTION_HANDLERS`). A kind without a handler is never claimed. The module docstring of
  `workflow/ledger.py` states the rules. Do not add a second queue or scheduler.
- **Effect journal.** `workflow/journal.py` keeps a hash-chained JSON Lines file outside the
  database. After a restore, `config/post_restore.py` replays it. Any new provider or irreversible
  effect must be classified in `workflow/effects.py`. `tests/test_effect_registry.py` fails when an
  effect is missing, stale or misclassified.
- **Activation by configuration.** Settings gate the automatic steps (assessment, routine advance,
  reply interpretation, countersign, mailbox release). **The owner-run `activate_*` commands act at
  once.** Pass `--dry-run` first; `activate_reply_interpretation` has none. Recovery commands such as
  `provisioning_setup_resume` and `correspondence_retrust` do nothing without `--apply`. The start-up
  guards in `config/guards.py` and `config/parity.py` run in `CatalystConfig.ready()` and refuse to
  start any process with unsafe settings or secrets.
- **Providers behind fakes.** Tests use local fakes or PydanticAI test models for MXroute (SMTP,
  IMAP, mailbox API), Documenso, MiniMax and Twenty. One container image serves every process kind:
  web, worker, fetcher and one-off commands.

## Canonical commands

Run from the repository root:

```bash
bd ready                              # available work; inspect the relevant bead before claiming
python3 scripts/install_fast_checks.py  # once per clone: staged-file format and lint hook
scripts/check-docs.sh                 # Markdown lint and document index check
scripts/test.sh                       # full suite in digest-pinned Python and PostgreSQL containers
PYTEST_ARGS="-v tests/test_intake.py" scripts/test.sh  # targeted feedback, not a gate
PYTEST_ARGS="-v tests/test_intake.py::test_name tests/test_acceptance.py" scripts/test.sh  # one test plus the register check
git diff --name-only origin/main... | xargs python3 scripts/select_tests.py  # modules a branch reaches
ruff check .                          # use the version locked in requirements/lint.txt
```

Docker is required for runtime checks. `scripts/test.sh` creates an isolated Compose project and
cleans up its own resources. Do not substitute a production database or real provider credentials.
For branch-based test selection, use `scripts/select_tests.py` as described in `009` section 5.3;
it is a selection hint, never a replacement for the full merge gate.

For documentation-only edits, run Markdown and index checks, verify referenced paths and review the
diff for sensitive content. Code, tests, dependencies, migrations, CI, hooks and test-selection
changes use the runtime lanes in `009` section 5.3. CI also runs Python lint and the dependency audit;
the audit command is in `009` section 5.1. If `.claude/agents/` changes, run
`claude plugin validate .claude/agents` and the Intent Solutions agent validator described there.

## Task tracking and memory

Use the Beads CLI (`bd`) and the tracked [source and authority guide](000-docs/009-DR-STND-developer-workflow-and-quality-contract.md#11-finding-the-governing-source). A locally installed Beads skill can supplement the tracked procedure. Inspect the active shared Bead before implementation and record verification and handoff evidence there.
Run `bd prime` when context is missing or stale. Never hand-edit `.beads/issues.jsonl`;
the copy in git is out of date. On a new clone run `bd --sandbox bootstrap --dry-run` first, and go on only if the
plan says "clone from remote" (`009`, "Opening the shared tracker in a fresh checkout").

Use `bd remember` for persistent project knowledge; do not create Markdown task lists or repository
`MEMORY.md` files. Personal auto memory outside the repository is a convenience, not project policy
(`009` section 1). Managed Beads guidance below remains subordinate to active user and repository
authority.

<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:970c3bf2 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:

   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   bd dolt push
   git push
   git status
   ```

5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**

- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->

<!-- BEGIN BEADS CODEX SETUP: generated by bd setup codex -->
## Beads Issue Tracker

Use Beads (`bd`) for durable task tracking in repositories that include it. Use the `beads` skill at `.agents/skills/beads/SKILL.md` (project install) or `~/.agents/skills/beads/SKILL.md` (global install) for Beads workflow guidance, then use the `bd` CLI for issue operations.

### Quick Reference

```bash
bd ready                # Find available work
bd show <id>            # View issue details
bd update <id> --claim  # Claim work
bd close <id>           # Complete work
bd prime                # Refresh Beads context
```

### Rules

- Use `bd` for all task tracking; do not create markdown TODO lists.
- Run `bd prime` when Beads context is missing or stale. Codex 0.129.0+ can load Beads context automatically through native hooks; use `/hooks` to inspect or toggle them.
- Keep persistent project memory in Beads via `bd remember`; do not create ad hoc memory files.

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.
<!-- END BEADS CODEX SETUP -->
