# Host request: commissioning the seven onboarding-history sources

Apply the [material evidence requirements](009-DR-STND-developer-workflow-and-quality-contract.md#21-evidence-for-material-claims) when recording any step below as done.

| Field | Value |
|---|---|
| Document | `141-OD-CHNG-commissioning-the-seven-onboarding-history-sources` |
| Version | 0.9.0 (2026-12-27) uses the V2 case register and a separate owner decision. 0.8.0 (2026-12-26): the import replaces the archive list. 0.7.0 (2026-12-26): somebody who is held on purpose is told apart from a fault (bead `dy7.9.23`): a publisher's run ends with an error only for a fault, step 9 lists every reason with what it means and what somebody does, and the acceptance test of the set-up is "no fault, and every hold explained". Three files were corrected after a trial under systemd 255: the unit of the whole cycle names every unit it starts, or the health report would call each source stale after a good run; the health report waits for the end of a run under way, or it would call a running source stale; and the `django_history` unit can reach its own directory. Step 4 says how a host with earlier units gets the new ones and that two enrollment files name the application's profile, and step 9 compares every installed file with the release before the first cycle. 0.6.0 (2026-12-25): step 8c sets up the identity source: its producer, the supplier of the mail host's list `catalyst-supply-identity` and the pinned list of the first system's addresses (bead `dy7.9.21`); every supplier takes its key as systemd 255 hands it over (bead `dy7.21.8`). 0.5.0 (2026-12-25): step 8b covers the independent custody proof for the agreements producer (bead `dy7.9.20`) as numbered commands with their checks, gates and way back: the custody supplier `catalyst-supply-custody` with an empty mount view, migration `0018`, the grouped read of the agreement service (envelope listing version 2), one shared group for the suppliers' configuration directory, and the producers' configuration files given to the capture groups that exist. 0.4.1 (2026-12-21): review fixes to the agreements producer (bead `dy7.9.6`): `custody_unproven` holds every completed instrument of a gated type, imported first-generation history of every table holds, commissioning gates for the token scope, tenant coverage and list shape, `envelope_listing.json` named as personal data. 0.4.0 (2026-12-21): step 8a covers the agreements capture producer and its envelope-listing supplier (bead `dy7.9.6`, slice 1; custody is `dy7.9.20`): migration `0016`, the owner-only prerequisites. 0.3.1 (2026-12-20): review fixes to the supplier (bead `dy7.9.13`): complete-or-refused listing, the login rate, its own configuration directory, the unit's rollback and prerequisites. 0.3.0 (2026-12-20): step 8a covers the correspondence source's Sent-folder supplier (bead `dy7.9.13`): its identity, unit, configuration and credential, and the one item only the owner can supply. 0.2.1 (2026-12-20): the correspondence producer derives the NDA signing link (bead `dy7.9.12`): migration `0014`, the `signing_base_url` configuration key, and the signing link is no longer recorded as an expected `not_derivable`. 0.2.0 (2026-12-20): step 8a covers the identity and correspondence capture producers (migrations `0012`, `0013`). 0.1.1 (2026-12-10): custodian identities renamed `catalyst-cust-<ext>` (the host limits user names to 32 characters and `catalyst-custodian-correspondence` is 33); the CPython 3.14.10 install for step 4 |
| Status | **PROPOSED.** Ten host steps, in order, each with commands, verification and rollback. Writing this request authorizes nothing. Each step runs only under the recorded host authority for the release (`039` section 9); none sends a message, an agreement or a credential, and no step enables an automatic effect. |
| Owner | Jeremy Longshore |
| Beads | `dy7.21` (the per-role unit definitions and this request); related: `dy7.9.2` (the django_history source role), `dy7.10.1` (bounded source waits), `dy7.10.2` (the scheduled cycle), `dy7.11.8` (staff clearance through the worker) |
| Inputs | `035` section 18 (the commissioning table); `011` (evidence required to release one dispatch); `032` (the host-request format this follows); `deploy/production/README.md` (historical onboarding receipts and the bounded cycle); `deploy/production/catalyst-onboarding-source@.service` and the nine `catalyst-onboarding-source@<role>.service.d/source-role.conf` drop-ins; `workflow/onboarding_receipts.py`, `workflow/onboarding_sources.py`, `workflow/onboarding_guard.py`; `scripts/provision_db_roles.py`; workflow migrations `0009` to `0011` |
| Classification | Public repository. Secrets by name only, never values. No host name, address, private path, custodian name or applicant data: those live in the private operations record. Counts and codes only in every output recorded here. |

## 1. The request

- **What.** Commission the onboarding-history publishers so that the bounded cycle (discover, seven sources, assemble) can run on the production host, in the order below, with the **timer not enabled and an `IMMEDIATE_HOLD` in place until step 10**. Seven sources are the V2 case register, current case state, identity, membership, mailbox, agreements and correspondence. Discover and assemble are the two roles that are not sources; both run as root.
- **Why the unit set matters.** Each source is an independent custodian of one kind of evidence. A source that can read another source's capture, write another source's directory, reach the network or hold a secret it does not use is no longer independent, and the December 6 decision (a missing receipt or source never establishes absence) depends on that independence. The drop-ins in `deploy/production/` give each role exactly its own paths, identity and no more. `tests/test_source_cycle.py` (dy7.21 tests) fails if a role has no drop-in, shares a user, can write outside its own publication path, or has a network without being a documented database role.
- **Duplicate-onboarding invariant.** Nothing here replays an old message, agreement or credential. While the hold stands every receipt lookup is refused and a refused lookup holds the action; it never completes or fails it. After the hold is lifted, an action that was held keeps its existing hold and tracked resolution; no step bulk-releases, requeues or re-sends.
- **Evidence.** Commands run, their exit status, the counts and codes they print, file modes and owners, systemd properties and digests of the installed files. Kept in the private operations record; this repository gets the digests and logical identifiers only.
- **Never read or print.** A secret's value, a database row, a capture's contents, a pin's contents, a message body, an applicant's address or name, the journal's lines beyond counts and codes.
- **Abort.** Stop on any prompt for a password, any command that would write outside the step's own paths, any output that shows a secret or applicant data, or any readback that differs from the expected value. Run the step's rollback, record the stop and ask for a new decision. Never relax a drop-in to make a step pass: a refusal there is the finding.

## 2. Layout, identities and ownership

The drop-ins name these paths and groups exactly. `<role>` is one of the seven source roles; `<ext>` is one of the six external ones (`flask_history`, `identity`, `membership`, `mailbox`, `agreements`, `correspondence`), which have capture directories. `django_history` has none: it reads the database as the source role.

| Object | Path | Owner and group | Mode |
|---|---|---|---|
| Publisher user, one per source (seven) | `catalyst-source-<role>` | system user, no shell, no home; primary group of the same name | n/a |
| Custodian export identity, one per external source (six) | `catalyst-cust-<ext>`, primary group `catalyst-capture-<ext>` | the capture UID (`capture_uid` in the role's config); distinct from every publisher and from the assembler | n/a |
| Reader groups | `catalyst-onboarding-config`, `catalyst-onboarding-batch`, and one `catalyst-capture-<ext>` each | groups only; a publisher is a member of the first two and of its own capture group, nothing else | n/a |
| Role configuration directory | `/etc/catalyst/onboarding-source` | `root:catalyst-onboarding-config` | `0750` |
| Role configuration, one per role | `/etc/catalyst/onboarding-source/<role>.json` (also `discover.json`, `assemble.json`) | `root:catalyst-source-<role>`; `root:root` for discover and assemble | `0640`, one link |
| Secrets directory | `/etc/catalyst/onboarding-source/secrets` | `root:root` | `0700`; files `0600` |
| Batch directory | `/var/lib/catalyst/onboarding-history/batch` | `root:catalyst-onboarding-batch`; `batch.json` is written by discover | `0750`; file `0640`, one link |
| Source root | `/var/lib/catalyst/onboarding-history/sources` | `root:root` | `0750` (the assembler opens it as UID 0 and refuses any group-write or other bit) |
| One publisher's directory | `/var/lib/catalyst/onboarding-history/sources/<role>` and its `evidence/` | `catalyst-source-<role>:catalyst-source-<role>` | `0700`; files `0640` |
| Captures, per external source | `/srv/catalyst/onboarding-capture/<ext>/pins` and `.../captures` | `catalyst-cust-<ext>:catalyst-capture-<ext>` | `0750`; files `0640`, **one link** |
| Publication directory | `/var/lib/catalyst/onboarding-history/publication` | `root:root`; mounted read-only into web and worker as UID 0 | `0750`; files `0640` |
| Approved UID map | `/etc/catalyst/onboarding-source/publisher-uids.json` | `root:root` | `0640` |

Why these rules, from the code:

- The runtime opens each protected directory without following links and refuses it unless its owner is the expected UID and its mode has no group-write and no other bits (`workflow/onboarding_receipts.py` `_check_owner`: `mode & 0o027`). `0755` is therefore refused on the source root, a publication, batch, capture or source directory; `0750` and `0700` are accepted. It refuses a file with more than one link (`st_nlink != 1`), anything that is not a regular file, and a file larger than its limit.
- A publisher's own directory must be owned by that publisher, because the publisher takes an exclusive lock on it and checks its own effective UID. The directory's group must be one the publisher belongs to, or the file permission fix-up in `replace_json` (`fchown`) is refused, because the units drop every capability.
- The assembler opens the source root with the same owner and mode test (`publish` calls `_read_observations`, which calls `open_directory(..., uid=geteuid())` on it), so the source root is `root:root 0750`, not an ancestor to be left open. A publisher never traverses it on the host: inside its unit the path is a tmpfs mount point with only its own directory bound in. The `/srv/catalyst/onboarding-capture` ancestors are the one place `0755` appears, because the runtime opens only the `pins` and `captures` directories themselves.
- The assembler owns the publication directory (UID 0), holds shared locks on all seven source directories through commit, and reads each as the source's registered UID. The seven UIDs in the map must all differ from each other and from 0.
- The seven publisher users and the six custodian identities are thirteen different UIDs. A custodian never writes a publisher directory and a publisher never writes a capture directory.

## 3. Commissioning steps

Every step ends with its verification and its rollback. A step that fails verification stops the sequence. Steps 1 to 5 change no running service and no applicant-facing behaviour.

### Step 1: identities and directories

**Do.** Create the groups, the thirteen identities and the directories in section 2 with the exact owners and modes, with no files in them yet. Record each UID, and write `publisher-uids.json` (seven keys, the source names, to seven distinct numeric UIDs; none is 0).

```sh
for g in catalyst-onboarding-config catalyst-onboarding-batch; do groupadd --system "$g"; done
for r in flask_history django_history identity membership mailbox agreements correspondence; do
  useradd --system --no-create-home --shell /usr/sbin/nologin --user-group "catalyst-source-$r"
  usermod -aG catalyst-onboarding-config,catalyst-onboarding-batch "catalyst-source-$r"
done
for e in flask_history identity membership mailbox agreements correspondence; do
  groupadd --system "catalyst-capture-$e"
  useradd --system --no-create-home --shell /usr/sbin/nologin --gid "catalyst-capture-$e" "catalyst-cust-$e"
  usermod -aG "catalyst-capture-$e" "catalyst-source-$e"
  install -d -o "catalyst-cust-$e" -g "catalyst-capture-$e" -m 0750 \
    "/srv/catalyst/onboarding-capture/$e/pins" "/srv/catalyst/onboarding-capture/$e/captures"
done
```

Create the rest with `install -d -o <owner> -g <group> -m <mode> <path>` exactly as the table gives. The `/srv/catalyst/onboarding-capture` and `/srv/catalyst/onboarding-capture/<ext>` ancestors are `root:root 0755` (the runtime never opens them as protected directories); `/var/lib/catalyst/onboarding-history/sources` is `root:root 0750`.

**Verify.**

- `stat -c '%U:%G %a %n'` on every path in section 2 equals the table. Expect no mode with a group-write or any other bit on the source root, the batch, publication and capture directories, or a publisher directory (only the two capture ancestors are `0755`).
- `id catalyst-source-<role>` shows the seven users in exactly the groups of section 2 and no other supplementary group. The seven publisher UIDs, six custodian UIDs and 0 are pairwise distinct (`getent passwd | cut -d: -f3` of the thirteen has no duplicate).
- `find /var/lib/catalyst/onboarding-history /srv/catalyst/onboarding-capture -type f` prints nothing yet.
- Run the mount checks of `deploy/production/README.md` (historical onboarding receipts): filesystem identity of every ancestor path, nothing group- or world-writable.

**Rollback.** `userdel` the thirteen users and `groupdel` the groups; remove the empty directories. Nothing else refers to them yet.

### Step 2: the read-only `catalyst_source` database role

**Do.** Add `source_password` to the stack's secret set (a new value generated on the host, never in the repository or the terminal's history), then provision through the existing `provision` profile. The profile's `provision-roles` service already mounts `source_password`; `scripts/provision_db_roles.py` creates the role `LOGIN`, `NOINHERIT`, read-only by default, a member of no role, and refuses any password in the environment in production.

```sh
/usr/local/sbin/catalyst-v2-compose --profile provision run --rm provision-roles
```

**Verify.** As the administrator, read back catalog facts only:

```sql
SELECT rolname, rolcanlogin, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls, rolinherit
FROM pg_roles WHERE rolname = 'catalyst_source';
SELECT count(*) FROM pg_auth_members WHERE member = (SELECT oid FROM pg_roles WHERE rolname = 'catalyst_source');
SELECT unnest(rolconfig) FROM pg_roles WHERE rolname = 'catalyst_source';
```

Expect: login true, every other attribute false, `rolinherit` false, zero memberships, and `default_transaction_read_only=on` in the role configuration. The provisioning run prints no password. A second run changes nothing.

**Rollback.** `DROP ROLE catalyst_source` is possible only before step 6 (the migrations grant to it). After step 6 do not drop it: revoke login (`ALTER ROLE catalyst_source NOLOGIN`) and treat the unit set as stopped.

### Step 3: source secrets, `root` mode `0600`

**Do.** Place exactly two files for the two database roles, root-owned, mode `0600`, in `/etc/catalyst/onboarding-source/secrets/`: `secret_key` (the Django secret key a source process needs to start) and `source_password` (the value from step 2). **No other secret.** The six external publishers and the assembler hold none: their drop-ins load no credential, and `config/guards.py` (`SOURCE_DENIED_SECRETS`) refuses a mail, provider, assessment, Twenty, webhook, link-signing, custody or erasure secret in a source process.

**Verify.** `stat -c '%U:%G %a %n'` on the directory and both files; `ls` shows two names. Compare each file's SHA-256 with the digest the private operations record holds for the stack's copy of the same value (compare digests, never values). `getfacl` shows no extra entries.

**Rollback.** Remove the two files (`shred -u`). The units have no LoadCredential source until step 4, so nothing breaks.

### Step 4: units and drop-ins installed, timer not enabled

**Interpreter.** The host's distribution has no CPython 3.14, and the repository pins 3.14.10. Install that exact version as a self-contained build with `uv python install 3.14.10 --install-dir /opt/catalyst/python` (uv verifies the build's published checksum), `root:root`, not writable by any publisher. Create the locked environment from it with `uv venv --python /opt/catalyst/python/cpython-3.14.10-*/bin/python3.14 /opt/catalyst/onboarding-python` and `uv pip install --require-hashes -r requirements/base.txt`. The environment and everything under `/opt/catalyst` are `root:root`, with no group or other write, so no publisher can alter the interpreter or its packages. The container image takes the same CPython 3.14.10 from its pinned Wolfi package (`scripts/install_python_runtime.sh`). The host cannot install that package, so it uses the standalone build of the identical version; the hash-locked dependencies are the same. Before step 7, check that `/opt/catalyst/onboarding-python/bin/python -VV` reports 3.14.10. Never substitute another Python version: a mismatch is a stop.

