# Hook and Memory Responsibility Register

Shared Beads memory points agents to [009 §2.1](009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims) for claim evidence and independent reviewer eligibility. Recover active task evidence from its Bead and authoritative references.

**Version:** 0.1.0 (preliminary, subject to owner review)
**Date:** 2026-10-09 (inspection and measurements taken the same day)
**Status:** proposed. Recommendations are not applied unless section 5 says so.
**Governs with:** `009-DR-STND-developer-workflow-and-quality-contract.md`.

> **Status: PRELIMINARY, subject to review.** Observed on the setup machine for a Claude Code session
> started in this repository. Only project-owned mechanisms are itemised; a user's personal hooks and
> machine layout are summarized, not mapped, because this repository is public. Runtime behaviour in a fresh session (hook loading, denial, memory) is **pending
> verification under separate authorization**.

## 1. Versions and sources

| Item | Value | Checked |
|---|---|---|
| Claude Code | 2.1.x | `claude --version`, 2026-10-09 |
| Beads | 1.1.x, embedded Dolt | `bd version`, 2026-10-09 |
| Installed skills | `/audit-tests`, `/implement-tests`, `/agent-creator`, `/validate-agent`, `/doc-filing`, `/beads` present and read for scope; none run in this task except as recorded in `008` | skill frontmatter, read only |
| Official docs read 2026-10-09 | memory ("How Claude remembers your project": AGENTS.md, auto memory, rules, imports); settings ("Settings files and precedence"); hooks (event list, SessionStart, Stop, SessionEnd, merging and deduplication); sub-agents; GitHub "Handling skipped but required checks"; GitHub "Control the concurrency of workflows" | code.claude.com, docs.github.com |

**Facts from the docs that this register relies on:**

- Settings precedence, highest first: managed, command line, project local, shared project, user.
  Hook entries **merge** across scopes; a project file does not cancel inherited hooks. The same
  handler defined in more than one settings file runs once; a plugin's or skill's copy stays separate.
- Instruction files load from the working directory and every directory above it, concatenated
  root-first. With any `CLAUDE.md` present, `AGENTS.md` is not read by Claude Code.
- Auto memory lives per repository at `~/.claude/projects/<project>/memory/`; the first 200 lines or
  25 KB of `MEMORY.md` load each session; `autoMemoryEnabled` or `CLAUDE_CODE_DISABLE_AUTO_MEMORY`
  turn it off.
- SessionStart matchers: `startup`, `resume`, `clear`, `compact`, `fork`; its stdout becomes context.
  SessionEnd cannot block and shares a 1.5-second budget. Default command-hook timeout is 600 s.
  Stop can block with exit code 2.

## 2. Inventory

KEEP, NARROW, RETIRE PROPOSED, NO HOOK NEEDED. "Cost" is wall time measured on the setup machine,
three runs, unless marked NOT MEASURED.

