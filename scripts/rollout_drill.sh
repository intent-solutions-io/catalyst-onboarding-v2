#!/usr/bin/env bash
# The production rollout rehearsal (bead dy7.16.1; the guarded-rollout runbook beside guarded-rollout.sh). Dev box only, synthetic
# inputs only. It drives the real guarded-rollout.sh and check-rollout against stand-ins for Compose, the estate deploy
# wrapper, the backup and migration and the release's apply and smoke programs, one changed fact per fault, and proves
# for every fault that the rollout stops, leaves the estate HOLD and the pending record, never starts the previous
# image, writes no receipt and refuses the next run (scripts/rollout_rehearsal.py has the stages, faults and checks).
#
#   scripts/rollout_drill.sh                      # the controls and every fault; exit 1 unless every one holds
#   scripts/rollout_drill.sh --fault in_flight_action
#
# The guards below are the production-mode guards of scripts/staging_check.sh, line for line (tests/test_or04_rollout.py
# fails if they drift apart): the daemon must be this host's own, reached through the default local socket, and no
# `catalyst-production` project or journal volume may exist on it. The rehearsal itself starts no container and reads no
# host or release state: it also refuses to run in a shell that carries release or estate variables.
set -euo pipefail
cd "$(dirname "$0")/.."

refuse() { echo "rollout_drill: $1; refusing (dev box only)" >&2; exit 2; }
[ -z "${DOCKER_CONTEXT:-}" ] || [ "$DOCKER_CONTEXT" = default ] || refuse "DOCKER_CONTEXT names another daemon"
[ "$(docker context show 2>/dev/null)" = default ] || refuse "the current Docker context is not the default one"
case "${DOCKER_HOST:-unix:///var/run/docker.sock}" in
  unix:///var/run/docker.sock|unix:///run/docker.sock) ;;
  *) refuse "DOCKER_HOST is not the local socket" ;;
esac
[ "$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null)" = unix:///var/run/docker.sock ] \
  || refuse "the default context does not use the local socket"
[ "$(docker info --format '{{.Name}}' 2>/dev/null)" = "$(uname -n)" ] || refuse "the Docker daemon is not this host's"
if [ -n "$(docker ps -aq --filter label=com.docker.compose.project=catalyst-production)" ] \
   || [ -n "$(docker volume ls -q --filter label=com.docker.compose.project=catalyst-production)" ]; then
  refuse "a catalyst-production project exists on this daemon"
fi
docker volume inspect catalyst-production-effects >/dev/null 2>&1 && refuse "the volume catalyst-production-effects exists"

for name in CATALYST_RELEASE_DIR DW_STATE_DIR CATALYST_DEPLOY_STATE CATALYST_COMPOSE_FILE CATALYST_DEPLOY_ID \
            CATALYST_EXPECTED_COMMIT CATALYST_PREVIOUS_IMAGE CATALYST_RELEASE_MANIFEST_SHA256 CATALYST_COMPOSE_PROJECT; do
  [ -z "${!name:-}" ] || refuse "$name is set in this shell (the rehearsal builds its own synthetic host)"
done
exec python3 scripts/rollout_rehearsal.py "$@"
