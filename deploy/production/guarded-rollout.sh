#!/usr/bin/env bash
# Production transition after the release operator authenticates the release directory,
# image and host configuration. See guarded-rollout.md. Staging keeps its existing lane.
set -euo pipefail
umask 077
self=$(realpath "${BASH_SOURCE[0]}")
adapters=$(dirname "$self")/../staging/adapters
# shellcheck source=deploy/staging/adapters/lib.sh
source "$adapters/lib.sh"
: "${CATALYST_RELEASE_DIR:?approved release directory}" "${DW_STATE_DIR:?estate wrapper state}"
: "${CATALYST_PREVIOUS_IMAGE:?verified serving image}" "${CATALYST_EXPECTED_COMMIT:?approved commit}" "${CATALYST_DEPLOY_ID:?unique operation ID}"
release=$CATALYST_RELEASE_DIR
pending="$DW_STATE_DIR/production-transition"
hold="$DW_STATE_DIR/HOLD"
[[ "${DW_HOLD:-$hold}" == "$hold" ]] || fail "release and estate HOLD must use the same path"
[[ "$CATALYST_STACK_ENV" == production && "$release" == /* && "$DW_STATE_DIR" == /* ]] || fail "production profile required"
[[ "$CATALYST_EXPECTED_COMMIT" =~ ^[0-9a-f]{40}$ && "$CATALYST_DEPLOY_ID" =~ ^[A-Za-z0-9._-]+$ ]] || fail "invalid release identity"
target=${2:?usage: guarded-rollout.sh run|apply <content-addressed image>}
valid_ref "$target" || fail "invalid image reference"
identity=$(printf '%s\n' "$CATALYST_DEPLOY_ID" "$CATALYST_EXPECTED_COMMIT" "$target")

# Authenticate the release before anything in it runs, on every invocation (run and the estate wrapper's apply hook):
# the manifest file must hash to the digest the release operator supplied out of band, name exactly the six inputs
# below, and each must hash as listed. The readback must also be byte-identical to the reviewed check-rollout beside
# this script, so a manifest cannot be made to bless a stand-in that always succeeds. The release directory and its
# files must belong to root (or the invoking user) and be writable by nobody else. Codes only on refusal.
export CATALYST_ROLLOUT_ADAPTERS="$adapters"
python3 -I - "$release" "$self" "${CATALYST_RELEASE_MANIFEST_SHA256:-}" <<'PYTHON' || fail "release manifest refused"
import hashlib
import os
import re
import stat
import sys
from pathlib import Path

release, script, want = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
REQUIRED = {"guarded-rollout.sh", "check-rollout", "apply.sh", "smoke.sh", "deploy-wrapper.sh", "rollout-evidence.json"}


def refuse(code):
    print(f"release manifest: {code}", file=sys.stderr)
    raise SystemExit(1)


def protected(path, directory=False):
    try:
        meta = path.lstat()
    except OSError:
        refuse("missing_input")
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(meta.st_mode) or meta.st_uid not in (0, os.geteuid()) or meta.st_mode & 0o022:
        refuse("input_not_protected")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if not re.fullmatch(r"[0-9a-f]{64}", want):
    refuse("digest_not_supplied")
protected(release, directory=True)
manifest = release / "MANIFEST.sha256"
protected(manifest)
if digest(manifest) != want:
    refuse("manifest_differs_from_the_supplied_digest")
listed = {}
for line in manifest.read_text().splitlines():
    match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._-]+)", line)
    if not match or match[2] in listed:
        refuse("manifest_line_invalid")
    listed[match[2]] = match[1]
if set(listed) != REQUIRED:
    refuse("manifest_names_differ_from_the_required_inputs")
for name, expected in listed.items():
    path = script if name == "guarded-rollout.sh" else release / name
    if name != "guarded-rollout.sh":
        protected(path)
    if digest(path) != expected:
        refuse(f"{name}_differs_from_the_manifest")
reviewed = script.parent / "check-rollout"
if not reviewed.is_file() or reviewed.read_bytes() != (release / "check-rollout").read_bytes():
    refuse("readback_is_not_the_reviewed_program")
if not os.access(release / "check-rollout", os.X_OK):
    refuse("readback_not_executable")
PYTHON

# The estate wrapper may call its apply hook twice, requesting the previous image
# after a failed switch or smoke. Refuse it BEFORE its host config can be applied.
if [[ "$1" == apply ]]; then
  [[ -f "$pending" && ! -e "$hold" && "$(<"$pending")" == "$identity" ]] || fail "image has no matching pending release"
  # Only the migrated, grant-verified run supplies this one-use pipe. A durable
  # pending record by itself can also describe an interrupted partial migration.
  issued=$(cat <&8) || fail "no verified transition supplied the apply hook"
  exec 8<&-
  [[ "$issued" == "$identity" ]] || fail "apply does not match the verified transition"
  "$release/check-rollout" before-start "$target"
  exec bash "$release/apply.sh" "$target"
fi
[[ "$1" == run ]] || fail "unknown release command"
[[ -d "$DW_STATE_DIR" && -f "$POINTER" ]] || fail "missing release state"
exec 9>"${CATALYST_RELEASE_LOCK:-/run/catalyst-v2-release.lock}"
flock -n 9 || fail "another release owns the slot"
[[ ! -e "$hold" && ! -e "$pending" ]] || fail "earlier release requires explicit reconciliation"
for executable in check-rollout apply.sh smoke.sh deploy-wrapper.sh; do
  [[ -r "$release/$executable" ]] || fail "missing release input $executable"
done
[[ -x "$release/check-rollout" ]] || fail "missing executable readback"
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
      compose stop -t 180 worker fetcher web >&2 || echo 'Operator fence required: service stop failed' >&2
    fi
  fi
  exit "$result"
}
trap finish EXIT
trap 'exit 1' HUP INT TERM
label=$(image_label "$target") || fail "could not verify target image"
[[ "$label" == "$CATALYST_EXPECTED_COMMIT" ]] || fail "wrong image revision"
"$release/check-rollout" preflight "$target"
phase=fence
quiesced=1
compose stop -t 180 worker fetcher web
running=$(compose ps --status running --services worker fetcher web)
[[ -z "$running" ]] || fail "serving processes still active"
"$release/check-rollout" fenced "$target"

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
"$release/check-rollout" migrated "$target"

phase=apply-and-smoke
# Native estate capture, audit, alert and HOLD logic remains in force. The apply
# hook is target-bound. Any failed switch leaves the previous worker fenced.
printf -v DW_DEPLOY_CMD 'bash %q apply' "$self"
printf -v DW_CAPTURE_CMD 'bash %q' "$adapters/capture.sh"
printf -v DW_SMOKE_CMD 'bash %q' "$release/smoke.sh"
export DW_DEPLOY_CMD DW_CAPTURE_CMD DW_SMOKE_CMD
exec 8< <(printf '%s\n' "$identity")
bash "$release/deploy-wrapper.sh" "$target"
exec 8<&-
phase=receipt
"$release/check-rollout" serving "$target"
bash "$adapters/receipt.sh"
[[ ! -e "$hold" && "$(<"$POINTER")" == "$target" ]] || fail "release state disagrees after receipt"
rm -- "$pending"
sync -f "$DW_STATE_DIR"
