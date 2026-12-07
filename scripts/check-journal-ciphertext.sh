#!/usr/bin/env bash
# Exercise all three transport roles with real age/OpenSSH and an isolated Catalyst image.
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
: "${JOURNAL_TEST_IMAGE:?set the local verified Catalyst image ID}"
[[ "$JOURNAL_TEST_IMAGE" =~ ^sha256:[a-f0-9]{64}$ ]]
export JOURNAL_TEST_IMAGE
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export TEST_ROOT=$tmp TEST_REPO=$repo
mkdir "$tmp"/{source,stage,store,verifier}
touch "$tmp/store/.ciphertext-store" "$tmp/verifier/.verifier"
for role in source receiver verifier; do
  ssh-keygen -q -t ed25519 -N '' -f "$tmp/$role.key"
  printf '%s %s\n' "$role" "$(cat "$tmp/$role.key.pub")" >>"$tmp/signers"
done
age-keygen -o "$tmp/test-identity" 2>"$tmp/keygen.log"
age-keygen -y "$tmp/test-identity" >"$tmp/recipient"
cat > "$tmp/native" <<'NATIVE'
#!/usr/bin/env bash
set -euo pipefail
exec docker run --rm -i --pull never --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$TEST_ROOT/source,dst=/journal" \
  --mount "type=bind,src=$TEST_ROOT/stage,dst=/stage" \
  --mount "type=bind,src=$TEST_REPO/workflow/journal_gateway.py,dst=/app/workflow/journal_gateway.py,readonly" \
  --mount "type=bind,src=$TEST_REPO/workflow/journal_pull.py,dst=/app/workflow/journal_pull.py,readonly" \
  --entrypoint python "$JOURNAL_TEST_IMAGE" "$@"