| Mechanism | Owner | Location / scope | Trigger | Purpose | Reads / writes / network | Failure effect | Cost | Duplication | Recommendation |
|---|---|---|---|---|---|---|---|---|---|
| `bd prime --hook-json` | this repo | `.claude/settings.json` (shared project) | SessionStart (all matchers) | task recovery context | reads Beads DB; no writes; no network | session starts without task context | 0.27-0.30 s | overlaps the user-scope `bd prime` (different command text, so not deduplicated) | **KEEP** (travels with every clone) |
| `bd prime` | user | user-scope settings | SessionStart, PreCompact | task recovery in every repository | same | same | 0.29-0.31 s | overlaps the project hook here (different command text, so not deduplicated) | KEEP at user scope; NARROW here by proposal (see 3) |
| A duplicate `bd prime` from a parent-directory settings file | user | outside this repository | SessionStart, PreCompact | same | same | same | 0.29 s | exact duplicate of the user-scope hook | **RETIRED 2026-10-09** (section 5) |
| A user's personal hooks (notifications, metrics, reminders, local guards) | user | user-scope settings | various | personal | not enumerated here | none is a project dependency | NOT MEASURED | none with this repository | out of scope; nothing in this repository may rely on them |
| Enabled plugins | user | user-scope settings | none observed | none for this repository | n/a | n/a | n/a | n/a | NO HOOK NEEDED (no plugin hooks found) |
| Git hooks via `core.hooksPath=.beads/hooks` (5) | this repo, Beads | local Git config, per clone | pre-commit, pre-push, post-merge, post-checkout, prepare-commit-msg | keep the JSONL export and Dolt in step with Git | each runs `bd hooks run`; writes the export; warns when no Dolt remote | a commit or checkout warns; does not run tests | NOT MEASURED | none | KEEP; must stay tiny (no test suites) |
| Codex hooks | this repo | `.codex/` | Codex PreCompact, PostCompact | Beads refresh for Codex sessions | Beads only | Codex only | n/a | none with Claude Code | KEEP (affects Codex only) |
| CI job "Markdown lint and doc index check" | this repo | `.github/workflows/ci.yml` | `pull_request`, `push` to `main`; superseded PR runs cancelled | Markdown, index, agent-definition, Python lint, dependency-audit and secret-scan evidence | checkout (full history); downloads PyYAML, ruff and pip-audit hash-locked and a checksum-verified gitleaks; pip-audit queries the package index's advisory service; no secrets | PR shows a failure | before this change 6-9 s per run; after: see the CI timing row below | none | KEEP |
| CI timing after the 2026-10-09 change | this repo | GitHub-hosted `ubuntu-latest` | PR | measurement | n/a | n/a | run 37884524977 on 2026-10-09: about 2 s queue, 11 s from creation to completion; job 8 s (setup 1 s, checkout with full history 1 s, Markdown under 1 s, index under 1 s, agent check 2 s of which most is installing PyYAML, gitleaks download, verify and scan 1 s); cold runner, no cache | n/a | re-measure when steps change |
| CI runtime shards and aggregate | this repo | `.github/workflows/ci.yml`, `scripts/ci_shards.py` | every PR and push to `main` | four isolated partitions execute the entire collection; the existing required runtime name verifies complete evidence; docs checks start in parallel (`009` section 5.3, 9kg.93) | synthetic databases; same-run/attempt artifact transport; no provider secrets | missing evidence or any failed phase/case fails the aggregate | prior serial median 1,617 s tests; hosted shard timings recorded on the change PR | each test executes once | KEEP full coverage |
| Targeted runtime workflow | this repo | `.github/workflows/targeted.yml` | `workflow_dispatch` only | a named selection of the runtime suite for iteration (bead `catalyst-v2-9kg.45`, `009` section 5.3); never a required check or release input | none; read-only token, synthetic credentials only, the dispatcher's selection validated before any step | none unless run | proportional to the selection (section 5.3 table of `009`); hosted time read off the first dispatch | none | KEEP dispatch-only |
| Release workflow | this repo | `.github/workflows/release.yml` | `workflow_dispatch` only | manual release; refuses unless every required CI check succeeded on the release commit (`scripts/require_green_ci.py`, bead `catalyst-v2-2xy`) | writes tags and releases (direct push to `main` still open, bead `catalyst-v2-oyu`) | none unless run | n/a | none | KEEP manual-only |
| Auto memory | each user | user machine | session start | personal preferences | local file | none | NOT MEASURED | none (no directory exists yet for this repository) | optional; never project policy |
| Governed brain search | estate | MCP connector in the invoking session | on request by `catalyst-intent-knowledge` | institutional retrieval | read only, network | visible UNKNOWN | NOT MEASURED | none | KEEP read-only; no write access for specialists |

## 3. Event matrix (proposed defaults)

