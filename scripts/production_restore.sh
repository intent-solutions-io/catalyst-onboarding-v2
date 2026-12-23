#!/usr/bin/env bash
# Restore one real production backup set into a throwaway target, check it, remove the target, and only then write the
# restore receipt the release gate accepts (9kg.78.9).
#
#   scripts/production_restore.sh --image IMAGE --set DIR --manifest-sha256 HEX --journal DIR \
#     --erasure-key FILE [--erasure-previous-keys FILE] --erasure-head HEAD|none --approval-ref REF \
#     [--recovery-host NAME] --receipts DIR
#
#   --image            the image production ran when the set was taken: its commit must be the one the set names
#   --set              the backup set, decrypted if it came from the off-host store: a private directory (0700), taken in
#                      the last 7 days
#   --manifest-sha256  the set's manifest digest as its receipt recorded it elsewhere, never one read from the set
#   --journal          the effect journal recovered from its off-host copy (`journal_gateway receive --to`). This tool
#                      checks that it is a complete journal of the set's own identity and no older than the set. That it
#                      came from off this host rests on the recovery procedure: nothing in the files can show it
#   --erasure-key      the erasure key: a private file, given to the erasure replay alone
#   --erasure-previous-keys  the earlier erasure keys, one per line, once the key was ever rotated (027). The replay
#                      cannot verify an entry they signed without them
#   --erasure-head     the head the last erasure printed, kept apart from the backup; none only if none was ever made
#   --approval-ref     the owner's recorded go for restoring production data here. It is recorded, not verified
#   --recovery-host    this machine's name, when it is not the production host. 026 section 6 allows production data to be
#                      restored on the production host only, so any other machine needs an owner go that names it
#   --receipts         the directory the receipt is written into
#
# It uses this machine's own Docker daemon and no other. The target is a database and one-off commands in a project of its
# own on an internal network: no web, worker, fetcher, mail or provider process starts and no port is published, so nothing
# can be sent and the serving stack is not touched. The restore hold is never lifted and a lost journal tail is never
# accepted.
#
# The receipt holds references, digests, times and durations: no name, address, count or key. It carries the identity of
# the effect journal the set names. The release gate compares that with the live journal, so the receipt of a rehearsal
# does not pass for a production one. The set names its journal in its own receipt.json, which the manifest digest does
# not cover: give this tool only a set whose origin you know. A failed check, a target that could not be removed and an
# interruption all leave no receipt. Exit 0 with a receipt, 1 without one, 2 refused before anything was started. On every
# way out it removes the target, and says LEFT BEHIND if it could not show that all of it is gone.
set -uo pipefail
umask 077
cd "$(dirname "$0")/.." || exit 1
tool=production_restore
source scripts/production_stack.sh

previous_keys="" image="" set_dir="" manifest="" journal="" erasure_head="" approval="" recovery_host="" receipts="" erasure_key=""
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || refuse "$1 needs a value"
  case "$1" in
    --image) image="$2" ;;
    --set) set_dir="$2" ;;
    --manifest-sha256) manifest="$2" ;;
    --journal) journal="$2" ;;
    --erasure-key) erasure_key="$2" ;;
    --erasure-previous-keys) previous_keys="$2" ;;
    --erasure-head) erasure_head="$2" ;;
    --approval-ref) approval="$2" ;;
    --recovery-host) recovery_host="$2" ;;
    --receipts) receipts="$2" ;;
    *) refuse "unknown option $1" ;;
  esac
  shift 2