**Do.** From the reviewed checkout pinned at `/opt/catalyst/onboarding-source` with its locked environment at `/opt/catalyst/onboarding-python`, install:

- `deploy/production/onboarding-source-role` and `onboarding-source-cycle` to `/usr/local/libexec/catalyst/`, `root:root 0755`;
- `catalyst-onboarding-source@.service`, `catalyst-onboarding-source-cycle.service` and `.timer` to `/etc/systemd/system/`;
- the nine drop-ins, each to `/etc/systemd/system/catalyst-onboarding-source@<role>.service.d/source-role.conf`;
- the enrollment drop-in (`enrollment.conf` in the same directory) that supplies the database host, name and common settings for `discover` and `django_history`, and `User=root` for `discover`; it must not add a write path, since the repository drop-ins already grant each role's one. For both roles it also names the profile of the running application, `CATALYST_PARITY_CONFIG` and `CATALYST_PARITY_SHA256`: the same file and the same digest, readable for the user of `django_history`, and not below `/home`, which these units do not see. The agreement settings and the release mode come from this file alone. Without it every signing step and every mailbox release is held (`held_bad_config`). When a later release changes the profile, both files get the new one in the same release: an outdated profile is not noticed in every case.

Then `systemctl daemon-reload`. **Do not run `systemctl enable` or `systemctl start` on the timer.**

**On a host that has these units from an earlier release,** install them again before step 7: first replace the checkout (step 8a, "Checkout"), then run this block. Two of them changed with version 0.7.0, the unit of the whole cycle and the drop-in of `django_history`. The block leaves the enrollment drop-ins as they are: both have to name the profile (above), and the last check below shows it. The new units fit an earlier checkout too.

```sh
cd /opt/catalyst/onboarding-source/deploy/production
for f in catalyst-onboarding-source@.service catalyst-onboarding-source-cycle.service catalyst-onboarding-source-cycle.timer \
         catalyst-onboarding-source@*.service.d/source-role.conf; do
  install -D -o root -g root -m 0644 "$f" "/etc/systemd/system/$f"
done
systemctl daemon-reload
```

**Verify.**

```sh
systemctl is-enabled catalyst-onboarding-source-cycle.timer     # disabled
systemctl is-active  catalyst-onboarding-source-cycle.timer     # inactive
systemd-analyze verify /etc/systemd/system/catalyst-onboarding-source@identity.service   # one per role; no output
for r in discover django_history flask_history identity membership mailbox agreements correspondence assemble; do
  systemctl show "catalyst-onboarding-source@$r.service" -p User -p PrivateNetwork -p CapabilityBoundingSet \
    -p ReadWritePaths -p BindPaths -p BindReadOnlyPaths -p NoNewPrivileges -p ProtectSystem
done
systemd-analyze security --no-pager "catalyst-onboarding-source@identity.service"   # record the exposure level per role
for r in discover django_history; do                             # twice the same two lines: the profile of the running application
  systemctl show "catalyst-onboarding-source@$r.service" -p Environment --value | tr ' ' '\n' | grep '^CATALYST_PARITY_'
done
```

