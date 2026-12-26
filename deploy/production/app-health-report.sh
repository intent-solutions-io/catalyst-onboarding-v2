#!/usr/bin/env bash
# Bridge the existing host alert timer to the repository health adapter.
# The timer consumes JSON and owns notification delivery and debouncing.
set -euo pipefail
set -a
source /etc/intentsolutions/catalyst-v2/stack.env
set +a
: "${CATALYST_BACKUP_RECEIPTS:?}" "${CATALYST_DRILL_RECEIPTS:?}"
export CATALYST_HEALTH_STATE=/var/lib/catalyst-v2-offhost/app-health/adapter
export CATALYST_NOTIFY_CMD="/usr/bin/printf '%s %s\n'"
# The companion host monitor already probes the public form.
unset CATALYST_SMOKE_URL
rc=0
message=$("$(dirname "$0")/health.sh") || rc=$?
if (( rc > 1 )); then exit 2; fi

# The older serving image omits the system-wide restore hold from catalyst_health.
# Bind the observation to its existing application role and supported hold identity.
held=$(/usr/local/sbin/catalyst-v2-compose exec -T \
  -e "PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=4000" worker \
  python -c 'import django; django.setup()
from config.backup import RESTORE_HOLD
from workflow.models import AutomationPause
print(int(AutomationPause.objects.filter(subject_type=RESTORE_HOLD[0], subject_id=RESTORE_HOLD[1]).exists()))') || exit 2
extra=()
case "$held" in
  1) extra+=(queue.restore_hold);;
  0) ;;
  *) exit 2;;
esac
[[ -d "$CATALYST_DEPLOY_STATE/deploy-wrapper" ]] || exit 2
if [[ -f "$CATALYST_DEPLOY_STATE/deploy-wrapper/HOLD" ]]; then extra+=(deployment.held); fi
for unit in catalyst-v2-backup catalyst-v2-offhost-stage; do
  [[ "$(systemctl show "$unit.service" --property LoadState --value)" == loaded ]] || exit 2
  result=$(systemctl show "$unit.service" --property Result --value) || exit 2
  if [[ "$result" != success ]]; then extra+=(backup.producer_failed); fi
done

