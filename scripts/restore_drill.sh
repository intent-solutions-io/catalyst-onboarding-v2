#!/usr/bin/env bash
# The measured restore drill (026 sections 6 and 11; 6B.13): synthetic data only, on this host, removed afterwards.
#
#   scripts/restore_drill.sh
#   CATALYST_STACK_ENV=production scripts/restore_drill.sh  # the production definition, synthetic inputs (9kg.78.6)
#
# A source stack takes synthetic applicants through its public form and is backed up as the backup role. The set is
# archived on the host (0700) and restored from that archive into a second, separate stack, as the owner with the
# bootstrap administrator's credential, after every restore negative control has been refused. The post-restore step
# runs (review, then lift), the stack starts, and the drill shows the restored data, the closed links and a working
# form. RPO and RTO are measured and printed for the owner's targets (P6-D-7). Cases: TEST-P6-21 (in part), 22, 23, 29.
# 9kg.33: an effect after the backup (a staff account created) is journaled outside the backup; the journal is carried
# to the recovery host like the archive; the review replays it and opens its staff item, the lift is refused until the
# owner resolves it, and the restored stack has no such account.
# 9kg.34: a fourth stack stores one synthetic document sealed under its own key (keys in their own volumes, outside the
# backup), backs it up, destroys the key after the backup (the erasure's step), restores the set into a fresh database
# and shows the restored document cannot be opened; the set holds no key material and no plaintext. The off-site,
# object-locked leg of the real chain cannot run from this repository: reported NOT RUN.
# 9kg.25: the post-restore review refuses until the erasure record is replayed (as the retention login, with the
# erasure key); on the fourth stack the applicant is erased after the backup by the real erasure command, the older set
# is restored, and the replay, its controls, a second replay, the review, the lift and a later backup are shown.
set -uo pipefail
cd "$(dirname "$0")/.."

# --- the production definition (9kg.78.6) -------------------------------------------------------------------------
# CATALYST_STACK_ENV=production rehearses a production recovery from a synthetic backup and a synthetic copy of the
# journal on this host: the production image and deploy/production/compose.yaml, a Compose project and journal volumes
# of its own, synthetic inputs only, the same daemon and ownership refusals as alert_drill.sh, and nothing of it live. It
# is a different, shorter drill than the staging one below (the staging drill is unchanged): there is no public form, no
# serving stack and no provider here. What it proves, with counts and digests only:
#   - a production restore names the journal's off-host copy (--shipped-from) and never takes
#     --accept-journal-behind-shipped (a missing copy, `none`, and a journal behind the copy are each refused first);
#   - the manifest digest the backup receipt recorded is given to the restore (--expect-manifest-sha256);
#   - the erasure replay is given the out-of-band head (--expect-head), the post-restore step runs as a review only, and
#     the restore hold stays in force (no lift);
#   - the production `catalyst_journal_ship` refuses a local directory (destination_not_off_host);
#   - the restored data is the backup's (counts, digest), not the later change; RPO and RTO are measured.
# The "recovered copy" is made with the library calls the command wraps, because the command (rightly) refuses a local
# directory here; it stands in for the receiver's copy and says nothing about the receiver, the transport or off-host
# custody. Those stay NOT RUN.
stack="${CATALYST_STACK_ENV:-staging}"
case "$stack" in
  staging|production) ;;
  *) echo "CATALYST_STACK_ENV must be staging or production" >&2; exit 2 ;;