NATIVE
cat > "$tmp/source-helper" <<'SH_SOURCE'
#!/bin/sh
exec "$TEST_ROOT/native" -m workflow.journal_gateway source --journal /journal --stage /stage --operation="$1"
SH_SOURCE
cat > "$tmp/check-helper" <<'SH_CHECK'
#!/bin/sh
exec "$TEST_ROOT/native" -m workflow.journal_gateway check "$@"
SH_CHECK
chmod 700 "$tmp"/{native,source-helper,check-helper}
"$tmp/native" -c '
from django.conf import settings
settings.configure(CATALYST_EFFECT_JOURNAL_DIR="/journal")
from workflow import journal, shipping
shipping.provision("/stage")
journal.ensure_genesis()
seq, head, identity = journal.head()
print(f"{identity}:{seq}:{head}")
' >"$tmp/backup-anchor"
python3 - "$tmp" <<'PY_BOOT'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])
(p/"verifier/head.json").write_text(json.dumps({"head":(p/"backup-anchor").read_text().strip()}))
PY_BOOT
export CATALYST_JOURNAL_RECIPIENTS="$tmp/recipient" CATALYST_JOURNAL_ALLOWED_SIGNERS="$tmp/signers"
export CATALYST_JOURNAL_STORE="$tmp/store" CATALYST_JOURNAL_CHECKPOINT="$tmp/verifier"
export CATALYST_JOURNAL_RECOVERY_IDENTITY="$tmp/test-identity" CATALYST_JOURNAL_BACKUP_ANCHOR="$tmp/backup-anchor"
export CATALYST_JOURNAL_CHECK_HELPER="$tmp/check-helper" CATALYST_JOURNAL_SOURCE_HELPER="$tmp/source-helper"
export CATALYST_JOURNAL_RESERVE_BYTES=1048576
tool="$repo/deploy/production/journal_ciphertext.py"
python3 - "$tool" <<'PY_BOUNDS'
import runpy, sys
invoke = runpy.run_path(sys.argv[1])["invoke"]
assert invoke(["cat"], b"boundary", 8) == b"boundary"
try:
    invoke([sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'x'*8192)"], b"", 1024)
except ValueError:
    pass
else:
    raise SystemExit("unbounded helper output")
PY_BOUNDS
export TEST_CIPHER_TOOL="$tool" CATALYST_JOURNAL_FETCH_HELPER="$tmp/fetch-helper"
cat >"$tmp/fetch-helper" <<'FETCH_HELPER'
#!/bin/sh
CATALYST_JOURNAL_SIGNING_KEY="$TEST_ROOT/receiver.key" exec "$TEST_CIPHER_TOOL" fetch
FETCH_HELPER
chmod 700 "$tmp/fetch-helper"
run() { CATALYST_JOURNAL_SIGNING_KEY="$tmp/$1.key" "$tool" "${@:2}"; }
refuse() { if "$@" 2>"$tmp/expected-refusal"; then echo 'expected protective refusal' >&2; exit 1; fi; }
gate="$repo/deploy/production/journal-cipher-command.sh"
for wrong in "" "recover" "export-v1" "verify-stored-v2"; do
  refuse env SSH_ORIGINAL_COMMAND="$wrong" "$gate" source
done
refuse env SSH_ORIGINAL_COMMAND="ack-verified-v2" "$gate" receiver
refuse env SSH_ORIGINAL_COMMAND="recover" "$gate" verifier
SSH_ORIGINAL_COMMAND=export-sealed-v2 CATALYST_JOURNAL_SIGNING_KEY="$tmp/source.key" "$gate" source >"$tmp/packet"
refuse env CATALYST_JOURNAL_RESERVE_BYTES=1000000000000000000 "$tool" store <"$tmp/packet"
run receiver store <"$tmp/packet" >"$tmp/id"
env CATALYST_JOURNAL_RESERVE_BYTES=1000000000000000000 "$tool" store <"$tmp/packet" | cmp - "$tmp/id"
run receiver fetch <"$tmp/id" >"$tmp/readback"
# Exercise the deployed no-argument helper with an isolated SSH stand-in. Its only
# successful request returns the receiver's actual signed synthetic packet.
mkdir "$tmp/fetch-fixture"
cp "$repo/deploy/production/journal-verifier-fetch" "$tmp/id" "$tmp/readback" "$tmp/fetch-fixture/"
cat >"$tmp/fetch-fixture/ssh" <<'SSH_FIXTURE'
#!/bin/sh
set -eu
for expected in -F /fixture/fetch-ssh.conf -T \
    -o BatchMode=yes -o IdentitiesOnly=yes -o IdentityAgent=none \
    -o StrictHostKeyChecking=yes -o ClearAllForwardings=yes -o ForwardAgent=no \
    -o RemoteCommand=fetch-stored-v2 journal-receiver; do
    [ "${1:-}" = "$expected" ] || exit 65
    shift
done
[ "$#" -eq 0 ] || exit 65
cmp - /fixture/id || exit 66
cat /fixture/readback
SSH_FIXTURE
chmod 700 "$tmp/fetch-fixture/ssh"
fetch_fixture=(docker run --rm -i --pull never --network none --read-only --cap-drop ALL
    --security-opt no-new-privileges --user "$(id -u):$(id -g)"
    --mount "type=bind,src=$tmp/fetch-fixture,dst=/fixture,readonly"
    --mount "type=bind,src=$tmp/fetch-fixture/ssh,dst=/usr/bin/ssh,readonly"
    --entrypoint /fixture/journal-verifier-fetch "$JOURNAL_TEST_IMAGE")
"${fetch_fixture[@]}" <"$tmp/id" | cmp - "$tmp/readback"
if "${fetch_fixture[@]}" wrong-peer <"$tmp/id"; then exit 1; else [[ $? == 64 ]]; fi
if "${fetch_fixture[@]}" <<<"unknown-packet"; then exit 1; else [[ $? == 66 ]]; fi
refuse run source ack <"$tmp/id"
[[ ! -e "$tmp/source/effects.shipped" ]]
refuse run verifier verify < <(head -c 200 "$tmp/readback")
cp "$tmp/backup-anchor" "$tmp/correct-anchor"
sed -i 's/:1:/:2:/' "$tmp/backup-anchor"
refuse run verifier verify <"$tmp/id"
cp "$tmp/correct-anchor" "$tmp/backup-anchor"
run verifier verify <"$tmp/id" >"$tmp/proof"
run verifier verify <"$tmp/id" | cmp - "$tmp/proof"
run source ack <"$tmp/proof" >"$tmp/ack"
[[ -s "$tmp/source/effects.shipped" ]]
"$tmp/native" -c '
from django.conf import settings
settings.configure(CATALYST_EFFECT_JOURNAL_DIR="/journal")
from workflow import journal
journal.append("model_usage","usage:2026-01-01",{"requests":1})'
run source export >"$tmp/packet2"
run receiver store <"$tmp/packet2" >"$tmp/id2"
run receiver fetch <"$tmp/id2" >"$tmp/readback2"
run verifier verify <"$tmp/id2" >"$tmp/proof2"
refuse run source ack <"$tmp/proof"
run source ack <"$tmp/proof2" >"$tmp/ack2"
refuse run verifier verify <"$tmp/id"
refuse run verifier recover <"$tmp/id"
# The protected sample can be opened with the source and its local stage absent.
mv "$tmp/source-helper" "$tmp/source-offline"
run verifier recover <"$tmp/id2" >"$tmp/recovered"
"$tmp/native" -c '
from pathlib import Path
from django.conf import settings
settings.configure(CATALYST_EFFECT_JOURNAL_DIR="/stage/local-unused")
from workflow import shipping
for name in ("isolated-stage", "isolated-copy"):
    path = Path("/stage") / name
    path.mkdir(mode=0o700)
    shipping.provision(str(path))'
"$tmp/native" -m workflow.journal_gateway receive --stage /stage/isolated-stage --to /stage/isolated-copy \
    <"$tmp/recovered" >"$tmp/recovered-receipt"
cmp "$tmp/stage/isolated-copy/effects.jsonl" "$tmp/source/effects.jsonl"
if grep -aql '"genesis"' "$tmp/store/"*; then exit 1; fi
printf '%s\n' 'PASS: source, ciphertext persistence, isolated verification, acknowledgment, refusal and recovery.'