# Enable only after the protected source timer is commissioned on this host.
case "${CATALYST_MONITOR_ONBOARDING_SOURCES:-0}" in
  0) ;;
  1)
    timer=catalyst-onboarding-source-cycle.timer
    if ! systemctl is-active --quiet "$timer"; then extra+=(onboarding.timer_stopped); fi
    # dy7.9.23: while a unit runs, systemd shows neither the end nor the result of its last run: a healthy source would look out
    # of date and a broken one healthy. So wait for the end of a run under way (at most 135 seconds, the next starts 30 later),
    # and read once more when a run began during the reading.
    cycle=(systemctl show catalyst-onboarding-source-cycle.service --property "ActiveState,InactiveExitTimestampMonotonic")
    known=("${extra[@]}")
    waits=70
    for _ in 1 2; do
      extra=("${known[@]}")
      while run=$("${cycle[@]}") || exit 2; [[ $run == *ActiveState=activating* ]] && (( waits-- > 0 )); do sleep 2; done
      for role in discover flask_history django_history identity membership mailbox agreements correspondence assemble; do
        unit="catalyst-onboarding-source@${role}.service"
        loaded=$(systemctl show "$unit" --property LoadState --value) || exit 2
        result=$(systemctl show "$unit" --property Result --value) || exit 2
        ended=$(systemctl show "$unit" --property ExecMainExitTimestampMonotonic --value) || exit 2
        uptime=$(cut -d. -f1 /proc/uptime) || exit 2
        if [[ $loaded != loaded || $result != success || ! $ended =~ ^[0-9]+$ ]]; then
          extra+=("onboarding.${role}_failed")
        elif (( ended == 0 || uptime - ended / 1000000 > 180 )); then
          extra+=("onboarding.${role}_stale")
        fi
      done
      # The correspondence supplier (dy7.9.13) runs in every cycle; a refusal, a cool-down or a missing unit is as visible as
      # a failed source role, and so is a listing nothing has refreshed in 180 seconds.
      unit=catalyst-onboarding-supply@correspondence.service
      loaded=$(systemctl show "$unit" --property LoadState --value) || exit 2
      result=$(systemctl show "$unit" --property Result --value) || exit 2
      ended=$(systemctl show "$unit" --property ExecMainExitTimestampMonotonic --value) || exit 2
      uptime=$(cut -d. -f1 /proc/uptime) || exit 2
      if [[ $loaded != loaded || $result != success || ! $ended =~ ^[0-9]+$ ]]; then
        extra+=(onboarding.supply_correspondence_failed)
      elif (( ended == 0 || uptime - ended / 1000000 > 180 )); then
        extra+=(onboarding.supply_correspondence_stale)
      fi
      # The agreements supplier (dy7.9.6) is monitored the same way: a refusal, a cool-down or a missing unit, and a listing
      # nothing has refreshed in 180 seconds.
      unit=catalyst-onboarding-supply@agreements.service
      loaded=$(systemctl show "$unit" --property LoadState --value) || exit 2
      result=$(systemctl show "$unit" --property Result --value) || exit 2
      ended=$(systemctl show "$unit" --property ExecMainExitTimestampMonotonic --value) || exit 2
      uptime=$(cut -d. -f1 /proc/uptime) || exit 2
      if [[ $loaded != loaded || $result != success || ! $ended =~ ^[0-9]+$ ]]; then
        extra+=(onboarding.supply_agreements_failed)
      elif (( ended == 0 || uptime - ended / 1000000 > 180 )); then
        extra+=(onboarding.supply_agreements_stale)
      fi
      # The custody supplier (dy7.9.20) is monitored the same way: a refusal or a missing unit, and a listing nothing has
      # refreshed in 180 seconds.
      unit=catalyst-onboarding-supply@custody.service
      loaded=$(systemctl show "$unit" --property LoadState --value) || exit 2
      result=$(systemctl show "$unit" --property Result --value) || exit 2
      ended=$(systemctl show "$unit" --property ExecMainExitTimestampMonotonic --value) || exit 2
      uptime=$(cut -d. -f1 /proc/uptime) || exit 2
      if [[ $loaded != loaded || $result != success || ! $ended =~ ^[0-9]+$ ]]; then
        extra+=(onboarding.supply_custody_failed)
      elif (( ended == 0 || uptime - ended / 1000000 > 180 )); then
        extra+=(onboarding.supply_custody_stale)
      fi
      # The identity supplier (dy7.9.21) is monitored the same way: a refusal, a cool-down or a missing unit, and a mail-host
      # listing nothing has refreshed in 180 seconds.
      unit=catalyst-onboarding-supply@identity.service
      loaded=$(systemctl show "$unit" --property LoadState --value) || exit 2
      result=$(systemctl show "$unit" --property Result --value) || exit 2
      ended=$(systemctl show "$unit" --property ExecMainExitTimestampMonotonic --value) || exit 2
      uptime=$(cut -d. -f1 /proc/uptime) || exit 2
      if [[ $loaded != loaded || $result != success || ! $ended =~ ^[0-9]+$ ]]; then
        extra+=(onboarding.supply_identity_failed)
      elif (( ended == 0 || uptime - ended / 1000000 > 180 )); then
        extra+=(onboarding.supply_identity_stale)
      fi
      [[ $("${cycle[@]}") != "$run" ]] || break
    done
    ;;
  *) exit 2 ;;
esac

python3 - "$rc" "$message" "${extra[@]}" <<'PYTHON'
import json
import re
import sys

codes = set(sys.argv[3:])
if sys.argv[1] == "1":
    match = re.fullmatch(
        r"(?:high|urgent) catalyst production: ([a-z_]+\.[a-z_]+(?: [a-z_]+\.[a-z_]+)*)",
        sys.argv[2],
    )
    if not match:
        raise SystemExit(2)
    codes.update(match[1].split())
print(json.dumps({"anomalies": sorted(codes)}))
raise SystemExit(int(bool(codes)))
PYTHON
