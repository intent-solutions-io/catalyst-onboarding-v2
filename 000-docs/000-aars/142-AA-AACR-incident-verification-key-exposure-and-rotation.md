# Catalyst incident: verification signing key exposure and rotation

> On 2026-12-10 an agent running a read-only production census printed the live link-signing key into
> its own session output. The key signs the single-use confirmation links Catalyst emails to applicants.
> It was rotated the same morning, but the step that was meant to stop accepting the old key did not reach
> the running application, and the old key stayed accepted for about eight more hours. This report records
> what happened, what was verified, and what has to change so a secret change is proven in the running
> process rather than in a file or a log line.

- **Lane:** full (incident)
- **Epic or milestone:** Keep the live onboarding pipeline healthy and fully owned while development
  continues (epic `catalyst-v2-bbl`); incident bead `catalyst-v2-bbl.8`, "Rotate the production
  verification signing key that was printed into an agent session transcript on 2026-12-10."
- **Acceptance test:** the exposed key is no longer accepted by any running process, and no key material
  is recorded anywhere.
- **GitHub:** none. The rotation was a host operation; no pull request carried it.
- **Period:** 2026-12-10, about 00:50Z (exposure) → about 20:00Z (old key no longer accepted); bead closed
  2026-12-10.
- **Author:** Claude Code operator session, drafted 2026-12-11 from the `bbl.8` bead record and the
  tracked runbook. Times are as recorded on the bead.
- **Template:** 000-AA-TMPL v1.0.0

**Disclosure boundary.** This report contains no key value, digest, host path, unit file path, host name,
transcript location or applicant data. The bead identifies the old key only by a digest prefix, and that
prefix is deliberately not repeated here.

## 1. Summary and business value

During a read-only census of production on 2026-12-10, at about 00:50Z, an agent printed Django settings
by prefix match (`CATALYST_VERIFICATION_*`). The output included the live `CATALYST_VERIFICATION_KEY`. The
value reached the agent session transcript and local Claude Code logs on the development host. The bead
records that it did not reach the repository, pull requests, Beads or the governed brain.

Under the owner's "GO ROTATE" (recorded on the bead as a security remediation), the key was rotated at
06:01:07Z. The exposed key was kept as the only fallback so links already sent to applicants still opened.
A bounded, hourly retire step removed the fallback from the encrypted secrets source at 12:00Z once no
old-key link remained open, and logged success. The running web and worker processes kept accepting the
old key until about 20:00Z, because the secrets materializer is a `oneshot` unit with `RemainAfterExit`,
so the retire script's `systemctl start` did nothing. The fix switched the script to `systemctl restart`,
re-materialized the secrets and recreated web and worker. Both processes then loaded zero fallback keys.

What the organization can now do: the exposed key is no longer accepted by the running web and worker processes
(Existing, verified in-process on 2026-12-10; the one-off `migrate` container is Unknown, see section 4). The host has a rotate-and-retire tool for the link-signing key. That tool is
not yet reproducible from the repository (see section 7).

## 2. Scope — planned, completed, deferred

| Item | Planned | Outcome |
|---|---|---|
| Rotate the link-signing key, keeping links already sent valid | Yes (bead description) | Completed 06:01:07Z |
| Retire the old key once no old-key link remained open | Yes | The source was changed at 12:00Z. The running processes did not pick it up until the fix at about 20:00Z |
| Prevent a repeat of the prefix dump | Yes ("named settings only, never a prefix match") | Recorded on the bead as a session lesson. Not yet in a tracked repository standard (section 6) |
| Close records behind old-key links (`catalyst_close_links --leaked-key-sha256`, runbook 027 §2 leak step 2) | Not planned on the bead | NOT RUN. Not recorded |
| Review whether the exposed key was used by anyone other than Catalyst | Not planned on the bead | NOT RUN. Not recorded |
| Capture the host tooling in the repository | Planned on `catalyst-v2-dy7.21` ("include the bbl.8 host tooling … in the host-request document") | Not evidenced. The described scope of #302 (doc 141 v0.1.1) does not include it |

