#!/usr/bin/env bash
# Exercise the installed absolute paths in a disposable network-isolated Linux namespace.
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
source_dir="$repo/deploy/production/journal-source"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/install"
cp "$source_dir"/{native-source,sealed-source} "$repo/deploy/production/journal-cipher-command.sh" "$tmp/install/"

# Stand in for the two sudo role transitions. The independent sudoers readback
# below checks the actual packaged rules. Neither path uses the host sudo policy.
cat >"$tmp/sudo" <<'FIXTURE'
#!/bin/sh
set -eu
case "$#:$1:$2" in
    6:-n:-u)
        [ "$3" = catalyst-journal-seal ] && [ "$4" = -- ] &&
            [ "$5" = /usr/local/libexec/catalyst-journal/sealed-source ] || exit 65
        exec "$5" "$6" ;;
    4:-n:--)
        [ "$3" = /usr/local/sbin/catalyst-journal-source ] || exit 65
        case "$4" in export-v1) echo synthetic-export ;; ack-v1) cat ;; *) exit 65 ;; esac ;;
    *) exit 65 ;;
esac
FIXTURE
cat >"$tmp/install/journal_ciphertext.py" <<'FIXTURE'
#!/bin/sh
set -eu
[ -z "${UNTRUSTED_TEST_VALUE+x}" ]
[ "$PATH" = /usr/bin:/bin ] && [ "$PWD" = / ] && [ "$(ulimit -c)" = 0 ]
[ "$CATALYST_JOURNAL_SOURCE_HELPER" = /usr/local/libexec/catalyst-journal/native-source ]
[ "$CATALYST_JOURNAL_ALLOWED_SIGNERS" = /etc/catalyst-journal/allowed-signers ]
[ "$CATALYST_JOURNAL_SIGNING_KEY" = /etc/catalyst-journal/source-signing-key ]
[ "$CATALYST_JOURNAL_RECIPIENTS" = /etc/catalyst-journal/recipients ]
case "$1" in
    export) exec "$CATALYST_JOURNAL_SOURCE_HELPER" export-v1 ;;
    ack) exec "$CATALYST_JOURNAL_SOURCE_HELPER" ack-v1 ;;
    *) exit 65 ;;
esac
FIXTURE
chmod 755 "$tmp/sudo" "$tmp/install/journal_ciphertext.py"
box=(bwrap --unshare-all --die-with-parent --clearenv --ro-bind /usr /usr
    --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64
    --dev /dev --tmpfs /tmp --dir /etc --tmpfs /usr/local --ro-bind "$tmp/sudo" /usr/bin/sudo
    --ro-bind "$tmp/install" /usr/local/libexec/catalyst-journal
    --ro-bind "$source_dir/ssh-entry" /usr/local/libexec/catalyst-journal-ssh
    --setenv PATH /usr/bin:/bin --setenv UNTRUSTED_TEST_VALUE fixture
    --setenv CATALYST_JOURNAL_SOURCE_HELPER /wrong-fixture-helper)
entry=/usr/local/libexec/catalyst-journal-ssh
run() { "${box[@]}" --setenv SSH_ORIGINAL_COMMAND "$1" -- "$entry" "${@:2}"; }
[[ "$(run export-sealed-v2)" == synthetic-export ]]
[[ "$(printf synthetic-proof | run ack-verified-v2)" == synthetic-proof ]]
refuse() {
    local status=0
    "$@" >"$tmp/output" || status=$?
    [[ "$status" == 64 && ! -s "$tmp/output" ]]
}
for op in '' export-v1 ack-v1 recover fetch-stored-v2 verify-stored-v2 'export-sealed-v2 extra'; do
    refuse run "$op"
done
refuse run export-sealed-v2 extra
refuse "${box[@]}" -- /usr/local/libexec/catalyst-journal/native-source export-v1 extra
refuse "${box[@]}" -- /usr/local/libexec/catalyst-journal/sealed-source ack-v1
visudo -cf "$source_dir/sudoers"

# Inspect the policy via sudo's own converter. Keep role, target, exact arguments
# and noninteractive execution in the contract, including its negative space.
cvtsudoers -f json "$source_dir/sudoers" >"$tmp/rules.json"
python3 - "$tmp/rules.json" <<'PY'
import json
import sys

policy = json.load(open(sys.argv[1]))
roles = {"catalyst-journal", "catalyst-journal-seal"}
defaults = policy["Defaults"]
assert len(defaults) == len(roles)
for entry in defaults:
    (binding,) = entry["Binding"]
    roles.remove(binding["username"])
    assert {"log_exit_status": True} in entry["Options"]
    assert {"env_reset": True} in entry["Options"] and {"setenv": False} in entry["Options"]
rules = policy["User_Specs"]
assert len(rules) == 2
expected = [
    ("catalyst-journal", "catalyst-journal-seal", "/usr/local/libexec/catalyst-journal/sealed-source", {"export-sealed-v2", "ack-verified-v2"}),
    ("catalyst-journal-seal", "root", "/usr/local/sbin/catalyst-journal-source", {"export-v1", "ack-v1"}),
]
for rule, (user, target, executable, verbs) in zip(rules, expected, strict=True):
    assert rule["User_List"] == [{"username": user}]
    commands = rule["Cmnd_Specs"]
    assert len(commands) == 1
    command = commands[0]
    assert command["runasusers"] == [{"username": target}]
    assert {"authenticate": False} in command["Options"] and {"setenv": False} in command["Options"]
    if target == "root":
        assert {"log_input": False} in command["Options"] and {"log_output": False} in command["Options"]
    assert len(command["Commands"]) == len(verbs)
    assert all(set(item) == {"command"} for item in command["Commands"])
    assert {item["command"] for item in command["Commands"]} == {f"{executable} {verb}" for verb in verbs}
PY
printf '%s\n' 'PASS: fixed source role, exact privilege grants, sanitized process environment, and both sealed operation paths.'
