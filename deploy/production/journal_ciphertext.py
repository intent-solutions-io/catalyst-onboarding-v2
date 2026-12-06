#!/usr/bin/env python3
"""Ciphertext-only journal custody. Each transport role runs with its own fixed configuration.

Use the constrained SSH wrappers documented in the production runbook. Only the
source and isolated verifier ever handle the native export. Age encrypts it and
OpenSSH signs each role's evidence under a separate signature namespace.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time


LIMIT = 64 * 1024 * 1024
META_LIMIT = 16 * 1024
DOMAIN = "catalyst-journal-v2-"


def require(condition):
    if not condition:
        raise ValueError("journal protection check failed")


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def invoke(args, data, limit=LIMIT):
    # Bound both pipes without spooling clear journal or key material to disk.
    deadline = time.monotonic() + 150
    output = bytearray()
    pending = memoryview(data)
    with (
        subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as child,
        selectors.DefaultSelector() as selector,
    ):
        try:
            if pending:
                os.set_blocking(child.stdin.fileno(), False)
                selector.register(child.stdin, selectors.EVENT_WRITE)
            else:
                child.stdin.close()
            selector.register(child.stdout, selectors.EVENT_READ)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                require(remaining > 0)
                events = selector.select(remaining)
                require(events)
                for key, _ in events:
                    if key.fileobj is child.stdin:
                        pending = pending[os.write(key.fd, pending[:65536]) :]
                        if not pending:
                            selector.unregister(child.stdin)
                            child.stdin.close()
                    else:
                        chunk = os.read(key.fd, min(65536, limit + 1 - len(output)))
                        if not chunk:
                            selector.unregister(child.stdout)
                        else:
                            output.extend(chunk)
                            require(len(output) <= limit)
            require(child.wait(timeout=max(0, deadline - time.monotonic())) == 0)
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
    return bytes(output)


def configured(name):
    path = Path(os.environ["CATALYST_JOURNAL_" + name])
    require(path.is_absolute())
    return path


def sign(role, data):
    signature = invoke(
        [
            "ssh-keygen",
            "-Y",
            "sign",
            "-q",
            "-f",
            configured("SIGNING_KEY"),
            "-n",
            DOMAIN + role,
        ],
        data,
        META_LIMIT,
    )
    return signature.decode("ascii")


def authenticate(role, signature, data):
    require(isinstance(signature, str) and len(signature) < META_LIMIT)
    with tempfile.NamedTemporaryFile() as tmp:
        tmp.write(signature.encode("ascii"))
        tmp.flush()
        invoke(
            [
                "ssh-keygen",
                "-Y",
                "verify",
                "-f",
                configured("ALLOWED_SIGNERS"),
                "-I",
                role,
                "-n",
                DOMAIN + role,
                "-s",
                tmp.name,
            ],
            data,
            META_LIMIT,
        )


def framed(signature, body):
    return encoded(signature) + b"\n" + body


def split(wire):
    end = wire.find(b"\n", 0, META_LIMIT)
    require(end > 0)
    return json.loads(wire[:end]), wire[end + 1 :]


def private_directory(name):
    path = configured(name)
    require(path.is_dir() and not path.is_symlink() and path.resolve() == path)
    require(path.stat().st_uid == os.geteuid() and not path.stat().st_mode & 0o077)
    return path


def read_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        require(stat.S_ISREG(os.fstat(fd).st_mode))
        data = stream.read(LIMIT + 1)
        require(len(data) <= LIMIT)
        return data


@contextmanager
def locked(directory, marker):
    # The custodian provisions the lock/marker on the actual independent volume.
    fd = os.open(directory / marker, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode))
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def persist(path, data, *, replace=False):
    # Complete and fsync before publication. An interrupted or duplicate upload
    # cannot overwrite an earlier object. The parent directory is fsynced too.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            if replace:
                os.replace(tmp.name, path)
            else:
                try:
                    os.link(tmp.name, path)
                except FileExistsError:
                    pass
            require(read_file(path) == data)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    sync_directory(path.parent)


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def source_export():
    raw = invoke([configured("SOURCE_HELPER"), "export-v1"], b"")
    require(0 < len(raw) < LIMIT)
    cipher = invoke(["age", "-R", configured("RECIPIENTS")], raw)
    require(cipher.startswith(b"age-encryption.org/v1\n"))
    wire = framed(sign("source", cipher), cipher)
    require(len(wire) < LIMIT - META_LIMIT)
    return wire


def ciphertext(wire):
    signature, cipher = split(wire)
    require(cipher.startswith(b"age-encryption.org/v1\n"))
    authenticate("source", signature, cipher)
    return cipher


def receive(wire):
    ciphertext(wire)
    key = digest(wire)
    folder = private_directory("STORE")
    with locked(folder, ".ciphertext-store"):
        path = folder / key
        if path.exists():
            require(read_file(path) == wire)
            sync_directory(folder)
        else:
            reserve = int(os.environ["CATALYST_JOURNAL_RESERVE_BYTES"])
            space = os.statvfs(folder)
            require(
                reserve > 0 and space.f_bavail * space.f_frsize >= reserve + len(wire)
            )
            persist(path, wire)
    return key.encode()


def fetch(key):
    require(re.fullmatch("[a-f0-9]{64}", key))
    folder = private_directory("STORE")
    with locked(folder, ".ciphertext-store"):
        wire = read_file(folder / key)
        require(digest(wire) == key)
        ciphertext(wire)
        return framed(sign("receiver", key.encode()), wire)


def anchored(head):
    require(
        isinstance(head, str)
        and re.fullmatch(r"[a-f0-9]{32}:[1-9][0-9]*:[a-f0-9]{64}", head)
    )
    return head


def attest(wire, expected, recover=False):
    receiver_signature, stored = split(wire)
    key = digest(stored)
    require(key == expected)
    authenticate("receiver", receiver_signature, key.encode())
    clear = invoke(
        ["age", "-d", "-i", configured("RECOVERY_IDENTITY")], ciphertext(stored)
    )
    folder = private_directory("CHECKPOINT")
    with locked(folder, ".verifier"):
        # Missing evidence, including a lost checkpoint, requires custodian review.
        prior = json.loads(read_file(folder / "head.json"))
        previous = anchored(prior["head"])
        backup = anchored(read_file(configured("BACKUP_ANCHOR")).decode().strip())
        result = json.loads(
            invoke(
                [
                    configured("CHECK_HELPER"),
                    "--backup-anchor",
                    backup,
                    "--previous-anchor",
                    previous,
                ],
                clear,
                META_LIMIT,
            )
        )
        require(result["state"] == "received")
        head = anchored(f"{result['identity']}:{result['seq']}:{result['hash']}")
        if "exported_at" in prior:
            require(
                datetime.fromisoformat(result["exported_at"])
                >= datetime.fromisoformat(prior["exported_at"])
            )
        proof_path = folder / (key + ".verified")
        if recover:
            # A restore consumes the current independently recorded receipt. It
            # cannot roll the checkpoint back by selecting an older ciphertext.
            require(prior["object"] == key and previous == head)
        if proof_path.exists():
            proof = read_file(proof_path)
            signature, body = split(proof)
            authenticate("verifier", signature, body)
            record = json.loads(body)
            require(record["object"] == key and record["received"] == result)
            require(prior.get("object") == key or record["previous"] == prior)
        else:
            require(not recover and prior.get("object") != key)
            record = {
                "object": key,
                "verified_at": datetime.now(timezone.utc).isoformat(),
                "previous": prior,
                "backup": backup,
                "received": result,
                "receiver_signature": receiver_signature,
            }
            body = encoded(record)
            proof = framed(sign("verifier", body), body)
            persist(proof_path, proof)
        if recover:
            return clear
        next_head = {"head": head, "object": key, "exported_at": result["exported_at"]}
        persist(folder / "head.json", encoded(next_head), replace=True)
        return proof


def acknowledge(proof):
    require(len(proof) < META_LIMIT)
    signature, body = split(proof)
    authenticate("verifier", signature, body)
    record = json.loads(body)
    authenticate("receiver", record["receiver_signature"], record["object"].encode())
    # The native source checks the nonce, hash, lineage and existing watermark.
    return invoke(
        [configured("SOURCE_HELPER"), "ack-v1"], encoded(record["received"]), META_LIMIT
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "mode", choices=["export", "store", "fetch", "verify", "ack", "recover"]
    )
    args = parser.parse_args()
    try:
        if args.mode == "export":
            result = source_export()
        else:
            limit = {"fetch": 65, "verify": 65, "recover": 65, "ack": META_LIMIT}.get(
                args.mode, LIMIT
            )
            data = sys.stdin.buffer.read(limit + 1)
            require(0 < len(data) <= limit)
            if args.mode == "fetch":
                result = fetch(data.decode("ascii").strip())
            elif args.mode == "store":
                result = receive(data)
            elif args.mode == "ack":
                result = acknowledge(data)
            else:
                key = data.decode("ascii").strip()
                require(re.fullmatch("[a-f0-9]{64}", key))
                readback = invoke([configured("FETCH_HELPER")], key.encode())
                require(len(readback) <= LIMIT)
                result = attest(readback, key, recover=args.mode == "recover")
        sys.stdout.buffer.write(result)
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        # Never echo JSON, unverified input, tool output or paths.
        parser.exit(1, f"ciphertext journal refused ({type(exc).__name__})\n")


if __name__ == "__main__":
    main()
