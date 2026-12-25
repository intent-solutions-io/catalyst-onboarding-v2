"""The agreements source's custody supplier: a measurement of every sealed agreement file, read-only (dy7.9.20).

`workflow.onboarding_agreements_capture` proves that a completed agreement's stored document exists without trusting the
application's own custody column. One part of that proof is a measurement the application cannot make about itself: for every
sealed file in the custody storage directory, the digest of its name, the SHA-256 of its exact bytes and their size. This is
the program that makes it:

    python -m workflow.onboarding_custody_supplier --config /etc/catalyst/onboarding-supply/custody.json

Its own identity. It runs as `catalyst-supply-custody`, a fourth identity beside the agreements producer
(`catalyst-cust-agreements`), the publisher (`catalyst-source-agreements`) and the envelope supplier
(`catalyst-supply-agreements`). It owns one directory (the producer's `custody_inputs`) and the one file in it, and writes
nothing else. The one thing it holds that the others do not is read access to the custody storage directory, which the
application owns with mode 0700: the unit grants it `CAP_DAC_READ_SEARCH` (and no other capability). That capability
overrides every file mode, so what keeps it to the custody storage is the unit's mount view, which starts empty and holds
only what the program needs (deploy/production/catalyst-onboarding-supply@custody.service.d). The program checks that view
itself: in the production environment it refuses (`view_too_wide`), measuring and writing nothing, when a path of
`HIDDEN_PATHS` exists for it, because a sandbox that does nothing would otherwise go unnoticed. It is a program of its own, not
a management command: it opens no database connection, imports no model, holds no key (it never decrypts a byte: a sealed file
is measured, not opened), reads no secret and has no network (`PrivateNetwork=yes`). It does not read the application's
`CATALYST_*` settings; what it needs is in the configuration file given as the one argument (a `root`-owned file, as the
publishers' are):

    environment, storage, inputs        required

`storage` is the custody storage directory (the application's `CATALYST_AGREEMENT_STORAGE_DIR` as the unit's mount view shows it)
and `inputs` the supplier's own directory, which must be owned by this user with no group-write or other access (the producer
reads it by its group). Both are absolute.

Read only. Every file is opened with `O_RDONLY | O_NOFOLLOW | O_NONBLOCK` relative to the storage directory's own descriptor
and is measured only if it is a regular file; a name is a candidate only if it is exactly a sealed file's name
(`[0-9a-f]{32}.pdf`, `workflow.onboarding_digests.CUSTODY_KEY`). The mode is judged as the application judges it
(`agreements.storage`): a sealed file that the group or others may read or write refuses the pass. The owner is not
compared, because this process is not the application's user and is not told which user that is, so a file restored under
another owner is measured and counted although the application would refuse to open it. Only the directory itself is
listed, never a subdirectory: `storage` must be the application's storage directory, not one above it. Nothing in the storage directory is created, changed, renamed
or removed (a test holds that the module has no write open, and that a pass leaves the directory byte for byte as it was).
It measures EVERY file on EVERY pass and keeps no cache, so a file altered or removed after its last measurement is
seen on the next pass, whatever its modification time says.

What it writes. `custody_listing.json` (version 1): `{version, kind: "custody_listing", canary, observed_at, complete, count,
files: [{key, cipher_sha256, size}]}` sorted by `key`. `key` is `custody_key_digest(name)` (never the name), `cipher_sha256` and
`size` are of the bytes read, `canary` is `CUSTODY_CANARY_DIGEST` (a producer accepts only a document whose canary a tool that
digests as it does could write) and `observed_at` is the time taken before the first file is read, so a file removed after
that is never younger than the listing says. It is written atomically as the producer's `read_protected` requires: a
temporary file in the same directory, flushed and fsynced, mode 0640, in the directory's group, then `os.replace`d
(`workflow.onboarding_receipts.replace_json`). One link. No name, key, address, document or plaintext digest is in it, only
digests of ciphertext. The digests are pseudonymous, not anonymous: the file's mode and group are its protection.

What it refuses, writing nothing new (the previous file is left to age out, which makes the producer refuse it as stale after 180
seconds; nothing is truncated, withdrawn or deleted): a view that is too wide (`view_too_wide`), a storage directory that cannot
be opened (`storage_unavailable`), a name that is a sealed file's name and cannot be opened, is not a regular file or has
group or other access (`unreadable_file`; it is never skipped, since a
skipped file would read as an absent one), more than 20000 files (`too_many_files`), a document over 8 MiB
(`workflow.onboarding_capture.INPUT_LIMIT`, `listing_too_large`; never truncated), a pass that is not whole in 6 seconds
(`deadline_exceeded`, checked between reads) and an inputs directory it cannot write (`output_unwritable`). A file that is
gone between the directory listing and its open (a document discarded or migrated meanwhile) is not an error: it is not in the
listing, which is the truth. It exits 0 after writing the file, 1 after a refusal and 2 when its configuration or arguments are
unreadable (a bad `--config` value is never echoed). `--require-environment production`, which the production launcher
passes, refuses any other `environment`. It prints one JSON line of counts, a fixed code and `elapsed_ms`, and logs the same:
never a name, a key, a path or a digest. At each run it also removes its own stale `.observation-*` temporary files (older than
a minute, regular files of its own uid, in its own directory).

What the measurement proves, and what it does not. The listing shows which sealed objects exist, with which bytes, at the time
it was taken, to a process that holds no database login and no key. The producer compares each with the record the
application wrote when it sealed the document (the ciphertext digest and size in `CustodyEnvelope`), so a file that is missing,
replaced, truncated or altered shows. It does not show that the plaintext is the provider's signed PDF (agreements.storage
states that limit: the plaintext digest was checked once, when the document was stored), and it cannot tell a file the
application sealed from one anyone who can write both the database and the volume fabricated to match a record.
"""

