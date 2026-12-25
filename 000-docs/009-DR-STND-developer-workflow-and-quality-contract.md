# Developer Workflow and Quality Contract

**Original version:** 0.3.0 (October 2026 draft, with owner decisions recorded in section 9)
**Date:** 2026-10-09
**Adoption status:** The October proposal and its timing targets remain historical. Apply each dated owner decision and accepted amendment within its recorded scope. See [Finding the governing source](#11-finding-the-governing-source).
**Companion documents:** `010-DR-REFF-hook-and-memory-responsibility-register.md` (what runs, where,
and what it costs), `003-AT-ARCH-architecture.md` section "Learn and Django routing" (route ownership),
`007-DR-STND-agent-operating-charter.md` (rules for the specialist subagents).

> **Original October preparation note.** Documentation maintenance only. This document changes
> no hook, setting, workflow, service or route in this repository. Two machine-local changes outside
> the repository were made on the owner's in-chat instruction before this task's full instruction
> arrived (P1 and P3, section 7); every other configuration change it names is a proposal.
> Timing figures labelled "target" are engineering goals, not measurements or vendor guarantees.

## 1. One job per system

The rule: instructions explain the rules; Beads tracks work; approved documents record decisions;
the brain supplies scoped institutional knowledge; hooks perform small bounded actions; CI supplies
reproducible check evidence. None of them stores another's truth, and none reruns another's checks.

| System | Its one job | Where | It is not |
|---|---|---|---|
| Approved PRD, architecture, ADRs, success contract | versioned project intent and acceptance requirements with review status and stable identifiers | `000-docs/` with each document’s dated adoption and subsequent decisions | a scratchpad; an unapproved draft is not a requirement |
| `CLAUDE.md` | Claude Code's entry point: essential boundaries, canonical commands, links | repository root | a specification or a copy of managed guidance |
| `AGENTS.md` | the same entry point for other coding agents (Codex and similar) | repository root | something Claude Code reads here: with a `CLAUDE.md` present, Claude Code reads `CLAUDE.md` only (memory doc, "When Claude Code reads AGENTS.md") |
| `.claude/rules/` | scoped topic rules, if and when a topic needs one | not used yet | an access-control sandbox (rules are guidance) or a second copy of `CLAUDE.md` |
| Beads (`bd`) | task identity, dependencies, progress, evidence-linked handoffs, task recovery | embedded Dolt database; `.beads/issues.jsonl` is a passive export; Dolt history pushed to `refs/dolt/data` on this repository, **which is public**: bead titles and notes are publishable text and never carry sensitive content | a design record; a Markdown task list beside it |
| Claude native auto memory | optional local convenience for one user's working preferences | `~/.claude/projects/<project>/memory/MEMORY.md` on that user's machine (memory doc, "Auto memory") | project policy, a decision store, a backlog mirror, or anything published |
| Bob's Big Brain / Intent OS | scoped institutional retrieval; governed publication of approved knowledge | the estate's governed brain, reached read-only by `catalyst-intent-knowledge` | a session log or a place to copy into this public repository |
| Skills | reusable procedures invoked for a relevant task | installed skills | mandatory rituals after every edit |
| Hooks and settings | bounded event automation; actual runtime permissions | Claude Code settings at every scope, Git hooks, Codex hooks | test runners, workflow engines, publishing steps or product jobs |
| CI (GitHub Actions) | reproducible check evidence on pull requests and `main` | `.github/workflows/` | a deploy or release trigger; a second copy of every local loop |

**Reconciling "do not use MEMORY.md".** The managed Beads block in `CLAUDE.md` says not to use
`MEMORY.md` files. Read it as: do not create a `MEMORY.md` in this repository for project knowledge
(use `bd remember` for workflow knowledge and `000-docs/` for decisions). Claude Code's own auto
memory file lives outside the repository and may hold personal preferences. This task does not
change the auto memory setting or publish its contents.

**Enforcement versus guidance.** Instruction files and rules are context the model reads; they do
not block anything (memory doc, "CLAUDE.md vs auto memory"). Tool allowlists, permission settings,
deterministic hooks, CI and the merge guard enforce. A rule that must hold is placed in an
enforcing layer, not only written down.

### 1.1 Finding the governing source

Start with the current owner directive for the authorized initiative and actions. For business requirements use [PRD 002 §7](002-PP-PROD-product-requirements.md#7-traceability-matrix). For approvals, supersession and reserved decisions use [blueprint 011 §4.6](011-PP-PLAN-master-blueprint.md#46-controlling-decisions-and-historical-authority). For runtime delegation use [039 §9](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#9-source-and-policy-reconciliation) together with the applicable decision and service prerequisites.

Use [the working agreement](#2-working-agreement) for engineering procedure and [Beads discipline](#3-beads-discipline) for the active task and its receipts. [Register 010](010-DR-REFF-hook-and-memory-responsibility-register.md) identifies the responsibilities of hooks and memory. Installed skills and generated Beads profiles supply workflow defaults within the active authority. A permission for engineering publication grants only that scoped action. Production effects, restricted evidence access and changes to business policy require their own authority.

## 2. Working agreement

This is the single source for how work is authorized. `CLAUDE.md` and `AGENTS.md` link here.

1. The current authorized task defines scope. Ask before materially expanding it.
2. Preserve other people's and other sessions' work: never discard, overwrite or commit unrelated
   uncommitted changes; use a branch per task.
3. Publication follows the task: commit and push only the change set the task authorizes; open
   pull requests as drafts unless told otherwise; subagents never publish. Authority to commit, push
   or merge comes from the owner's instruction in the current session or from a standing grant (section 2.5). The applicable owner or maintainer profile governs Git and Dolt actions within the authorized scope.
   Managed Beads defaults apply only where no active authority has been established.
4. Never force-push, rewrite published history, or bypass the merge guard.
5. No production action, provider write, applicant contact, DNS, proxy or secret change without
   explicit, separate authorization.
6. Approvals are separate acts: approving a commit or PR, approving an architecture decision, and
   approving a production deployment are three different authorizations. A merge does not by itself
   change product policy or authorize publishing private knowledge.
7. Apply the named qualification authority to community admission (011 §4.6 and 039). Declines,
   identity disputes, legal interpretation and retention policy require the appropriate human decision.
8. Report outcomes as they are: PASS, FAIL, SKIPPED, NOT RUN or BLOCKED, never a summary that hides
   which.

### 2.1 Evidence for material claims

GitHub is the authoritative engineering report record. File each public-safe remediation report in
`000-docs/000-aars/`, index it and integrate it into main through the reviewed PR. Link the PR,
required checks, merge record, register 090 and shared Bead. Keep protected evidence under a durable
restricted reference. Engineering reports are repository-only, and each one carries the full owner report (§10). For numbered remediations from A05, provide the candidate references under §2.3 before merge. Following an authorized merge provide the path, PR URL, merge SHA
and status in the current session. Do not email reports, create email editions or attachments, or perform SMTP
acceptance or Sent-folder verification for them. Applicant correspondence and operational alerts retain their own contracts.

This section governs commits, pull requests, Beads, status updates, after-action reports and releases.
Record the requirement, Bead and observation date with each claim. Use the smallest set of primary
records that allows another authorized reviewer to check it. Record unknown or pending fields explicitly.
One row can support several claims only when it independently satisfies each row's evidence requirements.

| Claim | Minimum evidence |
|---|---|
| Implemented | Repository revision or base revision plus recoverable working-tree digest, files and line references, observed behavior, requirement, Bead and associated PR or its pending status. |
| Committed | Full commit SHA, repository, authorship, tree or diff for the stated scope, and confirmation that another authorized engineer can retrieve it. Distinguish a local commit from a published ref. |
| Merged | Approved PR, reviewed head, target branch and merge SHA. Fetch the target, verify ancestry and compare content after squash or rebase. Record the merge guard result. |
| Tested | Exact revision or tree, commands and selection, environment and versions, actual counts and results, acceptance criteria exercised, failures, skips, unrun cases and limitations. Identify fakes and the boundary they exercise. |
| Deployed | UTC deployment timestamp, environment and applicable profile, source commit and immutable image digest, migration state, and a direct verification of the running release. |
| Activated | Named feature or authority setting, dated approval reference when required, UTC observation and effective value in the deployed profile. Record relevant case or worker overrides. |
| Operationally verified | Observation window, population or sampling method and size, both successful and unsuccessful outcomes, expected and observed transitions, actor, and external-effect receipts where applicable. Record gaps and unresolved outcomes. Check milestone receipts by route, including imported members. |
| Independently accepted | A dated, attributable decision by an independent authorized reviewer covering the exact revision, criteria, evidence and open exceptions. Identify whether the decision accepts engineering integration, operational outcomes or owner remediation acceptance. |

A green health check establishes a process observation. An active case can arise through adoption or native
provisioning. To claim unattended onboarding, join the required milestones, actors and external receipts for
the same route and window. Synthetic tests, merge metadata, image provenance, configuration and process
health each support only the specific claims for which the evidence was collected.

**Completion decisions.** Record the highest claim actually evidenced for the named capability, environment and observation window. A proposed change needs a dated proposal. Local verification names the exercised boundary and its environment. Independent review identifies a separate reviewer, revision and disposition. Hosted verification requires the applicable successful checks on the candidate. Approval names the authorized decision-maker, scope and revision. Integration requires a verified merge. Deployment and activation use separate running-artifact and effective-configuration receipts. A demonstrated business outcome also needs the required case- or obligation-bound milestones, beneficiary and external observations, with interventions and unknowns accounted for. Hosted tests of a synthetic applicant may demonstrate the synthetic outcome. An operational observation can establish one live control while the broader release or business objective remains on hold.

For the bounded final numbered engineering window, retain the synchronized issue's original scope and the open recovery obligation at selection. Before independent review, run the following command on the feature checkout. Compare its fields with the original selection and follow-up, then include its output in the candidate AAR. The fingerprints bind the exact issue ID, title, description and acceptance criteria, plus the recovery assignment. Keep the primary tracker records restricted where appropriate.

```bash
python3 scripts/check_engineering_closure.py --snapshot --bead "$bead" \
  --tracker-workspace "$tracker_workspace"
```

After the exact-revision reviews, authority decision, applicable hosted gates and guarded merge, fetch main. Immediately before recording engineering closure in the synchronized tracker, run the read-only check against the same candidate report.

```bash
python3 scripts/check_engineering_closure.py --pr "$pr" --bead "$bead" \
  --candidate "$head" --base "$base" --integrated "$merge_sha" \
  --report "$report" --tracker-workspace "$tracker_workspace"
```

Use the shared tracker synchronization procedure and compare the authoritative remote revision around this check. Stop on observed divergence and preserve unique work. A later concurrent write can invalidate the result because the Git, GitHub and Beads observations and closure are separate operations. This check compares the reviewed scopes to current tracker records and verifies the merged PR, its pinned report, parent, tree and fetched and remote main. Its automatic path recognizes only the final window's engineering criteria and assigned open recovery Bead. If the selected issue requires an operational or business result, preserve the open issue until authorized independent review validates that result in its required environment. A follow-up cannot absorb an unmet criterion. Missing, changed or conflicting evidence stops closure for review. Apply existing synchronization, independently verified acceptance and cleanup requirements in §2.3.

**Owner authorization.** Record the dated owner instruction, attributable source, exact approved action
and scope, limitations, and subsequent superseding decisions. Classify each decision as **Verified**
(direct attributable instruction corroborated), **Recorded but independently unverified** (a secondary
record only), **Missing** (no supporting source located) or **Contradictory** (incompatible applicable
records). Preserve disputed and superseded decisions with dates. An agent summary does not establish
owner authority. An engineering signoff cannot substitute for a reserved legal or production decision.

**Independent review.** The owner's December 4, 2026 directive retires CodeRabbit across the estate.
Agents must neither request nor await its reviews or resolve its threads. Use the authorized independent
engineering reviewer, acceptance gates, security controls, required CI and the approved merge guard.
Record the reviewed tree, reviewer role, findings, disposition and any residual risk. Integration removal
is separately assigned.

**Publication and custody.** Public documents, issue and Beads history, PRs, commit messages and logs
may contain reviewed engineering references, synthetic results and disclosure-reviewed aggregates.
Keep applicant identifiers, private emails, agreement contents, credentials, private transcripts, sensitive
infrastructure and identifying combinations outside all public channels. Suppress narrow cells, timestamps
or intersecting categories when they can identify an applicant. Read access never grants publication rights.
Send restricted supporting evidence only to its authorized custodian or reviewer using the established channel.

Scan the **explicit files to be published** with `python3 -m config.personal_data_scan --class evidence FILE...`.
Use `--class receipt` for structured receipts and `--class alert` for operational alert text. Check diagnostics
without printing matched values. Inventory attachments and generated files separately. These classes select
inputs and output labels. A zero exit establishes only that configured patterns found no matches. Review
context, private narrative, secrets, synthesis across records and infrastructure manually. The default evidence
globs do not select every filed document. Withhold an unsafe original and publish its safe finding, reference
and restriction. A correction belongs in a dated addendum so the original remains recoverable.

**Retrieval and retention.** Use the existing restricted evidence store and shared Beads references. Identify
the original epic, document, Bead, source revision and related PR, the observation window, custodian and
artifact digest. The private locator must distinguish a delivered report, primary evidence and an inference.
A reviewer verifies access under their own authority, retrieves the artifact and compares its digest to the
index. Record denied, missing and unreproducible observations explicitly. Never put a private path, access
token or operational record in public Beads. Minimize retained data, apply the relevant authorized retention
and hold decisions, and record release or deletion in the restricted index. If the retention period, hold,
reviewer access or backup recovery is unknown, label it as such. Index restricted evidence separately from the public engineering record.

**Completion and amendments.** Link claims and evidence from the PR, Bead and AAR. Close a Bead only
when its own criteria are met. Record deployment, operational verification and independent acceptance as
separate pending states where applicable. A PR cannot contain its own future merge SHA. Use its stable PR
link while open, then record the literal SHA and verified main in the shared Bead. The merged AAR points to the stable PR record.
Record subsequent independent acceptance in the shared Bead and register. A later decision requires a dated amendment.

### 2.2 Recording consequential decisions

Use the existing decision series in blueprint 011 or its linked domain register. Before exercising a
consequential permission, record a unique decision ID, effective date, attributable decision-maker and
source of authority, retrievable primary record, exact approved scope, exclusions, conditions and expiry,
superseded decisions, verification required, and related Bead and PR. Record unknowns explicitly.
Keep private originals under a restricted locator. Link the public decision from the Bead and PR.
A citation to an agent summary can support only “recorded but independently unverified.”

Record each permission separately: investigate, design, implement, merge, deploy, activate, or perform a
specified live operation. For live operations identify the actor, allowed effects and stopping condition.
The reviewer checks the primary decision against the proposed operation and any later amendment.
An unresolved material conflict goes to the authorized decision-maker before exercising the disputed scope.

Engineers may choose naming, tests, error handling, bounded refactors and implementation parameters that
preserve approved behavior. Changes to admission, reserved judgment, agent powers, assurance or accepted
security risk, agreements, retention, irreversible effects, architectural invariants, infrastructure commitments,
production activation, employment or commercial decisions require the competent owner or legal authority.
Technical implementation, independent QA, owner authorization and acceptance retain distinct records.

### 2.3 Numbered remediation pre-merge acceptance

For A05 and subsequent numbered initiatives, implementation permission ends at a reviewed, tested, published candidate. Commit the indexed AAR on the single feature branch and open its PR. Record independent engineering dispositions, required hosted checks, candidate AAR URL, PR URL and exact HEAD in the session and shared Bead. The ordinary rule requires independent ChatGPT review and explicit owner merge authorization naming the reviewed revision. Keep the PR open and the Bead incomplete while that authority is outstanding.

A later attributable owner directive can explicitly delegate guarded integration of named intermediate initiatives for a bounded period. Record the directive reference, named sequence, designated acceptance authority, start and expiry, mandatory reviews, permitted effects and stopping point. Before exercising it, bind the independent approvals to the actual head, tree and base, verify applicable checks and disposition of blocking findings, then verify that the directive still covers this initiative at the time of merge. Stop at an excluded or final unmerged candidate, an expired grant, a material input change or an unmet condition. Obtain renewed approval for a changed candidate. An earlier window, a green suite or a Bead description cannot carry merge authority forward.

Use the existing merge guard and verify the fetched main commit, its parent and the integrated tree against the reviewed inputs. Record immediate receipts in the PR and shared Bead. A candidate cannot contain its eventual merge SHA. When register 090 is reconciled in the next authorized initiative, identify the pending row and its exact receipt at handoff. Check the fetched remote merge and shared Bead before interpreting a lagging register row. Use the next governed register change without a direct-main write or a publication solely to repeat the receipt. Follow the [sequential lifecycle](#from-selection-through-integration) before beginning the next implementation. These rules preserve the separate authority required for deployment, activation and external effects.

### 2.4 Exceptional production operators

D-10 reserves ordinary production workflow execution for the deployed worker. The bounded historical exception in 039 §7 ended with its authorized work. A coding agent may investigate read-only under its specific grant. Direct production writes require separate attributable authority, including after a session resumes. A runtime login, generated approval identifier or receipt label cannot provide that authority.

Before a permitted exception begins, attach its existing decision and Bead references to a restricted record. Identify the authorizer and primary source, responsible operator and execution mechanism, start time, expiry or completion condition, exact cases/work items and permitted verbs, exclusions, expected effects, verification, reconciliation owner and stop conditions. Confirm the operating identity through independent host/session evidence where available. Store private correlation references outside GitHub. Use the least-privileged existing authorized service or command. A bulk command is eligible only if its actual target population fits the authorization. Stop if its scope cannot be bounded to the approved cases. Keep human decisions with the authorized human and routine work with the worker. Do not reuse Bob's identity to represent a human or an exceptional operator as autonomous.

For each attempt capture UTC time, command/service and revision, effective principal, returned status, transaction or immutable business reference, resulting ledger action and independent provider receipt where applicable. Have the worker dispatch normal queued work. Record whether an effect was merely prepared, queued, dispatched, accepted, confirmed, refused or uncertain. Reconcile uncertain earlier effects before considering a fresh effect. Keep the decision-maker distinct from the person/process executing. A supplied approval reference and OS username identify a claim and mechanism; corroborate them with primary authorization and authenticated host/session records.

End the exception as soon as its work completes, the time limit is reached or the owner revokes it. Stop on changed scope, identity conflict, unexpected effect, absent evidence or a new irreversible operation. A new grant requires a new primary instruction. Reconcile actual against expected work, document unresolved effects, close the restricted receipt with independent review, and preserve immutable history. Use the existing Bead and appropriate restricted evidence store. Ordinary policy-authorized runtime work needs no case-specific operator exception.

### 2.5 Standing engineering preferences (owner, December 25, 2026)

They say how sections 2 to 10 are applied and replace none of the protections there. [Report 181](000-aars/181-AA-AACR-session-closeout-efficiency-and-milestone-2-handoff.md) has the measurements behind them.

**Sessions**

- Start a substantial initiative in a fresh session wherever that is practical. One session has one bounded objective. Its completion criteria are written into its Bead before the first change.
- Beads, project memory and the reports carry the work to the next session. What has been verified and written down is read, not investigated again.
- Don't carry unrelated operational, architectural and administrative work through one session that keeps growing. Hand over at the natural end of a piece of work.

**Independent review**

- Effort follows risk and complexity. A routine change gets one qualified independent review. A sensitive change gets the specialists it needs.
- A further round is about a named open finding. Unchanged work isn't reviewed broadly again.
- Targeted regression tests and a realistic trial of the deployment steps run before the review, so that it doesn't have to find what a test can.
- The mandatory independent acceptance and the repository, security and production requirements stay as they are.

**Development and CI**

- One feature branch at a time. The approved initiative is merged before the next one gets a branch.
- Cheap targeted tests come first, in a reproducible environment that was checked before an expensive run starts. Redundant runs of the complete suite are avoided.
- Required checks run while independent useful work goes on. Exact-revision review and the merge protections stay.
- Every report records engineering time, review overhead and avoidable repeats. The number of tests, agents, commands or documents is no measure of engineering success.

**Scope**

- Keep the business objective in view: autonomous onboarding comes first. Fix what affects the current acceptance criteria. Record every other discovery in an existing Bead and schedule it there.
- Take the smallest maintainable solution that meets the approved requirements. Avoid unnecessary infrastructure, frameworks, governance layers and administrative mechanisms.
- Keep genuine owner decisions apart from routine engineering decisions that are already delegated.

**Reporting** follows [039 section 4](039-AT-DECR-autonomous-operating-model-and-authority-matrix.md#operational-accountability-and-reporting).

**From the measurements, an engineering practice and not an owner order:** finish all texts before the branch is published. Each later sentence needs a new complete run and a new approval of the exact version.

**Standing authority.** A grant that the owner recorded as standing stays valid after a change of session, within its original scope and until its end. A grant for one action, one revision or one session ends with it. A standing grant doesn't widen section 2.4.

## 3. Beads discipline

- One bead per bounded task, under an epic; plain-English titles; claim, note milestones, close with
  evidence. Runtime verification that has not happened stays open.
- Use the installed CLI only. Never hand-edit `.beads/issues.jsonl`; the shared Dolt ref is authoritative. Publish a passive export only when it belongs to the authorized change set and has passed disclosure review. Managed `CLAUDE.md`/`AGENTS.md` blocks change only through `bd setup` (supports `--check`,
  `--print`, `--remove`).
- In a fresh session, use `bd prime` when context is missing. Check `bd where` and `bd dolt remote list` to identify the selected workspace and intended shared remote. Read the active Bead with `bd show <id>` in the synchronized project store. A local database can show the same ID and status with older instructions. If records differ, preserve unique local work and reconcile against the shared record before acting. Keep primary restricted evidence in its approved custody.
- Cross-machine history: `bd dolt push` when the task authorizes a push.
- **Public Beads (owner decision, 2026-10-09):** bead history in this repository is public and is
  permitted only for sanitized engineering work. No applicant information, private Intent OS
  knowledge, secrets, confidential documents or internal access details in titles, notes or close
  reasons. Material that cannot safely be public is not tracked here; escalate it to the owner for
  private tracking.

### Opening the shared tracker in a fresh checkout

Start from the canonical GitHub repository at the verified main revision. Record the UTC time, Git origin, HEAD/ref and the advertised `refs/heads/main` and `refs/dolt/data`. A plain Git clone can contain the exported issue files without a working Dolt database. For a **new, isolated checkout** with permission to initialize its local tracker, inspect the installed Beads bootstrap plan first:

```sh
git remote get-url origin
git ls-remote --refs origin refs/heads/main refs/dolt/data
bd --sandbox bootstrap --dry-run
```

Proceed with `bd --sandbox bootstrap --yes` only when the plan explicitly says **clone from remote**, selects database `catalyst_v2`, and its Git-backed remote resolves to the canonical `intent-solutions-io/catalyst-onboarding-v2` repository. Verify the source and refs independently. A local backup, JSONL import, empty initialization, wrong remote or existing database requires reconciliation. Preserve existing workspaces, local records and unique work. This bootstrap may write the isolated local database and refresh passive exports. It needs no push, claim or shared mutation.

After bootstrap, use `bd --sandbox --readonly where`, `bd --sandbox --readonly dolt remote list`, `bd --sandbox --readonly recall catalyst-single-active-initiative` and `bd --sandbox --readonly show <selected-id> --json`. Confirm the workspace returned belongs to the intended isolated clone and its tracker remote matches the checked source. Identify the selected issue from the current directive and corroborate it against the synchronized records, register 090, actual remote main and any open implementation PR. Inspect linked outstanding obligations and exact review/CI receipts. Recheck the remote ref after reading. A moved ref, ambiguous selection, inaccessible evidence or expired primary grant keeps the affected action on hold. A tracker summary identifies the decision to retrieve. Read authority for a fresh session does not grant implementation, merge, production or provider authority.

### Reconstructing the current state of a numbered remediation

Start with the numbered row in [register 090](090-RA-REFF-remediation-register.md). Read the original audit Bead, its related remediation Bead, the AAR and its exact-revision verification receipt. On an integrated initiative, fetch main, match the recorded merge SHA to the PR and check its ancestry with `git merge-base --is-ancestor MERGE origin/main`. Compare `git rev-parse MERGE^{tree}` with the reviewed integration tree. The commit on a squash-merged feature branch can differ from the integration SHA.

Read dated notes, close reasons and dependencies alongside the issue status. A discovery or related link records provenance. A blocking edge controls sequencing only while its underlying requirement remains applicable. When an earlier decision has been superseded, append the later authority and its scope. Preserve the original record and keep distinct operational work open until its own criteria pass.

For a release claim, identify the observed serving revision, configuration, effective capability and operational receipt separately. Keep receipt contents under their approved access controls. A fresh agent can use `bd show ISSUE --json` and `bd dep tree ISSUE` in the authorized shared tracker. Never infer deployment, delivery, provider consent, remote key custody or recovery from the issue census or a passing test suite.

## 4. Brain discipline

- **Retrieve narrowly**: only when a task needs institutional context, through
  `catalyst-intent-knowledge`, one or two keywords, cited results, sanitized summaries.
- **Propose small updates after an approved decision or a verified milestone**, never per session.
  Each candidate carries: project identifier, source (commit, PR or document id), decision or
  evidence status, scope, date, owner, supersession relationship, idempotency key. Drafts and
  experiments are marked as such.
- **Publish only through the governed route** (capture, then governance review) after
  authorization, and record the receipt. Corrections supersede; they never silently rewrite.
- No raw transcripts, no second scheduler or compiler, no brain-write access for specialists.
- Brain unavailable means a visible pending handoff, never a blocked documentation task or a
  re-run of tests.
- Knowledge refresh is not a software upgrade. CLI, skill, Beads and dependency upgrades happen only
  in a bounded maintenance PR with compatibility checks and rollback, never on session start or per
  commit.

## 5. Checks and CI

### 5.1 Canonical commands (one per check group; CI runs the same tools and versions)

| Group | Canonical command | Risk it covers | Measured locally (2026-10-09) |
|---|---|---|---|
| Markdown | `npx --yes markdownlint-cli2@0.24.2 "**/*.md"` | broken formatting that hides content | 2.1-2.7 s warm; in CI (action pinned by commit) |
| Doc index | `bash scripts/check-docs.sh index` (CI step "Every filed doc appears in 000-docs/000-INDEX.md" calls it) | filed documents nobody can find | 0.07 s; in CI |
| Agent definitions | **CI:** the step "Agent definitions stay read-only and well formed" in `ci.yml` (frontmatter parses, 14 fields, name matches file, no Write/Edit/Bash/Agent/Task/NotebookEdit/Skill granted, Agent denied, model allowed, no permission bypass). **Local, when definitions change:** `claude plugin validate .claude/agents` plus the Intent Solutions validator behind `/validate-agent` (maintainer's tooling, not vendored here) | malformed or over-privileged specialists | CI step 0.09 s locally; IS validator 2.4 s for eleven (owner-local) |
| Python lint and dependency audit | **CI:** the step "Python lint and dependency audit (ruff, pip-audit; 009 section 5.1)" in the docs job, on every pull request. **Local:** `ruff check .` (ruff 0.17.6; rules in `pyproject.toml`) and, from a virtual environment with `pip install --require-hashes --no-deps -r requirements/lint.txt`, `python -m pip_audit --disable-pip --no-deps --require-hashes -r requirements/base.txt -r requirements/dev.txt -r requirements/docs.txt -r requirements/lint.txt -r requirements/browser.txt` | undefined and unused names, import and comparison mistakes, syntax errors; a locked dependency with a known vulnerability | ruff 0.45 s over 286 files; pip-audit 4.8 s with a warm cache, 10.3 s with a fresh one, over 57 distinct locked distributions; the hash-locked tool install 21 s (2026-10-23, bead `catalyst-v2-9kg.46`) |
| Runtime tests | `scripts/test.sh` locally (a unique Compose project per run; it provisions the three database roles, then runs the suite; cleanup removes only that run's resources); CI job "Runtime checks (Python 3.14.8, PostgreSQL 16.15)" with the same digest-pinned images, aggregated into the required check | settings, start-up guards, data-model constraints, database roles and append-only protection, migrations; a skip, xfail or xpass fails the run | 130 tests, 61.2 s of tests, 88 s wall locally (2026-10-10, 1B.2 branch) |
| Secrets | **CI:** gitleaks 8.30.1 (checksum-verified download) over full Git history, redacted output | credentials in the public repository | 0.32 s locally over history; 1.1 s over the working tree |
| Sensitive content beyond secrets | `python3 -m config.personal_data_scan --class evidence` over the committed evidence set (run by the suite, so in CI; `026` section 11.2) plus manual diff review for private paths, internal access details and agreement text elsewhere | public exposure | scan 0.1 s locally; the rest manual (gitleaks finds credentials, not personal data) |
| Links and cross-references | manual check that every referenced `000-docs` file exists | dangling references | NOT MEASURED; local only |

The Markdown action in `ci.yml` is pinned to the upstream v25.1.0 commit (PR #212).
Its lock file bundles `markdownlint-cli2 0.24.2` and `markdownlint 0.42.2`.
The local command in `scripts/check-docs.sh` must use the same CLI version. Each action update
requires checking the upstream lock and synchronizing this contract and the local command.
PR #144 used action v25.0.0 and CLI 0.24.0. Earlier action v24.2.0 bundled CLI 0.23.2.
Proposal P4 tracks using one version source for local and hosted checks.

### 5.2 Skills versus test execution

- `/validate-agent`: when an agent definition changes; schema and declared-tool consistency, plus
  scoped synthetic behaviour checks when behaviour text changes.
- `/audit-tests`: assesses test adequacy for a changed behaviour or risk; not a full-estate audit
  after every commit.
- `/implement-tests`: implements approved missing regression cases; not an architecture rewrite.
- Ordinary test execution is deterministic commands. No LLM reviewer is needed to run tests.

### 5.3 Lanes (proposed)

| Lane | Trigger | Runs | Never |
|---|---|---|---|
| Documentation-only | PR touching only `*.md`, `000-docs/`, `.beads/issues.jsonl` | Markdown, index, link and cross-reference checks, sensitive-content review; agent validator if `.claude/agents/` changed | boot PostgreSQL or run product integration tests for prose |
| Developer feedback | local edit loop during implementation | changed-file lint, format, type checks and the relevant unit and regression tests | rerun unchanged exhaustive suites on every edit |
| Runtime-code PR | any change to code, tests, dependencies, migrations, CI, hooks or test selection (these are **not** docs-only) | the complete hermetic unit and PostgreSQL integration suite while it is small, plus critical safety invariants | substitute SQLite for PostgreSQL locking or schema tests; select a subset before measurement shows the need and the selection map is itself tested |
| High-risk change | schema or data preservation, auth or permissions, signing gate, inbox correlation, retry and reconciliation, provisioning | the specific invariant tests for that area, before merge | defer them to a nightly run |
| Release evidence | explicit, human-authorized release | full journey, recovery, restore, deployment and rollback rehearsal, approved provider canaries in isolated staging | real applicant email, live signing requests or production writes from ordinary CI |

**Hosted documentation lane (owner authorization 2026-12-09, bead `catalyst-v2-6dt.32.3`).** CI runs only for pull requests into `main` and pushes to `main`. The CI job "Choose the CI lane" runs `scripts/ci_lane.py` taken from the protected base (`git show HEAD^1:scripts/ci_lane.py`), so a candidate cannot rewrite the rule that picks its own lane; a base without the file chooses the full suite. The docs lane exists for pull requests only; a push to `main` is reuse or full. It applies only when every path in the tested delta (the test merge against its first parent, which must equal the PR base) is an ordinary added, modified or deleted regular file on the allow-list: Markdown under `000-docs/`, `README.md`, `CHANGELOG.md` and `CONTRIBUTING.md`. `AGENTS.md`, `CLAUDE.md`, `SECURITY.md`, `.claude/`, `.agents/`, `.github/`, non-Markdown files, mode changes, symlinks, an empty or unreadable diff, an unknown base and any classifier or API error run the full suite. Two more conditions apply. Every tracked Python or shell file that names a document path must be a docs-lane module or a reviewed entry in `REVIEWED_READERS`; an unclassified reader forces the full suite, and `tests/test_ci_lane.py` fails until it is classified. The base commit's runtime check from that commit's own main-push `ci.yml` run must be green; checks posted on the same commit by pull-request runs are ignored. Documentation is not inert (G11): the four shards then run the modules that read project documents, at least one per shard (`tests/test_acceptance.py`, `tests/test_custody_rotation.py`, `tests/test_personal_data_scan.py`, `tests/test_staff_roles.py`, `tests/test_custody_runbook.py`), against PostgreSQL, and the documentation job runs unchanged. `scripts/ci_shards.py --lane docs` requires each shard's JUnit evidence for exactly its assigned modules, every case passed once and no failure, error or skip, and writes no acceptance register. The required check names are unchanged and report a real result in every lane; the runtime job accepts the docs lane only on a `pull_request` event. The classifier cannot judge a change to `.github/workflows/`: such a change always takes the full lane, but the workflow that runs it is the candidate's own, so its safety rests on human review of the workflow diff.

**Python lint and dependency audit (added 2026-10-23, bead `catalyst-v2-9kg.46`).** One step in the documentation job, so
every pull request reports it under the existing required check and no job or check name changed (section 5.5; the
release gate's two names are unchanged). Scope: ruff's default rule set (`E4`, `E7`, `E9`, `F`) over every tracked Python
file, with `F811` ignored under `tests/` because test modules import fixtures from other test modules and then name them as
test parameters; `pip-audit` over the hash-locked requirement files (four then; five since `browser.txt`, bead `catalyst-v2-9kg.68`), reading them without installing anything and
failing on any known vulnerability, fixed or not (a waiver is an explicit `--ignore-vuln` with its reason in the
workflow). Both tools are hash-locked in `requirements/lint.txt`, compiled like `docs.txt`. Measured on the development
host: ruff 0.45 s, pip-audit 4.8 s warm and 10.3 s with a fresh cache, the tool install 21 s; at that measurement the step ran after the
runtime job. It now starts in parallel under the owner-approved 9kg.93 change below. The CI figure is on its
pull request. At `main` `c26e1c0` the default rules found 240 items: 214 `F811` (scoped out as above), 16 unused imports
(removed), one placeholder-less f-string in a migration (the `f` removed; the SQL is byte-identical), two ambiguous
names (`l` to `link`), five lambda assignments and one unused variable in tests, and one undefined name: a provisioning
retry callback read the `except` clause's variable, which Python unbinds when the clause ends; the callback runs inside
the clause today, so no behaviour changed, and the value is now bound before the callback is built. Not adopted, each
needing the owner (proposal P11): `ruff format` (234 of 286 files would change), import sorting (94 files), the `B` and
`UP` rule groups (11 items), a type checker, CodeQL.

**Targeted iteration lane (added 2026-10-23, bead `catalyst-v2-9kg.45`).** Fast feedback on a task without omitting a
test from the merge gate. The pull request's required check "Runtime checks (Python 3.14.8, PostgreSQL 16.15)" stays
the complete suite, and so does the release-candidate gate (`scripts/require_green_ci.py` reads only the two required
names); a targeted run is reported, never gated (`tests/acceptance.py` marks a selected subset "not gated").

- *Selection rule.* `scripts/select_tests.py` maps changed paths to test modules and prints pytest arguments:
  `git diff --name-only origin/main... | xargs python3 scripts/select_tests.py`. The map is derived from the code each
  time (no hand-kept list to drift): every test module's first-party imports, read with `ast` and followed through the
  test modules and helpers it imports (the fixture chains). A change under an application package (outside
  `migrations/`) selects every test module that reaches that package; a change to a test module or helper selects it
  and every module that imports it. Everything else runs the whole suite: `config/` (settings, URLs and guards load in
  every test), migrations, `tests/conftest.py`, the worker child scripts, requirements, the Dockerfile, compose files,
  `deploy/`, `scripts/`, `.github/`, prose. So does a selection above half of the test modules.
  `python3 scripts/select_tests.py --table` prints the whole map.
- *The map is tested* (`tests/test_select_tests.py`, as the "Runtime-code PR" row requires before any subset is
  selected): every test module is reachable through it; a package change selects every module whose source imports
  that package (a regex reading, independent of the `ast` walk); fixture chains are followed; unmapped paths and wide
  selections run the whole suite; the four test modules no package change reaches are pinned by name (seven more reach `applications` and `workflow` through `tests.support` since PR #88), so a new one
  is a decision. Known blind spot, which is why the lane never gates: a view reached only through a URL, a management
  command called by name, or a template.
- *Where it runs.* Locally, `PYTEST_ARGS="$(git diff --name-only origin/main... | xargs python3 scripts/select_tests.py)"
  scripts/test.sh`. In CI, the dispatch-only workflow "Targeted runtime checks" (`targeted.yml`): same digest-pinned
  images, roles and settings as `ci.yml`; a `selection` input that reaches pytest only through an environment
  variable, is validated before any other step and is split by `xargs` (never a script body); the slowest 25 tests
  listed. It adds no required check, no path filter and no change to an existing job; `tests/test_release_gate.py`
  checks that it stays dispatch-only, outside the gate's names and on the same pinned images. A dispatch needs the
  workflow on `main`, so its hosted-runner time is read off the first dispatch after merge.

**Parallel full-suite CI (owner-approved 2026-10-31, bead `catalyst-v2-9kg.93`).** The CI latency audit covered
150 Actions runs (73 CI, 73 Image, four Dependabot). Successful runtime jobs had median test time 1,617 s,
setup 27 s and machine queue 2 s. The owner approved caching scans, parallel fast checks and complete-suite
sharding; paid runners and reduced PR test selection were not adopted.

- Four standard hosted runners each have their own pinned PostgreSQL service and the existing synthetic role
  provisioning. Each collects the full test manifest, then runs every fourth sorted node, including parametrized
  instances. There is no changed-file selection, shared database, new test dependency or maintained partition map.
- The existing required runtime check aggregates the four records with `scripts/ci_shards.py`. It refuses missing
  or duplicate shards, different collections, commit/run/attempt mismatches, nonzero exits, skips, xfail/xpass,
  missing phases, duplicate executions and any acceptance case without all its evidence. Every collected test,
  including tests outside the acceptance map, must have successful setup, call and teardown exactly once.
- Only the verified union writes `register.json`, using the same serializer as a local full run. Local full runs
  and dispatch-only targeted runs keep their existing semantics. Shard artifact transport is mandatory;
  archival upload of the final register remains optional. Use **Re-run all jobs**, not failed jobs only: records
  from an earlier attempt cannot be mixed into a new proof. Artifacts include the attempt in their name.
- The existing required documentation check starts in parallel and retains Markdown, index, agent-definition,
  Ruff, dependency-audit and full-history secret checks. Both existing required check names remain unchanged;
  neither branch protection nor the release gate needs a name change. No new deployment automation is added.
- The image scan restores Grype's database cache and still checks for updates. The audit measured median database
  preparation of 83.34 s versus 1.25 s vulnerability matching; warm-cache savings must be measured after a hit.
  Shards print the slowest 25 tests so balance can be assessed from the first hosted run.

**Phone-width browser check (added 2026-10-24, bead `catalyst-v2-9kg.68`).** One real browser check of the public
applicant pages, which the screen walkthrough (`029` appendix B, GAP 6) could only read as HTML. Decision: **a
documented pre-release step plus a dispatch-only CI job**, not part of the required check. Chose that over a job on
every pull request because the check pulls a browser image of about 1 GB compressed and adds about four minutes for
pages that change rarely, while a skip cannot stand in the full suite (a skip fails the run, section 5.6).

- *What it runs.* `tests/browser_phone_check.py` (not collected by the full suite: the name does not start with
  `test_`) in a headless Chromium at 375 px (a mobile context, so the viewport declaration is honoured only if the page
  declares it) and at 1,280 px: request access in open mode and in invitation mode with the data notice, request
  received, confirm your address and its result, set your own password with its refusal and its result, withdraw and
  its result. On each page it asserts that the layout width equals the device width, that the document is no wider than
  the viewport, and that every form control is visible, inside the viewport, usable by pointer (Playwright's
  actionability checks) and reached by the Tab key; the forms are filled and submitted in the browser. Every page
  request is answered in-process by Django's test client with CSRF checks enforced, inside the test's transaction, on
  synthetic data from the existing helpers; a request for any other origin fails the test, so the browser reaches
  nothing.
- *Pins.* Playwright 1.64.1, hash-locked in `requirements/browser.txt` (compiled like `dev.txt`, constrained to it, and
  in the `pip-audit` step); the browser image `mcr.microsoft.com/playwright/python:v1.64.1-noble` by digest in the
  overlay `compose.browser.yaml`, so `compose.yaml` and the full suite are unchanged. The module refuses a client
  version that differs from the image tag.
- *Where it runs.* Locally, `scripts/browser_check.sh` (isolation and cleanup as `scripts/test.sh`; arguments go to
  pytest). In CI, the dispatch-only workflow "Phone-width browser check" (`browser.yml`) runs the same script; it takes
  no input, adds no required check and changes no existing job, and `tests/test_release_gate.py` checks that it stays
  dispatch-only and outside the gate's names. Run it before a release that touches a public template or its styles, and
  before wider enrollment (`9kg.31.10`).
- *Measured* on the development host, 2026-10-24: 6 tests passed in 118 s of pytest, 4 min 10 s wall including both
  dependency installs and the role provisioning. The check fails as it should: with the viewport declaration removed
  the phone layout was 980 px wide, and with the wrapping rule removed an unbroken 250-character link on the confirm
  page made the document 2,000 px wide; both runs failed and the restored templates passed. The hosted-runner time is
  read off the first dispatch after merge.

The map at `main` `3477231` plus this change (55 test modules), with each row's measured share of the suite from the
2026-10-23 profile (section 5.4; shares from the development-host run of the 1,452-test suite, the hosted-runner
minutes scaled to that suite's hosted run of 1,149 s; module counts are today's, test counts the profiled suite's):

| Changed path | Modules selected | Tests | Share of suite time | About, on a hosted runner | Lane result |
|---|---|---|---|---|---|
| `accounts/` | 8 of 55 | 129 | 10 % | 2 min | targeted |
| `provisioning/` | 9 | 176 | 33 % | 6 min | targeted |
| `agreements/` | 17 | 324 | 55 % | 10.5 min | targeted (module count under half; time over half) |
| `assessments/` | 27 | 622 | 62 % | 12 min | whole suite (over half the modules) |
| `correspondence/` | 39 | 1,104 | 84 % | 16 min | whole suite |
| `workflow/` | 42 | 1,191 | 86 % | 16.5 min | whole suite |
| `applications/` | 43 | 1,266 | 92 % | 17.5 min | whole suite |
| one test module that no other imports (34 of the 55) | 1 | its own | 0 to 8 % | seconds to 1.5 min | targeted |
| `tests/test_provisioning.py` (9 modules borrow its fixtures) | 9 | 176 | 33 % | 6 min | targeted |
| `tests/test_outbound.py`, `tests/smtp_server.py` | 34 | 921 | 80 % | 15 min | whole suite |
| `tests/support.py` | 46 | 1,245 | 99 % | 19 min | whole suite |
| anything unmapped (above) | all | all | 100 % | 19 min | whole suite |

**What this shows:**
the lane pays off for a change to one test module, to `accounts/` or to `provisioning/`; a change to the core packages
(`applications`, `workflow`, `correspondence`) reaches nearly every module through the journey fixtures, so the only
real lever for those is making the full run itself faster (proposals P12 and P13). The half-the-modules threshold
lets `agreements/` through at 55 % of the time; that is acceptable for a lane that never gates, and switching the
threshold to measured time is part of P14.

Measured locally on 2026-10-23: the selection for a change to `accounts/roles.py` (8 modules, 147 tests, including
the new `test_staff_roles`) passed in 721 s pytest, 791 s wall, on the shared development host under a load average
of 16 to 25, where the full suite had taken 4,478 s wall an hour earlier under comparable load: about a sixth.

### 5.4 Targets (proposed, not achieved)

Documentation lane under 2 minutes; focused local tests under 90 seconds; ordinary PR CI under 5
minutes on a named runner, with sustained runs over 10 minutes investigated. Record configured
timeout, queue time, setup time (cold and warm) and test time separately. An overrun prompts
profiling, never removed assertions, weakened thresholds, skipped legal gates or unlimited retries.

**As of 2026-10-09, measured:** one CI job, documentation-only; the last six runs on GitHub-hosted
`ubuntu-latest` took 6 to 9 seconds from creation to completion (`gh run list` created and updated
timestamps, 2026-10-09; queue and setup not separated). Earlier pipeline problems in the
first-generation repository are lessons for later lanes, not a description of this repository.

**Runtime lane, profiled 2026-10-18** (bead `catalyst-v2-egz`; `scripts/test.sh` with
`--durations=0 --durations-min=0.5` on the development host, pinned Python 3.14.8 and PostgreSQL 16.15):

| Measure | Before (main `2e48d9e`) | After |
|---|---|---|
| Tests | 919 passed; 0 failed, skipped or xfailed (the run fails on any skip) | the same |
| pytest time | 1019 s | 759 s |
| Wall time, including container start and dependency install | 1052 s | 790 s |
| Setup phases of 0.5 s or more, summed | 15 s | 13 s |
| Call phases of 0.5 s or more, summed | 472 s | 467 s |
| Teardown phases of 0.5 s or more, summed | 309 s (about 1.4 s each) | none at 0.5 s or more |

**Cause.** The fixture servers (SMTP, IMAP, evidence HTTPS, fake Documenso) ran `serve_forever` with its default
0.5 s shutdown poll. `stop()` waits for that poll, so each test with two or three servers spent about 1.4 s in
teardown. The privileged database reset itself costs about 0.12 s per test: 40 resets took 4.8 s in total. Summed over
those 40 resets, the timed parts were:

- the owner connection, 0.47 s;
- waiting for other sessions to close, 0.20 s;
- the truncate, 2.9 s;
- the protection re-check, 1.1 s;
- releasing the test's own connections and threads, 0.10 s.

These sum to 4.77 s.

**Change.** A 0.02 s poll interval in the four fixture servers. Every assertion and every database and role check
is unchanged.

**Remaining cost.** It is in the tests themselves, kept on purpose:

- migration reverse-and-reapply, 25 s and 16 s;
- the acceptance-gate self-test, 16 s;
- killed-worker and killed-collector subprocess recovery, 6 to 9 s each;
- start-up refusal subprocesses, 47 s in total.

The table counts only phases of 0.5 s or more. Its rows do not sum to the 260 s drop in pytest time.

CI on the last measured head took 15 min 51 s for the runtime job (run 39068959123, before this change). The CI
figure after this change is recorded on its pull request (#40). The 5-minute target remains unmet.

**Runtime lane, profiled again 2026-10-23** (bead `catalyst-v2-9kg.45`). Two sources, because the development host
was shared:

- *Hosted runner, `main`* (`ubuntu-latest`, job "Runtime checks", read from the run logs):

  | Run | Commit | Tests | pytest time | Per test | Job, start to end |
  |---|---|---|---|---|---|
  | 39992632511 | `f4d3eb9` | 1,353 | 1,066 s | 0.79 s | 18 min 20 s |
  | 39994957725 | `a3cf764` | 1,353 | 969 s | 0.72 s | 16 min 46 s |
  | 40008137841 | `b2d9277` | 1,359 | 1,060 s | 0.78 s | 18 min 17 s |
  | 40011063747 | `c4b0f03` | 1,385 | 849 s | 0.61 s | 14 min 40 s |
  | 40022677028 | `c26e1c0` | 1,451 | 1,149 s | 0.79 s | 19 min 41 s |
  | 40033214741 | `3477231` | 1,498 | 1,246 s | 0.83 s | 21 min 23 s |

  Against the 2026-10-18 baseline (919 tests, 759 s after the fixture-server change, 0.83 s per test on the
  development host; 15 min 51 s for the job on CI before it): the suite has grown by 63 % in tests and the time with
  it; the cost per test stays in the same range (0.61 to 0.83 s). The same suite varies by about 10 % between hosted runs (969 s and 1,066 s for
  1,353 tests). Setup before the tests (container, dependency install, roles) is 23 to 32 s per run; the docs job,
  which waits for the runtime job, 8 to 12 s; the image build and scan ("Build and scan the image", a separate
  workflow running alongside) about 2 minutes. No image is built in the runtime lane.
- *Development host*, `scripts/test.sh` with `--durations=0 --durations-min=0`, the `c26e1c0` suite plus the lint
  fixes: 1,452 passed, nothing skipped; 4,408 s pytest, 4,478 s wall. It ran beside nine other sessions' test
  containers (load average 13 rising to 30), 3.8 times its hosted time, so its absolute seconds are void and only its
  shares are used:

  | Phase | Share | Note |
  |---|---|---|
  | Call | 71 % | 3,118 s; the test bodies |
  | Setup | 19 % | 827 s; counting phases of 0.5 s or more, 18 % against 2 % on 2026-10-18 (13 s of 759 s). Led by the journey fixtures: `test_provisioning_screen` 4.9 s per test (its `released` fixture replays the applicant journey to a released address), then `test_provisioning`, `test_reminders`, `test_backup_commands`, `test_inbound` |
  | Teardown | 10 % | 446 s, about half of it in phases under 0.5 s |

  By cost class, as shares of the whole run: start-up refusal subprocesses (`test_startup`) 8 %; backup and restore
  (`test_backup_commands`, `test_restore_rehearsal`, `test_post_restore`) 13 %; database roles with the two
  migration reverse-and-reapply tests (79 s and 43 s under load) 5.5 %; the acceptance-gate self-test about 1 %. The
  slowest single test is the restore rehearsal (2.7 %). The database reset was not instrumented again; 2026-10-18
  measured 0.12 s each, part of the setup share. The log is not committed; the shares above are summed from its
  `--durations` table by phase and by module.

**Cause of the growth and what would help (not done here).** Test count, not slower tests. The setup share is the
one cost that grew faster than the suite: journey fixtures that replay an applicant's path for each test. Caching
that state per module, or building it directly instead of through the journey, is the largest repo-only saving in
reach; it changes test set-up across many modules and is a separate bead for the owner to schedule. The 5-minute
target stays unmet; only sharding (P12) brings the required check near it without dropping a test.

**Focused fixture change, 2026-11-01 (9kg.65).** The provisioning-screen module's eight next-action label cases
replayed intake, assessment, both agreements and release merely to inspect a stage and request fields. They now
construct that application state directly and retain the real database pause lookup. All parameter cases and
assertions remain; rendered-screen, permission and consequential-action tests still use the full journey.
An AST comparison confirmed that only this test's setup/signature changed semantically; other edits in the test
file are the changed-file Ruff formatting required by the owner's acceleration instruction.
Two focused local runs of the same 40 cases passed: **100.75 s before, 72.72 s after** (28.03 s, about 28% less).
This is pytest time, excluding container/dependency preparation, and is not a hosted-CI saving claim. Full-suite
CI and further fixture work remain necessary; no test was removed or made conditional.

**Lanes in CI today:**

- on every pull request, four isolated full-collection test shards feed the required runtime aggregate; the required
  documentation job (Markdown, index, agent definitions, Python lint and dependency audit, secret scan) starts in
  parallel; the image workflow builds and scans the image;
- on dispatch only, "Targeted runtime checks" (`targeted.yml`, section 5.3), never a required check.

Selection by change type exists only as the targeted lane's hint; nothing is skipped on a pull request.

### 5.5 GitHub Actions rules

**2026-11-01 image requirement:** GitHub now requires "Build and scan the image" alongside the existing
documentation and runtime checks, with the same Actions app binding and no bypass. The image workflow reports
on every pull request, including docs-only changes. Scan severity and test coverage are unchanged. The dev-box
merge guard has the same explicit three-check floor. Real draft-only probes proved scan-failure refusal and
successful reporting of all three checks on a docs-only head; the probe PR is closed unmerged. See `032` section
1.8 for the exact evidence and watchdog installation state.

- One stable required check per lane that always reports a result. Workflow-level path filters leave
  required checks pending (GitHub, "Handling skipped but required checks"); use job-level conditions
  with an aggregating job (`needs` plus `always()`) instead. Every PR, docs-only or not, produces the
  same required check name, so the merge guard never waits on a check that will not run. A cancelled,
  missing or failed applicable job is never reported as a pass.
- Cancel superseded PR runs with `concurrency: { group: ${{ github.workflow }}-${{ github.head_ref || github.run_id }}, cancel-in-progress: true }` (in `ci.yml` since 2026-10-09)
  (GitHub, "Control the concurrency of workflows"). Never on deployments.
- Avoid duplicate full runs: feature-branch pushes run through `pull_request`; `push` runs on `main`
  only (already the case).
- Cache dependencies keyed to lockfile and runtime version; never cache test verdicts.
- Public repository safeguards: no production credentials or brain access for untrusted pull
  requests; no untrusted code on a persistent privileged self-hosted runner; no `pull_request_target`
  checkout of untrusted heads; pin actions and tools when CI is implemented.
- Merges go through the estate merge guard, which requires every required check green on the exact
  head. This repository was registered in the guard's configuration (kept outside this repository)
  on 2026-10-09 with one required check, "Markdown lint and doc index check"; that registration is
  not verifiable from the repository itself.
- **Effective GitHub protection, checked read-only on 2026-10-18 (D-40):**
  - `main` has no branch protection: `GET repos/.../branches/main/protection` returns 404 "Branch not
    protected".
  - There are no repository rulesets, and `GET repos/.../rules/branches/main`, which includes any
    organization ruleset that applies, returns none.
  - Organization rulesets could not be listed: that needs the `admin:org` scope.
  - The merge guard is therefore client-side and is the only gate on merges. Anyone with write access can push to
    `main` or merge without checks. The release gates below bind only a release run from `main`; they cannot stop
    someone with write access who edits the workflow.
  - The guard registration recorded above names one required check, while CI now has two and the release gate
    requires both. Updating the registration is the owner's (it lives outside this repository).
  - **Proposed** (needs the owner, not done): a ruleset on `main` requiring a pull request, the two required checks
    and linear history, and blocking force pushes and deletion.
- **Releases** (bead `catalyst-v2-oyu`, 2026-10-18):
  - The version and changelog change is an ordinary pull request. `python3 scripts/prepare_release.py vX.Y.Z`
    writes `version.txt`, the `pyproject.toml` version and the CHANGELOG entry. It never commits, tags or pushes.
  - After that pull request merges through the guard, the Release workflow is dispatched from `main` with `version`
    set. Any other ref is skipped. The version reaches steps only through an environment variable, validated first.
    It runs `scripts/release_check.py`, which checks that the version and changelog match, that the commit is the
    current head of `origin/main` and that the tag does not exist yet. It then runs `scripts/require_green_ci.py`,
    which counts only GitHub Actions' own check runs.
  - Only then, after re-checking the tag on the server, does it call `gh release create --target <that commit>`, so
    GitHub creates the tag on the tested commit. The workflow never commits, tags locally or pushes.
  - **Proposed** (needs the owner): a protected `release` environment limited to `main` with a required reviewer.
    That is the only control that enforces this against someone with write access.
  - `dry_run` defaults to true, and the checkout action is pinned to a commit.
  - `pyproject.toml` said 0.0.0 while `version.txt` said 0.1.0 and `v0.1.0` was tagged; the two were aligned at 0.1.0 on
    2026-10-23 (a LOW finding of the 2026-10-22 audit), without a release, so the gate's two sources agree.

### 5.6 Test integrity

Tests challenge behaviour rather than restating the implementation. Fix flaky tests; a temporary
quarantine records risk, owner, expiry and replacement coverage. Security, legal-gate and
job-ownership failures stay blocking. Reports state PASS, FAIL, SKIPPED, NOT RUN and BLOCKED
separately, with command, revision, environment and actual timing. Read the logs to tell a code
failure from an infrastructure or account limit. No retry-until-green.

### 5.7 Proportionate verification and reuse

The December 5 owner directive applies to all initiatives. Sections 5.1–5.6 describe the installed gates and their history. Use this matrix to decide which checks to run during development. Existing required PR and release checks still run. Changes to mandatory coverage, rulesets or enforcement require a separately approved design with a demonstrated replacement and a fail-closed fallback.

| Changed contract | Minimum relevant verification during development |
|---|---|
| Narrative documentation | Markdown, index, relative links, disclosure review and any tests consuming the specific document. Agent definition Markdown, templates, policies, generated inputs and release manifests may affect behavior. |
| Comments or formatting | Review the complete diff and run the applicable formatter, lint and parser checks. Include behavioral tests if directives, templating, encoding or generated output could change. |
| Isolated application behavior | Focused unit and PostgreSQL integration tests through the real entry point. Inspect callers and consumers before selecting tests. |
| Cross-component or worker behavior | Exercise affected producer, ledger, registered handler, consumer and mapped business outcomes. Include relevant retry, concurrency and receipt behavior. |
| Authorization, security or identity | Test the actual allow and deny boundaries and relevant broader regressions. Use the full suite when the affected scope crosses boundaries that cannot be isolated reliably. |
| Models and migrations | PostgreSQL migration and integrity checks, deployment compatibility and realistic rollback or forward recovery. Broaden for shared models or mixed-version writes. |
| Dependencies and build inputs | Validate locks, compatibility, relevant consumers, image contents and current vulnerability evidence. Check shared dependency changes across all consumers. |
| Release candidate or uncertain scope | Full applicable regression, acceptance and release gates. Verify actual deployable digest and provenance; separate activation and operations evidence. |

When adding, moving or removing a provider write or journal writer, run `tests/test_effect_registry.py` locally. Check the registered function, its recovery classification and the source of its completion evidence.

Validate both the acceptance mapping and the separate test-selection inventory before hosted publication (tests/test_acceptance.py and tests/test_select_tests.py). Run fast local checks, inspect the complete diff, review migrations and configuration, and fix reproducible failures before pushing. Use `scripts/select_tests.py` with the repository's Python runtime as a local hint. Inspect transitive production imports, settings callbacks, model relationships, templates, migrations, worker registration, providers, permissions and the acceptance map. A directory, file count or selector result alone cannot establish impact. Missing mappings require broader coverage. Independent reviewers inspect the exact revision and existing receipts, and reproduce consequential, disputed or insufficiently demonstrated behavior. Record the reason before commissioning another full run.

**Prepublication acceptance crosswalk.** Before expensive hosted publication, run the existing collection and mapped-group checks locally for changes to tests, fixtures, the acceptance inventory or the behaviors they cover. Include the P5 and P6 completeness checks, the P1–P6 specification-to-group checks, and mapped-function resolution. Validate collected parametrized node IDs and run the changed behavioral tests through their ordinary entry points. Group these checks in the same isolated environment where practical. A new regression in a covered module must appear in its applicable acceptance group. Record the results on the existing Bead or PR. For example:

```sh
PYTEST_ARGS='tests/test_acceptance.py' scripts/test.sh
```

**Evidence reuse.** Identify the producer, passing run and actual tested Git tree (including a PR test merge), base, head, commands, manifest, environment, settings, tools, dependency locks, fixtures, migrations, workflow and acceptance definitions. Compare the entire delta. Demonstrate that the changed inputs cannot reach the specific check; include tests that read project documents. Verify artifact digests, trust, freshness and scan/advisory inputs. A changed revision label or embedded commit changes image identity. A prior scan applies to its own digest and vulnerability data. Use fresh evidence on mismatch, missing provenance, changed base with material impact, stale evidence or unknown inputs. Label the result “reused from” with the source SHA and limitations. Only actually executed checks are reported as executed.

**Bead and review evidence.** Record the change category, affected boundaries, selected checks, justification for a full run or fallback, omitted checks and evidence to reuse in the Bead acceptance criteria and PR. Prepare the complete candidate and AAR before triggering final CI. Use stable PR head/check records for results that arrive after publication. Review a proposed CI reduction against unique business assertions, security scans, main protection, exact-tree provenance, balanced shards, cancellation, cache identity and release safety. Record the approved owner of any change to enforcement.

**Efficiency scorecard.** Every AAR includes the SDLC and CI/CD efficiency section in its template. State the UTC observation window, population and sources. Use measured runner job-seconds, workflow wall time, local duration, tests and category, cache-hit denominator, cancelled/superseded spend, retained artifact bytes, and time to verified readiness where available. Record attributable usage, billed amounts, escaped defects, security findings and agent compute only where there is supporting evidence; distinguish missing telemetry, gross usage and billed net. Link the decision and future Bead when a metric suggests a change. See [096](000-aars/096-AA-AACR-remediation-a06-operator-authority-effects-and-engineering-efficiency.md) for the first December baseline.

### 5.8 Observing merge enforcement and possible evidence reuse

For the December 7 main ruleset, strict GitHub Actions checks cover documentation, runtime and image scanning. GitHub requires a PR and linear history and blocks force updates and deletion. The independent specialist decisions, owner grant, expiry, sole development slot, local worktree disposition and guarded integration still need the operator's separate evidence. Consult the current applicable rules and full ruleset, including expected check source and exemptions, before relying on this dated observation. A release-tag CI check has a separate purpose. [G11 inspection and proposed hosted control](000-aars/125-AA-AACR-g11-merge-enforcement.md)

The shadow observer compares committed Git inputs for CI research only. Keep the present required checks for every outcome. In a protected operator checkout with independently obtained Git objects and trusted Git, GitHub CLI and interpreter binaries, obtain the current base and open PR head directly from the canonical repository. Extract the observer from that accepted base to a private temporary directory outside the candidate checkout. Verify the approved policy digest from an independent trusted record before executing. Never source a PR's code, runner environment, executable paths, merge-status comments or proposed classification as authority. For example, with trusted `PR`, `BASE`, `HEAD_SHA`, `OBSERVER_DIR` and `POLICY_SHA256` already established, the read-only observer invocation is:

```sh
git --no-replace-objects show "$BASE:scripts/ci_shadow.py" > "$OBSERVER_DIR/observer.py" &&
  printf '%s  %s\n' "$POLICY_SHA256" "$OBSERVER_DIR/observer.py" | sha256sum --check --status &&
  python3 -I -B "$OBSERVER_DIR/observer.py" --base "$BASE" --candidate "$HEAD_SHA" --pr "$PR"
```

Each observation is point-in-time. A missing protected policy, changed main/PR/test merge, fork, incomplete Git graph or uncertain scope means ordinary full verification. Offline historical comparisons use `--replay` in place of `--pr` and carry no live-source assurance. An apparent new narrative report plus index and register edits still consumes fresh document, disclosure, secret, role and applicable architecture/runtime checks. A structural match gives no permission to skip a check, republish an old register with a new SHA or promote a PR artifact as a main attestation. Re-evaluate new content and external advisory inputs. A hosted merge-control or reuse change requires separate owner authorization and validation of its full trust and recovery path. [Shadow observer](../scripts/ci_shadow.py)

**Exact-tree reuse on main (owner authorization 2026-12-09, bead `catalyst-v2-6dt.32.1`).** G11 rejected reuse as it then stood. The owner has since authorized one narrow form, and the shadow observer above remains research-only and unchanged. On a push to main, `scripts/ci_lane.py` reuses a pull request run only when every receipt claim matches GitHub's own records: exactly one merged pull request against main has this commit as its merge commit, and its head is in this repository (fork heads are refused, because the head-branch binding needs a same-repository head); its head commit's tree equals the pushed tree; the latest `ci.yml` `pull_request` run for that head, in this repository with a same-repository head, completed with success, with the pull request's head SHA and head branch (GitHub empties a run's `pull_requests` list once the pull request merges, so the run is bound by its own head instead; `ci.yml` triggers `pull_request` only for base `main`, so such a run was a run against main); in that run's latest attempt the lane, four shard, runtime and documentation jobs each succeeded exactly once, every shard's full-suite step succeeded with its docs-lane step skipped, and the runtime aggregate step succeeded; the run's mandatory `ci-receipt-<attempt>` artifact records the full lane, the same run and attempt, the pushed tree and the full-suite PASS line; and GitHub's record of the receipt's tested commit has the pushed tree, the PR head as second parent and a first parent that is the pull request's base or an ancestor of, or equal to, the pushed main commit. Equal trees mean the workflow, scripts, tests, locks and fixtures are byte-identical. A docs-lane or reused run is never a reuse source. Any other answer, API or Git error, rerun with a failure or missing artifact runs the full suite exactly as before. The shards are then skipped and the required runtime job, which still runs, re-verifies the decision itself, refuses unless the plan succeeded, the shards were skipped and the event is a push to main, and writes a reuse receipt (source run, attempt, tested commit, tree and PASS line) to its job summary and artifact. The documentation job and the image workflow's build, scan and attestation run on every main push as before, so secret, advisory and image evidence stay current. Every checkout in `ci.yml` drops its credentials. The release gate is unchanged: it still requires green required checks on the exact release SHA, and on main a green runtime check means the full suite passed on that exact tree, run there or by the re-verified identical-tree pull request run. Edits to `.github/workflows/**` are outside what the classifier or reuse check can judge and rely on human review. Rollback is reverting the lane job and its branches in `ci.yml`.

## 6. Product jobs are not development hooks

The application's inbox polling, reminders, signing checks and provisioning are durable service jobs
in its single PostgreSQL job system. They never depend on a Claude Code hook, a Git hook, a CI
schedule or a terminal someone leaves open. Development subagents are not the product's
applicant-assessment agents.

## 7. Proposals (each needs separate approval)

| # | Proposal | Status |
|---|---|---|
| P1 | Remove the duplicate `bd prime` session-start and pre-compact hooks from the parent projects-folder settings | **kept** (owner decision 2026-10-09) after verifying the user-scope hook still loads Beads context; rollback copy preserved (`010` section 5) |
| P2 | Remove the mandatory-push text from `AGENTS.md` | applied in this documentation change |
| P3 | Update the parent projects-folder `CLAUDE.md` Beads wording from `bd sync` to the Dolt-remote contract | **reviewed and kept**: `bd sync` is an unknown command in Beads 1.1.x, so the old wording was wrong; uncommitted in that file; rollback copy preserved |
| P4 | One `check-docs` script called by both CI and contributors | when code tooling is introduced |
| P5 | Record the live learn proxy route table after an authorized read-only check | **done** 2026-10-09 (read-only); the detail now lives in the private operations records, `003` keeps a summary (amendment of 2026-10-09) |
| P6 | Add `concurrency` cancellation for PR runs | **done** in `ci.yml` |
| P7 | Path-scoped `.claude/rules/` for Python and migrations | when that code exists; none needed now |
| P8 | Run agent-definition validation in CI | **done**: a scoped check on every PR (0.09 s), keeping one stable required check |
| P9 | Add an automated secret scan to CI | **done**: gitleaks over full history; personal-data and private-path review stays manual |
| P10 | Decide whether bead history should stay public through `refs/dolt/data` | **decided**: public for sanitized engineering work only (section 3) |
| P11 | Widen the Python lint beyond ruff's default rules: `ruff format`, import sorting, the `B` and `UP` groups, a type checker, CodeQL | proposed 2026-10-23 (section 5.3); the default rules and `pip-audit` are in CI |
| P12 | Shard the complete suite with isolated runners and aggregate every test and acceptance case | owner-approved 2026-10-31, 9kg.93 (section 5.3): four runners, deterministic full-collection partition, existing required names retained; no merge-guard change |
| P13 | Skip the runtime job on documentation-only pull requests through a job-level condition, the aggregating docs job then accepting "skipped" for that case only | proposed 2026-10-23; superseded 2026-12-09 by the owner-authorized docs lane (section 5.3, `6dt.32.3`), which runs the documentation-reading tests instead of skipping, so the release gate still refuses `completed/skipped` |
| P14 | Promote the targeted lane: run it automatically on pull requests (as an extra, non-required signal first, or as a required check with the full run moved to merge or release), and switch its "more than half" threshold from module count to measured time | proposed 2026-10-23 (section 5.3); the full run stays the release-candidate gate in every variant; changing the full run's trigger is the owner's |

## 8. Branches and worktrees

Owner decision, 2026-10-09. The first-generation repository reached more than a hundred worktrees and
a hundred-plus local branches; this section exists so that does not happen again. The same rules are
set for every repository on the maintainer's machine through the user-level instructions.

### 8.1 Rules

1. Keep one authorized initiative, one active implementation branch and one implementation pull request.
2. Prefer the existing checkout for sequential work. A subagent does not get its own worktree.
3. Concurrent implementation needs an explicit owner exception, documented justification and return plan.
   Independent reviewers may inspect the active revision and run isolated tests.
4. Never create a branch merely to run tests; run them on the task branch.
5. No hook creates, merges or deletes branches. No automatic merging, deletion or force-pushing.
6. Before creating a branch: list local and remote branches, open pull requests and worktrees, and
   continue related work where it already lives instead of starting a parallel branch.
7. After a pull request merges, retire only branches and worktrees that are verified obsolete
   (procedure below). Never remove dirty, untracked, unpublished or otherwise unique work.
8. Record the relationships for recovery in the task's bead: branch, worktree path (or "main
   checkout"), bead, pull request and head commit.

### 8.2 Before creating a branch

Run this inventory in the authorized checkout, including on session resume. Keep pathnames, lock reasons
and private annotations in the restricted receipt. Record a UTC time, repository, observed refs and
public-safe dispositions on the active Bead. These commands inspect local state and the live remote
without fetching, changing refs or pruning a worktree.

```bash
git --no-optional-locks status --porcelain=v2 --branch --untracked-files=all
git --no-optional-locks -c diff.autoRefreshIndex=false diff --cached --name-status
git --no-optional-locks -c diff.autoRefreshIndex=false diff --name-status
git ls-files --others --exclude-standard -z
git worktree list --porcelain
git for-each-ref --format='%(refname) %(objectname) %(upstream:track)' refs/heads refs/remotes
git ls-remote --heads origin
gh api --paginate 'repos/{owner}/{repo}/pulls?state=open&per_page=100' --jq '.[] | [.number,.base.sha,.head.sha]'
```

Check staged, unstaged and ordinary untracked work in **each registered checkout**, including locked or
detached worktrees. A missing or inaccessible checkout remains unresolved. Within authorized local
roots, compare Git markers with the registered paths. For example, `find . -xdev -name .git -print -prune`
locates nested working copies on this filesystem, including a linked worktree with a `.git` file.
Verify the exact marker parent with `git -C <directory> rev-parse --show-toplevel`. An untracked
directory summary may conceal another checkout. Preserve unknown repositories, ignored work, locks
and unique changes. Record which roots, mounts or offline machines could not be checked.

Compare live main and the exact live heads with the local objects. If a necessary object or current
tracker revision is missing, keep the affected decision pending until the authorized sync or a
read-only remote comparison verifies it. Match retained refs against **all** PR dispositions by
repository, branch and commit. A matching name, closed PR, missing upstream or squash merge cannot
establish that every local change landed. For a relevant PR, use `gh pr view <N> --json state,isDraft,baseRefOid,headRefOid,mergeCommit,reviewDecision,reviews`,
`gh pr checks <N> --required` and the paginated GitHub review threads. Match check results and
independent review receipts to the actual head and applicable base under §2.3.

In the established synchronized tracker workspace use `bd --sandbox --readonly show <id> --json`
and `bd --sandbox --readonly list --status in_progress --limit 0 --json` to verify the relevant
scope, outstanding decisions, handoff and previous disposition. Follow the decision locator and verify
owner authority against its primary record under §2.2. Identify passive exports or a divergent local database without replacing them. Resume an existing
authorized initiative when its refs, tracker and review state agree. Preserve an accounted historical
ref outside the active slot. If a competing effort, unknown checkout or changed input could affect
the intended work, stop that operation and follow [conflict reconciliation](#resolving-a-conflict-or-requesting-an-exception).
A new slot requires the [verified predecessor handoff](#from-selection-through-integration) and
current scope. Record absent PRs, reviews or checks as absent at the observation time.

After the authorized new branch is created, run this check from that checkout before editing and
again before publishing the candidate:

```bash
python3 scripts/check_implementation_branch.py "$active_bead" --tracker-workspace "$tracker_workspace"
```

Set `active_bead` to the exact ID selected under the current directive, including any child suffix
such as `.12`. Set `tracker_workspace` to the established synchronized workspace containing its
own `.beads` directory. The checker reads the actual Git branch, checks both repository origins
and looks up that exact in-progress issue with read-only Beads commands. Use
`<type>/<bead-id>-<descriptive-scope>`, with `feat`, `fix`, `refactor`, `docs`, `test` or
`security` as the type. Choose a concise scope that describes the authorized change.
If the command returns nonzero, reconcile the branch or tracker selection before proceeding.
Establish tracker freshness through the existing synchronization procedure. Two local copies can
have the same origin and different contents. A matching branch and active issue establish linkage
only. Scope, actual diff, one-slot eligibility and merge authority require their own evidence.
Preserve existing historical branches under §8.3.

### 8.3 Retiring a branch or worktree after its PR merged

Retire only when **every** check passes; any failure means keep it and ask the owner.

```bash
gh pr view <N> --json state,mergeCommit,headRefName    # state MERGED
git -C <worktree> status --porcelain                   # empty: nothing dirty or untracked
git log --oneline <branch> --not --remotes             # empty: nothing unpublished
git diff --stat origin/main <branch> -- <the PR's files>  # nothing the merge left out (squash merges)
```

Then, with the owner's go-ahead or under a task that authorizes cleanup:

```bash
git worktree remove <worktree>   # refuses a dirty worktree; never add --force
git branch -D <branch>           # only after the checks above; squash merges make -d refuse
```

The remote branch is deleted by GitHub on merge (repository setting `delete_branch_on_merge`). Record
the retirement in the bead. A stash, an untracked file or an unpushed commit found during the check
is preserved first (bundle or push) and reported, not deleted.

## 9. Owner decisions recorded 2026-10-09

| # | Decision | Where applied |
|---|---|---|
| 1 | Keep the duplicate SessionStart hook removal if verified safe and reversible; review the Beads wording before accepting; preserve rollback copies; no further global changes without approval | `010` section 5 (verified, kept) |
| 2 | Public Beads history only for sanitized engineering work; escalate anything that cannot be public | section 3 |
| 3 | Lean CI: cancel superseded PR runs, scoped agent validation, secret scanning; measure, no duplicate tests | `ci.yml`, section 5, `010` section 2 |
| 4 | Read-only inspection of the live learn routing; no proxy, DNS, container, service or deployment change | `003` "Learn and Django routing" |
| 5 | Staff interface on a separate authenticated hostname with network restrictions and MFA where supported; final hostname and access method are a design decision requiring verification | `003` "Staff interface access (design)" |
| 6 | Strict branch and worktree policy, here and in every repository | section 8; user-level instructions |

## 10. After-action reports

- **When:** one when the planning phase closes (blueprint, PRD and architecture approved); one per
  epic or implementation phase; one after any incident or significant failure. Not per pull request.
- **Lane:** full nine-section AAR for phase closes and any epic with an incident; the lightweight
  lane (What, Why, Verification, Rollback, Next) for routine epics.
- **Where:** `000-docs/000-aars/NNN-AA-AACR-<slug>.md`, global `NNN` (filing standard v4.5
  §3.1.3).
- **Template:** `000-docs/000-AA-TMPL-after-action-report.md`, a snapshot of the canonical
  `/doc-filing` reference (v1.0.0, SemVer); the skill supplies the general layout; Catalyst-specific evidence, efficiency and review requirements in §§2 and 5.7 govern both lanes.
- **Evidence:** section 4 is checked against the epic's acceptance test, with links.
- **Owner report (owner decision, 2026-12-23):** every report opens with the complete report the owner reads in the
  session: what changed for applicants, in counts; what was done and what was found; what failed or was not run; and each
  open decision with a recommendation and the exact action needed. The owner never has to ask for a separate email.
  Names, case references, correspondence and other restricted evidence stay in a private companion outside the repository.
  The public report says that the companion exists.

## 11. Measured CI acceleration (2026-11-01, 9kg.95)

The owner's acceleration instruction supersedes the earlier proposed-only local formatting lane: install
`python3 scripts/install_fast_checks.py` once per clone. It chains staged-file checks through the existing
Beads hook, preserves earlier hooks, and shares its hash-locked tool installation across worktrees. Each commit
checks staged whitespace, Ruff formatting and the configured Ruff static rules on changed Python files only.
Partially staged files are checked from the index; the working tree is never rewritten. No runtime tests or
network requests run in this checker. Reinstall when the checker or lint lock changes. Ruff is static analysis,
not a dedicated typechecker. This change does not format existing untouched Python files or expand CI lint rules.

The checker rejects missing tools, staged Python symlinks and version drift. Its seven host-side integration tests
passed in 1.50 s locally, including index-versus-working-tree differences, per-file rule resolution from the staged
project root, and preservation of an earlier hook.
They run in the existing docs CI job after its lint dependencies; there is no separate runner or database.

The actual installed Beads pre-commit chain, with all three new Python files staged, took **0.28 s** wall time;
the checker itself reported **0.10 s**. This measures the real hook, not just a direct Ruff command. Larger
changes must be remeasured against the owner's approximately 10 s target.

CI shards and the dispatched targeted lane cache pip downloads with a key containing the runner OS,
architecture, Python minor and the base/dev lock hashes. The docs job has a separate docs/lint lock key. The
restore prefix permits reuse of unchanged downloads across lock updates; `--require-hashes --no-deps` still
verifies every installation. GitHub's ref-scoped cache access lets PRs restore a main cache without publishing
their cache into main. A cache miss uses the normal installation; a restored archive is never a test result or
an installed environment. Each shard retains its fresh virtual environment and isolated PostgreSQL database.

`scripts/test.sh` mounts downloads from `${XDG_CACHE_HOME:-$HOME/.cache}/catalyst-v2/pip`; override with
`CATALYST_TEST_PIP_CACHE`. A direct Compose invocation defaults to the ignored `.cache/pip` directory.
Neither the package cache nor the hook tools enter the application image's allowlisted build context.

Local setup-only comparison used two fresh containers of the pinned Python image, the same base/dev locks,
a new virtual environment each time, and one initially empty download cache: **32.44 s cold, 27.23 s warm**
(5.21 s less, about 16%). Both hash-verified installations succeeded. This includes container start and virtual
environment creation; no database or tests ran in that comparison. A focused Compose run of `tests/test_image.py`
also passed all six tests with the cache mount. These local timings are not hosted-runner timings.

### 11.1 Baseline and remaining scope

The refreshed audit used `gh run list --workflow ci.yml --limit 150` and each run's jobs API with `filter=all`:
150 CI runs, 352 job attempts, from 2026-10-26 13:38:04 UTC through 2026-11-01 04:02:22 UTC. Setup uses job/step
timestamps, refined by available logs for dependency installation embedded in static-tool steps. Queue means
job creation to start, not prerequisite-job waiting; artifact transport, cleanup and gaps are separate overhead.
One cancelled 2,400 s job has unavailable logs and an unfinished task timestamp; its task duration is unknown.

| Measurement | Before the first acceleration pass | Current evidence before the download-cache pass |
|---|---|---|
| Runner wait | Median 2 s in the refreshed 150-run window; p95 3 s, maximum 13 s | Queue is not the dominant cost |
| Runtime job | Median 1,700 s across 102 successful unsharded jobs in that window | [Main run 41271267830](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/41271267830): whole CI 653 s; four test steps 545, 566, 585, 588 s |
| Docs prerequisite delay | Median 1,696.5 s before the job was created | Median 1 s after it became independent; its own job remains about 19 s |
| Shard package installation | No download cache | Median 14 s across 43 successful shard attempts; container startup median 13 s, checkout 1 s |
| Ruff execution | Already fast | Median 0.075 s from 109 successful docs-job logs; no dedicated typechecker runs |
| Image scan | Earlier baseline repeatedly downloaded its vulnerability database | [Image run 41271491212](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/41271491212): restored database, 54 s job; Docker pip installation still 11.8 s |

These are observations across changing suites and hosted runners, not a controlled identical-commit speedup.
The cache pass still needs cold/warm CI measurements after main populates the cache. Local cache and hook
measurements do not prove hosted performance. The full suite and acceptance aggregate remain required.

Remaining work stays in 9kg.95 and 9kg.65: compatible high-performance runners with an agreed account/isolated
host and cost, fixture replay profiling, duration-aware shard allocation, and fail-closed affected checks with a
scheduled full suite. No additional paid runner, provider secret or service is required by this cache/hook pass.
The existing selection helper explicitly permits under-selection and must not be promoted unchanged to a required
gate. The owner's low-single-digit-minute target and complete acceleration instruction are not yet achieved.

### 11.2 Temporary PostgreSQL storage (2026-11-01, 9kg.95)

The existing runtime shards and manually dispatched targeted job mount PostgreSQL data on a temporary in-memory
filesystem, matching the local Compose approach. The CI mount is limited to 1 GiB; space is consumed as data is
written, not reserved in advance. PostgreSQL `fsync`, `synchronous_commit` and `full_page_writes` remain enabled.
Every job still owns a fresh database and executes its existing tests. Production storage is unchanged.

A sequential local comparison used the same revision, pinned images, warmed download cache and 41 unchanged tests:
all 40 provisioning-screen cases plus the real backup/restore rehearsal. Both runs passed and cleaned up their
owned resources. The only database configuration difference was data storage; all three durability settings were
read back as enabled in each run.

| Measurement | Docker data volume | In-memory data filesystem |
|---|---|---|
| Pytest execution | 158.07 s | 127.26 s |
| Sampled database-container memory high | 164.5 MiB | 204.0 MiB |
| Data directory after tests | 79 MiB reported | 79 MiB reported |
| Result | 41 passed | 41 passed |

This local sample saved 30.81 s (19.5%); it is not a guarantee of hosted-runner savings. The memory samples are not
a full-suite peak measurement. A separate Docker probe verified the candidate mount's filesystem type and exact
1 GiB size. The change adds no runner, service account, secret, job or paid capacity; it trades temporary runner
memory for disk writes. Exceeding the filesystem limit fails the job rather than silently omitting tests.

Hosted comparisons belong to `9kg.95`. Earlier identical-runtime runs already showed substantial variability:
PR #188's four test steps took 466/572/753/586 s, while documentation-only PR #189 took 650/477/487/691 s.
Their per-shard queues were 2 s throughout. Neither a single faster run nor ideal shard balancing proves a
repeatable saving; complete test and acceptance coverage remains the required result.

## Owner governance for sequential development (2026-12-04)

This section governs future Catalyst development across people, agents, sessions, machines, branches and
worktrees. The owner directed its inclusion during the independent audit. Track deployment, activation and
production verification independently of implementation merge. Historical decisions and historical work
are evaluated against the rules then in force.

### Session preflight and conflicts

Before modifying code, identify the authorized Bead and verify branch, worktree and uncommitted status,
remote main and other remote heads, open PRs, related Beads, unresolved reviews, required CI and the relevant
owner approval. Use the [read-only inventory in §8.2](#82-before-creating-a-branch). Preserve unique local work. An existing initiative resumes when
the next session starts. If branches or worktrees conflict, stop implementation, inventory them and present a
reconciliation plan. Research and planning can be recorded in Beads during a block. A disconnected machine
may have unpushed changes that a remote preflight cannot see.

### Resolving a conflict or requesting an exception

Record the conflict on the active Bead and link any affected PRs. Identify the observed time, the
initiatives, affected refs and revisions, dirty or unique work, and the concrete overlap in scope,
migrations or verification. Record what remains unknown. Preserve competing work in place while the
maintainer checks whether the authorized initiative can resume serially. A retained historical worktree
can stay in place when its disposition and separation from the active initiative have been verified.

If an emergency requires a departure, apply [the consequential decision record](#22-recording-consequential-decisions)
before starting it. Give the owner the serial option, the need for the exception and its risks. Record
the owner's attributable grant, its effective time, who may act on which initiatives, branches or PRs,
the specific allowed overlap, exclusions, stop conditions, expiry or completion condition, and who
will restore the single slot. Pending, denied, expired or revoked requests leave the normal rule in
force. Recheck the grant before each exceptional operation. A material change to scope or inputs ends
work under that grant until the owner decides again. Merge, deletion, release and production actions
remain subject to their own authority and safeguards.

At expiry, revocation or completion, stop exceptional operations. Record the actual refs, work and
results alongside the decision. Account for unique changes and remaining obligations with their owners.
Verify the integrated main and relevant dependencies, the disposition of each temporary branch, worktree
and PR, and the one authorized slot before resuming ordinary implementation. When evidence is missing,
record the unresolved conflict and keep the affected work paused. Do not infer consent from later integration.

### From selection through integration

1. Select the authorized Bead. Confirm the previous initiative has finished and synchronize with main.
2. Create one branch for the initiative and one implementation PR. Use
   `<type>/<bead-id>-<descriptive-scope>`, with feat, fix, refactor, docs, test or security as appropriate.
3. Implement only the authorized outcome. Complete tests and documentation. Record actual commands and results.
4. Make atomic Conventional Commits and use the project PR template to provide a complete engineering handoff.
5. Obtain independent review, resolve blocking findings, verify required CI and record required owner approval.
6. Use the [exact-revision acceptance and merge procedure](#23-numbered-remediation-pre-merge-acceptance). After verifying the resulting main, record the acceptance and merge evidence, record the authorized Bead disposition, and synchronize the shared tracker. Close a completed initiative only when its criteria are met. Where the owner accepts an engineering milestone and explicitly carries operations on the same open Bead, record the remaining work, its owner and its limits. An unmet engineering acceptance criterion still blocks the handoff.
7. Retire the integrated branch and its worktree under the applicable deletion authority, preserve unique work and resynchronize main. Before taking the next slot, verify the predecessor’s shared acceptance and closure or authorized carry-forward, branch and worktree disposition, current main and absence of a competing implementation PR. Record the actual sequence and any discrepancy. If production verification is an acceptance criterion, retain the initiative until that evidence is recorded.

**Ordinary integration preflight.** Repeat the single-slot inventory immediately before marking the selected PR ready and invoking the existing merge guard. Another PR or a new base can appear after the branch-opening preflight. From the checked-out candidate run:

```bash
python3 scripts/check_integration_slot.py --pr "$pr" --bead "$active_bead" \
  --base "$approved_base" --candidate "$reviewed_head"
```

The checker reads every page of open repository PRs, requires the sole ordinary candidate on the selected canonical branch, and compares its exact base/head to live main and the local commit. A second PR, changed base or unavailable inventory stops this ordinary route. Preserve both efforts. If an additional PR is unrelated or explicitly covered by a prior, current, scoped owner exception, establish that fact under the [conflict procedure](#resolving-a-conflict-or-requesting-an-exception) and verify the specific route and return conditions. There is no routine override. Include the decision and actual pre-merge observation in the existing PR receipt. The read cannot atomically lock GitHub against a later PR opening and does not see unpublished work; retain §8.2 preflight, the existing exact-head guard, full applicable checks and verified integration.

Inspect newly shared migration numbers before independent review. The local form compares immutable trees and can run before PR publication:

```bash
python3 scripts/check_integration_slot.py --migration-review-only \
  --base "$approved_base" --candidate "$candidate"
```

For Catalyst's conventional app migration directories, the tool identifies a numeric group only when the candidate introduces a new member and that group has multiple filenames in the same app. This is a review signal. An explicit Django merge can legitimately join siblings. Inspect the dependency edges, actual Django conflict/leaf results, migration order and any required PostgreSQL effects or recovery controls. Include the exact `[group: ...]` marker(s) printed by the tool in the candidate's normal Migration handoff, with `[Django graph PASS: receipt:<id>]` and `[PostgreSQL PASS: receipt:<id>]` pointing to the actual verification for these inputs. Independent reviewers must open the evidence and verify the resulting graph, real database scope, positive disposition and any remaining release limitations. The final check refuses a missing, inconsistent or differently scoped handoff. It compares the committed AAR with the pinned PR and checks for the evidence locators; the enclosing exact review and required hosted verification establish their applicability. An unresolved conflict or unavailable proof stays held. Preserve earlier accepted siblings and names in unrelated apps. The ordinary pre-merge invocation repeats the filename signal. Existing Django migration, application and database checks continue to decide their own invariants.

Parallel feature branches, stacked or concurrent implementation PRs, hidden worktrees, unrelated changes,
competing agent implementations, premature Bead closure, and direct-main or review/CI bypass are prohibited.
A draft PR is a handoff for review. An independent reviewer may inspect the active branch and run isolated
tests. An emergency exception requires explicit owner authorization, recorded justification and a return path.

### Commit and review evidence

Use an imperative Conventional Commit subject. The body records Why, What, Architecture, Verification,
Risk and rollback, and Refs. Explain business need, changed invariants, observed check results, migration
or irreversible effect implications and the associated Bead, decision and PR. Preserve agent attribution.
Keep personal data, private operational details, credentials and unverified approval claims out of history.
Reconcile temporary checkpoints into meaningful work without rewriting shared history.

Before publishing a governed candidate, check every proposed source commit against the exact
verified base and candidate head in a checkout with complete ancestry:

```bash
python3 scripts/check_commit_evidence.py --base "$base_sha" --head "$candidate_sha" --bead "$active_bead"
```

Supply full commit IDs. Each commit needs an imperative Conventional Commit subject, its six
populated evidence fields and the exact active Bead in Refs. Use concise entries for a purely
editorial correction, such as "Unchanged" for Architecture and a record of the actual proofreading.
For a consequential change, explain the affected invariants, evidence, effects, failure and rollback
limits. Assess the substance of the change, including policy documents, templates, hooks and CI.
A filename or `docs` subject cannot determine its impact.

Record `Prepared-by` for the actual human or agent that prepared the change and `Directed-by`
for the directing decision or authorized remit. A human acting under an established remit can say
so. Identify missing direction explicitly and resolve any required authority before acting. Preserve
Git's original author and committer. Co-authorship, human direction, independent review and explicit
authorization have different evidence. Link independent reviewers' decisions and authorizations to
the actual revision in the PR and shared Bead. Never fabricate an approval to populate a field.

The checker enforces the subject form, field presence and Bead link across the entire source range.
The reviewer checks the imperative wording, factual evidence, actual attribution, adverse effects
and adequacy of the commit record against the diff. If a squash alters the public message, retain
the reviewed source range, integrated commit and tree comparison in the PR and shared Bead. A
message discrepancy calls for an attributable correction or linked explanation. Preserve published
history. This procedure does not install a hook or change Git configuration.

The PR must explain business justification and scope, trace requirements and permissions, discuss actual
implementation and architectural impact, alternatives, commands, review findings, limitations, security,
privacy, deployment/activation, irreversible effects, rollback, acceptance and remaining work. Check merge
readiness against the approved Bead. A generated summary alone does not satisfy the handoff.

For a small editorial handoff, use concise, reasoned dispositions. Changes to governing text,
templates or tooling can affect controls and merit a consequential review even when only a few
lines change. For consequential work, identify the business acceptance criteria, affected
invariants, alternative considered, actual local evidence and any broader failure or unrun
check. State migration and privacy implications, deployment and activation prerequisites, rollback
and the owner of uncertain external effects. A missing receipt or unknown prerequisite retains
the appropriate hold. Keep applicable open work visible without declaring delivery or completion.

A client that supplies its own PR body bypasses GitHub's template. For a final numbered candidate,
check the actual body that will be published, after the reviewer has the exact commit. Supply its
expected base, head, Bead, repository-relative AAR path and merge route under §2.3:

```bash
python3 scripts/check_pr_handoff.py --body "$body_file" --base "$base_sha" --head "$candidate_sha" \
  --bead "$active_bead" --report "$report_path" --merge-route "$merge_route"
```

Use the PR template's wording to bind the visible implementation Bead, previous integrated main,
reviewed candidate HEAD and tree to their exact values. The first nonempty line must be the
standalone candidate-report link shown in the template, pointing to the AAR at the full candidate SHA.
Populate the six visible disposition fields from the committed AAR's `## PR handoff` section.
Use one labeled line per field and retain the same wording in the PR body. Record one merge route, using
`owner-exact`, `delegated-intermediate` or `reserved-stop` as applicable. A route describes the
decision path. Independent review must check its primary authority, time and scope. Record pending
hosted checks accurately at publication and add the actual results to the existing exact-revision
PR receipt and shared Bead when complete. Preserve restricted evidence in its approved store.

### Handoff and reporting

When the active initiative is interrupted, append a dated, public-safe handoff to its existing synchronized Bead. Record the time and disposition of any attempted synchronization. A local-only record must remain identified as local until an authorized successor can retrieve it. Use the original task and decision locator, preserve earlier observations, and keep detailed paths, uncommitted source, applicant history and authority transcripts in their existing restricted locations. Publish engineering AARs under §2.1.

| Handoff field | Evidence the next operator needs |
|---|---|
| Selection | Original objective, acceptance criteria, current Bead, related unresolved obligations and the one selected implementation branch. |
| Location and inputs | Main or linked checkout and its restricted locator, worktree/lock disposition, exact HEAD, recorded base, live main and feature ref or verified absence at a stated time. Record whether unpublished commits are recoverable on this machine, on the authorized remote or from an approved protected source. |
| Uncommitted changes | Separate staged, unstaged, ordinary untracked, unmerged, nested/locked and otherwise unique work. Record the authorized location and recoverability, including unknown or inaccessible material. Preserve the original checkout and index. Identify any uncommitted inputs actually covered by a test and how an authorized reviewer can establish the same bytes. |
| Progress and outstanding work | What was implemented, which defects remain, failures or unknown external effects, responsible role and smallest next safe action. State whether that action is source inspection, implementation, independent review, waiting, reconciliation or a reserved decision. |
| Review and verification | PR number/URL and exact head/base or dated absence, draft/open/merged state, reusable test commands and their input/environment/results, unrun checks, outstanding threads and exact-revision independent decisions. Distinguish local evidence from hosted results. |
| Authority and restrictions | Attributable primary decision locator, permitted actions, actor, exclusions, expiry/revocation and required independent review. State any release HOLD, applicant/provider restrictions and required reconciliation before retry. Closing, merging or deployment each needs its own applicable authority. |

At interruption and resume, run the existing §8.2 preflight in the relevant registered checkouts, including its remote PR and tracker checks. This local read supplements it with a path-free inventory for one checkout:

```bash
python3 scripts/handoff_state.py "$active_bead"
```

The output records HEAD, cached main, branch-to-Bead match, linked/locked status, staged/unstaged/ordinary untracked counts, unmerged entries, nested untracked worktree or opaque directory counts, limited-visibility index entries and a digest of index entries. Refresh or independently read the live main and exact PR before making an integration decision. Keep repository names or protected path details out of the published inventory. Use the private, per-path §8.2 inspection for unregistered checkouts, submodules, ignored material and inaccessible directories. None of these observations copies the working tree or grants permission to read private content.

A changed index digest invalidates a claim that precisely the same staged input was tested. The same digest and counts cannot authenticate working or untracked bytes. Where necessary, compare the exact already-authorized input and independent verification receipt in protected custody or rerun the affected check. If the original machine or required evidence is unavailable, record its custodian and preserve the affected work pending retrieval. A clean clone or matching commit cannot replace the previous index, stash, untracked files or a separate worktree. Avoid reset, stash, cleanup, checkout replacement or publishing unreviewed material to make the states agree.

Resume only the existing authorized initiative. If its head, base, active worktree, PR, approvals or scope changed, preserve the discrepancy and reconcile it before reusing verification or taking the affected action. If no PR existed, check for later publication before opening one. If a draft already exists, return to that PR. If approved work is already merged, verify the integrated parent, tree and tracker disposition before handling closure or branch retirement. Missing, expired or revoked authority leaves only independently permitted inspection and preservation. Do not replay an uncertain external effect. Confirm that the shared tracker and remote have not changed since inspection before acting.

### Operational dependencies during sequential remediation

Record engineering implementation, independent review, merge readiness, production release readiness, deployment, capability activation and operational verification separately. Record any required physical owner action and any external provider or custodian dependency with the evidence and responsible actor. Continue unrelated authorized work on the current branch. A remote operation needs the same authority and custody protections as an in-person operation.