| Event | Proposed default | Rationale |
|---|---|---|
| Session start, resume | **today:** two loads (user-scope `bd prime` and the project `bd prime --hook-json`), about 0.6 s together. **Proposed:** one bounded recovery path | no installs, network sync, brain crawl, tests or model calls |
| Compaction | **today:** user-scope `bd prime` runs on PreCompact and the project hook runs again on SessionStart `compact` (empty matcher), so two recovery loads (about 0.6 s together). **Proposed:** keep the project hook on every matcher, including `compact`, because nothing in this repository may rely on a user's personal hooks; accept the duplicate load | do not depend only on a final hook to save work |
| Prompt submission | **no hook** | no automatic retrieval or audit on every message |
| PreToolUse | only small guards not already enforced by permissions | a regex is not a full security boundary; a safety guard's failure blocks the guarded action; optional knowledge lookups never block unrelated work |
| PostToolUse (edits) | **no hook** | no whole-suite runs per edit; changed-file formatting is a later opt-in with recursion and scope guards |
| Subagent completion | **no hook** | specialists return results to the parent; nothing to automate |
| Stop | **no hook** | Stop is not proof of task completion; no auto-audit, commit, push, release or brain update; any future blocking hook needs a re-entry guard (`stop_hook_active`) and a bounded stop rule |
| Session exit | **no project hook** | best-effort local bookkeeping at most; authoritative state is already in Beads and Git |
| Git commit, push | Beads sync hooks only | tiny and fast; bypassing a hook never bypasses the merge guard |
| Release | **no hook** | explicit human-authorized workflow only |

**Specification for the one active project hook** (SessionStart, `bd prime --hook-json`):
event and matcher SessionStart, all; owner this repository; source `.claude/settings.json`; supported
Claude Code 2.1.x and Beads 1.1.x; permission scope read-only on the Beads database; timeout default
600 s, proposed explicit 10 s; output: Beads context JSON, bounded by Beads; side effects none;
failure policy non-blocking (session continues without task context); observability visible as
session-start context; rollback delete the entry from `.claude/settings.json`.

**Latency budgets (proposed targets, pending measurement in a fresh session):** session bootstrap
hooks under 5 s in aggregate (measured: about 0.6 s for the two `bd prime` loads that run today, each timed separately three times); a synchronous guard
under 1 s; pre-commit fast checks under 15 s. Overruns are investigated, not hidden behind longer
timeouts or more hooks.

## 4. Memory and knowledge responsibilities

| Store | Writes allowed | Never |
|---|---|---|
| `000-docs/` | the parent session, in an authorized PR | unapproved text presented as approved |
| Beads | the parent session via the CLI | hand-edited exports; a parallel Markdown task list |
| Auto memory | the user's own sessions, locally | project decisions, backlog mirrors, publication, cross-repository sharing |
| Governed brain | the governed capture and review route, after authorization, with a receipt | raw transcripts; specialist writes; per-session dumps |
| `bd remember` | the parent session, for durable workflow facts about this repository | decisions that belong in `000-docs/` |

## 5. Changes applied outside this repository (2026-10-09)

Both were made on the owner's in-chat instruction to fix the issues found, before the full
documentation instruction arrived. The owner then decided (2026-10-09): keep the hook removal if it
is verified safe and reversible; review the Beads wording before accepting it; keep rollback copies;
no further global changes without approval. Rollback copies are held privately on the maintainer's
machine, not in this repository.

