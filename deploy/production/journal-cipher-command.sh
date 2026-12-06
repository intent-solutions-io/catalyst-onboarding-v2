#!/bin/sh
# The authorized_keys forced command supplies the role; sshd supplies the verb.
set -eu
umask 077
case "${1:-}:${SSH_ORIGINAL_COMMAND:-}" in
    source:export-sealed-v2) mode=export ;;
    source:ack-verified-v2) mode=ack ;;
    receiver:fetch-stored-v2) mode=fetch ;;
    verifier:verify-stored-v2) mode=verify ;;
    *) exit 64 ;;
esac
exec "$(dirname "$0")/journal_ciphertext.py" "$mode"