Documentation rows skipped: none was added to the index or register when the incident closed. This
report and its register entry are the first tracked record.

## 3. Architecture and tradeoffs

**What the key protects.** `CATALYST_VERIFICATION_KEY` signs confirmation links. Django's `Signer` accepts
`CATALYST_VERIFICATION_FALLBACK_KEYS` (`config/settings.py:270-278`). Verification links sign a
challenge's public id (`applications/links.py:27-28`). Mail-action confirmation links sign a message's
`send_ref` under their own salt (`correspondence/proofs.py:35-40`, `:190`). Runbook 027 §2 states that
password-setup and withdrawal links are random tokens stored as hashes, so this key does not affect them.

**Forgery analysis (recorded on the bead).** A verification link signs a uuid4 public id, which has 122
random bits. The database alone decides use, expiry and supersession. To forge a working link with the
exposed key, an attacker would still need a live challenge's random id, and fallback acceptance cannot
reach a challenge the attacker cannot name. A code-level restriction that limited the fallback to
pre-rotation challenges was judged to add nothing deployable at the time, and was not built.

*Observation added in this report (Existing, from code; not on the bead):* mail-action proofs also sign a
uuid4 value (`correspondence/models.py:350`, `send_ref = UUIDField(default=uuid.uuid4)`), so the same
argument appears to apply to them. The bead's analysis names only verification links.

**Choice made: the routine column, not the leak column.** Runbook 027 §1 says "A leak follows the leak
column below, never the routine one". §3 says "A leaked link-signing key is never a fallback". The leak
column empties the fallback list immediately, so every link signed with the leaked key fails. The bead
records that the rotation used "027 §2 routine procedure", which keeps the leaked key as a fallback. The
recorded reasons are the forgery analysis and keeping links that applicants already held valid.

- **Chose** routine-with-bounded-retire **over** the leak procedure, **because** the forgery analysis
  bounded the risk and the leak procedure would break open applicant links.
- **Cost of that choice:** the exposed key stayed acceptable for about 19 hours after exposure, against
  about 5 hours under the leak column. About 8 of those hours came from the retire defect.
- **Owner authority:** "GO ROTATE" is classified **Recorded but independently unverified** (009 §2.1). Only
  the bead records it. The bead does not show whether the owner explicitly approved departing from
  027 §3, so that is **Unknown**. Runbook 027 does not allow the departure; with this report 027 §1 makes the leak decision explicit and keeps a leaked key out of the fallback list.

**Bounded retirement.** An hourly retire step removed the fallback once no challenge created before the
rotation was still unused, unsuperseded and unexpired. That is at most `CATALYST_CHALLENGE_LIFETIME_SECONDS`
(86400) after rotation. The step then re-materialized secrets and recreated web and worker. Its first check
deferred because 2 such links were open.

## 4. Verification evidence

Checked against the acceptance test in the header. All observations come from the `bbl.8` bead and were
taken inside the serving processes, recording counts and booleans only.

| Check | When | Result |
|---|---|---|
| New key active in web **and** worker; one fallback; new key differs; an old-key link still opens; a new link is signed with the new key only; host health OK | 2026-12-10 after 06:01:07Z | PASS |
| Retire removed the fallback from the encrypted source | 12:00Z | PASS for the source |
| Retire removed the fallback from the running processes | 12:00Z | **FAIL**. Web and worker kept the fallback until about 20:00Z |
| After the fix: web and worker each load 0 fallback keys; the fallback secret is 0 bytes; request-access returns 200 | About 20:00Z | PASS |
| "The leaked key is no longer accepted anywhere" | About 20:00Z | PASS for web and worker. The bead does not separately record the `migrate` one-off container, which 027 §2 lists as mounting the key (**Unknown**) |
| No key material recorded in the bead, repository, PRs or brain | 2026-12-10 | PASS per bead. This report adds none |
| 027 §1 post-rotation smoke (`deploy/staging/adapters/smoke.sh`) with its result kept | — | **Unknown**. The bead records a host health check and request-access 200, not the smoke script |
| `catalyst_close_links` for the leaked key's digest | — | NOT RUN (not recorded) |
| Review of link use during the exposure window | — | NOT RUN (not recorded) |