Expect for `discover`: `ReadWritePaths` equal to the batch directory and no other; for `django_history`: `ReadWritePaths` equal to its own source directory and no other (the template's `ProtectSystem=strict` otherwise makes both read-only, and each must write exactly that one place). `django_history` also has `BindPaths` equal to its own source directory and `BindReadOnlyPaths` equal to the batch: its user cannot pass through the source root, which is `root:root 0750`. Expect for each of the six external roles: `User=catalyst-source-<role>`, `PrivateNetwork=yes`, an empty capability bounding set, exactly one writable path equal to its own directory, read-only paths equal to its own `pins`, its own `captures` and the batch, `NoNewPrivileges=yes`, `ProtectSystem=strict`. For `assemble`: `User=root`, `PrivateNetwork=yes`, only `CAP_DAC_READ_SEARCH`, one writable path (the publication directory). The installed files' digests equal the repository's. `systemctl list-unit-files 'catalyst-onboarding-source*'` shows nothing `enabled`.

**Rollback.** Remove the installed unit and drop-in files and the two executables; `systemctl daemon-reload`. The timer was never enabled.

### Step 5: monitoring through the existing health alert route, plus a dead-man

**Do.** Use the existing application-health report (`deploy/production/app-health-report.sh`) and its estate timer; add no timer, queue or alert channel. The report already emits, from `CATALYST_MONITOR_ONBOARDING_SOURCES=1`: `onboarding.timer_stopped`, and per role `onboarding.<role>_failed` (unit not loaded, result not `success`; a publisher's run ends with an error for a fault only, never for people who are held on purpose, see step 9) and `onboarding.<role>_stale` (no run ended within 180 seconds). The stale code is the cycle's dead-man: a cycle that silently stops raises it within the report's own interval. The estate's existing dead-man on the report timer itself covers the reporter.

The report asks systemd when each unit last ended, and systemd forgets a unit that ended well as soon as no other unit names it. `catalyst-onboarding-source-cycle.service` therefore names every unit it starts in `After=`, and its timer keeps it. Never drop one of those lines: that source would be called stale after every good run. While the timer is off (until step 10) systemd forgets good runs again, so in step 9 the unit's own line is the proof that it ran. While a unit runs, systemd shows neither the end nor the result of its last run, so the report waits for the end of a run under way, and reads once more when one began during the reading. It waits at most 140 seconds in all.

Leave `CATALYST_MONITOR_ONBOARDING_SOURCES` at `0` until step 10. With `1` and the timer deliberately disabled, the report would raise `onboarding.timer_stopped` as a false alarm during steps 6 to 9.

**Verify.** Set the variable to `1` for **one manual run** of the report and confirm the only code is `onboarding.timer_stopped`, plus `*_stale` for roles that have not run (expected before step 9); set it back to `0`. Confirm the alert route delivers one synthetic high-severity code to the operator destination and records a transition when it clears (the rehearsal in `deploy/production/README.md`, local alert rehearsal, is the model). Record the route's identifier, not its address.

**Rollback.** Nothing is installed; restore the variable to `0`.

### Step 6: the release with migrations 0009 to 0011

**Do.** Roll the attested image out through the guarded rollout. Workflow migrations `0009` (source role grants), `0010` (journey grants) and `0011` (source waits) grant column-level privileges to the application and `catalyst_source` roles and **fail closed** if the source role does not exist: `the source role ... does not exist: run scripts/provision_db_roles.py, then migrate`. Step 2 is therefore a hard precondition. Activation settings stay off, and the onboarding-history overlay (`onboarding-history.compose.yaml`) is **not** activated in this step.

**Verify.** `catalyst_release applied` (as `guarded-rollout.sh` runs it) lists `workflow` `0009`, `0010` and `0011`. As `catalyst_source`, a `SELECT` on a granted column succeeds and an `INSERT`, `UPDATE` or `DELETE` on any table fails with a permission error and, being read-only by default, a write fails even where a grant exists. The application role can update exactly the two wait columns. `tests/test_source_role.py`'s proofs have their production equivalent in this readback; record the counts, not the rows.

**Rollback.** The guarded rollout's own rollback to the previous image. The migrations only add columns and grants; reversing them revokes the same privileges and drops the two columns, and is an owner decision after step 7 because earlier rows may carry wait counters.

### Step 7: IMMEDIATE_HOLD, then native-role proofs and synthetic refusals

**Do.** First place the hold, then activate the overlay:

```sh
install -o root -g root -m 0640 /dev/null /var/lib/catalyst/onboarding-history/publication/IMMEDIATE_HOLD
```

Then activate the read-only publication mount in web and worker (the overlay, after the private `docker compose ... config` preflight in `deploy/production/README.md` shows `read_only: true` and `bind.create_host_path: false` for both). Recreate web and worker with it.

**Verify (native-role proofs).** For each role, with a runtime override, never by editing an installed file, run a probe in the role's own sandbox:

```sh
d=/run/systemd/system/catalyst-onboarding-source@identity.service.d
mkdir -p "$d" && printf '[Service]\nExecStart=\nExecStart=/bin/sh -c "id; touch /var/lib/catalyst/onboarding-history/sources/membership/x; echo rc=$$?"\n' > "$d/zz-probe.conf"
systemctl daemon-reload && systemctl start catalyst-onboarding-source@identity.service; journalctl -u catalyst-onboarding-source@identity.service -n 5 --no-pager
rm -r "$d" && systemctl daemon-reload
```

Expected, per role: the effective user and groups are the unit's; a write into another source's directory, into the publication directory, into the batch, into its own `pins` or `captures`, and a write anywhere else on the filesystem each fail; a socket connection fails (no network); the secrets directory is not visible. The assembler can read the seven source directories and write only the publication directory. Repeat with `discover` and `django_history`: each can write only its one `ReadWritePaths` directory (discover the batch directory, django_history its own source directory) and nowhere else; they connect as `catalyst_source` and as no other login, and refuse to start under any other login, process role or held secret (their existing guards).

**Verify (synthetic refusals).** With a single synthetic obligation and a scratch estate (not the live directories), each of the following is held and counted, and none publishes a positive: no pin; an expired pin; a pin with another dataset or `query_sha256`; `unknown_intervals` not empty or `complete` not true; a capture whose digest differs from the pin; a capture or pin with two links; a source directory with mode `0755`; a source directory with another owner; a case register pin without the approved `register_sha256` or complete unassigned coverage; agreements with the wrong template tuple. The scratch run prints counts and codes only. While the hold stands, the live runtime refuses every lookup in both web and worker, and the refused action is held, never completed or failed.

**Rollback.** The hold stays. Remove the overlay and recreate web and worker. Delete the `zz-probe.conf` runtime drop-ins (they live in `/run` and vanish at reboot).

### Step 8: custodian capture access, per source

**Do.** For each of the six external sources, the named custodian (recorded in the private operations record with the date of the approval) does the following with their own `catalyst-cust-<ext>` identity, and nothing else:

- produces `pins/<scope>.json` and the matching `captures/<capture_sha256>.json` from the authoritative source, with the streams in the table of `deploy/production/README.md` and `035` section 18, as `0640`, one link, owner `catalyst-cust-<ext>`, group `catalyst-capture-<ext>`;
- supplies the role configuration values: `capture_uid` (the custodian UID), `pins`, `captures`, `dataset` and `query_sha256`; the case register also `inventory_sha256`, `coverage_sha256` and `reviewed_at`; agreements also `required_versions`, and the tenant and writer-fence digests the NDA steps check. Root installs each as `/etc/catalyst/onboarding-source/<role>.json`, `0640`, per section 2.

`django_history`'s configuration (`batch_directory`, `source_directory`, `revocation: bounded`), `discover.json` (`batch_directory`, `limit` from 1 to 128) and `assemble.json` (`batch_directory`, the common `source_directory`, `publication_directory`, `publisher_uids`) are root's.

**Verify.** Per source: the custodian can write only `pins` and `captures` (not the publisher directory); the publisher user can read both and write neither (`sudo -u catalyst-source-<ext> test -r ...; test ! -w ...`); another source's publisher cannot even list them; the files' modes, owners and link counts match; the configuration parses and holds exactly the documented keys. Record, per source, the approving custodian's role and the date, never a name or a path.

**How a publisher's run ends.** Status 0: nobody was held, or everybody who was is held on purpose; the unit's line counts them by reason. Status 1: a fault held at least one request, also when other people in the same run are held on purpose; `faults` in the line says how many. Status 2 (`source configuration or discovery batch unavailable`): the configuration or the batch cannot be read, and there is no line. `django_history` runs as a management command, so it ends with status 1 for both kinds of error and its last line says which. Step 9 lists every reason. Status 1, status 2, a unit that will not start and `onboarding.<role>_failed` are faults to repair, never expected holds.

**Rollback.** Remove the files the custodian placed and the six configuration files. The publishers then fail hard on the missing configuration (status 2) and publish nothing, which is the safe state.

### Step 8a: the identity and correspondence capture producers (added 2026-12-20, beads `catalyst-v2-dy7.9.3` and `dy7.9.7`)

For the identity and correspondence sources, step 8's hand-placed pin and capture are replaced by producers in the
repository: `manage.py catalyst_onboarding_capture identity` and `... correspondence`, started together by
`onboarding-source-cycle` after discover and before the publishers. The commands for the identity source are in
step 8c. The agreements source has its producer too (the last part of this step, and step 8b). The mailbox source uses the producer described below. Only items 1 to 6 below are
needed for the release; commissioning the producers is a separate host change with its own authorization. The cycle script
starts all six producers and all four suppliers, so a missing unit makes every cycle report failure: it is installed last of
all, once everything here, in steps 8b and 8c and in the history, membership and mailbox checks below has run by hand.

**Before the release that carries migrations `0018` through `0020`** (host and secret changes, each needing the owner's
go):

1. Read-only: the serving pointer and the nine existing roles, catalog facts only, as in step 2. Load the target
   image on the host; item 4 and the guard both need it present.
2. Check the existing identity, correspondence and agreements passwords. Create `capture_flask_history_password`,
   `capture_membership_password` and `capture_mailbox_password` beside `source_password`, same owner and mode, three different values. Never print them.
3. Add the three new secret mappings to the host's reviewed compose definition (one re-render from the release commit) and
   record the new `compose_sha256` for the rollout evidence. Only the provisioning service mounts them.
4. Run role provisioning with the **target** image (the serving image does not know the three new roles). Expect
   `12 roles ready`.
5. Read-only, for each of `catalyst_capture_flask_history`, `catalyst_capture_membership` and `catalyst_capture_mailbox`: can log in, has no other
   attribute, inherits nothing, is a member of nothing, defaults to read-only transactions, holds no table privilege
   yet, and is a different login from the others.
6. Read-only, with the target image: `catalyst_release readback roles` shows all three roles; the applied and known
   migrations include `workflow.0018_capture_agreements_custody_grants`,
   `workflow.0019_history_membership_grants` and `workflow.0020_mailbox_grants` (check against the migrations between the serving commit and the
   release commit; if others exist, list them too).

The guard's preflight refuses `database_role_missing` before the fence if item 4 was skipped. Nothing is stopped, but
the refusal still leaves a hold that must be reconciled before the next run. After the release the migrated-stage
readback requires each capture role to read at least one table and write none (`capture_role_grants_differ`, shared
by all three roles; the readback file says which). Build the release with `scripts/build_release_package.py` and
`scripts/rollout_evidence.py`, never the superseded private builder.

**Commissioning the producers** (after that release; each item applies to both unless it says otherwise; for the identity source it
says what step 8c does):

- **Identities.** Per producer, three different UIDs: the producer `catalyst-cust-<source>` (`capture_uid`), its input
  supplier (`inputs_uid`) and the source's publisher (`publisher_uid`). No other process may run as a producer's
  identity. The README names suggested supplier identities; the correspondence supplier is `catalyst-supply-correspondence`
  (see "The Sent-listing supplier" below), a member of `catalyst-capture-correspondence` and of its own group
  `catalyst-supply-correspondence`, and deliberately not of `catalyst-onboarding-config`.
- **Secrets.** A second copy of each password at `/etc/catalyst/onboarding-source/secrets/<name>`, `root`, `0600`, for
  the unit's `LoadCredential`. Step 3's two files become four: `secret_key`, `source_password`,
  `capture_identity_password`, `capture_correspondence_password`. The correspondence supplier's credential is a fifth,
  `supply_correspondence_password`, which only the owner can provide (see "The Sent-listing supplier"), and the identity
  supplier's a sixth, `supply_identity_password` (step 8c).
- **Checkout.** Replace the pinned `/opt/catalyst/onboarding-source` with the release commit's files and update the environment
  (the first block of step 8b and its item 4 have the commands; remove an older `onboarding-source.before` first, unless
  `/root/onboarding-setup/before.tar` exists: then the way back of step 8b needs it). The units run `manage.py` from there;
  without the command every run fails. Then run the block of step 4 again, because a release can change those units too.
- **Directories.** `pins` and `captures` as in section 2. `inputs` per source is owned by its supplier, group
  `catalyst-capture-<source>`, `0750`; each input file is owned by the supplier with that same group, `0640`, one link.
  Without the group the producer cannot read them; without the directory the unit does not start. A producer reads
  its `inputs` and cannot write it.
- **Identity inputs.** `provider_proof.json` (at most 180 seconds old) in `inputs`, written in every cycle by the identity
  supplier. Step 8c sets it up. Historical addresses come from the completed import.
- **Correspondence input.** `sent_listing.json` (version 2, at most 180 seconds old): every mail in the service mailbox's Sent
  folder, as digests, including mail without a usable Message-ID. It lists the To recipients only (a Cc or Bcc
  recipient is not listed), and a file larger than 8 MiB is refused, not truncated. It needs read-only access to that
  folder, which the producer must never hold. The supplier writes it. Even a fresh version 1 file
  lacks a count-checked inventory and must be replaced by a new supplier run before publication.
- **Inputs, both.** Digests only, `complete`, a count, and the canaries that prove the supplier's tool normalizes as
  the producer does (they prove the tool, not each record). The contracts are the module docstrings of
  `workflow/onboarding_identity_capture.py` and `workflow/onboarding_correspondence_capture.py`. A supplier must
  refresh a 180-second input at least once per cycle. Both suppliers are in the repository: the correspondence
  source's is described below, the identity source's in step 8c.
- **Configuration.** `/etc/catalyst/onboarding-source/<source>-capture.json`, `root:catalyst-capture-<source>`, `0640`,
  with the keys the README lists (the publisher of the same source, a member of that group, can read the file: it holds no
  secret). The correspondence file also carries `signing_base_url` (added by `dy7.9.12`): the
  origin the agreement service signs at, the same value as the application's `CATALYST_AGREEMENT_SIGNING_BASE_URL`
  (https, a host and nothing else). The producer digests it itself and compares it with the request's binding, and
  never reads the application's settings for it. Without the key the producer still serves every other obligation and
  refuses each NDA signing link (`signing_origin_unconfigured`), so that link is held; a key whose value differs from the
  application's makes the link `binding_mismatch`, held. Each publisher's own configuration must name the producer's dataset
  (`identity-projection-1`, `correspondence-projection-1`) and the `query_sha256` the producer prints, or it refuses
  the pin. Refresh it whenever a release changes the producer's rules.
- **Units.** Install the `catalyst-onboarding-capture@.service` template, both drop-ins, the launcher
  `onboarding-capture-role` and an enrollment drop-in per producer with the database host and name; for the correspondence
  supplier the template `catalyst-onboarding-supply@.service`, the drop-in
  `catalyst-onboarding-supply@correspondence.service.d/supply-role.conf` and the launcher `onboarding-supply-role`
  (`root:root 0755`, beside the other launchers). **Before** reinstalling
  `onboarding-source-cycle`, which is last (step 8b, item 9): the supplier's prerequisites (below) exist, and
  `systemctl start catalyst-onboarding-supply@correspondence.service` has been run once by hand, by the operator, and has
  written a listing the producer accepts (see the supplier's Verify). The cycle script also starts the supplier, so a missing
  supplier unit, user, secret or configuration makes every cycle report failure and leaves the
  correspondence source held (the producer refuses a listing older than 180 seconds).
- **Verify.** For each unit, the native-role proof step 7 runs for the publishers: it starts under its own identity
  with its sandbox directives (some that the `django_history` unit lacks) and reaches the database and nothing else.
  With no inputs a producer exits non-zero, writes no pin and withdraws any it finds; its publisher reports
  `held_no_pin` and ends with an error. With synthetic inputs under the hold, one request per source round-trips to a receipt. Run one cycle
  by hand and record its elapsed time against 135 seconds. In step 9, add the producers' journal lines to the evidence.

**The Sent-listing supplier (added 2026-12-20, bead `dy7.9.13`).** `workflow.onboarding_sent_supplier`, run as
`catalyst-onboarding-supply@correspondence.service`, is the correspondence producer's supplier. It runs as its own user
`catalyst-supply-correspondence` (the producer's `inputs_uid`, a member of `catalyst-capture-correspondence`), a third identity
beside the producer `catalyst-cust-correspondence` and the publisher `catalyst-source-correspondence`, and it may write only the
producer's `inputs` directory (`/srv/catalyst/onboarding-capture/correspondence/inputs`, `catalyst-supply-correspondence:catalyst-capture-correspondence`,
0750) and read only its own configuration and credential. It lists the service mailbox's Sent folder read-only, as digests (the
README states the exact commands and the refusals), opens no database connection, imports no model and reads none of the
application's settings or secrets, so the producer still holds no mailbox credential and the supplier holds no database login.

- **Prerequisites (all four exist before anything is started, the cycle script included).** (1) The group and user:
  `groupadd --system catalyst-supply-correspondence` and
  `getent group catalyst-onboarding-supply >/dev/null || groupadd --system catalyst-onboarding-supply` (the suppliers' shared
  configuration group, which step 8b creates too), then
  `useradd --system --no-create-home --shell /usr/sbin/nologin --gid catalyst-supply-correspondence --groups catalyst-capture-correspondence,catalyst-onboarding-supply catalyst-supply-correspondence`;
  the user's UID is the producer's `inputs_uid`. (2) The `inputs` directory of the correspondence producer exists, owned by
  that user, group `catalyst-capture-correspondence`, `0750` (step 1 and section 2). (3) The configuration, below. (4) The
  secret, below, which is the one item the owner supplies.
- **Configuration.** `/etc/catalyst/onboarding-supply/correspondence.json`, `root:catalyst-supply-correspondence`, `0640`, in the
  directory the four suppliers share, `/etc/catalyst/onboarding-supply`, `root:catalyst-onboarding-supply`, `0750`: the
  supplier is not in `catalyst-onboarding-config` and cannot read the publishers' configuration. Keys: `environment`, `host`, `user`,
  `password_file`, `folder` and `inputs`, and optionally `imap_port`, `allowed_hosts`, `user_sha256`, `denied_user_sha256`,
  `takeover`, `ca_file` and `test_host` (module docstring of `workflow/onboarding_sent_supplier.py`). `environment`, `host`,
  `user`, the allow-list, the login pin, the first-generation denial and any swap value are the application's own for the same
  mailbox and are judged by the same rules; `password_file` is
  `/run/credentials/catalyst-onboarding-supply@correspondence.service/imap_password`. The production launcher refuses a
  configuration whose `environment` is not `production`. The configuration file and its directory are read as the
  publishers' are: both must be owned by `root`, with no group-write and no other access beyond the supplier's own group.
  (The unit could bind only that one file instead of reading a directory; the own directory gives the same narrowing with
  the group and mode checks the other roles already pass, and a bind of a single file has no precedent in this unit set and
  cannot be proved here.)
- **Secret.** `/etc/catalyst/onboarding-source/secrets/supply_correspondence_password`, `root`, 0600, loaded only by this unit
  as a systemd credential (the unit lists the secrets directory as inaccessible, because the service manager reads the
  credential before the unit's own view is built; the first start proves it, see Verify). Never printed. At run time every
  supplier takes its credential only as the service manager hands it over (root's, mode `0440`, one link, and an access list that
  lets nobody but root and the supplier's own user read it) or as a file of its own that is closed to everybody else.
- **The login rate.** After a refused login the supplier does not log in again until a cool-down has passed: 5 minutes,
  doubling with each further refused login up to 1 hour. A host that cannot be reached or trusted waits a fixed 60 seconds.
  Inside a cool-down a run exits non-zero with `auth_backoff` (or `network_backoff`) without connecting, so the cycle's
  output and the health report show it; one small state file, `sent_supplier_backoff.json`, in the supplier's own `inputs`
  directory records it, and a written listing clears it. MXroute's own login and rate limits are not known; this keeps a
  wrong or rotated credential from being tried every cycle against the provider, and the owner reviews the periods once
  the provider's limits are known. After fixing a credential, remove the state file to retry at once.
- **Completeness and timing.** Compare the EXAMINE message count with the distinct UIDs from SEARCH.
  Check every header batch and repeat SEARCH. Both inventories must agree. Gaps between UIDs are valid.
  Only new UIDs at or beyond the original UIDNEXT allow one repeat under the same login, original
  observation time and six-second read budget. A new UID namespace, loss of a message, second change,
  short batch or ambiguous response refuses publication. See [RFC 9051 §2.3.1.1](https://www.rfc-editor.org/rfc/rfc9051.html#section-2.3.1.1).
  Preserve the five-second socket limit and twelve-second unit limit. A 20,000-message synthetic folder
  required 40 batches of 500 with little spare time. Measure real size and elapsed time at the authorized
  first start. A timeout leaves the prior file to expire. If the folder does not fit, keep the cycle held
  and review the supplier and whole-cycle budgets together under `dy7.9.18`. Never truncate the inventory.
- **Digests are pseudonymous.** The recipient digests are unsalted SHA-256 of normalized addresses: pseudonymous, not
  anonymous, and reversible by a dictionary of addresses. Keyed digests are an owner decision (bead `dy7.21.1`); until it is
  made the file's mode and group, and the supplier's and the producer's isolation, are its protection.
- **Secret handling.** The credential is a second copy of the service mailbox's credential (or the alternative the owner
  decides, below); it is never printed, never logged and held by this unit only.
- **Schedule.** No timer of its own. `onboarding-source-cycle` starts the supplier beside discovery and waits for it before the
  producers (the supplier takes discovery's own 12-second slot, so the cycle stays at 128 of 135 seconds; after discovery it
  would take 140). A pin may rest on the listing until 180 seconds after its `observed_at`, so a listing refreshed on a separate
  schedule would only shorten what the pin can be relied on for. A supplier that fails is named in the cycle's output and stops
  nothing else; the producer refuses the stale listing, withdraws its pins and the correspondence publisher holds.
- **Credential separation.** The supplier needs read-only access to the service mailbox's Sent folder.
  Under `bbl.35`, the technical operator must confirm the provider's available IMAP restrictions, distinct
  login and revocation procedure. A panel API key does not establish an IMAP grant. Using a mailbox
  password with a read-only client still gives the holder the password's wider privileges. Keep access
  blocked until the credential arrangement and host change have separate authorization.
- **Verify** (after the host change, with a synthetic mailbox first where one exists). The unit starts under its own identity
  with its sandbox directives and reaches the mail host and nothing else (confining it to the host's addresses needs those
  addresses and is open below); `systemctl show` reports `User=catalyst-supply-correspondence`; the credential file under
  `/run/credentials/` is root's with mode `0440`, and its access list names that user and no other; the supplier cannot write any path but its `inputs` directory and
  cannot read `/etc/catalyst/onboarding-source/secrets`, the batch, a pin or a capture; one run writes a `sent_listing.json` (owned by the supplier,
  group `catalyst-capture-correspondence`, 0640, one link) whose `count` is the service mailbox's Sent entries as digests, and the
  correspondence producer accepts it (no `input_stale`, `input_untrusted` or `input_malformed`); with the credential removed
  or wrong, the unit exits non-zero with a code, no new file appears and the producer refuses the old one after 180
  seconds. Start the unit by hand once before the cycle script is reinstalled and keep the status line it prints (codes,
  counts, `elapsed_ms`; no identifier). Run one cycle by hand and record its elapsed time against 135 seconds.
- **Failed first start.** Leave the immediate hold in place and timer disabled. Record the UTC time, revision,
  unit result, exit status, reason, aggregate counts and elapsed time in restricted custody. Preserve the
  failed run. Check the credential mount, declared identity, service permissions and unit journal without
  reading or printing a password. Honor login backoff. For a proved sandbox mount conflict, only with
  explicit owner authorization may the operator remove the one token hiding the source secrets directory
  from this supplier's `InaccessiblePaths`. Preserve every other path and control. Verify filesystem
  permissions still deny that directory to the service user. Otherwise leave it blocked. Compare the
  effective unit, reload, repeat once under hold and restore the approved baseline on failure. Escalate
  unresolved provider administration to the designated technical contact.
- **Monitor.** Verify a failed or stale supplier reaches the existing health report. Follow the confirmed
  change notification through an unchanged outage, a recovery and a fresh failure. Verify the saved
  cursor survives restart and an unsuccessful notification stays pending. Never create a second timer.
- **Provider copy trial (`dy7.9.14`).** Under its own staging approval use a synthetic recipient. Establish
  the correct mailbox and folder first. Run one credential link, one setup invitation and one withdrawal
  link separately. Before and after each, retain the independent folder counts, times, accepted submission
  and matching outcome privately. Check exact ID and destination. A missing or rewritten ID or an
  unexplained copy holds. Do not resend to test a missing copy. If copies are stored, prove an exact
  durable match to a single delivery before commissioning. A recipient or event alone cannot clear it.
- **Rollback of the supplier.** Remove its drop-in, and only that: the unit template, the launcher, the shared group and the
  directory `/etc/catalyst/onboarding-supply` belong to the other three suppliers as well and go only with the last of
  the four. Remove the supplier's copy of the credential
  (`shred -u /etc/catalyst/onboarding-source/secrets/supply_correspondence_password`), `/etc/catalyst/onboarding-supply/correspondence.json`
  and `sent_listing.json` with the backoff state file from the producer's `inputs` directory; set the
  `catalyst-supply-correspondence` user `NOLOGIN` and, once nothing refers to it, delete it with its group. Reinstall the
  previous cycle script **first** so no cycle starts a removed unit. What cannot be undone: digests the supplier already wrote
  (and any pin the producer built on them, which expire on their own within 180 seconds), and the logins already made to the
  mail host and whatever the provider logged for them.

**Open before activation:** network confinement of both producers, and of the Sent-listing supplier to the mail host's
addresses, to the database and the mail host respectively. The supplier's network is **not IP-restricted yet**: the unit only
limits address families, and the allow-listed host and the peer check in the client are what keep the credential from any
other server (the `django_history` unit has the same gap); a health part for the producers (the health report names the
supplier's unit as `onboarding.supply_correspondence_failed` and `_stale`); retention and erasure treatment of capture, pin and input files, and whether address and
Message-ID digests may stay unkeyed (owner decisions); and the credential the correspondence supplier reads (above).

**Rollback.** Reinstall the previous cycle script first, then remove the drop-ins, the supplier's included, and the unit templates
and launchers only when the agreements producer and its suppliers do not use them either; restore each publisher's previous
configuration, and set both roles `NOLOGIN` (do not drop them). Removing only one producer also needs a cycle script without it;
the repository keeps only the script that starts all five. `0012` and `0013` are not
forward-only, so a code revert to an image without them is allowed; it leaves both roles and their grants in place,
unused once the units are gone.

**The agreements capture producer and its envelope-listing supplier (added 2026-12-21, bead `catalyst-v2-dy7.9.6`).** The
agreements source has the same two parts: `manage.py catalyst_onboarding_capture agreements`
(`catalyst-onboarding-capture@agreements.service`, run as `catalyst-cust-agreements` with the SELECT-only
`catalyst_capture_agreements` login) and its supplier `workflow.onboarding_agreements_supplier`
(`catalyst-onboarding-supply@agreements.service`, run as `catalyst-supply-agreements`). The producer derives instruments,
envelopes and signatures from the application's intent rows and the supplier's `envelope_listing.json`, takes provider state from
the listing alone, and holds each completed instrument of a type whose gate is `signing_and_custody` (production's setting for
both kinds), independently of the application's own custody column, unless the stored document is proven
independently (step 8b, bead `dy7.9.20`): `custody_unproven` when nothing is stored for it, `custody_mismatch` when what is stored
does not prove it. Its `exceptions` stream holds on duplicate, foreign,
conflicting, declined, expired, cancelled, replaced, historical (an imported first-generation record of the person in
any of `agreement`, `legacy_agreement_import`, `ua_details_capture` or `signing_history`), wrong-template,
`custody_unproven` and unknown-outcome evidence. Two more exceptions are nobody's own state, so the publisher reports them as
faults (step 9): `custody_mismatch`, and `unplaceable`, a record of no case that the listing cannot place by its envelope. The same commissioning rules as above apply, with **four** different UIDs (`capture_uid`, `inputs_uid`, `custody_inputs_uid` and
`publisher_uid`), and the migration is `workflow.0016_capture_agreements_role_grants`. **The users, groups, directories, units,
launchers and configuration files of this source are installed, started and checked in step 8b, not here:** the producer refuses
any configuration without `custody_inputs` and `custody_inputs_uid`, and its unit does not start without the custody supplier's
directory. This part says what they are and what has to be settled first.

Only the owner can supply items 2 and 3 and the values of item 4 (nothing below is created or started by the repository):

1. **The supplier identity** `catalyst-supply-agreements` (member of `catalyst-capture-agreements` and of
   `catalyst-onboarding-supply`), the producer identity
   `catalyst-cust-agreements` and the group `catalyst-capture-agreements` (both from step 1); `inputs` at
   `/srv/catalyst/onboarding-capture/agreements/inputs`, owned by the supplier, group `catalyst-capture-agreements`, `0750`.
2. **An agreement-service token**, at `/etc/catalyst/onboarding-source/secrets/supply_agreements_password`
   (`root`, `0600`, loaded only by the supplier's unit as the credential `provider_token`). Its scope is unverified: whether the
   service can issue a token that reads and cannot write is not known for the installed version and has not been canaried. The
   supplier's code makes exactly three exchanges, all reads: `GET /envelope`, `GET /envelope/{reference}` and
   `POST /envelope/get-many` (enforced in code, not by the token), but the owner should prefer a token that cannot write.
   The token's user must be an administrator of the team: the service's list leaves out documents whose visibility is above that
   user's role, and its count leaves them out too.
   **Commissioning gate:** before enabling, canary the token's scope with a real write, never with that POST, and record the
   result. A network rule that allows only GET would stop every pass.
3. **The role login** `capture_agreements_password` (a different value from every other login), provisioned with the other roles
   (`12 roles ready`), and its copy at `/etc/catalyst/onboarding-source/secrets/capture_agreements_password` for the unit.
4. **The producer's configuration** `/etc/catalyst/onboarding-source/agreements-capture.json` (`root:catalyst-capture-agreements`,
   `0640`; the publisher of the same source, a member of that group, can read it: it holds no secret) with `capture_uid`, `inputs_uid`,
   `custody_inputs_uid`, `publisher_uid`, `pins`, `captures`, `inputs`, `custody_inputs`, `batch_directory`, `dataset`
   (`agreements-projection-1`), `provider_tenant_sha256`, `writer_fence_sha256`, `single_writer_until` and `required_versions`
   (the digest of each agreement kind's approved template version); and **the supplier's configuration**
   `/etc/catalyst/onboarding-supply/agreements.json` (`root:catalyst-supply-agreements`, `0640`) with `environment`,
   `provider_url`, `provider_address`, `ca_file`, `token_file`, `inputs`, `tenant_sha256`, `template_refs` and `page_size` 100. The agreements
   publisher's own configuration must name the producer's dataset, the tenant, the fence and the `query_sha256` the producer
   prints.

**`envelope_listing.json` is personal data.** It holds unkeyed SHA-256 digests of recipient addresses, which anyone who can guess
an address can confirm (dictionary-reversible); it is `0640`, one link, in a directory only the supplier and the producer's group
can read, and it is the supplier's output only. Keyed digests are tracked in bead `dy7.21.1`. Treat the file, the backoff file and
any copy under the corporate retention and privacy rules (no copy into evidence, tickets or chat).

**Further commissioning gates (each recorded before the supplier or the producer is enabled).**

- **Agreement coverage before enabling this source.** A read-only canary must show that the envelope
  listing contains the envelopes of the **independently signed agreements** (the User Agreements
  without a case, `ua_details_capture` rows with no application). Read-only production evidence (2026-12-21): 27 unattached
  `ua_details_capture` records; all 27 ids have the same id format as native v2 envelopes; none is bound to a legacy token and
  none is a v2 instance. If **any** of them cannot be placed by the listing, every subject is held: that is a **hold-all, not
  a pass**, and the pass's JSON line says so as `"counts": {"unplaceable_unattached_records": N}` (a code and an integer, no
  identifier), and the publisher holds everybody with the fault `held_unplaceable_history`; enabling the source with N above
  zero publishes nothing for anyone. The canary is a live provider read, made
  only under the commissioning authorization for this step, and its result (the count, never an id) is recorded. Also record a
  known independent envelope and a case-linked envelope, both chosen by the owner, appearing in the listing (by digest). The
  hold-all is cleared by covering the account, never by weakening the producer.
- **Address-coverage limit (recorded, not fixed here).** A record of no case keeps no personal column, so it is placed only by
  its envelope's recipients in the listing. A person whose earlier envelope used a different address from the one
  they apply with is placed as another person's, and their history is not seen by this producer.
- **The gate column is migration-only trust.** The producer reads `agreements_agreementtype.gate` and asks for the custody
  proof for any value other than `signing`. Only the migration owner can change that column (the application
  role cannot update it), so the hold rests on that trust; there is no independent check that the value is the owner's.
- **List shape:** verify the real `GET /envelope` list shape (page keys, status and recipient vocabulary, the count) and the real
  `POST /envelope/get-many` answer (step 8b, gate (a)) against the installed agreement-service version. The supplier refuses a page it does not recognise, so a shape it was not written for shows
  as a refused listing, never an empty one.
- **Scale:** the supplier's whole read must finish within 6 seconds (`deadline_exceeded`) and the document within 8 MiB
  (`listing_too_large`); an account too large for either is refused and the producer and publisher hold (fails closed). Raising
  the bound is a deliberate code change, not a configuration.
- **Network:** an operator-installed drop-in for `catalyst-onboarding-supply@agreements.service` may set `IPAddressDeny=any` and
  `IPAddressAllow=<the pinned provider address>` (the address the supplier's configuration pins); it is not shipped because the
  address is the operator's own.

**Verification and rollback (agreements)** are step 8b's: its first run by hand, its gates and its way back, which also deletes
`envelope_listing.json` and the supplier's backoff file (`agreements_supplier_backoff.json`). The cycle script starts this supplier
beside discovery, so the cycle's budget is unchanged at 128 of 135 seconds.

### Step 8b: the independent custody proof for the agreements producer (added 2026-12-21, bead `catalyst-v2-dy7.9.20`)

**What.** A completed agreement of a gated type is held as `custody_unproven` until its stored document is proven by something
that is not the application. The proof has three independent parts that must all agree: the application's insert-only records
(`StoredDocument` for each item of the case, instance and envelope, and its `CustodyEnvelope`), the provider's own list of the
items on the completed envelope (the envelope listing, version 2, carries each envelope's `items` as digests) and a measurement
of the sealed files made by a program that holds no key and no database login: `workflow.onboarding_custody_supplier`, run as
`catalyst-onboarding-supply@custody.service` by the user `catalyst-supply-custody`. The application's `custody_status` and
`signing_status` never decide it. This step installs the whole agreements source except its publisher: the producer, the
envelope supplier and the custody supplier, because none of them passes its check without the other two. Every command below is
a host change that needs its own authorization.

**Limits.** The proof shows that the sealed file is unchanged since it was sealed and belongs to a row of that case. It does
not prove that its key still exists, so a proven file may still be one nobody can open (`catalyst_custody_keys --status` after a
restore is the check), nor that the plaintext equals the provider's PDF (that digest was checked once, when the document was
stored), and an application that could write both the database and the volume could fabricate a matching pair. Agreements of
the first system are read with another token and stay held.

**Before commissioning (read-only).**

- Steps 1 to 7 are recorded, and step 8 for `discover` and the agreements publisher. When step 8c is to follow, step 8 for the
  identity publisher comes before item 1 too, because the way back puts back only what item 1 found. The release that carries the migration
  `workflow.0018_capture_agreements_custody_grants` (nine column grants for the existing capture login; it fails if that role is
  missing) is live. The two owner-supplied secrets of step 8a are in place. Expect no output:

```sh
for f in discover.json agreements.json secrets/secret_key secrets/source_password \
  secrets/capture_agreements_password secrets/supply_agreements_password; do
  [ -f "/etc/catalyst/onboarding-source/$f" ] || echo "missing: $f"
done
```

- `/usr/local/sbin/catalyst-v2-compose exec -T web python manage.py catalyst_custody_keys --status` reports `in_the_clear` 0. A
  document stored in the clear has no custody record, so its case stays held. If the count is not 0, sealing it
  (`--migrate --confirm`) is a production write of its own, with its own authorization.
- The team's number of documents in folders must be 0 at commissioning and after that. The service's list leaves out documents
  that lie in a folder, were deleted in the service or belong to another team, so such a document would read as no history. The
  owner of the host change writes down the role of the token's user in the team, and counts again with each renewal of
  `single_writer_until` (below).
- **The storage path.** `storage` in `custody.json` is the host path of the application's `CATALYST_AGREEMENT_STORAGE_DIR`,
  which can be a subdirectory of the volume. The status command above prints that one setting of the running application as
  `storage` (it comes from the application's configuration file, so `printenv` does not show it; never print a group of
  settings). This prints the two ends of the volume:

```sh
docker inspect "$(/usr/local/sbin/catalyst-v2-compose ps -q web)" --format \
  '{{range .Mounts}}{{if eq .Name "catalyst-production_catalyst-custody"}}{{.Source}} {{.Destination}}{{end}}{{end}}'
```

  First the volume's data directory on the host, then its place in the container. `storage` in `custody.json` is the setting with
  the second replaced by the first. The data directory is `/var/lib/docker/volumes/catalyst-production_catalyst-custody/_data`,
  the path the drop-in binds; if the host's differs, the drop-in and `storage` change together.

- **`single_writer_until`.** The owner of the host change sets it, in `agreements-capture.json`, to the end of the single-writer
  interval the owner enrolled. When it passes, every request of this source is refused (`input_stale`). Its renewal is a dated
  task, recorded in Beads when the value is set; check a producer pass after each renewal. It is not the records mode, which
  ends on March 31, 2027 and after which every onboarding effect needs a receipt from this source.

**Install, in this order.** As `root`. Each block runs in a shell of its own that ends at the first command that fails, so the rest of
the block never runs, also when it was pasted as a whole. It says `block done` when its last line was reached and `STOPPED` in every
other case. After `STOPPED`, correct the cause and run the same block again: every block can be repeated, and what was saved from
before the first change is never overwritten. The first block writes the values that all others read. Fill in the two in angle
brackets.

```sh
install -d -o root -g root -m 0700 /root/onboarding-setup
cat > /root/onboarding-setup/head.sh <<'HEAD'
set -euo pipefail; umask 022
trap 'echo "STOPPED: the rest of this block did not run" >&2; exit 1' EXIT
finished() { trap - EXIT; echo "block done"; }   # the last line of every block
RELEASE=<release commit, 40 characters>
TOOLS=<directory of the installed app-health-report.sh>
STAGE=/root/onboarding-setup
SRC=/opt/catalyst/onboarding-source
PYTHON=/opt/catalyst/onboarding-python/bin/python
UNITS=/etc/systemd/system
LIBEXEC=/usr/local/libexec/catalyst
AGREEMENTS=/srv/catalyst/onboarding-capture/agreements
IDENTITY=/srv/catalyst/onboarding-capture/identity
[ "${#RELEASE}" -eq 40 ]
[ "${TOOLS#/}" != "$TOOLS" ]   # an absolute path
[ -f "$TOOLS/app-health-report.sh" ] || [ -e "$STAGE/before.tar" ]   # a way back that stopped may have removed it already
# Every file this step and step 8c install or replace, relative to /. The way back removes these and puts the saved ones back.
FILES=(
  etc/systemd/system/catalyst-onboarding-supply@.service
  etc/systemd/system/catalyst-onboarding-capture@.service
  etc/systemd/system/catalyst-onboarding-supply@agreements.service.d
  etc/systemd/system/catalyst-onboarding-supply@correspondence.service.d
  etc/systemd/system/catalyst-onboarding-supply@custody.service.d
  etc/systemd/system/catalyst-onboarding-capture@agreements.service.d
  etc/systemd/system/catalyst-onboarding-supply@identity.service.d
  etc/systemd/system/catalyst-onboarding-capture@identity.service.d
  etc/systemd/system/catalyst-onboarding-capture@flask_history.service.d
  etc/systemd/system/catalyst-onboarding-capture@membership.service.d
  usr/local/libexec/catalyst/onboarding-supply-role
  usr/local/libexec/catalyst/onboarding-capture-role
  usr/local/libexec/catalyst/onboarding-source-cycle
  etc/catalyst/onboarding-supply/agreements.json
  etc/catalyst/onboarding-supply/custody.json
  etc/catalyst/onboarding-source/agreements.json
  etc/catalyst/onboarding-source/agreements-capture.json
  etc/catalyst/onboarding-supply/identity.json
  etc/catalyst/onboarding-source/identity.json
  etc/catalyst/onboarding-source/identity-capture.json
  "${TOOLS#/}/app-health-report.sh"
)
# Prints the onboarding units that are running now.
running() { systemctl list-units --all --no-legend --plain --state=activating,active 'catalyst-onboarding-*.service'; }
HEAD
```

**1.** Stop the cycle, wait until nothing of it runs (at most 135 seconds) and save what is there. The archive holds configuration and no secret. The former release
that step 8a kept is removed here, so that item 4 keeps the one it finds: finish the checks of step 8a first.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
if [ ! -s "$STAGE/timer" ]; then systemctl is-active catalyst-onboarding-source-cycle.timer > "$STAGE/timer" || true; fi
systemctl stop catalyst-onboarding-source-cycle.timer
while [ -n "$(running)" ]; do sleep 3; done
if [ ! -e "$STAGE/before.tar" ]; then
  rm -rf "$SRC.before"
  tar -C / --ignore-failed-read -cpf "$STAGE/before.new" "${FILES[@]}"   # a warning names each file that is not there yet
  mv "$STAGE/before.new" "$STAGE/before.tar"
fi
finished
STEP
```

**2.** Groups and users. `catalyst-onboarding-supply` is the one group that may enter the suppliers' shared configuration directory.
The custody user is a fourth principal beside the producer, the envelope supplier and the publisher. The correspondence
supplier of step 8a, where it exists, gets the shared group as well.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
for g in catalyst-onboarding-supply catalyst-supply-agreements catalyst-supply-custody; do
  getent group "$g" >/dev/null || groupadd --system "$g"
done
for s in agreements custody; do
  id "catalyst-supply-$s" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin \
    --gid "catalyst-supply-$s" "catalyst-supply-$s"
  usermod --groups catalyst-capture-agreements,catalyst-onboarding-supply "catalyst-supply-$s"
done
if id catalyst-supply-correspondence >/dev/null 2>&1; then
  usermod -aG catalyst-onboarding-supply catalyst-supply-correspondence
fi
finished
STEP
```

**3.** Directories.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
install -d -o root -g catalyst-onboarding-supply -m 0750 /etc/catalyst/onboarding-supply
install -d -o catalyst-supply-agreements -g catalyst-capture-agreements -m 0750 "$AGREEMENTS/inputs"
install -d -o catalyst-supply-custody -g catalyst-capture-agreements -m 0750 "$AGREEMENTS/custody_inputs"
finished
STEP
```

**4.** The release's files and Python environment. The directory is an export of one commit, never a clone; git checks that the
content is that commit's. The former one stays beside it as `onboarding-source.before`.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
git init -q --bare "$STAGE/repository.git"
git -C "$STAGE/repository.git" fetch -q --depth 1 https://github.com/intent-solutions-io/catalyst-onboarding-v2.git "$RELEASE"
rm -rf "$SRC.new"
install -d -o root -g root -m 0755 "$SRC.new"
git -C "$STAGE/repository.git" -c tar.umask=0022 archive "$RELEASE" | tar -x --no-same-owner -C "$SRC.new"
if [ -e "$SRC.before" ]; then rm -rf "$SRC"; else mv "$SRC" "$SRC.before"; fi
mv "$SRC.new" "$SRC"
uv pip install --python "$PYTHON" --require-hashes -r "$SRC/requirements/base.txt"
finished
STEP
```

**5.** The two launchers (an earlier `onboarding-supply-role` exits 2 for `custody`).

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
install -o root -g root -m 0755 "$SRC/deploy/production/onboarding-supply-role" "$LIBEXEC/onboarding-supply-role"
install -o root -g root -m 0755 "$SRC/deploy/production/onboarding-capture-role" "$LIBEXEC/onboarding-capture-role"
finished
STEP
```

**6.** The units and drop-ins. The producer also needs the database's host and name: step 4's enrollment drop-in for
`django_history` has them. It must set no user, login, process role, credential or path, or this stops.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
cd "$SRC/deploy/production"
install -o root -g root -m 0644 catalyst-onboarding-supply@.service catalyst-onboarding-capture@.service "$UNITS/"
for s in agreements custody correspondence; do
  if id "catalyst-supply-$s" >/dev/null 2>&1; then
    install -D -o root -g root -m 0644 "catalyst-onboarding-supply@$s.service.d/supply-role.conf" \
      "$UNITS/catalyst-onboarding-supply@$s.service.d/supply-role.conf"
  fi
done
install -D -o root -g root -m 0644 catalyst-onboarding-capture@agreements.service.d/capture-role.conf \
  "$UNITS/catalyst-onboarding-capture@agreements.service.d/capture-role.conf"
enrollment="$UNITS/catalyst-onboarding-source@django_history.service.d/enrollment.conf"
grep -q CATALYST_DB_HOST "$enrollment"
if grep -nE '^(User|Group|LoadCredential|.*Paths)=|CATALYST_(DB_USER|PROCESS_ROLE|SECRETS_DIR)' "$enrollment"; then exit 1; fi
install -o root -g root -m 0644 "$enrollment" "$UNITS/catalyst-onboarding-capture@agreements.service.d/enrollment.conf"
cd /
finished
STEP
```

**7.** Configuration. This writes `agreements.json`, `custody.json` and `agreements-capture.json` into the root-only
`/root/onboarding-setup`, taking over what an earlier set-up installed. Then replace every `FILL-IN` there with an editor. The
tenant, the writer fence and the version digests are the publisher's own (`agreements.json` of step 8); `single_writer_until` is
a number of seconds without quotes. A producer file taken over from an earlier set-up needs the two `custody_` lines as well.
Optionally, `custody_max_age_seconds` shortens the default 180.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
for f in onboarding-supply/agreements.json onboarding-supply/custody.json onboarding-source/agreements-capture.json; do
  if [ -e "/etc/catalyst/$f" ] && [ ! -e "$STAGE/${f#*/}" ]; then cp "/etc/catalyst/$f" "$STAGE/${f#*/}"; fi
done
if [ ! -e "$STAGE/agreements.json" ]; then cat > "$STAGE/agreements.json" <<EOF
{
  "environment": "production",
  "provider_url": "FILL-IN",
  "provider_address": "FILL-IN",
  "ca_file": "FILL-IN",
  "token_file": "/run/credentials/catalyst-onboarding-supply@agreements.service/provider_token",
  "inputs": "$AGREEMENTS/inputs",
  "tenant_sha256": "FILL-IN",
  "template_refs": ["FILL-IN"],
  "page_size": 100
}
EOF
fi
if [ ! -e "$STAGE/custody.json" ]; then cat > "$STAGE/custody.json" <<EOF
{
  "environment": "production",
  "storage": "FILL-IN",
  "inputs": "$AGREEMENTS/custody_inputs"
}
EOF
fi
if [ ! -e "$STAGE/agreements-capture.json" ]; then cat > "$STAGE/agreements-capture.json" <<EOF
{
  "capture_uid": $(id -u catalyst-cust-agreements),
  "inputs_uid": $(id -u catalyst-supply-agreements),
  "custody_inputs_uid": $(id -u catalyst-supply-custody),
  "publisher_uid": $(id -u catalyst-source-agreements),
  "pins": "$AGREEMENTS/pins",
  "captures": "$AGREEMENTS/captures",
  "inputs": "$AGREEMENTS/inputs",
  "custody_inputs": "$AGREEMENTS/custody_inputs",
  "batch_directory": "/var/lib/catalyst/onboarding-history/batch",
  "dataset": "agreements-projection-1",
  "provider_tenant_sha256": "FILL-IN",
  "writer_fence_sha256": "FILL-IN",
  "single_writer_until": FILL-IN,
  "required_versions": {"nda": "FILL-IN", "user_agreement": "FILL-IN"}
}
EOF
fi
finished
STEP
```

With every value filled in, check and install them:

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
if grep -n FILL-IN "$STAGE"/{agreements,agreements-capture,custody}.json; then exit 1; fi
for f in "$STAGE"/{agreements,agreements-capture,custody}.json; do "$PYTHON" -I -m json.tool "$f" >/dev/null; done
grep -q '"custody_inputs_uid"' "$STAGE/agreements-capture.json"
install -o root -g catalyst-supply-agreements -m 0640 "$STAGE/agreements.json" /etc/catalyst/onboarding-supply/agreements.json
install -o root -g catalyst-supply-custody -m 0640 "$STAGE/custody.json" /etc/catalyst/onboarding-supply/custody.json
install -o root -g catalyst-capture-agreements -m 0640 "$STAGE/agreements-capture.json" \
  /etc/catalyst/onboarding-source/agreements-capture.json
finished
STEP
```

**8.** The first run by hand, in this order and in one go: the batch lives at most 300 seconds and each listing 180. The producer ends
non-zero whenever it refuses a request, so its line is the result and not its exit status. This version of the producer asks a
different query, so its publisher must name the new one or refuses every pin (`held_pin_invalid`); the block sets it.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
since=@$(date +%s)
systemctl daemon-reload
for u in source@discover supply@agreements supply@custody; do systemctl start "catalyst-onboarding-$u.service"; done
systemctl start catalyst-onboarding-capture@agreements.service || true
journalctl --sync
query=$(journalctl --since "$since" -u catalyst-onboarding-capture@agreements.service --no-pager -o cat |
  sed -nE 's/.*"query_sha256": "([0-9a-f]{64})".*/\1/p' | tail -n 1)
[ "${#query}" -eq 64 ]
sed -E "s/(\"query_sha256\": *\")[^\"]*/\1$query/" /etc/catalyst/onboarding-source/agreements.json > "$STAGE/publisher.new"
grep -q "$query" "$STAGE/publisher.new"
install -o root -g catalyst-source-agreements -m 0640 "$STAGE/publisher.new" /etc/catalyst/onboarding-source/agreements.json
systemctl start catalyst-onboarding-source@agreements.service || true
journalctl --sync
for u in source@discover supply@agreements supply@custody capture@agreements source@agreements; do
  journalctl --since "$since" -u "catalyst-onboarding-$u.service" --no-pager -o cat
done
finished
STEP
```

When a start fails, `journalctl -u <unit> -n 12 --no-pager -o cat` names the reason, above the closing lines of the system. Otherwise the
units' own lines say:

- Both suppliers: `written`. `view_too_wide` means the sandbox does not hold and nothing was measured.
- The producer: `requested` above 0. With 0 no case was due and nothing was checked, so run the block again when one is. Its `reasons`
  name no `input_missing`, `input_stale`, `input_untrusted` or `input_malformed`. In its `counts`, `custody_unproven` is the number of
  completed agreements of this pass with nothing stored, and `custody_mismatch` the number whose stored files do not prove them.
- The publisher: `faults` is 0. Its `reasons` then name only people who are held on purpose. Step 9 says what each reason means and,
  for a fault, what to repair.

**9.** The cycle script, then the health report last, then the timer if it was running. The cycle starts all four suppliers and
all six producers, so do this only when steps 8a and 8c and the history, membership and mailbox checks are complete. Until then keep the installed cycle
script and health report, and start this step's units by hand.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
install -o root -g root -m 0755 "$SRC/deploy/production/onboarding-source-cycle" "$LIBEXEC/onboarding-source-cycle"
install -o root -g root -m 0755 "$SRC/deploy/production/app-health-report.sh" "$TOOLS/app-health-report.sh"
was=$(cat "$STAGE/timer")
if [ "$was" = active ]; then systemctl start catalyst-onboarding-source-cycle.timer; fi
finished
STEP
```

Keep `/root/onboarding-setup` and `/opt/catalyst/onboarding-source.before` for the way back. Remove both once step 10 is
recorded, so that a later set-up saves the state it finds and not this one's.

**Check.**

```sh
systemctl show catalyst-onboarding-supply@custody.service -p User -p Group -p SupplementaryGroups \
  -p CapabilityBoundingSet -p AmbientCapabilities -p PrivateNetwork -p ReadWritePaths -p BindPaths -p BindReadOnlyPaths
stat -c '%U:%G %a %n' /etc/catalyst/onboarding-supply /etc/catalyst/onboarding-supply/custody.json \
  /srv/catalyst/onboarding-capture/agreements/inputs /srv/catalyst/onboarding-capture/agreements/custody_inputs
id catalyst-supply-custody
```

Expect the drop-in's own values: that user, `cap_dac_read_search` alone, no network and `custody_inputs` as the one writable path.
The directories and the file have the owners and modes given above, and the user is in its own group and the two of item 2.

**Commissioning gates (each recorded before the producer is enabled for production).**

- **(a) The real grouped answer.** The producer accepted the envelope supplier's first pass (item 8, with `requested` above 0). Check
  that the real `POST /envelope/get-many` answer of the installed agreement-service version carries
  `documentMeta.distributionMethod` and `envelopeItems`, from what the supplier made of it, as counts only:

```sh
/opt/catalyst/onboarding-python/bin/python -I - /srv/catalyst/onboarding-capture/agreements/inputs/envelope_listing.json <<'EOF'
import collections, json, sys

rows = json.load(open(sys.argv[1]))["envelopes"]
kinds = collections.Counter(
    (r["status"], "items" if r["items"] else "no items", r["distribution"] or "no method") for r in rows
)
for kind, number in sorted(kinds.items()):
    print(number, *kind)
EOF
```

  Every `COMPLETED` line says `items` and names a method, no line says `UNKNOWN`, and the numbers are the service's own. A field
  missing from the real answer shows as `no items` or `no method` on every line, and every agreement is then held, never passed.
  Write down the `elapsed_ms` and the `largest_answer` of the first pass, beside their limits of 6 seconds and 1 MiB (1048576).

- **(b) What the unit must not see,** tried as the unit itself, with its user, groups, capability and mount view. Add the paths of
  the custody key directory, the key mirror, the production secrets and the backup folders from the private operations record to
  the first list; the publishers' configuration, `/etc/shadow` and the container socket are in it already.

```sh
probe=/run/systemd/system/catalyst-onboarding-supply@custody.service.d
install -d -m 0755 "$probe"
cat > "$probe/zz-probe.conf" <<'EOF'
[Service]
ExecStart=
ExecStart=-/bin/ls -d /etc/shadow /etc/passwd /etc/ssh /etc/catalyst/onboarding-source /home /root /boot /var/log \
  /usr/local/sbin /run/credentials /run/secrets /run/docker.sock
ExecStart=-/bin/ls -A /dev/shm
EOF
systemctl daemon-reload
systemctl start catalyst-onboarding-supply@custody.service
journalctl -u catalyst-onboarding-supply@custody.service -n 40 --no-pager -o cat
rm "$probe/zz-probe.conf"
rmdir "$probe"
systemctl daemon-reload
```

  Expect one `No such file or directory` for each path of the list and no other line from `ls`: a name printed without that
  message is visible, and `/dev/shm` must be empty.

- **(c) The measurement covers the store.** Take a new measurement and compare every custody record with it, by name, content
  and size:

```sh
systemctl start catalyst-onboarding-supply@custody.service \
&& /usr/local/sbin/catalyst-v2-compose exec -T web python manage.py catalyst_custody_keys --compare-listing \
  < /srv/catalyst/onboarding-capture/agreements/custody_inputs/custody_listing.json
```

  When the first command fails, nothing is compared and the gate has not passed: the listing on disk is then an old one. Expect
  `"ok": true` with the counts `records` and `measured`. The two numbers are equal and not 0. The line also prints the
  setting as `storage`: compare it with `custody.json`, as above, because a complete old copy of the files would pass the count.
  Repeat this after every restore and every change of that setting: a wrong path gives an empty listing that looks successful.

- **(d) End to end.** `tests/test_agreements_custody_proof.py` passes on the release commit. In it a synthetic completed agreement with a
  stored document clears the advance; with its file taken away it is held, and it clears on the next pass once the file is back. Do
  not try this on the host, and never on the live volume. On the host, read only: when the case of a completed agreement is due, the
  producer counts no `custody_unproven` and no `custody_mismatch` for it.

**After a restore.** A restore can bring back database rows older than the files, or files older than the rows. Disable the cycle
timer and keep the hold until a fresh custody listing has been written from the restored volume and the envelope listing is
fresh; the producer refuses a custody listing older than 180 seconds and a pin never outlives it, but the order is the
operator's to keep. One sealed file that the group or others may read refuses the whole measurement (`unreadable_file`), and
then every completed agreement is held: `find <storage> -maxdepth 1 -name '*.pdf' -perm /077` must print nothing. Run gate (c)
again. Files alone prove nothing: rows lost in a restore leave the agreement held as `custody_unproven`, like one that was never
stored. That is an expected reason, so no alarm names it: compare the `records` of gate (c) with the number from before the restore.

**Way back.** One block, which reads the values the first block of the installation wrote. It works after a finished set-up and
after one that stopped half-way. It stops the cycle, removes every file of this step and puts back the ones that were there, then the
former release. After that it removes what only this step uses, puts back the environment of that release and starts the timer if it
was running. The publisher's former `query_sha256` comes back with its file. The shared group and its configuration directory stay. At
its end the block removes what was saved, so that a later set-up saves the state it finds then. The filled-in configuration stays beside
it as `*.json.former`: a later set-up writes new files, because the new accounts can get other numbers.

**When a part of step 8a was carried out after the first block of this step,** the way back takes the shared files of that part along:
both steps use the same templates, launchers and release. The block names every drop-in whose template is gone. Repeat the items
"Checkout" and "Units" of step 8a after it, also when only the correspondence supplier was added.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
if [ ! -s "$STAGE/timer" ]; then systemctl is-active catalyst-onboarding-source-cycle.timer > "$STAGE/timer" || true; fi
systemctl stop catalyst-onboarding-source-cycle.timer
while [ -n "$(running)" ]; do sleep 3; done
if [ -e "$STAGE/before.tar" ]; then   # without it nothing of this step was installed yet
  (cd / && rm -rf -- "${FILES[@]}" && tar -xpf "$STAGE/before.tar")
  systemctl daemon-reload
  if [ -e "$SRC.before" ]; then
    rm -rf "$SRC"
    mv "$SRC.before" "$SRC"
  fi
fi
rm -rf "$SRC.new"
rm -f "$AGREEMENTS/custody_inputs/custody_listing.json" "$AGREEMENTS/inputs/envelope_listing.json" \
  "$AGREEMENTS/inputs/agreements_supplier_backoff.json" "$IDENTITY/inputs/provider_proof.json" \
  "$IDENTITY/inputs/mailhost_supplier_backoff.json"
for s in custody agreements identity; do
  if [ -e "$UNITS/catalyst-onboarding-supply@$s.service.d/supply-role.conf" ]; then continue; fi   # it was there before
  case "$s" in
    custody) inputs="$AGREEMENTS/custody_inputs" ;;
    agreements) inputs="$AGREEMENTS/inputs" ;;
    identity) inputs="$IDENTITY/inputs" ;;
  esac
  if [ -d "$inputs" ]; then
    find "$inputs" -maxdepth 1 -name '.observation-*' -delete
    rmdir "$inputs"
  fi
  if id "catalyst-supply-$s" >/dev/null 2>&1; then userdel "catalyst-supply-$s"; fi
  if getent group "catalyst-supply-$s" >/dev/null; then groupdel "catalyst-supply-$s"; fi
done
uv pip install --python "$PYTHON" --require-hashes -r "$SRC/requirements/base.txt"
was=$(cat "$STAGE/timer")
if [ "$was" = active ]; then systemctl start catalyst-onboarding-source-cycle.timer; fi
for f in "$STAGE"/*.json; do
  if [ -e "$f" ]; then mv "$f" "$f.former"; fi
done
rm -f "$STAGE/before.tar" "$STAGE/timer"
for d in "$UNITS"/catalyst-onboarding-{capture,supply}@*.service.d; do
  template=${d##*/}; template="${template%%@*}@.service"
  if [ -e "$d" ] && [ ! -e "$UNITS/$template" ]; then echo "without its template, see step 8a: $d"; fi
done
finished
STEP
```

Pins and captures age out. Reverting migration 0018 revokes exactly its nine column grants.

### Step 8c: the identity source's producer and its mail host input (added 2026-12-25, bead `catalyst-v2-dy7.9.21`)

**What.** The identity source answers one question: does the address of an application belong to this person alone, or has
somebody else a claim to it? Its producer compares the application's own records with one listing that it can't write:

| Input | What it holds | Who writes it |
|---|---|---|
| `provider_proof.json` | A digest of every company mailbox and forwarder. At most 180 seconds old | `workflow.onboarding_mailhost_supplier`, run in every cycle as `catalyst-onboarding-supply@identity.service` by the user `catalyst-supply-identity` |

This step installs the whole identity source except its publisher. Carry it out after items 1 to 8 of step 8b and before item 9
there, with the same first block. Every command below is a host change that needs its own authorization.

**Limits.**

- The mail host has no key that only reads. The supplier therefore holds a second copy of the application's key, which can also create
  and delete mailboxes. Only its own code keeps it to two reads. Its unit limits what it can see and write on the host, not what it
  sends. The owner accepts this second holder before anything is installed. When the key is replaced, both copies are replaced in the
  same go: a forgotten copy ends `auth_failed`, and the identity source then holds everything.
- The unit's network isn't limited to the mail host's addresses yet.
- The digests have no key: whoever can read a file and guess an address can confirm it. The files' owners and modes protect them.

**Before commissioning (read-only).** Steps 1 to 7 are recorded, step 8 for `discover` and the identity publisher, the login
`catalyst_capture_identity` of step 8a and items 1 to 8 of step 8b. `supply_identity_password` is the second copy of the mail
host's key, made from the application's secret file without showing it (`root`, `0600`, one line). Expect no output:

```sh
for f in discover.json identity.json secrets/secret_key secrets/source_password \
  secrets/capture_identity_password secrets/supply_identity_password; do
  [ -f "/etc/catalyst/onboarding-source/$f" ] || echo "missing: $f"
done
```

**Install, in this order.** As `root`, in blocks like those of step 8b.

**1.** The supplier's group and user, and the one directory it may write.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
getent group catalyst-supply-identity >/dev/null || groupadd --system catalyst-supply-identity
id catalyst-supply-identity >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin \
  --gid catalyst-supply-identity catalyst-supply-identity
usermod --groups catalyst-capture-identity,catalyst-onboarding-supply catalyst-supply-identity
install -d -o catalyst-supply-identity -g catalyst-capture-identity -m 0750 "$IDENTITY/inputs"
finished
STEP
```

**2.** The drop-ins. The database's host and name are those that step 8b checked and installed for the agreements producer.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
cd "$SRC/deploy/production"
for d in supply@identity.service.d/supply-role.conf capture@identity.service.d/capture-role.conf; do
  install -D -o root -g root -m 0644 "catalyst-onboarding-$d" "$UNITS/catalyst-onboarding-$d"
done
install -o root -g root -m 0644 "$UNITS/catalyst-onboarding-capture@agreements.service.d/enrollment.conf" \
  "$UNITS/catalyst-onboarding-capture@identity.service.d/enrollment.conf"
cd /
finished
STEP
```

**3.** Configuration. This writes `identity.json` (the supplier's) and `identity-capture.json` (the producer's) into
`/root/onboarding-setup`, taking over what an earlier set-up installed. Then replace every `FILL-IN` there with an editor:

- `api_url`, `allowed_hosts`, `server`, `account` and `domain` are the application's own `CATALYST_PROVISIONING_API_URL`,
  `CATALYST_PROVIDER_ALLOWED_HOSTS`, `CATALYST_PROVISIONING_API_SERVER`, `CATALYST_PROVISIONING_API_ACCOUNT` and
  `CATALYST_PROVISIONING_DOMAIN`, from its configuration file on the host. Compare them before the first start: the key goes to
  the host they name.
- `known_mailboxes`: one to eight names (the part before the `@`) of company mailboxes that always exist. A listing without one of
  them is refused.
- `min_mailboxes` and `min_forwarders` stay at 1 for the first run, see item 5. The domain needs at least one forwarder, because an
  empty answer is always refused.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
for f in onboarding-supply/identity.json onboarding-source/identity-capture.json; do
  if [ -e "/etc/catalyst/$f" ] && [ ! -e "$STAGE/${f#*/}" ]; then cp "/etc/catalyst/$f" "$STAGE/${f#*/}"; fi
done
if [ ! -e "$STAGE/identity.json" ]; then cat > "$STAGE/identity.json" <<EOF
{
  "environment": "production",
  "api_url": "FILL-IN",
  "allowed_hosts": ["FILL-IN"],
  "server": "FILL-IN",
  "account": "FILL-IN",
  "key_file": "/run/credentials/catalyst-onboarding-supply@identity.service/mail_host_key",
  "domain": "FILL-IN",
  "inputs": "$IDENTITY/inputs",
  "known_mailboxes": ["FILL-IN"],
  "min_mailboxes": 1,
  "min_forwarders": 1
}
EOF
fi
if [ ! -e "$STAGE/identity-capture.json" ]; then cat > "$STAGE/identity-capture.json" <<EOF
{
  "capture_uid": $(id -u catalyst-cust-identity),
  "inputs_uid": $(id -u catalyst-supply-identity),
  "publisher_uid": $(id -u catalyst-source-identity),
  "pins": "$IDENTITY/pins",
  "captures": "$IDENTITY/captures",
  "inputs": "$IDENTITY/inputs",
  "batch_directory": "/var/lib/catalyst/onboarding-history/batch",
  "dataset": "identity-projection-1"
}
EOF
fi
finished
STEP
```

With every value filled in, check and install them.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
if grep -n FILL-IN "$STAGE"/identity{,-capture}.json; then exit 1; fi
for f in "$STAGE"/identity{,-capture}.json; do "$PYTHON" -I -m json.tool "$f" >/dev/null; done
"$PYTHON" -I - "$STAGE/identity-capture.json" <<'PYTHON'
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
conf = json.loads(path.read_text())
for key in ("firstgen_file", "firstgen_sha256", "retirement_receipt"):
    conf.pop(key, None)
path.write_text(json.dumps(conf, indent=2) + "\n")
PYTHON
install -o root -g catalyst-supply-identity -m 0640 "$STAGE/identity.json" /etc/catalyst/onboarding-supply/identity.json
install -o root -g catalyst-capture-identity -m 0640 "$STAGE/identity-capture.json" \
  /etc/catalyst/onboarding-source/identity-capture.json
finished
STEP
```

**4.** The first run by hand, in one go, as in item 8 of step 8b. The producer's new query goes into its publisher's
configuration.

```sh
bash <<'STEP'
set -e; . /root/onboarding-setup/head.sh
since=@$(date +%s)
systemctl daemon-reload
for u in source@discover supply@identity; do systemctl start "catalyst-onboarding-$u.service"; done
systemctl start catalyst-onboarding-capture@identity.service || true
journalctl --sync
query=$(journalctl --since "$since" -u catalyst-onboarding-capture@identity.service --no-pager -o cat |
  sed -nE 's/.*"query_sha256": "([0-9a-f]{64})".*/\1/p' | tail -n 1)
[ "${#query}" -eq 64 ]
sed -E "s/(\"query_sha256\": *\")[^\"]*/\1$query/" /etc/catalyst/onboarding-source/identity.json > "$STAGE/publisher.new"
grep -q "$query" "$STAGE/publisher.new"
install -o root -g catalyst-source-identity -m 0640 "$STAGE/publisher.new" /etc/catalyst/onboarding-source/identity.json
systemctl start catalyst-onboarding-source@identity.service || true
journalctl --sync
for u in source@discover supply@identity capture@identity source@identity; do
  journalctl --since "$since" -u "catalyst-onboarding-$u.service" --no-pager -o cat
done
finished
STEP
```

When the block stops early, it shows none of the lines below. `journalctl -u <unit> -n 12 --no-pager -o cat` then names the
reason, above the closing lines of the system. The units' own lines say:

- The supplier: `written`, with the number of mailboxes and forwarders and its `elapsed_ms` (its limit is 6 seconds). Each run first
  checks its own view of the host and ends `view_too_wide` when it can see a path it must not see. `not_configured` is a wrong
  configuration file or key file. After `auth_failed` it doesn't try the key again for five minutes, and longer after each further
  refusal: correct the key and remove `mailhost_supplier_backoff.json` from its directory. `protocol_error` can be a fault of
  the mail host that passes, so run the block once more. If it stays, open the mail host's own panel. When that fails too, the mail
  host is down: wait until it works, then run the block again. When the panel works, or with `unreadable_entry` or
  `listing_incomplete`, the mail host's answer no longer has the form that was read there on December 25, 2026: stop, and have the
  program corrected and reviewed.
- The producer: `requested` above 0. With 0 no case was due and nothing was checked, so run the block again when one is. Its
  `reasons` name no `input_missing`, `input_stale`, `input_untrusted` or `input_malformed`.
- The publisher: `faults` is 0. Somebody whose address is known already shows as `held_by_conflicts`, `held_by_aliases` or
  `held_by_revocations`. Historical claims are checked separately. `grep -ho '"counts":{[^}]*}' /srv/catalyst/onboarding-capture/identity/pins/*.json` shows for each due
  case, without naming it, how many of each its capture holds. Step 9 says what the other reasons mean.

**5.** The floors. The mail host gives no total, so a list that was cut short shows only by them. Compare the two numbers of the
supplier's line with those in the mail host's own panel. Then set `min_mailboxes` and `min_forwarders` in
`/root/onboarding-setup/identity.json` to about nine tenths of them, and run the second block of item 3 and the block of item 4 again.

**Check.**

```sh
systemctl show catalyst-onboarding-supply@identity.service -p User -p Group -p SupplementaryGroups \
  -p CapabilityBoundingSet -p AmbientCapabilities -p ReadWritePaths -p BindPaths -p BindReadOnlyPaths
stat -c '%U:%G %a %h %n' /etc/catalyst/onboarding-supply/identity.json /etc/catalyst/onboarding-source/identity-capture.json \
  /srv/catalyst/onboarding-capture/identity/inputs \
  /srv/catalyst/onboarding-capture/identity/inputs/provider_proof.json
id catalyst-supply-identity
```

Expect the drop-in's own values: that user, no capability, and `inputs` as the one writable path. The files have the owners and
modes given above and one link each, and the user is in its own group and the two of item 1.

**Way back.** The way back of step 8b takes this step along: its first block names these files too.  The second copy of the mail host's key stays, because
it was there before this step. When the source isn't set up again soon, remove it as well:
`shred -u /etc/catalyst/onboarding-source/secrets/supply_identity_password`.

### History and membership prerequisites

Before migration `workflow.0019_history_membership_grants`, provision the two separate read-only logins
`catalyst_capture_flask_history` and `catalyst_capture_membership` with the same role procedure as step 8a, using
`capture_flask_history_password` and `capture_membership_password`. Verify their four and six readable tables
respectively, no writes, and no inherited privileges. Install the two password copies under
`/etc/catalyst/onboarding-source/secrets/` as root-owned files with mode 0600. Install the capture drop-ins and the common enrollment file
as in step 8c. Add the membership custodian to `catalyst-capture-agreements` and `catalyst-capture-identity`
for read access to the two suppliers' input directories. Its unit exposes just those inputs, its own pins and captures, and the batch. Check the effective
mounts and permissions before running either unit.

Use the same producer settings as in step 8c for each source, with its own identities and directories.
For the case register (`flask_history-capture.json`, the fixed service key), omit `inputs`
and `inputs_uid`. Use dataset `case-register-1`. The only records it reads are in V2.
An independent custodian verifies the single-writer boundary, record counts, coverage through
the review time, ownership links, unassigned records and absence of gaps using V2's protected
records. Do not substitute an applicant list or count for the review.

Run `workflow.onboarding_history_capture.inventory()` in the read-only V2 environment.
Record the first element as `inventory_sha256`. Retain the independent coverage decision
for that exact inventory in restricted custody. Set `coverage_sha256` to its digest and
`reviewed_at` to the positive UTC epoch second of that decision. Install these three values
in both configurations. The publisher verifies the `register_sha256` binding computed by
`onboarding_sources.register_authority` and requires coverage of unassigned records. A changed
inventory, missing proof, future review or mismatched pin must block clearance. Withdraw
any prior pins and verify a synthetic refusal before enabling the cycle.

**If the inventory refuses**, withhold the digest and all dependent findings. Check
the retained final report and earlier runs under the approved read-only role. Compare
the counted job totals with the breakdown, the open or failed case work and the number
queued in V2. Even when totals balance, a failed case projection prevents an inventory
from being issued. A later successful projection can help investigate that case. It
cannot replace a missing disposition or change the frozen report. Keep separate
evidence of collection coverage for failed polls without a case. Check the folder,
epoch, first and last observed positions and any gaps against the provider.

Never edit the report, construct a substitute digest, replay jobs or reconnect a
retired writer to make this check pass. The same refusal applies to the one-entry
attachment procedure below. See [the register tests](../tests/test_onboarding_sources.py)
and [report 188](000-aars/188-AA-AACR-production-release-and-member-support.md).

For `membership-capture.json`, use dataset `membership-projection-2`. Set `inputs` and `inputs_uid` to the
agreements supplier's directory and UID, and `mailhost_inputs` and `mailhost_uid` to the identity supplier's
directory and UID. Match `provider_tenant_sha256` to the agreements listing in both configurations. Verify
the supplier's coverage of historical signers. Community access alone supplies no ownership evidence.

### Mailbox evidence

Before workflow migration `0020_mailbox_grants`, provision `catalyst_capture_mailbox` with its own
`capture_mailbox_password`. After the migration and before starting the unit, check six readable tables and two restricted views, zero writable tables, no inherited grants,
and refusal of reads of token and reveal columns. Confirm that `catalyst_mailbox_events` and
`catalyst_mailbox_history` are readable and that direct reads of event and import data fail. Install its password copy with the same protection
as the membership copy. Install the mailbox capture drop-in and add only `catalyst-cust-mailbox` to
`catalyst-capture-identity` for access to the supplier's inputs. Verify the effective mount and file
permissions. The producer needs the identity supplier's `inputs` and `inputs_uid`, its own directories
and identities, dataset `mailbox-projection-1` and `domain_sha256` in both producer and publisher.
Use the digest of the lower-case domain with `workflow.onboarding_receipts.digest`. Compare the actual
provider account and domain with the serving profile. The second document, `mailbox_proof.json`, binds
suspensions, disputed address forms and forward destinations to the exact `provider_proof.json`.
An unusual destination is counted. Check that the provider exposes every relevant account and alias.
A truncated response above the floors can evade detection. Obtain owner acceptance of shared input
coverage and of relying on recorded creation and delivery only where the current listing agrees.

On a synthetic estate, check a reserved absent address, the same mailbox after creation and verification,
and the single completed credential. A suspended account, forward, previous owner or second series
must hold the step. Remove the second document, substitute a different listing and age it beyond
180 seconds separately. Each failure must withdraw the pin. Restore the supplier and repeat the cycle.
To roll back, stop the timer, hold dispatches, withdraw mailbox pins and stop the mailbox capture unit.
Reverse workflow 0020 and verify zero column grants. If reversal fails, keep the hold and investigate.
After verifying revocation, remove the new drop-in, configuration, group membership and password copy,
then retire the dedicated login. Recheck the former service inventory before restarting any timer.
Rehearse the reversal and reapplication on an isolated database and check the other roles are intact.

With the hold in place, run each capture unit after discovery and its suppliers. Copy the emitted query digest
to the matching publisher configuration. Check that a known member is held, a new person has empty history
and membership streams, and missing inputs or a changed inventory leave no valid pin. Keep the timer stopped
on any fault. Revert the units, credentials and permissions with the rest of the set-up if the trial fails.

### Step 9: the first all-seven cycle under hold, a sandboxed synthetic positive and the trials

**Verification cutover and rollback.** [Report 199](000-aars/199-AA-AACR-first-verification-evidence.md) changes the identity rules to 6
and the agreement rules to 5. Membership and mailbox depend on these queries. The installed
configuration must agree with the release for all four observers. Verify the calculated query
digests against the reviewed code before installing them.

| Source | Query SHA-256 for report 199 |
|---|---|
| identity | `f62aed16978eab6914a1e067a2025a5f549d71e277d91d30ea85b0d73494316e` |
| agreements | `90fc590c07b2daa74ca85c253a5f2728e7934397fc95d2b1863cde1a2ca3846f` |
| mailbox | `9475cfa9dbc1cb32bf5e55d61634726bf78312cc3e7501223ebf16add47385d8` |
| membership | `ed88a17d4562e725222ce605fbc2c816ace492524a1001eda8dea0f839407f7f` |

Before replacing either direction, assert `IMMEDIATE_HOLD`, prove refusal at each reader,
stop new work and drain the cycle and workers. A new query digest alone cannot revoke a
receipt already in the ready directory. Preserve the protected history. Withdraw old captures,
pins, exports and assembled positives through the authorized procedure. Install matching code
and configuration together and rebuild from fresh inventories. Never reintroduce a saved positive.

In the isolated trial change one query digest at a time. Require refusal and withdrawal, then
restore the correct configuration and repeat. Reject an older Sent format after a positive,
recover the original action once and check that a late hold still stops it. Before any lift,
verify two clean cycles under the hold including host timing, privileges and monitoring.
On rollback keep the hold until the corresponding previous release passes the same safety
checks or a reviewed repair replaces it.

**Do (a: the live cycle, evidence kept).** With the hold in place and the timer still disabled, first compare every installed unit, every launcher and the health report with the release. This prints nothing. Install again whatever it names (steps 4, 8a, 8b and 8c have the commands), because a file from an earlier release can hold everybody or hide a fault:

```sh
TOOLS=<directory of the installed app-health-report.sh>   # as in step 8b
cd /opt/catalyst/onboarding-source/deploy/production
for f in catalyst-onboarding-*.service catalyst-onboarding-*.timer catalyst-onboarding-*.service.d/*.conf; do
  cmp "$f" "/etc/systemd/system/$f"
done
for f in onboarding-*-role onboarding-source-cycle; do cmp "$f" "/usr/local/libexec/catalyst/$f"; done
cmp app-health-report.sh "$TOOLS/app-health-report.sh"
```

Then create the retained evidence directory (`root:root 0700`, outside the history tree) and run one cycle by hand. Every publisher and the assembler print one JSON line (`role`, `generation`, `requested`, `held`, `faults`, `reasons`, and `swept` for assemble); keep each line in the evidence directory with a SHA-256 of the file.

```sh
ev=/var/lib/catalyst/onboarding-history-evidence/step9-$(date -u +%Y%m%dT%H%M%SZ); install -d -o root -g root -m 0700 "$ev"
systemctl start catalyst-onboarding-source-cycle.service
for u in capture@flask_history capture@membership capture@mailbox capture@identity capture@correspondence capture@agreements supply@correspondence supply@agreements supply@custody supply@identity \
         source@discover source@flask_history source@django_history \
         source@identity source@membership source@mailbox source@agreements source@correspondence source@assemble; do
  systemctl show "catalyst-onboarding-$u.service" -p Result -p ExecMainStatus
  journalctl -u "catalyst-onboarding-$u.service" --since "-5min" --no-pager | tail -n 12
done | tee "$ev/live-cycle.txt"; sha256sum "$ev/live-cycle.txt" | tee "$ev/live-cycle.sha256"
```

**Verify (a): no fault, and every hold explained.** Members, people from the first system and everybody with an earlier claim stay held, for good and on purpose, so "nobody is held" is not the test. "Every unit ended well" is not enough either: a cycle that publishes nothing for anybody can look the same.

1. **No fault.** Every publisher and the assembler ends with `Result=success`, and `faults` is 0 in its line. A source nobody collects for yet shows `held_no_pin`, which is a fault: write down which source it is and repeat (a) once it is set up. Step 10 waits until `faults` is 0 everywhere.
2. **Every hold explained.** For each role, compare each count in `reasons` with the cases that are due, and write down in the private record whose they are and why: somebody from the first system, a member, somebody with an earlier letter or agreement. The unit's line never says who. For the sources with a producer, `grep -ho '"counts":{[^}]*}' /srv/catalyst/onboarding-capture/<source>/pins/*.json` shows how many records each due case has under each heading.
3. **Nobody is held who should pass.** A reason that covers everybody who is due, or somebody whose records in the application do not explain it, is not explained, even when the table calls it expected: a wrong setting can look like that. Find the cause before going on.

The reasons are two closed sets (`EXPECTED` and `FAULTS` in `workflow/onboarding_sources.py`), and a reason outside them cannot occur. Either way there is no receipt and the person's step waits. **Expected: the evidence is whole, and something in it stops this step for this person.** The unit ends well and nothing has to be done on the host. When a step has waited for six hours, the application holds it and opens an item in the person's case, and Bob, who handles the cases (`039` section 4), settles the person's question there. While the owner's V2-records mode runs (until March 31, 2027), the steps it covers do not wait for a receipt.

| Expected reason | Whom it holds | What somebody does |
|---|---|---|
| `held_by_case` | The application's own records say that the case is not at this step now: since the discovery it moved on, was changed, paused or taken over by staff. At the agreements source: the agreement is not at this step | Nothing; the next cycle asks again if the step is still due. When it holds everybody: compare the database and the profile that the enrollment files of `discover` and `django_history` name with those of the running application (step 4) |
| `held_by_source` (assembler) | A source held this request | Nothing here; that source's own line has the reason |
| `held_by_cases`, `held_by_unattached`, `held_by_intakes`, `held_by_releases`, `held_by_mailboxes`, `held_by_agreements`, `held_by_correspondence` (flask_history) | The first system knows this person | Bob reconciles the case with that history before anything is sent |
| `held_by_conflicts`, `held_by_aliases`, `held_by_revocations` (identity) | Somebody else or a company mailbox has a claim to the address, the person has or had another one, or the confirmation is not proven | Bob clears up in the case whose address it is |
| `held_by_current` (identity) | The person confirmed the address since the discovery | Nothing; the next cycle asks again |
| `held_by_roster`, `held_by_adoptions`, `held_by_community`, `held_by_exceptions` (membership) | A member already, or somebody whose membership is unclear | Nothing is sent to a member again. An unclear one is Bob's |
| `held_by_accounts`, `held_by_reservations`, `held_by_creation`, `held_by_verification`, `held_by_aliases`, `held_by_prior_credentials` (mailbox) | The mailbox at the mail host is not as this step needs it: it exists already, it was handed over before, or a record of its creation is missing | Bob compares the case with the mail host. A password goes out once and is never repeated from here |
| `held_by_exceptions`, `held_by_instruments`, `held_by_envelopes`, `held_by_signatures`, `held_by_custody` (agreements) | An earlier, foreign, declined, expired, cancelled or replaced agreement, one with an unknown outcome, or a completed one with nothing stored (`custody_unproven`) | Bob settles the agreement in the case. Nothing is signed or issued a second time from here |
| `held_by_suppression`, `held_by_uncertain`, `held_by_outbound`, `held_by_smtp`, `held_by_sent`, `held_by_filing`, `held_by_frozen` (correspondence) | The same letter went out before, nobody knows whether one did, the person wrote and waits for an answer, or this letter is not (or no longer) approved for this address | Bob reads the correspondence and answers or closes it. Nothing is repeated from here |

The correspondence source checks the first link per instrument (`dy7.9.17`). A later link needs its own approved
notice and the same case's executed NDA. Each earlier instrument must be complete in order, including custody where
required. A missing or inconsistent history produces a hold. An accepted earlier link counts as a prior step only
when its system event matches the case, instance, kind, action and attempt, template and destination. An unplaced
Sent entry, uncertain attempt or another case's link still holds. The agreements source independently verifies
provider signatures and custody. An authorized reissue remains a separate obligation.

[Report 200](000-aars/200-AA-AACR-countersignature-recovery.md) adds a countersignature recovery trial. Hold and drain older writers first.
With a synthetic instrument verify both recipients, order, template and fields. Deny the first request and
require a successful bounded retry. Then lose an answer after accepting a field. Even a stale pending
view must produce no second signature. Require a fresh read of both signatures or one uncertain review.
Repeat across a backup point with a reservation before it and an effect after it. Resolve the restore
review under the existing authority and prove the sweep leaves the instance alone. If rolling back,
keep automatic signing disabled. An older worker cannot distinguish these findings. Reconcile against
the provider and preserve the journal before considering any separately authorized lift.

The signing checks in `dy7.11.7.1` used correspondence rules 11. The counted Sent inventory in `dy7.9.18.1`
used rules 12. With clarification reminders under `dy7.11.4`, use rules 13 and publisher query
`8c107a5df445e67e6914b04bdef7346cc2e227c3bf52f9cc161eeeb108175616`.
No additional grants. Under hold replace the supplier, producer and matching publisher together.
Require a new complete listing before the first pass. Withdraw previous pins and receipts.
On rollback keep the hold and restore the matched set. Never qualify an inherited file.
Keep the cycle under hold. In the isolated trial, advance a synthetic unsigned instrument to its due timer.
Require fresh evidence once for `remind_signing` and again for the numbered `send_signing_link`.
Prove the timer cannot substitute for the send. Withhold a prior acceptance, corrupt the queue reference,
sign between checks and replay an accepted row. None may produce another email. A verified NDA with both
an original link and a reminder must still permit the first User Agreement link. On rollback withdraw pins
and receipts, restore the previous image and publisher digest together and verify the timer is held again.
Reverting only this change leaves 0021 installed. No live reminder is authorized by this trial.

The local safeguards in [Report 198](000-aars/198-AA-AACR-closing-after-accepted-reminders.md) apply to old timers as well as new ones.
With synthetic cases, separate the initial link, the final reminder, its acceptance and the closing note.
Stop after reservation or make the result uncertain. An overdue timer must leave the case open.
With an accepted final copy, move the timer early and check the whole promised interval from acceptance.
Associate a human reply before the timer and again in a separate trial between closing and dispatch.
Neither trial may send a note. Check that ending a company hold restarts the interval.
Stop collection before the corrected deadline and require a new pass. Enter quiet hours
after a note is prepared and check that it waits. A lower reminder limit must never hide
a later failed attempt.
Keep independent discovery of the lapse and note held pending `dy7.11.5`. Before any later deployment,
reconcile pending notes and earlier clocks under hold. Retain the original send evidence and never
replay an uncertain exchange to create an acceptance.

Before the trial, verify workflow migration `0021_later_link_grants` and repeat the step 8a correspondence query
identity check. The role gains column reads for agreement state and sequence, staff item case, reason and status,
and outbound template and attempt number across rows. No staff notes or new contact columns. Install the matching
publisher digest and start with fresh pins. With synthetic recipients verify the NDA, User Agreement, uncertain
send and withdrawal cases. On mismatch keep the timer disabled, withdraw the pins, restore the previous publisher
and producer together, reverse only the new grant to 0020 and verify the previous privileges.

For the clarification trial, check workflow `0022_question_cadence_grant` on top of 0021. Compare
the native role's column grants before and after. The only addition is SELECT on
`correspondence_question.approved_at` across rows. Verify that question text and individual reply outcomes
remain inaccessible. Confirm that the worker and capture service use the same mail domain when
reconstructing the original Message-ID. A mismatch must refuse the proof. Use an empty synthetic
publication directory. A queued reminder
must wait. Collect the original accepted question, current reminder and all seven matching sources.
Publish, then commit a reply before dispatch. The old receipt must no longer suffice. Exercise settlement,
including a partial answer with another question open and a round that has moved on to reassessment.
Check a second due reminder independently even when its text repeats. Interrupt after SMTP acceptance
and confirm a single copy. Hold the first SMTP reservation while another reminder becomes due.
Require spacing after a recovered acceptance and refuse an applied reply with no outcome.
See [report 197](000-aars/197-AA-AACR-clarification-reminder-evidence.md).

For rollback retain the dispatch hold, withdraw old publications and restore the matching previous
reader, worker and publisher configuration. Reverse 0022 to 0021, verify that only the new column
read was removed and confirm the prior worker still holds independent reminders. Do not replay mail.
An installed source cycle, provider evidence and separate authorization are required for the live trial.

**A fault: the evidence is missing, broken, out of date or does not fit the configuration, or it shows something that is nobody's own state.** The unit ends with status 1, the health report names it, and whoever operates the host repairs it (the agent on duty, not the person who is waiting). Never go on with a fault, and never relax a rule to make it go away.

| Fault | Means | What somebody does |
|---|---|---|
| `held_no_pin` | The collector gave nothing for this request, or nobody collects for this source yet | Read the collector's own line (`capture@<source>`): its `reasons` name the cause, often its supplier. Repair that |
| `held_pin_invalid` | The collector's answer is out of date, or it is for another request, dataset or query | After a new version of the collector, put its `query_sha256` into the publisher's configuration (correspondence: step 8a, "Configuration"; agreements: step 8b, item 8; identity: step 8c, item 4). Otherwise the collector did not run in this cycle, or another key of the two files differs: `dataset`; for agreements the tenant and the writer fence; for flask_history the retirement |
| `held_no_capture` | The capture that the pin names is not there | Start the collector again. If it comes back, find out who else removes files there |
| `held_capture_invalid` | The capture is broken, does not match its pin or ran out during the run | Start the cycle again. If it comes back, stop and take it to the custodian of this source |
| `held_bad_config` | A setting does not fit, which holds everybody at this step. Any source: `capture_uid` or `revocation`. Agreements: `required_versions` or `provider_tenant_sha256` | Agreements: compare both keys in the publisher's and the collector's file with each other and with the approved versions, and `CATALYST_AGREEMENT_DISTRIBUTION` for `discover` has to be `service`; when all of that fits, the envelope was made from another template. `django_history`: a setting of the signing steps or of the mailbox release is missing, or `discover` has another one. The enrollment files of both have to name the profile of the running application (step 4). A mailbox release needs `CATALYST_RELEASE_MODE` `automatic` in it. If the application was switched to `owner` on purpose, leave it so. A release that is still queued then ends by itself: the application closes it at its next try. One that was already held after waiting too long stays and counts as this fault. A release by hand meets the same history check, and this source gives its evidence only in the automatic mode. So from April 1, 2027 nobody can get a mailbox in mode `owner`: tell the owner, who decides about the mode |
| `held_native_refused` (django_history) | The application's database did not answer, denied a read or holds a record twice | The unit's log names the kind of error after `native history refused`. `insufficient_privilege`: a grant of step 2 or step 6 is missing |
| `held_unreadable_root` | A directory of the source, its owner or its mode is not as section 2 says, or (assembler) a publisher still held its directory | Repair the directory. If only the assembler shows it once, start the cycle again |
| `held_unwritable` | The source cannot write its own directory | Check the free space and the directory's owner |
| `held_no_source_file` (assembler) | A source's directory is missing, or the evidence that its observation names | Restore the directory; find out who else removes files there |
| `held_invalid_observations` (assembler) | The observations do not belong together: one is from an earlier cycle, out of date or unreadable, or `publisher-uids.json` does not name seven different UIDs | Usually a source's own run failed: repair that first. Otherwise compare the map with step 1 |
| `held_custody_mismatch` (agreements) | What is stored for a completed agreement does not prove it: a file is missing or altered, or the records contradict each other | Treat it as a signed agreement that may be lost. Start the cycle once more, because a file that was being stored during the run looks the same for one cycle. If it stays, change nothing in the store, run gate (c) of step 8b and bring the file back from the backup. The person is never asked to sign again because of it |
| `held_unplaceable_history` (agreements) | An agreement record of the first system belongs to no case, and the signing service's list does not hold its envelope. It holds everybody | The gate "Legacy coverage" of step 8a: the account behind the list has to cover these envelopes. Never delete the record |

A fault, or a hold nobody can explain, stops the step. The publication directory holds no positive for a live obligation while the hold stands.

**Do (b: a sandboxed synthetic positive through the real units, hold still on).** Prove that the six external units and the assembler can publish one positive under their real sandboxes. Use one synthetic scope that no real obligation can match (a digest of an invented synthetic case with `example.test` identities, and an effect from `workflow.onboarding_sources.EFFECTS`):

1. Record the live batch: copy `batch.json` into `$ev` with its SHA-256, so it can be restored byte for byte. The cycle service is **not** used in this part, because discover would replace the synthetic batch.
2. As root, write a one-request synthetic `batch.json` with the pinned interpreter and `workflow.onboarding_receipts.replace_json` (generation a fresh 64-hex value, three minutes' validity, the synthetic request). The file is `root:root 0640`, one link.
3. Each of the six custodians, as their own `catalyst-cust-<ext>` identity, places a synthetic pin and capture for that scope (the streams are those `_streams` in `tests/test_onboarding_sources.py` builds for the effect; the pin and capture are marked synthetic in the private record). The Django-history receipt for that scope is a **fixture** written by its own user with the same `receipts.publication` and `sources.store` helpers: the live Django-history unit holds a synthetic action, which no record of the application names (`held_by_case`); that is its correct behaviour.
4. Start the six external units, then assemble, one at a time: `systemctl start catalyst-onboarding-source@<role>.service`, then `catalyst-onboarding-source@assemble.service`; save each unit's JSON line to `$ev`.

**Verify (b).** Each external unit prints `held` 0, `faults` 0 and an empty `reasons`; assemble prints `requested` 1, `held` 0, `faults` 0 and an empty `reasons`. The scope's file in the publication directory is `root:root 0640` and holds the seven findings. Copy it, with its SHA-256, into `$ev`; it ages out by itself (at most three minutes) and the hold fences every runtime lookup meanwhile, so the live runtime does not read it. Then withdraw one source on purpose: the custodian removes one pin, the unit is started again and ends with an error (`held` 1, `faults` 1, `reasons` exactly `held_no_pin`), assemble is started and ends well (`held` 1, `faults` 0, `reasons` exactly `held_by_source`) and the published file for the scope is gone. Restore the recorded live `batch.json` byte for byte and compare its SHA-256 with the recorded one; a synthetic batch left in place would make the next discovery refuse for want of its cursor.

**Do (c: the trials).** In a scratch estate whose layout, owners and modes copy section 2 (the overlay's `CATALYST_ONBOARDING_PUBLICATION_DIR` pointed at a scratch directory in a one-off container; **never the live mount**), run the `035` section 18 trials for one synthetic obligation: a complete current bundle permits it in web and in worker; then, in separate trials, **removing a source**, **letting an observation expire** and **changing the input** each withhold clearance; the service roles cannot publish, substitute or extend an observation. Repeat after configuration rendering, after recreating the services and after a restore. A correctly shaped fixture exercises the software only; it is not authoritative coverage. Keep each trial's counts and codes in `$ev`.

**Verify (c).** Each trial's outcome is a withheld clearance, never a positive and never a "nothing was owed"; the permit trial is the only positive.

**Rollback.** Retain, do not delete: everything the step produced is kept under `$ev` (the unit lines, the copied batch, the synthetic receipt, the trial counts and every digest), and the evidence directory is part of the retained operational record under the corporate retention rules. Restore the live `batch.json` from the recorded copy and compare its digest. Remove only the synthetic pins, captures and source receipts the custodians and operator placed, after copying them into `$ev`, and confirm the hold still stands. The next assembly sweeps expired receipts and orphaned `.observation-*` files by itself.

### Step 10: lift the hold and enable the timer

**Do.** Only after steps 1 to 9 are recorded complete and the owner gives the activation decision for this release:

```sh
# set CATALYST_MONITOR_ONBOARDING_SOURCES=1 in the stack's environment for the health report
systemctl enable --now catalyst-onboarding-source-cycle.timer     # the hold still stands: nothing is read yet
# wait for two complete cycles; read each role's line as in step 9 (a): no fault, and every hold explained
# prove the dead-man (below) now, while the hold stands, so a stopped timer withholds nothing from an applicant
rm /var/lib/catalyst/onboarding-history/publication/IMMEDIATE_HOLD   # authorized reconciliation only
```

The timer is enabled while the hold stands, so the first receipts are fresh and checked before any runtime lookup can read one; the hold is lifted only after two cycles without a fault in which every hold is explained.

**Verify.** `systemctl list-timers catalyst-onboarding-source-cycle.timer` shows the next run. After two cycles: no fault, and every hold explained, as in step 9 (a) (every role `Result=success` with `faults` 0; people who are held on purpose stay counted in `held` and are no fault); the health report is clean, a cycle's receipt reaches web and worker, and a synthetic obligation is permitted on both. **Prove the dead-man once, before the hold is lifted:** stop the timer for longer than the stale window, confirm the report raises `onboarding.timer_stopped` and the `*_stale` codes through the existing route, restart it and confirm they clear. Rows that were held while the hold stood keep their existing hold and resolve through the held-effect tracking (`dy7.11`); the removal of the hold does not release them.

**Rollback.** Restore the hold **first**, then stop the cycle: recreate `IMMEDIATE_HOLD` and confirm both runtime readers refuse (a refused lookup holds an action; it never completes or fails one), and only then `systemctl disable --now catalyst-onboarding-source-cycle.timer`. Set the monitoring variable back to `0` only after the timer is off. Between the two there is never a moment in which receipts may be read and nothing refreshes them. Receipts already assembled expire on their own, within fifteen minutes, and are refused meanwhile.

## Owner-requested member attachment

This is a separate one-entry application of the seven-source architecture for
[035 §17](035-AT-DSGN-first-generation-import-mapping.md#17-existing-members-outside-any-case-attachment-dy75).
It has no timer, worker discovery or authority to send. Use a synthetic test estate
first. Never repurpose a running worker batch, mount a writable source into the
application or base the review on an address directory. A deployment and a specific
individual decision are separate prerequisites for live use.

1. Use fresh role-specific configurations and separate batch, capture, source and
   publication directories using the protection model in §2. For this path enroll
   **seven** independent custodian UIDs, one for V2 history as well as the other six.
   Keep these separate from all seven publisher UIDs, the assembler, the applicant
   runtime and the person requesting attachment. Give the publishers traverse access
   to the separate source root via a restricted group (0750), with only their own
   subdirectory accessible (0700). Give each publisher read-only access to its
   approved custodian's captures and pins. Only the assembler can publish the result.
2. With the operator's approved entry run `catalyst_member_adopt --discover` per 035.
   Protect the one-obligation output as `batch.json`. The owner of the configuration
   and batch directories is root. The assembler requires `publisher_uids`,
   `publication_directory`, `source_directory` and `batch_directory`. Set
   `adoption_only` to true in its configuration and all seven publisher configurations.
   Each publisher requires `role`, `capture_uid`, `captures`, `pins`, `source_directory`,
   `batch_directory`, `revocation` set to `bounded`, the approved `query_sha256` and
   `authority_sha256`. For the case register, use the same `inventory_sha256`,
   `coverage_sha256` and `reviewed_at` as the independent custodian. Set the authority
   to the result of `onboarding_sources.register_authority(config, observed_at)`.
3. Each custodian must independently match authoritative records, check every exclusion
   and document the searched coverage including absences. Use [the purpose-specific
   streams](../workflow/onboarding_adoption.py) and the §18 table in 035. Check
   the V2 register and custody, current case state, gaps and erased claims, verified signer
   and name, current membership and exact individual decision, mailbox and competing
   ownership, executed versions and other claims, prior messages and suppression.
   Bind `evidence_sha256` to the retained private supporting proof. Never copy the
   discovery values or a synthetic fixture to assert that a search succeeded.
   An incomplete search, ambiguous suppression, unresolved forwarding or missing
   authority must withhold the positive. Do not issue a fresh approval for a replay.
4. Within the same 300-second generation, write each complete, counted projection
   as `captures/<sha256-of-exact-bytes>.json`, then atomically publish the custodian's
   `pins/<scope>.json` with `source`, `effect`, `scope`, `generation` and `capture_sha256`.
   Use single-link 0640 files. Preserve the original proof, authority, generation
   and observed interval. Run the command below as each corresponding publisher,
   then with role `assemble` as the trusted assembler. A missing file is a fault.
   A complete conflicting record is a case hold. Neither permits attachment.

   ```sh
   python -m workflow.onboarding_sources "$role" --config "$protected_config"
   ```

5. Verify owner-only access to the read-only runtime bundle, exact scope and
   findings. Run the application dry run, verify zero durable work, then require
   the approved identical request and fresh bundle again at commit. An existing
   case must retain its reference and prior claims. Verify a second run is unchanged
   and creates no external work. Preserve individual approval, decision and event
   evidence in restricted custody.
6. To revoke, withdraw the affected pin and rerun its publisher and assembler.
   Prove the runtime refuses the request. A custodian change alone cannot recall a
   previously assembled result. For immediate isolation fence the private owner
   mount, withhold operator access and verify refusal. Keep the ordinary cycle
   independent. Clear stale bundles before restore, retain claims and never replay
   an adoption automatically. A committed correction requires case review.

The [synthetic fixture](../tests/test_onboarding_sources.py) exercises every stream
and missing or altered proof. A separate isolated rehearsal used seven publisher
identities and seven custodian owners, refused cross-writes and withdrew a valid
bundle on termination. No production activation follows from these checks.

## 4. What this request does not do

- It does not start or enable the cycle before step 10, send any message, create any agreement or credential, or change an activation setting.
- It does not give `discover` a private mount view, and `django_history` gets one of the history tree only (the batch and its own directory, `dy7.9.23`). Each writes the one `ReadWritePaths` of its drop-in under the template's `ProtectSystem=strict` (discover: the batch directory; django_history: its own source directory); they still reach the database and see the rest of the filesystem read-only.
- It does not prove the sandbox on a host. The unit definitions are verified by static tests (`tests/test_source_cycle.py`), and the source, assembler and cycle units ran once under systemd 255 in a throwaway container, with stand-ins for the programs that need the database ([report 183](000-aars/183-AA-AACR-the-alarm-tells-known-people-from-a-fault.md)); steps 4, 7 and 9 are where the host's `systemd` applies them. A directive a given `systemd` version rejects, or a call the system-call filter denies on the locked Python build, shows up there, and is fixed in the drop-in through review, never by widening it ad hoc.