esac
if [ "$stack" = production ]; then
  tool=restore_drill
  source scripts/production_stack.sh  # the daemon refusals, the environment, the secrets, the journal volume, the rendering
  require_local_daemon
  require_no_production
  [ -z "${CATALYST_DRILL_RECEIPTS:-}" ] || refuse "CATALYST_DRILL_RECEIPTS is set; a rehearsal never writes the host's drill receipt"
  drill="catalyst-restore-drill-$$-$RANDOM"
  src_project="$drill-src" tgt_project="$drill-tgt"
  src_effects="$src_project-effects" tgt_effects="$tgt_project-effects"
  work="$(mktemp -d)"
  fail=0
  export CATALYST_IMAGE="catalyst-restore-drill:$$"
  production_stack_env
  # One compose invocation per stack, from that stack's own rendering (the project name is baked into the rendering).
  src() { docker compose --project-name "$src_project" -f "$work/src.json" "$@"; }
  tgt() { docker compose --project-name "$tgt_project" -f "$work/tgt.json" "$@"; }
  cleanup() {
    src --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
    tgt --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
    for volume in $created_volumes; do ours "$volume" && docker volume rm "$volume" >/dev/null 2>&1; done
    docker run --rm --user 0 -v "$work:/w" "$CATALYST_IMAGE" sh -c 'rm -rf /w/archive /w/shipped /w/staged /w/erasure-secrets' >/dev/null 2>&1  # owned by 10001
    docker image rm "$CATALYST_IMAGE" >/dev/null 2>&1
    rm -rf "$work"
  }
  trap cleanup EXIT
  check() { local name="$1"; shift; if "$@"; then echo "PASS $name"; else echo "FAIL $name"; fail=1; fi; }
  as_root() { docker run --rm --user 0 "$@"; }  # the archive and the copy are owned by the containers' 10001
  field() { python3 -c 'import json,sys;print(json.loads(sys.argv[1]).get(sys.argv[2], ""))' "$1" "$2" 2>/dev/null; }
  refused_with() { grep -q "$1" "$work/refusal.out"; }  # this exact refusal, not any failure
  # The content-free state of a stack as the owner sees it: drill staff items, all pending actions, a digest of the drill
  # rows' keys, drill accounts and applications (the restore's own "not empty" test reads applications and pending actions).
  snapshot() {
    "$1" run --rm --no-deps -T migrate python manage.py shell -c "
import hashlib
from accounts.models import User
from applications.models import Application
from correspondence.models import StaffItem
from workflow.models import PendingAction
keys = sorted(StaffItem.objects.filter(dedupe_key__startswith='restore-drill:').values_list('dedupe_key', flat=True))
keys += sorted(Application.objects.filter(email_key__startswith='restore-drill-').values_list('email_key', flat=True))
print(len(keys) - Application.objects.filter(email_key__startswith='restore-drill-').count(), PendingAction.objects.count(), hashlib.sha256('|'.join(keys).encode()).hexdigest(), User.objects.filter(username__startswith='drill-staff-').count(), Application.objects.count())
" 2>/dev/null | tail -1
  }
  seed_items() {  # seed_items <stack> <count> <label>: synthetic staff items, pending actions and applications, as the owner
    "$1" run --rm --no-deps -T migrate python manage.py shell -c "
import uuid
from applications.models import Application
from correspondence.models import StaffItem
from workflow.models import PendingAction
for n in range($2):
    address = 'restore-drill-$3-%d@example.test' % n
    StaffItem.objects.create(reason_code='hard_bounce', dedupe_key='restore-drill:$3-%d' % n)
    PendingAction.objects.create(kind='drill_never_claimed', subject_type='application', subject_id=uuid.uuid4(),
                                 input_ref='restore-drill', idempotency_key='restore-drill:$3-%d' % n)
    Application.objects.create(email=address, email_key=address, display_name='Synthetic Applicant')
" >/dev/null 2>&1
  }
  add_account() {  # add_account <stack> <name>: a staff account, whose grant the journal records
    "$1" run --rm --no-deps -T -e CATALYST_DRILL_STAFF_PASSWORD="synthetic-drill-$(head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)" \
      migrate python manage.py add_readonly_staff "$2" --password-env CATALYST_DRILL_STAFF_PASSWORD \
      --approval-ref "restore drill (synthetic)" 2>/dev/null | tail -1
  }
  restore() {  # restore <set> [catalyst_restore arguments]: the exit status; the output kept for the reason
    printf '%s\n' "${*:2}" >> "$work/restore-args.log"  # what every restore was given, to show it never took the acceptance
    tgt --profile ops run --rm --no-deps -T -v "$work/archive:/archive:ro" -v "$work/shipped:/shipped:ro" restore \
      python manage.py catalyst_restore --from "/archive/$1" --storage-dir /var/lib/catalyst/custody/restored \
      --confirm-database catalyst "${@:2}" >"$work/refusal.out" 2>&1
    echo $?
  }

  install -d -m 0700 "$work/archive" "$work/shipped" "$work/staged" "$work/ship"
  throwaway_secrets
  erasure_secrets "$work/secrets/erasure_key" "$work/erasure-secrets"  # the synthetic key made with the rest
  create_volume "$src_effects"
  create_volume "$tgt_effects"
  render "$src_project" "$src_effects" "$work/src.json"
  render "$tgt_project" "$tgt_effects" "$work/tgt.json"
  docker build -q --target production --build-arg "CATALYST_COMMIT=$(git rev-parse HEAD)" -t "$CATALYST_IMAGE" . >/dev/null || exit 1
  as_root -v "$work:/w" "$CATALYST_IMAGE" sh -c 'chown 10001:10001 /w/archive /w/shipped /w/staged && chmod 0700 /w/archive /w/shipped /w/staged'

  # --- the source: synthetic rows, a journal with its genesis, an account, the backup ---------------------------------
  src up -d --wait db >/dev/null 2>&1 || { echo "FAIL the source database did not start"; exit 1; }
  src --profile provision run --rm provision-roles >/dev/null 2>&1 || { echo "FAIL the source roles were not provisioned"; exit 1; }
  src run --rm --no-deps -T migrate python manage.py migrate --noinput >/dev/null 2>&1 || { echo "FAIL the source did not migrate"; exit 1; }
  src run --rm --no-deps -T migrate python manage.py shell -c "from workflow import journal; journal.ensure_genesis()" >/dev/null 2>&1
  seed_items src 3 before
  check "the source holds a synthetic account created before the backup" test "$(add_account src drill-staff-before)" = "created read-only staff account 'drill-staff-before'"
  at_backup="$(snapshot src)"
  check "the source has three drill rows (staff items, pending actions, applications) and one drill account at the backup" \
    test "$(cut -d' ' -f1,2,4,5 <<<"$at_backup")" = "3 3 1 3"
  backup_started=$(date +%s)
  receipt="$(src --profile ops run --rm backup 2>/dev/null | tail -1)"
  backup_finished=$(date +%s)
  set_name="$(field "$receipt" name)" manifest="$(field "$receipt" manifest_sha256)"
  check "the production backup wrote a set with a manifest digest" test -n "$set_name" -a -n "$manifest"
  [ -n "$set_name" ] || { echo "  backup said: $(printf '%s' "$receipt" | head -c 200)"; exit 1; }
  check "the backup receipt holds no personal data" bash -c "! grep -q '@' <<<'$receipt'"
  # After the backup: a database change and an effect, both of which the backup cannot hold.
  seed_items src 1 after
  check "an account created after the backup is an effect the backup cannot know" test "$(add_account src drill-staff-after)" = "created read-only staff account 'drill-staff-after'"
  # The set is archived on the host (0700), as the host's backup chain would carry it.
  as_root -v "${src_project}_catalyst-backups:/sets:ro" -v "$work/archive:/archive" "$CATALYST_IMAGE" \
    sh -c "cp -a /sets/$set_name /archive/ && chown -R 10001:10001 /archive"
  backup_seq="$(as_root -v "$work/archive:/archive:ro" "$CATALYST_IMAGE" python -c 'import json,sys; print(json.load(open(sys.argv[1]))["effect_journal_seq"])' "/archive/$set_name/receipt.json" 2>/dev/null)"
  check "the backup is anchored to the journal's identity (a seq of at least 1)" test "${backup_seq:-0}" -ge 1
  check "the archived set is 0700 and its files 0600" bash -c "[ \"\$(docker run --rm --user 0 -v '$work/archive:/archive:ro' '$CATALYST_IMAGE' sh -c 'stat -c %a /archive/$set_name; find /archive/$set_name -type f -exec stat -c %a {} + | sort -u')\" = \$'700\\n600' ]"

  # --- the journal's copy -------------------------------------------------------------------------------------------
  # The production command refuses a local directory: a bind mount of this host's disk is not an off-host mount.
  src run --rm --no-deps -T -v "$work/ship:/var/lib/catalyst/ship" migrate python manage.py catalyst_journal_ship \
    --to /var/lib/catalyst/ship >"$work/refusal.out" 2>&1
  check "the production journal shipping command refuses a local directory" test $? = 1
  check "... for that reason (destination_not_off_host)" refused_with "journal shipping refused: destination_not_off_host"
  check "... and wrote nothing and recorded no ship" bash -c "[ -z \"\$(ls -A '$work/ship')\" ]"
  # The stand-in for the receiver's recovered copy: the library calls the source and the receiver make, run on this host.
  shipped="$(src run --rm --no-deps -T -v "$work/staged:/var/lib/catalyst/staged" -v "$work/shipped:/var/lib/catalyst/ship" migrate \
    python manage.py shell -c "
import json
from workflow import journal_pull, shipping
for directory in ('/var/lib/catalyst/staged', '/var/lib/catalyst/ship'):
    shipping.provision(directory)
journal_pull.stage('/var/lib/catalyst/staged')
print(json.dumps(journal_pull.receive('/var/lib/catalyst/staged', '/var/lib/catalyst/ship')))" 2>/dev/null | tail -1)"
  copy_seq="$(field "$shipped" seq)"
  check "a synthetic copy of the journal and its head was made (the stand-in for the receiver's copy)" test -n "$copy_seq"
  # One more effect after the copy: lost with the host, the journal's recovery point gap.
  src run --rm --no-deps -T migrate python manage.py shell -c "