## 5. Issues and root causes

1. **The census printed a secret.** *Symptom:* a prefix query over settings printed a secret.
   *Root cause:* the `CATALYST_VERIFICATION_*` namespace mixes secret and non-secret settings, and "read
   only" was treated as "non-disclosing". No tracked rule or diagnostic tool limited production
   diagnostics to named, non-secret settings.
2. **The retire step did not reach the running application.** *Symptom:* the retire logged done, and the
   encrypted source was correct, but web and worker still held the old fallback. *Root cause:* the
   secrets materializer is a `oneshot` unit with `RemainAfterExit=yes`. After its first run it stays
   "active (exited)", and `systemctl start` on an active unit does not run it again. The retire step then
   recreated web and worker against the stale materialized secrets. *Contributing cause:* success was
   judged from the source file and the script's own log, not from the processes that verify links.
3. **The log implied a check had happened.** *Symptom:* the retire log printed a digest prefix. *Root
   cause:* that prefix is the SHA-256 of an empty value. Printed as a "digest", it looked like a
   confirmation, when it only showed that the value it hashed was empty.
4. **The leak was handled by the routine procedure.** *Symptom:* the runbook's leak rule (never a
   fallback) was not followed. *Root cause:* runbook 027 offers no middle path between breaking every open
   link and the routine overlap, so the trade was decided on the bead, outside the tracked procedure.
5. **Detection of issue 2.** How and when the retire defect was noticed is not recorded (**Unknown**).

## 6. Lessons learned

| Lesson | Where it lives now | Where it should live |
|---|---|---|
| Production diagnostics print named, non-secret settings only, never a prefix match | Runbook 027 §1 (added with this report); before that only the bead and operator-local memory | A tracked rule in 009 (or AGENTS.md and CLAUDE.md) and, ideally, a diagnostic command that prints an allow-list. Proposed; no bead in the evidence |
| Verify a secret change in the running process (counts and lengths only, never the value), not from the source file or the script's log | The bead close reason | Runbook 027 §1 step 3 and §3. Proposed |
| Re-materializing secrets needs `systemctl restart` for a `oneshot` unit with `RemainAfterExit` | The fixed host script | Runbook 027 and the host-request document (doc 141 or a 032 entry). Proposed |
| A leaked link key kept as a fallback needs a recorded decision and a bounded window | The bead | An amendment to 027 §3 if the owner wants the option kept. Proposed |

The prefix-dump rule was applied the same day: the `catalyst-v2-a28.10` production profile receipt
states "named non-secret settings only, never a prefix dump".

## 7. Operational impact, including cost

- **New host automation (not in the repository):** a rotate script, a key-edit helper, a retire service
  and its hourly timer, and a materializer change so it keeps a fallback only while the encrypted source
  provides one. Backups of the materializer and the encrypted source were kept. Whether the retire timer is
  still enabled after closure is **Unknown**.
- **Reproducibility gap:** rebuilding the host from the repository today would lose this tooling until
  `dy7.21` captures it, as its note requires.
- **Applicant effect:** none recorded. Verification links signed before the rotation stayed valid until
  retirement by design, and retirement ran only once no verification challenge was open. Mail-action
  confirmation proofs use the same key with a 24 hour lifetime (`correspondence/proofs.py`); the retire check did
  not cover them, so a proof issued shortly before the retire could have stopped verifying early (none reported).
