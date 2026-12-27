#!/usr/bin/env bash
# Sourced by the two tools that build a throwaway stack from the production definition: restore_drill.sh (synthetic
# inputs) and production_restore.sh (a real set). Never run by itself. It holds the refusals that keep both off every
# other Docker daemon, and the drill off the production host, and makes the stack's environment, secrets, journal volume
# and rendering. The caller sets `tool` (its name in a refusal), `drill` (the label on what it creates) and `work` (its
# private directory) before it uses them.

refuse() { echo "$tool: $1; refusing" >&2; exit 2; }

require_local_daemon() {  # this machine's own Docker daemon and no other
  [ -z "${DOCKER_CONTEXT:-}" ] || [ "$DOCKER_CONTEXT" = default ] || refuse "DOCKER_CONTEXT names another daemon"
  [ "$(docker context show 2>/dev/null)" = default ] || refuse "the current Docker context is not the default one"
  case "${DOCKER_HOST:-unix:///var/run/docker.sock}" in
    unix:///var/run/docker.sock|unix:///run/docker.sock) ;;
    *) refuse "DOCKER_HOST is not the local socket" ;;
  esac
  [ "$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null)" = unix:///var/run/docker.sock ] \
    || refuse "the default context does not use the local socket"
  [ "$(docker info --format '{{.Name}}' 2>/dev/null)" = "$(uname -n)" ] || refuse "the Docker daemon is not this host's"
}

require_no_production() {  # no production stack and no production journal on this daemon
  local containers volumes
  containers="$(docker ps -aq --filter label=com.docker.compose.project=catalyst-production)" || refuse "cannot inspect containers"
  volumes="$(docker volume ls -q --filter label=com.docker.compose.project=catalyst-production)" || refuse "cannot inspect volumes"
  [ -z "$containers$volumes" ] || refuse "a catalyst-production project exists on this daemon"
  if docker volume inspect catalyst-production-effects >/dev/null 2>&1; then refuse "the volume catalyst-production-effects exists"; fi
}

production_stack_env() {  # what the production definition needs to render: reserved test names and addresses, nothing live
  # Never inherit live receipt paths or trust overrides into an isolated stack.
  unset CATALYST_BACKUP_RECEIPTS CATALYST_DRILL_RECEIPTS CATALYST_PROBE_CA_FILE
  export CATALYST_PUBLIC_HOST=catalyst-v2.production-check.test CATALYST_STAFF_HOST=staff-v2.production-check.test \
    CATALYST_PUBLIC_PUBLISH=127.0.0.1 CATALYST_STAFF_PUBLISH=127.0.0.2 CATALYST_PUBLIC_PORT=18443 \
    CATALYST_STAFF_PORT=18444 CATALYST_PRODUCTION_SECRETS="$work/secrets"
  CATALYST_MAIL_USER_SHA256="$(printf '%s' v2-check@example.test | sha256sum | cut -d' ' -f1)" || exit 1
  CATALYST_MAIL_DENIED_USER_SHA256="$(printf '%s' legacy-check@example.test | sha256sum | cut -d' ' -f1)" || exit 1
  export CATALYST_MAIL_USER_SHA256 CATALYST_MAIL_DENIED_USER_SHA256
  export CATALYST_CHALLENGE_LIFETIME_SECONDS=3600 \
    CATALYST_MAIL_ALLOWED_HOSTS=mail.production-check.test CATALYST_MAIL_HOST=mail.production-check.test \
    CATALYST_MAIL_PORT=587 CATALYST_MAIL_USER=v2-check@example.test CATALYST_MAIL_SENT_FOLDER=Sent \
    CATALYST_MAIL_TRUSTED_AUTHSERV_ID=mail.production-check.test \
    CATALYST_JOURNAL_SHIP_LAG_SECONDS=900 CATALYST_FROM_EMAIL=onboarding@catalyst-v2.production-check.test \
    CATALYST_HEALTH_AGED_WAITS_PAGE=replies_awaiting_processing CATALYST_HEALTH_PENDING_AGE_SECONDS=3600 \
    CATALYST_EGRESS_DENY_FILE="$PWD/deploy/staging/egress-deny" CATALYST_JOURNAL_SHIP_DIR="$work/ship"
}

throwaway_secrets() {  # the stack's own passwords and keys, made for this run in $work/secrets
  local name
  install -d -m 0700 "$work/secrets"
  for name in secret_key verification_key admin_password owner_password app_password retention_password backup_password \
              fetcher_password source_password capture_identity_password capture_correspondence_password \
              capture_agreements_password capture_flask_history_password capture_membership_password capture_mailbox_password mail_password; do
    printf 'synthetic-%s-%s' "$name" "$(head -c 96 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 64)" > "$work/secrets/$name"
  done
  : > "$work/secrets/verification_fallback_keys"
  printf 'synthetic-erasure-%s' "$(head -c 96 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 48)" > "$work/secrets/erasure_key"
  chmod 0444 "$work/secrets"/*
}

erasure_secrets() {  # erasure_secrets <key file> <directory> [<earlier keys file>]: the replay runs as the retention login
  # with the erasure key, from a secrets directory of its own, so no other process of the stack is given a key.
  local name
  install -d -m 0755 "$2"
  for name in secret_key verification_key verification_fallback_keys; do cp "$work/secrets/$name" "$2/"; done
  cp "$work/secrets/retention_password" "$2/db_password" && cp "$1" "$2/erasure_key" || return 1
  [ -z "${3:-}" ] || cp "$3" "$2/erasure_previous_keys" || return 1
  chmod 0444 "$2"/*
}

ours() { [ "$(docker volume inspect --format '{{index .Labels "catalyst.restore-drill"}}' "$1" 2>/dev/null)" = "$drill" ]; }

created_volumes=""
create_volume() {  # create_volume <name>: the journal is an external volume: this run creates it, labels it and removes only it
  docker volume inspect "$1" >/dev/null 2>&1 && refuse "the drill journal $1 already exists"
  docker volume create --label "catalyst.restore-drill=$drill" "$1" >/dev/null || exit 1
  ours "$1" || refuse "the journal $1 is not this run's"
  created_volumes="$created_volumes $1"
}

render() {  # render <project> <effects volume> <file>: the production definition, the journal volume renamed to this
  # run's, the memory of every container capped and none started again by the daemon
  docker compose --project-name "$1" -f deploy/production/compose.yaml --profile provision --profile ops config --format json > "$work/rendered.json" || exit 1
  python3 - "$work/rendered.json" "$3" "$2" <<'PYCODE' || exit 1
import json, sys
from pathlib import Path
config = json.loads(Path(sys.argv[1]).read_text())
config["volumes"]["catalyst-effects"]["name"] = sys.argv[3]
for service in config["services"].values():  # beside a serving stack: the first to be stopped when memory runs out, and
    service.update(mem_limit="2g", oom_score_adj=1000, restart="no")  # not back by itself after a restart of the host
Path(sys.argv[2]).write_text(json.dumps(config))
PYCODE
}