import argparse
import hashlib
import json
import logging
import os
import stat
import time
from pathlib import Path

from config import guards, runtime

from . import onboarding_receipts as receipts
from . import onboarding_sources as sources
from .onboarding_capture import INPUT_LIMIT
from .onboarding_digests import (
    CUSTODY_CANARY_DIGEST,
    CUSTODY_KEY,
    custody_key_digest,
)

logger = logging.getLogger(__name__)

KIND = "supply_custody"  # the process kind declared to config.runtime
LISTING_FILE = "custody_listing.json"  # the producer's own name for it (a test holds the two equal)
LISTING_VERSION = 1
PASS_DEADLINE = 6  # seconds, monotonic, for the whole pass: inside the unit's own 12-second start timeout
MAX_FILES = 20000  # about 4 MiB of listing: well under the producer's 8 MiB, and refused rather than sampled above it
CHUNK = 1024 * 1024
SWEEP_AGE = 60  # seconds: a temporary file this old is one a killed run left behind (runs of one unit never overlap)
REQUIRED = frozenset({"environment", "storage", "inputs"})
# Paths every host has and this unit's mount view does not. One that exists for the process means the view is not the empty
# one the unit defines.
HIDDEN_PATHS = (
    "/etc/shadow",
    "/etc/passwd",
    "/etc/ssh",
    "/etc/catalyst/onboarding-source",
    "/home",
    "/root",
    "/boot",
    "/run/docker.sock",
    "/usr/local/sbin",
    "/var/log",
)
# The closed set of reasons the supplier ends with.
REASONS = frozenset(
    {
        "not_configured",
        "view_too_wide",
        "storage_unavailable",
        "unreadable_file",
        "too_many_files",
        "deadline_exceeded",
        "listing_too_large",
        "output_unwritable",
        "unexpected",
    }
)
# Opening a sealed file: read only, never a link, never blocking on a special file. A test holds that nothing else is used.
READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


class Refused(Exception):
    """The listing could not be made whole: nothing is written. `code` is one of `REASONS`."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code if code in REASONS else "unexpected"


# --- configuration -------------------------------------------------------------------------------------------------


def load_config(path):
    """The validated configuration. Raises ValueError, OSError, KeyError or TypeError for any fault; never prints a value.

    The file must be owned by the estate operator with no group-write or other access, as the publishers' are
    (`workflow.onboarding_sources.read_config`)."""
    conf = sources.read_config(Path(path))
    sources.require(isinstance(conf, dict))
    sources.require(set(conf) == REQUIRED)
    for name in REQUIRED:
        sources.require(isinstance(conf[name], str) and 0 < len(conf[name]) <= 1024)
    for name in ("storage", "inputs"):
        sources.require(os.path.isabs(conf[name]))
    sources.require(conf["environment"] in guards.ALLOWED_ENVIRONMENTS)
    # The measured directory is never the directory written to.
    sources.require(
        os.path.realpath(conf["storage"]) != os.path.realpath(conf["inputs"])
    )
    return conf


# --- the measurement -------------------------------------------------------------------------------------------------


def measure(storage, deadline, clock=time.monotonic):
    """`(files, vanished, hashed_bytes)`: one `{key, cipher_sha256, size}` for every sealed file in `storage`, sorted by key,
    or Refused. Read only; every file is measured on every call."""
    try:
        directory = os.open(storage, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise Refused("storage_unavailable") from None
    try:
        try:
            names = sorted(n for n in os.listdir(directory) if CUSTODY_KEY.fullmatch(n))
        except OSError:
            raise Refused("storage_unavailable") from None
        if len(names) > MAX_FILES:
            raise Refused("too_many_files")
        files, vanished, hashed = [], 0, 0
        for name in names:
            if clock() > deadline:
                raise Refused("deadline_exceeded")
            try:
                descriptor = os.open(name, READ_FLAGS, dir_fd=directory)
            except FileNotFoundError:
                vanished += 1  # discarded or migrated since the listing of the directory: not there, so not listed
                continue
            except OSError:
                raise Refused("unreadable_file") from None
            try:
                mode = os.fstat(descriptor).st_mode
                if not stat.S_ISREG(mode) or mode & 0o077:
                    raise Refused("unreadable_file")
                digest, size = hashlib.sha256(), 0
                while True:
                    if clock() > deadline:
                        raise Refused("deadline_exceeded")
                    try:
                        chunk = os.read(descriptor, CHUNK)
                    except OSError:
                        raise Refused("unreadable_file") from None
                    if not chunk:
                        break
                    digest.update(chunk)
                    size += len(chunk)
            finally:
                os.close(descriptor)
            hashed += size
            files.append(
                {
                    "key": custody_key_digest(name),
                    "cipher_sha256": digest.hexdigest(),
                    "size": size,
                }
            )
    finally:
        os.close(directory)
    return sorted(files, key=lambda f: f["key"]), vanished, hashed


def build_document(files, observed_at):
    return {
        "version": LISTING_VERSION,
        "kind": "custody_listing",
        "canary": CUSTODY_CANARY_DIGEST,
        "observed_at": observed_at,
        "complete": True,
        "count": len(files),
        "files": files,
    }


def write_document(directory, document):
    """The listing as the producer reads it, atomically: refused, never truncated, when it is over the producer's limit."""
    size = len(json.dumps(document, separators=(",", ":"), sort_keys=True).encode())
    if size > INPUT_LIMIT:
        raise Refused("listing_too_large")
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            receipts.replace_json(fd, LISTING_FILE, document)
    except OSError, ValueError:
        raise Refused("output_unwritable") from None
    return size


