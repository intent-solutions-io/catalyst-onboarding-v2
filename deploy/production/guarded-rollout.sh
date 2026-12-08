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