done
[ -n "$image" ] || refuse "--image is missing"
[[ "$approval" =~ ^[A-Za-z0-9][A-Za-z0-9:._-]{0,99}$ ]] || refuse "--approval-ref does not name the owner's recorded go"
[[ "$manifest" =~ ^[0-9a-f]{64}$ ]] || refuse "--manifest-sha256 is not a SHA-256 digest"
[[ "$erasure_head" = none || "$erasure_head" =~ ^[A-Za-z0-9_.-]{1,64}:[0-9]+:[0-9a-f]{64}$ ]] || refuse "--erasure-head is neither a recorded head nor none"
for path in "$set_dir" "$journal" "$receipts"; do
  [[ "$path" = /* && -d "$path" && ! -L "$path" ]] || refuse "--set, --journal and --receipts must be absolute, existing directories"
done
[ "$(stat -c %a "$set_dir")" = 700 ] || refuse "the set is not private (0700)"
for path in "$erasure_key" ${previous_keys:+"$previous_keys"}; do
  [[ "$path" = /* && -f "$path" && ! -L "$path" ]] || refuse "--erasure-key and --erasure-previous-keys must be absolute paths to files"
  case "$(stat -c %a "$path")" in 400|600) ;; *) refuse "an erasure key file is not private (0600)" ;; esac
  [ "$(wc -c < "$path")" -ge 32 ] || refuse "an erasure key file is too short"
done
for file in "$set_dir/receipt.json" "$set_dir/manifest.json" "$journal/effects.jsonl" "$journal/head.json" "$journal/receipt.json"; do
  [[ -f "$file" && ! -L "$file" ]] || refuse "the set or the journal copy is incomplete ($(basename "$file"))"
done
# The set names itself, the commit that took it and the journal it was anchored to; one that carries no journal identity
# proves no lineage. The copy must be the bytes its receipt recorded, of that same journal and no older than the set.
facts="$(python3 -I - "$set_dir/receipt.json" "$journal" <<'PY'
import hashlib, json, re, sys, time
from pathlib import Path
try:
    receipt = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    name, journal, seq = receipt["name"], receipt["effect_journal_id"], receipt["effect_journal_seq"]
    commit, age = receipt["commit"], time.time() - receipt["finished_at"]
    assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", name) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", journal)
    assert re.fullmatch(r"[0-9a-f]{40}", commit)
    assert type(seq) is int and seq >= 1 and receipt["effect_journal_error"] == ""
except Exception:
    print("the set's receipt names no set, no commit or no effect journal")
    raise SystemExit(1)
if not 0 <= age <= 7 * 86400:  # an old set would show that an old backup restores, not that today's do
    print("the set was not taken in the last 7 days")
    raise SystemExit(1)
try:
    copy = Path(sys.argv[2])
    received = json.loads((copy / "receipt.json").read_text(encoding="utf-8"))
    head = json.loads((copy / "head.json").read_text(encoding="utf-8"))
    assert received["state"] == "received" and received["identity"] == head["identity"] == journal
    assert received["seq"] == head["seq"] >= seq and received["hash"] == head["hash"]
    assert received["sha256"] == hashlib.sha256((copy / "effects.jsonl").read_bytes()).hexdigest()
except Exception:
    print("the journal copy is not a received copy of this set's journal")
    raise SystemExit(1)
print(name, journal, commit)
PY
)" || refuse "${facts:-the set and the journal copy could not be read}"
read -r name journal_id set_commit <<<"$facts"

require_local_daemon
[ -z "$recovery_host" ] || [ "$recovery_host" = "$(uname -n)" ] || refuse "--recovery-host names another machine"
serving="$(docker ps -q --filter label=com.docker.compose.project=catalyst-production)" || refuse "cannot inspect containers"
host=production
if [ -z "$serving" ]; then
  [ -n "$recovery_host" ] || refuse "this is not the production host, and no owner go names this machine (--recovery-host)"
  host=recovery
fi
# Never a name the serving project gives a container of its own: a one-off restore there is catalyst-production-restore-run-*.
tag=catalyst-restorecheck scratch="${TMPDIR:-/tmp}"
left="$(docker ps -aq --filter "name=$tag-" && docker volume ls -q --filter "name=$tag-" && docker network ls -q --filter "name=$tag-" \
  && find "$scratch" /dev/shm -maxdepth 1 -name "$tag.*")" || refuse "cannot tell whether an earlier run left something behind"
[ -z "$left" ] || refuse "an interrupted run left containers, volumes, networks or directories (in $scratch and /dev/shm) named $tag*, which hold real data: remove them first"
commit="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image" 2>/dev/null)" || refuse "the image is not on this host"
[ "$commit" = "$set_commit" ] || refuse "the image is not of the commit that took the set"
needed=$(($(du -sk "$set_dir" | cut -f1) * 4)) floor=$((5 * 1024 * 1024))  # the copy, the database and the documents, with
[ "$needed" -ge "$floor" ] || needed="$floor"  # room to spare; a new database and its log need some whatever the set's size
for place in "$scratch" "$(docker info --format '{{.DockerRootDir}}' 2>/dev/null)"; do
  free="$(df --output=avail -k "$place" 2>/dev/null | tail -1)"
  [ "${free:-0}" -ge "$needed" ] || refuse "less than 5 GB, or less than four times the set's size, is free in ${place:-the Docker directory}"
done

drill="$tag-$$-$RANDOM"
project="$drill" effects="$drill-effects" work="" keys="" real_rows=""
export CATALYST_IMAGE="$image"
tgt() { docker compose --project-name "$project" -f "$work/tgt.json" "$@"; }
as_root() {  # the containers' files belong to 10001
  docker run --rm --name "$drill-root-$RANDOM" --label "catalyst.restore-drill=$drill" --network none --memory 2g --oom-score-adj 1000 --user 0 "$@"
}
cleanup() {
  local copying
  rm -rf "$keys"  # the real erasure keys go first: nothing below needs them
  copying="$(docker ps -aq --filter "label=catalyst.restore-drill=$drill" 2>/dev/null)"  # a copy step can outlive its client
  [ -z "$copying" ] || docker rm -f $copying >/dev/null 2>&1
  [ -f "$work/tgt.json" ] && tgt --profile provision --profile ops down -v --remove-orphans >/dev/null 2>&1
  for volume in $created_volumes; do ours "$volume" && docker volume rm "$volume" >/dev/null 2>&1; done
  [ -d "$work" ] && as_root -v "$work:/w" "$image" sh -c 'rm -rf /w/archive /w/shipped' >/dev/null 2>&1
  rm -rf "$work"
}
nothing_left() {  # the target held real data: the receipt is only for a run that removed all of it, and Docker must say so
  local found
  found="$(docker ps -aq --filter "label=com.docker.compose.project=$project" && docker ps -aq --filter "label=catalyst.restore-drill=$drill" \
    && docker volume ls -q --filter "label=com.docker.compose.project=$project" && docker volume ls -q --filter "name=$effects" \
    && docker network ls -q --filter "label=com.docker.compose.project=$project")" || return 1
  [ -z "$found" ] && [ ! -e "$work" ] && [ ! -e "$keys" ]
}
bound_docker() {  # for the removal: a daemon that never answers must not keep the operator from the line that says what may
  # be left. A Docker command takes a signal from the terminal whatever this shell ignores, so it gets a session of its own.
  docker() { setsid timeout -k 10 120 docker "$@"; }
}
exec 3>&1 4>&2  # the operator's own output: a signal can arrive while a step's output goes to a file that is then removed
finish() {
  trap "" HUP INT TERM  # a second signal must not stop the removal of real data
  bound_docker
  exec >&3 2>&4
  cleanup
  nothing_left || echo "LEFT BEHIND: a container, volume or network named $drill*, or a directory $work or $keys, may hold real data. Remove it now." >&2
  echo "REMOVE the private copies you made for this run, of the set, the journal and the erasure keys: it deletes only its own. Never remove the backup set itself"
}
trap finish EXIT
trap 'exit 1' HUP INT TERM
work="$(mktemp -d "$scratch/$tag.XXXXXXXX")" || exit 1
keys="$(mktemp -d "/dev/shm/$tag.XXXXXXXX")" || exit 1  # the real erasure key is copied into memory only
step() { local text="$1"; shift; if "$@"; then echo "PASS $text"; else echo "FAIL $text"; echo "No receipt was written."; exit 1; fi; }
# From the restore on, the commands handle real rows and a database error can quote one. Then only a line that states one
# of their own fixed reasons is shown, with the internal references of the cases it is about, or else the name of the
# exception alone.
said() {
  if [ -z "$real_rows" ]; then tail -3 "$1"
  else grep -E '^(restore|erasure replay|post-restore) (refused|failed): ' "$1" || sed -nE 's/^([A-Za-z_][A-Za-z0-9_.]*(Error|Exception)).*/\1/p' "$1"
  fi | tail -3 | sed 's/^/  it said: /'
  return 1
}
quietly() { "$@" >"$work/out" 2>"$work/err" || said "$work/err"; }

production_stack_env
install -d -m 0700 "$work/archive" "$work/shipped" "$work/ship"
throwaway_secrets
erasure_secrets "$erasure_key" "$keys/secrets" "$previous_keys" || exit 1
create_volume "$effects"
render "$project" "$effects" "$work/tgt.json"
step "the set and the journal's copy are taken into the target, private to it" quietly as_root \
  -v "$set_dir:/set:ro" -v "$journal:/journal:ro" -v "$work:/w" "$image" sh -c \
  "cp -a /set '/w/archive/$name' && cp -a /journal/. /w/shipped/ && chown -R 10001:10001 /w/archive /w/shipped && chmod 0700 /w/archive /w/shipped"

started=$(date +%s)
step "an empty database starts" quietly tgt up -d --wait db
step "its roles are made" quietly tgt --profile provision run --rm provision-roles
step "the image's migrations run" quietly tgt run --rm --no-deps -T migrate python manage.py migrate --noinput
step "the effect journal is put back from the copy" quietly as_root -v "$work/shipped:/shipped:ro" -v "$effects:/effects" "$image" \
  sh -c 'cp /shipped/effects.jsonl /effects/effects.jsonl && chown -R 10001:10001 /effects && chmod 0700 /effects'
restore_started=$(date +%s)
real_rows=1
# The restore compares the manifest with the recorded digest, every loaded table and document with the manifest, and the
# journal with both the set's anchor and the copy's head, before it commits.
step "the set restores: every table and document matches its manifest, and the journal is the one it came from" quietly \
  tgt --profile ops run --rm --no-deps -T -v "$work/archive:/archive:ro" -v "$work/shipped:/shipped:ro" restore \
  python manage.py catalyst_restore --from "/archive/$name" --storage-dir /var/lib/catalyst/custody/restored \
  --confirm-database catalyst --expect-manifest-sha256 "$manifest" --shipped-from /shipped
step "the restore is anchored in the journal" grep -q '"effect_journal": "marked"' "$work/out"
step "every recorded erasure is applied again" quietly tgt run --rm --no-deps -T -e CATALYST_DB_USER=catalyst_retention \
  -e CATALYST_SECRETS_DIR=/run/erasure-secrets -v "$keys/secrets:/run/erasure-secrets:ro" migrate \
  python manage.py catalyst_erasure_replay --expect-head "$erasure_head"
step "the post-restore review runs" quietly tgt --profile ops run --rm --no-deps -T restore \
  python manage.py catalyst_post_restore --confirm-database catalyst
step "the review read the journal the set was anchored to" python3 -I -c \
  'import json,sys; sys.exit(json.loads(open(sys.argv[1]).read().strip().splitlines()[-1])["effects"]["journal"] != "ok")' "$work/out"
step "the restore hold is in force" test "$(tgt run --rm --no-deps -T migrate python manage.py shell -c "
from config.backup import RESTORE_HOLD
from workflow.models import AutomationPause
print(AutomationPause.objects.filter(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]).count())" 2>/dev/null | tail -1)" = 1
finished=$(date +%s)
bound_docker
cleanup
step "the target and everything restored into it are gone" nothing_left

receipt="$(python3 -I - "$receipts" "$commit" "$name" "$manifest" "$journal_id" "$approval" "$host" "$((finished - started))" "$((finished - restore_started))" <<'PY'
import json, os, sys, time
directory, commit, source, manifest, journal, approval, host, recovery, restore = sys.argv[1:]
now = time.gmtime()
path = os.path.join(directory, time.strftime("production-restore-%Y%m%dT%H%M%SZ.json", now))
with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
    json.dump({"schema": "catalyst-production-restore.v1", "result": "pass", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", now),
               "commit": commit, "source_set": source, "manifest_sha256": manifest, "journal_id": journal,
               "approval_ref": approval, "host": host,
               "recovery_seconds": int(recovery), "restore_seconds": int(restore)}, out, sort_keys=True)
    out.write("\n")
    out.flush()
    os.fsync(out.fileno())
print(path)
PY
)" || { echo "FAIL the receipt could not be written"; exit 1; }
echo "MEASURED recovery from an empty host to the reviewed restore: $((finished - started)) s; the restore and its review: $((finished - restore_started)) s"
echo "NOT RUN the lift of the restore hold, a serving application and the opening of a sealed agreement (its key is never in a backup)"
echo "RECEIPT $receipt"