from workflow import journal
journal.append('model_usage', 'usage:2026-12-17', {'requests': 1})" >/dev/null 2>&1
  journal_head_seq="$(src run --rm --no-deps -T migrate python manage.py shell -c "from workflow import journal; print(journal.head()[0])" 2>/dev/null | tail -1)"
  check "the journal holds an entry after the copy" test "${journal_head_seq:-0}" -gt "${copy_seq:-0}"
  shipped_at="$(as_root -v "$work/shipped:/shipped:ro" "$CATALYST_IMAGE" python -c 'import json,sys;from datetime import datetime;print(int(datetime.fromisoformat(json.load(open(sys.argv[1]))["shipped_at"]).timestamp()))' /shipped/head.json 2>/dev/null)"
  loss_at=$(date +%s)
  src --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1  # the host is lost: only the archive and the copy remain
  docker volume rm "$src_effects" >/dev/null 2>&1

  # --- the target: a separate, migrated, empty stack with no journal ----------------------------------------------------
  recovery_started=$(date +%s)  # the RTO clock starts with an empty host
  tgt up -d --wait db >/dev/null 2>&1 || { echo "FAIL the target database did not start"; exit 1; }
  tgt --profile provision run --rm provision-roles >/dev/null 2>&1 || { echo "FAIL the target roles were not provisioned"; exit 1; }
  tgt run --rm --no-deps -T migrate python manage.py migrate --noinput >/dev/null 2>&1 || { echo "FAIL the target did not migrate"; exit 1; }
  check "the empty target holds no drill row, no application and no drill account" test "$(snapshot tgt | cut -d' ' -f1,2,4,5)" = "0 0 0 0"
  # Each refusal happens before the load and leaves the target empty for the real restore. The restore checks the set
  # and its digest first, then that the host's journal holds the backup's anchor, then the off-host copy's head.
  check "a restore with the wrong manifest digest is refused" \
    test "$(restore "$set_name" --expect-manifest-sha256 "$(printf '0%.0s' $(seq 64))" --shipped-from /shipped)" = 1
  check "... for that reason" refused_with "the manifest does not match the digest given on the command line"
  check "a restore into a host with no journal is refused" \
    test "$(restore "$set_name" --expect-manifest-sha256 "$manifest" --shipped-from /shipped)" = 1
  check "... because the backup's anchor is not in the journal" refused_with "journal_mismatch"
  # A journal that holds the backup's anchor but not the copy's head (the recovery host's journal is older than the copy).
  as_root -v "$work/shipped:/shipped:ro" -v "$tgt_effects:/effects" "$CATALYST_IMAGE" \
    sh -c "head -n $backup_seq /shipped/effects.jsonl > /effects/effects.jsonl && chown -R 10001:10001 /effects && chmod 0700 /effects"
  check "a restore into a host whose journal is behind the copy is refused" \
    test "$(restore "$set_name" --expect-manifest-sha256 "$manifest" --shipped-from /shipped)" = 1
  check "... because the journal does not hold the copy's head" refused_with "journal_behind_shipped"
  # The journal is restored from the copy first, as the runbook says; the remaining refusals are then the off-host copy's.
  as_root -v "$work/shipped:/shipped:ro" -v "$tgt_effects:/effects" "$CATALYST_IMAGE" \
    sh -c 'cp /shipped/effects.jsonl /effects/effects.jsonl && chown -R 10001:10001 /effects && chmod 0700 /effects'
  check "a production restore that names no off-host copy is refused" test "$(restore "$set_name" --expect-manifest-sha256 "$manifest")" = 1
  check "... for that reason" refused_with "a live restore names the journal's off-host copy"
  check "a production restore that says nothing was ever shipped is refused without the owner's acceptance" \
    test "$(restore "$set_name" --expect-manifest-sha256 "$manifest" --shipped-from none)" = 1
  check "... for that reason" refused_with "a live restore with no off-host copy needs --accept-journal-behind-shipped"
  check "the refused restores changed nothing" test "$(snapshot tgt | cut -d' ' -f1,2,4,5)" = "0 0 0 0"
  restore_started=$(date +%s)
  check "the set restores from the archive with its digest and the journal's off-host copy named" \
    test "$(restore "$set_name" --expect-manifest-sha256 "$manifest" --shipped-from /shipped)" = 0
  [ "$fail" = 0 ] || sed 's/^/  restore said: /' "$work/refusal.out" | tail -3  # a reason code, never data
  check "the restore marked the journal (it needed no acceptance of a lost tail)" \
    test "$(field "$(tail -1 "$work/refusal.out")" effect_journal)" = marked
  check "a second restore into the now non-empty target is refused" test "$(restore "$set_name" --expect-manifest-sha256 "$manifest" --shipped-from /shipped)" = 1
  check "... because the target is not empty" refused_with "the target database is not empty\|the custody directory to restore into is not empty"
  [ "$fail" = 0 ] || sed 's/^/  second restore said: /' "$work/refusal.out" | tail -3
  as_retention() {  # the retention login with the erasure key, from its own secrets directory
    tgt run --rm --no-deps -T -e CATALYST_DB_USER=catalyst_retention -e CATALYST_SECRETS_DIR=/run/erasure-secrets \
      -v "$work/erasure-secrets:/run/erasure-secrets:ro" migrate python manage.py "$@"
  }
  tgt --profile ops run --rm --no-deps -T restore python manage.py catalyst_post_restore --confirm-database catalyst >"$work/post-unreplayed.out" 2>&1
  check "the post-restore review refuses before the erasure replay" test $? = 1
  check "... for that reason" grep -q "erasure replay missing (unreplayed)" "$work/post-unreplayed.out"
  as_retention catalyst_erasure_replay --expect-head none >"$work/replay.out" 2>&1
  check "the erasure replay runs as the retention login with the out-of-band head (no erasure was ever made: none)" test $? = 0
  [ "$fail" = 0 ] || sed 's/^/  replay said: /' "$work/replay.out" | tail -3
  tgt --profile ops run --rm --no-deps -T restore python manage.py catalyst_post_restore --confirm-database catalyst >"$work/post.out" 2>"$work/post.err"
  check "the post-restore review runs (a review only: the lift is never run here)" test $? = 0
  [ "$fail" = 0 ] || sed 's/^/  post-restore said: /' "$work/post.out" "$work/post.err" | tail -4
  recovery_finished=$(date +%s)
  report="$(tail -1 "$work/post.out")"
  effect_item="$(python3 -c 'import json,sys;r=json.loads(sys.argv[1]);print(next((i for i in r["effect_items_open"] if i.startswith("restore_effect_staff_account:")), ""))' "$report" 2>/dev/null)"
  check "the review read the journal the restore was anchored to" test "$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["effects"]["journal"])' "$report" 2>/dev/null)" = ok
  check "the account created after the backup is a staff item for the owner, not a replay" test -n "$effect_item"
  hold="$(tgt run --rm --no-deps -T migrate python manage.py shell -c "
from workflow.models import AutomationPause
from config.backup import RESTORE_HOLD
print(AutomationPause.objects.filter(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]).count())" 2>/dev/null | tail -1)"
  check "the restore hold is still in force (the drill never lifts it)" test "$hold" = 1
  after="$(snapshot tgt)"
  check "the restored counts and digest are the backup's (staff items, pending actions, accounts, applications, SHA-256)" \
    test "$after" = "$at_backup"
  check "the change and the account after the backup are absent (the recovery point)" \
    test "$(tgt run --rm --no-deps -T migrate python manage.py shell -c "
from accounts.models import User
from applications.models import Application
from correspondence.models import StaffItem
print(User.objects.filter(username='drill-staff-after').count(), StaffItem.objects.filter(dedupe_key__startswith='restore-drill:after').count(), Application.objects.filter(email_key__startswith='restore-drill-after').count())" 2>/dev/null | tail -1)" = "0 0 0"
  held="$(tgt run --rm --no-deps -T -v "$work/shipped:/shipped:ro" migrate python manage.py shell -c "