- **Money cost:** none recorded. Not measured.
- **Attention burden:** one extra hourly host timer while it remains enabled (state Unknown).
- **Recovery objectives:** no change to the database recovery-point objective (RPO) or recovery-time
  objective (RTO). No database, journal or backup changed, and the encrypted secrets source was backed up
  before the edit. Host-rebuild RTO is weaker until the tooling is in the repository (above).

## 8. Rollback procedure and validation

- **Rotation:** forward-only. Restoring the old key would re-expose a leaked secret. Not applicable.
- **Retire script change (`start` → `restart`):** the prior script was kept as a backup on the host.
  Rollback was not exercised, and there is no reason to exercise it.
- **Materializer change:** a backup was kept. Not exercised.
- **Last relevant restore drill:** not established in this report. PR
  [#293](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/293) records the
  host `restore_drill.overdue` anomaly as active on 2026-12-09, tracked under `catalyst-v2-9kg.78.4`.

## 9. Next steps

Dependency-ordered. None of these has a bead in the gathered evidence unless one is named.

1. Capture the rotate and retire tooling and the materializer change in the host-request document so the
   host can be rebuilt from the repository (`catalyst-v2-dy7.21`).
2. Runbook 027 §1 is amended with this report (an explicit leak-versus-routine decision before any rotation, and
   the named-settings-only diagnostics rule). Still open: in-process verification wording and the `restart`
   requirement in 027 §3, and the owner's decision on whether a leaked key may ever be a bounded fallback (027
   keeps "never" until then).
3. Optionally, a diagnostic command that prints an allow-list of named settings. Proposed.
4. Decide whether to run `catalyst_close_links --leaked-key-sha256` now that the key is in no fallback
   list. Key-leak response stays with the owner (class 4) under 011 §5 as amended by
   [#307](https://github.com/intent-solutions-io/catalyst-onboarding-v2/pull/307).
5. Decide whether to review link-confirmation events during the exposure window, counts only. Proposed.
6. Record the retire timer's state, and disable it if it is no longer needed.

## Required remediation record

| Section | Content |
|---|---|
| Identification | Incident, not a numbered remediation. Bead `catalyst-v2-bbl.8` (closed 2026-12-10). No branch, PR or commit. Report drafted 2026-12-11 |
| Findings addressed | Sections 5 and 6 |
| Engineering verification | In-process observations on the bead (section 4). No CI applies |
| Architecture impact | No code change. Host secrets tooling added outside the repository |
| Production impact | Code: none. Merge: none. Deployment: none. Secret change applied 06:01Z and completed about 20:00Z. Operationally verified in web and worker |
| Remaining risks | Unrecorded smoke and `migrate` state; untracked host tooling; 027 §3 not yet amended for in-process verification; no use review |
| Governance compliance | Owner GO recorded on the bead (Recorded but independently unverified); the 027 §3 deviation is not separately approved in the evidence |
| Owner decisions | Whether to run `catalyst_close_links`; whether 027 should allow a bounded leaked-key fallback |
| Completion | Rotation complete. Follow-ups open (section 9) |

## SDLC and CI/CD efficiency

- **Window and sources:** 2026-12-10, the `bbl.8` bead only. No hosted CI ran, because the change was
  not a repository change.
- **Checks run:** in-process key-state checks after rotation and after the fix, a host health check, and
  request-access 200.
- **Checks omitted:** the 027 smoke script (not recorded), `catalyst_close_links` (not run).
- **Time measures:** exposure to rotation was about 5 h 11 min (00:50Z → 06:01:07Z). The retire took
  effect in the source at 12:00Z and in the processes about 8 h later. Exposure to full non-acceptance was
  about 19 h.
- **Runner time, wall time, billed spend, agent compute:** not applicable or not measured.
- **Duplicate or cancelled work:** one extra re-materialize and recreate cycle, caused by the retire
  defect.
- **Proposed change to required controls:** none to CI. The proposed runbook and standard changes are in
  section 9.
