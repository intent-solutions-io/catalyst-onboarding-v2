#!/usr/bin/env bash
# Receiver-initiated cycle; the SSH config contains pinned, single-purpose aliases.
set -euo pipefail
umask 077
: "${CATALYST_JOURNAL_SSH_CONFIG:?}" "${CATALYST_JOURNAL_STORE:?}"
tool="$(dirname "$0")/journal_ciphertext.py"
ssh_run=(ssh -F "$CATALYST_JOURNAL_SSH_CONFIG" -T -o BatchMode=yes -o StrictHostKeyChecking=yes
         -o IdentitiesOnly=yes -o ClearAllForwardings=yes -o ForwardAgent=no)
# The lock file is preprovisioned on the receiver volume. No automatic local fallback.
exec 9<"$CATALYST_JOURNAL_STORE/.cycle"
flock -n 9
object=$(timeout 180 "${ssh_run[@]}" journal-source export-sealed-v2 | "$tool" store)
[[ "$object" =~ ^[a-f0-9]{64}$ ]]
proof=$(printf '%s' "$object" | timeout 240 "${ssh_run[@]}" journal-verifier verify-stored-v2)
[[ -n "$proof" && "${#proof}" -lt 16384 ]]
printf '%s' "$proof" | timeout 180 "${ssh_run[@]}" journal-source ack-verified-v2