**5.1 Parent-directory settings file (the maintainer's projects folder, `.claude/settings.json`)**

| | Value |
|---|---|
| Original | `{"hooks": {"PreCompact": [{"matcher": "", "hooks": [{"type": "command", "command": "bd prime"}]}], "SessionStart": [{"matcher": "", "hooks": [{"type": "command", "command": "bd prime"}]}]}}` |
| Modified | `{}` |
| Safety check | the user-scope settings still run `bd prime` on SessionStart and PreCompact (verified 2026-10-09), so every repository below that folder still gets Beads context; this repository also has its own SessionStart hook |
| Reversible | yes: restore the private copy; one file, no other references |
| Status | **kept** |

**5.2 Parent-directory instructions file (the same folder's `CLAUDE.md`), two lines**

| | Value |
|---|---|
| Original line 1 | ``Workflow: `bd update <id> --status in_progress` → work → `bd close <id> --reason "evidence"` → `bd sync` `` |
| Modified line 1 | ``Workflow: `bd update <id> --status in_progress` → work → `bd close <id> --reason "evidence"` → `bd export -o .beads/issues.jsonl` (commit the export) and, where a Dolt remote is configured, `bd dolt push`. `bd sync` is the pre-Dolt command; do not use it.`` |
| Original line 2 | `Rules: Never code without marking a task first. Never finish without closing. Always sync.` |
| Modified line 2 | `Rules: Never code without marking a task first. Never finish without closing. Push the Dolt history and the commit only when the current task authorizes a push.` |
| Review | `bd sync` returns "unknown command" in Beads 1.1.x (checked 2026-10-09), so the original instruction could not be followed; the modified text matches the managed Beads block's sync contract |
| Reversible | yes: restore those two lines from the private copy (restore only those lines; the file holds unrelated pending edits) |
| Status | **kept**; uncommitted in that folder's repository |

**5.3 User-level instructions (`~/.claude/CLAUDE.md`), added section "Git branches and worktrees (all repos)"**

| | Value |
|---|---|
| Original | section absent |
| Modified | a short section stating the rules in `009` section 8 for every repository |
| Authority | owner instruction 2026-10-09 to apply the worktree rules "everywhere" |
| Reversible | yes: delete the section; a private copy of the file before the change is kept |
| Status | applied |

## 6. Fresh-session observations and remaining verification

Observed 2026-10-09 in a session started in this repository (build-contract handoff):

| Item | Result |
|---|---|
| Effective context-loading hooks | SessionStart: project `bd prime --hook-json` (this repository) and user-scope `bd prime`; PreCompact: user-scope `bd prime`. The parent projects-folder settings file is empty (P1 kept). |
| Hook output reached the session | VERIFIED: Beads context was present at session start; the in-progress task was identified with `bd list --status in_progress` |
| Timing, three runs each | project hook 0.26-0.28 s; user-scope hook 0.27-0.34 s; together under 1 s. Subsecond duplication accepted, not optimized |
| Git hooks | `bd hooks list`: all five installed (shim 1.1.2); `dolt.auto-commit` on |
| CI on `main` `95b7537` | run 37891535566 PASS: Markdown, index, agent definitions, gitleaks |
| Parent permission mode | this session ran in `bypassPermissions`; see `008` section 5.1 for why subagent restriction is evidenced by the tool allowlist, not by permission prompts |

At that dated observation, auto memory behaviour, destructive compaction recovery and runtime-lane timings
were unverified. Auto memory remains optional and is not a project dependency; no destructive compaction
test is claimed. The runtime lane now exists; current CI and commit-hook measurements are in `009` section 11.

## 7. Staged-file checks (2026-11-01, 9kg.95)

The owner's CI acceleration instruction authorizes an actual local hook. `python3 scripts/install_fast_checks.py`
installs hash-locked tooling under Git's common directory and writes Beads' supported `pre-commit.old` chain at
the effective Git hook path. It preserves the Beads shim and any earlier chained hook, runs that hook first,
and propagates its refusal. The generated chain and preserved local hook are ignored by Git.

The checker reads index blobs, not working files: staged whitespace, changed Python formatting and Ruff's
configured static checks. It rejects Python symlinks and a Ruff version that differs from the staged lock.
It neither rewrites files nor contacts a provider, starts a database or runs tests. Prose-only changes need no
Ruff process. Reinstall after a tool-lock or checker update; a clean clone needs installation before its first
commit. Worktrees share one tool installation. `009` section 11 records timing and the remaining CI scope.

The earlier inventory is the dated baseline: the local checker adds a commit gate to the Beads chain, not a new
agent-session hook. Host-side integration tests exercise partial staging, literal filenames, refusals, tool
drift and preservation of the previous hook. They run inside the existing docs job after its lint dependencies.

The installed Beads pre-commit chain measured 0.28 s with three Python files staged; the checker itself
reported 0.10 s (`009` section 11). This supersedes the unmeasured Git-hook baseline above for that invocation,
not for arbitrary future changes. No memory feature is required to run, deploy or recover the application.
