#!/usr/bin/env bash
# Production transition after the release operator authenticates the release directory,
# image and host configuration. See guarded-rollout.md. Staging keeps its existing lane.
set -euo pipefail
umask 077
self=$(realpath "${BASH_SOURCE[0]}")
die() { echo "guarded-rollout: $*" >&2; exit 1; }
: "${CATALYST_RELEASE_DIR:?approved release directory}"
[[ "$CATALYST_RELEASE_DIR" == /* ]] || die "release directory must be absolute"

# Authenticate everything this run will source or execute BEFORE any of it runs, on every invocation (run and the estate
# wrapper's apply hook). The python below reads each input exactly once through a descriptor it has checked, hashes
# those bytes, compares them with the manifest, and writes the SAME bytes into a private directory that only this
# process can use; everything after this point is sourced or executed from there, so nothing can change between the
# check and the use. The manifest file itself is hashed once and parsed from that same buffer; its digest comes from
# the release operator out of band. It must list exactly the inputs named in the table in the program, no others. The
# release directory, this script's directory, the adapter and config directories, every parent of each up to the
# filesystem root, and every file read must belong to root and be writable by nobody else (the invoking user does not
# count as an owner). The readback must also be byte-identical to the reviewed check-rollout beside this script, so a
# manifest cannot be made to bless a stand-in that always succeeds. Codes only on refusal.
# The private tree lives in a directory pinned here, never in $TMPDIR or the caller's working directory: /run (root's own)
# in production, the rehearsal host directory in the rehearsal. The program below checks owner, mode and parent again.
if [[ -n "${CATALYST_ROLLOUT_REHEARSAL:-}" ]]; then private_base=$(dirname -- "$CATALYST_RELEASE_DIR"); else private_base=/run; fi
private=$(mktemp -d -p "$private_base" .rollout-private.XXXXXXXXXX 2>/dev/null) || private=
drop_private() { [[ -z "$private" ]] || rm -rf -- "$private"; }
trap drop_private EXIT
python3 -I - "$CATALYST_RELEASE_DIR" "$self" "${CATALYST_RELEASE_MANIFEST_SHA256:-}" "$private" <<'PYTHON' || die "release manifest refused"
import hashlib
import os
import re
import stat
import sys
from pathlib import Path

release_arg, script_arg, want, private_arg = sys.argv[1:5]
RELEASE_FILES = ("check-rollout", "apply.sh", "smoke.sh", "deploy-wrapper.sh", "rollout-evidence.json")
ADAPTERS = ("lib.sh", "stack.sh", "predeploy.sh", "capture.sh", "receipt.sh", "smoke.sh", "health_receipts.py")
CONFIG = ("__init__.py", "release.py", "personal_data_scan.py")
EXECUTABLE = {"check-rollout", "apply.sh", "smoke.sh", "deploy-wrapper.sh"}


def refuse(code):
    print(f"release manifest: {code}", file=sys.stderr)
    raise SystemExit(1)


release, script = Path(release_arg), Path(script_arg)
if release.resolve(strict=False) != release:
    refuse("release_path_not_canonical")
# The sources of every input and where each lands in the private tree (the same layout the repository has).
SOURCES = {"guarded-rollout.sh": (script, None)}
for name in RELEASE_FILES:
    SOURCES[name] = (release / name, Path("release") / name)
adapters = script.parent.parent / "staging" / "adapters"
for name in ADAPTERS:
    SOURCES[f"adapters/{name}"] = (adapters / name, Path("deploy/staging/adapters") / name)
config = script.parent.parent.parent / "config"
for name in CONFIG:
    SOURCES[f"config/{name}"] = (config / name, Path("config") / name)

# Owner and the top of the protected chain: root and the filesystem root. The only exception is the rehearsal's own
# synthetic host (scripts/rollout_rehearsal.py), which an unprivileged user builds under /tmp: the owner is then that
# user and the chain ends at the rehearsal's directory. Any other use of the variable refuses.
owner, top = 0, Path("/")
rehearsal = os.environ.get("CATALYST_ROLLOUT_REHEARSAL", "")
if rehearsal:
    host = release.parent
    if (rehearsal != str(os.geteuid()) or os.geteuid() == 0 or host.parent not in (Path("/tmp"), Path("/var/tmp"))
            or not host.name.startswith("rollout-rehearsal-")):
        refuse("rehearsal_not_permitted")
    # The estate state directory and the Compose definition the run reads and edits belong to that host too: a rehearsal
    # cannot be pointed at a live path.
    for variable in ("DW_STATE_DIR", "CATALYST_COMPOSE_FILE"):
        value = os.environ.get(variable, "")
        if not value.startswith("/") or host not in Path(os.path.realpath(value)).parents:
            refuse("rehearsal_not_permitted")
    owner, top = os.geteuid(), host

checked = set()


def protected_directory(path):
    """The directory and every parent up to the top: real directories (no link), the owner's, not writable by others."""
    for current in (path, *path.parents):
        if current in checked:
            break
        try:
            meta = os.lstat(current)
        except OSError:
            refuse("missing_input")
        if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != owner or meta.st_mode & 0o022:
            refuse("input_not_protected")
        checked.add(current)
        if current == top:
            break
    else:
        if top != Path("/"):
            refuse("input_not_protected")


def read_protected(path):
    """The file's bytes, read once from a descriptor whose own owner and mode were checked (no link followed)."""
    protected_directory(path.parent)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        refuse("missing_input")
    try:
        meta = os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode) or meta.st_uid != owner or meta.st_mode & 0o022:
            refuse("input_not_protected")
        with os.fdopen(fd, "rb", closefd=False) as handle:
            return handle.read(), meta.st_mode
    finally:
        os.close(fd)


def digest(data):
    return hashlib.sha256(data).hexdigest()



if not re.fullmatch(r"[0-9a-f]{64}", want):
    refuse("digest_not_supplied")
manifest, _ = read_protected(release / "MANIFEST.sha256")
if digest(manifest) != want:
    refuse("manifest_differs_from_the_supplied_digest")
listed = {}
for line in manifest.decode("utf-8", "replace").splitlines():
    match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._/-]+)", line)
    if not match or match[2] in listed:
        refuse("manifest_line_invalid")
    listed[match[2]] = match[1]
if set(listed) != set(SOURCES):
    refuse("manifest_names_differ_from_the_required_inputs")
verified = {}
for name, (path, _) in SOURCES.items():
    data, mode = read_protected(path)
    if digest(data) != listed[name]:
        refuse(f"{name}_differs_from_the_manifest")
    verified[name] = (data, mode)
# The reviewed readback is the one beside this script; it is authenticated like every other input, by this manifest.
reviewed, _ = read_protected(script.parent / "check-rollout")
if digest(reviewed) != listed["check-rollout"]:
    refuse("readback_is_not_the_reviewed_program")
if not verified["check-rollout"][1] & 0o100:
    refuse("readback_not_executable")

# The private tree is a fresh directory of this process's owner, closed to everyone else, directly inside the pinned
# base (not wherever the caller's environment points), and the base is protected like every other input. Checked last,
# so an input that is not protected is always the first refusal.
pin = release.parent if rehearsal else Path("/run")
protected_directory(pin)
try:
    made = os.lstat(private_arg)
except OSError:
    refuse("private_directory_missing")
if (Path(private_arg).parent != pin or not stat.S_ISDIR(made.st_mode) or made.st_uid != owner
        or os.geteuid() != owner or made.st_mode & 0o077):
    refuse("private_directory_not_pinned")
private = Path(private_arg)
for name, (_, relative) in SOURCES.items():
    if relative is None:
        continue
    target = private / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o500 if relative.name in EXECUTABLE or relative.suffix == ".sh" else 0o400)
    with os.fdopen(fd, "wb") as out:
        out.write(verified[name][0])
fd = os.open(private / "release" / "MANIFEST.sha256", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
with os.fdopen(fd, "wb") as out:
    out.write(manifest)
PYTHON

# From here on the inputs are the private, verified copies: the adapters and the reviewed code they run (REPO resolves to
# the private tree), the readback, the apply, smoke and estate wrapper programs and the evidence.
adapters="$private/deploy/staging/adapters"
export CATALYST_ROLLOUT_ADAPTERS="$adapters"
cd "$private"
# shellcheck source=deploy/staging/adapters/lib.sh
source "$adapters/lib.sh"
: "${DW_STATE_DIR:?estate wrapper state}"
: "${CATALYST_PREVIOUS_IMAGE:?verified serving image}" "${CATALYST_EXPECTED_COMMIT:?approved commit}" "${CATALYST_DEPLOY_ID:?unique operation ID}"
release="$private/release"
export CATALYST_ROLLOUT_RELEASE="$release"  # the private, verified copy; CATALYST_RELEASE_DIR stays the authenticated original
pending="$DW_STATE_DIR/production-transition"
hold="$DW_STATE_DIR/HOLD"
[[ "${DW_HOLD:-$hold}" == "$hold" ]] || fail "release and estate HOLD must use the same path"
[[ "$CATALYST_STACK_ENV" == production && "$DW_STATE_DIR" == /* && "$CATALYST_COMPOSE_FILE" == /* ]] || fail "production profile required"
[[ "$CATALYST_EXPECTED_COMMIT" =~ ^[0-9a-f]{40}$ && "$CATALYST_DEPLOY_ID" =~ ^[A-Za-z0-9._-]+$ ]] || fail "invalid release identity"
target=${2:?usage: guarded-rollout.sh run|apply <content-addressed image>}
valid_ref "$target" || fail "invalid image reference"
identity=$(printf '%s\n' "$CATALYST_DEPLOY_ID" "$CATALYST_EXPECTED_COMMIT" "$target")

# The estate wrapper may call its apply hook twice, requesting the previous image
# after a failed switch or smoke. Refuse it BEFORE its host config can be applied.
if [[ "$1" == apply ]]; then
  [[ -f "$pending" && ! -e "$hold" && "$(<"$pending")" == "$identity" ]] || fail "image has no matching pending release"
  # Only the migrated, grant-verified run supplies this one-use pipe. A durable
  # pending record by itself can also describe an interrupted partial migration.
  issued=$(cat <&8) || fail "no verified transition supplied the apply hook"
  exec 8<&-
  [[ "$issued" == "$identity" ]] || fail "apply does not match the verified transition"
  bash "$release/check-rollout" before-start "$target"
  # Not exec: the private copies are removed when the apply returns.
  rc=0
  bash "$release/apply.sh" "$target" || rc=$?
  exit "$rc"
fi
[[ "$1" == run ]] || fail "unknown release command"
[[ -d "$DW_STATE_DIR" && -f "$POINTER" ]] || fail "missing release state"
exec 9>"${CATALYST_RELEASE_LOCK:-/run/catalyst-v2-release.lock}"
flock -n 9 || fail "another release owns the slot"
[[ ! -e "$hold" && ! -e "$pending" ]] || fail "earlier release requires explicit reconciliation"
valid_ref "$CATALYST_PREVIOUS_IMAGE" || fail "invalid baseline image"
[[ "$(<"$POINTER")" == "$CATALYST_PREVIOUS_IMAGE" && "$target" != "$CATALYST_PREVIOUS_IMAGE" ]] || fail "uncertain serving identity; reconcile existing release"
# Reserve the transition before any caller can stop a process or start a migration.
# A killed process, full disk or restart leaves a visible hold on subsequent runs.
(set -C; printf '%s\n' "$identity" > "$pending")
sync -f "$pending"
phase=preflight
quiesced=0
finish() {
  result=$?
  trap - EXIT HUP INT TERM
  if (( result != 0 )); then
    if [[ ! -e "$hold" ]]; then
      (set -C; printf 'Operation %s stopped at %s. Inspect schema, grants and effects; use forward recovery.\n' "$CATALYST_DEPLOY_ID" "$phase" > "$hold") || true
    fi
    sync -f "$DW_STATE_DIR" || true
    if (( quiesced )); then
      compose stop -t 180 worker fetcher web egress >&2 || echo 'Operator fence required: service stop failed' >&2
    fi
  fi
  drop_private
  exit "$result"
}
trap finish EXIT
trap 'exit 1' HUP INT TERM
label=$(image_label "$target") || fail "could not verify target image"
[[ "$label" == "$CATALYST_EXPECTED_COMMIT" ]] || fail "wrong image revision"
bash "$release/check-rollout" preflight "$target"
phase=fence
quiesced=1
compose stop -t 180 worker fetcher web egress
running=$(compose ps --status running --services worker fetcher web egress)
[[ -z "$running" ]] || fail "serving processes still active"
bash "$release/check-rollout" fenced "$target"

phase=backup-and-migrate
bash "$adapters/predeploy.sh" "$target"
phase=verify-migrated
known=$(in_image "$target" known) || fail "target migration inventory unavailable"
applied=$(CATALYST_IMAGE="$target" compose run --rm --no-deps -T web python manage.py catalyst_release applied) || fail "could not read migrated schema"
python3 - "$known" "$applied" <<'PYTHON'
import json, sys
expected, actual = map(json.loads, sys.argv[1:])
if not isinstance(expected, list) or not expected or expected != actual:
    raise SystemExit("actual Catalyst schema differs from the target image")
PYTHON
# Use the candidate's actual runtime login, with no migration credentials.
CATALYST_IMAGE="$target" compose run --rm --no-deps -T web python - <<'PYTHON'
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.conf import settings
from django.db import connection, transaction

with transaction.atomic(), connection.cursor() as cur:
    cur.execute("SET TRANSACTION READ ONLY")
    cur.execute("""
        SELECT current_user = %(app)s, NOT pg_has_role(%(app)s, %(owner)s, 'MEMBER'),
               NOT pg_has_role(%(app)s, %(retention)s, 'MEMBER'),
               NOT has_schema_privilege(%(app)s, 'public', 'CREATE'),
               has_table_privilege(%(retention)s, 'public.catalyst_retention_review_facts', 'SELECT'),
               NOT has_table_privilege(%(app)s, 'public.catalyst_retention_review_facts', 'SELECT'),
               NOT has_table_privilege(%(retention)s, 'public.catalyst_retention_review_facts', 'UPDATE'),
               has_table_privilege(%(app)s, 'public.correspondence_mailerasurescope', 'SELECT'),
               NOT has_table_privilege(%(app)s, 'public.correspondence_mailerasurescope', 'INSERT,UPDATE,DELETE'),
               NOT has_table_privilege(%(retention)s, 'public.correspondence_mailerasuredecision', 'INSERT,UPDATE,DELETE')
    """, settings.CATALYST_DB_ROLES)
    if not all(cur.fetchone()):
        raise SystemExit("runtime or retention grants differ from the release contract")
PYTHON
[[ "$(<"$POINTER")" == "$CATALYST_PREVIOUS_IMAGE" ]] || fail "image pointer changed during migration"
bash "$release/check-rollout" migrated "$target"

phase=apply-and-smoke
# Native estate capture, audit, alert and HOLD logic remains in force. The apply
# hook is target-bound. Any failed switch leaves the previous worker fenced. The hook is this script again, from the
# release directory: it authenticates the release anew, so the delay between this point and the switch is never trusted.
printf -v DW_DEPLOY_CMD 'bash %q apply' "$self"
printf -v DW_CAPTURE_CMD 'bash %q' "$adapters/capture.sh"
printf -v DW_SMOKE_CMD 'bash %q' "$release/smoke.sh"
export DW_DEPLOY_CMD DW_CAPTURE_CMD DW_SMOKE_CMD
exec 8< <(printf '%s\n' "$identity")
bash "$release/deploy-wrapper.sh" "$target"
exec 8<&-
phase=receipt
bash "$release/check-rollout" serving "$target"
bash "$adapters/receipt.sh"
[[ ! -e "$hold" && "$(<"$POINTER")" == "$target" ]] || fail "release state disagrees after receipt"
rm -- "$pending"
sync -f "$DW_STATE_DIR"