from workflow import journal, shipping
head = shipping.copy_head('/shipped')
entries = journal.read()
journal.verify_anchor(entries, head['identity'], head['seq'], head['hash'])
print(len(entries) >= head['seq'], any(entry.key == 'usage:2026-12-17' for entry in entries))" 2>/dev/null | tail -1)"
  check "the target's journal holds the copy's head and not the entry written after the copy" test "$held" = "True False"
  check "no restore of this drill was given --accept-journal-behind-shipped" bash -c "! grep -q -e '--accept-journal-behind-shipped' '$work/restore-args.log'"
  check "every restore of this drill was given the manifest digest" bash -c "! grep -qv -e '--expect-manifest-sha256' '$work/restore-args.log'"

  # --- the procedure for a real set (9kg.78.9), run on this drill's own set -------------------------------------------
  # production_restore.sh restores a recovered set and writes the receipt the release gate asks for. Its receipt here names
  # this drill's journal, not the live one, and a recovery host, not the production host: either is enough for a refusal.
  tgt --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1  # its networks make room for the next stack
  install -d -m 0700 "$work/recovered" "$work/receipts"
  as_root -v "$work:/w" "$CATALYST_IMAGE" sh -c \
    "cp -a '/w/archive/$set_name' /w/recovered/set && cp -a /w/shipped /w/recovered/journal && chown -R $(id -u):$(id -g) /w/recovered"
  install -m 0600 "$work/secrets/erasure_key" "$work/recovered/erasure_key"
  journal_id="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["effect_journal_id"])' "$work/recovered/set/receipt.json")"
  recover() {  # recover <manifest digest>: the real procedure, its output kept
    scripts/production_restore.sh --image "$CATALYST_IMAGE" --set "$work/recovered/set" --manifest-sha256 "$1" \
      --journal "$work/recovered/journal" --erasure-key "$work/recovered/erasure_key" --erasure-head none \
      --approval-ref restore-drill:synthetic --recovery-host "$(uname -n)" --receipts "$work/receipts" >"$work/recover.out" 2>&1
  }
  accepts() {  # accepts <host> <journal>: whether the gate takes this run's receipt, as if <host> had written it, for <journal>
    install -d -m 0700 "$work/judged"
    python3 -I -c 'import json,sys;from pathlib import Path;(r,)=Path(sys.argv[1]).iterdir();Path(sys.argv[2],"r.json").write_text(json.dumps({**json.loads(r.read_text()),"host":sys.argv[3]}))' \
      "$work/receipts" "$work/judged" "$1" && python3 -I deploy/staging/adapters/health_receipts.py production-restore "$work/judged" "$2"
  }
  refuses() { ! accepts "$@"; }
  recover "$(printf '0%.0s' $(seq 64))"
  check "the procedure for a real set stops at a wrong manifest digest" test $? = 1
  check "... for that reason, and writes no receipt" bash -c \
    "grep -q 'the manifest does not match the digest given on the command line' '$work/recover.out' && [ -z \"\$(ls -A '$work/receipts')\" ]"
  recover "$manifest"
  check "the procedure for a real set restores, reviews, removes its target and writes a receipt" test $? = 0
  [ "$(ls -A "$work/receipts")" ] || sed 's/^/  the procedure said: /' "$work/recover.out" | tail -4
  check "the receipt says that a recovery host wrote it" grep -q '"host": "recovery"' "$work/receipts"/*.json
  check "... so the gate refuses it" refuses recovery "$journal_id"
  check "the same receipt from the production host is accepted for the journal the set came from" accepts production "$journal_id"
  check "... and refused for any other journal, as the live one is" refuses production another-journal
  check "the receipt holds no personal data and no count" bash -c \
    "! grep -q '@' '$work/receipts'/*.json && [ \"\$(python3 -c 'import json,sys;print(*sorted(json.load(open(sys.argv[1]))))' '$work/receipts'/*.json)\" = 'approval_ref at commit host journal_id manifest_sha256 recovery_seconds restore_seconds result schema source_set' ]"
  check "the procedure left no container, volume, network or directory of its own" bash -c \
    'left="$(docker ps -aq --filter name=catalyst-restorecheck- && docker volume ls -q --filter name=catalyst-restorecheck- \
      && docker network ls -q --filter name=catalyst-restorecheck- \
      && find "${TMPDIR:-/tmp}" /dev/shm -maxdepth 1 -name "catalyst-restorecheck.*")" && [ -z "$left" ]'

  echo "MEASURED backup: $((backup_finished - backup_started)) s"
  echo "MEASURED recovery from an empty host to the reviewed restore (target prepared, refusals, journal, restore, replay, review): $((recovery_finished - recovery_started)) s"
  echo "MEASURED restore alone, with the review: $((recovery_finished - restore_started)) s"
  echo "MEASURED database RPO at the loss: $((loss_at - backup_started)) s after the backup started (the rows and account after it are absent)"
  echo "MEASURED journal RPO at the loss: ${shipped_at:+$((loss_at - shipped_at))} s after the copy (the copy holds seq $copy_seq of $journal_head_seq: $((journal_head_seq - copy_seq)) entries not in it)"
  echo "BY DESIGN the rehearsal's counts and digests describe synthetic rows: no applicant data is in this run"
  echo "NOT RUN the receiver, the transport and the off-host copy: the copy here is a synthetic directory on this host"
  echo "NOT RUN a production backup, the real journal and any recovery of production data (9kg.78.4, bgl.18.14)"
  echo "NOT RUN the lift of the restore hold: a review only"
  exit "$fail"
fi
work="$(mktemp -d)"
fail=0
export CATALYST_PUBLIC_HOST=catalyst.staging.test CATALYST_STAFF_HOST=staff.staging.test \
  CATALYST_PUBLIC_PUBLISH=127.0.0.1 CATALYST_STAFF_PUBLISH=127.0.0.2 CATALYST_STAGING_SECRETS="$work/secrets" \
  CATALYST_IMAGE="catalyst-restore-drill:$$"
source_project="catalyst-restore-source-$$" target_project="catalyst-restore-target-$$"
archive="$work/archive"
# Open intake, as production runs it (9kg.78.8). An owner's invitation needs the seven-source history receipt, which this
# synthetic stack does not have, so the invitation-only path can no longer bring an applicant in here.
export CATALYST_INTAKE_MODE=open
a() { CATALYST_PUBLIC_PORT=18443 CATALYST_STAFF_PORT=18444 docker compose --project-name "$source_project" -f deploy/staging/compose.yaml "$@"; }
b() { CATALYST_PUBLIC_PORT=19443 CATALYST_STAFF_PORT=19444 docker compose --project-name "$target_project" -f deploy/staging/compose.yaml "$@"; }
cleanup() {
  a --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
  b --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
  docker compose --project-name "catalyst-restore-empty-$$" -f deploy/staging/compose.yaml --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
  docker compose --project-name "catalyst-restore-custody-$$" -f deploy/staging/compose.yaml --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
  docker volume rm "catalyst-restore-custody-$$-keys" "catalyst-restore-custody-$$-keys-mirror" >/dev/null 2>&1
  docker run --rm --user 0 -v "$work:/w" "$CATALYST_IMAGE" sh -c 'rm -rf /w/archive /w/effects' >/dev/null 2>&1  # owned by 10001
  docker image rm "$CATALYST_IMAGE" >/dev/null 2>&1
  rm -rf "$work"
}
trap cleanup EXIT
check() { local name="$1"; shift; if "$@"; then echo "PASS $name"; else echo "FAIL $name"; fail=1; fi; }
check_not() { local name="$1"; shift; if "$@"; then echo "FAIL $name"; fail=1; else echo "PASS $name"; fi; }  # in this shell
as_root() { docker run --rm --user 0 -v "$archive:/archive" "$@"; }  # the archive is owned by the containers' 10001
count_applications() {  # count_applications <a|b>: the number of applications, as the owner (a count, never a row)
  "$1" run --rm --no-deps -T migrate python manage.py shell -c \
    "from applications.models import Application; print(Application.objects.count())" 2>/dev/null | tail -1
}
serving() {  # serving <port>: the form answers through the proxy, which has no health check for `up --wait` to wait for
  for _ in $(seq 60); do
    [ "$(curl -sk -o /dev/null -w '%{http_code}' --resolve "catalyst.staging.test:$1:127.0.0.1" "https://catalyst.staging.test:$1/request-access/")" = 200 ] && return 0
    sleep 1
  done
  return 1
}
apply() {  # apply <port> <email>: one synthetic applicant through the public form; prints the response code
  local port="$1" jar="$work/jar" page csrf form_token url="https://catalyst.staging.test:$1"
  rm -f "$jar"
  page="$(curl -sk -c "$jar" --resolve "catalyst.staging.test:$port:127.0.0.1" "$url/request-access/")"
  csrf="$(grep -oE 'name="csrfmiddlewaretoken" value="[^"]+"' <<<"$page" | head -1 | sed 's/.*value="//; s/"$//')"
  form_token="$(grep -oE 'name="form_token" value="[^"]+"' <<<"$page" | head -1 | sed 's/.*value="//; s/"$//')"
  [ -n "$csrf" ] && [ -n "$form_token" ] || { echo "with a page that holds no tokens"; return; }
  sleep 4  # bgl.2: the form refuses a submission faster than its minimum age (3 seconds) after rendering
  curl -sk -b "$jar" -o /dev/null -w '%{http_code}' --resolve "catalyst.staging.test:$port:127.0.0.1" \
    -H "Referer: $url/request-access/" -H "Origin: $url" --data-urlencode "csrfmiddlewaretoken=$csrf" \
    --data-urlencode "form_token=$form_token" \
    --data-urlencode "name=Synthetic Applicant" --data-urlencode "email=$2" \
    --data-urlencode "reason=Synthetic reason for access." \
    --data-urlencode 'residence_country=GB' --data-urlencode 'phone_country=GB' --data-urlencode 'phone=+44 20 7946 0958' --data-urlencode 'interest_track=cert_only' --data-urlencode 'age_attested=on' --data-urlencode 'no_degree=on' --data-urlencode 'no_certifications=on' --data-urlencode 'verification_consent=on' \
    "$url/request-access/"  # bgl.3: the first-generation answers the form requires
}
accepted() {  # accepted <port> <email>: the form took the applicant; any other answer is printed (a status code, never data)
  local code
  code="$(apply "$@")"
  [ "$code" = 302 ] || { echo "  the form answered ${code:-nothing}"; return 1; }
}
offered() {  # offered <port> <path>: whether the confirmation page offers its form (the link still opens)
  curl -sk --resolve "catalyst.staging.test:$1:127.0.0.1" "https://catalyst.staging.test:$1$2" | grep -q 'name="version"'
}
closed() {  # closed <port> <path>: the application's own "not valid" answer for the link, not any failure or outage
  curl -sk --resolve "catalyst.staging.test:$1:127.0.0.1" "https://catalyst.staging.test:$1$2" | grep -q 'This link is not valid'
}

install -d -m 0700 "$work/secrets" "$archive"
for name in secret_key verification_key admin_password owner_password app_password retention_password \
            backup_password fetcher_password source_password capture_identity_password capture_correspondence_password capture_agreements_password capture_flask_history_password capture_membership_password capture_mailbox_password; do
  printf 'synthetic-%s-%s' "$name" "$(head -c 96 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 64)" > "$work/secrets/$name"
done
: > "$work/secrets/verification_fallback_keys"
# 9kg.34: the custody wrapping key, 64 hex characters (32 random bytes); only the custody leg's one-shot mounts it.
head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$work/secrets/custody_wrapping_key"
# 9kg.34: the erasure key, for the mac of each journaled key destruction (mounted only into the custody leg's one-shot).
printf 'synthetic-erasure-%s' "$(head -c 96 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 48)" > "$work/secrets/erasure_key"
chmod 0444 "$work/secrets"/*
# 9kg.25: the erasure replay's one-shots run as the retention login with the erasure key, from a secrets directory of
# their own (the service's own secrets name the owner's password).
install -d -m 0755 "$work/erasure-secrets"
for name in secret_key verification_key verification_fallback_keys erasure_key; do cp "$work/secrets/$name" "$work/erasure-secrets/"; done
cp "$work/secrets/retention_password" "$work/erasure-secrets/db_password" && chmod 0444 "$work/erasure-secrets"/*
docker build -q --target staging --build-arg "CATALYST_COMMIT=$(git rev-parse HEAD)" -t "$CATALYST_IMAGE" . >/dev/null || exit 1
as_root "$CATALYST_IMAGE" sh -c 'chown 10001:10001 /archive && chmod 0700 /archive'

# --- the source: synthetic applicants, a confirmation link in hand, the backup ----------------------------------
a up -d --wait db >/dev/null 2>&1
a --profile provision run --rm provision-roles >/dev/null 2>&1
a up -d --wait web worker fetcher egress proxy >/dev/null 2>&1 && serving 18443 || { echo "FAIL the source stack did not come up"; exit 1; }
for n in 1 2 3; do
  check "the source takes synthetic applicant $n through its form" accepted 18443 "before-$n@example.test"
done
for _ in $(seq 30); do
  # The link each confirmation mail would carry. The mail itself waits here, because the synthetic stack has no
  # seven-source history receipt; the worker holds the key the link is made with.
  links="$(a exec -T worker python manage.py shell -c "from applications.models import ContactChallenge as C; from applications.links import verification_link as v; [print(v(c.public_id)) for c in C.objects.all()]" 2>/dev/null | grep -oE '/confirm/[^/[:space:]]+/' | sort -u)"
  [ "$(wc -l <<<"$links")" -ge 3 ] && break; sleep 1
done
link="$(head -1 <<<"$links")"
check "a confirmation link from before the backup opens on the source" offered 18443 "$link"
backup_started=$(date +%s)
receipt="$(a --profile ops run --rm backup 2>/dev/null | tail -1)"
backup_finished=$(date +%s)
set_name="$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["name"])' "$receipt" 2>/dev/null)"
manifest="$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["manifest_sha256"])' "$receipt" 2>/dev/null)"
check "TEST-P6-21 the backup wrote a set with a manifest digest" test -n "$set_name" -a -n "$manifest"
check_not "TEST-P6-35 the backup receipt holds no personal data" grep -q '@' <<<"$receipt"
check "the source has three applications at the backup" test "$(count_applications a)" = 3
check "an applicant after the backup is accepted by the source" accepted 18443 after-backup@example.test
# 9kg.33: an effect after the backup point, journaled outside the backup (the owner-run command, as in production).
check "9kg.33 a staff account created after the backup is an effect the backup cannot know" test "$(a run --rm --no-deps -T \
  -e CATALYST_DRILL_STAFF_PASSWORD="synthetic-drill-$(head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)" \
  migrate python manage.py add_readonly_staff after-backup-staff --password-env CATALYST_DRILL_STAFF_PASSWORD \
  --approval-ref "restore drill (synthetic)" 2>/dev/null | tail -1)" = "created read-only staff account 'after-backup-staff'"

# The archive on the host: a copy of the set, private, read by the restore through a read-only mount.
volume="${source_project}_catalyst-backups"
docker run --rm --user 0 -v "$volume:/sets:ro" -v "$archive:/archive" "$CATALYST_IMAGE" \
  sh -c "cp -a /sets/$set_name /archive/ && chown -R 10001:10001 /archive"
check "TEST-P6-35 the archived set is 0700 and its files 0600" bash -c "[ \"\$(docker run --rm --user 0 -v '$archive:/archive:ro' '$CATALYST_IMAGE' sh -c 'stat -c %a /archive/$set_name; find /archive/$set_name -type f -exec stat -c %a {} + | sort -u')\" = \$'700\\n600' ]"
# The effect journal is carried to the recovery host like the archive: it lives outside the backup's rollback domain.
install -d -m 0700 "$work/effects"
docker run --rm --user 0 -v "${source_project}_catalyst-effects:/effects:ro" -v "$work/effects:/carry" "$CATALYST_IMAGE" \
  sh -c "cp -a /effects/. /carry/"
check "9kg.33 the effect journal was carried off the source host" \
  docker run --rm --user 0 -v "$work/effects:/carry:ro" "$CATALYST_IMAGE" sh -c 'test -s /carry/effects.jsonl'  # owned by 10001
a down -v >/dev/null 2>&1  # the source is gone: only the archive and the carried journal remain

# --- the target: a separate, migrated, empty stack ------------------------------------------------------------
recovery_started=$(date +%s)  # the RTO clock starts with an empty host: the target is part of the recovery
b up -d --wait db >/dev/null 2>&1
b --profile provision run --rm provision-roles >/dev/null 2>&1
b run --rm --no-deps -T migrate python manage.py migrate --noinput >/dev/null 2>&1
docker run --rm --user 0 -v "$work/effects:/carry:ro" -v "${target_project}_catalyst-effects:/effects" "$CATALYST_IMAGE" \
  sh -c "cp -a /carry/. /effects/ && chown -R 10001:10001 /effects && chmod 0700 /effects"
refused_with() { grep -q "restore refused: $1" "$work/restore.out"; }  # this exact refusal, not any failure
restore() {  # restore <set dir under /archive> [catalyst_restore arguments]: the restore's exit status
  b --profile ops run --rm --no-deps -T -v "$archive:/archive:ro" restore python manage.py catalyst_restore \
    --from "/archive/$1" --storage-dir /var/lib/catalyst/custody/restored "${@:2}" >"$work/restore.out" 2>&1
  echo $?
}
# TEST-P6-23: each negative control is refused, and leaves the target empty for the real restore.
as_root "$CATALYST_IMAGE" sh -c "cp -a /archive/$set_name /archive/tampered && f=\$(ls /archive/tampered/*.copy 2>/dev/null | head -1 || find /archive/tampered -type f -name '*.copy' | head -1); printf x >> \"\$f\"; cp -a /archive/$set_name /archive/loose && chmod 0755 /archive/loose; chown -R 10001:10001 /archive"
check "TEST-P6-23 a restore naming the wrong database is refused" test "$(restore "$set_name" --confirm-database not-this-one)" = 1
check "TEST-P6-23 ... for that reason" refused_with "--confirm-database must name the target database"
check "TEST-P6-23 a restore with the wrong manifest digest is refused" test "$(restore "$set_name" --confirm-database catalyst --expect-manifest-sha256 "$(printf '0%.0s' $(seq 64))")" = 1
check "TEST-P6-23 ... for that reason" refused_with "the manifest does not match the digest given on the command line"
check "TEST-P6-23 a tampered set is refused" test "$(restore tampered --confirm-database catalyst)" = 1
check "TEST-P6-23 ... because a copy differs from its manifest" refused_with "table copy does not match the manifest"
check "TEST-P6-23 a set that is not private is refused" test "$(restore loose --confirm-database catalyst)" = 1
check "TEST-P6-23 ... for that reason" refused_with "the set must be a private directory"
check "TEST-P6-23 the refused restores changed nothing" test "$(count_applications b)" = 0

# TEST-P6-22: the real restore, the post-restore step, and the stack back up, timed.
restore_started=$(date +%s)
check "TEST-P6-22 the set restores from the archive with its digest" test "$(restore "$set_name" --confirm-database catalyst --expect-manifest-sha256 "$manifest")" = 0
[ "$fail" = 0 ] || sed 's/^/  restore said: /' "$work/restore.out" | tail -3  # a reason code, never data
check "TEST-P6-23 a second restore into the now non-empty target is refused" test "$(restore "$set_name" --confirm-database catalyst)" = 1
check "TEST-P6-23 ... because the target is not empty" refused_with "the target database is not empty"
# The control for TEST-P6-29: restored as it was, the link would still open (the web process reads the restored rows).
b up -d --no-deps --wait web proxy >/dev/null 2>&1
for _ in $(seq 30); do offered 19443 "$link" && break; sleep 1; done
check "TEST-P6-29 control: before the post-restore step, the restored link still opens" offered 19443 "$link"
b stop web proxy >/dev/null 2>&1  # the post-restore step runs with nothing serving (026 section 6)
as_owner() { "$1" --profile ops run --rm --no-deps -T restore "${@:2}"; }  # the review: no erasure key (it reads the providers)
as_owner_with_key() {  # the lift's one-shot, also holding the erasure key (it verifies the replay marker's mac)
  "$1" --profile ops run --rm --no-deps -T -v "$work/secrets/erasure_key:/run/secrets/erasure_key:ro" restore "${@:2}"
}
as_retention() {  # as_retention <stack> [docker run options] -- <manage.py arguments>: the retention login, the erasure key
  local stack="$1" opts=(); shift
  while [ "$1" != -- ]; do opts+=("$1"); shift; done; shift
  "$stack" run --rm --no-deps -T -e CATALYST_DB_USER=catalyst_retention -e CATALYST_SECRETS_DIR=/run/erasure-secrets \
    -v "$work/erasure-secrets:/run/erasure-secrets:ro" "${opts[@]}" migrate python manage.py "$@"
}
as_owner b python manage.py catalyst_post_restore --confirm-database catalyst >"$work/post-unreplayed.out" 2>&1
check "9kg.25 the post-restore review refuses before the erasure replay" test $? = 1
check "9kg.25 ... for that reason" grep -q "erasure replay missing (unreplayed)" "$work/post-unreplayed.out"
as_retention b -- catalyst_erasure_replay --expect-head none >"$work/replay.out" 2>&1
check "9kg.25 the erasure replay runs as the retention login (no erasure was ever made: head none)" test $? = 0
[ "$fail" = 0 ] || sed 's/^/  replay said: /' "$work/replay.out" | tail -3
as_owner b python manage.py catalyst_post_restore --confirm-database catalyst >"$work/post.out" 2>&1
check "the post-restore review runs" test $? = 0
[ "$fail" = 0 ] || sed 's/^/  post-restore said: /' "$work/post.out" | tail -3
# 9kg.33: the review replayed the journal (the account created after the backup is a grant: the owner's act, so it
# is a staff item, never a replay), every provider read it needed completed, and the lift waits for the item.
report="$(tail -1 "$work/post.out")"
effect_item="$(python3 -c 'import json,sys;r=json.loads(sys.argv[1]);print(next((i.split(":",1)[1] for i in r["effect_items_open"] if i.startswith("restore_effect_staff_account:")), ""))' "$report" 2>/dev/null)"
check "9kg.33 the review read the journal and reconciled every provider it needed (no evidence missing)" \
  test "$(python3 -c 'import json,sys;r=json.loads(sys.argv[1]);print(r["effects"]["journal"], len(r["effects"]["blocked"]))' "$report" 2>/dev/null)" = "ok 0"
check "9kg.33 the account created after the backup is a staff item for the owner, not a replay" test -n "$effect_item"
as_owner_with_key b python manage.py catalyst_post_restore --confirm-database catalyst --lift \
  --outward-checked --no-closures-after-backup >"$work/lift-refused.out" 2>&1
check "9kg.33 the lift is refused while a restore_effect_ item is open" test $? = 1
check "9kg.33 ... for that reason" grep -q "effects are unresolved" "$work/lift-refused.out"
b --profile ops run --rm --no-deps -T restore python manage.py catalyst_post_restore --confirm-database catalyst \
  --resolve "$effect_item" --note "Drill: the owner re-creates the account after the restore" >"$work/resolve.out" 2>&1
check "9kg.33 the owner resolves the effect with a reason" test $? = 0
# A mail still waiting for its history evidence at the backup is uncertain after the restore. The lift stays refused until
# the owner has resolved every one of them, each with a reason.
waiting=0 unresolved=0
for item in $(grep -oE 'restore_effect_outward_action:[0-9a-f-]{36}' "$work/lift-refused.out" | cut -d: -f2 | sort -u); do
  waiting=$((waiting + 1))
  b --profile ops run --rm --no-deps -T restore python manage.py catalyst_post_restore --confirm-database catalyst \
    --resolve "$item" --note "Drill: the confirmation mail never left, the applicant asks for a new one" >>"$work/resolve.out" 2>&1 \
    || unresolved=$((unresolved + 1))
done
check "the owner resolves the three mails that were still waiting at the backup, one for each applicant" test "$waiting $unresolved" = "3 0"
as_owner_with_key b python manage.py catalyst_post_restore --confirm-database catalyst --lift \
  --outward-checked --no-closures-after-backup >"$work/lift.out" 2>&1
check "the post-restore lift runs once the effects are reconciled and resolved (effects reconciled)" test $? = 0
check "9kg.33 the restored stack has no account created after the backup (a grant is never replayed from a file)" \
  test "$(b run --rm --no-deps -T migrate python manage.py shell -c \
    "from accounts.models import User; print(User.objects.filter(username='after-backup-staff').count())" 2>/dev/null | tail -1)" = 0
b up -d --wait web worker fetcher egress proxy >/dev/null 2>&1
ready=""
serving 19443 && ready=1
restore_finished=$(date +%s)
check "TEST-P6-22 the restored stack serves the form" test -n "$ready"
check "TEST-P6-22 the restored data is the backup's (three applications, not the later one)" test "$(count_applications b)" = 3
check "TEST-P6-29 the confirmation link from before the backup is closed on the restored stack" closed 19443 "$link"
check "the restored stack takes a new applicant" accepted 19443 after-restore@example.test

# The restored stack's checks are done: take it down first, so the third stack's networks fit the host's address pools
# (a shared dev box can run out of predefined pools with three stacks up at once).
b --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
# 9kg.33, a second leg: a third stack restores the same set with an empty effect journal; the restore refuses before
# the load, because the receipt's anchor is not in the journal (journal_mismatch), and the stack stays empty.
empty_project="catalyst-restore-empty-$$"
c() { CATALYST_PUBLIC_PORT=20443 CATALYST_STAFF_PORT=20444 docker compose --project-name "$empty_project" -f deploy/staging/compose.yaml "$@"; }
c up -d --wait db >/dev/null 2>&1
c --profile provision run --rm provision-roles >/dev/null 2>&1
c run --rm --no-deps -T migrate python manage.py migrate --noinput >/dev/null 2>&1
c --profile ops run --rm --no-deps -T -v "$archive:/archive:ro" restore python manage.py catalyst_restore \
  --from "/archive/$set_name" --storage-dir /var/lib/catalyst/custody/restored --confirm-database catalyst \
  --expect-manifest-sha256 "$manifest" >"$work/restore-empty.out" 2>&1
status=$?
check "9kg.33 the third stack came up (not an infrastructure failure)" bash -c "! grep -q 'address pools\|No space left' '$work/restore-empty.out'"
check "9kg.33 a restore with an empty effect journal is refused before the load" test "$status" = 1
check "9kg.33 ... because the receipt's anchor is not in the journal" grep -q "journal_mismatch" "$work/restore-empty.out"
grep -q "journal_mismatch" "$work/restore-empty.out" || grep -E "refused|failed" "$work/restore-empty.out" | sed 's/^/  empty-journal restore said: /' | tail -2
check "9kg.33 ... and the empty target stayed empty" test "$(count_applications c)" = 0
c --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1

# --- 9kg.34 and 9kg.25: crypto-shredding and erasure replay against an older backup, on a fourth stack ---------------
# The custody files are sealed under per-document keys kept in two volumes of their own (the key directory and its
# live mirror), which no backup reads. The drill commands point custody at the volumes for their own run (staging
# stores no custody files otherwise). The subject is erased after the backup by the real erasure command, as the
# retention login: the shipped POL-10 registry is undecided and refuses every erasure, so `catalyst_erasure_drill`
# installs a decided synthetic registry for its own process and calls the real commands (erase, then replay).
custody_project="catalyst-restore-custody-$$"
keys_vol="$custody_project-keys" mirror_vol="$custody_project-keys-mirror"
e() { CATALYST_PUBLIC_PORT=21443 CATALYST_STAFF_PORT=21444 docker compose --project-name "$custody_project" -f deploy/staging/compose.yaml "$@"; }
cdrill() {  # cdrill <custody dir> <action> [arguments]: the custody drill command in the owner's one-shot container
  local dir="$1"; shift
  # The project's own custody volume by its full name: a bare name given to `run -v` would make a global volume.
  e run --rm --no-deps -T -v "${custody_project}_catalyst-custody:/var/lib/catalyst/custody" -v "$keys_vol:/var/lib/catalyst/custody-keys" \
    -v "$mirror_vol:/var/lib/catalyst/custody-keys-mirror" -v "$archive:/archive:ro" \
    -v "$work/secrets/custody_wrapping_key:/run/secrets/custody_wrapping_key:ro" \
    -v "$work/secrets/erasure_key:/run/secrets/erasure_key:ro" migrate python manage.py \
    catalyst_custody_drill "$1" --storage-dir "$dir" --key-dir /var/lib/catalyst/custody-keys \
    --mirror-dir /var/lib/catalyst/custody-keys-mirror "${@:2}" 2>"$work/cdrill.err" | tail -1
}
etrace() {  # etrace <needle>: rows of the stack's tables holding a synthetic marker (the owner's one-shot)
  e run --rm --no-deps -T migrate python manage.py catalyst_erasure_drill trace --needle "$1" 2>/dev/null | tail -1
}
field() { python3 -c 'import json,sys;print(json.loads(sys.argv[1]).get(sys.argv[2], ""))' "$1" "$2" 2>/dev/null; }
fresh_custody_db() {
  e up -d --wait db >/dev/null 2>&1
  e --profile provision run --rm provision-roles >/dev/null 2>&1
  e run --rm --no-deps -T migrate python manage.py migrate --noinput >/dev/null 2>&1
}
volumes_before="$(docker volume ls -q | sort)"  # the leg must leave no volume behind (release-ops review 4)
fresh_custody_db
e --profile ops create backup >/dev/null 2>&1 && e --profile ops rm -f backup >/dev/null 2>&1  # compose makes its volumes
docker run --rm --user 0 -v "$keys_vol:/k" -v "$mirror_vol:/m" "$CATALYST_IMAGE" sh -c 'chown 10001:10001 /k /m && chmod 0700 /k /m'
cdrill /var/lib/catalyst/custody provision >/dev/null  # the key volumes' explicit provisioning step (markers)
# Two synthetic documents (two applicants): one is destroyed after the backup, the other is the positive control.
seeded="$(cdrill /var/lib/catalyst/custody seed)" control_seeded="$(cdrill /var/lib/catalyst/custody seed)"
document="$(field "$seeded" document)" marker="$(field "$seeded" marker)"
control="$(field "$control_seeded" document)" control_marker="$(field "$control_seeded" marker)"
check "9kg.34 two synthetic documents are stored sealed under their own keys (the real write path)" \
  test -n "$document" -a -n "$marker" -a -n "$control" -a -n "$control_marker"
[ -n "$document" ] || sed 's/^/  seed said: /' "$work/cdrill.err" | tail -3
check "9kg.34 control: before destruction both open and their plaintext hashes match the recorded ones" \
  test "$(field "$(cdrill /var/lib/catalyst/custody read --document "$document")" sha256_matches):$(field \
    "$(cdrill /var/lib/catalyst/custody read --document "$control")" sha256_matches)" = True:True
# Negative control (release-ops review 5): a backup process given the wrapping key refuses before writing anything.
e --profile ops run --rm -v "$work/secrets/custody_wrapping_key:/run/secrets/custody_wrapping_key:ro" backup \
  >"$work/backup-with-key.out" 2>&1
check "9kg.34 negative control: the backup refuses to run holding the custody wrapping key" \
  grep -q "may not hold the custody wrapping key" "$work/backup-with-key.out"
custody_receipt="$(e --profile ops run --rm backup 2>/dev/null | tail -1)"
custody_set="$(field "$custody_receipt" name)"
check "9kg.34 the backup wrote a set holding the sealed custody files" test -n "$custody_set"
[ -n "$custody_set" ] || { echo "  backup said: $custody_receipt"; custody_set=missing; }
docker run --rm --user 0 -v "${custody_project}_catalyst-backups:/sets:ro" -v "$archive:/archive" "$CATALYST_IMAGE" \
  sh -c "cp -a /sets/$custody_set /archive/custody-$custody_set && chown -R 10001:10001 /archive"
absent="$(cdrill /var/lib/catalyst/custody absent --set "/archive/custody-$custody_set" --marker "$marker")"
check "9kg.34 the set holds both sealed files and was read (sealed files 2, files at least 3, needles at least 8)" \
  test "$(field "$absent" sealed_files_in_set):$([ "$(field "$absent" files)" -ge 3 ] 2>/dev/null && echo read):$([ \
    "$(field "$absent" needles)" -ge 8 ] 2>/dev/null && echo needles)" = "2:read:needles"
check "9kg.34 the set holds no key material (no key file, no wrapped key, no data key, no wrapping key)" \
  test "$(field "$absent" key_material_found):$(field "$absent" key_files_in_set)" = "0:0"
check "9kg.34 ... and no plaintext (the document's marker is in no file of the set)" test "$(field "$absent" plaintext_marker_found)" = 0
subject_ref="$(field "$seeded" application)" tag="custody-drill-${marker#SYNTHETIC-CUSTODY-DRILL-}"
control_tag="custody-drill-${control_marker#SYNTHETIC-CUSTODY-DRILL-}"
erased="$(as_retention e -v "${custody_project}_catalyst-custody:/var/lib/catalyst/custody" \
  -v "$keys_vol:/var/lib/catalyst/custody-keys" -v "$mirror_vol:/var/lib/catalyst/custody-keys-mirror" -- \
  catalyst_erasure_drill erase --subject "$subject_ref" --storage-dir /var/lib/catalyst/custody \
  --key-dir /var/lib/catalyst/custody-keys --mirror-dir /var/lib/catalyst/custody-keys-mirror 2>"$work/erase.err" | tail -1)"
erasure_head="$(field "$erased" journal_head)"
check "9kg.25 the subject is erased after the backup by the erasure command, as the retention login" \
  test "$(field "$erased" status)" = erased
[ -n "$erasure_head" ] || sed 's/^/  erase said: /' "$work/erase.err" | tail -3
check "9kg.34 its one key is destroyed (journaled with its mac, then unlinked from the mirror and the key directory)" \
  test "$(field "$erased" keys_destroyed):$(field "$erased" key_files_removed)" = 1:2
check "9kg.25 the live tables no longer hold the subject's address" test "$(field "$(etrace "$tag")" rows)" = 0
check "9kg.34 the live copy of that document can no longer be opened" \
  test "$(field "$(cdrill /var/lib/catalyst/custody read --document "$document")" code)" = custody_key_destroyed
e rm -sf db >/dev/null 2>&1 && docker volume rm "${custody_project}_catalyst-db" >/dev/null 2>&1  # the database is lost
fresh_custody_db
e --profile ops run --rm --no-deps -T -v "$archive:/archive:ro" restore python manage.py catalyst_restore \
  --from "/archive/custody-$custody_set" --storage-dir /var/lib/catalyst/custody/restored --confirm-database catalyst \
  >"$work/restore-custody.out" 2>&1
check "9kg.34 the older set restores into a fresh database (rows and the sealed files come back)" test $? = 0
grep -q '"restored"' "$work/restore-custody.out" || grep -E "refused|failed" "$work/restore-custody.out" | sed 's/^/  custody restore said: /' | tail -2
check "9kg.25 control: restored as it was, the older set holds the erased subject's address again" \
  test "$(field "$(etrace "$tag")" rows)" -gt 0
as_owner e python manage.py catalyst_post_restore --confirm-database catalyst >"$work/post-custody-unreplayed.out" 2>&1
check "9kg.25 the post-restore review refuses before the erasure replay" test $? = 1
as_retention e -- catalyst_erasure_drill replay --expect-head none >"$work/replay-none.out" 2>&1
check "9kg.25 a replay without the out-of-band head is refused (the journal holds erasures)" test $? = 1
check "9kg.25 ... because the head it was given is not the journal's" grep -q "record_journal_mismatch" "$work/replay-none.out"
replayed="$(as_retention e -- catalyst_erasure_drill replay --expect-head "$erasure_head" 2>"$work/replay.err" | tail -1)"
check "9kg.25 the replay re-applies the erasure to the restored tables, verified against the out-of-band head" \
  test "$(field "$replayed" subjects):$(field "$replayed" erased):$(field "$replayed" absent)" = 1:1:0
[ -n "$replayed" ] || sed 's/^/  replay said: /' "$work/replay.err" | tail -3
check "9kg.25 ... and no row of the restored tables holds the subject's address" test "$(field "$(etrace "$tag")" rows)" = 0
check "9kg.25 positive control: the applicant nobody erased is still there" test "$(field "$(etrace "$control_tag")" rows)" -gt 0
again="$(as_retention e -- catalyst_erasure_drill replay --expect-head "$erasure_head" 2>/dev/null | tail -1)"
check "9kg.25 a second replay is harmless (nothing left to change)" \
  test "$(field "$again" erased):$(field "$again" already)" = 0:1
as_owner e python manage.py catalyst_post_restore --confirm-database catalyst >"$work/post-custody.out" 2>"$work/post-custody.err"
check "9kg.25 the post-restore review runs once the erasures are replayed" test $? = 0
[ "$fail" = 0 ] || sed 's/^/  custody review said: /' "$work/post-custody.out" | tail -3
# This custody-only stack never started a worker before backup, so it has no recipient journal anchor.
# Both the missing envelope provider and the unanchored recipient history must prevent a lift.
anchor_seq="$(as_root "$CATALYST_IMAGE" python -c 'import json,sys; print(json.load(open(sys.argv[1]))["effect_journal_seq"])' "/archive/custody-$custody_set/receipt.json")"
check "the custody backup predates journal initialization" test "$anchor_seq" = 0
blocked="$(python3 -c 'import json,sys;print(",".join(json.load(sys.stdin)["effects"]["blocked"]))' <"$work/post-custody.out")"
echo "OBSERVED custody review blockers: $blocked"
check "9kg.25 the review keeps both missing envelope and recipient evidence visible" test "$blocked" = envelopes,recipient_identity
as_owner_with_key e python manage.py catalyst_post_restore --confirm-database catalyst --lift --outward-checked \
  --no-closures-after-backup >"$work/lift-custody.out" 2>&1
check "9kg.25 the lift keeps the hold for the missing envelope evidence, not for the erasure" \
  bash -c "grep -q 'evidence missing or unreachable' '$work/lift-custody.out' && ! grep -q 'erasure replay missing' '$work/lift-custody.out'"
echo "BY DESIGN the restore hold is procedural for the web process: it serves the restored rows as soon as it starts, so nothing is started before the lift (026 section 6)"
check "9kg.34 the restored rows name both documents and their envelopes" test "$(e run --rm --no-deps -T migrate python manage.py shell -c \
  "from agreements.models import CustodyEnvelope, StoredDocument; print(StoredDocument.objects.count(), CustodyEnvelope.objects.count())" 2>/dev/null | tail -1)" = "2 2"
restored_absent="$(cdrill /var/lib/catalyst/custody absent --set /var/lib/catalyst/custody/restored --marker "$marker")"
check "9kg.34 the restored directory holds both sealed files and no plaintext" \
  test "$(field "$restored_absent" sealed_files_in_set):$(field "$restored_absent" plaintext_marker_found)" = "2:0"
check "9kg.34 positive control: after the restore, the document whose key survived opens and its hash matches" \
  test "$(field "$(cdrill /var/lib/catalyst/custody/restored read --document "$control")" sha256_matches)" = True
check "9kg.34 the restore of the older backup cannot open the destroyed subject's document" \
  test "$(field "$(cdrill /var/lib/catalyst/custody/restored read --document "$document")" code)" = custody_key_destroyed
check "9kg.34 ... and the journal names its key as destroyed, with a verified mac" \
  test "$(field "$(cdrill /var/lib/catalyst/custody/restored journaled --document "$document")" journaled_destroyed)" = True
check "9kg.25 a backup after the erasure and its replay runs (the erased subject's sealed file stays, unreadable)" \
  test -n "$(field "$(e --profile ops run --rm backup 2>/dev/null | tail -1)" name)"
echo "NOT RUN 9kg.34 the off-site, object-locked copy: it is reached only through the host's backup fabric, not from this repository; the live-chain drill is a go/no-go evidence item"
e --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
docker volume rm "$keys_vol" "$mirror_vol" >/dev/null 2>&1
check "9kg.34 the leg left no volume behind (the same volume list before and after)" \
  test "$(docker volume ls -q | sort)" = "$volumes_before"

# The drill's own checks between restore_started and restore_finished (the refused second restore, the control probe)
# add a few seconds; the figure is an upper bound for this step at synthetic scale.
echo "MEASURED backup: $((backup_finished - backup_started)) s"
echo "MEASURED recovery from an empty host to serving (target prepared, negative controls, restore, post-restore, start): $((restore_finished - recovery_started)) s"
echo "MEASURED restore, post-restore and start alone: $((restore_finished - restore_started)) s"
echo "BY DESIGN RPO: the backup's point (checked: the applicant accepted after the backup is absent from the restore)"
if [ -n "${CATALYST_DRILL_RECEIPTS:-}" ]; then  # the drill receipt the health check watches (overdue after 35 days)
  install -d -m 0700 "$CATALYST_DRILL_RECEIPTS"
  # It says it is synthetic, and production's gate asks for another schema (production_restore.sh).
  printf '{"scope": "synthetic", "at": "%s", "commit": "%s", "result": "%s", "backup_seconds": %d, "recovery_seconds": %d}\n' \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(git rev-parse HEAD)" "$([ "$fail" = 0 ] && echo pass || echo fail)" \
    "$((backup_finished - backup_started))" "$((restore_finished - recovery_started))" \
    > "$CATALYST_DRILL_RECEIPTS/$(date -u +%Y%m%dT%H%M%SZ).json"
fi
exit "$fail"