def sweep_temporaries(directory):
    """Removes the supplier's own `.observation-*` files left by a run that was killed between creating one and renaming
    it: regular files of its own uid, older than `SWEEP_AGE`, in its own directory and nowhere else. Returns the count."""
    swept = 0
    try:
        with receipts.open_directory(directory, uid=os.geteuid()) as fd:
            for name in os.listdir(fd):
                if not receipts.TEMPORARY_NAME.fullmatch(name):
                    continue
                try:
                    meta = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if (
                        stat.S_ISREG(meta.st_mode)
                        and meta.st_uid == os.geteuid()
                        and time.time() - meta.st_mtime > SWEEP_AGE
                    ):
                        os.unlink(name, dir_fd=fd)
                        swept += 1
                except OSError:
                    continue
    except OSError, ValueError:
        return 0
    return swept


def check_view(conf):
    """In the production environment, refuses when the process can see a path the unit's mount view does not hold."""
    if conf["environment"] == "production" and any(
        os.path.lexists(path) for path in HIDDEN_PATHS
    ):
        raise Refused("view_too_wide")


def supply(conf):
    """One pass: measure every sealed file, then write the listing. Returns the counts of what was written; raises Refused,
    having written nothing."""
    check_view(conf)
    deadline = time.monotonic() + PASS_DEADLINE  # the whole pass
    observed_at = int(time.time())  # before the first file is read
    files, vanished, hashed = measure(conf["storage"], deadline)
    size = write_document(conf["inputs"], build_document(files, observed_at))
    return {
        "files": len(files),
        "vanished": vanished,
        "hashed_bytes": hashed,
        "listing_bytes": size,
    }


def run(conf):
    check_view(conf)  # before anything in the inputs directory is touched
    swept = sweep_temporaries(conf["inputs"])
    return {**supply(conf), "swept": swept}


# --- the command ---------------------------------------------------------------------------------------------------


def _say(result, code=None, **counts):
    line = {"role": "custody_supplier", "result": result, **counts}
    if code:
        line["reason"] = code
    print(json.dumps(line, sort_keys=True))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse would echo the offending argument, which could be a path or a value: say a fixed thing instead.
        _say("refused", "not_configured")
        raise SystemExit(2)


def main(argv=None):
    started = time.monotonic()

    def elapsed():
        return {"elapsed_ms": int((time.monotonic() - started) * 1000)}

    parser = _Parser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument(
        "--require-environment",
        default=None,
        help="refuse a configuration whose `environment` is another (the production launcher passes `production`)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        conf = load_config(args.config)
        sources.require(
            args.require_environment is None
            or conf["environment"] == args.require_environment
        )
    except Exception as exc:
        # A fixed class name only: never a path or a value.
        logger.warning(
            "custody supplier refused: configuration (%s)", type(exc).__name__
        )
        _say("refused", "not_configured", **elapsed())
        return 2
    try:
        runtime.declare_process(KIND)
        counts = run(conf)
    except Refused as exc:
        logger.warning("custody supplier refused: %s", exc.code)
        _say("refused", exc.code, **elapsed())
        return 1
    except (
        Exception
    ) as exc:  # fail closed on anything unforeseen; the type only, never its text
        logger.warning("custody supplier refused: unexpected (%s)", type(exc).__name__)
        _say("refused", "unexpected", **elapsed())
        return 1
    logger.info(
        "custody listing written: files=%d vanished=%d hashed_bytes=%d swept=%d bytes=%d",
        counts["files"],
        counts["vanished"],
        counts["hashed_bytes"],
        counts["swept"],
        counts["listing_bytes"],
    )
    _say("written", **counts, **elapsed())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
