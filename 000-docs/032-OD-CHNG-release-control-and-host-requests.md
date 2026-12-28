# Internal launch: release-control and host requests

Apply the [material evidence requirements](009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims) when recording a release, effective activation or production outcome.

| Field | Value |
|---|---|
| Document | `032-OD-CHNG-release-control-and-host-requests` |
| Version | 0.3.0 (2026-10-29: section 1 step 2 applied on the owner's direction; first preflight run recorded in section 2.3) |
| Status | **PROPOSED.** Three change requests for the owner. Writing them authorizes nothing. The GitHub protections are executed by the owner's own hand (`030` Q7, Q9); the preflight and host preparation each run only under the owner's recorded host go (`030` Q9). No agent session runs any step marked "owner". |
| Owner | Jeremy Longshore |
| Beads | `9kg.35`, `9kg.36` (release control); `9kg.42` (read-only host preflight); `9kg.28` (host preparation); related: `9kg.25` (PR #103, merged as `e9193db`), `9kg.60` (PR #106, `7aed4ac`), `9kg.69` (PR #104, `0691e02`), `9kg.70` (PR #105, `4fc527a`), `9kg.72` (PR #107, `0211ce9`), `9kg.31.11` (open) |
| Inputs | `009` sections 2, 5.5 and 8; `026` sections 3 to 9 and 16; `027`; `029` sections 6, 7, 12 and 13; `030` Q1, Q7, Q9, Q10; `scripts/apply-github-protections.sh`; `scripts/host-preflight-read.sh`; `.github/workflows/`; `deploy/staging/compose.yaml`; code at `main` `2a19730` |
| Companion | `031` (the owner decision package; its section 8 lists the conflicts these requests depend on) |
| Classification | Public repository. Secrets by name only, never values. No host name, address, private path or named holder: those live in the private operations record. |

## 1. Release control (`9kg.35`, `9kg.36`)

### 1.1 What the protections are for

Nothing reaches `main` without a pull request and the exact required checks, and no deploy credential exists outside
the protected `release` environment. The protections land before any deploy credential is created (D-49, P6-D-5;
`030` Q7).

**The merge guard is not server-side enforcement.** `safe-merge` runs on the owner's machine. It refuses a merge
unless every registered check passed on the exact head, but it binds only someone who uses it. Until October 29, 2026
anyone with write access could push to `main` or merge without checks. Since then the ruleset `main-protections` refuses
both for everyone, and since November 1 the image scan is the third required check (section 1.8). Only a GitHub ruleset
and a protected environment are enforced by GitHub itself.

### 1.2 The intended controls

: The intended GitHub controls, from `9kg.35`, `9kg.36`, `009` section 5.5, `026` section 9 and `030` Q7.

| Control | Intended value | Source |
|---|---|---|
| Ruleset on `refs/heads/main` | name `main-protections`, enforcement active, **empty bypass list** | `9kg.35`; the script |
| Pull request required | yes; 0 approving reviews (one maintainer: a required approval would deadlock); stale reviews dismissed | `9kg.35`; `029` section 16 |
| Required status checks | "Markdown lint and doc index check" and "Runtime checks (Python 3.14.8, PostgreSQL 16.15)", both pinned to the GitHub Actions app; strict (up to date with `main`) | `9kg.35`; the script |
| The image scan in the required contract | "Build and scan the image" added as a third required check (fixable high and critical fail; D-K) | `9kg.36`; the script's `--with-scan` |
| Linear history | yes (merges are squash merges) | `9kg.35` |
| Force-push and deletion of `main` | refused | `9kg.35` |
| `release` environment | deployments from `main` only; the owner as required reviewer, recorded as not independent; self-review allowed; a wait timer; administrators cannot bypass | `9kg.35`; the script |
| Deploy credential trust | bound to the `release` environment claim and the `main` ref; created only after the readback passes | `9kg.35` acceptance; `026` section 9 |
| Merge-guard registration | names every required check (two, then three with the scan) | `9kg.35`; kept outside this repository |
| Agent sessions | a scoped token: contents, pull requests and checks; no administration, environment approval, secrets or Actions variables | `030` Q7 sub-decision 1 |
| Change control | a ruleset change raises an alert and needs a record within a day; an emergency bypass procedure is recorded in `009` section 5.5 | `9kg.35` acceptance |
| Repository move (`9kg.4`) | after the launch's observation period or never; every readback repeated after a move or a visibility change | `030` Q7 sub-decision 2 |

### 1.3 Owner-run actions, in order

Preconditions: the owner's own GitHub credentials in the owner's own terminal; no agent session running while the
owner acts; no deploy credential exists yet. **Not met today (readback of 2026-10-27, section 1.8):** agent sessions
on the dev box use the owner's own `gh` login, a classic token with the `repo`, `workflow` and `delete_repo` scopes
and administrator permission on this repository, which every session can read. The privilege boundary is therefore
not a token setting alone: every GitHub credential the agent's operating-system user can read must lose
administrator rights on this repository (step 3).

`REPO` is always passed explicitly to the script, for this repository as well. Every `gh` command names its target
with `--repo`. Every push in section 1.6 runs from a fresh clone of the disposable repository whose `origin` was
checked first.

**Emergency bypass (written into `009` section 5.5 before step 2).** The bypass list is empty, so nobody can merge
around a check that never reports. The escape is the owner, as administrator, setting the ruleset's enforcement to
`disabled` (never deleting it), doing the one change, setting it back to `active`, re-reading R2 and R3, and recording
the reason within a day. That is the only sanctioned path.

1. **Stop every agent session** on the dev box. None runs again until step 3 is done.
2. **Protect this repository first** (settings only; it touches no history, and from here on a mistaken push or merge
   against `main` is refused). Dry run: `REPO=<this repository> EXPECTED_LOGIN=<owner login>
   scripts/apply-github-protections.sh`. Then the same with `--apply`. It creates or updates the ruleset, upserts the
   environment and its `main` branch policy, reads back and asserts: bypass actors 0, enforcement active, the
   required checks exactly as intended, the deployment branch policy exactly `main`, and the five rule types
   effective on `main`. A failed assertion exits non-zero: stop and fix.
3. **The privilege boundary (owner).** Issue a fine-grained token for agent sessions, limited to this repository:
   contents and pull requests read and write; checks, commit statuses, actions and metadata read. No administration,
   environments, secrets, variables, deployments or webhooks. Pushing a change to `.github/workflows/` also needs the
   workflows permission: either grant it and record the residual, or have the owner push workflow changes. Then
   inventory and remove or neutralize every other GitHub credential the agent's operating-system user can read:
   - the `gh` login (`gh auth logout`);
   - SSH keys registered to the owner's account (an SSH push authenticates as the owner);
   - `GH_TOKEN` or `GITHUB_TOKEN` in shell profiles or agent settings;
   - git credential stores;
   - any token in an encrypted file the dev-box key can decrypt. The owner reads that token's permission on this
     repository (R11 under it, never printing it). If it reads `admin` or `maintain` true, the owner either
     neutralizes it or records an explicit acceptance of that residual in section 1.8; step 8 waits for that record.

   Running agent sessions as a separate operating-system user that can read none of these has the same effect. Either
   way it reaches every repository the dev box works on, not only this one. **Done when** all of these hold:
   - R11 under the agent's token reads `admin` false and `maintain` false;
   - for each SSH key the agent's user can read, `ssh -i <key> -T git@github.com` does not authenticate as the owner;
   - R11 under each other readable token reads `admin` false, or its acceptance is recorded.

   From this step on, the owner's administrator login never returns to the dev-box user: steps 4 to 8 run from a
   machine or account the agent's user cannot read. If the owner logs in on the dev box anyway, they log out before
   any agent session starts, and repeat this step's checks. Record the token's expiry, never its value. **Residuals, recorded, not fixed here:** `contents: write`
   lets an agent create tags and releases and push or delete branches other than `main`, and no tag ruleset exists.
4. **Prove the definition on the disposable repository** (section 1.6). Create it, clone it fresh into an empty
   directory, check that `git remote get-url origin` names it, then apply with `REPO=<org>/<disposable>
   EXPECTED_LOGIN=<owner login> scripts/apply-github-protections.sh --apply`. Run the equivalence check against this
   repository **before any probe**, then probes P1 to P6 there.
5. **The merge-guard registration** (outside this repository): name both required checks. Confirm with probe P0.
6. **The image scan (`9kg.36`).** Re-apply with `--with-scan` here, then on the disposable repository. Repeat the
   equivalence check, then add "Build and scan the image" to the merge-guard registration. The image workflow has no
   path filter, so the job reports on every pull request, docs-only included (`009` section 5.5's rule). Run probes P7
   and P8 here, and P1 again on the disposable repository.
7. **Record.** Paste the readback, the equivalence comparisons and each probe's result into section 1.8, and through
   a docs pull request into `009` section 5.5. Update the header comment of `.github/workflows/image.yml`, which still
   says "Not a required check". Close the probe pull requests and delete the disposable repository.
8. **Only then** may a deploy credential be created, bound to the `release` environment claim and the `main` ref
   (section 1.2), as part of host preparation under its own go.

Stop conditions for the whole procedure:

- any readback assertion failing, here or on the disposable repository;
- R11 under any token the agent's user can read, or the SSH test for any of its keys, still showing owner rights,
  with no recorded acceptance;
- any equivalence difference;
- a probe whose remote or `--repo` is not the disposable repository;
- any probe not refused;
- any prompt to dispatch `release.yml`.

R4 unreadable (the current token lacks `admin:org`; organization rulesets may not exist on the organization's
current plan) is recorded as NOT RUN (scope) with that limit, not as a pass.

### 1.4 Effective-rule readback (read-only)

Each line is a read. `REPO` is `intent-solutions-io/catalyst-onboarding-v2`.

: Readback commands and the expected answer.

| # | Read | Expected |
|---|---|---|
| R1 | `gh api repos/$REPO/rulesets` | one ruleset, `main-protections` |
| R2 | `gh api repos/$REPO/rulesets/<id>` (the full object; the list omits `bypass_actors`) | enforcement `active`; `bypass_actors` an empty array; `current_user_can_bypass` not `always`; include `refs/heads/main`; rules deletion, non_fast_forward, required_linear_history, pull_request (0 approvals), required_status_checks (strict, each check with the Actions app's integration id) |
| R3 | `gh api repos/$REPO/rules/branches/main` | the same five rule types in effect, including any organization ruleset that applies |
| R4 | `gh api orgs/intent-solutions-io/rulesets` | the organization's rulesets; needs the `admin:org` scope; if unreadable, record "NOT RUN (scope)" |
| R5 | `gh api repos/$REPO/branches/main/protection` | 404 (classic branch protection is not used; the ruleset is the control) |
| R6 | `gh api repos/$REPO/environments` and `.../environments/release` | `release` present; protection rules include required reviewers (the owner) and the wait timer; administrators cannot bypass; a custom branch policy |
| R7 | `gh api repos/$REPO/environments/release/deployment-branch-policies` | exactly one policy, `main`, of type branch |
| R8 | `gh api repos/$REPO/actions/secrets` and `.../environments/release/secrets` (names only) | no deploy credential yet; any name present is explained in the record |
| R9 | `gh api repos/$REPO/actions/permissions/workflow` | default workflow token read-only; workflows cannot approve pull requests |
| R10 | `gh api repos/$REPO/collaborators --jq '.[].role_name'` | one administrator; everyone else read-only (logins stay in the private record) |
| R11 | Under the agent session's token: `gh api repos/$REPO --jq .permissions` | `admin` false, `maintain` false |
| R12 | The token settings page (the owner, by eye) | the scoped permission set; record the token's expiry, not its value |
| R13 | The merge-guard registration file (the owner) | every required check named |

### 1.5 Bypass review

Answer each with yes or no, and a note, in section 1.8.

1. Is the ruleset's bypass list empty, and does `current_user_can_bypass` read anything other than `always` for the
   owner?
2. Do any organization rulesets or organization-level bypass actors apply to this repository (R3, R4)?
3. Can administrators bypass the `release` environment's reviewer rule (`can_admins_bypass` false)?
4. Are there any other environments, deploy keys, or repository or environment secrets that could deploy?
5. Does any workflow use `pull_request_target`, a self-hosted runner, or a token with write rights on untrusted
   heads (`009` section 5.5)?
6. Who besides the owner holds write, maintain or admin access?
7. Residuals, stated and accepted, not fixed by any setting:
   - The required checks are pinned to the GitHub Actions app, not to a workflow file. A pull request that edits a
     workflow can emit a job with the same name. Accepted with one maintainer, reviewed at merge.
   - The owner, as administrator, can edit or disable the ruleset. Only change control (an alert and a record) can
     catch that. **No ruleset-change alert exists yet** (missing; see section 1.7).
   - The environment reviewer is the same person who merges; the force-command on the host, which takes the commit
     and digest from the owner's recorded go, is the real second key (`9kg.35` notes).
   - Rulesets and environment reviewers lapse if the repository becomes private on the current plan.

### 1.6 Refusal probes (owner-run, never against this repository's `main`)

**Rule.** No probe pushes to, force-pushes, deletes or merges into this repository's `main`. No probe dispatches
`release.yml`, which publishes a release and tags `main`. No probe creates a deploy credential. A probe that would
change `main` if a control were missing runs only in a disposable repository that carries the same controls. On
this repository, the evidence is the effective-rule readback (section 1.4) plus probes that cannot change anything.
A probe that is not run is reported NOT RUN, never PASS.

**The disposable repository (owner).** Create a new **public** repository in the same organization, because
rulesets and environment reviewers on a private repository need a paid plan and would not be equivalent. Give it a
throwaway name, recorded in the private operations record. It holds one commit: a README and one workflow,
`probe.yml`. That workflow runs on `pull_request` with the types `opened`, `synchronize`, `reopened` and `labeled`, and
has three jobs, named exactly "Markdown lint and doc index check", "Runtime checks (Python 3.14.8, PostgreSQL
16.15)" and "Build and scan the image". Each runs a single `sleep`, then `exit 0`, or `exit 1` when the pull request
carries a `fail` label. The third job is there so that the `--with-scan` contract also reports. The repository has no secrets, variables, deploy keys, webhooks, release
workflow or other collaborators. Apply the same definition as step 4 of section 1.3 says.

**Equivalence check before any probe (read-only; repeated after every apply).** Read R2, R3, R6 and R7 on both repositories. Compare them after
removing ids, URLs, timestamps and the `source` field. The rule types, parameters, required checks with their
integration id, bypass list, environment protection rules and branch policies must be identical. If anything
differs, stop: probes on the disposable repository prove nothing about this one.

: Probes, where each runs, the expected refusal and the stop rule.

| # | Where | Probe | Expected | If not refused |
|---|---|---|---|---|
| P0 | this repository | `safe-merge --dry-run` on an open pull request whose checks are still running (dry run: it never merges) | refused (client-side) | the guard registration is wrong: fix it before going on |
| P1 | disposable | `gh pr merge <probe> --squash` while its checks are pending | refused by GitHub: required status checks | stop; re-read R2 and R3 on both repositories |
| P2 | disposable | `gh pr merge <probe> --squash --admin` | refused: the bypass list is empty | stop; the definition lets the owner bypass; fix it in the script, re-apply to both, re-read |
| P3 | disposable | an empty commit pushed straight to `main` | refused: changes must go through a pull request | stop; fix the definition |
| P4 | disposable | a force-push of a sibling commit to `main` (`--force-with-lease`) | refused: non-fast-forward | stop; fix the definition. Nothing on this repository was at risk |
| P4b | disposable | deleting `main` (`git push origin :main`) | refused | stop; fix the definition |
| P5 | disposable | on a non-`main` branch, a push-triggered workflow with one no-op job that names `environment: release` | rejected by the environment's branch policy before any step | stop; the environment does not restrict deployments to `main` |
| P6 | disposable | a pull request labelled `fail`, so a required check fails; then P1's merge | refused: a required check failed | stop; fix the definition |
| P7 | this repository | (`9kg.36`) a **draft** pull request adding one package version with a known, fixable high finding to the image. Never merged; no merge command is run against it | "Build and scan the image" fails, and `safe-merge --dry-run` refuses | the scan does not fail: re-run step 6 of section 1.3. The pull request is closed unmerged either way |
| P8 | this repository | (`9kg.36`) a **draft** docs-only pull request, never merged | every required check reports, the scan included | a check that does not report would block every docs pull request: fix the workflow trigger |

Every probe on the disposable repository runs from its fresh clone after `git remote get-url origin` was checked,
and every `gh` command in it carries `--repo <org>/<disposable>`. Because this repository is protected first (step 2),
a probe aimed at the wrong target is refused here too. That is a backstop, not the plan.

**What this evidence covers, and what it does not.** The disposable probes show that GitHub enforces this ruleset
and environment definition for the owner's identity in this organization. They do not show it on this repository.
For this repository, the evidence is that its effective rules (R3) and environment (R6, R7) read back identical to
the probed ones. Organization rulesets and organization-level bypass actors (R4) apply to both repositories, and the
owner reads them with the `admin:org` scope. Apps installed only on this repository, and its collaborators (R10),
are read separately: an app with bypass rights there would not show in the disposable repository. A later edit to
either repository's ruleset voids the comparison until it is re-read.

Clean-up (owner): close every probe pull request unmerged, delete the probe branches, then delete the disposable
repository. Record its name, the comparison and each probe's result first.

### 1.7 Gaps this request does not close

- **No ruleset-change alert.** `9kg.35`'s acceptance asks for one; nothing builds it. Smallest form: a scheduled,
  read-only workflow that re-runs R2, R3 and R7 and fails, alerting through the existing notification path, on any
  difference from the recorded readback.
- **No deploy workflow and no deploy credential exist yet.** The trust binding in section 1.2 is a readback item for
  host preparation (section 3), after the protections. No bead names the deploy workflow; it belongs with `9kg.28` (the
  force-command) or `9kg.31.4` (release preparation).
- **The emergency-bypass procedure** is not written in `009` section 5.5 yet.

### 1.8 Current readback (2026-10-26, refreshed 2026-10-27; step 2 applied 2026-10-29)

**2026-10-29: step 2 applied.** The owner directed the main session to apply the protections ("fix it, don't do
anything crazy"). That direction replaces "owner-run" for step 2 only. The session ran the script's dry run, then
`--apply` against this repository with two required checks (no `--with-scan`). Steps 1 and 3 to 8 were not run: no
token change, no disposable repository, no probe. No history was touched.

| Read | Result |
|---|---|
| R1, R2 ruleset | `main-protections` created; enforcement `active`; bypass actors 0; `current_user_can_bypass` `never` |
| R3 rules in effect on `main` | deletion, non_fast_forward, required_linear_history, pull_request, required_status_checks ("Markdown lint and doc index check", "Runtime checks (Python 3.14.8, PostgreSQL 16.15)") |
| R4 organization rulesets | NOT RUN (scope) |
| R5 classic branch protection | none (HTTP 404); the ruleset is the control |
| R6, R7 `release` environment | required reviewers, wait timer, custom branch policy; deployment branches exactly `main` |
| R8 secrets (repository; `release`) | none; none |
| R9 default workflow token | `read`; workflows cannot approve pull requests |
| R10 collaborator roles | one `admin`, two `read` |
| R11 the agent session's permissions | still `admin` true: step 3 (the privilege boundary) is not done |
| The script's assertions | all passed |

**2026-10-29: step 3 residual accepted (D-53).** The owner: "you can keep your github access". The agent's login keeps
administrator rights on this repository; that residual is accepted in place of the scoped token, so steps 4 to 8 no
longer wait on it. The ruleset still binds the agent: its bypass list is empty.

What this changes: GitHub now refuses a direct push, a force-push, a deletion of `main`, and a merge without both
checks, for everyone including the owner, until someone with administrator rights disables the ruleset (the emergency
path in section 1.3). What it does not change: the agent's login is still an administrator, so the ruleset is a
guard against mistakes, not a boundary against the agent. Steps 3 to 8 are still open, and no deploy credential may
exist until they are done.

**2026-11-01: image scan added to the GitHub required checks (`9kg.36`).** A minimal update to ruleset
`26135726` appended "Build and scan the image", bound to the GitHub Actions app (`15368`). Exact readback of
all writable fields and the effective rules on `main` passed: the other two check names, strict up-to-date policy,
all other rule parameters, active enforcement and empty bypass list are unchanged. No environment, deployment,
runner or scan-threshold setting changed. Fixable high and critical findings retain the existing failure policy;
docs-only changes retain the unfiltered image workflow.

The matching explicit merge-guard floor merged in [Intent OS PR #889](https://github.com/intent-solutions-io/intent-os/pull/889),
commit `311a2397`. Local `pnpm check` passed, including 40 hermetic guard tests and four planted guard faults;
the required hosted gates, Docker drills and secret scan also passed. The real guard with that policy refuses
missing, pending and failed scans and accepts a successful scan with the other checks green. The dev-box installer
ran from the clean merged commit; both installed files match it byte-for-byte. The executable is unchanged and
only Catalyst's required-check entry differs from the previous dev-box policy.

The watchdog on `intentsolutions` was installed from the same reviewed main archive at 13:07 UTC; the official
installer's 37-repository credential probe passed and the timer is enabled/active. Installed policy SHA-256 is
`f412f0029720602e39d2675e532a4c71b6b62fccae46d410cc56911e633bbf06`, identical to the dev-box policy.
The executable files are unchanged. The canonical policy also includes seven previously merged repository
registrations (37 total); a prior no-dispatch scan of 35 recent merges found no violations or repository-read
errors. Neither preflight dispatched a message. The previous files and units are retained for rollback. An initial
wrapper preflight refused a truncated expected checksum before creating the operation directory or changing the
timer/files; after correcting the checksum from source, installation and final byte/timer readback passed.
The archive's reviewed commit and digest are recorded in the installed provenance file; `git archive` itself has
no Git metadata. This is policy installation evidence, not a claim that the next scheduled watchdog run occurred.

Real refusal and reporting evidence, [draft PR #185](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/185),
**closed unmerged**:

| Probe | Exact candidate and result |
|---|---|
| P7: known fixable finding | Head `6ddd900`; [Image run 41308293216](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/41308293216) failed on the actual scan. It identified hash-pinned PyJWT 2.3.0, fixed 2.4.0, `GHSA-ffqj-6fqr-9h24`, High. At 12:52:19 UTC, `safe-merge --dry-run` returned 1 with an explicit failed-image reason. Draft status and pending runtime checks were additional reasons. No actual merge was attempted. |
| P8: docs-only reports every check | Head `24d3f03`; Dockerfile restored byte-for-byte to main `a913212`; net PR diff was only document 032. Image run `41308581064` passed, and [CI run 41308581057](https://github.com/intent-solutions-io/catalyst-onboarding-v2/actions/runs/41308581057) passed docs and runtime (2,505 tests exactly once, 319 acceptance groups). All three required checks reported success. |

The planted package was absent from P8 and never reached main, an attested image or a deployment. These probes
do not complete the separate disposable-repository equivalence and refusal work in `9kg.35`.

2026-10-27, read-only with `gh api` by the main session (nothing applied, nothing probed):

| Read | Result |
|---|---|
| R1, R3 rulesets and rules in effect on `main` | none (`[]`, `[]`) |
| R4 organization rulesets | NOT RUN (scope): the session's token lacks `admin:org` |
| R5 classic branch protection | none (HTTP 404) |
| R6 environments | none |
| R8 repository secrets; variables; deploy keys | 0; 0; 0 (no deploy credential exists) |
| R9 default workflow token | `read`; workflows cannot approve pull requests |
| R10 collaborator roles | one `admin`, two `read` |
| R11 the agent session's permissions | `admin` true, `maintain` true: the owner's classic login (scopes `repo`, `workflow`, `delete_repo`, `codespace`, `gist`, `read:org`) |
| Workflows using `pull_request_target` or a self-hosted runner | none |

Earlier readback:

Read back on 2026-10-26 by the main session with `gh api`, read-only. The token has repository admin permission;
nothing was applied.

| Read | Result |
|---|---|
| Rulesets on the repository | none (`[]`) |
| Branch protection on `main` | none (HTTP 404, "Branch not protected") |
| Rules in effect on `main` | none (`[]`) |
| Environments | none (so no `release` environment and no reviewer rule) |
| `delete_branch_on_merge` | true |
| The merge guard's registration on the dev box | required checks "Markdown lint and doc index check" and "Runtime checks (Python 3.14.8, PostgreSQL 16.15)"; `safe-merge` also requires every check observed on the head, so "Build and scan the image" is enforced only while it posts |

The bypass review and the refusal probes: **NOT RUN.** They need the protections to exist (the owner-run steps
above). Until then, nothing on GitHub refuses a direct push or merge to `main` by anyone with write access.
`safe-merge` is a client-side discipline of this dev box, not server-side enforcement. `9kg.35` and `9kg.36` stay open
at their boundary: `9kg.35` before any deploy credential exists and before host preparation (C; `9kg.28` depends on
it); `9kg.36` before the release preparation (`9kg.31.4` depends on it).

## 2. Host preflight request (`9kg.42`)

### 2.1 The request

- **What.** One bounded, read-only inventory of the production host before anything is written there. Its record
  answers each item or marks it UNKNOWN.
- **Authority.** The owner's recorded host go (`030` Q9). D-50 excluded reading Learn's live proxy configuration
  without one; a council cannot lift an owner's exclusion. The go is one line covering `9kg.42`, `9kg.28`,
  `9kg.31.5`, the production restore drill and `dy7.3`, with the legacy evidence packet `dy7.4` as a separately
  receipted read in the same window.
- **Tool.** `scripts/host-preflight-read.sh <ssh alias>`: fixed read-only commands, addresses masked, the record
  written outside any git work tree with mode 600, only its hash shown.
- **Evidence.** The record stays in the private operations record. The repository gets its hash, cited in `026`
  section 16, and logical identifiers only.
- **Never read.** A secret's value, an environment file, a database row, mailbox contents, log lines (names and sizes
  only), or the first-generation service's data.
- **Abort.** Stop on any prompt for a password, any command that would write, or any output that shows a secret value
  or personal data; record the item as UNKNOWN and say why.

### 2.2 The inventory

: Preflight items, the read-only command class, and whether the script covers each today.

| # | Item | Read-only command class | Answers | Script today |
|---|---|---|---|---|
| H1 | Kernel, load, memory and disk headroom on the data root | system state reads | capacity for a second stack | yes |
| H2 | Ownership and mode of the data root's top level | file metadata | where the v2 stack's directories can go | yes |
| H3 | Containers, images, published ports, compose projects | container listing | isolation; the first-generation service's footprint; the one-writer rule | yes |
| H4 | Listening ports and owning process names | socket listing | free ports for v2 (checked against the estate inventory) | yes (ports); the inventory comparison is manual |
| H5 | Timers and operator cron entries (names and command paths only) | service and timer listing | the first-generation service's timers (U12, partly) | yes |
| H6 | The proxy configuration's hash and size; site block host names | file hash; pattern match | the baseline hash for "byte-untouched" | yes |
| H7 | The learning site's routing directives (allow-listed directive names only) | parse without validation | R1 and R2 collisions with v2's private paths (U2, `029` section 4.6) | yes |
| H8 | The adapted configuration's hash | parse without validation | a second baseline independent of formatting | yes |
| H9 | Installed proxy modules (rate limit, log filters, auth) | module listing | the outer rate-limit layer and the token log filter (U10) | yes |
| H10 | Proxy log files (names, sizes, modes) | file metadata | where the token filter must apply | yes |
| H11 | Certificates on disk (names and dates) | file metadata | certificate state; the new host name's certificate | yes |
| H12 | Secrets directory (names, modes, owners; never contents) | file metadata | the layout the v2 secrets join | yes |
| H13 | PostgreSQL services and role names and attributes | service listing; catalog read | isolation from the first-generation database | yes |
| H14 | Backup fabric paths and exclusions | file metadata; pattern match | whether the archive excludes secrets and must exclude the key volumes (U10) | yes (exclusions only) |
| H15 | Alert floor present | file metadata | the notification path for v2's alerts | yes |
| H16 | Staff private path on the proxy (count of matching lines) | pattern match | whether a staff path pattern already exists | yes |
| H17 | SSH authentication methods; firewall defaults and rule count | configuration readback | the host's access posture | yes |
| H18 | The first-generation service's deployed revision, schema state and flag state | its readiness endpoint (status only); container label and image digest reads | U1, the ownership register `dy7.2` | **no** |
| H19 | The first-generation completion gate's webhook route, secret name and allow-list; the countersign sweep's configuration names (no values) | file metadata and name-only pattern match | U3, U4 (whether either could act on a v2 envelope) | **no** |
| H20 | Whether the archive uses an include list or an exclude list; whether container volume storage is archived wholesale | configuration readback (names only) | whether a key volume could be swept into an archive (`9kg.28` note, item 1) | **no** |
| H21 | Swap state and the core-dump setting | system state reads | the custody processes' host conditions (`9kg.34`) | **no** |
| H22 | Block devices and mounts under the data root (names and sizes) | device listing | whether a second device exists for the key mirror (`031` section 3) | **no** |
| H23 | Provider-side machine snapshots or images | the provider's console or API, read-only, by the owner | whether a point-in-time copy of the host could hold a key | **no** (owner read) |
| H24 | The dedicated v2 host name's DNS state | DNS lookup | whether the name exists and where it points before `9kg.28` adds it | **no** |
| H25 | Any automatic image updater on the host and its scope | container label reads | that it will not manage the v2 stack | **no** |
| H26 | The staff device model (tailnet ACL tags, names only) | the tailnet's admin read, by the owner | the named-device restriction (P6-D-3) | **no** (owner read) |

**Before the go (repo-only, covered by the council's "preparing every later go"):** extend the script with H18 to H22,
H24 and H25 so the host is read once. H23 and H26 stay owner reads at their consoles.

### 2.3 First run (2026-10-29)

The owner delegated the call to the main session acting as CTO, and the session approved this read and nothing
else. That is the read-only preflight only: it is not the host go for `9kg.28`, `9kg.31.5`, the production restore
drill or `dy7.3`. Items H1 to H17 were run. The extension items were not, because the script does not have them yet.
Record hash: `bc25928665f34337ea8dccf7943bbf889a3a09e745ed90abda1d11a6e42f5aea` (private operations record, mode
600). The script printed 23 answered and 2 UNKNOWN. The real count is 22 and 3: H14 is UNKNOWN too, because the
host's login shell is zsh and an unmatched glob aborted the read.

: First-run findings, logical identifiers only.

| Item | Finding | What it means for the launch |
|---|---|---|
| H1 | about two thirds of memory available; root filesystem 58% used with ample free space; the data root is on the root filesystem | capacity for a second stack; no second device for the custody mirror (`031` section 3 fallback applies in wave 2) |
| H3 | the first-generation stack runs as its own compose project (web, worker, database) beside the Documenso stack | coexistence as planned; v2 must use a separate project, database and ports |
| H7 | the learning site sends `/request-access`, `/request-access/received`, `/signing/return` and `/setup/*` to the first-generation service, and redirects its own sign-in path to `/request-access` | confirms the R1 and R2 collisions: v2 cannot serve those paths on the learning site and stays on its dedicated entry point (D-51) |
| H9 | log-filter modules are installed; **no rate-limit module** | the outer rate-limit layer needs a proxy module (a host change under `9kg.28`) or the application's own limits alone, which needs a decision before host preparation |
| H11 | re-read (below): certificates current, the learning site's renewed this month | the proxy renews on its own; the v2 host name gets its certificate at host preparation |
| H13 | re-read (below): the first-generation database's application role is a login role without superuser or role creation; no v2 role exists | isolation as planned; v2 brings its own database and roles |
| H14 | re-read (below): the host's backup repository path exists; no exclusion list in the scanned script paths | the exclusion that must keep v2's key directories out is confirmed at host preparation, from the backup job itself |
| Staff path | the proxy already has two staff-path style lines (not v2's) | v2's staff route is new work under `9kg.28` |
| SSH, firewall | key-only sign-in, no root login; incoming denied by default with a small allow list | as expected |
| Re-read | `9kg.86` (same day): the script now sends each item to `sh` on stdin, so the login shell no longer matters. Record hash `4bb39320ca983ec98411571e714b987bbcdad0a946ce8934b174b6dfeace10fb`: 24 answered, H13 marked UNKNOWN only because one unrelated database refused the catalog read (now shown inline) | H11 and H14 answered; H13 answered for the first-generation database |
| Private network | devices belonging to people other than the owner are on the same private network | "staff site on the private network" alone does not limit it to the owner's two devices; host preparation must add a per-device allow list |

## 3. Host preparation request (`9kg.28`)

### 3.1 Preconditions

Host preparation starts only when all of these hold:

1. The preflight record exists and its hash is cited (`9kg.42`).
2. The coexistence decision is recorded as final on the preflight's evidence (`211.7.3`), and the staff devices and
   holders are recorded privately (`211.7.5`).
3. The protections' readback passed and the scoped agent token is in force (section 1).
4. **Repository work:** a production stack definition and a reviewed release that admits `production` (`031`
   section 8, item 3), bead `9kg.31.11`. Built 2026-10-27 (`026` section 18): production is admitted with every live
   refusal, and `deploy/production/compose.yaml` is the staging definition with reviewed inputs only. Its provider
   settings (Documenso, MXroute) still need a guard amendment before their canaries. The three Django-mailer mails go
   through the pinned transport in production (`9kg.77`, built 2026-10-27); the worker's outbound route to the mail
   host is `9kg.79`.
5. Values the configuration needs before start-up: the challenge lifetime (required at start-up), the custody rows
   (`031` section 3) for the custody mounts, and the erasure registry before the first production backup (`031`
   section 8, item 1).

### 3.2 Services

Each service mounts only what it needs. "Never" is enforced by the guards and repeated here as a host rule.

: Production services, their database login, secrets by name, mounts and networks.

| Service | Kind | Database login | Secret files (by name) | Mounts | Networks | Never |
|---|---|---|---|---|---|---|
| `db` | service | administrator (bootstrap) | `admin_password` | the database data directory, outside every archive source root (P6-D-8 exception record) | backend (internal) | a published port |
| `provision-roles` | one-shot, owner-run | administrator | `admin_password` and every role password | none | backend | running at deploy time |
| `migrate` | one-shot, per deploy | owner | `owner_password`, `secret_key`, `verification_key`, `verification_fallback_keys` | the effect journal (read-write) | backend | the wrapping key |
| `web` | service | application | `app_password`, `secret_key`, `verification_key`, `verification_fallback_keys`, `custody_wrapping_key` (retrieval), the Documenso webhook secrets (after the guard amendment) | the unix socket directory, the effect journal, custody, the key directory and the mirror | backend | the erasure key, the owner, retention, backup or admin passwords, the mail password, the provider tokens |
| `worker` | service | application | `app_password`, `secret_key`, `verification_key`, `verification_fallback_keys`, `mail_password`, `custody_wrapping_key`, the Documenso API token (after the guard amendment) | mail state, the effect journal, custody, the key directory and the mirror | backend; egress to the mail host and Documenso only | the erasure key; the provisioning credential; a model key |
| `fetcher` | service | fetcher | `fetcher_password`, `secret_key` | none (it names a journal path that does not exist) | backend; fetch (to the egress proxy only) | any provider secret, custody, keys or journal |
| `egress` | service | none | none | the deny-list directory, read-only | fetch; egress | anything else |
| `backup` | timer and on demand | backup | `backup_password` (and the keys the staging definition gives it) | the host's logical-dump directory (output), custody read-only, the effect journal read-only | backend | the wrapping key, the erasure key, a key directory (the command refuses all three) |
| `restore` | owner-run | owner and administrator | `owner_password`, `admin_password`, `secret_key`, verification keys; `erasure_key` **for the lift only** (PR #103 brief; see 3.5) | custody (read-write), the effect journal, the key directory and the mirror (the lift's sweep) | backend only (`9kg.79`) | the wrapping key, the mail password, any route out |
| `post-restore` (new, `9kg.79`) | owner-run, the review run of the post-restore step as the `reconcile` kind | owner | `owner_password`, `secret_key`, verification keys, `mail_password` for the IMAP Sent read only (RD-1, never SMTP) | custody, the effect journal | backend; mail (the mail host only, by the host firewall) | the administrator password, the erasure key, the wrapping key, the lift |
| `erase` (new) | owner-run | retention | `retention_password`, `erasure_key` | the effect journal (read-write), the key directory and the mirror (key destruction), custody read-only (the lingering-plaintext check) | backend only | the wrapping key, the fetch and egress networks, any mail or provider secret |
| `custody` (new one-shot) | owner-run | owner (as the restore drill runs it) | `owner_password`, `custody_wrapping_key`; `erasure_key` for `--recover` only | custody, the key directory and the mirror, the effect journal | backend | running beside the worker for `--migrate` or `--reap-orphans` |
| proxy | the host's existing proxy | none | none | a new site block for the dedicated v2 host name; the staff host site restricted to named devices; the webhook site (POST only) when the Documenso canary needs it | edge | any change to the learning site's block |

Not on the host at all (fixed rules): the mail-host provisioning credential (D-F, `030` Q5); any model provider key
(model advice off).

### 3.3 Volumes and mounts

- **Database data:** under the managed data root, outside every archive source root, with the P6-D-8 exception
  record.
- **Custody:** a volume the restore writes into; sealed files only after `--migrate` (none at first).
- **Key directory and key mirror:** two volumes on different devices where the preflight shows a second device
  (H22); 0700, owned by the process user; provisioned once with `catalyst_custody_keys --provision`; never in any
  archive, snapshot or versioned copy; mounted only into web, worker, `erase`, `restore` and the custody one-shot.
- **Effect journal:** an external volume that `compose down -v` cannot remove; append-only attribute set by the
  operator and lifted only for the owner's repair; mounted read-write by web, worker, migrate, restore and `erase`,
  read-only by backup. It is the restore's evidence and holds no key. The host archive does not copy it: its own off-host
  copy is the [ciphertext journal lane](../deploy/production/README.md#ciphertext-only-independent-journal-custody).
- **Backups output:** the host's logical-dump directory that the estate's nightly archive and off-site legs already
  cover; root-owned 0700.
- **Mail state, the run socket, static files:** as in the staging definition.
- **Egress deny list:** a root-owned directory outside the repository, read-only into `egress` only; an empty list
  refuses every fetch, which is the intended state while fetching is disabled.

### 3.4 Network restrictions

- The backend and fetch networks are internal. Only `egress` and the worker leave the host; the worker only to the mail
  host and Documenso, by the mail-host allow-list (`CATALYST_MAIL_ALLOWED_HOSTS`) and the provider settings. In the production definition (`9kg.79`) the worker's route is the `mail` network,
  which it shares only with the owner-run `post-restore` service (the IMAP Sent read); `restore`, which holds the
  administrator password, has none. The host firewall limits that network to the mail host.
- The web process listens on a unix socket only, mode 0660, the proxy's group. No TCP port is published for web,
  database or the staff site.
- The staff host is reachable only from the named staff devices (tailnet tags, P6-D-3), with two-factor.
- The webhook site accepts POST only, with the body cap and uniform answers (P6-D-4); it is exposed only for the
  Documenso canary, with invitation mode on and every activation held (`9kg.31.5` notes).
- `erase`, `custody`, `backup` and `restore` have no route from any proxy.

### 3.5 Backup and restore wiring

1. **Scheduled backup** before the estate's nightly archive, plus an on-demand pre-deploy backup bound to the deploy
   operation (`9kg.37`). Receipts carry names, digests, versions and timings; a failed receipt step alerts through the
   alert floor. `forward-only.json` is in the set. In production the backup **refuses while the erasure registry is
   undecided**; until POL-10 is recorded, a scheduled run will fail and alert every night (`031` section 8, item 1).
2. **Restore** into an unused, migrated database, with `--expect-manifest-sha256` mandatory (default yes, `9kg.28`).
   The restore writes the hold.
3. **Replay (PR #103, merged as `e9193db`):** the `erase` service runs `catalyst_erasure_replay --expect-head <the last
   off-host head>` as the retention login. It re-erases every recorded person through the hold-only replay function and
   appends the mac'd `erasures_replayed` marker.
4. **Review and lift:** `catalyst_post_restore` (no erasure key) requires the marker for the review; the lift requires
   it again with the erasure key, runs the custody sweep and refuses while any effect item is open. Workflow migration
   0006 (PR #103) refuses application-role inserts of the restore hold. The drill passes the erasure key to the lift
   calls only (`scripts/restore_drill.sh`).
5. **The custody keys are never restored.** A restore brings back rows and sealed files only; a destroyed key stays
   destroyed.
6. **The journal off the host** (`9kg.60`, merged as PR #106): a provisioned destination (`catalyst_journal_ship --provision`,
   once), a timer running `catalyst_journal_ship --to <destination>` every few minutes and immediately before each
   backup, `CATALYST_JOURNAL_SHIP_LAG_SECONDS` set to the owner's RPO (`211.7.2`), and every restore run with
   `--shipped-from <destination>`. The destination, cadence and value are INPUTS. Until the host wires it, the
   owner copies the head and the person's entries to the off-host private store after every erasure, handoff and
   restore.

**Erasure key on the restore service (settled):** the restore service holds the erasure key for the lift only; the
review runs without it (PR #103 as merged; the `9kg.28` bead carries the correction).

### 3.6 Timers and monitoring

- The health timer every five minutes and the liveness sweep, with OnFailure surfacing exit 3; the backup-freshness
  and restore-drill-overdue signals; codes only in alerts.
- The custody health part (`9kg.70`, merged as PR #105) in the existing health timer: every condition pages under its own code,
  a missing mirror copy included (`recovery_incomplete`); verify one custody code through the host timer to Buzz.
  It is merged; until the host timer runs it, nothing pages a custody fault.
- A scheduled proof that the key volumes are absent from the newest host archive, the dev-box replica and the
  off-site listing (`9kg.28` note, item 4). PROVISIONAL (D-51 pattern): a precondition of completing `9kg.28` and of the
  Documenso canary.
- With POL-16: whether `provisioning_revocation_needs_staff` moves to the routine set (moot while provisioning is
  disabled).

### 3.7 What is preserved

- The learning site's proxy block, byte for byte: its hash before the change, after the new site block, and after the
  reload must match the preflight's (H6, H8). Edits follow the estate procedure: validate, then reload, never restart.
- Every first-generation container, timer, port, mailbox poller, webhook target, secret file and database.
- The estate's other stacks, the archive's existing sources and schedule, and the alert floor's configuration.
- No change to DNS other than adding the dedicated v2 host name.

### 3.8 Changes, in order

1. Create the v2 directories and volumes under the data root; provision the key volumes and their markers.
2. Write the secret files from the encrypted secret store into tmpfs (0600, atomic replace); the unit refuses a
   secrets directory that is not 0700 or holds writable secret files.
3. Install the production stack definition and the force-command (`CATALYST_EXPECTED_COMMIT` and the manifest hash
   mandatory; attestation verified; the wrapper serialized).
4. Provision the database roles (administrator from provisioning only; the backup login local-socket only).
5. Add the DNS name and the certificate for the dedicated v2 host; add its site block; validate; reload; re-hash the
   learning block.
6. Install the timers and the dead-man entries; wire receipts and alerts.
7. Set the host conditions: no swap and no core dumps for web, worker and the custody one-shot.
8. Record each step and its induced-fault check (section 3.10) in the private operations record.

The dark deploy (`9kg.31.5`) is a separate step under the same go, after this one completes.

### 3.9 Rollback

All changes are additive. Rollback, in reverse order: remove the timers; remove the site block from the captured copy
of the snippet only (never the whole captured configuration), validate, reload, and confirm the learning block's hash
again; remove the DNS name; stop and remove the v2 compose project; remove the secret files from tmpfs; keep the
volumes until the owner decides (they hold no real data before E). Nothing of the first-generation service is touched,
so nothing there needs rolling back. A rollback is recorded with the same hashes.

### 3.10 Verification (induced faults, not only readbacks)

From `9kg.28`'s acceptance, plus the custody and erasure items added since:

- A secrets directory in the wrong mode refuses start-up; secrets live in tmpfs.
- The staff publish address refuses `0.0.0.0` and `::`.
- Administrator access only from provisioning; the backup login only on the local socket.
- A stale backup raises its alert; a stopped timer is caught by the sweep; `forward-only.json` is in the set; the v2
  dump is inside the archive that feeds the off-site leg.
- An unattested or wrong-digest image is refused by the force-command; the wrapper refuses a second concurrent run.
- The egress environment is parameterized (not `staging`); an entry from the real deny list is refused at deploy.
- Codes only in alerts; the personal-data scan runs in the receipt step.
- No service other than web, worker, `erase`, `restore` and the custody one-shot mounts a key volume; no service
  other than web, worker and the custody one-shot holds the wrapping key; only `erase` and `restore` hold the erasure
  key; the fetcher holds no provider secret (`docker inspect` and `docker exec env` show none).
- The key volumes are absent from the newest archive and the off-site listing.
- The learning block's hash is unchanged.

### 3.11 Missing inputs

: Inputs that must exist before the step that needs them.

| Input | Needed by | Source |
|---|---|---|
| Named staff devices, their holders and the enrolment method; the staff host name; the break-glass holder | the staff site and two-factor at step 5 | `211.7.5` (INPUT) |
| The dedicated v2 host name | step 5 | `211.7.3` (INPUT) |
| The key mirror's device and the custody locations | step 1 | `211.7.9` and H22 (INPUT) |
| The wrapping key's escrow entry and its recipients | step 2 | `211.7.9` (INPUT) |
| The erasure key's source in the encrypted secret store; its rotation row in `027` | step 2 | created 2026-10-30 on the owner's instruction (section 3.12); `027` still has no row |
| The off-host private store for erasure heads and the journal's off-host destination (`9kg.60`) | before the first erasure; before E | INPUT |
| The P6-D-8 exception record for the database data directory | step 1 | the estate's filesystem standard (owner) |
| Port allocations from the estate inventory | step 3 | H4 (owner) |
| The egress deny list's supplier and rotation | step 3 (the list may stay empty while fetching is disabled) | INPUT |
| The production stack definition and the release admitting `production` | step 3 | built (`9kg.31.11`, `026` section 18) |
| The challenge lifetime and the page list | step 3 and step 6 | `211.7.7`, `211.7.2` |
| The erasure registry decision | the first production backup | `211.7.1` |
| The v2 mailbox and its credentials, and the Documenso team, token and webhook secrets | the canaries (D), not this step | `211.7.3`, `211.7.4` |

### 3.12 Erasure key and retention wrapper (applied 2026-10-30)

On the owner's instruction of 2026-10-30 ("go ahead and create the erasure key"), the production erasure key was
created on the host so the live canary's subjects could be erased (`9kg.87`, the first production erasure).

- **The key.** 32 random bytes as 64 hex characters, generated on the host and written only into
  `/etc/intentsolutions/catalyst-v2/erasure.sops.env` (a SOPS dotenv file, mode 600), encrypted to the host's age
  recipient and to the estate recipient, so the dev box can recover it. An encrypted copy is kept in the owner's
  private store on the dev box. The value was never printed, logged or placed beside the stack's other secrets:
  `catalyst-v2-secrets` does not read this file, so no service's `/run/secrets` can ever hold it.
- **The wrapper.** `/usr/local/sbin/catalyst-v2-erase <manage.py command>` runs one command as the retention login
  (`CATALYST_DB_USER=catalyst_retention`) with `CATALYST_SECRETS_DIR` pointing at a private tmpfs directory it builds
  for that one run (the retention password as `db_password`, the Django and link keys, and the erasure key), in a
  one-off container of the serving image; the directory is shredded when the command ends. It is the only path that
  holds the key, for `catalyst_erase`, `catalyst_erasure_record`, `catalyst_erasure_subjects`,
  `catalyst_retention_due` and `catalyst_erasure_replay`.
- **Heads off the host.** Until `9kg.60`'s journal shipping is wired on the host, every head printed by an erasure
  or a record check is appended to the owner's private store on the dev box, with the erasure's JSON receipt (no
  personal data). The first record check through the wrapper read a chain of six entries, nothing erased and nothing
  open.
- **Still open.** The `027` rotation row for the key (P6-D-15); the first erasure itself, which waits on the two
  canary cases being closed by staff (an application in a non-terminal stage is refused, CE003) and on the closure
  fix of PR #141 (a held `start_evidence_collection` would be refused next, CE004).

## Exceptional operator evidence

Apply document 009 §§2.4 and 5.7 to exceptional live work and release verification. The preflight must identify the actual execution mechanism, the bounded primary authorization and where to retrieve subsequent ledger and provider evidence. Preserve distinct release, activation and operator approvals.

## A12 release and restore prerequisites

Verify the deployed and proposed revisions, migration plan, effective worker exclusion of permanent mail erasure, template permissions, advisory reply processing, model-use terms and operational cadence. A refresh of a historical rendered stack may restore older settings. Compare the effective configuration before refreshing or recreating services. Require paired database, custody, independent journal and key recovery evidence, reconcile prior suppressions and holds, and verify independent recovery before backup disposal. The maximum ninety-day operational target is internal. [A12 release disposition](000-aars/102-AA-AACR-remediation-a12-release-readiness-and-corporate-retention.md)

## 4. Owner decision of December 18, 2026: deploy first, recovery work deferred

> **Owner decision `owner-2026-12-18-catalyst-production-first` (2026-12-18).** It supersedes the sequencing in
> `owner-2026-12-16-catalyst-release`. It changes the order of work and one release gate. It authorizes no
> production action by itself: the deployment still needs its own owner go and the steps below.

**The decision.** Deploy and operate the reviewed release first, with:

- a fresh protected pre-deployment backup;
- verified access to the recovery material;
- the fenced guarded rollout and its authenticated manifest (`deploy/production/guarded-rollout.md`).

**Deferred, not cancelled, and not represented as complete.** These items are still required work and none of
them may be described as done until its own evidence exists:

- independent recovery and custody verification;
- commissioning of the journal receiver;
- off-host journal shipping;
- the full production restore drill.

**Accepted risk.** The owner accepts the temporary residual risk that comes from deploying before those items are
finished. The risk is not closed by this decision and stays open until the deferred items are complete.

**The only release-gate change.** A production restore-drill receipt cannot honestly exist until the off-host journal
copy does, because a production restore needs the shipped copy. The guarded rollout therefore accepts one deployment
without that receipt when its sealed evidence carries `restore_drill_exception`, described in the
[owner exception section of the guarded rollout runbook](../deploy/production/guarded-rollout.md#owner-exception-for-a-missing-or-stale-restore-drill-receipt).
The exception covers the drill receipt only. It is bound to one deployment through the evidence and the manifest digest,
the host records each accepted use and refuses the same reference for any other deploy, and it expires at or before the end of that deployment's window. The recovery (backup) receipt stays mandatory.

**Every later release requires the drill receipt again.** The standard requirement is the default and is unchanged for
every other release.

**What changed on December 23, 2026 (`9kg.78.9`).** The receipt can now be written. `scripts/production_restore.sh`
restores a real backup set into a throwaway target, checks it, removes it and writes the receipt. The gate accepts only a
receipt of that kind whose effect journal is the live one, so a synthetic drill's receipt no longer satisfies it. The
[monthly procedure](../deploy/production/production-restore.md) names who does each part. A monthly run needs nothing from
the person who keeps the independent key. The off-host journal copy, which the procedure requires, is still missing. The first
real restore ran on December 25, 2026: the data matched the set, and the run stopped at the repeated erasures without a receipt
([report 176](000-aars/176-AA-AACR-release-live-and-recovery-closed.md)). Until both are done, each release needs its own exception.

**Exceptions used.** Every release since December 19, 2026 used one of its own (reports 149 to 152 and 155). Earlier releases include
`20261223T230800Z-c32bea1-r1`, on the owner's typed approval of December 23 at 22:54 UTC, `20261224T032000Z-52ef73f-r1`, on
his typed approval of December 24 at 03:14 UTC, and `20261225T090000Z-58e0ba5-r1`, on his typed approval of December 25 at 08:15 UTC
(`catalyst-v2-bbl.24`). Each was bound to its deployment, its commit and its image. All are used up, and the next release needs a new one or a receipt of a real restore.

On December 27, 2026 at 21:35 UTC the owner approved `20261227T214000Z-3d7b5d0-r1`
and its single-use exception for the missing restore receipt. The window ran from
21:40 UTC to 01:10 UTC on December 28. The guarded release took a fresh backup and
consumed the exception. The services passed the rollout checks at 21:47 UTC.
[Report 188](000-aars/188-AA-AACR-production-release-and-member-support.md) records
the serving revision, independent comparisons and remaining recovery conditions.
The exception cannot be reused for another deployment or as evidence of a restore.

## 5. Production image identity for release approval

Before requesting GO, read the image ID from the target runtime after loading the attested archive.
Report the exact runtime ID as the deployment target. List the archive SHA-256, OCI image index,
selected platform manifest and Docker configuration digest on separate labelled lines. Record the
application commit and tree separately from any tooling revision and sealed rollout manifest.

Verify the attestation against the approved workflow and revision. Check the archive hash, follow
the index entry for the host platform, validate manifest, configuration and layer digests, and
compare the revision label and platform with the loaded image. Stop on any mismatch. A build log's
configuration ID alone cannot identify the index used by containerd. Repeat the runtime comparison
for web, worker and fetcher after promotion. Keep the deployment reference, approval window and
single-use exception checks intact. See [the December 21 receipt](000-aars/155-AA-AACR-production-release-and-applicant-recovery.md).
